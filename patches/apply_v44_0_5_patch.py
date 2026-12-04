from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp"
source_path = APP / "FocusTimer.py"

with source_path.open("r", encoding="utf-8", newline="") as stream:
    source = stream.read()

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly 1 occurrence, found {count}")
    source = source.replace(old, new, 1)


if source.count('APP_VERSION = "44.0.4"') != 1:
    raise SystemExit("Expected v44.0.4 source exactly once.")
source = source.replace('APP_VERSION = "44.0.4"', 'APP_VERSION = "44.0.5"', 1)

replace_once(
'''            # REST開始時にストップウォッチを自動表示する（F6で切替可能）。
            "stopwatch_on_rest": True,''',
'''            # REST開始時にIndependent Alarmを自動表示する（F6で切替可能）。
            "independent_alarm_on_rest": True,''',
"new default setting",
)

replace_once(
'''    # 既存の設定ファイルにも新しいREST時ストップウォッチ設定だけを追加する。
    s["stopwatch_on_rest"] = bool(s.get("stopwatch_on_rest", True))''',
'''    # 旧REST時ストップウォッチ設定をIndependent Alarmの自動表示設定へ移行する。
    s["independent_alarm_on_rest"] = bool(
        s.get("independent_alarm_on_rest", True)
    )
    s.pop("stopwatch_on_rest", None)''',
"settings migration",
)

replace_once(
'''    if action == "rest":
        close_study_segment(transition_dt)
        cancel_alarm(hide_window=False)
        cancel_sleep(transition_dt)
        start_rest_segment(transition_dt)
        mode = "rest"
        data["mode"] = mode
        data["last_tick_at"] = transition_dt.isoformat(sep=" ")
        show_alarm_window()
        return''',
'''    if action == "rest":
        close_study_segment(transition_dt)
        cancel_alarm(hide_window=True)
        cancel_sleep(transition_dt)
        start_rest_segment(transition_dt)
        mode = "rest"
        data["mode"] = mode
        data["last_tick_at"] = transition_dt.isoformat(sep=" ")
        hide_stopwatch_window()
        if data["settings"].get("independent_alarm_on_rest", True):
            show_alarm_window()
        return''',
"mobile REST transition",
)

replace_once(
'''    if data["settings"].get("stopwatch_on_rest", True):
        open_stopwatch_window()

    play_alert_sound("sleep")''',
'''    hide_stopwatch_window()
    if data["settings"].get("independent_alarm_on_rest", True):
        show_alarm_window()

    play_alert_sound("sleep")''',
"sleep-to-REST transition",
)

old_functions = '''def apply_rest_stopwatch_setting(enabled=None):
    """REST中のストップウォッチ自動表示設定を保存して即時反映する。"""
    if enabled is None:
        enabled = bool(data["settings"].get("stopwatch_on_rest", True))
    enabled = bool(enabled)
    data["settings"]["stopwatch_on_rest"] = enabled
    try:
        if rest_stopwatch_auto_var is not None:
            rest_stopwatch_auto_var.set(enabled)
    except Exception:
        pass
    save()
    if mode == "rest":
        if enabled:
            open_stopwatch_window()
        else:
            hide_stopwatch_window()
    return enabled


def toggle_rest_stopwatch_setting():
    enabled = not bool(data["settings"].get("stopwatch_on_rest", True))
    apply_rest_stopwatch_setting(enabled)
    return enabled'''
new_functions = '''def apply_rest_alarm_setting(enabled=None):
    """REST中のIndependent Alarm自動表示設定を保存して即時反映する。"""
    if enabled is None:
        enabled = bool(data["settings"].get("independent_alarm_on_rest", True))
    enabled = bool(enabled)
    data["settings"]["independent_alarm_on_rest"] = enabled
    try:
        if rest_alarm_auto_var is not None:
            rest_alarm_auto_var.set(enabled)
    except Exception:
        pass
    save()
    if mode == "rest":
        if enabled:
            show_alarm_window()
        else:
            # ウィンドウだけ隠し、独立アラームのカウントダウンは止めない。
            hide_alarm_window()
    return enabled


def toggle_rest_alarm_setting():
    enabled = not bool(data["settings"].get("independent_alarm_on_rest", True))
    return apply_rest_alarm_setting(enabled)'''
