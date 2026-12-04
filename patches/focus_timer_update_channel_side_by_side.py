"""Pigeon-style Focus Timer stable updater using versioned side-by-side installs.

The running FocusTimer.exe is NEVER overwritten. A native helper waits for the
current process tree to exit, installs the verified EXE into a fresh version
directory, atomically switches current.json, then launches the new version.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Any, Callable

PRODUCT = "focus-timer"
CHANNEL = "stable"
MANIFEST_URL = (
    "https://raw.githubusercontent.com/MEGU612168/"
    "focus-timer-updates/main/stable.json"
)
PAYLOAD_PREFIX = (
    "https://raw.githubusercontent.com/MEGU612168/"
    "focus-timer-updates/main/releases/"
)
HELPER_PREFIX = (
    "https://github.com/MEGU612168/focus-timer-updates/releases/download/"
)
MAX_MANIFEST_BYTES = 64 * 1024
MAX_PAYLOAD_BYTES = 32 * 1024 * 1024
MAX_TRANSPORT_BYTES = MAX_PAYLOAD_BYTES * 2
MAX_UNCOMPRESSED_BYTES = 600 * 1024 * 1024
_VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,3}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED = {"FocusTimer.exe", "VERSION.txt"}

StatusCallback = Callable[[str], None]
SimpleCallback = Callable[[], None]


class UpdateError(RuntimeError):
    pass


def _version_tuple(value: str) -> tuple[int, ...]:
    value = str(value).strip()
    if not _VERSION_RE.fullmatch(value):
        raise UpdateError(f"バージョン形式が不正です: {value}")
    items = tuple(int(part) for part in value.split("."))
    return items + (0,) * (4 - len(items))


def is_newer_version(candidate: str, current: str) -> bool:
    return _version_tuple(candidate) > _version_tuple(current)


def _data_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    result = root / "FocusTimerUltimatePro"
    result.mkdir(parents=True, exist_ok=True)
    return result


def _install_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    result = root / "Programs" / "FocusTimerUltimatePro"
    result.mkdir(parents=True, exist_ok=True)
    return result


def _https_get(url: str, *, max_bytes: int, timeout: int = 60) -> bytes:
    parsed = urllib.parse.urlparse(str(url))
    if parsed.scheme != "https" or not parsed.hostname:
        raise UpdateError("更新URLはHTTPSである必要があります。")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "FocusTimer-Stable-Updater/2.0",
            "Accept": "application/json, application/zip, application/octet-stream, */*",
            "Cache-Control": "no-cache, no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final = urllib.parse.urlparse(response.geturl())
            if final.scheme != "https":
                raise UpdateError("HTTPS以外へのリダイレクトは拒否しました。")
            declared = response.headers.get("Content-Length")
            if declared and int(declared) > max_bytes:
                raise UpdateError("ダウンロードファイルがサイズ上限を超えています。")
            output = bytearray()
            while True:
                chunk = response.read(128 * 1024)
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > max_bytes:
                    raise UpdateError("ダウンロードファイルがサイズ上限を超えています。")
            return bytes(output)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"更新サーバーに接続できません: {exc}") from exc


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            part = stream.read(1024 * 1024)
            if not part:
                break
            digest.update(part)
    return digest.hexdigest()


def _validate_manifest(raw: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(raw.decode("utf-8-sig"))
    except Exception as exc:
        raise UpdateError(f"stable.jsonを解析できません: {exc}") from exc
    if not isinstance(manifest, dict):
        raise UpdateError("stable.jsonの形式が不正です。")
    if (
        manifest.get("schema_version") != 1
        or manifest.get("product") != PRODUCT
        or manifest.get("channel") != CHANNEL
    ):
        raise UpdateError("Focus Timer向けのstable更新情報ではありません。")

    version = str(manifest.get("version", "")).strip()
    _version_tuple(version)

    payload_url = str(manifest.get("payload_url", "")).strip()
    parsed_payload = urllib.parse.urlparse(payload_url)
    if (
        not payload_url.startswith(PAYLOAD_PREFIX)
        or parsed_payload.scheme != "https"
        or parsed_payload.hostname != "raw.githubusercontent.com"
    ):
        raise UpdateError("更新ZIPのURLが信頼済み配布元ではありません。")
    payload_sha = str(manifest.get("payload_sha256", "")).lower()
    if not _SHA_RE.fullmatch(payload_sha):
        raise UpdateError("更新ZIPのSHA-256が不正です。")
    try:
        payload_size = int(manifest.get("payload_size", 0))
    except (TypeError, ValueError) as exc:
        raise UpdateError("更新ZIPのサイズが不正です。") from exc
    if payload_size <= 0 or payload_size > MAX_PAYLOAD_BYTES:
        raise UpdateError("更新ZIPのサイズが許容範囲外です。")
    if manifest.get("payload_encoding") != "base64":
        raise UpdateError("未対応の更新パッケージ形式です。")

    helper_url = str(manifest.get("updater_helper_url", "")).strip()
    parsed_helper = urllib.parse.urlparse(helper_url)
    if (
        not helper_url.startswith(HELPER_PREFIX)
        or parsed_helper.scheme != "https"
        or parsed_helper.hostname != "github.com"
    ):
        raise UpdateError("独立更新ヘルパーのURLが信頼済み配布元ではありません。")
    helper_sha = str(manifest.get("updater_helper_sha256", "")).lower()
    exe_sha = str(manifest.get("exe_sha256", "")).lower()
    launcher_url = str(manifest.get("launcher_download_url", "")).strip()
    launcher_parsed = urllib.parse.urlparse(launcher_url)
    if (
        not launcher_url.startswith(HELPER_PREFIX)
        or launcher_parsed.scheme != "https"
        or launcher_parsed.hostname != "github.com"
    ):
        raise UpdateError("ランチャーのURLが信頼済み配布元ではありません。")
    launcher_sha = str(manifest.get("launcher_sha256", "")).lower()
    if (
        not _SHA_RE.fullmatch(helper_sha)
        or not _SHA_RE.fullmatch(exe_sha)
        or not _SHA_RE.fullmatch(launcher_sha)
    ):
        raise UpdateError("ヘルパー、ランチャーまたはアプリEXEのSHA-256が不正です。")

    return {
        **manifest,
        "version": version,
        "payload_url": payload_url,
        "payload_sha256": payload_sha,
        "payload_size": payload_size,
        "updater_helper_url": helper_url,
        "updater_helper_sha256": helper_sha,
        "exe_sha256": exe_sha,
        "launcher_download_url": launcher_url,
        "launcher_sha256": launcher_sha,
        "release_notes": str(manifest.get("release_notes", ""))[:4000],
    }


def fetch_manifest() -> dict[str, Any]:
    separator = "&" if "?" in MANIFEST_URL else "?"
    url = f"{MANIFEST_URL}{separator}_focus_timer={time.time_ns()}"
    return _validate_manifest(_https_get(url, max_bytes=MAX_MANIFEST_BYTES, timeout=20))


def _decode_payload(download: bytes) -> bytes:
    try:
        encoded = download.decode("ascii")
        payload = base64.b64decode(encoded, validate=True)
    except (UnicodeDecodeError, binascii.Error, ValueError) as exc:
        raise UpdateError("更新ZIPのBase64データが壊れています。") from exc
    if base64.b64encode(payload).decode("ascii") != encoded:
        raise UpdateError("更新ZIPのBase64表現が不正です。")
    return payload


def _validate_and_stage(payload: bytes, manifest: dict[str, Any], destination: Path) -> Path:
    if len(payload) != int(manifest["payload_size"]):
        raise UpdateError("更新ZIPのサイズがstable.jsonと一致しません。")
    if hashlib.sha256(payload).hexdigest() != manifest["payload_sha256"]:
        raise UpdateError("更新ZIPのSHA-256検証に失敗しました。適用しません。")

    shutil.rmtree(destination, ignore_errors=True)
    destination.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(BytesIO(payload), "r") as archive:
            bad = archive.testzip()
            if bad:
                raise UpdateError(f"更新ZIPが破損しています: {bad}")
            names: set[str] = set()
            total = 0
            for info in archive.infolist():
                if info.is_dir():
                    continue
                name = info.filename
                path = PurePosixPath(name)
                if (
                    "\\" in name or "\x00" in name or path.is_absolute()
                    or path.as_posix() != name
                    or any(part in {"", ".", ".."} for part in path.parts)
                    or name not in _ALLOWED
                ):
                    raise UpdateError(f"許可されていない更新ファイルです: {name}")
                folded = name.casefold()
                if folded in names:
                    raise UpdateError(f"重複した更新ファイルです: {name}")
                names.add(folded)
                total += info.file_size
                if total > MAX_UNCOMPRESSED_BYTES:
                    raise UpdateError("展開後サイズが上限を超えています。")
                output = destination / name
                with archive.open(info, "r") as src, output.open("wb") as dst:
                    shutil.copyfileobj(src, dst, 128 * 1024)

        if names != {"focustimer.exe", "version.txt"}:
            raise UpdateError("更新ZIPにはFocusTimer.exeとVERSION.txtが必要です。")
        exe = destination / "FocusTimer.exe"
        with exe.open("rb") as stream:
            if stream.read(2) != b"MZ":
                raise UpdateError("更新ファイルがWindows EXEではありません。")
        if _file_sha256(exe) != manifest["exe_sha256"]:
            raise UpdateError("FocusTimer.exeのSHA-256が一致しません。")
        if (destination / "VERSION.txt").read_text(encoding="utf-8-sig").strip() != manifest["version"]:
            raise UpdateError("VERSION.txtとstable.jsonのバージョンが一致しません。")
        return exe
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise


def _ensure_helper(manifest: dict[str, Any]) -> Path:
    helper_dir = _data_root() / "updater"
    helper_dir.mkdir(parents=True, exist_ok=True)
    helper = helper_dir / "FocusTimerUpdater.exe"
    if helper.is_file():
        try:
            if _file_sha256(helper) == manifest["updater_helper_sha256"]:
                return helper
        except OSError:
            pass
    raw = _https_get(manifest["updater_helper_url"], max_bytes=12 * 1024 * 1024, timeout=60)
    if hashlib.sha256(raw).hexdigest() != manifest["updater_helper_sha256"]:
        raise UpdateError("独立更新ヘルパーのSHA-256が一致しません。")
    if raw[:2] != b"MZ":
        raise UpdateError("独立更新ヘルパーがWindows EXEではありません。")
    temp = helper.with_suffix(".download")
    try:
        with temp.open("wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, helper)
    finally:
        temp.unlink(missing_ok=True)
    return helper


def _ensure_launcher(manifest: dict[str, Any]) -> Path:
    updater_dir = _data_root() / "updater"
    updater_dir.mkdir(parents=True, exist_ok=True)
    launcher = updater_dir / "FocusTimerLauncher.exe"
    if launcher.is_file():
        try:
            if _file_sha256(launcher) == manifest["launcher_sha256"]:
                return launcher
        except OSError:
            pass
    raw = _https_get(manifest["launcher_download_url"], max_bytes=12 * 1024 * 1024, timeout=60)
    if raw[:2] != b"MZ" or hashlib.sha256(raw).hexdigest() != manifest["launcher_sha256"]:
        raise UpdateError("Focus Timerランチャーの検証に失敗しました。")
    temp = launcher.with_suffix(".download")
    try:
        with temp.open("wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, launcher)
    finally:
        temp.unlink(missing_ok=True)
    return launcher


def start_update_check(
    app_root: str | os.PathLike[str],
    app_pid: int,
    current_version: str,
    on_status: StatusCallback,
    on_apply: SimpleCallback,
    on_error: StatusCallback,
) -> None:
    """Download and validate, then install into a NEW version folder (never replace)."""
    current_exe = Path(os.path.abspath(os.sys.executable))

    def worker() -> None:
        try:
            on_status("更新を確認しています…")
            manifest = fetch_manifest()
            remote = manifest["version"]
            install_root = _install_root()
            versioned_root = (install_root / "versions").resolve()
            try:
                current_exe.relative_to(versioned_root)
                already_side_by_side = True
            except ValueError:
                already_side_by_side = False

            update_dir = _data_root() / "updater" / "downloads" / f"v{remote}"
            stage_dir = update_dir / "stage"
            staged_exe: Path

            if is_newer_version(remote, current_version):
                on_status(f"v{remote}をダウンロードしています…")
                transport = _https_get(
                    manifest["payload_url"],
                    max_bytes=MAX_TRANSPORT_BYTES,
                    timeout=90,
                )
                payload = _decode_payload(transport)
                on_status("更新パッケージを検証しています…")
                staged_exe = _validate_and_stage(payload, manifest, stage_dir)
            elif remote == current_version and not already_side_by_side:
                # One-time migration from the old portable/Downloads folder.
                # Copy the exact running build; the native helper installs it in
                # a new immutable folder after the current process has exited.
                on_status("Focus Timerを安定したインストール先へ移行しています…")
                if not current_exe.is_file() or _file_sha256(current_exe) != manifest["exe_sha256"]:
                    raise UpdateError("現在のEXEがstable版と一致しないため、安全な移行を中止しました。")
                shutil.rmtree(stage_dir, ignore_errors=True)
                stage_dir.mkdir(parents=True, exist_ok=True)
                staged_exe = stage_dir / "FocusTimer.exe"
                shutil.copy2(current_exe, staged_exe)
                (stage_dir / "VERSION.txt").write_text(remote + "\n", encoding="utf-8")
            else:
                on_status(f"最新バージョンです（v{current_version}）。")
                return

            helper = _ensure_helper(manifest)
            launcher = _ensure_launcher(manifest)

            args = [
                str(helper),
                "--install-update",
                str(staged_exe),
                str(install_root),
                str(int(app_pid)),
                str(current_exe),
                manifest["exe_sha256"],
                str(launcher),
                manifest["launcher_sha256"],
                remote,
            ]
            flags = 0
            if os.name == "nt":
                flags = (
                    getattr(subprocess, "DETACHED_PROCESS", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            subprocess.Popen(
                args, cwd=str(install_root), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                close_fds=True, creationflags=flags,
            )
            on_status("更新パッケージを検証しました。アプリを保存して新バージョンへ切り替えます…")
            on_apply()
        except Exception as exc:
            on_error(f"アップデートに失敗しました: {type(exc).__name__}: {exc}")

    threading.Thread(target=worker, name="FocusTimerSideBySideUpdate", daemon=True).start()
