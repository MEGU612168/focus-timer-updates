using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Security.Cryptography;
using System.Windows.Forms;

internal static class FocusTimerBridge
{
    private const string InstallRootName = "Programs\\FocusTimerUltimatePro";
    private static string LocalRoot
    {
        get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), InstallRootName); }
    }

    private static void LaunchInstalled()
    {
        string launcher = Path.Combine(LocalRoot, "FocusTimerLauncher.exe");
        if (!File.Exists(launcher)) throw new FileNotFoundException("Focus Timer Launcherが見つかりません。", launcher);
        ProcessStartInfo start = new ProcessStartInfo(launcher);
        start.WorkingDirectory = LocalRoot;
        start.UseShellExecute = true;
        Process.Start(start);
    }

    private static string Sha256(string path)
    {
        using (var stream = File.OpenRead(path))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    private static bool HasValidCurrentInstall()
    {
        try
        {
            string launcher = Path.Combine(LocalRoot, "FocusTimerLauncher.exe");
            string pointer = Path.Combine(LocalRoot, "current.json");
            if (!File.Exists(launcher) || !File.Exists(pointer)) return false;
            string text = File.ReadAllText(pointer, Encoding.UTF8);
            Match versionMatch = Regex.Match(text, "\\"version\\"\\s*:\\s*\\"([0-9.]+)\\"");
            Match pathMatch = Regex.Match(text, "\\"executable\\"\\s*:\\s*\\"([^\\"]+)\\"");
            Match shaMatch = Regex.Match(text, "\\"sha256\\"\\s*:\\s*\\"([0-9a-f]{64})\\"");
            if (!versionMatch.Success || !pathMatch.Success || !shaMatch.Success) return false;
            Version installed = new Version(versionMatch.Groups[1].Value);
            if (installed < new Version("44.0.8")) return false;
            string relative = pathMatch.Groups[1].Value.Replace('/', Path.DirectorySeparatorChar);
            if (!relative.StartsWith("versions" + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) return false;
            string exe = Path.GetFullPath(Path.Combine(LocalRoot, relative));
            string canonicalRoot = Path.GetFullPath(LocalRoot).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (!exe.StartsWith(canonicalRoot + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) return false;
            if (!File.Exists(exe) || Sha256(exe) != shaMatch.Groups[1].Value) return false;
            using (var stream = File.OpenRead(exe))
                if (stream.ReadByte() != 0x4d || stream.ReadByte() != 0x5a) return false;
            return true;
        }
        catch { return false; }
    }

    private static int SelfTest(string output)
    {
        try
        {
            using (Stream resource = Assembly.GetExecutingAssembly().GetManifestResourceStream("FocusTimer_Setup.exe"))
            {
                if (resource == null) throw new FileNotFoundException("Embedded setup not found.");
                if (resource.Length < 1024 * 1024) throw new InvalidDataException("Embedded setup is unexpectedly small.");
                File.WriteAllText(output, "{\"ok\":true,\"embedded_setup_bytes\":" + resource.Length + "}", Encoding.UTF8);
            }
            return 0;
        }
        catch (Exception ex)
        {
            try { File.WriteAllText(output, "{\"ok\":false}", Encoding.UTF8); } catch { }
            return 1;
        }
    }

    private static int Main(string[] args)
    {
        if (args.Length == 2 && args[0] == "--self-test") return SelfTest(args[1]);
        try
        {
            if (HasValidCurrentInstall())
            {
                LaunchInstalled();
                return 0;
            }

            using (Stream resource = Assembly.GetExecutingAssembly().GetManifestResourceStream("FocusTimer_Setup.exe"))
            {
                if (resource == null) throw new FileNotFoundException("埋め込みセットアップが見つかりません。");
                string tempDir = Path.Combine(Path.GetTempPath(), "FocusTimerSetup");
                Directory.CreateDirectory(tempDir);
                string setup = Path.Combine(tempDir, "FocusTimer_Setup.exe");
                using (FileStream output = new FileStream(setup, FileMode.Create, FileAccess.Write, FileShare.None))
                {
                    resource.CopyTo(output);
                    output.Flush(true);
                }
                ProcessStartInfo install = new ProcessStartInfo(setup,
                    "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART");
                install.WorkingDirectory = tempDir;
                install.UseShellExecute = true;
                Process process = Process.Start(install);
                if (process == null) throw new InvalidOperationException("セットアップを起動できません。");
                process.WaitForExit();
                if (process.ExitCode != 0) throw new InvalidOperationException("セットアップに失敗しました。終了コード=" + process.ExitCode);
            }

            LaunchInstalled();
            return 0;
        }
        catch (Exception ex)
        {
            MessageBox.Show(
                "Focus Timerの初回移行に失敗しました。\n\n" + ex.Message,
                "Focus Timer",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
            return 1;
        }
    }
}