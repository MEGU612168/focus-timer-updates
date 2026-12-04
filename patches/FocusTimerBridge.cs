using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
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

    private static int SelfTest(string output)
    {
        try
        {
            using (Stream resource = Assembly.GetExecutingAssembly().GetManifestResourceStream("FocusTimer_Setup.exe"))
            {
                if (resource == null) throw new FileNotFoundException("Embedded setup not found.");
                if (resource.Length < 1024 * 1024) throw new InvalidDataException("Embedded setup is unexpectedly small.");
                File.WriteAllText(output, "{\\\"ok\\\":true,\\\"embedded_setup_bytes\\\":" + resource.Length + "}", Encoding.UTF8);
            }
            return 0;
        }
        catch (Exception ex)
        {
            try { File.WriteAllText(output, "{\\\"ok\\\":false,\\\"error\\\":\\\"" + ex.Message.Replace("\\", "/").Replace("\\\"", "'") + "\\\"}", Encoding.UTF8); } catch { }
            return 1;
        }
    }

    private static int Main(string[] args)
    {
        if (args.Length == 2 && args[0] == "--self-test") return SelfTest(args[1]);
        try
        {
            string launcher = Path.Combine(LocalRoot, "FocusTimerLauncher.exe");
            string pointer = Path.Combine(LocalRoot, "current.json");
            if (File.Exists(launcher) && File.Exists(pointer))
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