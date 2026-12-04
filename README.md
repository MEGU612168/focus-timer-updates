# Focus Timer ULTIMATE PRO updates

This public repository is the update manifest and release source for Focus Timer ULTIMATE PRO.

## First release setup

1. Download `FocusTimer_Windows_App_Builder_v44.zip` from the ChatGPT conversation.
2. On this repository's GitHub page, choose **Add file → Upload files**.
3. Upload the ZIP to the repository root with the exact filename `FocusTimer_Windows_App_Builder_v44.zip`, then commit it to `main`.
4. Open **Actions → Build and publish Focus Timer (Windows) → Run workflow**.
5. When the workflow completes successfully, it creates the `v44.0.0` release with `FocusTimer.exe` and writes the real SHA-256 into `stable.json`.

The app already points to `https://raw.githubusercontent.com/MEGU612168/focus-timer-updates/main/stable.json` by default. Once the first release workflow has completed, **Options → アップデートを確認** can check the published version.

## Later releases

Upload the next builder ZIP to the repository and update the workflow's ZIP filename if the versioned filename changes, then run the workflow. The app source's `APP_VERSION` is used as the release tag; the workflow builds the EXE, computes its SHA-256, creates/updates the GitHub Release, and commits the update manifest.

## Privacy

Do not upload personal timer data such as `simple_timer_data.json`, `timer_data.json`, backups, update configuration, or browser offline-action queues. The `.gitignore` excludes these local data files.

The workflow tests the REST second counter, stopwatch REST auto-show and hotkeys, sleep/offline replay, migration, and updater before building the Windows EXE.
