"""User administration and local stdio server. Passwords are entered interactively."""

import argparse
from collections import Counter
import json
import getpass
import os
from pathlib import Path
import sys
import time

from . import __version__
from .config import CLIENT_LABELS
from .adapters import ADAPTER_VERSION, AdapterError, read_messages


def scan(source, adapter):
    root = Path(source).resolve()
    if not root.exists():
        return {"error": "source_unavailable"}, 2
    suffixes = (".db",) if adapter == "antigravity" else (".jsonl", ".jsonl.zst")
    candidates = [root] if root.is_file() else root.rglob("*")
    result = {
        "adapter": adapter,
        "adapter_version": ADAPTER_VERSION,
        "scanned_files": 0,
        "readable_files": 0,
        "failed_files": 0,
        "messages": 0,
        "roles": {"user": 0, "assistant": 0},
        "errors": {},
        "persistent_import_performed": False,
    }
    failures = Counter()
    for path in candidates:
        if not path.is_file() or not path.name.endswith(suffixes):
            continue
        if path.is_symlink() or (root.is_dir() and not path.resolve().is_relative_to(root)):
            failures["source_outside_selected_root"] += 1
            result["failed_files"] += 1
            continue
        result["scanned_files"] += 1
        if result["scanned_files"] > 5000:
            failures["source_file_limit"] += 1
            result["failed_files"] += 1
            break
        try:
            # A file contributes counts only after complete validation.
            counts = Counter(message["role"] for message in read_messages(path, adapter))
            for role, count in counts.items():
                result["roles"][role] += count
                result["messages"] += count
            result["readable_files"] += 1
        except AdapterError as exc:
            failures[str(exc)] += 1
            result["failed_files"] += 1
        except OSError:
            failures["source_unreadable"] += 1
            result["failed_files"] += 1
    result["errors"] = dict(failures)
    if not result["scanned_files"]:
        result["error"] = "no_matching_sources"
    return result, 2 if result["failed_files"] or not result["scanned_files"] else 0


def _watch(vault, args):
    from .imports import preview, commit, _selected, _fingerprint
    from .errors import VaultError

    last = None
    totals = Counter()
    try:
        while True:
            try:
                signature = [
                    (str(p), _fingerprint(p, args.adapter)) for p in _selected(args.source, args.adapter)
                ]
                if signature != last:
                    plan = preview(vault, args.source, args.adapter, args.project)
                    totals.update(commit(vault, plan["preview_id"], args.project))
                    last = signature
            except (VaultError, AdapterError, OSError) as exc:
                retry = isinstance(exc, OSError) or str(exc) in {
                    "no_matching_sources",
                    "source_unavailable",
                    "source_changed_requires_fresh_preview",
                    "source_changed_during_import",
                    "source_changed_during_preview",
                    "source_changed_during_snapshot",
                }
                if not retry:
                    raise
                totals["retry_polls"] += 1
                last = None
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return {"stopped": True, **dict(totals)}


def doctor(args):
    """Read-only setup diagnosis. Never creates, modifies or deletes anything."""
    import platform
    import sqlite3

    from .keys import ENV_KEY_VAR, _env_key
    from .errors import VaultError

    checks = []

    def add(status, name, detail, hint=""):
        checks.append({"check": name, "status": status, "detail": detail, "hint": hint})

    add("OK", "package", f"local-memory-bridge {__version__}")
    add("OK", "python", platform.python_version())
    add("OK", "platform", f"{platform.system()} {platform.release()}")

    if os.name == "nt":
        add("OK", "key_mode", "DPAPI, current Windows user")
    else:
        if not os.environ.get(ENV_KEY_VAR, "").strip():
            add("FAIL", "key_mode", f"{ENV_KEY_VAR} is not set",
                f"export {ENV_KEY_VAR} to a base64-encoded 32-byte key")
        else:
            try:
                _env_key()
                add("OK", "key_mode", f"{ENV_KEY_VAR} present and well formed")
            except VaultError as exc:
                add("FAIL", "key_mode", f"{ENV_KEY_VAR} is not usable: {exc}",
                    "the key must be standard base64 of exactly 32 bytes")

    vault = Path(args.vault)
    if not vault.exists():
        add("FAIL", "vault", f"{vault} does not exist", "run `lmb init` or pass --vault")
    elif not vault.is_dir():
        add("FAIL", "vault", f"{vault} is not a directory", "pass --vault with a directory")
    else:
        writable = os.access(vault, os.W_OK)
        add("OK" if writable else "FAIL", "vault",
            f"{vault} ({'writable' if writable else 'not writable'})",
            "" if writable else "fix ownership or permissions on the vault directory")
        database = vault / "memory.db"
        if not database.exists():
            add("WARN", "schema", "memory.db is missing", "run `lmb init` to create the vault")
        else:
            try:
                connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
                try:
                    version = connection.execute("PRAGMA user_version").fetchone()[0]
                    records = connection.execute("SELECT COUNT(*) FROM records").fetchone()[0]
                finally:
                    connection.close()
                add("OK", "schema", f"version {version}, {records} record(s)")
            except sqlite3.Error as exc:
                add("FAIL", "schema", f"memory.db is unreadable: {exc}",
                    "check that the file is a vault and that no other process holds it")

    add("OK", "project", f"{args.project} (tools are pinned to this project)")

    failed = any(item["status"] == "FAIL" for item in checks)
    if not getattr(args, "json", False):
        for item in checks:
            line = f"{item['status']:<4} {item['check']:<9} {item['detail']}"
            print(line + (f"  -> {item['hint']}" if item["hint"] else ""), file=sys.stderr)
    return {"ok": not failed, "checks": checks}, (1 if failed else 0)


