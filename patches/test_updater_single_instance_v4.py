import unittest
from focus_timer_updater import build_powershell_update_script


class UpdaterSingleInstanceTests(unittest.TestCase):
    def test_refuses_to_replace_while_another_instance_is_running(self):
        script = build_powershell_update_script()
        self.assertIn("Additional Focus Timer instance detected", script)
        self.assertIn("Close the other Focus Timer window first", script)
        self.assertIn("No files were replaced", script)
        self.assertIn('Get-CimInstance -ClassName Win32_Process -Filter "Name=\'FocusTimer.exe\'"', script)
        self.assertNotIn("runningPath", script)

    def test_never_terminates_other_instances_automatically(self):
        script = build_powershell_update_script()
        self.assertNotIn("Stop-Process", script)
        self.assertNotIn("RequestClose", script)
        self.assertNotIn("FocusTimerNative", script)

    def test_uses_two_file_move_steps_and_preserves_rollback(self):
        script = build_powershell_update_script()
        self.assertNotIn("[System.IO.File]::Replace(", script)
        backup = script.index("[System.IO.File]::Copy($TargetFull, $BackupFull, $true)")
        old_move = script.index("[System.IO.File]::Move($TargetFull, $rollbackPath)")
        new_move = script.index("[System.IO.File]::Move($replaceTemp, $TargetFull)")
        self.assertLess(backup, old_move)
        self.assertLess(old_move, new_move)
        self.assertIn("[System.IO.File]::Move($rollbackPath, $TargetFull)", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
