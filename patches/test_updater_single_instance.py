import unittest
from focus_timer_updater import build_powershell_update_script


class UpdaterSingleInstanceTests(unittest.TestCase):
    def test_refuses_to_replace_while_another_instance_is_running(self):
        script = build_powershell_update_script()
        self.assertIn("Additional Focus Timer instance detected", script)
        self.assertIn("Close the other Focus Timer window first", script)
        self.assertIn("No files were replaced", script)

    def test_never_terminates_other_instances_automatically(self):
        script = build_powershell_update_script()
        self.assertNotIn("Stop-Process", script)
        self.assertNotIn("RequestClose", script)
        self.assertNotIn("FocusTimerNative", script)

    def test_atomic_replace_and_backup_remain(self):
        script = build_powershell_update_script()
        backup = script.index("Copy-Item -LiteralPath $TargetFull -Destination $BackupFull -Force")
        replace = script.index("[System.IO.File]::Replace($replaceTemp, $TargetFull, $null, $true)")
        self.assertLess(backup, replace)
        self.assertIn("for ($attempt = 1; $attempt -le 25; $attempt++)", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
