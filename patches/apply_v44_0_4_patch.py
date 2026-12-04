from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp"
PATCHES = ROOT / "patches"

app_path = APP / "FocusTimer.py"
with app_path.open("r", encoding="utf-8", newline="") as stream:
    source = stream.read()
if source.count('APP_VERSION = "44.0.3"') != 1:
    raise SystemExit("Expected exactly one v44.0.3 version declaration.")
source = source.replace('APP_VERSION = "44.0.3"', 'APP_VERSION = "44.0.4"', 1)
with app_path.open("w", encoding="utf-8", newline="") as stream:
    stream.write(source)

updater_path = APP / "focus_timer_updater.py"
with updater_path.open("r", encoding="utf-8", newline="") as stream:
    updater = stream.read()
marker = "def build_powershell_update_script() -> str:"
if updater.count(marker) != 1:
    raise SystemExit("Could not locate PowerShell updater builder.")
fragment = (PATCHES / "build_powershell_update_script_v4.pyfrag").open(
    "r", encoding="utf-8", newline=""
).read()
if not fragment.startswith(marker):
    raise SystemExit("Invalid PowerShell update patch.")
updater = updater[:updater.index(marker)] + fragment
with updater_path.open("w", encoding="utf-8", newline="") as stream:
    stream.write(updater)

shutil.copy2(PATCHES / "test_updater_single_instance_v4.py", APP / "test_update_process_exit.py")
shutil.copy2(PATCHES / "test_update_file_move_integration.py", APP / "test_update_file_move_integration.py")

assert 'APP_VERSION = "44.0.4"' in source
assert "[System.IO.File]::Move($TargetFull, $rollbackPath)" in updater
assert "[System.IO.File]::Move($replaceTemp, $TargetFull)" in updater
assert "[System.IO.File]::Replace(" not in updater
assert "Additional Focus Timer instance detected" in updater
print("Applied v44.0.4 File.Move updater patch.")
