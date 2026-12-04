import tempfile
import unittest
from pathlib import Path

from repair_focus_timer import (
    _find_timer_data_files,
    _has_recovery_content,
    _merge_recovered_data,
    close_running_focus_timer,
)
import inspect



def confirmed_source():
    return {
        "version": 18,
        "date": "2026-12-04",
        "study": 11620,
        "calendar_study": 11620,
        "rest": -10107,
        "sleep": 0,
        "history": {"2026-12-03": 7200, "2026-12-02": 3600},
        "goal_total_count": 11,
        "month_count": 0,
        "streak": 0,
        "study_sessions": [{"start": "2026-12-04T08:00:00", "end": "2026-12-04T11:13:40"}],
        "settings": {
            "goal": 1800,
            "top_opacity": 72,
            "alarm_times": [
                {"minutes": 1, "seconds": 0},
                {"minutes": 3, "seconds": 0},
                {"minutes": 5, "seconds": 0},
                {"minutes": 10, "seconds": 0},
                {"minutes": 30, "seconds": 0},
                {"minutes": 60, "seconds": 0},
            ],
            "alarm_sound_enabled": True,
            "sound_mode": "custom",
            "sound_wav_path": "alarm.wav",
        },
        "window": {"normal": [100, 100, 900, 500]},
    }


def wrong_source():
    return {
        "version": 18,
        "date": "2026-12-04",
        "study": 21095,
        "calendar_study": 21095,
        "rest": -10107,
        "sleep": 0,
        "history": {"2026-12-03": 7200, "2026-12-02": 3600},
        "goal_total_count": 17,
        "month_count": 0,
        "streak": 0,
        "study_sessions": [{"start": "2026-12-04T08:00:00", "end": "2026-12-04T13:51:35"}],
        "settings": {
            "goal": 1800,
            "top_opacity": 100,
            "alarm_times": [{"minutes": 1, "seconds": 0}],
        },
    }


class ConfirmedSourceRecoveryTests(unittest.TestCase):
    def test_selects_three_hour_eleven_count_source_exactly(self):
        correct = confirmed_source()
        wrong = wrong_source()
        result = _merge_recovered_data([
            {"path": Path("wrong_5h.json"), "data": wrong, "score": (5, 30000, 5, 21095, 2, 2)},
            {"path": Path("correct_3h.json"), "data": correct, "score": (2, 10800, 1, 11620, 3, 1)},
        ])
        self.assertEqual(result, correct)
        self.assertEqual(result["calendar_study"], 11620)
        self.assertEqual(result["goal_total_count"], 11)
        self.assertEqual(result["settings"]["alarm_times"], correct["settings"]["alarm_times"])
        self.assertEqual(result["settings"]["sound_mode"], "custom")
        self.assertEqual(result["settings"]["sound_wav_path"], "alarm.wav")

    def test_never_merges_history_or_counters_from_wrong_instance(self):
        correct = confirmed_source()
        wrong = wrong_source()
        result = _merge_recovered_data([
            {"path": Path("correct.json"), "data": correct, "score": (2, 10800, 1, 11620, 3, 1)},
            {"path": Path("wrong.json"), "data": wrong, "score": (5, 30000, 5, 21095, 2, 2)},
        ])
        self.assertEqual(result["history"], correct["history"])
        self.assertEqual(result["study_sessions"], correct["study_sessions"])
        self.assertEqual(result["settings"], correct["settings"])
        self.assertEqual(result["goal_total_count"], 11)

    def test_refuses_when_the_user_confirmed_source_is_missing(self):
        with self.assertRaisesRegex(RuntimeError, "累計11回"):
            _merge_recovered_data([
                {"path": Path("wrong.json"), "data": wrong_source(), "score": (5, 30000, 5, 21095, 2, 2)}
            ])

    def test_discovers_prefixed_original_files_in_recovery_backups(self):
        with tempfile.TemporaryDirectory() as temp:
            app_dir = Path(temp) / "FocusTimerUltimatePro"
            saved = app_dir / "recovery_backups" / "20261204_151800"
            saved.mkdir(parents=True)
            backup = saved / "02_dist_simple_timer_data.json"
            backup.write_text("{}", encoding="utf-8")
            found = _find_timer_data_files(app_dir)
            self.assertIn(backup, found)

    def test_blank_default_json_is_not_considered_recoverable(self):
        empty = {
            "history": {}, "study": 0, "calendar_study": 0, "rest_used_today": 0,
            "study_sessions": [], "rest_sessions": [], "sleep_sessions": [],
            "study_adjustments": [], "deferred_history": [], "deferred_entries": [],
            "mode": "stop", "sleep_running": False,
            "study_segment_start_at": "", "rest_segment_start_at": "", "sleep_segment_start_at": "",
            "settings": {
                "goal": 1800, "rate": 1.0, "goal_rest_infinite": False,
                "sleep_duration": 28800, "sleep_reset_hour": 12, "sleep_reset_minute": 0,
                "timer_reset_hour": 0, "timer_reset_minute": 0, "top_opacity": 100,
                "stopwatch_on_rest": True,
                "alarm_times": [
                    {"minutes": 1, "seconds": 0},
                    {"minutes": 10, "seconds": 0},
                    {"minutes": 30, "seconds": 0},
                ],
                "color_tiers": [
                    {"hours": 0.0, "color": "#4da3ff", "color_mode": "static"},
                    {"hours": 6.0, "color": "#ffffff", "color_mode": "rainbow"},
                    {"hours": 8.0, "color": "#ff9a3c", "color_mode": "static"},
                ],
            },
        }
        self.assertFalse(_has_recovery_content(empty))

    def test_refuses_to_close_two_timer_windows_together(self):
        source = inspect.getsource(close_running_focus_timer)
        guard = source.index("if len(windows) > 1:")
        close_request = source.index("request_graceful_close({main_pid})")
        self.assertLess(guard, close_request)
        self.assertIn("03:13:40・累計11回", source)
        self.assertIn("05:51:35・累計17回", source)
        self.assertIn("処理を中止しました", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
