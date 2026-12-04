using System;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Runtime.InteropServices;

internal static class FocusTimerUpdater
{
    private const int MoveFileReplaceExisting = 0x1;
    private const int MoveFileWriteThrough = 0x8;
    private static string logPath = "";
    private static string statusPath = "";

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool MoveFileEx(string existingName, string newName, int flags);

    private static void Log(string message)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(logPath));
            File.AppendAllText(logPath, DateTime.Now.ToString("o") + " " + message + Environment.NewLine, Encoding.UTF8);
        }
        catch { }
    }

    private static string Sha256(string path)
    {
        using (var stream = File.OpenRead(path))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    private static bool ReplaceExisting(string source, string destination)
    {
        return MoveFileEx(source, destination, MoveFileReplaceExisting | MoveFileWriteThrough);
    }

    private static void WriteStatus(string version, string state, string message)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(statusPath));
            string json = "{\"status\":\"" + Escape(state) + "\",\"version\":\"" + Escape(version) +
                          "\",\"message\":\"" + Escape(message) + "\",\"updated_at\":\"" +
                          DateTime.Now.ToString("o") + "\"}";
            File.WriteAllText(statusPath, json, Encoding.UTF8);
        }
        catch { }
    }

    private static string Escape(string value)
    {
        return (value ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"")
            .Replace("\r", "\\r").Replace("\n", "\\n");
    }

    private static bool WaitForProcessExit(int pid, int seconds)
    {
        try
        {
            using (Process process = Process.GetProcessById(pid))
                return process.WaitForExit(seconds * 1000);
        }
        catch (ArgumentException) { return true; }
        catch { return false; }
    }

    private static bool AnotherTargetInstanceRunning(string target)
    {
        string fullTarget = Path.GetFullPath(target);
        string processName = Path.GetFileNameWithoutExtension(target);
        foreach (Process process in Process.GetProcessesByName(processName))
        {
            try
            {
                if (process.Id == Process.GetCurrentProcess().Id) continue;
                string image = process.MainModule.FileName;
                if (String.Equals(Path.GetFullPath(image), fullTarget, StringComparison.OrdinalIgnoreCase))
                    return true;
            }
            catch { }
            finally { try { process.Dispose(); } catch { } }
        }
        return false;
    }

    private static int Apply(string[] args)
    {
        string staged = Path.GetFullPath(args[1]);
        string target = Path.GetFullPath(args[2]);
        int parentPid = Int32.Parse(args[3]);
        string expectedSha = args[4].ToLowerInvariant();
        string version = args[5];
        string backupDir = Path.GetFullPath(args[6]);

        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string dataRoot = Path.Combine(local, "FocusTimerUltimatePro");
        logPath = Path.Combine(dataRoot, "updater", "update-helper.log");
        statusPath = Path.Combine(dataRoot, "update_status.json");

        bool parentExited = WaitForProcessExit(parentPid, 120);
        if (!parentExited) throw new TimeoutException("Focus Timer did not close normally within 120 seconds.");

        // The exact target EXE must be released; do not close other instances behind the user's back.
        for (int i = 0; i < 8; i++)
        {
            if (!AnotherTargetInstanceRunning(target)) break;
            Thread.Sleep(500);
        }
        if (AnotherTargetInstanceRunning(target))
            throw new InvalidOperationException("Another instance of this Focus Timer EXE is still running. No file was changed.");

        if (!File.Exists(staged)) throw new FileNotFoundException("The staged update file is missing.", staged);
        if (!File.Exists(target)) throw new FileNotFoundException("The current Focus Timer EXE is missing.", target);
        if (!String.Equals(Path.GetFileName(target), "FocusTimer.exe", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Unexpected target executable name.");
        if (expectedSha.Length != 64 || Sha256(staged) != expectedSha)
            throw new InvalidDataException("Staged FocusTimer.exe SHA-256 does not match the stable manifest.");
        using (var input = File.OpenRead(staged))
        {
            if (input.ReadByte() != 0x4D || input.ReadByte() != 0x5A)
                throw new InvalidDataException("Staged file is not a Windows executable.");
        }

        Directory.CreateDirectory(backupDir);
        string oldVersion = "unknown";
        string versionPath = Path.Combine(Path.GetDirectoryName(target), "VERSION.txt");
        if (File.Exists(versionPath))
        {
            try { oldVersion = File.ReadAllText(versionPath).Trim(); } catch { }
        }
        string backup = Path.Combine(backupDir, "FocusTimer_" + oldVersion + "_" +
                                     DateTime.Now.ToString("yyyyMMdd_HHmmss") + ".exe.previous");
        File.Copy(target, backup, true);

        string targetDir = Path.GetDirectoryName(target);
        string temp = Path.Combine(targetDir, ".FocusTimer.new." + Process.GetCurrentProcess().Id + ".tmp");
        string rollback = Path.Combine(targetDir, ".FocusTimer.old." + Process.GetCurrentProcess().Id + ".tmp");
        bool replaced = false;

        try
        {
            if (File.Exists(temp)) File.Delete(temp);
            if (File.Exists(rollback)) throw new IOException("A previous rollback file is still present.");
            File.Copy(staged, temp, true);
            if (Sha256(temp) != expectedSha) throw new InvalidDataException("The same-folder staged copy failed SHA-256 verification.");

            if (!ReplaceExisting(temp, target))
            {
                int error = Marshal.GetLastWin32Error();
                Log("MoveFileEx failed with Win32 error " + error + "; trying two-step rollback-safe rename.");
                File.Move(target, rollback);
                try
                {
                    File.Move(temp, target);
                    replaced = true;
                }
                catch
                {
                    if (!File.Exists(target) && File.Exists(rollback)) File.Move(rollback, target);
                    throw;
                }
            }
            else
            {
                replaced = true;
            }

            if (Sha256(target) != expectedSha)
                throw new InvalidDataException("The installed executable failed its post-replacement SHA-256 check.");

            try { if (File.Exists(rollback)) File.Delete(rollback); } catch { }
            try { File.Delete(staged); } catch { }

            ProcessStartInfo start = new ProcessStartInfo(target);
            start.WorkingDirectory = targetDir;
            start.UseShellExecute = true;
            Process launched = Process.Start(start);
            if (launched == null) throw new InvalidOperationException("Windows did not start the updated Focus Timer.");
            if (!launched.WaitForExit(12000))
            {
                Log("Update v" + version + " launched and remained running.");
                WriteStatus(version, "success", "Updated Focus Timer launched; SHA-256 verified.");
                return 0;
            }
            throw new InvalidOperationException("Updated Focus Timer exited immediately with code " + launched.ExitCode + ".");
        }
        catch
        {
            // Roll back to the previous exact EXE before trying to restart it.
            string restore = Path.Combine(targetDir, ".FocusTimer.restore." + Process.GetCurrentProcess().Id + ".tmp");
            File.Copy(backup, restore, true);
            if (!ReplaceExisting(restore, target))
            {
                if (File.Exists(target)) File.Delete(target);
                File.Move(restore, target);
            }
            Log("Previous EXE restored from " + backup);
            try
            {
                ProcessStartInfo startOld = new ProcessStartInfo(target);
                startOld.WorkingDirectory = targetDir;
                startOld.UseShellExecute = true;
                Process.Start(startOld);
            }
            catch (Exception restartError) { Log("Previous EXE restart failed: " + restartError); }
            throw;
        }
    }

    private static int SelfTest(string outputPath)
    {
        try
        {
            string root = Path.Combine(Path.GetTempPath(), "Focus Timer updater 自己診断 " + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            string oldFile = Path.Combine(root, "FocusTimer.exe");
            string newFile = Path.Combine(root, "FocusTimer.new.exe");
            string backup = Path.Combine(root, "FocusTimer.exe.previous");
            File.WriteAllBytes(oldFile, new byte[] { 0x4D, 0x5A, 1, 2, 3 });
            File.WriteAllBytes(newFile, new byte[] { 0x4D, 0x5A, 9, 8, 7 });
            File.Copy(oldFile, backup, true);
            if (!ReplaceExisting(newFile, oldFile)) throw new Exception("MoveFileEx returned false: " + Marshal.GetLastWin32Error());
            byte[] result = File.ReadAllBytes(oldFile);
            if (result.Length != 5 || result[2] != 9 || result[4] != 7) throw new Exception("Replacement contents mismatch.");
            File.WriteAllText(outputPath, "{\"ok\":true,\"move_file_ex\":true,\"unicode_path\":true}", Encoding.UTF8);
            try { Directory.Delete(root, true); } catch { }
            return 0;
        }
        catch (Exception ex)
        {
            try { File.WriteAllText(outputPath, "{\"ok\":false,\"error\":\"" + Escape(ex.ToString()) + "\"}", Encoding.UTF8); } catch { }
            return 1;
        }
    }

    private static int Main(string[] args)
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string dataRoot = Path.Combine(local, "FocusTimerUltimatePro");
        logPath = Path.Combine(dataRoot, "updater", "update-helper.log");
        statusPath = Path.Combine(dataRoot, "update_status.json");

        try
        {
            if (args.Length == 2 && args[0] == "--self-test")
                return SelfTest(args[1]);
            if (args.Length != 7 || args[0] != "--apply-update")
                throw new ArgumentException("Invalid updater arguments.");
            return Apply(args);
        }
        catch (Exception ex)
        {
            Log("UPDATE FAILED: " + ex);
            string version = args.Length > 5 ? args[5] : "unknown";
            WriteStatus(version, "failed", ex.Message);
            return 1;
        }
    }
}