from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp" / "FocusTimer.py"
source = APP.read_text(encoding="utf-8")

if source.count('APP_VERSION = "44.0.10"') != 1:
    raise SystemExit("Expected v44.0.10 source exactly once before window-position patch.")

anchor = '''def apply_window_rect(rect):
    x, y, w, h = rect

    root.geometry(
        f"{int(w)}x{int(h)}"
        f"+{int(x)}+{int(y)}"
    )
'''
insert = anchor + '''


def compact_position_was_saved(raw, fallback):
    """Detect a pre-v44.0.11 custom TOP position without replacing it."""
    if not isinstance(raw, list) or len(raw) < 2:
        return False
    try:
        return (int(raw[0]), int(raw[1])) != (int(fallback[0]), int(fallback[1]))
    except Exception:
        return False


def resolve_compact_rect_for_top(normal_rect, compact_rect, initialized):
    """Use normal coordinates once; thereafter keep TOP coordinates separate."""
    origin = compact_rect if initialized else normal_rect
    return [int(origin[0]), int(origin[1]), COMPACT_W, COMPACT_H]
'''
if source.count(anchor) != 1:
    raise SystemExit("Could not uniquely locate apply_window_rect().")
source = source.replace(anchor, insert, 1)

old = '''        "window": rects,
    }
'''
new = '''        "window": {
            **rects,
            "compact_position_initialized": False,
        },
    }
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate default window data.")
source = source.replace(old, new, 1)

old = '''    data["window"]["compact"] = normalize_compact_rect(
        data["window"].get(
            "compact"
        ),
        rects["compact"],
    )

    data["version"] = DATA_VERSION
'''
new = '''    data["window"]["compact"] = normalize_compact_rect(
        data["window"].get(
            "compact"
        ),
        rects["compact"],
    )
    if "compact_position_initialized" not in data["window"]:
        data["window"]["compact_position_initialized"] = compact_position_was_saved(
            data["window"].get("compact"), rects["compact"]
        )
    else:
        data["window"]["compact_position_initialized"] = bool(
            data["window"].get("compact_position_initialized")
        )

    data["version"] = DATA_VERSION
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate migrate() window normalization.")
source = source.replace(old, new, 1)

old = '''    data["window"]["compact"] = normalize_compact_rect(
        data["window"].get(
            "compact"
        ),
        rects["compact"],
    )


def load():
'''
new = '''    data["window"]["compact"] = normalize_compact_rect(
        data["window"].get(
            "compact"
        ),
        rects["compact"],
    )
    if "compact_position_initialized" not in data["window"]:
        data["window"]["compact_position_initialized"] = compact_position_was_saved(
            data["window"].get("compact"), rects["compact"]
        )
    else:
        data["window"]["compact_position_initialized"] = bool(
            data["window"].get("compact_position_initialized")
        )


def load():
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate normalize_loaded_data() window normalization.")
source = source.replace(old, new, 1)

old = '''    if top_mode:

        data["window"]["compact"] = [
            rect[0],
            rect[1],
            COMPACT_W,
            COMPACT_H,
        ]

    else:
'''
new = '''    if top_mode:

        data["window"]["compact"] = [
            rect[0],
            rect[1],
            COMPACT_W,
            COMPACT_H,
        ]
        data["window"]["compact_position_initialized"] = True

    else:
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate save_position() mode-specific branch.")
source = source.replace(old, new, 1)

