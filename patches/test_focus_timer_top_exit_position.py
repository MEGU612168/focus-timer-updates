import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().with_name("FocusTimer.py")


def load_helper():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    node = next(
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "normal_rect_for_top_exit"
    )
    namespace = {"NORMAL_W": 760, "NORMAL_H": 620}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace["normal_rect_for_top_exit"]


class TopExitPositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.make_rect = load_helper()

    def test_saved_normal_coordinates_are_used_for_full_size_window(self):
        self.assertEqual(
            self.make_rect([1320, 460, 250, 140]),
            [1320, 460, 760, 620],
        )

    def test_invalid_normal_rect_is_rejected(self):
        with self.assertRaises(ValueError):
            self.make_rect([10])

    def test_top_exit_captures_normal_position_before_mode_switch(self):
        start = self.source.index("def toggle_top():")
        end = self.source.index("\n\n# ============================================================\n# MAIN / COMPACT", start)
        body = self.source[start:end]
        capture = body.index('normal_rect_to_restore = list(data["window"]["normal"])')
        switch = body.index("top_mode = False")
        self.assertLess(capture, switch)

    def test_normal_position_is_reapplied_after_window_rebuild(self):
        start = self.source.index("def toggle_top():")
        end = self.source.index("\n\n# ============================================================\n# MAIN / COMPACT", start)
        body = self.source[start:end]
        build = body.index("build_main_layout()")
        restore = body.index("restore_normal_window_position_after_top")
        update = body.index("update_ui()", build)
        self.assertLess(build, update)
        self.assertLess(update, restore)

    def test_restore_is_delayed_until_window_manager_finishes_frame_change(self):
        self.assertIn(
            "root.after_idle(lambda: root.after(180, apply_saved_position))",
            self.source,
        )
        self.assertIn("root.update_idletasks()\n            apply_window_rect(target)", self.source)

    def test_normal_and_top_positions_remain_separate(self):
        self.assertIn('data["window"]["compact"]', self.source)
        self.assertIn('data["window"]["normal"]', self.source)
        self.assertIn("compact_position_initialized", self.source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
