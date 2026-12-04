from __future__ import annotations

import ctypes
import ctypes.wintypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime

APP_ID = "FocusTimerUltimatePro"
MANIFEST_URL = "https://raw.githubusercontent.com/MEGU612168/focus-timer-updates/main/stable.json"
APP_DIR_NAME = "FocusTimerUltimatePro"
APP_EXE_NAME = "FocusTimer.exe"
APP_WINDOW_TITLE = "Focus Timer ULTIMATE PRO"
USER_AGENT = "FocusTimer-OneTime-Repair/1.0"


class RepairError(RuntimeError):
    pass


def local_app_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise RepairError("WindowsのLOCALAPPDATAフォルダを取得できません。")
    return Path(base) / APP_DIR_NAME


def validate_manifest(manifest: object) -> dict:
    if not isinstance(manifest, dict):
        raise RepairError("更新情報の形式が正しくありません。")
    if manifest.get("app_id") != APP_ID:
        raise RepairError("Focus Timer用の更新情報ではありません。")
    version = str(manifest.get("version", "")).strip()
    parts = version.split(".")
    if len(parts) < 2 or len(parts) > 4 or any(not p.isdigit() for p in parts):
        raise RepairError("更新バージョンの形式が正しくありません。")
    url = str(manifest.get("download_url", "")).strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise RepairError("更新ファイルのURLが安全なHTTPSではありません。")
    digest = str(manifest.get("sha256", "")).strip().lower()
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise RepairError("更新ファイルのSHA-256が正しくありません。")
    return {"version": version, "url": url, "sha256": digest}


