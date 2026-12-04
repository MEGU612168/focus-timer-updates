from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "FocusTimerApp"
PATCHES = ROOT / "patches"

shutil.copy2(PATCHES / "focus_timer_update_channel_side_by_side.py", APP / "focus_timer_update_channel.py")
shutil.copy2(PATCHES / "test_focus_timer_side_by_side.py", APP / "test_focus_timer_side_by_side.py")

app_path = APP / "FocusTimer.py"
source = app_path.read_text(encoding="utf-8")
if source.count('APP_VERSION = "44.0.7"') != 1:
    raise SystemExit("Expected v44.0.7 source exactly once.")
source = source.replace('APP_VERSION = "44.0.7"', 'APP_VERSION = "44.0.8"', 1)

version_anchor = 'APP_VERSION = "44.0.8"'
version_test = '''APP_VERSION = "44.0.8"

if "--version-check" in sys.argv:
    print(APP_VERSION)
    raise SystemExit(0)
'''
source = source.replace(version_anchor, version_test, 1)

# Single-instance guard for every build from this stable installation.
mutex_anchor = 'APP_VERSION = "44.0.8"'
mutex_code = '''APP_VERSION = "44.0.8"

FOCUS_TIMER_MUTEX_HANDLE = None
if sys.platform == "win32" and "--version-check" not in sys.argv:
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        mutex = kernel32.CreateMutexW(None, False, "Local\\\\FocusTimerUltimatePro.SingleInstance")
        if mutex:
            FOCUS_TIMER_MUTEX_HANDLE = mutex
            if ctypes.get_last_error() == 183:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.MessageBoxW(None, "Focus Timerは既に起動しています。", "Focus Timer", 0x40)
                raise SystemExit(0)
    except SystemExit:
        raise
    except Exception:
        pass
'''
# Replace the earlier injected version test section entirely with mutex-aware block.
source = source.replace(version_test, mutex_code, 1)

app_path.write_text(source, encoding="utf-8", newline="")
print("Applied v44.0.8 side-by-side versioned install architecture.")
