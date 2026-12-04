import ast
import unittest
from pathlib import Path

SOURCE = Path("FocusTimer.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def function_source(name):
    matches = [
        node for node in TREE.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    if len(matches) != 1:
        raise AssertionError(f"Expected one function named {name}, got {len(matches)}")
    return ast.get_source_segment(SOURCE, matches[0])


class IndependentAlarmRestHotkeyTests(unittest.TestCase):
    def test_rest_no_longer_references_stopwatch_auto_setting(self):
        migrate = function_source("migrate")
        non_migration_source = SOURCE.replace(migrate, "")
        self.assertNotIn("stopwatch_on_rest", non_migration_source)
        self.assertNotIn("rest_stopwatch_auto_var", SOURCE)
        self.assertNotIn("toggle_rest_stopwatch_setting", SOURCE)
        self.assertIn('s.get("independent_alarm_on_rest", True)', migrate)
        self.assertIn('s.pop("stopwatch_on_rest", None)', migrate)
        self.assertNotIn('s.get("stopwatch_on_rest"', migrate)

    def test_f5_hides_independent_alarm_not_stopwatch(self):
        block = SOURCE[SOURCE.index("HOTKEY_CALLBACKS = {"):SOURCE.index("HOTKEY_VIRTUAL_KEYS = {")]
        self.assertIn("5: hide_alarm_window", block)
        self.assertNotIn("5: hide_stopwatch_window", block)

    def test_f6_toggles_independent_alarm_rest_auto_display(self):
        block = SOURCE[SOURCE.index("HOTKEY_CALLBACKS = {"):SOURCE.index("HOTKEY_VIRTUAL_KEYS = {")]
        self.assertIn("6: toggle_rest_alarm_setting", block)
        handler = function_source("toggle_rest_alarm_setting")
        self.assertIn("independent_alarm_on_rest", handler)
        self.assertIn("apply_rest_alarm_setting", handler)

    def test_f5_hide_does_not_cancel_independent_alarm_countdown(self):
        handler = function_source("hide_alarm_window")
        self.assertIn("alarm_window.withdraw()", handler)
        self.assertNotIn("reset_alarm_state", handler)
        self.assertNotIn("cancel_alarm(", handler)

    def test_f6_turns_window_on_or_off_immediately_during_rest(self):
        handler = function_source("apply_rest_alarm_setting")
        self.assertIn('if mode == "rest":', handler)
        self.assertIn("show_alarm_window()", handler)
        self.assertIn("hide_alarm_window()", handler)
        self.assertIn("save()", handler)

    def test_rest_start_shows_alarm_only_when_enabled_and_hides_stopwatch(self):
        handler = function_source("start_rest")
        self.assertIn("hide_stopwatch_window()", handler)
        self.assertIn('get("independent_alarm_on_rest", True)', handler)
        self.assertIn("show_alarm_window()", handler)
        self.assertNotIn("open_stopwatch_window()", handler)

    def test_sleep_finish_mobile_rest_and_startup_follow_same_rule(self):
        for name in ("finish_sleep_to_rest", "_apply_mobile_action_at", "build_main_layout"):
            if name == "build_main_layout":
                continue
            handler = function_source(name)
            self.assertNotIn("open_stopwatch_window()", handler)
            self.assertIn("independent_alarm_on_rest", handler)
        startup = SOURCE[SOURCE.index("if mode == \"rest\":", SOURCE.index("# BUILD")):SOURCE.index("update_ui()", SOURCE.index("# BUILD"))]
        self.assertIn("show_alarm_window()", startup)
        self.assertNotIn("open_stopwatch_window()", startup)

    def test_old_stopwatch_setting_migrates_to_alarm_setting(self):
        migrate = function_source("migrate")
        self.assertIn('s.get("independent_alarm_on_rest", s.get("stopwatch_on_rest", True))', migrate)
        self.assertIn('s.pop("stopwatch_on_rest", None)', migrate)

    def test_options_label_is_corrected(self):
        self.assertIn("REST時にIndependent Alarmを自動表示（F6）", SOURCE)
        self.assertIn("Independent Alarmを隠す（F5）", SOURCE)
        self.assertNotIn("REST時にストップウォッチを自動表示", SOURCE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