replace_once(old_functions, new_functions, "REST shortcut functions")

old_rest_stopwatch_hide = '''    if was_rest and data["settings"].get("stopwatch_on_rest", True):
        hide_stopwatch_window()

'''
old_rest_stopwatch_count = source.count(old_rest_stopwatch_hide)
if old_rest_stopwatch_count != 2:
    raise SystemExit(
        f"Expected the old REST stopwatch hide block in Study and Sleep transitions, found {old_rest_stopwatch_count}"
    )
source = source.replace(old_rest_stopwatch_hide, "", 2)

replace_once(
'''    cancel_alarm(
        hide_window=False
    )

    cancel_sleep()

    start_rest_segment(transition_dt)''',
'''    cancel_alarm(
        hide_window=True
    )

    cancel_sleep()

    start_rest_segment(transition_dt)''',
"hide prior independent alarm at REST transition",
)

replace_once(
'''    touch_tick()
    save()

    show_alarm_window()
    if data["settings"].get("stopwatch_on_rest", True):
        open_stopwatch_window()
    update_ui()''',
'''    touch_tick()
    save()

    hide_stopwatch_window()
    if data["settings"].get("independent_alarm_on_rest", True):
        show_alarm_window()
    update_ui()''',
"start_rest display",
)



replace_once(
'''rest_stopwatch_auto_var = tk.BooleanVar(
    value=bool(data["settings"].get("stopwatch_on_rest", True))
)
opt.add_checkbutton(
    label="REST時にストップウォッチを自動表示（F6）",
    variable=rest_stopwatch_auto_var,
    command=lambda: apply_rest_stopwatch_setting(rest_stopwatch_auto_var.get()),
)
opt.add_separator()''',
'''rest_alarm_auto_var = tk.BooleanVar(
    value=bool(data["settings"].get("independent_alarm_on_rest", True))
)
opt.add_command(
    label="Independent Alarmを隠す（F5）",
    command=hide_alarm_window,
)
opt.add_checkbutton(
    label="REST時にIndependent Alarmを自動表示（F6）",
    variable=rest_alarm_auto_var,
    command=lambda: apply_rest_alarm_setting(rest_alarm_auto_var.get()),
)
opt.add_separator()''',
"Options menu and F5/F6 settings",
)

replace_once(
'''    5: hide_stopwatch_window,       # F5: ストップウォッチの×ボタンと同じ
    6: toggle_rest_stopwatch_setting,  # F6: REST時の自動表示ON/OFF''',
'''    5: hide_alarm_window,           # F5: Independent Alarmを隠す（カウントダウンは継続）
    6: toggle_rest_alarm_setting,   # F6: REST時のIndependent Alarm自動表示ON/OFF''',
"global hotkey bindings",
)

replace_once(
'''if mode == "rest":
    show_alarm_window()
    if data["settings"].get("stopwatch_on_rest", True):
        open_stopwatch_window()''',
'''if mode == "rest":
    hide_stopwatch_window()
    if data["settings"].get("independent_alarm_on_rest", True):
        show_alarm_window()''',
"startup REST display",
)

legacy_stopwatch_refs = [
    line for line in source.splitlines()
    if "stopwatch_on_rest" in line
]
if len(legacy_stopwatch_refs) != 1:
    raise SystemExit(
        "The old REST stopwatch key may only appear in the one-time migration fallback."
    )
if "rest_stopwatch_auto_var" in source or "toggle_rest_stopwatch_setting" in source:
    raise SystemExit("Legacy REST stopwatch option/shortcut still referenced.")
if source.count("def apply_rest_alarm_setting(") != 1:
    raise SystemExit("Independent Alarm setting handler missing.")
if "5: hide_alarm_window" not in source or "6: toggle_rest_alarm_setting" not in source:
    raise SystemExit("F5/F6 Independent Alarm shortcut bindings missing.")
if 'APP_VERSION = "44.0.5"' not in source:
    raise SystemExit("Version bump failed.")

with source_path.open("w", encoding="utf-8", newline="") as stream:
    stream.write(source)

print("Applied v44.0.5: REST uses Independent Alarm (not Stopwatch); F5 hides alarm, F6 toggles its REST auto-display.")
