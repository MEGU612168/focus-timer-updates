import unittest
from pathlib import Path
from repair_focus_timer import _merge_recovered_data


class RecoveryMergeTests(unittest.TestCase):
    def test_prefers_real_history_over_a_newer_empty_default_file(self):
        old = {
            "history": {"2026-12-02": 3600, "2026-12-03": 7200},
            "study": 5400,
            "calendar_study": 3600,
            "study_sessions": [{"start": "2026-12-04T08:00:00", "seconds": 3600}],
            "settings": {"goal": 3600, "rate": 1.0, "top_opacity": 60},
            "last_tick_at": "2026-12-04 09:00:00",
            "date": "2026-12-04",
        }
        blank = {
            "history": {},
            "study": 0,
            "calendar_study": 0,
            "study_sessions": [],
            "settings": {"goal": 1800, "rate": 1.0, "top_opacity": 100},
            "last_tick_at": "2026-12-04 12:00:00",
            "date": "2026-12-04",
        }
        merged = _merge_recovered_data([
            {"path": Path("old.json"), "data": old, "score": (2, 10800, 1, 9000, 3, 1)},
            {"path": Path("blank.json"), "data": blank, "score": (0, 0, 0, 0, 3, 2)},
        ])
        self.assertEqual(merged["history"], {"2026-12-02": 3600, "2026-12-03": 7200})
        self.assertEqual(merged["study"], 5400)
        self.assertEqual(merged["calendar_study"], 3600)
        self.assertEqual(merged["settings"]["goal"], 3600)
        self.assertEqual(merged["settings"]["top_opacity"], 60)
        self.assertEqual(len(merged["study_sessions"]), 1)

    def test_merges_daily_history_without_double_counting_duplicates(self):
        a = {"history": {"2026-12-02": 3600}, "settings": {}}
        b = {"history": {"2026-12-02": 3000, "2026-12-03": 1800}, "settings": {}}
        merged = _merge_recovered_data([
            {"path": Path("a.json"), "data": a, "score": (1, 3600, 0, 0, 0, 1)},
            {"path": Path("b.json"), "data": b, "score": (2, 4800, 0, 0, 0, 2)},
        ])
        self.assertEqual(merged["history"], {"2026-12-02": 3600, "2026-12-03": 1800})


if __name__ == "__main__":
    unittest.main(verbosity=2)
