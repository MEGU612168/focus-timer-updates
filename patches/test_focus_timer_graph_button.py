import ast
import unittest
from pathlib import Path

SOURCE = Path("FocusTimer.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


class GraphButtonPlacementTests(unittest.TestCase):
    def test_version_is_44_0_9(self):
        self.assertIn('APP_VERSION = "44.0.9"', SOURCE)

    def test_top_button_remains_on_left_of_top_bar(self):
        block = SOURCE[
            SOURCE.index("drag_bar = tk.Frame("):
            SOURCE.index("# SHORTCUT", SOURCE.index("drag_bar = tk.Frame("))
        ]
        self.assertIn('text="TOP"', block)
        self.assertIn('command=toggle_top', block)
        self.assertIn('side="left"', block)

    def test_graph_button_is_on_right_of_same_top_bar(self):
        block = SOURCE[
            SOURCE.index("drag_bar = tk.Frame("):
            SOURCE.index("# SHORTCUT", SOURCE.index("drag_bar = tk.Frame("))
        ]
        self.assertIn('text="グラフ"', block)
        self.assertIn('command=show_activity_graph', block)
        self.assertIn('side="right"', block)
        self.assertLess(block.index('text="TOP"'), block.index('text="グラフ"'))

    def test_history_window_no_longer_contains_graph_button(self):
        start = SOURCE.index("def show_history():")
        end = SOURCE.index("def show_history_summary():", start)
        history = SOURCE[start:end]
        self.assertNotIn('text="グラフ"', history)
        self.assertIn('text="History"', history)

    def test_graph_feature_remains_available(self):
        self.assertEqual(SOURCE.count("def show_activity_graph("), 1)
        self.assertIn("command=show_activity_graph", SOURCE)
        self.assertIn("def show_study_graph(", SOURCE)

    def test_only_one_visible_graph_button_remains(self):
        self.assertEqual(SOURCE.count('text="グラフ"'), 1)

    def test_source_compiles(self):
        compile(SOURCE, "FocusTimer.py", "exec")


if __name__ == "__main__":
    unittest.main(verbosity=2)
