import unittest
from focus_timer_updater import build_powershell_update_script


class VerifiedUpdaterTests(unittest.TestCase):
    def test_passes_expected_hash_and_version_to_script(self):
        script = build_powershell_update_script()
        self.assertIn("ExpectedSha256", script)
        self.assertIn("ExpectedVersion", script)
        self.assertIn("Get-FileHash", script)

    def test_prefers_native_movefileex_and_falls_back_without_file_replace(self):
        script = build_powershell_update_script()
        self.assertIn("MoveFileEx", script)
        self.assertIn("MOVEFILE_REPLACE_EXISTING", script)
        self.assertIn("[System.IO.File]::Move($TargetFull, $rollbackPath)", script)
        self.assertIn("[System.IO.File]::Move($replaceTemp, $TargetFull)", script)
        self.assertNotIn("[System.IO.File]::Replace(", script)

    def test_keeps_backup_and_restores_old_exe_on_failure(self):
        script = build_powershell_update_script()
        backup = script.index("[System.IO.File]::Copy($TargetFull, $BackupFull, $true)")
        replace = script.index("[FocusTimerMove]::Replace($replaceTemp, $TargetFull)")
        restore = script.index("[System.IO.File]::Copy($BackupFull, $restoreTemp, $true)")
        self.assertLess(backup, replace)
        self.assertGreater(restore, replace)
        self.assertIn("Previous EXE restored from backup", script)

    def test_checks_all_app_instances_and_verifies_restart(self):
        script = build_powershell_update_script()
        self.assertIn("Another FocusTimer.exe instance is still running", script)
        self.assertIn("$newProcess.HasExited", script)
        self.assertIn("Update completed successfully", script)
        self.assertIn("update_status.json", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
