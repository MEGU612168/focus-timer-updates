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
    "PCスリープ復帰後のスマホ未同期操作を同期完了まで保留。操作キューの二重保存・破損時のログ書き出し・再接続時の再送を追加。同期前PCデータをバックアップし、同期をスキップして再開する場合もバックアップとロールバックを実行。押下時刻を正確に再現できない場合は元の時刻を記録したうえで、確認後にクリック順で復旧。",
).strip() or (
    "PCスリープ復帰後のスマホ未同期操作を同期完了まで保留。操作キューの二重保存・破損時のログ書き出し・再接続時の再送を追加。同期前PCデータをバックアップし、同期をスキップして再開する場合もバックアップとロールバックを実行。押下時刻を正確に再現できない場合は元の時刻を記録したうえで、確認後にクリック順で復旧。"
)

dist = ROOT / "FocusTimerApp" / "dist"
app_exe = dist / "FocusTimer.exe"
helper_exe = dist / "FocusTimerUpdater.exe"
launcher_exe = dist / "FocusTimerLauncher.exe"
bridge_exe = dist / "FocusTimerBridge.exe"
setup_exe = ROOT / "installer_output" / "FocusTimer_Setup.exe"

for path in (app_exe, helper_exe, launcher_exe, bridge_exe, setup_exe):
    if not path.is_file():
        raise SystemExit("Required release asset is missing: " + str(path))
    if path.read_bytes()[:2] != b"MZ":
        raise SystemExit("Release asset is not a Windows executable: " + str(path))

app_bytes = app_exe.read_bytes()
helper_bytes = helper_exe.read_bytes()
launcher_bytes = launcher_exe.read_bytes()
bridge_bytes = bridge_exe.read_bytes()
setup_bytes = setup_exe.read_bytes()

exe_sha = hashlib.sha256(app_bytes).hexdigest()
helper_sha = hashlib.sha256(helper_bytes).hexdigest()
launcher_sha = hashlib.sha256(launcher_bytes).hexdigest()
bridge_sha = hashlib.sha256(bridge_bytes).hexdigest()
setup_sha = hashlib.sha256(setup_bytes).hexdigest()

release_dir = ROOT / "releases" / version
release_dir.mkdir(parents=True, exist_ok=True)
zip_path = release_dir / "payload-updater.zip"
with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
    archive.writestr("FocusTimer.exe", app_bytes)
    archive.writestr("VERSION.txt", version + "\n")

with zipfile.ZipFile(zip_path, "r") as archive:
    if archive.testzip() is not None:
        raise SystemExit("Generated stable payload failed ZIP CRC validation.")
    if set(archive.namelist()) != {"FocusTimer.exe", "VERSION.txt"}:
        raise SystemExit("Generated stable payload contains unexpected files.")

payload = zip_path.read_bytes()
payload_sha = hashlib.sha256(payload).hexdigest()
payload_size = len(payload)
payload_b64_path = release_dir / "payload-updater.zip.b64"
payload_b64_path.write_text(base64.b64encode(payload).decode("ascii"), encoding="ascii")

repo = os.environ.get("GITHUB_REPOSITORY", "MEGU612168/focus-timer-updates")
tag = "v" + version
# Legacy v43 clients receive a native bridge that runs the normal installer.
# It does not need Python and the installed app lives at a separate stable path.
legacy_url = f"https://github.com/{repo}/releases/download/{tag}/FocusTimerBridge.exe"
setup_url = f"https://github.com/{repo}/releases/download/{tag}/FocusTimer_Setup.exe"
app_url = f"https://github.com/{repo}/releases/download/{tag}/FocusTimer.exe"
launcher_url = f"https://github.com/{repo}/releases/download/{tag}/FocusTimerLauncher.exe"
helper_url = f"https://github.com/{repo}/releases/download/{tag}/FocusTimerUpdater.exe"
payload_url = (
    f"https://raw.githubusercontent.com/{repo}/main/releases/{version}/payload-updater.zip.b64"
    f"?sha256={payload_sha}"
)

manifest = {
    # Legacy v43 bootstrap fields: download a native setup bridge, not the app EXE.
    "app_id": "FocusTimerUltimatePro",
    "version": version,
    "download_url": legacy_url,
    "sha256": bridge_sha,
    "release_notes": release_notes,

    # Normal stable channel used by the current app.
    "schema_version": 1,
    "product": "focus-timer",
    "channel": "stable",
    "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "package_mode": "versioned-side-by-side",
    "payload_encoding": "base64",
    "payload_url": payload_url,
    "payload_sha256": payload_sha,
    "payload_size": payload_size,
    "exe_sha256": exe_sha,
    "updater_helper_url": helper_url,
    "updater_helper_sha256": helper_sha,
    "launcher_download_url": launcher_url,
    "launcher_sha256": launcher_sha,
    # Separate standard installer/launcher assets.
    "setup_download_url": setup_url,
    "setup_sha256": setup_sha,
    "app_download_url": app_url,
}
(ROOT / "stable.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
print(json.dumps({
    "version": version,
    "app_sha256": exe_sha,
    "helper_sha256": helper_sha,
    "launcher_sha256": launcher_sha,
    "bridge_sha256": bridge_sha,
    "setup_sha256": setup_sha,
    "payload_sha256": payload_sha,
    "payload_size": payload_size,
    "payload_b64_size": payload_b64_path.stat().st_size,
    "payload_path": str(payload_b64_path.relative_to(ROOT)),
    "manifest": manifest,
}, ensure_ascii=True, indent=2))
