import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from local_memory_bridge.cli import main
from local_memory_bridge.store import Vault


def run_doctor(argv):
    return main(argv)


class DoctorTests(unittest.TestCase):
    def test_missing_vault_fails_and_is_not_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "absent"
            env = {"LMB_VAULT_KEY": base64.b64encode(os.urandom(32)).decode()}
            with mock.patch.dict(os.environ, env, clear=False):
                code = run_doctor(["--vault", str(vault), "doctor"])
            self.assertEqual(code, 1)
            self.assertFalse(vault.exists())

    def test_healthy_vault_reports_ok_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            secret = os.urandom(32)
            with Vault(vault, secret):
                pass
            env = {"LMB_VAULT_KEY": base64.b64encode(secret).decode()}
            with mock.patch.dict(os.environ, env, clear=False):
                code = run_doctor(["--vault", str(vault), "doctor"])
            self.assertEqual(code, 0)

    def test_invalid_env_key_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp)
            with Vault(vault, os.urandom(32)):
                pass
            with mock.patch.dict(os.environ, {"LMB_VAULT_KEY": "not-base64"}, clear=False):
                code = run_doctor(["--vault", str(vault), "doctor"])
            self.assertEqual(code, 1)
