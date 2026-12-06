from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp" / "FocusTimer.py"
source = APP.read_text(encoding="utf-8")

if source.count('APP_VERSION = "44.0.11"') != 1:
    raise SystemExit("Expected v44.0.11 source exactly once before TOP-exit restoration patch.")

anchor = '''def apply_window_rect(rect):
    x, y, w, h = rect

    root.geometry(
        f"{int(w)}x{int(h)}"
        f"+{int(x)}+{int(y)}"
    )
'''
addition = anchor + '''


def normal_rect_for_top_exit(rect):
    """Build the full-size normal geometry from its independently saved rect."""
    if not isinstance(rect, (list, tuple)) or len(rect) < 2:
        raise ValueError("Saved normal window position is invalid.")
    return [
        int(rect[0]),
        int(rect[1]),
        NORMAL_W,
        NORMAL_H,
    ]


def restore_normal_window_position_after_top(rect):
    """Reapply normal geometry after Windows/Tk has finished changing decorations."""
    target = normal_rect_for_top_exit(rect)

    def apply_saved_position():
        try:
            if not root.winfo_exists() or top_mode:
                return
            # Let the WM process overrideredirect/menu/frame changes first.
            root.update_idletasks()
            apply_window_rect(target)
            root.update_idletasks()
        except Exception:
            pass

    # after_idle alone is too early on Windows: the non-override frame can be
    # re-created after Tk's idle queue. A short delayed re-apply wins that race.
    root.after_idle(lambda: root.after(180, apply_saved_position))
'''
if source.count(anchor) != 1:
    raise SystemExit("Could not uniquely locate apply_window_rect().")
source = source.replace(anchor, addition, 1)

start = source.index("def toggle_top():")
end = source.index("\n\n# ============================================================\n# MAIN / COMPACT", start)
block = source[start:end]

old = '''    if top_mode:

        top_mode = False'''
new = '''    if top_mode:

        # Preserve the saved normal-mode coordinates before TOP state changes.
        normal_rect_to_restore = list(data["window"]["normal"])

        top_mode = False'''
if block.count(old) != 1:
    raise SystemExit("Could not uniquely locate TOP-exit branch.")
block = block.replace(old, new, 1)

old = '''        build_main_layout()
        update_ui()

    else:'''
new = '''        build_main_layout()
        update_ui()

        # Re-apply the normal position after the decorated window is recreated.
        root.after(
            180,
            restore_normal_window_position_after_top,
            normal_rect_to_restore,
        )

    else:'''
if block.count(old) != 1:
    raise SystemExit("Could not uniquely locate normal-layout rebuild in TOP-exit branch.")
block = block.replace(old, new, 1)

if "restore_normal_window_position_after_top" not in block:
    raise SystemExit("TOP-exit restore call is missing.")

source = source[:start] + block + source[end:]
source = source.replace('APP_VERSION = "44.0.11"', 'APP_VERSION = "44.0.12"', 1)

if source.count('APP_VERSION = "44.0.12"') != 1:
    raise SystemExit("Version bump to v44.0.12 failed.")

# Verify the crucial ordering: capture old normal position, leave TOP mode,
# rebuild normal UI, then reapply the captured normal geometry.
check_start = source.index("def toggle_top():")
check_end = source.index("\n\n# ============================================================\n# MAIN / COMPACT", check_start)
toggle = source[check_start:check_end]
needles = [
    'normal_rect_to_restore = list(data["window"]["normal"])',
    'top_mode = False',
    'build_main_layout()',
    'root.after(\n            180,\n            restore_normal_window_position_after_top,\n            normal_rect_to_restore,',
]
positions = [toggle.find(n) for n in needles]
if any(p < 0 for p in positions) or positions != sorted(positions):
    raise SystemExit("TOP-exit normal-position restoration order is incorrect.")

APP.write_text(source, encoding="utf-8", newline="")
print("Applied v44.0.12 explicit TOP-exit normal-position restoration.")
