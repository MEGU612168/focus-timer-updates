import base64
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import focus_timer_update_channel as updater


def make_package(version="44.0.8"):
    exe = b"MZ" + b"FocusTimerSideBySide" * 200
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("FocusTimer.exe", exe)
        z.writestr("VERSION.txt", version + "\n")
    payload = out.getvalue()
    manifest = {
        "payload_size": len(payload),
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "exe_sha256": hashlib.sha256(exe).hexdigest(),
        "version": version,
    }
    return payload, manifest


class SideBySideUpdateTests(unittest.TestCase):
    def test_version_ordering(self):
        self.assertTrue(updater.is_newer_version("44.0.9", "44.0.8"))
        self.assertFalse(updater.is_newer_version("44.0.8", "44.0.8"))

    def test_stage_and_hash_verification(self):
        payload, manifest = make_package()
        with tempfile.TemporaryDirectory() as tmp:
            stage = updater._validate_and_stage(payload, manifest, Path(tmp) / "stage")
            self.assertTrue(stage.is_file())
            self.assertEqual(updater._file_sha256(stage), manifest["exe_sha256"])

    def test_rejects_payload_hash_mismatch(self):
        payload, manifest = make_package()
        manifest["payload_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(updater.UpdateError):
                updater._validate_and_stage(payload, manifest, Path(tmp) / "stage")

    def test_rejects_executable_hash_mismatch(self):
        payload, manifest = make_package()
        manifest["exe_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(updater.UpdateError):
                updater._validate_and_stage(payload, manifest, Path(tmp) / "stage")

    def test_rejects_extra_files_and_path_traversal(self):
        for member in ("simple_timer_data.json", "../evil.exe", "FocusTimer.exe/evil"):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as z:
                z.writestr("FocusTimer.exe", b"MZ" + b"x" * 100)
                z.writestr("VERSION.txt", "44.0.8\n")
                z.writestr(member, "unexpected")
            raw = out.getvalue()
            manifest = {
                "payload_size": len(raw),
                "payload_sha256": hashlib.sha256(raw).hexdigest(),
                "exe_sha256": hashlib.sha256(b"MZ" + b"x" * 100).hexdigest(),
                "version": "44.0.8",
            }
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(updater.UpdateError):
                    updater._validate_and_stage(raw, manifest, Path(tmp) / "stage")

    def test_manifest_trust_and_required_fields(self):
        doc = {
            "schema_version": 1, "product": "focus-timer", "channel": "stable",
            "version": "44.0.8",
            "payload_url": updater.PAYLOAD_PREFIX + "44.0.8/payload-updater.zip.b64",
            "payload_sha256": "a" * 64, "payload_size": 1234, "payload_encoding": "base64",
            "updater_helper_url": updater.HELPER_PREFIX + "v44.0.8/FocusTimerUpdater.exe",
            "updater_helper_sha256": "b" * 64, "exe_sha256": "c" * 64,
            "launcher_download_url": updater.HELPER_PREFIX + "v44.0.8/FocusTimerLauncher.exe",
            "launcher_sha256": "d" * 64,
        }
        self.assertEqual(updater._validate_manifest(json.dumps(doc).encode())["version"], "44.0.8")
        doc["payload_url"] = "https://evil.example/payload.zip"
        with self.assertRaises(updater.UpdateError):
            updater._validate_manifest(json.dumps(doc).encode())


if __name__ == "__main__":
    unittest.main(verbosity=2)
