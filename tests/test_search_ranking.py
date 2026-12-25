import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from local_memory_bridge.store import Vault


class SearchRankingTests(unittest.TestCase):
    def test_all_matches_are_ranked_before_limiting_or_filtering(self):
        with tempfile.TemporaryDirectory() as directory, Vault(Path(directory), os.urandom(32)) as vault:
            # Make the preferred records sort after the old 200-ID candidate cutoff.
            ids = (UUID(int=n) for n in range(1, 204))
            with patch("local_memory_bridge.store.uuid.uuid4", side_effect=ids), vault.transaction():
                for _ in range(201):
                    vault.save("p", "widget", kind="note", created_at="2026-01-02T00:00:00+00:00")
                oldest = vault.save("p", "widget", kind="note", created_at="2020-01-01T00:00:00+00:00")
                decision = vault.save("p", "widget durable", kind="decision")

            with self.subTest("strict ranking"):
                self.assertEqual(vault.search("p", "widget", limit=1)[0]["id"], decision["id"])
            with self.subTest("kind filter"):
                self.assertEqual(
                    vault.search("p", "widget", limit=1, kinds=["decision"])[0]["id"], decision["id"]
                )
            with self.subTest("oldest matching note"):
                self.assertEqual(vault.search("p", "widget", limit=1, kinds=["note"])[0]["id"], oldest["id"])
            with self.subTest("relaxed ranking"):
                result = vault.search("p", "widget durable missing", limit=1)[0]
                self.assertEqual(result["id"], decision["id"])
                self.assertEqual(
                    (result["match"], result["matched_terms"], result["query_terms"]), ("relaxed", 2, 3)
                )
