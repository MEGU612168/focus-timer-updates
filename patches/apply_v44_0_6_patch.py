from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp"
PATCHES = ROOT / "patches"

updater_path = APP / "focus_timer_updater.py"
with updater_path.open("r", encoding="utf-8", newline="") as stream:
    updater = stream.read()

marker = "def build_powershell_update_script() -> str:"
if updater.count(marker) != 1:
    raise SystemExit("Could not locate updater PowerShell builder.")

fragment = (PATCHES / "build_powershell_update_script_v6.pyfrag").open(
    "r", encoding="utf-8", newline=""
).read()
if not fragment.startswith(marker):
    raise SystemExit("Invalid v44.0.6 PowerShell update patch.")

updater = updater[:updater.index(marker)] + fragment
with updater_path.open("w", encoding="utf-8", newline="") as stream:
    stream.write(updater)

app_path = APP / "FocusTimer.py"
with app_path.open("r", encoding="utf-8", newline="") as stream:
    source = stream.read()

if source.count('APP_VERSION = "44.0.5"') != 1:
    raise SystemExit("Expected v44.0.5 source exactly once.")
source = source.replace('APP_VERSION = "44.0.5"', 'APP_VERSION = "44.0.6"', 1)

old_args = '''            "-Backup", backup_path,
        ],'''
new_args = '''            "-Backup", backup_path,
            "-ExpectedSha256", manifest["sha256"],
            "-ExpectedVersion", manifest["version"],
        ],'''
if source.count(old_args) != 1:
    raise SystemExit("Could not find the exact updater launch arguments.")
source = source.replace(old_args, new_args, 1)

with app_path.open("w", encoding="utf-8", newline="") as stream:
    stream.write(source)

assert 'APP_VERSION = "44.0.6"' in source
assert '"-ExpectedSha256", manifest["sha256"]' in source
assert '"-ExpectedVersion", manifest["version"]' in source
assert "MoveFileEx" in updater
assert "Get-FileHash" in updater
assert "[System.IO.File]::Replace(" not in updater
assert "Write-Status 'success'" in updater
print("Applied v44.0.6: verified Windows updater, rollback, restart validation.")
