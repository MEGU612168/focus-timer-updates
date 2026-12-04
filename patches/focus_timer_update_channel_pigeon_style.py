"""Pigeon-style stable updater for the frozen Focus Timer Windows app.

The app downloads and validates a versioned ZIP payload, then delegates EXE
replacement to a separate native helper process. The helper is not the running
FocusTimer.exe, so Windows never has to replace an executable that is still
loaded as the updater process.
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
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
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
MAX_BASE64_BYTES = MAX_PAYLOAD_BYTES * 2
MAX_UNCOMPRESSED_BYTES = 600 * 1024 * 1024
_VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,3}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED_FILES = {"FocusTimer.exe", "VERSION.txt"}

StatusCallback = Callable[[str], None]
SimpleCallback = Callable[[], None]


class UpdateError(RuntimeError):
    pass


def _version_tuple(value: str) -> tuple[int, ...]:
    value = str(value).strip()
    if not _VERSION_RE.fullmatch(value):
        raise UpdateError(f"バージョン形式が不正です: {value}")
    parts = tuple(int(part) for part in value.split("."))
    return parts + (0,) * (4 - len(parts))


def is_newer_version(candidate: str, current: str) -> bool:
    return _version_tuple(candidate) > _version_tuple(current)


def _user_data_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    root = root / "FocusTimerUltimatePro" / "updater"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _https_get(url: str, *, max_bytes: int, timeout: int = 60) -> bytes:
    parsed = urllib.parse.urlparse(str(url))
    if parsed.scheme != "https" or not parsed.hostname:
        raise UpdateError("更新URLはHTTPSである必要があります。")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "FocusTimer-Stable-Updater/1.0",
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
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(128 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise UpdateError("ダウンロードファイルがサイズ上限を超えています。")
                chunks.append(chunk)
            return b"".join(chunks)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"更新サーバーに接続できません: {exc}") from exc


def _validate_manifest(raw: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(raw.decode("utf-8-sig"))
    except Exception as exc:
        raise UpdateError(f"stable.jsonを読み込めません: {exc}") from exc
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
    if not payload_url.startswith(PAYLOAD_PREFIX):
        raise UpdateError("更新ZIPのURLが信頼済み配布元ではありません。")
    parsed_payload = urllib.parse.urlparse(payload_url)
    if parsed_payload.scheme != "https" or parsed_payload.hostname != "raw.githubusercontent.com":
        raise UpdateError("更新ZIPはGitHub HTTPSから取得する必要があります。")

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
    if not helper_url.startswith(HELPER_PREFIX):
        raise UpdateError("更新ヘルパーのURLが信頼済み配布元ではありません。")
    helper_parsed = urllib.parse.urlparse(helper_url)
    if helper_parsed.scheme != "https" or helper_parsed.hostname != "github.com":
        raise UpdateError("更新ヘルパーはGitHub HTTPSから取得する必要があります。")
    helper_sha = str(manifest.get("updater_helper_sha256", "")).lower()
    if not _SHA_RE.fullmatch(helper_sha):
        raise UpdateError("更新ヘルパーのSHA-256が不正です。")

    exe_sha = str(manifest.get("exe_sha256", "")).lower()
    if not _SHA_RE.fullmatch(exe_sha):
        raise UpdateError("FocusTimer.exeのSHA-256が不正です。")

    # Legacy fields allow the currently installed v44.0.6 updater to bootstrap
    # v44.0.7 once. New versions ignore these and use the ZIP/helper flow above.
    legacy_url = str(manifest.get("download_url", "")).strip()
    legacy_sha = str(manifest.get("sha256", "")).lower()
    if legacy_url and not legacy_url.startswith(
        "https://github.com/MEGU612168/focus-timer-updates/releases/download/"
    ):
        raise UpdateError("旧版互換用EXE URLが信頼済み配布元ではありません。")
    if legacy_sha and not _SHA_RE.fullmatch(legacy_sha):
        raise UpdateError("旧版互換用EXEのSHA-256が不正です。")

    return {
        **manifest,
        "version": version,
        "payload_url": payload_url,
        "payload_sha256": payload_sha,
        "payload_size": payload_size,
        "updater_helper_url": helper_url,
        "updater_helper_sha256": helper_sha,
        "exe_sha256": exe_sha,
        "release_notes": str(manifest.get("release_notes", ""))[:4000],
    }


def fetch_manifest() -> dict[str, Any]:
    cache_key = str(time.time_ns())
    separator = "&" if "?" in MANIFEST_URL else "?"
    url = f"{MANIFEST_URL}{separator}_focus_timer_sync={cache_key}"
    return _validate_manifest(_https_get(url, max_bytes=MAX_MANIFEST_BYTES, timeout=20))


def _decode_payload(downloaded: bytes) -> bytes:
    try:
        encoded = downloaded.decode("ascii")
        payload = base64.b64decode(encoded, validate=True)
    except (UnicodeDecodeError, binascii.Error, ValueError) as exc:
        raise UpdateError("更新パッケージのBase64データが壊れています。") from exc
    if base64.b64encode(payload).decode("ascii") != encoded:
        raise UpdateError("更新パッケージのBase64表現が正規形式ではありません。")
    return payload


def _validate_and_stage(payload: bytes, manifest: dict[str, Any], stage_dir: Path) -> Path:
    if len(payload) != int(manifest["payload_size"]):
        raise UpdateError("更新ZIPのサイズがstable.jsonと一致しません。")
    digest = hashlib.sha256(payload).hexdigest()
    if digest != manifest["payload_sha256"]:
        raise UpdateError("更新ZIPのSHA-256検証に失敗しました。適用しません。")

    stage_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(__import__("io").BytesIO(payload), "r") as archive:
            bad = archive.testzip()
            if bad is not None:
                raise UpdateError(f"更新ZIPが破損しています: {bad}")
            entries = [info for info in archive.infolist() if not info.is_dir()]
            names: set[str] = set()
            total = 0
            for info in entries:
                name = info.filename
                path = PurePosixPath(name)
                if (
                    "\\" in name or "\x00" in name or path.is_absolute()
                    or path.as_posix() != name
                    or any(part in {"", ".", ".."} for part in path.parts)
                ):
                    raise UpdateError(f"安全でない更新ファイルパスです: {name}")
                if name not in _ALLOWED_FILES:
                    raise UpdateError(f"許可されていない更新ファイルです: {name}")
                folded = name.casefold()
                if folded in names:
                    raise UpdateError(f"重複した更新ファイルです: {name}")
                names.add(folded)
                total += info.file_size
                if total > MAX_UNCOMPRESSED_BYTES:
                    raise UpdateError("展開後サイズが上限を超えています。")
                target = stage_dir / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=128 * 1024)

        if names != {"focustimer.exe", "version.txt"}:
            raise UpdateError("更新ZIPにはFocusTimer.exeとVERSION.txtが必要です。")
        staged_exe = stage_dir / "FocusTimer.exe"
        if not staged_exe.is_file():
            raise UpdateError("更新EXEが見つかりません。")
        with staged_exe.open("rb") as stream:
            if stream.read(2) != b"MZ":
                raise UpdateError("更新ファイルがWindows EXEではありません。")
        if _file_sha256(staged_exe) != manifest["exe_sha256"]:
            raise UpdateError("FocusTimer.exe単体のSHA-256が一致しません。")
        bundled_version = (stage_dir / "VERSION.txt").read_text(encoding="utf-8-sig").strip()
        if bundled_version != manifest["version"]:
            raise UpdateError("VERSION.txtとstable.jsonのバージョンが一致しません。")
        return staged_exe
    except Exception:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            part = stream.read(1024 * 1024)
            if not part:
                break
            digest.update(part)
    return digest.hexdigest()


def _ensure_native_helper(manifest: dict[str, Any]) -> Path:
    updater_root = _user_data_root()
    helper = updater_root / "FocusTimerUpdater.exe"
    expected = manifest["updater_helper_sha256"]
    if helper.is_file():
        try:
            if _file_sha256(helper) == expected:
                return helper
        except OSError:
            pass

    raw = _https_get(
        manifest["updater_helper_url"],
        max_bytes=12 * 1024 * 1024,
        timeout=60,
    )
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected:
        raise UpdateError("独立更新ヘルパーのSHA-256が一致しません。")
    if len(raw) < 2 or raw[:2] != b"MZ":
        raise UpdateError("独立更新ヘルパーがWindows EXEではありません。")
    temp = helper.with_suffix(".exe.download")
    try:
        with temp.open("wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, helper)
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
    return helper


def start_update_check(
    app_root: str | os.PathLike[str],
    app_pid: int,
    current_version: str,
    on_status: StatusCallback,
    on_apply: SimpleCallback,
    on_error: StatusCallback,
) -> None:
    """Pigeon-style one-click update: verify ZIP, start separate native helper."""

    root = Path(app_root).resolve()

    def worker() -> None:
        try:
            on_status("更新を確認しています…")
            manifest = fetch_manifest()
            remote = manifest["version"]
            if not is_newer_version(remote, current_version):
                on_status(f"最新バージョンです（v{current_version}）。")
                return

            on_status(f"v{remote}をダウンロードしています…")
            transport = _https_get(
                manifest["payload_url"],
                max_bytes=MAX_BASE64_BYTES,
                timeout=90,
            )
            payload = _decode_payload(transport)
            on_status("更新パッケージを検証しています…")

            downloads = _user_data_root() / "downloads"
            downloads.mkdir(parents=True, exist_ok=True)
            version_dir = downloads / f"v{remote}"
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
            version_dir.mkdir(parents=True, exist_ok=True)
            stage_dir = version_dir / "stage"
            staged_exe = _validate_and_stage(payload, manifest, stage_dir)

            on_status("独立更新ヘルパーを確認しています…")
            helper = _ensure_native_helper(manifest)

            backup_dir = _user_data_root() / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            args = [
                str(helper),
                "--apply-update",
                str(staged_exe),
                str(root / "FocusTimer.exe"),
                str(int(app_pid)),
                manifest["exe_sha256"],
                remote,
                str(backup_dir),
            ]
            kwargs: dict[str, Any] = {
                "cwd": str(root),
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "close_fds": True,
            }
            if os.name == "nt":
                kwargs["creationflags"] = (
                    getattr(subprocess, "DETACHED_PROCESS", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            subprocess.Popen(args, **kwargs)
            on_status(f"v{remote}の適用準備ができました。アプリを保存して再起動します…")
            on_apply()
        except Exception as exc:
            on_error(f"アップデートに失敗しました: {type(exc).__name__}: {exc}")

    threading.Thread(target=worker, name="FocusTimerStableUpdate", daemon=True).start()


# Compatibility helpers retained for older Focus Timer tests and settings tools.
def validate_manifest_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(str(url).strip())
        return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password
    except Exception:
        return False


def validate_manifest(manifest: dict, expected_app_id: str = "FocusTimerUltimatePro") -> dict:
    if not isinstance(manifest, dict) or manifest.get("app_id") != expected_app_id:
        raise UpdateError("このアプリ向けの更新情報ではありません。")
    version = str(manifest.get("version", "")).strip()
    _version_tuple(version)
    url = str(manifest.get("download_url", "")).strip()
    if not validate_manifest_url(url):
        raise UpdateError("ダウンロードURLはHTTPSである必要があります。")
    digest = str(manifest.get("sha256", "")).lower()
    if not _SHA_RE.fullmatch(digest):
        raise UpdateError("SHA-256が不正です。")
    return {"app_id": expected_app_id, "version": version, "download_url": url, "sha256": digest,
            "release_notes": str(manifest.get("release_notes", ""))[:4000]}


def fetch_update_manifest(url: str, expected_app_id: str = "FocusTimerUltimatePro", timeout: int = 20) -> dict:
    raw = _https_get(url, max_bytes=1024 * 1024, timeout=timeout)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except Exception as exc:
        raise UpdateError(f"stable.jsonを解析できません: {exc}") from exc
    return validate_manifest(data, expected_app_id)


def download_verified_update(url: str, expected_sha256: str, destination: str,
                             timeout: int = 90, max_bytes: int = 500 * 1024 * 1024) -> str:
    raw = _https_get(url, max_bytes=max_bytes, timeout=timeout)
    if hashlib.sha256(raw).hexdigest().lower() != str(expected_sha256).lower():
        raise UpdateError("SHA-256が一致しません。")
    if raw[:2] != b"MZ":
        raise UpdateError("Windows EXEではありません。")
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_bytes(raw)
    os.replace(temp, path)
    return str(path)


def build_powershell_update_script() -> str:
    """Deprecated compatibility shim. New versions use FocusTimerUpdater.exe."""
    return "# Deprecated: updates are applied by the separate FocusTimerUpdater.exe helper.\n"
