import ast
import math
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import unittest

SOURCE_PATH = Path(__file__).with_name("FocusTimer.py")
SOURCE = SOURCE_PATH.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def function_node(name):
    matches = [
        node for node in TREE.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    ]
    if len(matches) != 1:
        raise AssertionError(f"Expected one top-level {name}, got {len(matches)}")
    return matches[0]


def make_journal(data, current_dt):
    def dec(value):
        return value if isinstance(value, Decimal) else Decimal(str(value))

    def parse_dt(value):
        try:
            return datetime.fromisoformat(str(value)) if value else None
        except (TypeError, ValueError):
            return None

    def add_study_adjustment(*_args, **_kwargs):
        pass

    def now():
        return current_dt

    namespace = {
        "data": data,
        "DEC0": Decimal("0"),
        "DEC_INF": Decimal("Infinity"),
        "Decimal": Decimal,
        "datetime": datetime,
        "ROUND_HALF_UP": ROUND_HALF_UP,
        "dec": dec,
        "math": math,
        "timedelta": timedelta,
        "parse_dt": parse_dt,
        "now": now,
        "add_study_adjustment": add_study_adjustment,
        "split_reclassification_kind": lambda kind: tuple(str(kind).split("_to_", 1)),
    }
    node = function_node("apply_reclassification_journal")
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
    return namespace["apply_reclassification_journal"]


class SleepReclassificationTests(unittest.TestCase):
    def setUp(self):
        self.current = datetime(2026, 12, 10, 10, 0, 0)

    def test_rest_to_sleep_consumes_sleep_balance_when_not_running(self):
        data = {"sleep": 7200, "sleep_running": False, "rest_used_today": 1800, "rest": 1000}
        journal = make_journal(data, self.current)
        journal("rest_to_sleep", 600, 0, at_dt=self.current)
        self.assertEqual(data["sleep"], 6600)
        self.assertEqual(data["rest_used_today"], 1200)
        self.assertEqual(data["rest"], Decimal("1600"))

    def test_sleep_to_rest_returns_sleep_balance_when_not_running(self):
        data = {"sleep": 6600, "sleep_running": False, "rest_used_today": 1200, "rest": 1000}
        journal = make_journal(data, self.current)
        journal("sleep_to_rest", 600, 0, at_dt=self.current)
        self.assertEqual(data["sleep"], 7200)
        self.assertEqual(data["rest_used_today"], Decimal("1800"))
        self.assertEqual(data["rest"], Decimal("400"))

    def test_rest_to_sleep_moves_running_sleep_end_earlier(self):
        end = self.current + timedelta(hours=2)
        data = {"sleep": 7200, "sleep_running": True, "sleep_end_at": end.isoformat(sep=" ")}
        journal = make_journal(data, self.current)
        journal("rest_to_sleep", 600, 0, at_dt=self.current)
        self.assertEqual(datetime.fromisoformat(data["sleep_end_at"]), end - timedelta(seconds=600))
        self.assertEqual(data["sleep"], 6600)

    def test_sleep_to_rest_moves_running_sleep_end_later(self):
        end = self.current + timedelta(hours=2)
        data = {"sleep": 7200, "sleep_running": True, "sleep_end_at": end.isoformat(sep=" ")}
        journal = make_journal(data, self.current)
        journal("sleep_to_rest", 600, 0, at_dt=self.current)
        self.assertEqual(datetime.fromisoformat(data["sleep_end_at"]), end + timedelta(seconds=600))
        self.assertEqual(data["sleep"], 7800)

    def test_sleep_balance_never_becomes_negative(self):
        data = {"sleep": 120, "sleep_running": False}
        journal = make_journal(data, self.current)
        journal("rest_to_sleep", 600, 0, at_dt=self.current)
        self.assertEqual(data["sleep"], 0)

    def test_version_and_offline_page_shell_are_present(self):
        self.assertIn('APP_VERSION = "44.0.13"', SOURCE)
        self.assertIn('id="offline-save"', SOURCE)
        self.assertIn('const EMBEDDED_TOKEN =', SOURCE)
        self.assertIn('const OFFLINE_API_BASE =', SOURCE)
        self.assertIn('const EMBEDDED_CLOCK_OFFSET_MS = 0;', SOURCE)
        self.assertIn('function apiUrl(path)', SOURCE)
        self.assertIn('offset_ms=', SOURCE)
        self.assertIn('self._send_offline_download(offline_html)', SOURCE)
        self.assertIn('Content-Disposition', SOURCE)
        self.assertIn('Access-Control-Allow-Origin', SOURCE)
        self.assertIn('Access-Control-Allow-Private-Network', SOURCE)
        self.assertIn('def do_OPTIONS(self):', SOURCE)

    def test_operation_buttons_are_not_disabled_by_final_sync(self):
        start = SOURCE.index('MOBILE_HTML = r"""')
        html = SOURCE[start:SOURCE.index('"""', start + 20)]
        self.assertIn("function act(a){", html)
        act = html[html.index("function act(a){"):html.index("document.addEventListener('visibilitychange'")]
        self.assertNotIn("if(finalizing)return", act)
        self.assertNotIn(".grid button').forEach(b=>b.disabled", html)
        self.assertIn("writeQueue(q)", act)


if __name__ == "__main__":
    unittest.main(verbosity=2)
