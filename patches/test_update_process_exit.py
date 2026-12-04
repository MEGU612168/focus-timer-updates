import unittest
from focus_timer_updater import build_powershell_update_script


class UpdateProcessExitTests(unittest.TestCase):
    def test_waits_then_stops_all_matching_exe_processes(self):
        script = build_powershell_update_script()
        self.assertIn("Get-Process -Id $PidToWait", script)
        self.assertIn("Get-CimInstance -ClassName Win32_Process", script)
        self.assertIn("Stop-Process -Id $id -Force", script)
        self.assertIn("AddSeconds(12)", script)
        self.assertIn("PIDs:", script)

    def test_replaces_atomically_after_backup_and_retries(self):
        script = build_powershell_update_script()
        backup_at = script.index("Copy-Item -LiteralPath $Target -Destination $Backup -Force")
        replace_at = script.index("[System.IO.File]::Replace($replaceTemp, $TargetFull, $null, $true)")
        self.assertLess(backup_at, replace_at)
        self.assertIn("for ($attempt = 1; $attempt -le 20; $attempt++)", script)
        self.assertIn("Start-Process -FilePath $TargetFull", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
