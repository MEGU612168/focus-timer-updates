import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().with_name("FocusTimer.py")


def load_pure_helpers():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    wanted = {"compact_position_was_saved", "resolve_compact_rect_for_top"}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    if {n.name for n in nodes} != wanted:
        raise AssertionError("window-position helper functions are missing")
    module = ast.Module(body=nodes, type_ignores=[])
    namespace = {"COMPACT_W": 250, "COMPACT_H": 140}
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace


class WindowPositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.helpers = load_pure_helpers()

    def test_first_top_entry_inherits_normal_position(self):
        normal = [1260, 540, 760, 620]
        default_compact = [20, 20, 250, 140]
        result = self.helpers["resolve_compact_rect_for_top"](normal, default_compact, False)
        self.assertEqual(result, [1260, 540, 250, 140])

    def test_later_top_entry_restores_its_own_saved_position(self):
        normal = [1260, 540, 760, 620]
        saved_top = [12, 18, 250, 140]
        result = self.helpers["resolve_compact_rect_for_top"](normal, saved_top, True)
        self.assertEqual(result, [12, 18, 250, 140])

    def test_old_custom_top_position_is_preserved_during_migration(self):
        was_saved = self.helpers["compact_position_was_saved"]
        self.assertTrue(was_saved([40, 70, 250, 140], [20, 20, 250, 140]))
        self.assertFalse(was_saved([20, 20, 250, 140], [20, 20, 250, 140]))
        self.assertFalse(was_saved(None, [20, 20, 250, 140]))

    def test_position_records_are_separate_per_mode(self):
        self.assertIn('data["window"]["compact_position_initialized"] = True', self.source)
        save_fn = next(n for n in ast.parse(self.source).body if isinstance(n, ast.FunctionDef) and n.name == "save_position")
        body = ast.unparse(save_fn)
        self.assertIn("data['window']['compact']", body)
        self.assertIn("data['window']['normal']", body)
        self.assertLess(body.index("if top_mode"), body.index("else:"))

    def test_native_window_move_is_debounced_and_persisted(self):
        self.assertIn('root.bind(\n    "<Configure>",\n    _on_root_geometry_configure,', self.source)
        self.assertIn("_WINDOW_GEOMETRY_DEBOUNCE_MS = 300", self.source)
        configure_fn = next(
            n for n in ast.parse(self.source).body
            if isinstance(n, ast.FunctionDef) and n.name == "_save_position_after_configure"
        )
        self.assertIn("save_position()", ast.unparse(configure_fn))

    def test_mode_switch_saves_before_and_after_transition(self):
        tree = ast.parse(self.source)
        toggle = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "toggle_top")
        body = ast.unparse(toggle)
        self.assertIn("save_position()", body)
        self.assertIn("resolve_compact_rect_for_top", body)
        self.assertIn("root.after(900, _finish_window_mode_transition)", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
