# Focus Timer ULTIMATE PRO updates

This public repository is the trusted update channel for Focus Timer ULTIMATE PRO.

## One-time initial release

The v44 builder archive is stored as verified Base64 chunks under `builder_parts/`. The workflow reconstructs the original ZIP and checks its SHA-256 before doing anything else. The exact expected archive SHA-256 is:

`5ded04a97ac3d3b19fc0d78513743e7782e37643b37c1a7c4ab592be67ef71ca`

Pushing `BUILD_V44_NOW.txt` starts the Windows build automatically. The workflow runs the Python and JavaScript verification tests, creates the standalone `FocusTimer.exe`, publishes a GitHub Release, computes the EXE SHA-256, and updates `stable.json`.

## In-app updates

The v44 app contains this manifest URL by default:

`https://raw.githubusercontent.com/MEGU612168/focus-timer-updates/main/stable.json`

After v44 is installed once, future updates are done from inside the app using **Options → アップデートを確認 / 今すぐ更新**. No manual ZIP upload or GitHub Actions operation is needed for normal future releases.

The existing v43 executable does not contain this repository URL; moving from v43 to v44 requires a one-time v44 installation or setting the manifest URL in v43 if its updater supports that configuration. Once v44 is installed, the update button is the only user action for later versions.

## Privacy

Never upload personal timer data such as `simple_timer_data.json`, `timer_data.json`, backups, update configuration, or browser offline-action queues. Only application source/build files and release assets belong here. The `.gitignore` excludes local personal data.

The release workflow verifies the REST second counter, stopwatch REST auto-show and F5/F6 hotkeys, mobile offline replay, data migration, and updater before building the Windows executable.
