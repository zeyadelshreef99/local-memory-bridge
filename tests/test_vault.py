from concurrent.futures import ProcessPoolExecutor
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from local_memory_bridge.store import Vault, VaultError
from local_memory_bridge.keys import load_key


def worker_write(args):
    path, secret, number = args
    with Vault(Path(path), secret) as vault:
        return vault.save("project", f"worker {number}", client="worker")["id"]


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.secret = os.urandom(32)
        self.v = Vault(self.root, self.secret)

    def tearDown(self):
        self.v.close()
        self.tmp.cleanup()

    def test_restart_scopes_arabic_and_encrypted_storage(self):
        marker = "UNIQUE_SECRET_MARKER_123456"
        item = self.v.save("project", f"إِعداد قاعدة البيانات {marker}", client="codex")
        self.v.save("other", "قاعدة البيانات", client="claude")
        self.assertEqual(self.v.search("project", "اعداد قاعدة")[0]["id"], item["id"])
        self.assertEqual(self.v.search("project", "missing"), [])
        self.assertEqual(self.v.search("other", marker), [])
        with self.assertRaises(VaultError):
            self.v.get("other", item["id"])
        self.v.backup(self.root / "safe.backup")
        for path in self.root.iterdir():
            if path.is_file():
                self.assertNotIn(marker.encode(), path.read_bytes())
                self.assertNotIn("قاعدة".encode(), path.read_bytes())
                self.assertNotIn(self.secret, path.read_bytes())
        self.v.close()
        self.v = Vault(self.root, self.secret)
        self.assertEqual(self.v.get("project", item["id"])["content"].split()[-1], marker)

    def test_tampering_and_wrong_key_fail_closed(self):
        item = self.v.save("p", "protected")
        with self.assertRaises(VaultError):
            Vault(self.root, os.urandom(32))
        db = sqlite3.connect(self.root / "memory.db")
        db.execute("UPDATE records SET payload=? WHERE id=?", (b"tampered", item["id"]))
        db.commit()
        db.close()
        with self.assertRaises(VaultError):
            self.v.get("p", item["id"])

    def test_cas_conflicts_and_history(self):
        item = self.v.save("p", "first", kind="task")
        update = self.v.update("p", item["id"], "second", expected_revision=1)
        self.assertEqual(update["revision"], 2)
        with self.assertRaises(VaultError):
            self.v.update("p", item["id"], "stale", expected_revision=1)
        self.assertEqual(self.v.get("p", item["id"])["content"], "second")

    def test_quarantine_get_and_search_do_not_leak(self):
        item = self.v.save("p", "QUARANTINED_ONLY", quarantine=True)
        self.assertEqual(self.v.search("p", "QUARANTINED_ONLY"), [])
        with self.assertRaises(VaultError):
            self.v.get("p", item["id"])
        self.v.release("p", item["id"])
        self.assertEqual(self.v.search("p", "QUARANTINED_ONLY")[0]["id"], item["id"])

    def test_forget_removes_derivatives_and_blocks_reimport(self):
        original = self.v.save("p", "base secret", fingerprint="one", origin="source-1")
        derived = self.v.save("p", "summary", evidence_ids=[original["id"]])
        self.v.forget("p", original["id"])
        for rid in [original["id"], derived["id"]]:
            with self.assertRaises(VaultError):
                self.v.get("p", rid)
        self.assertIsNone(self.v.save("p", "base secret edited", fingerprint="two", origin="source-1"))

    def test_duplicate_fingerprint_and_transaction_rollback(self):
        a = self.v.save("p", "same", fingerprint="fp")
        b = self.v.save("p", "same", fingerprint="fp")
        self.assertEqual(a["id"], b["id"])
        with self.assertRaises(RuntimeError):
            with self.v.transaction():
                self.v.save("p", "ROLLBACK_MARKER")
                raise RuntimeError("interrupted")
        self.assertEqual(self.v.search("p", "ROLLBACK_MARKER"), [])

    def test_input_validation_and_scope_of_evidence(self):
        item = self.v.save("private", "evidence")
        with self.assertRaises(VaultError):
            self.v.save("p", "cross scope", evidence_ids=[item["id"]])
        for content in ("", "x" * 100001):
            with self.assertRaises(VaultError):
                self.v.save("p", content)
        with self.assertRaises(VaultError):
            self.v.search("p", "!!!")
        with self.assertRaises(VaultError):
            self.v.search("p", "word", limit=1000)

    def test_multi_process_writers(self):
        with ProcessPoolExecutor(max_workers=3) as pool:
            ids = list(pool.map(worker_write, [(str(self.root), self.secret, i) for i in range(9)]))
        self.assertEqual(len(set(ids)), 9)
        self.assertEqual(len(self.v.search("project", "worker", limit=20)), 9)

    def test_newer_schema_refuses_writes(self):
        self.v.close()
        db = sqlite3.connect(self.root / "memory.db")
        db.execute("PRAGMA user_version=99")
        db.close()
        with self.assertRaises(VaultError):
            Vault(self.root, self.secret)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI integration")
    def test_dpapi_key_survives_reopen_and_missing_key_is_not_recreated(self):
        root = self.root / "dpapi"
        key = load_key(root, create=True)
        self.assertEqual(load_key(root), key)
        self.assertNotIn(key, (root / "vault.key").read_bytes())
        with Vault(root, key):
            pass
        (root / "vault.key").unlink()
        with self.assertRaises(VaultError):
            load_key(root, create=True)