def fetch_manifest() -> dict:
    request = urllib.request.Request(
        MANIFEST_URL,
        headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"},
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            if urllib.parse.urlparse(response.geturl()).scheme != "https":
                raise RepairError("HTTPS以外へのリダイレクトを拒否しました。")
            raw = response.read(1024 * 1024 + 1)
    except RepairError:
        raise
    except Exception as exc:
        raise RepairError("GitHubから更新情報を取得できませんでした。\n" + str(exc)) from exc
    if len(raw) > 1024 * 1024:
        raise RepairError("更新情報ファイルが大きすぎます。")
    try:
        return validate_manifest(json.loads(raw.decode("utf-8-sig")))
    except RepairError:
        raise
    except Exception as exc:
        raise RepairError("更新情報を読み取れませんでした。\n" + str(exc)) from exc


def download_verified_exe(manifest: dict, destination: Path) -> None:
    request = urllib.request.Request(manifest["url"], headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    total = 0
    partial = destination.with_suffix(destination.suffix + ".part")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as output:
            if urllib.parse.urlparse(response.geturl()).scheme != "https":
                raise RepairError("HTTPS以外へのリダイレクトを拒否しました。")
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 500 * 1024 * 1024:
                    raise RepairError("更新ファイルが大きすぎます。")
                digest.update(chunk)
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if total < 1024:
            raise RepairError("ダウンロードしたEXEが小さすぎます。")
        if digest.hexdigest().lower() != manifest["sha256"]:
            raise RepairError("SHA-256が一致しません。安全のため適用を中止しました。")
        with partial.open("rb") as source:
            if source.read(2) != b"MZ":
                raise RepairError("ダウンロードしたファイルはWindows EXEではありません。")
        os.replace(partial, destination)
    except Exception:
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def running_focus_timer_processes() -> list[dict]:
    command = r"""
$items = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='FocusTimer.exe'" |
  Where-Object { $_.ExecutablePath } |
  ForEach-Object { [pscustomobject]@{ process_id=[int]$_.ProcessId; path=[string]$_.ExecutablePath } })
ConvertTo-Json -InputObject $items -Compress
"""
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True, text=True, timeout=15, check=False,
    )
    if result.returncode != 0:
        raise RepairError("起動中のFocus Timerを確認できませんでした。\n" + result.stderr.strip())
    raw = result.stdout.strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RepairError("起動中アプリの情報を読み取れませんでした。") from exc
    if isinstance(parsed, dict):
        parsed = [parsed]
    return [item for item in parsed if isinstance(item, dict)]


def request_graceful_close(process_ids: set[int]) -> int:
    if not process_ids:
        return 0
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_windows = user32.EnumWindows
    get_window_pid = user32.GetWindowThreadProcessId
    get_text_length = user32.GetWindowTextLengthW
    get_text = user32.GetWindowTextW
    post_message = user32.PostMessageW

    enum_windows.argtypes = [ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM),
                             ctypes.wintypes.LPARAM]
    enum_windows.restype = ctypes.wintypes.BOOL
    get_window_pid.argtypes = [ctypes.wintypes.HWND, ctypes.POINTER(ctypes.wintypes.DWORD)]
    get_window_pid.restype = ctypes.wintypes.DWORD
    get_text_length.argtypes = [ctypes.wintypes.HWND]
    get_text_length.restype = ctypes.c_int
    get_text.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.LPWSTR, ctypes.c_int]
    get_text.restype = ctypes.c_int
    post_message.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.UINT,
                             ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
    post_message.restype = ctypes.wintypes.BOOL

    sent = 0
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

    def callback(hwnd, _):
        nonlocal sent
        pid = ctypes.wintypes.DWORD()
        get_window_pid(hwnd, ctypes.byref(pid))
        if int(pid.value) not in process_ids:
            return True
        length = get_text_length(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        get_text(hwnd, buffer, length + 1)
        if buffer.value == APP_WINDOW_TITLE:
            if post_message(hwnd, 0x0010, 0, 0):  # WM_CLOSE
                sent += 1
        return True

    enum_windows(callback_type(callback), 0)
    return sent


def close_running_focus_timer(timeout_seconds: float = 25.0) -> None:
    processes = running_focus_timer_processes()
    if not processes:
        return
    pids = {int(p["process_id"]) for p in processes if p.get("process_id")}
    sent = request_graceful_close(pids)
    if sent == 0:
        raise RepairError(
            "起動中のFocus Timerを安全に閉じられませんでした。\n"
            "Focus Timerのウィンドウを通常の×ボタンで閉じてから、修復ツールをもう一度実行してください。"
        )
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if not running_focus_timer_processes():
            return
        time.sleep(0.4)
    remaining = running_focus_timer_processes()
    if remaining:
        paths = "\n".join(str(p.get("path", "")) for p in remaining)
        raise RepairError(
            "Focus Timerが正常終了するのを確認できませんでした。安全のため強制終了はしていません。\n"
            "Focus Timerのウィンドウを×で閉じてから、もう一度修復ツールを実行してください。\n\n"
            + paths
        )


def backup_user_data(app_dir: Path) -> None:
    names = ("simple_timer_data.json", "simple_timer_data.json.bak",
             "timer_data.json", "timer_data.json.bak")
    existing = [app_dir / name for name in names if (app_dir / name).is_file()]
    if not existing:
        return
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = app_dir / "repair_backups" / stamp
    backup_dir.mkdir(parents=True, exist_ok=True)
    for source in existing:
        shutil.copy2(source, backup_dir / source.name)


def create_start_menu_shortcut(exe_path: Path) -> None:
    shortcut = Path(os.environ.get("APPDATA", str(Path.home()))) / (
        "Microsoft/Windows/Start Menu/Programs/Focus Timer ULTIMATE PRO.lnk"
    )
    shortcut.parent.mkdir(parents=True, exist_ok=True)
    escaped_exe = str(exe_path).replace("'", "''")
    escaped_dir = str(exe_path.parent).replace("'", "''")
    escaped_shortcut = str(shortcut).replace("'", "''")
    command = (
        "$w = New-Object -ComObject WScript.Shell; "
        f"$s = $w.CreateShortcut('{escaped_shortcut}'); "
        f"$s.TargetPath = '{escaped_exe}'; "
        f"$s.WorkingDirectory = '{escaped_dir}'; "
        "$s.Description = 'Focus Timer ULTIMATE PRO'; $s.Save()"
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True, text=True, timeout=15, check=False,
    )


def install_and_launch() -> str:
    if sys.platform != "win32":
        raise RepairError("この修復ツールはWindows専用です。")
    app_dir = local_app_dir()
    app_dir.mkdir(parents=True, exist_ok=True)
    manifest = fetch_manifest()
    staged = app_dir / "updates" / ("FocusTimer_" + manifest["version"] + ".exe")
    download_verified_exe(manifest, staged)

    # Close the old v43 process through its normal WM_CLOSE handler so close_window()
    # persists the timer state before the executable path is changed.
    close_running_focus_timer()
    backup_user_data(app_dir)

    target = app_dir / APP_EXE_NAME
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    previous = app_dir / (APP_EXE_NAME + "." + stamp + ".previous")
    if target.is_file():
        shutil.copy2(target, previous)

    temp_target = app_dir / (".FocusTimer.install." + str(os.getpid()) + ".tmp")
    try:
        shutil.copy2(staged, temp_target)
        digest = hashlib.sha256(temp_target.read_bytes()).hexdigest()
        if digest != manifest["sha256"]:
            raise RepairError("インストール直前のSHA-256検証に失敗しました。")
        last_error = None
        for _ in range(15):
            try:
                os.replace(temp_target, target)
                last_error = None
                break
            except OSError as exc:
                last_error = exc
                time.sleep(0.4)
        if last_error is not None:
            raise RepairError("新しいEXEを配置できませんでした。\n" + str(last_error))
    finally:
        try:
            temp_target.unlink(missing_ok=True)
        except OSError:
            pass

    create_start_menu_shortcut(target)
    subprocess.Popen([str(target)], cwd=str(app_dir), close_fds=True)
    try:
        staged.unlink(missing_ok=True)
    except OSError:
        pass
    return manifest["version"]


def show_result(title: str, message: str, error: bool = False) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        if error:
            messagebox.showerror(title, message, parent=root)
        else:
            messagebox.showinfo(title, message, parent=root)
        root.destroy()
    except Exception:
        print(title + "\n\n" + message)


def main() -> int:
    try:
        version = install_and_launch()
        show_result(
            "Focus Timer 修復完了",
            f"Focus Timer v{version}をインストールして起動しました。\n\n"
            "既存の記録・設定はそのまま引き継いでいます。\n"
            "次回からはスタートメニューの「Focus Timer ULTIMATE PRO」から起動してください。\n"
            "今までのDownloads内のv43フォルダは削除しなくて大丈夫です。",
        )
        return 0
    except Exception as exc:
        show_result("Focus Timer 修復", str(exc), error=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
