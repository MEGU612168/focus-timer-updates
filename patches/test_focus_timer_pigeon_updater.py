import base64
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import focus_timer_update_channel as updater


def make_package(version="44.0.7"):
    buf = io.BytesIO()
    exe = b"MZ" + (b"FocusTimerTest" * 300)
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("FocusTimer.exe", exe)
        z.writestr("VERSION.txt", version + "\n")
    raw = buf.getvalue()
    manifest = {
        "version": version,
        "payload_size": len(raw),
        "payload_sha256": hashlib.sha256(raw).hexdigest(),
        "exe_sha256": hashlib.sha256(exe).hexdigest(),
    }
    return raw, manifest


class StableUpdaterTests(unittest.TestCase):
    def test_version_compare(self):
        self.assertTrue(updater.is_newer_version("44.0.8", "44.0.7"))
        self.assertFalse(updater.is_newer_version("44.0.7", "44.0.7"))

    def test_package_hash_and_members_are_validated(self):
        raw, m = make_package()
        m["payload_sha256"] = hashlib.sha256(raw).hexdigest()
        m["payload_size"] = len(raw)
        with tempfile.TemporaryDirectory() as td:
            stage = Path(td) / "stage"
            result = updater._validate_and_stage(raw, m, stage)
            self.assertEqual(result.name, "FocusTimer.exe")
            self.assertEqual(updater._file_sha256(result), m["exe_sha256"])
            self.assertEqual((stage / "VERSION.txt").read_text().strip(), "44.0.7")

    def test_rejects_wrong_payload_sha(self):
        raw, m = make_package()
        m["payload_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(updater.UpdateError):
                updater._validate_and_stage(raw, m, Path(td) / "stage")

    def test_rejects_wrong_exe_sha(self):
        raw, m = make_package()
        m["exe_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(updater.UpdateError):
                updater._validate_and_stage(raw, m, Path(td) / "stage")

    def test_rejects_extra_zip_member(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("FocusTimer.exe", b"MZ" + b"x" * 100)
            z.writestr("VERSION.txt", "44.0.7\n")
            z.writestr("timer_data.json", "{}")
        raw = buf.getvalue()
        m = {
            "payload_size": len(raw),
            "payload_sha256": hashlib.sha256(raw).hexdigest(),
            "exe_sha256": hashlib.sha256(b"MZ" + b"x" * 100).hexdigest(),
            "version": "44.0.7",
        }
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(updater.UpdateError):
                updater._validate_and_stage(raw, m, Path(td) / "stage")

    def test_manifest_requires_pigeon_style_fields_and_trusted_urls(self):
        manifest = {
            "schema_version": 1,
            "product": "focus-timer",
            "channel": "stable",
            "version": "44.0.7",
            "payload_url": updater.PAYLOAD_PREFIX + "44.0.7/payload-updater.zip.b64",
            "payload_sha256": "a" * 64,
            "payload_size": 1234,
            "payload_encoding": "base64",
            "updater_helper_url": updater.HELPER_PREFIX + "v44.0.7/FocusTimerUpdater.exe",
            "updater_helper_sha256": "b" * 64,
            "exe_sha256": "c" * 64,
            "download_url": "https://github.com/MEGU612168/focus-timer-updates/releases/download/v44.0.7/FocusTimer.exe",
            "sha256": "c" * 64,
        }
        validated = updater._validate_manifest(json.dumps(manifest).encode())
        self.assertEqual(validated["version"], "44.0.7")
        manifest["payload_url"] = "https://evil.example/payload.zip"
        with self.assertRaises(updater.UpdateError):
            updater._validate_manifest(json.dumps(manifest).encode())


if __name__ == "__main__":
    unittest.main(verbosity=2)
