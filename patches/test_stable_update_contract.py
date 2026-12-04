import hashlib
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "patches"))
import create_stable_update_package as unused  # noqa: F401


class StablePackageContractTests(unittest.TestCase):
    def test_manifest_contains_both_legacy_bootstrap_and_pigeon_payload_fields(self):
        manifest = {
            "app_id": "FocusTimerUltimatePro",
            "version": "44.0.7",
            "download_url": "https://github.com/MEGU612168/focus-timer-updates/releases/download/v44.0.7/FocusTimer.exe",
            "sha256": "a" * 64,
            "schema_version": 1,
            "product": "focus-timer",
            "channel": "stable",
            "payload_encoding": "base64",
            "payload_url": "https://raw.githubusercontent.com/MEGU612168/focus-timer-updates/main/releases/44.0.7/payload-updater.zip.b64",
            "payload_sha256": "b" * 64,
            "payload_size": 100,
            "exe_sha256": "a" * 64,
            "updater_helper_url": "https://github.com/MEGU612168/focus-timer-updates/releases/download/v44.0.7/FocusTimerUpdater.exe",
            "updater_helper_sha256": "c" * 64,
        }
        from focus_timer_update_channel import _validate_manifest
        validated = _validate_manifest(json.dumps(manifest).encode())
        self.assertEqual(validated["version"], "44.0.7")
        self.assertEqual(validated["sha256"], "a" * 64)
        self.assertEqual(validated["payload_sha256"], "b" * 64)

    def test_helper_asset_is_independent_of_python_runtime(self):
        source = (Path(__file__).parents[1] / "patches" / "FocusTimerUpdater.cs").read_text(encoding="utf-8")
        self.assertIn("MoveFileEx", source)
        self.assertNotIn("python312.dll", source.lower())
        self.assertIn("WaitForProcessExit", source)
        self.assertIn("Previous EXE", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
