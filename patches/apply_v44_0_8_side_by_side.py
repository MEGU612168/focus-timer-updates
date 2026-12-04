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

old = 'APP_VERSION = "44.0.8"'
new = '''APP_VERSION = "44.0.8"

# CI and installer verification: do not initialize Tk or touch personal timer data.
if "--version-check" in sys.argv:
    try:
        output = sys.argv[sys.argv.index("--version-check") + 1]
        with open(output, "w", encoding="utf-8") as stream:
            json.dump({"ok": True, "version": APP_VERSION}, stream)
    except Exception:
        raise SystemExit(2)
    raise SystemExit(0)

# All new versions share one Windows mutex so two version folders cannot write
# to the same timer_data.json at the same time.
FOCUS_TIMER_MUTEX_HANDLE = None
if sys.platform == "win32":
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        mutex_handle = kernel32.CreateMutexW(None, False, "Local\\\\FocusTimerUltimatePro.SingleInstance")
        if mutex_handle:
            FOCUS_TIMER_MUTEX_HANDLE = mutex_handle
            if ctypes.get_last_error() == 183:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.MessageBoxW(
                    None,
                    "Focus Timerは既に起動しています。",
                    "Focus Timer",
                    0x40,
                )
                raise SystemExit(0)
    except SystemExit:
        raise
    except Exception:
        # A mutex API failure must not prevent a timer from starting.
        pass
'''
if source.count(old) != 1:
    raise SystemExit("Could not insert the v44.0.8 startup/version block.")
source = source.replace(old, new, 1)

app_path.write_text(source, encoding="utf-8", newline="")
print("Applied v44.0.8 side-by-side updater and immutable versioned installation.")
