import unittest
from focus_timer_updater import build_powershell_update_script


class UpdateProcessExitTests(unittest.TestCase):
    def test_requests_graceful_close_for_all_matching_instances(self):
        script = build_powershell_update_script()
        self.assertIn("Get-CimInstance -ClassName Win32_Process", script)
        self.assertIn("FocusTimerNative", script)
        self.assertIn("RequestClose", script)
        self.assertIn("0x0010", script)  # WM_CLOSE
        self.assertIn("AddSeconds(35)", script)
        self.assertIn("Other Focus Timer instances did not close normally", script)

    def test_never_force_kills_instances(self):
        script = build_powershell_update_script()
        self.assertNotIn("Stop-Process", script)
        self.assertNotIn("Stop-Process", script)

    def test_replaces_atomically_after_backup_and_retries(self):
        script = build_powershell_update_script()
        backup_at = script.index("Copy-Item -LiteralPath $TargetFull -Destination $BackupFull -Force")
        replace_at = script.index("[System.IO.File]::Replace($replaceTemp, $TargetFull, $null, $true)")
        self.assertLess(backup_at, replace_at)
        self.assertIn("for ($attempt = 1; $attempt -le 30; $attempt++)", script)
        self.assertIn("Start-Process -FilePath $TargetFull", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
