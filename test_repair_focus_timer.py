import unittest
from repair_focus_timer import validate_manifest, RepairError


class RepairManifestTests(unittest.TestCase):
    def manifest(self):
        return {
            "app_id": "FocusTimerUltimatePro",
            "version": "44.0.1",
            "download_url": "https://github.com/MEGU612168/focus-timer-updates/releases/download/v44.0.1/FocusTimer.exe",
            "sha256": "cd92efcf83a69a5ef9b93ddb9b8e6a28da575325845fb6eadb85b1f34b0bb6e0",
        }

    def test_valid_manifest(self):
        result = validate_manifest(self.manifest())
        self.assertEqual(result["version"], "44.0.1")

    def test_rejects_wrong_app(self):
        item = self.manifest()
        item["app_id"] = "OtherApp"
        with self.assertRaises(RepairError):
            validate_manifest(item)

    def test_rejects_http(self):
        item = self.manifest()
        item["download_url"] = item["download_url"].replace("https://", "http://")
        with self.assertRaises(RepairError):
            validate_manifest(item)

    def test_rejects_bad_hash(self):
        item = self.manifest()
        item["sha256"] = "abc"
        with self.assertRaises(RepairError):
            validate_manifest(item)


if __name__ == "__main__":
    unittest.main(verbosity=2)
