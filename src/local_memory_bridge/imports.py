"""Preview-selected, encrypted, idempotent history import. No raw-text diagnostics."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from .adapters import ADAPTER_VERSION, AdapterError, MAX_INPUT, read_messages
from .errors import VaultError

_KEYS = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}|AKIA[A-Z0-9]{16}"
    r"|xox[bpras]-[A-Za-z0-9-]{10,}"
    r"|(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|AIza[A-Za-z0-9_-]{20,}"
    r"|glpat-[A-Za-z0-9_-]{16,}"
    r"|npm_[A-Za-z0-9]{16,})\b"
)
# A name may carry a prefix (DB_PASSWORD, client_secret, dbPassword). The prefix itself is not
# matched, only checked, so long underscore-separated input cannot cause quadratic scanning.
_NAME = (
    r"(?:(?:(?<![^\W_])|(?-i:(?<=[a-z0-9])(?=[A-Z])))"
    r"(?:api[_-]?key|(?:secret[_-]?)?access[_-]?key|(?:secret|private)[_-]?key"
    r"|password|passwd|(?:access[_-]?)?token|secret|pin)\b"
    r"|كلم[ةه]\s*(?:السر|المرور)|(?:الرقم|الرمز)\s*السري|باس\s?ورد)"
)
_ASSIGN = re.compile(
    r"(?i)(?P<prefix>"
    + _NAME
    + r"""["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*(?:"|$)|'(?:\\.|[^'\\])*(?:'|$)|[^\r\n,;}\]]+)"""
)
# Greedy up to the last @ before a slash, because an unescaped password may itself contain @.
_URL = re.compile(r"""(?P<prefix>://[^\s/:@"'<>]{0,256}:)[^\s/"'<>]{1,1024}@""")
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)
_MEDICAL = re.compile(r"(?i)\b(patient|mrn|diagnosis|medical record)\b|مريض|مرضى|تشخيص|رقم\s*ملف")


def sanitize(text):
    cleaned = _PEM.sub("[REDACTED PRIVATE KEY]", text)
    cleaned = _KEYS.sub("[REDACTED]", cleaned)
    cleaned = _ASSIGN.sub(lambda m: m.group("prefix") + '"[REDACTED]"', cleaned)
    cleaned = _URL.sub(lambda m: m.group("prefix") + "[REDACTED]@", cleaned)
    cleaned = _BEARER.sub("Bearer [REDACTED]", cleaned)
    return cleaned, cleaned != text or bool(_MEDICAL.search(text))


def _fingerprint(path, adapter):
    paths = [path]
    if adapter == "antigravity":
        paths.append(Path(str(path) + "-wal"))
    result = []
    for item in paths:
        if not item.exists():
            result.append(None)
            continue
        if item.is_symlink() or item.stat().st_size > MAX_INPUT:
            raise VaultError("source_unavailable_or_too_large")
        digest = hashlib.sha256()
        with item.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        result.append(digest.hexdigest())
    return result


def _selected(roots, adapter):
    suffixes = (".db",) if adapter == "antigravity" else (".jsonl", ".jsonl.zst")
    selected = {}
    for raw in roots:
        raw = Path(raw)
        if raw.is_symlink():
            raise VaultError("source_symlink_not_allowed")
        root = raw.resolve()
        if not root.exists():
            raise VaultError("source_unavailable")
        for path in [root] if root.is_file() else root.rglob("*"):
            if not path.is_file() or not path.name.endswith(suffixes):
                continue
            if path.is_symlink() or (root.is_dir() and not path.resolve().is_relative_to(root)):
                raise VaultError("source_outside_selected_root")
            selected[str(path.resolve())] = path.resolve()
            if len(selected) > 1000:
                raise VaultError("source_file_limit")
    if not selected:
        raise VaultError("no_matching_sources")
    if sum(p.stat().st_size for p in selected.values()) > 2 * 1024**3:
        raise VaultError("source_batch_limit")
    return [selected[k] for k in sorted(selected)]


def preview(vault, roots, adapter, project):
    if adapter not in {"antigravity", "codex", "claude", "common"}:
        raise VaultError("unknown_adapter")
    report = {
        "adapter": adapter,
        "selected_files": 0,
        "readable_files": 0,
        "failed_files": 0,
        "messages": 0,
        "quarantined": 0,
        "errors": {},
    }
    files = []
    errors = Counter()
    for path in _selected(roots, adapter):
        report["selected_files"] += 1
        try:
            before = _fingerprint(path, adapter)
            count = quarantined = 0
            for message in read_messages(path, adapter):
                if len(message["content"]) > 100000:
                    raise VaultError("record_size_limit")
                _, sensitive = sanitize(message["content"])
                count += 1
                quarantined += sensitive
            if _fingerprint(path, adapter) != before:
                raise VaultError("source_changed_during_preview")
            files.append({"path": str(path), "fingerprint": before, "messages": count})
            report["readable_files"] += 1
            report["messages"] += count
            report["quarantined"] += quarantined
        except (AdapterError, VaultError) as exc:
            errors[str(exc)] += 1
            report["failed_files"] += 1
        except OSError:
            errors["source_unreadable"] += 1
            report["failed_files"] += 1
    report["errors"] = dict(errors)
    plan = {"adapter": adapter, "adapter_version": ADAPTER_VERSION, "files": files, "report": report}
    saved = vault.save(
        project, "Selected history import preview", kind="import_plan", quarantine=True, meta={"plan": plan}
    )
    return {**report, "preview_id": saved["id"]}


def commit(vault, preview_id, project):
    saved = vault.get(project, preview_id, include_quarantine=True)
    if saved["kind"] != "import_plan":
        raise VaultError("not_an_import_preview")
    plan = saved["meta"]["plan"]
    if plan["adapter_version"] != ADAPTER_VERSION:
        raise VaultError("preview_adapter_changed")
    try:
        for entry in plan["files"]:
            if _fingerprint(Path(entry["path"]), plan["adapter"]) != entry["fingerprint"]:
                raise VaultError("source_changed_requires_fresh_preview")
    except OSError as exc:
        raise VaultError("source_changed_requires_fresh_preview") from exc
    result = {
        "imported": 0,
        "duplicates": 0,
        "forgotten": 0,
        "quarantined": 0,
        "failed_files": plan["report"]["failed_files"],
    }
    for entry in plan["files"]:
        path = Path(entry["path"])
        local = Counter()
        with vault.transaction():
            for message in read_messages(path, plan["adapter"]):
                text, sensitive = sanitize(message["content"])
                identity = json.dumps(
                    [message["source"], message["conversation"], message["message"]], ensure_ascii=False
                )
                fingerprint = identity + "\0" + hashlib.sha256(text.encode()).hexdigest()
                old_count = vault.db.execute("SELECT COUNT(*) FROM records").fetchone()[0]
                item = vault.save(
                    project,
                    text,
                    kind="conversation",
                    client=message["source"],
                    fingerprint=fingerprint,
                    origin=identity,
                    quarantine=sensitive,
                    meta={
                        **{k: v for k, v in message.items() if k != "content"},
                        "path": str(path),
                        "adapter_version": ADAPTER_VERSION,
                    },
                )
                if item is None:
                    local["forgotten"] += 1
                elif vault.db.execute("SELECT COUNT(*) FROM records").fetchone()[0] == old_count:
                    local["duplicates"] += 1
                else:
                    local["imported"] += 1
                    local["quarantined"] += sensitive
            if _fingerprint(path, plan["adapter"]) != entry["fingerprint"]:
                raise VaultError("source_changed_during_import")
        for key, value in local.items():
            result[key] += value
    return result
