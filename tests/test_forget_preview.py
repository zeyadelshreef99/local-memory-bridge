"""Exercise the administrative CLI against synthetic encrypted vaults."""

import io
import json
import sqlite3

import pytest

from local_memory_bridge.cli import main
from local_memory_bridge.errors import VaultError
from local_memory_bridge.store import Vault

PROJECT = "forget-fixture"


@pytest.fixture
def graph(tmp_path, monkeypatch):
    path = tmp_path / "vault"
    secret = bytes(range(32))
    monkeypatch.setattr("local_memory_bridge.keys.load_key", lambda *args, **kwargs: secret)
    with Vault(path, secret) as vault:
        old = vault.save(PROJECT, "PRIVATE_OLD", kind="decision")
        new = vault.save(PROJECT, "PRIVATE_NEW", kind="decision", supersedes=old["id"])
        note = vault.save(PROJECT, "PRIVATE_NOTE", evidence_ids=[new["id"]])
        handoff = vault.save(PROJECT, "PRIVATE_HANDOFF", kind="handoff", evidence_ids=[note["id"]])
        leaf = vault.save(PROJECT, "PRIVATE_LEAF", kind="task", evidence_ids=[handoff["id"]])
        keep = vault.save(PROJECT, "PRIVATE_KEEP")
        other = vault.save("other", "PRIVATE_OTHER")
    expected = sorted(
        [{"id": row["id"], "kind": row["kind"]} for row in [old, new, note, handoff, leaf]],
        key=lambda row: row["id"],
    )
    return path, secret, old, expected, keep, other


def run(path, record, *flags):
    return main(["--vault", str(path), "--project", PROJECT, "forget", record["id"], *flags])


def disk(path):
    return {p.name: p.read_bytes() for p in path.iterdir() if p.is_file() and p.name != "memory.db-shm"}


class Terminal(io.StringIO):
    def isatty(self):
        return True


def test_dry_run_exact_graph_and_no_disk_changes(graph, capsys):
    path, _, old, expected, _, _ = graph
    before = disk(path)
    assert run(path, old, "--dry-run") == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["records"] == expected
    assert "PRIVATE_" not in output.out + output.err
    assert disk(path) == before
    assert not (path / "memory.db-shm").exists()


def test_default_interactive_cancel_preserves_records(graph, monkeypatch, capsys):
    path, _, old, expected, _, _ = graph
    before = disk(path)
    monkeypatch.setattr("sys.stdin", Terminal("no\n"))
    assert run(path, old) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["removed"] == 0
    assert json.loads(output.err.splitlines()[0])["records"] == expected
    assert disk(path) == before


@pytest.mark.parametrize(
    ("input_text", "expected_code", "expected_result"),
    [
        ("", 2, {"error": "forget_requires_confirmation_or_yes"}),
        ("\n", 0, {"removed": 0, "cancelled": True}),
    ],
)
def test_interactive_eof_differs_from_plain_enter(
    graph, monkeypatch, capsys, input_text, expected_code, expected_result
):
    path, _, old, expected, _, _ = graph
    before = disk(path)
    # Windows NUL can report isatty() == True even when readline() returns EOF.
    monkeypatch.setattr("sys.stdin", Terminal(input_text))
    assert run(path, old) == expected_code
    output = capsys.readouterr()
    assert json.loads(output.out) == expected_result
    assert json.loads(output.err.splitlines()[0])["records"] == expected
    assert "PRIVATE_" not in output.out + output.err
    assert disk(path) == before


def test_noninteractive_refuses_and_yes_deletes_only_previewed(graph, monkeypatch, capsys):
    path, secret, old, expected, keep, other = graph
    before = disk(path)
    monkeypatch.setattr("sys.stdin", io.StringIO("yes\n"))
    assert run(path, old) == 2
    assert disk(path) == before
    capsys.readouterr()
    assert run(path, old, "--yes") == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["removed"] == len(expected)
    assert "PRIVATE_" not in output.out + output.err
    with Vault(path, secret) as vault:
        assert [r["id"] for r in vault.iter_records(PROJECT)] == [keep["id"]]
        assert [r["id"] for r in vault.iter_records("other")] == [other["id"]]
        assert vault.save(PROJECT, "synthetic reimport", origin=old["id"]) is None
        assert vault.db.execute("SELECT COUNT(*) FROM tombstones").fetchone()[0] == len(expected)