anchor = '''def save_position():
    rect = get_window_rect()

    if top_mode:

        data["window"]["compact"] = [
            rect[0],
            rect[1],
            COMPACT_W,
            COMPACT_H,
        ]
        data["window"]["compact_position_initialized"] = True

    else:

        data["window"]["normal"] = rect

    save()
'''
addition = anchor + '''


_WINDOW_GEOMETRY_DEBOUNCE_MS = 300
_window_geometry_transition_until = 0.0
_window_geometry_save_after = None


def _save_position_after_configure():
    global _window_geometry_save_after
    _window_geometry_save_after = None
    try:
        if not root.winfo_exists() or root.state() == "iconic":
            return
        remaining = _window_geometry_transition_until - time.perf_counter()
        if remaining > 0:
            _window_geometry_save_after = root.after(
                max(100, int(remaining * 1000) + 50),
                _save_position_after_configure,
            )
            return
        save_position()
    except Exception:
        pass


def _on_root_geometry_configure(event=None):
    global _window_geometry_save_after
    if event is not None and getattr(event, "widget", None) is not root:
        return
    if time.perf_counter() < _window_geometry_transition_until:
        return
    try:
        if root.state() == "iconic":
            return
        if _window_geometry_save_after is not None:
            root.after_cancel(_window_geometry_save_after)
        _window_geometry_save_after = root.after(
            _WINDOW_GEOMETRY_DEBOUNCE_MS,
            _save_position_after_configure,
        )
    except Exception:
        pass


def _finish_window_mode_transition():
    global _window_geometry_transition_until
    _window_geometry_transition_until = 0.0
    save_position()
'''
if source.count(anchor) != 1:
    raise SystemExit("Could not uniquely locate save_position() for geometry persistence helpers.")
source = source.replace(anchor, addition, 1)

old = '''def toggle_top():
    global top_mode
    global compact_action

    save_position()

    if top_mode:
'''
new = '''def toggle_top():
    global top_mode
    global compact_action
    global _window_geometry_transition_until
    global _window_geometry_save_after

    # Save the position of the mode currently on screen before changing layout.
    save_position()
    if _window_geometry_save_after is not None:
        try:
            root.after_cancel(_window_geometry_save_after)
        except Exception:
            pass
        _window_geometry_save_after = None
    _window_geometry_transition_until = time.perf_counter() + 0.75

    if top_mode:
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate toggle_top() entry.")
source = source.replace(old, new, 1)

old = '''    else:

        top_mode = True
        compact_action = None

        compact_set_cursor(None)
'''
new = '''    else:

        # First TOP activation inherits the current normal position. Later TOP
        # activations use the last independently saved compact coordinates.
        data["window"]["compact"] = resolve_compact_rect_for_top(
            data["window"]["normal"],
            data["window"]["compact"],
            bool(data["window"].get("compact_position_initialized", False)),
        )
        data["window"]["compact_position_initialized"] = True
        save()

        top_mode = True
        compact_action = None

        compact_set_cursor(None)
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate TOP activation branch.")
source = source.replace(old, new, 1)

old = '''        apply_top_mode_geometry()
        update_ui()


# ============================================================
# MAIN / COMPACT
'''
new = '''        apply_top_mode_geometry()
        update_ui()

    # Save only after the destination window layout has settled.
    root.after(900, _finish_window_mode_transition)


# ============================================================
# MAIN / COMPACT
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate end of toggle_top().")
source = source.replace(old, new, 1)

old = '''bind_drag_tree(
    drag_bar
)


# ============================================================
# SHORTCUT
'''
new = '''bind_drag_tree(
    drag_bar
)

root.bind(
    "<Configure>",
    _on_root_geometry_configure,
    add="+",
)


# ============================================================
# SHORTCUT
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate root geometry binding point.")
source = source.replace(old, new, 1)

old = '''def close_window():

    stop_mobile_server()
'''
new = '''def close_window():

    save_position()

    stop_mobile_server()
'''
if source.count(old) != 1:
    raise SystemExit("Could not uniquely locate close_window().")
source = source.replace(old, new, 1)

source = source.replace('APP_VERSION = "44.0.10"', 'APP_VERSION = "44.0.11"', 1)
if source.count('APP_VERSION = "44.0.11"') != 1:
    raise SystemExit("Version bump to 44.0.11 failed.")

for required in (
    "compact_position_initialized",
    "resolve_compact_rect_for_top(",
    "_on_root_geometry_configure",
    "_finish_window_mode_transition",
    'root.bind(\n    "<Configure>"',
):
    if required not in source:
        raise SystemExit(f"Missing required window-position behavior: {required}")

APP.write_text(source, encoding="utf-8", newline="")
print("Applied v44.0.11 independent normal/TOP window-position persistence.")
