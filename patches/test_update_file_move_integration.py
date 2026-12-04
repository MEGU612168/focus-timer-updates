import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from focus_timer_updater import build_powershell_update_script


class FileMoveUpdaterIntegrationTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows PowerShell integration test")
    def test_replaces_file_with_unicode_and_spaces_in_path_and_keeps_backup(self):
        shell = shutil.which("pwsh") or shutil.which("powershell")
        self.assertTrue(shell, "PowerShell executable not found")

        with tempfile.TemporaryDirectory(prefix="Focus Timer 更新テスト ") as temp:
            root = Path(temp)
            target_dir = root / "配布先 Focus Timer"
            staged_dir = root / "updates with spaces"
            target_dir.mkdir()
            staged_dir.mkdir()

            target = target_dir / "FocusTimer.exe"
            staged = staged_dir / "FocusTimer.update.exe"
            backup = Path(str(target) + ".previous")
            script_path = root / "apply update test.ps1"

            old_bytes = b"MZ-OLD-FOCUS-TIMER"
            new_bytes = b"MZ-NEW-FOCUS-TIMER"
            target.write_bytes(old_bytes)
            staged.write_bytes(new_bytes)
            script_path.write_text(build_powershell_update_script(), encoding="utf-8-sig")

            args = [
                shell, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(script_path),
                "-PidToWait", "0",
                "-Target", str(target),
                "-Staged", str(staged),
                "-Backup", str(backup),
                "-SkipProcessWait",
                "-SkipLaunch",
            ]
            result = subprocess.run(args, capture_output=True, text=True, timeout=45)
            self.assertEqual(
                result.returncode, 0,
                msg=f"stdout={result.stdout}\nstderr={result.stderr}",
            )
            self.assertEqual(target.read_bytes(), new_bytes)
            self.assertEqual(backup.read_bytes(), old_bytes)
            self.assertFalse(staged.exists())
            self.assertFalse((target_dir / f".FocusTimer.rollback.{os.getpid()}.tmp").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
