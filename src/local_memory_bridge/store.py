from contextlib import contextmanager
from datetime import datetime, timezone
import heapq
import json
import ntpath
from pathlib import Path
import re
import sqlite3
import threading
import unicodedata
import uuid

from .crypto import Cipher
from .errors import VaultError
from .locking import startup_lock

SCHEMA = 2
# Raise this whenever normalize() or tokens() changes, so existing vaults are reindexed on open.
INDEX = 1
KINDS = {"note", "decision", "preference", "conversation", "task", "handoff", "import_plan"}
STATUSES = {"proposed", "historical", "todo", "doing", "done", "dropped", "user-confirmed"}


def valid_timestamp(value):
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > 64:
        return False
    if "T" not in value and "t" not in value and " " not in value:
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def validate_layout(db):
    required = {
        "meta": {"k", "v"},
        "records": {"id", "scope", "rev", "payload", "fp", "origin", "quarantine"},
        "terms": {"scope", "term", "rid"},
        "history": {"rid", "rev", "payload"},
        "tombstones": {"scope", "origin"},
    }
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for name, columns in required.items():
        if name not in tables or not columns <= {
            row[1] for row in db.execute("PRAGMA table_info(" + name + ")")
        }:
            raise VaultError("incomplete_vault_schema")


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c) and c != "ـ")
    # The hamza forms of alef, alef maqsura and ta marbuta are written both ways in the same
    # text, so a word is matched whichever spelling the writer used.
    return text.translate(str.maketrans("أإآىة", "ااايه"))


def tokens(text):
    return set(re.findall(r"[^\W_]+(?:_[^\W_]+)*", normalize(text), flags=re.UNICODE))


def scope_name(project):
    if not isinstance(project, str) or not project.strip() or len(project) > 2048:
        raise VaultError("invalid_project")
    if ntpath.isabs(project):
        return ntpath.normcase(ntpath.normpath(project))
    return unicodedata.normalize("NFC", project).strip()


