from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp"
PATCHES = ROOT / "patches"

app_path = APP / "FocusTimer.py"
with app_path.open("r", encoding="utf-8", newline="") as f:\n    app = f.read()
old_version = 'APP_VERSION = "44.0.0"'
if app.count(old_version) != 1:
    raise SystemExit("Expected exactly one v44.0.0 version declaration.")
app = app.replace(old_version, 'APP_VERSION = "44.0.1"', 1)

launch_needle = '    target_path = os.path.abspath(sys.executable)\n    if not os.path.isfile(target_path):'
launch_replacement = (
    '    # Save all timer state before the helper closes or terminates this EXE.\n'
    '    if not save():\n'
    '        raise RuntimeError("更新前の記録保存に失敗しました。更新を中止しました。")\n'
    + launch_needle
)
if app.count(launch_needle) != 1:
    raise SystemExit("Could not locate the staged-update launcher safely.")
app = app.replace(launch_needle, launch_replacement, 1)
with app_path.open("w", encoding="utf-8", newline="") as f:\n    f.write(app)

updater_path = APP / "focus_timer_updater.py"
with updater_path.open("r", encoding="utf-8", newline="") as f:\n    updater = f.read()
start = updater.find("def build_powershell_update_script() -> str:")
if start < 0:
    raise SystemExit("Could not locate updater PowerShell builder.")
fragment = (PATCHES / "build_powershell_update_script.pyfrag").open("r", encoding="utf-8", newline="").read()
if not fragment.startswith("def build_powershell_update_script() -> str:"):
    raise SystemExit("Invalid updater patch fragment.")
with updater_path.open("w", encoding="utf-8", newline="") as f:\n    f.write(updater[:start] + fragment)

shutil.copy2(PATCHES / "test_update_process_exit.py", APP / "test_update_process_exit.py")

# Fail the build if the intended fixes did not land exactly.
final_app = app_path.read_text(encoding="utf-8")
final_updater = updater_path.read_text(encoding="utf-8")
assert 'APP_VERSION = "44.0.1"' in final_app
assert 'if not save():' in final_app
assert "Get-CimInstance -ClassName Win32_Process" in final_updater
assert "[System.IO.File]::Replace" in final_updater
print("Applied v44.0.1 updater and pre-update save patch.")
