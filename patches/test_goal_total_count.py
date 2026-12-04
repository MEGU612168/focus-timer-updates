import ast
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace


SOURCE = Path("FocusTimer.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def function_node(name):
    matches = [
        node for node in TREE.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    ]
    if len(matches) != 1:
        raise AssertionError(f"Expected exactly one {name} function.")
    return matches[0]


def load_function(name, namespace):
    node = function_node(name)
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, "FocusTimer.py", "exec"), namespace)
    return namespace[name]


class GoalTotalCounterTests(unittest.TestCase):
    def test_rebuild_does_not_recalculate_lifetime_count_from_history(self):
        today = datetime.now()
        today_key = today.strftime("%Y-%m-%d")
        history = {}
        # This history deliberately implies a different count (17) than the
        # authoritative persisted total. A startup rebuild must not overwrite it.
        for index in range(17):
            day = (today - timedelta(days=index + 1)).strftime("%Y-%m-%d")
            history[day] = 3600

        data = {
            "goal_total_count": 11,
            "history": history,
            "date": today_key,
            "calendar_study": 3600,
            "month_key": today.strftime("%Y-%m"),
            "month_count": 0,
            "goal_achieved_today": False,
            "streak": 0,
        }
        namespace = {
            "datetime": datetime,
            "timedelta": timedelta,
            "now": lambda: today,
            "data": data,
            "goal_var": SimpleNamespace(get=lambda: 1800),
        }
        rebuild = load_function("rebuild_goal_stats_from_history", namespace)
        rebuild(today)
        self.assertEqual(data["goal_total_count"], 11)

    def test_lifetime_counter_increments_once_when_goal_transition_is_recorded(self):
        data = {"goal_total_count": 11}
        namespace = {"data": data, "dec": lambda value: Decimal(str(value))}
        increment = load_function("increment_goal_total_count", namespace)
        increment()
        self.assertEqual(data["goal_total_count"], 12)

    def test_missing_or_invalid_lifetime_counter_recovers_safely(self):
        for value in (None, "broken", -5):
            data = {"goal_total_count": value}
            namespace = {"data": data, "dec": lambda item: Decimal(str(item))}
            increment = load_function("increment_goal_total_count", namespace)
            increment()
            self.assertEqual(data["goal_total_count"], 1)

    def test_real_goal_crossing_calls_increment_inside_one_time_guard(self):
        node = function_node("process_elapsed")
        calls = [
            item for item in ast.walk(node)
            if isinstance(item, ast.Call)
            and isinstance(item.func, ast.Name)
            and item.func.id == "increment_goal_total_count"
        ]
        self.assertEqual(len(calls), 1)
        source = ast.get_source_segment(SOURCE, node)
        self.assertIn('not data.get(\n                    "goal_achieved_today"', source)
        self.assertIn('data["goal_achieved_today"] = True', source)

    def test_goal_reset_is_still_the_only_explicit_lifetime_counter_reset(self):
        hits = [
            (node.lineno, ast.get_source_segment(SOURCE, node))
            for node in ast.walk(TREE)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Subscript)
                and isinstance(target.value, ast.Name)
                and target.value.id == "data"
                and isinstance(target.slice, ast.Constant)
                and target.slice.value == "goal_total_count"
                for target in node.targets
            )
        ]
        # Assignment sites: migrate normalization, increment helper, explicit user reset.
        self.assertGreaterEqual(len(hits), 3)
        self.assertTrue(any('"goal_total_count"] = 0' in segment for _, segment in hits))


if __name__ == "__main__":
    unittest.main(verbosity=2)
