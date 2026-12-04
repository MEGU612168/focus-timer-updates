from __future__ import annotations

import base64
import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
version = os.environ["FOCUS_TIMER_VERSION"].strip()
release_notes = os.environ.get(
    "RELEASE_NOTES",
    "Pigeon Poker方式の安定版更新へ移行。stable.json、SHA-256検証付きZIP、独立Windows更新ヘルパーで更新。REST時はIndependent Alarmを使用し、F5/F6で操作。",
).strip() or (
    "更新方式をPigeon Pokerと同じ安定版ZIP方式に変更。"
    "REST時はIndependent Alarmを自動表示し、F5/F6で操作。"
)

app_exe = ROOT / "FocusTimerApp" / "dist" / "FocusTimer.exe"
helper_exe = ROOT / "FocusTimerApp" / "dist" / "FocusTimerUpdater.exe"
if not app_exe.is_file() or not helper_exe.is_file():
    raise SystemExit("FocusTimer.exe or FocusTimerUpdater.exe is missing.")

app_bytes = app_exe.read_bytes()
helper_bytes = helper_exe.read_bytes()
if app_bytes[:2] != b"MZ" or helper_bytes[:2] != b"MZ":
    raise SystemExit("App or updater helper is not a Windows executable.")

exe_sha = hashlib.sha256(app_bytes).hexdigest()
helper_sha = hashlib.sha256(helper_bytes).hexdigest()

release_dir = ROOT / "releases" / version
release_dir.mkdir(parents=True, exist_ok=True)
zip_path = release_dir / "payload-updater.zip"
with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
    archive.writestr("FocusTimer.exe", app_bytes)
    archive.writestr("VERSION.txt", version + "\n")

with zipfile.ZipFile(zip_path, "r") as archive:
    bad = archive.testzip()
    if bad is not None:
        raise SystemExit("Generated update ZIP failed CRC: " + bad)
    if set(archive.namelist()) != {"FocusTimer.exe", "VERSION.txt"}:
        raise SystemExit("Generated update ZIP has unexpected entries.")

payload = zip_path.read_bytes()
payload_sha = hashlib.sha256(payload).hexdigest()
payload_size = len(payload)
payload_b64_path = release_dir / "payload-updater.zip.b64"
payload_b64_path.write_text(base64.b64encode(payload).decode("ascii"), encoding="ascii")

repo = os.environ.get("GITHUB_REPOSITORY", "MEGU612168/focus-timer-updates")
tag = "v" + version
download_url = f"https://github.com/{repo}/releases/download/{tag}/FocusTimer.exe"
helper_url = f"https://github.com/{repo}/releases/download/{tag}/FocusTimerUpdater.exe"
payload_url = (
    f"https://raw.githubusercontent.com/{repo}/main/releases/{version}/payload-updater.zip.b64"
    f"?sha256={payload_sha}"
)

manifest = {
    # Legacy fields let v44.0.6 bootstrap v44.0.7 using its existing updater.
    "app_id": "FocusTimerUltimatePro",
    "version": version,
    "download_url": download_url,
    "sha256": exe_sha,
    "release_notes": release_notes,

    # Pigeon-style stable update channel for v44.0.7 and later.
    "schema_version": 1,
    "product": "focus-timer",
    "channel": "stable",
    "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "package_mode": "full",
    "payload_encoding": "base64",
    "payload_url": payload_url,
    "payload_sha256": payload_sha,
    "payload_size": payload_size,
    "exe_sha256": exe_sha,
    "updater_helper_url": helper_url,
    "updater_helper_sha256": helper_sha,
}
(ROOT / "stable.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
print(json.dumps({
    "version": version,
    "exe_sha256": exe_sha,
    "helper_sha256": helper_sha,
    "payload_sha256": payload_sha,
    "payload_size": payload_size,
    "payload_b64_size": payload_b64_path.stat().st_size,
    "payload_path": str(payload_b64_path.relative_to(ROOT)),
    "manifest": manifest,
}, ensure_ascii=False, indent=2))
