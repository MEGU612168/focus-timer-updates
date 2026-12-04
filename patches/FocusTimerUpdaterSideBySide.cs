using System;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;

internal static class FocusTimerUpdater
{
    private const int MoveFileReplaceExisting = 0x1;
    private const int MoveFileWriteThrough = 0x8;
    private static string DataRoot;
    private static string LogPath;
    private static string StatusPath;

    [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool MoveFileEx(string existingName, string newName, int flags);

    private static string Escape(string s)
    {
        return (s ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", "\\r").Replace("\n", "\\n");
    }

    private static void Log(string text)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(LogPath));
            File.AppendAllText(LogPath, DateTime.Now.ToString("o") + " " + text + Environment.NewLine, Encoding.UTF8);
        }
        catch { }
    }

    private static void Status(string version, string state, string message)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(StatusPath));
            string temp = StatusPath + ".tmp";
            string json = "{\"version\":\"" + Escape(version) + "\",\"status\":\"" + Escape(state) +
                          "\",\"message\":\"" + Escape(message) + "\",\"updated_at\":\"" + DateTime.Now.ToString("o") + "\"}";
            File.WriteAllText(temp, json, Encoding.UTF8);
            if (!MoveFileEx(temp, StatusPath, MoveFileReplaceExisting | MoveFileWriteThrough))
            {
                if (File.Exists(StatusPath)) File.Delete(StatusPath);
                File.Move(temp, StatusPath);
            }
        }
        catch { }
    }

    private static string Sha256(string path)
    {
        using (var stream = File.OpenRead(path))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    private static bool WaitForCurrentProcessTree(string targetPath, int parentPid, int timeoutSeconds)
    {
        string full = Path.GetFullPath(targetPath);
        string processName = Path.GetFileNameWithoutExtension(full);
        DateTime deadline = DateTime.UtcNow.AddSeconds(timeoutSeconds);
        while (DateTime.UtcNow < deadline)
        {
            bool parentAlive = false;
            if (parentPid > 0)
            {
                try { using (Process p = Process.GetProcessById(parentPid)) parentAlive = !p.HasExited; }
                catch { parentAlive = false; }
            }

            bool sameImageAlive = false;
            // Also wait for any second Focus Timer copy. Multiple copies share
            // the same JSON data directory, so never switch versions mid-session.
            foreach (Process p in Process.GetProcessesByName("FocusTimer"))
            {
                try
                {
                    if (p.Id == Process.GetCurrentProcess().Id) continue;
                    string image = p.MainModule.FileName;
                    if (String.Equals(Path.GetFileName(image), "FocusTimer.exe", StringComparison.OrdinalIgnoreCase))
                    {
                        sameImageAlive = true;
                        break;
                    }
                }
                catch { }
                finally { try { p.Dispose(); } catch { } }
            }
            if (!parentAlive && !sameImageAlive) return true;
            Thread.Sleep(250);
        }
        return false;
    }

    private static string VersionDirectory(string root, string version)
    {
        if (!Regex.IsMatch(version, @"^\d+(\.\d+){1,3}$"))
            throw new InvalidDataException("バージョン形式が不正です。");
        return Path.Combine(root, "versions", version);
    }

    private static void WriteCurrentPointer(string root, string version, string relative, string sha)
    {
        string target = Path.Combine(root, "current.json");
        string temp = target + ".tmp";
        Directory.CreateDirectory(root);
        string json = "{\"version\":\"" + Escape(version) + "\",\"executable\":\"" +
                      Escape(relative.Replace('\\', '/')) + "\",\"sha256\":\"" + sha + "\"}";
        File.WriteAllText(temp, json, Encoding.UTF8);
        if (!MoveFileEx(temp, target, MoveFileReplaceExisting | MoveFileWriteThrough))
        {
            if (File.Exists(target)) File.Delete(target);
            File.Move(temp, target);
        }
    }


    private static void CreateLauncherShortcuts(string launcherPath, string installRoot)
    {
        try
        {
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) return;
            object shell = Activator.CreateInstance(shellType);
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
            foreach (string shortcutPath in new string[] {
                Path.Combine(desktop, "Focus Timer ULTIMATE PRO.lnk"),
                Path.Combine(programs, "Focus Timer ULTIMATE PRO.lnk")
            })
            {
                try
                {
                    object shortcut = shellType.InvokeMember("CreateShortcut",
                        System.Reflection.BindingFlags.InvokeMethod, null, shell, new object[] { shortcutPath });
                    Type shortcutType = shortcut.GetType();
                    shortcutType.InvokeMember("TargetPath", System.Reflection.BindingFlags.SetProperty, null, shortcut, new object[] { launcherPath });
                    shortcutType.InvokeMember("WorkingDirectory", System.Reflection.BindingFlags.SetProperty, null, shortcut, new object[] { installRoot });
                    shortcutType.InvokeMember("Description", System.Reflection.BindingFlags.SetProperty, null, shortcut, new object[] { "Focus Timer ULTIMATE PRO" });
                    shortcutType.InvokeMember("Save", System.Reflection.BindingFlags.InvokeMethod, null, shortcut, new object[0]);
                }
                catch (Exception ex) { Log("Shortcut creation warning: " + ex.Message); }
            }
        }
        catch (Exception ex) { Log("Shortcut COM warning: " + ex.Message); }
    }

    private static int InstallUpdate(string[] args)
    {
        string staged = Path.GetFullPath(args[1]);
        string root = Path.GetFullPath(args[2]);
        int parentPid = Int32.Parse(args[3]);
        string currentExe = Path.GetFullPath(args[4]);
        string expectedSha = args[5].ToLowerInvariant();
        string stagedLauncher = Path.GetFullPath(args[6]);
        string launcherSha = args[7].ToLowerInvariant();
        string version = args[8];
        DataRoot = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FocusTimerUltimatePro");
        LogPath = Path.Combine(DataRoot, "updater", "update-helper.log");
        StatusPath = Path.Combine(DataRoot, "update_status.json");

        if (!File.Exists(staged)) throw new FileNotFoundException("更新EXEがありません。", staged);
        if (!File.Exists(staged) || expectedSha.Length != 64 || Sha256(staged) != expectedSha)
            throw new InvalidDataException("更新EXEのSHA-256が一致しません。");
        if (!File.Exists(stagedLauncher) || launcherSha.Length != 64 || Sha256(stagedLauncher) != launcherSha)
            throw new InvalidDataException("Focus TimerランチャーのSHA-256が一致しません。");
        using (var stream = File.OpenRead(staged))
            if (stream.ReadByte() != 0x4d || stream.ReadByte() != 0x5a)
                throw new InvalidDataException("更新ファイルがWindows EXEではありません。");

        // Wait for the app PID and every PyInstaller one-file bootloader process
        // still mapped to the old EXE. We do not replace that EXE at all.
        if (!WaitForCurrentProcessTree(currentExe, parentPid, 180))
            throw new TimeoutException("Focus Timerの終了を確認できません。ほかのFocus Timer画面が残っていないか確認してください。更新は適用していません。");

        string pointerFile = Path.Combine(root, "current.json");
        string oldPointer = File.Exists(pointerFile)
            ? File.ReadAllText(pointerFile, Encoding.UTF8) : "";

        // First migration from a portable build: put the untouched current EXE
        // in a fallback version directory before switching the pointer. This
        // guarantees the stable launcher can reopen the prior app if the new
        // version fails its startup check.
        if (String.IsNullOrEmpty(oldPointer))
        {
            if (!File.Exists(currentExe))
                throw new FileNotFoundException("現在のFocus Timer EXEが見つからないため、旧版バックアップを作成できません。", currentExe);
            string fallbackVersion = "0.0.0";
            string fallbackDir = VersionDirectory(root, fallbackVersion);
            Directory.CreateDirectory(fallbackDir);
            string fallbackExe = Path.Combine(fallbackDir, "FocusTimer.exe");
            if (File.Exists(fallbackExe) && Sha256(fallbackExe) != Sha256(currentExe))
            {
                fallbackVersion = "0.0.0." + DateTime.Now.ToString("yyyyMMddHHmmss");
                fallbackDir = VersionDirectory(root, fallbackVersion);
                Directory.CreateDirectory(fallbackDir);
                fallbackExe = Path.Combine(fallbackDir, "FocusTimer.exe");
            }
            if (!File.Exists(fallbackExe)) File.Copy(currentExe, fallbackExe, false);
            string fallbackSha = Sha256(fallbackExe);
            File.WriteAllText(Path.Combine(fallbackDir, "VERSION.txt"), fallbackVersion, Encoding.UTF8);
            string fallbackRelative = Path.Combine("versions", Path.GetFileName(fallbackDir), "FocusTimer.exe");
            WriteCurrentPointer(root, fallbackVersion, fallbackRelative, fallbackSha);
            oldPointer = File.ReadAllText(pointerFile, Encoding.UTF8);
        }

        string versionDir = VersionDirectory(root, version);
        Directory.CreateDirectory(versionDir);
        string appTarget = Path.Combine(versionDir, "FocusTimer.exe");
        string versionTarget = Path.Combine(versionDir, "VERSION.txt");

        if (File.Exists(appTarget))
        {
            if (Sha256(appTarget) != expectedSha)
            {
                // This version folder is not the same build; create a unique immutable folder.
                versionDir = VersionDirectory(root, version + "." + DateTime.Now.ToString("yyyyMMddHHmmss"));
                Directory.CreateDirectory(versionDir);
                appTarget = Path.Combine(versionDir, "FocusTimer.exe");
                versionTarget = Path.Combine(versionDir, "VERSION.txt");
            }
        }
        if (!File.Exists(appTarget)) File.Copy(staged, appTarget, false);
        if (Sha256(appTarget) != expectedSha) throw new InvalidDataException("インストール後のEXE検証に失敗しました。");
        File.WriteAllText(versionTarget, version, Encoding.UTF8);

        // Install/update the stable launcher separately. The app EXE remains
        // in its immutable version directory and is never overwritten.
        string launcherTarget = Path.Combine(root, "FocusTimerLauncher.exe");
        string launcherTemp = launcherTarget + ".new";
        File.Copy(stagedLauncher, launcherTemp, true);
        if (File.Exists(launcherTarget))
        {
            if (!MoveFileEx(launcherTemp, launcherTarget, MoveFileReplaceExisting | MoveFileWriteThrough))
            {
                int launcherError = System.Runtime.InteropServices.Marshal.GetLastWin32Error();
                throw new IOException("Launcher update failed. Win32 error=" + launcherError);
            }
        }
        else
        {
            File.Move(launcherTemp, launcherTarget);
        }
        if (Sha256(launcherTarget) != launcherSha)
            throw new InvalidDataException("インストール後のランチャーSHA-256が一致しません。");

        string relative = Path.Combine("versions", Path.GetFileName(versionDir), "FocusTimer.exe");
        WriteCurrentPointer(root, version, relative, expectedSha);
        CreateLauncherShortcuts(launcherTarget, root);

        try
        {
            ProcessStartInfo start = new ProcessStartInfo(appTarget);
            start.WorkingDirectory = versionDir;
            start.UseShellExecute = true;
            Process launched = Process.Start(start);
            if (launched == null) throw new InvalidOperationException("新しいFocus Timerを起動できません。");
            if (!launched.WaitForExit(15000))
            {
                Status(version, "success", "新しいバージョンを別フォルダにインストールし、起動しました。旧EXEは変更していません。");
                Log("Side-by-side update completed: v" + version + " at " + appTarget);
                return 0;
            }
            throw new InvalidOperationException("新しいFocus Timerがすぐに終了しました。終了コード=" + launched.ExitCode);
        }
        catch
        {
            string pointerPath = Path.Combine(root, "current.json");
            if (!String.IsNullOrEmpty(oldPointer))
            {
                string temp = pointerPath + ".rollback";
                File.WriteAllText(temp, oldPointer, Encoding.UTF8);
                if (!MoveFileEx(temp, pointerPath, MoveFileReplaceExisting | MoveFileWriteThrough))
                {
                    if (File.Exists(pointerPath)) File.Delete(pointerPath);
                    File.Move(temp, pointerPath);
                }
            }
            Status(version, "failed", "新バージョンの起動確認に失敗しました。前のEXEから再起動します。");
            // The old executable is still intact in its original version folder.
            try
            {
                if (File.Exists(currentExe))
                {
                    ProcessStartInfo restartOld = new ProcessStartInfo(currentExe);
                    restartOld.WorkingDirectory = Path.GetDirectoryName(currentExe);
                    restartOld.UseShellExecute = true;
                    Process.Start(restartOld);
                }
            }
            catch (Exception restartError) { Log("Previous version restart failed: " + restartError); }
            throw;
        }
    }

    private static int SelfTest(string output)
    {
        try
        {
            string root = Path.Combine(Path.GetTempPath(), "Focus Timer Side By Side 自己診断 " + Guid.NewGuid().ToString("N"));
            string data = Path.Combine(root, "data");
            Directory.CreateDirectory(data);
            string fakeApp = Path.Combine(root, "versions", "44.0.8", "FocusTimer.exe");
            Directory.CreateDirectory(Path.GetDirectoryName(fakeApp));
            byte[] bytes = new byte[] {0x4d,0x5a,1,2,3,4,5};
            File.WriteAllBytes(fakeApp, bytes);
            string hash;
            using (var stream=File.OpenRead(fakeApp))
            using (var sha=SHA256.Create()) hash=BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
            string current = "{\"version\":\"44.0.8\",\"executable\":\"versions/44.0.8/FocusTimer.exe\",\"sha256\":\"" + hash + "\"}";
            string temp = Path.Combine(root, "current.json.tmp");
            File.WriteAllText(temp,current,Encoding.UTF8);
            if (!MoveFileEx(temp,Path.Combine(root,"current.json"),MoveFileReplaceExisting|MoveFileWriteThrough))
                throw new Exception("Pointer atomic write failed: " + System.Runtime.InteropServices.Marshal.GetLastWin32Error());
            if (!File.Exists(fakeApp) || Sha256(fakeApp)!=hash) throw new Exception("Versioned app validation failed.");
            if (!File.Exists(Path.Combine(root,"current.json"))) throw new Exception("Current pointer missing.");
            File.WriteAllText(output,"{\"ok\":true,\"side_by_side\":true,\"unicode_path\":true}",Encoding.UTF8);
            try { Directory.Delete(root,true); } catch {}
            return 0;
        }
        catch(Exception ex)
        {
            try { File.WriteAllText(output,"{\"ok\":false,\"error\":\""+Escape(ex.ToString())+"\"}",Encoding.UTF8); } catch {}
            return 1;
        }
    }


    // Compatibility bridge for v44.0.7 and earlier Pigeon-style clients.
    // New v44.0.8 clients never call this path; they use --install-update below.
    private static int ApplyLegacyInPlace(string[] args)
    {
        string staged = Path.GetFullPath(args[1]);
        string target = Path.GetFullPath(args[2]);
        int parentPid = Int32.Parse(args[3]);
        string sha = args[4].ToLowerInvariant();
        string version = args[5];
        string backupDir = Path.GetFullPath(args[6]);
        DataRoot = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FocusTimerUltimatePro");
        LogPath = Path.Combine(DataRoot, "updater", "update-helper.log");
        StatusPath = Path.Combine(DataRoot, "update_status.json");

        if (!WaitForCurrentProcessTree(target, parentPid, 180))
            throw new TimeoutException("旧版Focus Timerプロセスが終了していません。更新ファイルは変更していません。");
        if (!File.Exists(staged) || Sha256(staged) != sha)
            throw new InvalidDataException("更新EXEのSHA-256が一致しません。");
        Directory.CreateDirectory(backupDir);
        string backup = Path.Combine(backupDir, "FocusTimer_" + DateTime.Now.ToString("yyyyMMdd_HHmmss") + ".exe.previous");
        File.Copy(target, backup, true);
        string temp = Path.Combine(Path.GetDirectoryName(target), ".FocusTimer.legacy." + Process.GetCurrentProcess().Id + ".tmp");
        File.Copy(staged, temp, true);
        if (!MoveFileEx(temp, target, MoveFileReplaceExisting | MoveFileWriteThrough))
        {
            int error = System.Runtime.InteropServices.Marshal.GetLastWin32Error();
            try { File.Delete(temp); } catch { }
            throw new IOException("旧版互換更新でEXEを置換できません。Win32 error=" + error);
        }
        if (Sha256(target) != sha)
        {
            File.Copy(backup, temp, true);
            MoveFileEx(temp, target, MoveFileReplaceExisting | MoveFileWriteThrough);
            throw new InvalidDataException("置換後のEXE SHA-256が一致しません。旧EXEを復元しました。");
        }
        ProcessStartInfo start = new ProcessStartInfo(target);
        start.WorkingDirectory = Path.GetDirectoryName(target);
        start.UseShellExecute = true;
        Process launched = Process.Start(start);
        if (launched == null) throw new InvalidOperationException("更新後のFocus Timerを起動できません。");
        Status(version, "success", "旧版互換アップデートに成功しました。次回更新からは別フォルダ方式を使用します。");
        return 0;
    }

    private static int Main(string[] args)
    {
        try
        {
            if (args.Length==2 && args[0]=="--self-test") return SelfTest(args[1]);
            if (args.Length==7 && args[0]=="--apply-update") return ApplyLegacyInPlace(args);
            if (args.Length==9 && args[0]=="--install-update") return InstallUpdate(args);
            throw new ArgumentException("不正な更新引数です。");
        }
        catch(Exception ex)
        {
            Log("UPDATE FAILED: "+ex);
            Status(args.Length>8?args[8]:(args.Length>5?args[5]:"unknown"),"failed",ex.Message);

            // If the app had already exited but the new version could not be
            // installed/launched, reopen the untouched original executable.
            if (args.Length == 9 && args[0] == "--install-update")
            {
                try
                {
                    int oldPid = Int32.Parse(args[3]);
                    string oldExe = Path.GetFullPath(args[4]);
                    if (File.Exists(oldExe) && WaitForCurrentProcessTree(oldExe, oldPid, 1))
                    {
                        ProcessStartInfo restart = new ProcessStartInfo(oldExe);
                        restart.WorkingDirectory = Path.GetDirectoryName(oldExe);
                        restart.UseShellExecute = true;
                        Process.Start(restart);
                        Log("The untouched previous EXE was restarted after update failure.");
                    }
                }
                catch (Exception restartError) { Log("Previous EXE restart failed: " + restartError); }
            }

            try { System.Windows.Forms.MessageBox.Show(
                "Focus Timerの更新に失敗しました。\n\n"+ex.Message+"\n\nログ："+LogPath,
                "Focus Timer アップデート",
                System.Windows.Forms.MessageBoxButtons.OK,
                System.Windows.Forms.MessageBoxIcon.Error); } catch {}
            return 1;
        }
    }
}