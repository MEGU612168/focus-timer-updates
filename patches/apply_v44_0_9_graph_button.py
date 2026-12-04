from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp"
app_path = APP / "FocusTimer.py"
source = app_path.read_text(encoding="utf-8")

old_version = 'APP_VERSION = "44.0.8"'
if source.count(old_version) != 1:
    raise SystemExit(f"Expected v44.0.8 source exactly once, found {source.count(old_version)}.")
source = source.replace(old_version, 'APP_VERSION = "44.0.9"', 1)

history_graph_button = '''    tk.Button(
        title_row,
        text="グラフ",
        width=8,
        command=show_activity_graph,
    ).pack(side="right")

'''
if source.count(history_graph_button) != 1:
    raise SystemExit(
        "Could not uniquely locate the History window graph button. "
        "Refusing to remove or relocate an unexpected control."
    )
source = source.replace(history_graph_button, "", 1)

top_button = '''tk.Button(
    drag_bar,
    text="TOP",
    width=8,
    command=toggle_top,
).pack(
    side="left"
)

bind_drag_tree(
    drag_bar
)'''
new_top_bar = '''tk.Button(
    drag_bar,
    text="TOP",
    width=8,
    command=toggle_top,
).pack(
    side="left"
)

tk.Button(
    drag_bar,
    text="グラフ",
    width=8,
    command=show_activity_graph,
).pack(
    side="right"
)

bind_drag_tree(
    drag_bar
)'''
if source.count(top_button) != 1:
    raise SystemExit(
        "Could not uniquely locate the TOP drag bar. "
        "Refusing to add the graph button to an uncertain location."
    )
source = source.replace(top_button, new_top_bar, 1)

if source.count('text="グラフ"') != 1:
    raise SystemExit("Expected exactly one graph button after relocation.")
if "command=show_activity_graph" not in source:
    raise SystemExit("Graph button command is missing.")
if 'APP_VERSION = "44.0.9"' not in source:
    raise SystemExit("Version bump to v44.0.9 failed.")

app_path.write_text(source, encoding="utf-8", newline="")
print("Moved the graph button from History to the top-right of the main drag bar.")
