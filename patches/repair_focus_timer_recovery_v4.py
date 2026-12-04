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
USER_AGENT = "FocusTimer-OneTime-Recovery/2.0"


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


def focus_timer_root_windows() -> list[dict]:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_windows = user32.EnumWindows
    get_window_pid = user32.GetWindowThreadProcessId
    get_text_length = user32.GetWindowTextLengthW
    get_text = user32.GetWindowTextW

    callback_type = ctypes.WINFUNCTYPE(
        ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM
    )
    enum_windows.argtypes = [callback_type, ctypes.wintypes.LPARAM]
    enum_windows.restype = ctypes.wintypes.BOOL
    get_window_pid.argtypes = [
        ctypes.wintypes.HWND, ctypes.POINTER(ctypes.wintypes.DWORD)
    ]
    get_window_pid.restype = ctypes.wintypes.DWORD
    get_text_length.argtypes = [ctypes.wintypes.HWND]
    get_text_length.restype = ctypes.c_int
    get_text.argtypes = [
        ctypes.wintypes.HWND, ctypes.wintypes.LPWSTR, ctypes.c_int
    ]
    get_text.restype = ctypes.c_int

    windows = []

    def callback(hwnd, _):
        length = get_text_length(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        get_text(hwnd, buffer, length + 1)
        if buffer.value.strip() == APP_WINDOW_TITLE:
            pid = ctypes.wintypes.DWORD()
            get_window_pid(hwnd, ctypes.byref(pid))
            windows.append({
                "hwnd": int(hwnd),
                "process_id": int(pid.value),
                "title": buffer.value,
            })
        return True

    enum_windows(callback_type(callback), 0)
    return windows


def close_running_focus_timer(timeout_seconds: float = 25.0) -> None:
    processes = running_focus_timer_processes()
    windows = focus_timer_root_windows()

    if not processes and not windows:
        return

    # Never save/close competing in-memory snapshots together. The user confirmed
    # the correct instance is 03:13:40 with goal count 11; leave it open and ask
    # for the 05:51:35 / 17-count instance to be closed first.
    if len(windows) > 1:
        raise RepairError(
            "Focus Timerが複数起動しているため、データを守るため処理を中止しました。"
            "\n正しい「03:13:40・累計11回」の画面は残し、"
            "「05:51:35・累計17回」の画面だけを通常の×で閉じてください。"
            "\nその後、この復元ツールをもう一度実行してください。"
            "\nこの中止時点では保存データを変更していません。"
        )

    if len(windows) != 1:
        raise RepairError(
            "Focus Timerの実ウィンドウを一つだけ確認できませんでした。"
            "\n安全のため更新を中止しました。Focus Timerの画面を確認してから再実行してください。"
        )

    main_pid = int(windows[0]["process_id"])
    matching = [
        item for item in processes
        if int(item.get("process_id", 0)) == main_pid
    ]
    if not matching:
        raise RepairError(
            "画面と実行プロセスの対応を確認できませんでした。"
            "\n安全のため保存データには触れていません。"
        )

    target_path = os.path.normcase(os.path.abspath(str(matching[0]["path"])))
    sent = request_graceful_close({main_pid})
    if sent == 0:
        raise RepairError(
            "正しいFocus Timerを通常終了できませんでした。"
            "\n保存データには触れていません。"
            "\nFocus Timerの×ボタンで閉じてから、復元ツールをもう一度実行してください。"
        )

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        remaining = [
            item for item in running_focus_timer_processes()
            if os.path.normcase(os.path.abspath(str(item.get("path", "")))) == target_path
        ]
        if not remaining:
            return
        time.sleep(0.4)

    raise RepairError(
        "正しいFocus Timerが正常終了したことを確認できませんでした。"
        "\n強制終了やデータ上書きはしていません。"
        "\n×ボタンで閉じてから、復元ツールをもう一度実行してください。"
    )



def _safe_int(value):
    try:
        return max(0, int(float(value)))
    except Exception:
        return 0


def _candidate_score(data, path):
    history = data.get("history") if isinstance(data.get("history"), dict) else {}
    history_values = [_safe_int(value) for value in history.values()]
    session_count = sum(
        len(data.get(key, [])) if isinstance(data.get(key, []), list) else 0
        for key in ("study_sessions", "rest_sessions", "sleep_sessions", "study_adjustments", "deferred_history")
    )
    settings = data.get("settings") if isinstance(data.get("settings"), dict) else {}
    current_seconds = _safe_int(data.get("study", 0)) + _safe_int(data.get("calendar_study", 0))
    try:
        modified = path.stat().st_mtime
    except OSError:
        modified = 0
    return (
        len([value for value in history_values if value > 0]),
        sum(history_values),
        session_count,
        current_seconds,
        len(settings),
        modified,
    )


def _find_timer_data_files(app_dir: Path) -> list[Path]:
    names = {
        "simple_timer_data.json", "simple_timer_data.json.bak",
        "timer_data.json", "timer_data.json.bak",
    }
    found: dict[str, Path] = {}

    def add_from_dir(directory: Path):
        try:
            if not directory.is_dir():
                return
            for name in names:
                candidate = directory / name
                if candidate.is_file():
                    found[os.path.normcase(str(candidate.resolve()))] = candidate
            corrupt = directory / "simple_timer_data_corrupt"
            if corrupt.is_dir():
                for candidate in corrupt.glob("*.json"):
                    if candidate.is_file():
                        found[os.path.normcase(str(candidate.resolve()))] = candidate
        except OSError:
            return

    add_from_dir(app_dir)
    for env_name in ("LOCALAPPDATA", "APPDATA"):
        base = os.environ.get(env_name)
        if base:
            add_from_dir(Path(base) / "FocusTimerUltimatePro")

    # The v43 folder shown in the user's error dialog, plus other Focus Timer
    # builder folders in Downloads. Do not crawl unrelated user folders.
    search_roots = [app_dir]
    downloads = Path.home() / "Downloads"
    try:
        if downloads.is_dir():
            for child in downloads.iterdir():
                if child.is_dir() and "focus" in child.name.casefold():
                    search_roots.append(child)
    except OSError:
        pass

    # For a frozen installed recovery tool, include its own install folder.
    # Do not crawl the Python interpreter/toolchain folders during source tests.
    try:
        if getattr(sys, "frozen", False):
            current = Path(sys.executable).resolve().parent
            search_roots.append(current)
    except Exception:
        pass

    visited = 0
    for root in search_roots:
        add_from_dir(root)
        if not root.is_dir():
            continue
        for current, dirs, files in os.walk(root):
            visited += 1
            if visited > 8000:
                break
            depth = len(Path(current).relative_to(root).parts)
            if depth >= 9:
                dirs[:] = []
            else:
                dirs[:] = [d for d in dirs if d.casefold() not in {
                    ".git", "__pycache__", "node_modules", "updates"
                }]
            for filename in files:
                current_dir = Path(current)
                is_named = filename in names
                is_corrupt_json = (
                    current_dir.name.casefold() == "simple_timer_data_corrupt"
                    and filename.lower().endswith(".json")
                )
                # Previous recovery runs stored exact source files under timestamped
                # recovery_backups folders, with a prefix added to each original name.
                is_recovery_copy = (
                    filename.lower().endswith(".json")
                    and any(
                        part.casefold() in {"recovery_backups", "repair_backups"}
                        for part in current_dir.parts
                    )
                )
                if is_named or is_corrupt_json or is_recovery_copy:
                    candidate = current_dir / filename
                    try:
                        found[os.path.normcase(str(candidate.resolve()))] = candidate
                    except OSError:
                        continue

    # A running portable copy may live outside the known folder names.
    try:
        for proc in running_focus_timer_processes():
            exe_path = Path(str(proc.get("path", "")))
            if exe_path.is_file():
                add_from_dir(exe_path.parent)
                add_from_dir(exe_path.parent.parent)
    except Exception:
        pass

    return list(found.values())


def _has_recovery_content(data: dict) -> bool:
    history = data.get("history", {})
    if isinstance(history, dict) and any(_safe_int(value) > 0 for value in history.values()):
        return True

    for key in ("study", "calendar_study", "rest_used_today", "goal_total_count", "month_count", "streak"):
        if _safe_int(data.get(key, 0)) > 0:
            return True

    for key in ("study_sessions", "rest_sessions", "sleep_sessions", "study_adjustments",
                "deferred_history", "deferred_entries"):
        if isinstance(data.get(key), list) and data[key]:
            return True

    if str(data.get("mode", "stop")) not in ("", "stop"):
        return True
    if bool(data.get("sleep_running", False)):
        return True
    for key in ("study_segment_start_at", "rest_segment_start_at", "sleep_segment_start_at"):
        if str(data.get(key, "")).strip():
            return True

    settings = data.get("settings", {})
    if isinstance(settings, dict):
        baseline = {
            "goal": 1800, "rate": 1.0, "goal_rest_infinite": False,
            "sleep_duration": 28800, "sleep_reset_hour": 12, "sleep_reset_minute": 0,
            "timer_reset_hour": 0, "timer_reset_minute": 0, "top_opacity": 100,
            "stopwatch_on_rest": True,
            "alarm_times": [
                {"minutes": 1, "seconds": 0},
                {"minutes": 10, "seconds": 0},
                {"minutes": 30, "seconds": 0},
            ],
            "color_tiers": [
                {"hours": 0.0, "color": "#4da3ff", "color_mode": "static"},
                {"hours": 6.0, "color": "#ffffff", "color_mode": "rainbow"},
                {"hours": 8.0, "color": "#ff9a3c", "color_mode": "static"},
            ],
        }
        for key, value in settings.items():
            if key not in baseline or value != baseline[key]:
                return True

    return False


def _load_recovery_candidates(paths: list[Path]) -> list[dict]:
    candidates = []
    for path in paths:
        try:
            if path.stat().st_size > 25 * 1024 * 1024:
                continue
            with path.open("r", encoding="utf-8-sig") as stream:
                payload = json.load(stream)
            if not isinstance(payload, dict):
                continue
            if not any(key in payload for key in ("history", "study", "settings", "study_sessions")):
                continue
            if not _has_recovery_content(payload):
                continue
            candidates.append({
                "path": path,
                "data": payload,
                "score": _candidate_score(payload, path),
            })
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
    return candidates


CONFIRMED_GOAL_TOTAL_COUNT = 11
CONFIRMED_CALENDAR_STUDY_SECONDS = 3 * 3600 + 13 * 60 + 40
MAX_CONFIRMED_TIME_DISTANCE_SECONDS = 90 * 60


def _candidate_current_study(data: dict) -> int:
    return _safe_int(data.get("calendar_study", data.get("study", 0)))


def _candidate_goal_count(data: dict) -> int:
    return _safe_int(data.get("goal_total_count", -1))


def _select_confirmed_candidate(candidates: list[dict]) -> dict:
    # The user explicitly confirmed that the authoritative window showed
    # 03:13:40 and 累計:11. Never maximize totals or merge conflicting copies.
    matching_count = [
        item for item in candidates
        if _candidate_goal_count(item["data"]) == CONFIRMED_GOAL_TOTAL_COUNT
    ]
    if not matching_count:
        details = []
        for item in candidates:
            data = item["data"]
            details.append(
                f'{item["path"]}  study={_candidate_current_study(data)}s'
                f'  goal_total_count={_candidate_goal_count(data)}'
            )
        raise RepairError(
            "正しい元データ（累計11回）が見つかりませんでした。"
            "\n誤った5時間側のデータを採用しないため、インストールを中止しました。"
            "\n検出した候補：\n" + ("\n".join(details) if details else "なし")
            + "\nこの状態では現在のデータを上書きしていません。"
        )

    ranked = sorted(
        matching_count,
        key=lambda item: (
            abs(_candidate_current_study(item["data"]) - CONFIRMED_CALENDAR_STUDY_SECONDS),
            -len(item["data"].get("study_sessions", []))
                if isinstance(item["data"].get("study_sessions", []), list) else 0,
            -item["score"][-1],
        ),
    )
    selected = ranked[0]
    distance = abs(
        _candidate_current_study(selected["data"]) - CONFIRMED_CALENDAR_STUDY_SECONDS
    )
    if distance > MAX_CONFIRMED_TIME_DISTANCE_SECONDS:
        details = "\n".join(
            f'{item["path"]}  study={_candidate_current_study(item["data"])}s'
            f'  goal_total_count={_candidate_goal_count(item["data"])}'
            for item in ranked
        )
        raise RepairError(
            "累計11回の保存データは見つかりましたが、勉強時間が確認済みの3時間13分40秒から"
            "90分以上離れています。安全のため自動復元を中止しました。"
            "\n検出した候補：\n" + details
        )
    return selected


def _merge_recovered_data(candidates: list[dict]) -> dict:
    # Kept as a compatibility name for the existing repair flow. This now
    # copies one user-confirmed source exactly; it no longer merges data from
    # different app instances or takes the largest counters.
    selected = _select_confirmed_candidate(candidates)
    return json.loads(json.dumps(selected["data"], ensure_ascii=False))


def recover_user_data(app_dir: Path) -> dict:
    data_file = app_dir / "simple_timer_data.json"
    paths = _find_timer_data_files(app_dir)
    candidates = _load_recovery_candidates(paths)
    if not candidates:
        raise RepairError(
            "引き継げるタイマー保存データが見つかりませんでした。"
            "\n安全のため、履歴のない状態で新しいアプリを起動することは中止しました。"
            "\n元のDownloads内のv43フォルダやAppData内の保存ファイルは削除しないでください。"
        )

    selected = _select_confirmed_candidate(candidates)
    merged = json.loads(json.dumps(selected["data"], ensure_ascii=False))
    settings = merged.get("settings", {})
    if not isinstance(settings, dict):
        raise RepairError("正しい元データに設定情報がありません。更新を中止しました。")
    alarm_times = settings.get("alarm_times", [])
    if not isinstance(alarm_times, list):
        raise RepairError("Independent Alarmのプリセット情報が不正です。更新を中止しました。")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = app_dir / "recovery_backups" / stamp
    backup_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for index, item in enumerate(candidates, start=1):
        source = item["path"]
        try:
            safe_name = f"{index:02d}_{source.parent.name}_{source.name}"
            shutil.copy2(source, backup_dir / safe_name)
            copied.append(str(source))
        except OSError:
            continue

    temp = data_file.with_suffix(data_file.suffix + ".recovery.tmp")
    with temp.open("w", encoding="utf-8") as stream:
        json.dump(merged, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, data_file)

    history = merged.get("history", {}) if isinstance(merged.get("history"), dict) else {}
    history_days = len([value for value in history.values() if _safe_int(value) > 0])
    today_study = _safe_int(merged.get("calendar_study", merged.get("study", 0)))
    report = {
        "restored_at": datetime.now().isoformat(timespec="seconds"),
        "selected_source": str(selected["path"]),
        "candidate_count": len(candidates),
        "backup_files": copied,
        "history_days": history_days,
        "today_study_seconds": today_study,
        "goal_total_count": _candidate_goal_count(merged),
        "alarm_times": alarm_times,
        "history": history,
        "settings": settings,
    }
    (app_dir / "recovery_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "history_days": history_days,
        "today_study_seconds": today_study,
        "candidate_count": len(candidates),
        "selected_source": report["selected_source"],
        "goal_total_count": report["goal_total_count"],
        "alarm_times": alarm_times,
    }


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
    recovery_summary = recover_user_data(app_dir)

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
    return {"version": manifest["version"], **recovery_summary}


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
        result = install_and_launch()
        seconds = result["today_study_seconds"]
        alarm_text = ", ".join(
            f"{int(item.get('minutes', 0))}m {int(item.get('seconds', 0)):02d}s"
            for item in result["alarm_times"] if isinstance(item, dict)
        ) or "設定なし"
        show_result(
            "Focus Timer 復元・修復完了",
            f"Focus Timer v{result['version']}をインストールして起動しました。\n\n"
            f"復元した過去の記録日数：{result['history_days']}日\n"
            f"今日の勉強時間：{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}\n"
            f"累計達成回数：{result['goal_total_count']}回\n"
            f"Independent Alarm：{alarm_text}\n\n"
            f"採用した元データ：{result['selected_source']}\n"
            "3時間13分40秒・累計11回のデータを、そのまま復元しました。\n"
            "異なるウィンドウのデータは合算していません。\n\n"
            "復元前のファイル複製はFocusTimerUltimatePro\\recovery_backupsに保存しました。\n"
            "次回からはスタートメニューの「Focus Timer ULTIMATE PRO」から起動してください。",
        )
        return 0
    except Exception as exc:
        show_result("Focus Timer 修復", str(exc), error=True)
        return 1


def run_self_test() -> int:
    """Smoke-test the frozen runtime without touching user data or downloading updates."""
    try:
        test_manifest = {
            "app_id": APP_ID,
            "version": "44.0.6",
            "download_url": "https://example.com/FocusTimer.exe",
            "sha256": "0" * 64,
        }
        checked = validate_manifest(test_manifest)
        result = {
            "ok": True,
            "frozen": bool(getattr(sys, "frozen", False)),
            "executable": str(Path(sys.executable).resolve()),
            "python_version": sys.version,
            "validated_manifest_version": checked["version"],
            "message": "Python runtime and repair-tool modules loaded successfully.",
        }
        output = Path(sys.executable).resolve().parent / "recovery_self_test.json"
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0
    except Exception as exc:
        try:
            output = Path(sys.executable).resolve().parent / "recovery_self_test.json"
            output.write_text(
                json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(run_self_test())
    raise SystemExit(main())