def test_concurrent_new_derivative_refuses_before_any_delete(graph, monkeypatch, capsys):
    path, secret, old, expected, keep, _ = graph

    class ChangingTerminal(Terminal):
        def readline(self, *args):
            with Vault(path, secret) as concurrent:
                concurrent.save(PROJECT, "PRIVATE_CONCURRENT", evidence_ids=[old["id"]])
            return super().readline(*args)

    monkeypatch.setattr("sys.stdin", ChangingTerminal("yes\n"))
    assert run(path, old) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "forget_preview_changed"
    with Vault(path, secret) as vault:
        assert len(list(vault.iter_records(PROJECT))) == len(expected) + 2
        assert vault.get(PROJECT, keep["id"])
        assert vault.db.execute("SELECT COUNT(*) FROM tombstones").fetchone()[0] == 0


def test_active_wal_preview_includes_uncheckpointed_records(graph, capsys):
    path, secret, old, expected, _, _ = graph
    with Vault(path, secret) as writer:
        writer.db.execute("PRAGMA wal_autocheckpoint=0")
        added = writer.save(PROJECT, "PRIVATE_WAL", evidence_ids=[old["id"]])
        before = disk(path)
        names = {p.name for p in path.iterdir()}
        assert "memory.db-wal" in names and "memory.db-shm" in names
        assert run(path, old, "--dry-run") == 0
        assert json.loads(capsys.readouterr().out)["records"] == sorted(
            [*expected, {"id": added["id"], "kind": added["kind"]}], key=lambda row: row["id"]
        )
        assert disk(path) == before
        assert {p.name for p in path.iterdir()} == names