def main(argv=None):
    from .errors import VaultError

    parser = argparse.ArgumentParser(description="Local encrypted project memory and read-only history scans")
    parser.add_argument("--version", action="version", version=__version__)
    default = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".local/share"))) / "LocalMemoryBridge"
    parser.add_argument("--vault", type=Path, default=default)
    parser.add_argument("--project", default="shared")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser(
        "scan", help="Validate selected sources and report counts without storing or printing messages"
    )
    command.add_argument("--adapter", required=True, choices=("antigravity", "codex", "claude", "common"))
    command.add_argument("--source", required=True, type=Path)
    command = commands.add_parser("doctor", help="Diagnose setup problems without changing anything")
    command.add_argument("--json", action="store_true", help="Print the checks as JSON")
    commands.add_parser("init", help="Create a current-user DPAPI protected vault")
    commands.add_parser("status", help="Show scoped vault status")
    commands.add_parser("quarantine", help="List quarantined record IDs without displaying their text")
    command = commands.add_parser("save", help="Save text read from standard input")
    command.add_argument("--kind", choices=("note", "decision", "preference"), default="note")
    command = commands.add_parser("search")
    command.add_argument("query")
    command.add_argument("--limit", type=int, default=5)
    for name in ("import-preview", "watch"):
        command = commands.add_parser(name)
        command.add_argument("--adapter", required=True, choices=("antigravity", "codex", "claude", "common"))
        command.add_argument("--source", required=True, type=Path, action="append")
        if name == "watch":
            command.add_argument("--interval", type=float, default=30)
    command = commands.add_parser("import-commit")
    command.add_argument("preview_id")
    for name in ("forget", "confirm", "release", "review"):
        command = commands.add_parser(name)
        command.add_argument("id")
    command = commands.add_parser(
        "backup", help="Password-encrypted portable backup, password entered interactively"
    )
    command.add_argument("--output", required=True, type=Path)
    command = commands.add_parser("restore", help="Restore a portable backup to a NEW vault directory")
    command.add_argument("source", type=Path)
    command = commands.add_parser("export", help="Write an explicit PLAINTEXT export to a chosen new file")
    command.add_argument("--output", required=True, type=Path)
    command.add_argument("--include-quarantine", action="store_true")
    command = commands.add_parser(
        "import-export", help="Import records from a PLAINTEXT export file into the selected project"
    )
    command.add_argument("source", type=Path)
    command = commands.add_parser(
        "config", help="Generate client snippets without editing application settings"
    )
    command.add_argument("--output", required=True, type=Path)
    command = commands.add_parser("serve", help="Run the fixed-project MCP stdio server")
    command.add_argument("--client", choices=CLIENT_LABELS, required=True)
    args = parser.parse_args(argv)
    code = 0
    try:
        if args.command == "scan":
            result, code = scan(args.source, args.adapter)
        elif args.command == "config":
            from .config import generate_configs

            result = generate_configs(args.output, args.vault, args.project)
        elif args.command == "restore":
            from .admin import restore_portable

            with restore_portable(args.source, args.vault, getpass.getpass("Backup password: ")):
                result = {"restored": True}
        elif args.command == "doctor":
            result, code = doctor(args)
        else:
            from .keys import load_key
            from .store import Vault

            key = load_key(args.vault, create=args.command in {"init", "serve"})
            with Vault(args.vault, key) as vault:
                if args.command in {"init", "status"}:
                    result = vault.status(args.project)
                elif args.command == "quarantine":
                    result = {"records": vault.quarantine_list(args.project)}
                elif args.command == "review":
                    result = vault.get(args.project, args.id, include_quarantine=True)
                elif args.command == "serve":
                    from .server import build_server

                    build_server(vault, args.project, args.client).run(transport="stdio")
                    return 0
                elif args.command == "save":
                    from .imports import sanitize

                    content, sensitive = sanitize(sys.stdin.read(100001))
                    item = vault.save(args.project, content, kind=args.kind, quarantine=sensitive)
                    result = {"id": item["id"], "revision": item["revision"], "quarantined": sensitive}
                elif args.command == "search":
                    result = {"records": vault.search(args.project, args.query, args.limit)}
                elif args.command == "import-preview":
                    from .imports import preview

                    result = preview(vault, args.source, args.adapter, args.project)
                elif args.command == "import-commit":
                    from .imports import commit

                    result = commit(vault, args.preview_id, args.project)
                elif args.command == "watch":
                    if args.interval < 5:
                        raise VaultError("minimum_watch_interval_5_seconds")
                    result = _watch(vault, args)
                elif args.command == "forget":
                    result = {"removed": vault.forget(args.project, args.id)}
                elif args.command == "confirm":
                    result = {"revision": vault.confirm(args.project, args.id)["revision"]}
                elif args.command == "release":
                    vault.release(args.project, args.id)
                    result = {"released": True}
                elif args.command == "backup":
                    from .admin import backup_portable

                    password = getpass.getpass("New backup password (12+ characters): ")
                    if password != getpass.getpass("Repeat backup password: "):
                        raise VaultError("passwords_do_not_match")
                    backup_portable(vault, args.output, password)
                    result = {"encrypted_backup_written": True}
                elif args.command == "export":
                    from .admin import export_plaintext

                    result = {
                        "plaintext_records_exported": export_plaintext(
                            vault, args.project, args.output, args.include_quarantine
                        )
                    }
                elif args.command == "import-export":
                    from .admin import import_plaintext

                    result = import_plaintext(vault, args.project, args.source)
    except (VaultError, AdapterError) as exc:
        result, code = {"error": str(exc)}, 2
    except OSError:
        result, code = {"error": "filesystem_operation_failed"}, 2
    print(
        json.dumps(result, ensure_ascii=True, sort_keys=True),
        file=sys.stderr if args.command == "serve" else sys.stdout,
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