if __name__ == "__main__":
    unittest.main()


class SearchFallbackTests(unittest.TestCase):
    """A strict whole-word AND miss falls back to a relaxed, clearly marked match."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.v = Vault(Path(self.tmp.name), os.urandom(32))

    def tearDown(self):
        self.v.close()
        self.tmp.cleanup()

    def test_strict_hit_is_unchanged_and_never_mixes_with_relaxed_results(self):
        wanted = self.v.save("p", "SQLite for the demo cache layer", kind="decision")
        self.v.save("p", "demo notes", kind="note")
        results = self.v.search("p", "demo cache layer")
        self.assertEqual([r["id"] for r in results], [wanted["id"]])
        self.assertNotIn("match", results[0], "a strict hit carries no fallback marker")
        self.assertNotIn("matched_terms", results[0])

    def test_strict_miss_falls_back_and_marks_the_result(self):
        record = self.v.save("p", "SQLite for the demo cache", kind="decision")
        results = self.v.search("p", "demo cache layer")
        self.assertEqual([r["id"] for r in results], [record["id"]])
        self.assertEqual(results[0]["match"], "relaxed")
        self.assertEqual(results[0]["matched_terms"], 2)
        self.assertEqual(results[0]["query_terms"], 3)

    def test_total_miss_returns_nothing(self):
        self.v.save("p", "SQLite for the demo cache", kind="decision")
        self.assertEqual(self.v.search("p", "unrelated words entirely"), [])

    def test_relaxed_results_put_more_matching_terms_first(self):
        one = self.v.save("p", "cache warming notes", kind="note")
        two = self.v.save("p", "demo cache server", kind="note")
        results = self.v.search("p", "demo cache layer")
        self.assertEqual([r["id"] for r in results], [two["id"], one["id"]])
        self.assertEqual([r["matched_terms"] for r in results], [2, 1])

    def test_a_single_word_query_has_no_fallback(self):
        self.v.save("p", "cache warming notes", kind="note")
        self.assertEqual(self.v.search("p", "demo"), [])


class SupersededMarkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.secret = os.urandom(32)
        self.v = Vault(Path(self.tmp.name), self.secret)

    def tearDown(self):
        self.v.close()
        self.tmp.cleanup()

    def test_search_marks_a_superseded_record_and_leaves_the_successor_alone(self):
        old = self.v.save("p", "deploy target staging cluster", client="codex")
        new = self.v.save(
            "p", "deploy target production cluster", kind="decision", client="claude", supersedes=old["id"]
        )
        found = {item["id"]: item for item in self.v.search("p", "deploy cluster")}
        self.assertEqual(found[old["id"]]["superseded_by"], new["id"])
        self.assertNotIn("superseded_by", found[new["id"]])

    def test_the_newest_successor_wins(self):
        old = self.v.save("p", "cache layer choice", client="codex")
        self.v.save(
            "p",
            "cache layer choice v2",
            client="codex",
            supersedes=old["id"],
            created_at="2026-01-01T00:00:00+00:00",
        )
        newest = self.v.save(
            "p",
            "cache layer choice v3",
            client="codex",
            supersedes=old["id"],
            created_at="2026-02-01T00:00:00+00:00",
        )
        found = {item["id"]: item for item in self.v.search("p", "cache layer")}
        self.assertEqual(found[old["id"]]["superseded_by"], newest["id"])

    def test_a_quarantined_successor_does_not_mark_anything(self):
        old = self.v.save("p", "rollback plan alpha", client="codex")
        self.v.save("p", "rollback plan alpha secret", client="codex", supersedes=old["id"], quarantine=True)
        found = {item["id"]: item for item in self.v.search("p", "rollback plan")}
        self.assertNotIn("superseded_by", found[old["id"]])

    def test_a_successor_saved_by_another_connection_is_seen(self):
        from local_memory_bridge.store import Vault

        old = self.v.save("p", "deploy target staging cluster", client="codex")
        self.assertEqual(self.v.search("p", "deploy cluster")[0]["id"], old["id"])
        self.assertNotIn("superseded_by", self.v.search("p", "deploy cluster")[0])

        with Vault(Path(self.tmp.name), self.secret) as other:
            new = other.save(
                "p",
                "deploy target production cluster",
                kind="decision",
                client="claude",
                supersedes=old["id"],
            )

        found = {item["id"]: item for item in self.v.search("p", "deploy cluster")}
        self.assertEqual(found[old["id"]].get("superseded_by"), new["id"])

    def test_a_damaged_record_does_not_break_search(self):
        first = self.v.save("p", "deploy target staging cluster", client="codex")
        second = self.v.save("p", "deploy notes for the staging cluster", client="codex")
        other = self.v.save("p", "unrelated note about cats", client="codex")
        self.v.close()

        db = sqlite3.connect(Path(self.tmp.name) / "memory.db")
        with db:
            db.execute("UPDATE records SET payload=zeroblob(64) WHERE id=?", (other["id"],))
        db.close()

        self.v = Vault(Path(self.tmp.name), self.secret)
        found = {item["id"] for item in self.v.search("p", "deploy cluster")}
        self.assertEqual(found, {first["id"], second["id"]})

    def test_a_current_record_ranks_before_the_one_it_replaced(self):
        old = self.v.save(
            "p",
            "deploy target staging cluster",
            client="codex",
            created_at="2026-01-01T00:00:00+00:00",
        )
        new = self.v.save(
            "p",
            "deploy target production cluster",
            client="codex",
            created_at="2026-01-02T00:00:00+00:00",
            supersedes=old["id"],
        )
        self.assertEqual([item["id"] for item in self.v.search("p", "deploy cluster", limit=1)], [new["id"]])
        both = self.v.search("p", "deploy cluster", limit=2)
        self.assertEqual([item["id"] for item in both], [new["id"], old["id"]])
        self.assertEqual(both[1]["superseded_by"], new["id"])

    def test_a_relaxed_search_still_ranks_by_matched_terms(self):
        old = self.v.save("p", "deploy cluster staging", client="codex")
        self.v.save("p", "deploy notes", client="codex", supersedes=old["id"])
        found = self.v.search("p", "deploy cluster staging rollout")
        self.assertEqual(found[0]["id"], old["id"])
        self.assertEqual(found[0]["matched_terms"], 3)

    def test_an_update_sets_the_client_that_wrote_the_new_revision(self):
        item = self.v.save("p", "first handoff", kind="handoff", client="claude")
        self.v.update("p", item["id"], "second handoff", expected_revision=1, client="codex")
        self.assertEqual(self.v.get("p", item["id"])["client"], "codex")

    def test_an_update_without_a_client_keeps_the_one_it_had(self):
        item = self.v.save("p", "a note", client="claude")
        self.v.update("p", item["id"], "the same note, rewritten", expected_revision=1)
        self.assertEqual(self.v.get("p", item["id"])["client"], "claude")

    def test_confirming_a_record_does_not_change_the_client(self):
        item = self.v.save("p", "a task", kind="task", client="codex")
        self.v.confirm("p", item["id"])
        self.assertEqual(self.v.get("p", item["id"])["client"], "codex")

    def test_releasing_a_record_does_not_change_the_client(self):
        item = self.v.save("p", "a quarantined note", client="claude", quarantine=True)
        self.v.release("p", item["id"])
        self.assertEqual(self.v.get("p", item["id"])["client"], "claude")

    def test_unsuperseded_records_keep_their_shape(self):
        item = self.v.save("p", "plain note about deploys", client="codex")
        found = {x["id"]: x for x in self.v.search("p", "plain note")}
        self.assertNotIn("superseded_by", found[item["id"]])