class Vault:
    def __init__(self, path: Path, secret: bytes):
        self.path, self.secret, self.cipher = Path(path), secret, Cipher(secret)
        self.path.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        with startup_lock(self.path):
            self._open()

    def _open(self):
        self.db = sqlite3.connect(
            self.path / "memory.db", timeout=15, isolation_level=None, check_same_thread=False
        )
        try:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, SCHEMA):
                raise VaultError("unsupported_schema")
            if version in (1, SCHEMA):
                validate_layout(self.db)
            if version == 1:
                check = self.db.execute("SELECT v FROM meta WHERE k='check'").fetchone()
                if not check or self.cipher.open(check[0], b"lmb-check-v1") != {"schema": 1}:
                    raise VaultError("authentication_failed")
                self.backup(self.path / ("pre-v2-" + uuid.uuid4().hex + ".backup"))
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA temp_store=MEMORY")
            self.db.execute("PRAGMA journal_mode=WAL")
            with self.transaction():
                version = self.db.execute("PRAGMA user_version").fetchone()[0]
                tables = self.db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                if version == 0 and tables:
                    raise VaultError("unrecognized_database")
                self.db.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v BLOB NOT NULL)")
                check = self.db.execute("SELECT v FROM meta WHERE k='check'").fetchone()
                if check:
                    if self.cipher.open(check[0], b"lmb-check-v1") != {"schema": version}:
                        raise VaultError("authentication_failed")
                else:
                    if version != 0:
                        raise VaultError("missing_integrity_marker")
                    self.db.execute(
                        "INSERT INTO meta VALUES('check',?)",
                        (self.cipher.seal({"schema": SCHEMA}, b"lmb-check-v1"),),
                    )
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,scope BLOB NOT NULL,rev INTEGER NOT NULL,payload BLOB NOT NULL,fp BLOB UNIQUE,origin BLOB NOT NULL,quarantine INTEGER NOT NULL)"
                )
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS terms(scope BLOB,term BLOB,rid TEXT REFERENCES records(id) ON DELETE CASCADE,PRIMARY KEY(scope,term,rid))"
                )
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS history(rid TEXT REFERENCES records(id) ON DELETE CASCADE,rev INTEGER,payload BLOB,PRIMARY KEY(rid,rev))"
                )
                self.db.execute(
                    "CREATE TABLE IF NOT EXISTS tombstones(scope BLOB,origin BLOB,PRIMARY KEY(scope,origin))"
                )
                if version == 1:
                    for rid, scope, rev, payload, quarantine in self.db.execute(
                        "SELECT id,scope,rev,payload,quarantine FROM records"
                    ).fetchall():
                        item = self.cipher.open(payload, self._aad(rid, rev, scope))
                        item["quarantined"] = bool(quarantine)
                        self.db.execute(
                            "UPDATE records SET payload=? WHERE id=?",
                            (self.cipher.seal(item, self._aad(rid, rev, scope)), rid),
                        )
                    self.db.execute(
                        "UPDATE meta SET v=? WHERE k='check'",
                        (self.cipher.seal({"schema": SCHEMA}, b"lmb-check-v1"),),
                    )
                self._reindex()
                self.db.execute(f"PRAGMA user_version={SCHEMA}")
        except Exception:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        with self.lock:
            nested = self.db.in_transaction
            if not nested:
                self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
                if not nested:
                    self.db.commit()
            except BaseException:
                if not nested:
                    self.db.rollback()
                raise

    def scope(self, project):
        return self.cipher.digest("project", scope_name(project))

    @staticmethod
    def _aad(rid, revision, scope):
        return b"lmb/record/v1\0" + rid.encode() + b"\0" + str(revision).encode() + b"\0" + scope

    def _read(self, row):
        rid, scope, revision, payload = row[:4]
        record = self.cipher.open(payload, self._aad(rid, revision, scope))
        if len(row) < 5 or record.get("quarantined") is not bool(row[4]):
            raise VaultError("authentication_failed")
        return {**record, "id": rid, "revision": revision}

    def get(self, project, rid, *, include_quarantine=False):
        with self.lock:
            row = self.db.execute(
                "SELECT id,scope,rev,payload,quarantine FROM records WHERE id=? AND scope=?",
                (rid, self.scope(project)),
            ).fetchone()
            if row is None or (row[4] and not include_quarantine):
                raise VaultError("record_unavailable")
            return self._read(row)

    def _reindex(self):
        """Rebuild search terms written under older normalization rules, inside the open transaction."""
        row = self.db.execute("SELECT v FROM meta WHERE k='index'").fetchone()
        if row and self.cipher.open(row[0], b"lmb-index-v1").get("index") == INDEX:
            return
        self.db.execute("DELETE FROM terms")
        for (rid,) in self.db.execute("SELECT id FROM records WHERE quarantine=0").fetchall():
            row = self.db.execute(
                "SELECT id,scope,rev,payload,quarantine FROM records WHERE id=?", (rid,)
            ).fetchone()
            try:
                record = self._read(row)
            except VaultError:
                # Reading this record already fails explicitly; it must not lock every other one.
                continue
            self._add_terms(row[1], rid, record["content"], record["kind"] == "import_plan")
        self.db.execute(
            "INSERT OR REPLACE INTO meta VALUES('index',?)",
            (self.cipher.seal({"index": INDEX}, b"lmb-index-v1"),),
        )

    def _terms(self, scope, rid, content, quarantine):
        self.db.execute("DELETE FROM terms WHERE rid=?", (rid,))
        self._add_terms(scope, rid, content, quarantine)

    def _add_terms(self, scope, rid, content, quarantine):
        if not quarantine:
            self.db.executemany(
                "INSERT INTO terms VALUES(?,?,?)",
                [
                    (scope, self.cipher.digest("term", scope.hex() + "\0" + word), rid)
                    for word in tokens(content)
                ],
            )

    def save(
        self,
        project,
        content,
        *,
        kind="note",
        client="cli",
        fingerprint=None,
        origin=None,
        quarantine=False,
        evidence_ids=None,
        supersedes=None,
        meta=None,
        created_at=None,
        status=None,
    ):
        if kind not in KINDS or not isinstance(content, str) or not content.strip() or len(content) > 100000:
            raise VaultError("invalid_record")
        if created_at is not None and not valid_timestamp(created_at):
            raise VaultError("invalid_record")
        if status is not None and status not in STATUSES:
            raise VaultError("invalid_status")
        scope = self.scope(project)
        rid = str(uuid.uuid4())
        evidence = list(dict.fromkeys([*(evidence_ids or []), *([supersedes] if supersedes else [])]))
        with self.transaction():
            for item in evidence:
                self.get(project, item)
            fp = self.cipher.digest("fingerprint", scope.hex() + "\0" + fingerprint) if fingerprint else None
            origin_hash = self.cipher.digest("origin", scope.hex() + "\0" + (origin or rid))
            if self.db.execute(
                "SELECT 1 FROM tombstones WHERE scope=? AND origin=?", (scope, origin_hash)
            ).fetchone():
                return None
            if fp:
                old = self.db.execute("SELECT id FROM records WHERE fp=?", (fp,)).fetchone()
                if old:
                    return self.get(project, old[0], include_quarantine=True)
            record = {
                "project": scope_name(project),
                "content": content,
                "kind": kind,
                "client": client,
                "status": (
                    status if status is not None else ("historical" if kind == "conversation" else "proposed")
                ),
                "evidence_ids": evidence,
                "supersedes": supersedes,
                "meta": meta or {},
                "created_at": created_at
                if created_at is not None
                else datetime.now(timezone.utc).isoformat(),
                "quarantined": bool(quarantine),
            }
            if len(json.dumps(record).encode()) > 1024 * 1024:
                raise VaultError("record_metadata_limit")
            encrypted = self.cipher.seal(record, self._aad(rid, 1, scope))
            self.db.execute(
                "INSERT INTO records VALUES(?,?,1,?,?,?,?)",
                (rid, scope, encrypted, fp, origin_hash, int(quarantine)),
            )
            self._terms(scope, rid, content, quarantine or kind == "import_plan")
            return {**record, "id": rid, "revision": 1}

    def search(self, project, query, limit=5, kinds=None):
        """Whole-word AND search, with a marked relaxed pass when the strict one finds nothing.

        A strict hit is returned exactly as it always was. When every query word had to match and
        nothing did, the same words are matched one by one, and those results carry
        ``match: "relaxed"`` with ``matched_terms`` and ``query_terms`` so a caller can tell a
        fallback from a real hit instead of concluding there is no memory.
        """
        words = tokens(query)
        if not words or len(words) > 30 or len(query) > 2048 or not 1 <= limit <= 20:
            raise VaultError("invalid_query_or_limit")
        scope = self.scope(project)
        terms = [self.cipher.digest("term", scope.hex() + "\0" + word) for word in words]
        with self.lock:
            result = self._search_terms(scope, terms, kinds, limit, strict=True)
            if not result and len(terms) > 1:
                result = self._search_terms(scope, terms, kinds, limit, strict=False)
            return result

    def _search_terms(self, scope, terms, kinds, limit, *, strict):
        placeholders = ",".join("?" for _ in terms)
        having = "HAVING COUNT(DISTINCT term)=?" if strict else "HAVING COUNT(DISTINCT term)>=1"
        params = [scope, *terms, *([len(terms)] if strict else []), scope]
        rows = self.db.execute(
            f"""SELECT r.id,r.scope,r.rev,r.payload,r.quarantine,m.hits
                FROM (SELECT rid, COUNT(DISTINCT term) AS hits FROM terms
                      WHERE scope=? AND term IN ({placeholders}) GROUP BY rid {having}) AS m
                JOIN records AS r ON r.id=m.rid AND r.scope=?""",
            params,
        ).fetchall()

        if not rows:
            return []

        def candidates():
            for row in rows:
                if row[4]:
                    raise VaultError("record_unavailable")
                item = self._read(row[:5])
                if kinds and item["kind"] not in kinds:
                    continue
                if not strict:
                    item["match"] = "relaxed"
                    item["matched_terms"] = row[5]
                    item["query_terms"] = len(terms)
                yield item

        # The supersede links live in the encrypted payloads, so the map is needed before
        # ranking, not after: a record that another one replaced ranks after it within its
        # kind, so the limit cannot truncate the current record away and leave only the
        # decision it replaced.
        superseded = self._superseded_map(scope, None)

        # Kind and creation time are encrypted, so rank every match before applying
        # the limit. Retain only the best results in memory, with IDs breaking ties.
        # A relaxed pass keeps matched_terms first, so a better partial match still wins.
        def rank(item):
            return (
                0 if strict else -item["matched_terms"],
                item["kind"] != "decision",
                item["id"] in superseded,
                item["created_at"],
                item["id"],
            )

        result = heapq.nsmallest(limit, candidates(), key=rank)
        for item in result:
            item["content_length"] = len(item["content"])
            item["content"] = item["content"][:1200]
            if item["id"] in superseded:
                item["superseded_by"] = superseded[item["id"]]
        return result

    def _superseded_map(self, scope, rids=None):
        """Map each returned record id to the id of the record that supersedes it.

        ``rids`` of ``None`` returns every superseded record in the scope, which ranking
        needs before it knows which records the limit will keep.

        A supersede link lives inside the encrypted payload of the newer record, so the
        first search in a write-free stretch decrypts the project's records once and the
        result is reused until this connection writes or another connection commits. A quarantined record never
        marks another record as superseded, and when several records supersede the same
        one the newest wins.
        """
        # total_changes only counts writes made through this connection, so a record
        # saved by another Vault on the same file (one MCP server per client) would not
        # invalidate the cache. data_version changes whenever another connection commits.
        key = (self.db.total_changes, self.db.execute("PRAGMA data_version").fetchone()[0], scope)
        cached = getattr(self, "_superseded_cache", None)
        if cached is None or cached[0] != key:
            found = {}
            for rid, rev, payload in self.db.execute(
                "SELECT id,rev,payload FROM records WHERE scope=? AND quarantine=0", (scope,)
            ).fetchall():
                try:
                    record = self.cipher.open(payload, self._aad(rid, rev, scope))
                except VaultError:
                    # A damaged record must not take search down with it. It cannot
                    # mark anything as superseded, so skip it and keep going.
                    continue
                target = record.get("supersedes")
                if not target or target == rid:
                    continue
                created = str(record.get("created_at", ""))
                if target not in found or created > found[target][0]:
                    found[target] = (created, rid)
            cached = (key, {target: rid for target, (_, rid) in found.items()})
            self._superseded_cache = cached
        full = cached[1]
        if rids is None:
            return dict(full)
        return {rid: full[rid] for rid in rids if rid in full}

    def update(
        self,
        project,
        rid,
        content,
        *,
        expected_revision,
        status=None,
        evidence_ids=None,
        quarantine=None,
        client=None,
    ):
        """Rewrite a record, keeping its client label unless the writer names itself.

        A handoff or task is updated by whichever assistant continues the work, so the
        label has to follow the writer: passing ``client`` sets it, and the user-side
        calls (confirm, release) leave it alone.
        """
        if not isinstance(content, str) or not content.strip() or len(content) > 100000:
            raise VaultError("invalid_record")
        with self.transaction():
            record = self.get(project, rid, include_quarantine=True)
            if record["revision"] != expected_revision:
                raise VaultError("revision_conflict")
            row = self.db.execute(
                "SELECT scope,payload,quarantine FROM records WHERE id=?", (rid,)
            ).fetchone()
            scope, old, old_quarantine = row
            quarantine = old_quarantine if quarantine is None else bool(quarantine)
            self.db.execute("INSERT INTO history VALUES(?,?,?)", (rid, expected_revision, old))
            payload = {k: v for k, v in record.items() if k not in {"id", "revision"}}
            payload["content"] = content
            payload["quarantined"] = bool(quarantine)
            if client is not None:
                payload["client"] = client
            if evidence_ids is not None:
                for evidence in evidence_ids:
                    self.get(project, evidence)
                payload["evidence_ids"] = list(dict.fromkeys([*payload["evidence_ids"], *evidence_ids]))
            if status is not None:
                if status not in {"todo", "doing", "done", "dropped", "user-confirmed"}:
                    raise VaultError("invalid_status")
                payload["status"] = status
            rev = expected_revision + 1
            self.db.execute(
                "UPDATE records SET rev=?,payload=?,quarantine=? WHERE id=?",
                (rev, self.cipher.seal(payload, self._aad(rid, rev, scope)), int(quarantine), rid),
            )
            self._terms(scope, rid, content, quarantine or payload["kind"] == "import_plan")
            return {**payload, "id": rid, "revision": rev}

    def list_kind(self, project, kind, limit=50):
        with self.lock:
            ids = self.db.execute(
                "SELECT id FROM records WHERE scope=? AND quarantine=0 ORDER BY rowid DESC",
                (self.scope(project),),
            ).fetchall()
            result = []
            for (rid,) in ids:
                item = self.get(project, rid)
                if item["kind"] == kind:
                    result.append(item)
                    if len(result) >= limit:
                        break
            return result

    def iter_records(self, project, *, include_quarantine=False):
        with self.lock:
            cursor = self.db.execute(
                "SELECT id,scope,rev,payload,quarantine FROM records WHERE scope=? ORDER BY rowid",
                (self.scope(project),),
            )
            for row in cursor:
                if include_quarantine or not row[4]:
                    yield self._read(row)

    def quarantine_list(self, project, limit=100):
        with self.lock:
            rows = self.db.execute(
                "SELECT id,scope,rev,payload,quarantine FROM records WHERE scope=? AND quarantine=1 ORDER BY rowid DESC",
                (self.scope(project),),
            )
            result = []
            for row in rows:
                item = self._read(row)
                if item["kind"] != "import_plan":
                    result.append({k: item[k] for k in ("id", "kind", "client", "revision")})
                if len(result) >= limit:
                    break
            return result

    def release(self, project, rid):
        with self.transaction():
            record = self.get(project, rid, include_quarantine=True)
            self.update(
                project, rid, record["content"], expected_revision=record["revision"], quarantine=False
            )

    def confirm(self, project, rid):
        item = self.get(project, rid)
        return self.update(
            project, rid, item["content"], expected_revision=item["revision"], status="user-confirmed"
        )

    def _forget_plan(self, project, rid):
        """Compute the existing scoped deletion closure, including quarantined records."""
        self.get(project, rid, include_quarantine=True)
        scope = self.scope(project)
        rows = self.db.execute("SELECT id,origin FROM records WHERE scope=?", (scope,)).fetchall()
        records = {}
        for candidate, origin in rows:
            record = self.get(project, candidate, include_quarantine=True)
            # Keep only metadata used by the closure; do not retain decrypted
            # contents for the whole project.
            records[candidate] = (record["kind"], record["evidence_ids"], origin)
        remove = {rid}
        changed = True
        while changed:
            changed = False
            for candidate, (_, evidence, _) in records.items():
                if candidate not in remove and remove.intersection(evidence):
                    remove.add(candidate)
                    changed = True
        return {candidate: (records[candidate][0], records[candidate][2]) for candidate in sorted(remove)}

    @classmethod
    def preview_forget(cls, path, secret, project, rid):
        """Read an authenticated SQLite snapshot without opening/migrating the live vault."""
        from .adapters import sqlite_snapshot

        path = Path(path)
        # A rollback journal may contain recovery state. Do not attempt recovery
        # or treat an immutable read of an interrupted transaction as authoritative.
        if (path / "memory.db-journal").exists():
            raise VaultError("forget_preview_unavailable")
        try:
            with sqlite_snapshot(path / "memory.db") as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 1:
                    raise VaultError("forget_preview_requires_migration")
                if version != SCHEMA:
                    raise VaultError("unsupported_schema")
                validate_layout(db)
                snapshot = cls.__new__(cls)
                snapshot.path, snapshot.secret, snapshot.cipher = path, secret, Cipher(secret)
                snapshot.lock, snapshot.db = threading.RLock(), db
                check = db.execute("SELECT v FROM meta WHERE k='check'").fetchone()
                if not check or snapshot.cipher.open(check[0], b"lmb-check-v1") != {"schema": SCHEMA}:
                    raise VaultError("authentication_failed")
                plan = snapshot._forget_plan(project, rid)
                if any(kind not in KINDS for kind, _ in plan.values()):
                    raise VaultError("invalid_record")
                return [{"id": candidate, "kind": kind} for candidate, (kind, _) in plan.items()]
        except sqlite3.Error as exc:
            raise VaultError("forget_preview_unavailable") from exc

    def forget(self, project, rid, *, expected_ids=None):
        with self.transaction():
            plan = self._forget_plan(project, rid)
            # Recompute under BEGIN IMMEDIATE, before any tombstone or DELETE.
            # IDs, not a count, are compared because a concurrent replacement
            # can leave the number of affected records unchanged.
            if expected_ids is not None and set(plan) != set(expected_ids):
                raise VaultError("forget_preview_changed")
            scope = self.scope(project)
            for candidate, (_, origin) in plan.items():
                self.db.execute("INSERT OR IGNORE INTO tombstones VALUES(?,?)", (scope, origin))
                self.db.execute("DELETE FROM records WHERE id=?", (candidate,))
            return len(plan)

    def status(self, project):
        with self.lock:
            total, quarantined = self.db.execute(
                "SELECT COUNT(*),COALESCE(SUM(quarantine),0) FROM records WHERE scope=?",
                (self.scope(project),),
            ).fetchone()
            return {
                "schema": SCHEMA,
                "records": total,
                "quarantined": quarantined,
                "search": "whole-word",
                "network_listener": False,
            }

    def backup(self, target):
        target = Path(target)
        if target.exists():
            raise VaultError("backup_target_exists")
        with self.lock:
            backup = sqlite3.connect(":memory:")
            try:
                self.db.backup(backup)
                data = backup.serialize()
            finally:
                backup.close()
        with target.open("xb") as stream:
            stream.write(data)

    def serialized(self):
        with self.lock:
            copy = sqlite3.connect(":memory:")
            try:
                self.db.backup(copy)
                return copy.serialize()
            finally:
                copy.close()
