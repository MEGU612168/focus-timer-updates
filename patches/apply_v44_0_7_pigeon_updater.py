from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp"
PATCHES = ROOT / "patches"

updater_source = PATCHES / "focus_timer_update_channel_pigeon_style.py"
if not updater_source.is_file():
    raise SystemExit("Pigeon-style updater source is missing.")
shutil.copy2(updater_source, APP / "focus_timer_update_channel.py")
shutil.copy2(PATCHES / "test_focus_timer_pigeon_updater.py", APP / "test_focus_timer_pigeon_updater.py")
shutil.copy2(PATCHES / "test_stable_update_contract.py", APP / "test_stable_update_contract.py")

app_path = APP / "FocusTimer.py"
source = app_path.read_text(encoding="utf-8")
old_version = 'APP_VERSION = "44.0.6"'
if source.count(old_version) != 1:
    raise SystemExit("Expected the v44.0.6 source exactly once.")
source = source.replace(old_version, 'APP_VERSION = "44.0.7"', 1)

import_old = '''    validate_manifest_url,
)'''
import_new = '''    validate_manifest_url,
)
from focus_timer_update_channel import start_update_check as start_stable_update_check'''
if source.count(import_old) != 1:
    raise SystemExit("Could not uniquely locate updater import block.")
source = source.replace(import_old, import_new, 1)

start = source.find("def check_for_updates():")
if start < 0:
    raise SystemExit("check_for_updates() not found.")
end_marker = "\n\n# ============================================================\n# OPTIONS"
end = source.find(end_marker, start)
if end < 0:
    raise SystemExit("Could not find end of old updater UI block.")

replacement = '''def check_for_updates():
    """Pigeon-style one-click stable update check and application."""
    global _update_busy
    if _update_busy:
        messagebox.showinfo("アップデート", "更新処理を実行中です。")
        return
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        messagebox.showwarning("アップデート", "Windows EXE版で利用できます。")
        return

    _update_busy = True

    def ui_call(callback):
        try:
            root.after(0, callback)
        except Exception:
            pass

    def on_status(message):
        def apply_status():
            global _update_busy
            if str(message).startswith("最新バージョンです"):
                _update_busy = False
                messagebox.showinfo("アップデート", str(message))
            else:
                try:
                    root.title("Focus Timer ULTIMATE PRO — " + str(message))
                except Exception:
                    pass
        ui_call(apply_status)

    def on_apply():
        def close_after_save():
            try:
                messagebox.showinfo(
                    "アップデート",
                    "更新パッケージを検証しました。記録を保存して更新後に再起動します。",
                )
            except Exception:
                pass
            root.after(350, close_window)
        ui_call(close_after_save)

    def on_error(message):
        def show_error():
            global _update_busy
            _update_busy = False
            messagebox.showerror("アップデート", str(message))
        ui_call(show_error)

    app_root = os.path.dirname(os.path.abspath(sys.executable))
    start_stable_update_check(
        app_root=app_root,
        app_pid=os.getpid(),
        current_version=APP_VERSION,
        on_status=on_status,
        on_apply=on_apply,
        on_error=on_error,
    )


def _update_queue_tick():
    # Retained for compatibility with the existing Tk startup schedule.
    try:
        root.after(1000, _update_queue_tick)
    except Exception:
        pass
'''
source = source[:start] + replacement + source[end:]

old_source_menu = '''opt.add_command(
    label="アップデート元を設定",
    command=open_update_source_settings,
)
'''
if source.count(old_source_menu) != 1:
    raise SystemExit("Could not uniquely locate the obsolete manual update-source menu.")
source = source.replace(old_source_menu, "", 1)
if 'APP_VERSION = "44.0.7"' not in source:
    raise SystemExit("Version bump to v44.0.7 failed.")
if "start_stable_update_check(" not in source:
    raise SystemExit("Stable updater entry point was not connected.")

app_path.write_text(source, encoding="utf-8", newline="")
print("Applied Pigeon-style one-click updater integration v44.0.7.")