def test_missing_vault_no_creation(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("local_memory_bridge.keys.load_key", lambda *a, **k: bytes(32))
    path = tmp_path / "missing-vault"
    assert run(path, {"id": "missing"}, "--dry-run") == 2
    assert json.loads(capsys.readouterr().out)["error"]
    assert not path.exists()


def test_v1_dry_run_does_not_migrate(graph, capsys):
    path, _, old, _, _, _ = graph
    with sqlite3.connect(path / "memory.db") as db:
        db.execute("PRAGMA user_version=1")
    db.close()
    before = disk(path)
    assert run(path, old, "--dry-run") == 2
    assert json.loads(capsys.readouterr().out)["error"] == "forget_preview_requires_migration"
    assert disk(path) == before


def test_store_forget_refuses_changed_preview(graph):
    path, secret, old, expected, _, _ = graph
    with Vault(path, secret) as vault:
        changed_ids = {row["id"] for row in expected[1:]}
        with pytest.raises(VaultError, match="forget_preview_changed"):
            vault.forget(PROJECT, old["id"], expected_ids=changed_ids)
        assert vault.db.execute("SELECT COUNT(*) FROM tombstones").fetchone()[0] == 0


def test_stale_index_no_rebuild(graph, capsys):
    path, _, old, expected, _, _ = graph
    with sqlite3.connect(path / "memory.db") as db:
        db.execute("DELETE FROM meta WHERE k='index'")
        db.execute("DELETE FROM terms")
    db.close()
    before = disk(path)
    assert run(path, old, "--dry-run") == 0
    assert json.loads(capsys.readouterr().out)["records"] == expected
    assert disk(path) == before


def test_wal_without_shm_refuses_without_creating_sidecars(graph, tmp_path, capsys):
    path, secret, old, _, _, _ = graph
    copy = tmp_path / "incomplete-wal"
    copy.mkdir()
    with Vault(path, secret) as writer:
        writer.db.execute("PRAGMA wal_autocheckpoint=0")
        writer.save(PROJECT, "PRIVATE_WAL_MISSING_SHM", evidence_ids=[old["id"]])
        for name in ["memory.db", "memory.db-wal"]:
            (copy / name).write_bytes((path / name).read_bytes())
    before = disk(copy)
    assert run(copy, old, "--dry-run") == 2
    assert json.loads(capsys.readouterr().out)["error"] == "wal_requires_existing_shared_memory"
    assert disk(copy) == before
    assert not (copy / "memory.db-shm").exists()


def test_wrong_key_cannot_preview(graph, monkeypatch, capsys):
    path, _, old, _, _, _ = graph
    monkeypatch.setattr("local_memory_bridge.keys.load_key", lambda *a, **k: bytes(32))
    before = disk(path)
    assert run(path, old, "--dry-run") == 2
    assert json.loads(capsys.readouterr().out)["error"] == "authentication_failed"
    assert disk(path) == before


def test_interactive_accepts_and_displays_same_ids(graph, monkeypatch, capsys):
    path, _, old, expected, _, _ = graph
    monkeypatch.setattr("sys.stdin", Terminal("yes\n"))
    assert run(path, old) == 0
    output = capsys.readouterr()
    assert json.loads(output.err.splitlines()[0])["records"] == expected
    assert json.loads(output.out)["removed"] == len(expected)


def test_same_count_different_ids_refuses(graph, monkeypatch, capsys):
    path, secret, old, expected, _, _ = graph

    class ChangingTerminal(Terminal):
        def readline(self, *args):
            with Vault(path, secret) as concurrent:
                leaf = next(row for row in expected if row["kind"] == "task")
                concurrent.forget(PROJECT, leaf["id"])
                concurrent.save(PROJECT, "PRIVATE_REPLACEMENT", kind="task", evidence_ids=[old["id"]])
            return super().readline(*args)

    monkeypatch.setattr("sys.stdin", ChangingTerminal("y\n"))
    assert run(path, old) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "forget_preview_changed"
    with Vault(path, secret) as vault:
        assert len(list(vault.iter_records(PROJECT))) == len(expected) + 1
        # Only the independent concurrent operation was applied.
        assert vault.db.execute("SELECT COUNT(*) FROM tombstones").fetchone()[0] == 1
        assert vault.get(PROJECT, old["id"])


def test_long_chain_and_quarantined_record_preserve_deletion_semantics(graph, capsys):
    path, secret, old, expected, keep, _ = graph
    with Vault(path, secret) as vault:
        prior = next(row for row in expected if row["kind"] == "task")["id"]
        for i in range(32):
            item = vault.save(PROJECT, f"PRIVATE_CHAIN_{i}", evidence_ids=[prior], quarantine=i == 31)
            prior = item["id"]
            expected.append({"id": item["id"], "kind": item["kind"]})
        vault.update(PROJECT, old["id"], "PRIVATE_REVISED", expected_revision=1)
    expected.sort(key=lambda row: row["id"])
    assert run(path, old, "--dry-run") == 0
    assert json.loads(capsys.readouterr().out)["records"] == expected
    assert run(path, old, "--yes") == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["removed"] == len(expected)
    assert json.loads(output.err)["records"] == expected
    assert "PRIVATE_" not in output.out + output.err
    with Vault(path, secret) as vault:
        assert [r["id"] for r in vault.iter_records(PROJECT, include_quarantine=True)] == [keep["id"]]
        assert vault.db.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 0
        assert vault.db.execute("SELECT COUNT(*) FROM tombstones").fetchone()[0] == len(expected)


def test_rollback_journal_refuses_without_recovery(graph, capsys):
    path, _, old, _, _, _ = graph
    (path / "memory.db-journal").write_bytes(b"synthetic recovery marker")
    before = disk(path)
    assert run(path, old, "--dry-run") == 2
    assert json.loads(capsys.readouterr().out)["error"] == "forget_preview_unavailable"
    assert disk(path) == before
