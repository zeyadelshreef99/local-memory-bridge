import base64
from contextlib import AsyncExitStack
from functools import wraps
from datetime import timedelta
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from local_memory_bridge.store import Vault


def data(result):
    return result.structuredContent or json.loads(result.content[0].text)


def clients(test):
    @wraps(test)
    async def wrapped(self):
        async with AsyncExitStack() as stack:
            self.sessions = []
            for name in ("codex", "claude", "antigravity"):
                params = StdioServerParameters(
                    command=sys.executable,
                    args=[str(Path(__file__).with_name("mcp_fixture.py")), str(self.root), name],
                )
                read, write = await stack.enter_async_context(stdio_client(params))
                session = await stack.enter_async_context(
                    ClientSession(read, write, read_timeout_seconds=timedelta(seconds=20))
                )
                await session.initialize()
                self.sessions.append(session)
            await test(self)

    return wrapped


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    async def call(self, who, name, **args):
        return data(await self.sessions[who].call_tool(name, args))

    async def test_new_client_provenance_round_trips_through_serve(self):
        for label in ("cursor", "vscode", "cline", "claude-desktop"):
            with self.subTest(client=label):
                params = StdioServerParameters(
                    command=sys.executable,
                    args=[
                        "-m",
                        "local_memory_bridge.cli",
                        "--vault",
                        str(self.root),
                        "serve",
                        "--client",
                        label,
                    ],
                    env={"LMB_VAULT_KEY": base64.b64encode(b"x" * 32).decode()},
                )
                async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    saved = data(await session.call_tool("memory_save", {"content": f"fixture {label}"}))
                    result = data(await session.call_tool("memory_search", {"query": label}))
                    record = next(row for row in result["records"] if row["id"] == saved["id"])
                    self.assertEqual(record["source"]["client"], label)

    def test_serve_rejects_unknown_client(self):
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "local_memory_bridge.cli",
                "--vault",
                str(self.root),
                "serve",
                "--client",
                "unknown-client",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 2)
        self.assertIn("invalid choice: 'unknown-client'", run.stderr)

    @clients
    async def test_search_exposes_relaxed_metadata_only_for_fallback_results(self):
        saved = await self.call(0, "memory_save", content="We dropped redis caching", kind="note")
        strict = (await self.call(1, "memory_search", query="redis caching"))["records"][0]
        self.assertEqual(strict["id"], saved["id"])
        for field in ("match", "matched_terms", "query_terms"):
            self.assertNotIn(field, strict)

        relaxed = (await self.call(1, "memory_search", query="redis sessions caching"))["records"][0]
        self.assertEqual(relaxed["id"], saved["id"])
        self.assertEqual(relaxed["match"], "relaxed")
        self.assertEqual(relaxed["matched_terms"], 2)
        self.assertEqual(relaxed["query_terms"], 3)

        fetched = (await self.call(1, "memory_get", ids=[saved["id"]]))["records"][0]
        for field in ("match", "matched_terms", "query_terms"):
            self.assertNotIn(field, fetched)

    @clients
    async def test_three_process_save_search_handoff_and_stale_conflict(self):
        saved = await self.call(0, "memory_save", content="Shared synthetic Arabic مرحبا", kind="note")
        for who in (1, 2):
            found = await self.call(who, "memory_search", query="Shared")
            self.assertEqual(found["records"][0]["id"], saved["id"])
        handoff = await self.call(
            1,
            "handoff_write",
            summary="Next step fixture",
            next_steps=["Run synthetic tests"],
            expected_revision=0,
            evidence_ids=[saved["id"]],
        )
        self.assertEqual((await self.call(2, "handoff_read"))["record"]["revision"], handoff["revision"])
        stale = await self.call(0, "handoff_write", summary="stale", next_steps=[], expected_revision=0)
        self.assertEqual(stale["error"], "revision_conflict")

    @clients
    async def test_an_updated_handoff_names_the_client_that_wrote_it(self):
        """Issue #63: the label has to follow the writer, not stay on the creator."""
        first = await self.call(
            0, "handoff_write", summary="codex wrote this", next_steps=[], expected_revision=0
        )
        updated = await self.call(
            1,
            "handoff_write",
            summary="claude rewrote this",
            next_steps=[],
            expected_revision=first["revision"],
        )
        record = (await self.call(2, "handoff_read"))["record"]
        self.assertEqual(record["revision"], updated["revision"])
        self.assertEqual(record["source"]["client"], "claude")
        self.assertIn("claude rewrote", record["content"])

    @clients
    async def test_quarantine_scope_and_admin_tools_are_inaccessible(self):
        saved = await self.call(0, "memory_save", content="api_key=sk-" + "z" * 40, kind="note")
        self.assertTrue(saved["quarantined"])
        hidden = await self.call(1, "memory_get", ids=[saved["id"]])
        self.assertEqual(hidden["error"], "record_unavailable")
        with Vault(self.root, b"x" * 32) as v:
            other = v.save("private-scope", "PRIVATE_MARKER")
        hidden = await self.call(2, "memory_get", ids=[other["id"]])
        self.assertEqual(hidden["error"], "record_unavailable")
        tools = (await self.sessions[0].list_tools()).tools
        names = {t.name for t in tools}
        self.assertNotIn("forget", names)
        self.assertNotIn("import_commit", names)
        self.assertEqual(
            names,
            {
                "memory_save",
                "memory_search",
                "memory_get",
                "memory_status",
                "handoff_read",
                "handoff_write",
                "task_list",
                "task_update",
            },
        )

    @clients
    async def test_tasks_have_revision_checks_and_output_is_bounded(self):
        task = await self.call(0, "task_update", content="initial fixture", status="todo")
        changed = await self.call(
            1,
            "task_update",
            id=task["id"],
            content="updated fixture",
            status="done",
            expected_revision=task["revision"],
        )
        stale = await self.call(
            2,
            "task_update",
            id=task["id"],
            content="stale",
            status="todo",
            expected_revision=task["revision"],
        )
        self.assertEqual(stale["error"], "revision_conflict")
        self.assertEqual((await self.call(0, "task_list"))["records"][0]["id"], changed["id"])
        for _ in range(12):
            await self.call(0, "memory_save", content="bounded " + "x" * 4000, kind="note")
        result = await self.call(1, "memory_search", query="bounded", limit=20)
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False)), 16000)
        first = result["records"][0]
        self.assertEqual(first["next_offset"], len(first["content"]))
        page = await self.call(1, "memory_get", ids=[first["id"]], offset=first["next_offset"])
        self.assertEqual(len(page["records"][0]["content"]), 1500)

    @clients
    async def test_updated_handoff_retains_new_evidence_for_forgetting(self):
        first = await self.call(0, "memory_save", content="first source fixture")
        second = await self.call(0, "memory_save", content="second source fixture")
        handoff = await self.call(
            0,
            "handoff_write",
            summary="initial",
            next_steps=[],
            expected_revision=0,
            evidence_ids=[first["id"]],
        )
        await self.call(
            1,
            "handoff_write",
            summary="updated",
            next_steps=[],
            expected_revision=handoff["revision"],
            evidence_ids=[second["id"]],
        )
        with Vault(self.root, b"x" * 32) as vault:
            vault.forget("synthetic-project", second["id"])
        self.assertIsNone((await self.call(2, "handoff_read"))["record"])

    @clients
    async def test_json_and_quoted_passwords_are_not_stored_or_returned(self):
        texts = [
            '{"password":"synthetic multi word passphrase"}',
            'password="synthetic multi word passphrase"',
        ]
        for text in texts:
            saved = await self.call(0, "memory_save", content=text)
            self.assertTrue(saved["quarantined"])
            with Vault(self.root, b"x" * 32) as vault:
                reviewed = vault.get("synthetic-project", saved["id"], include_quarantine=True)
                self.assertNotIn("passphrase", reviewed["content"])
            self.assertEqual((await self.call(1, "memory_search", query="passphrase"))["records"], [])
