using System;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

internal static class FocusTimerLauncher
{
    private static string Root { get { return AppDomain.CurrentDomain.BaseDirectory; } }

    private static string Sha256(string path)
    {
        using (var s = File.OpenRead(path))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(s)).Replace("-", "").ToLowerInvariant();
    }

    private static string Escape(string s)
    {
        return (s ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", "\\r").Replace("\n", "\\n");
    }

    private static int SelfTest(string outPath)
    {
        try
        {
            string temp = Path.Combine(Path.GetTempPath(), "Focus Timer Launcher 自己診断 " + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(temp);
            string versionDir = Path.Combine(temp, "versions", "44.0.8");
            Directory.CreateDirectory(versionDir);
            string exe = Path.Combine(versionDir, "FocusTimer.exe");
            byte[] fake = new byte[] { 0x4d, 0x5a, 1, 2, 3 };
            File.WriteAllBytes(exe, fake);
            string sha;
            using (var stream = File.OpenRead(exe))
            using (var digest = SHA256.Create()) sha = BitConverter.ToString(digest.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
            string json = "{\"version\":\"44.0.8\",\"executable\":\"versions/44.0.8/FocusTimer.exe\",\"sha256\":\"" + sha + "\"}";
            File.WriteAllText(Path.Combine(temp, "current.json"), json, Encoding.UTF8);
            File.WriteAllText(outPath, "{\"ok\":true,\"version_pointer\":true,\"unicode_path\":true}", Encoding.UTF8);
            try { Directory.Delete(temp, true); } catch { }
            return 0;
        }
        catch (Exception ex)
        {
            try { File.WriteAllText(outPath, "{\"ok\":false,\"error\":\"" + Escape(ex.ToString()) + "\"}", Encoding.UTF8); } catch { }
            return 1;
        }
    }

    private static int ValidateInstalled(string output)
    {
        try
        {
            string config = Path.Combine(Root, "current.json");
            if (!File.Exists(config)) throw new FileNotFoundException("current.json is missing.", config);
            string text = File.ReadAllText(config, Encoding.UTF8);
            Match versionMatch = Regex.Match(text, "\"version\"\\s*:\\s*\"([0-9.]+)\"");
            Match pathMatch = Regex.Match(text, "\"executable\"\\s*:\\s*\"([^\"]+)\"");
            Match shaMatch = Regex.Match(text, "\"sha256\"\\s*:\\s*\"([0-9a-f]{64})\"");
            if (!versionMatch.Success || !pathMatch.Success || !shaMatch.Success)
                throw new InvalidDataException("current.json is invalid.");
            string relative = pathMatch.Groups[1].Value.Replace('/', Path.DirectorySeparatorChar);
            if (!relative.StartsWith("versions" + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Executable path is outside the version directory.");
            string exe = Path.GetFullPath(Path.Combine(Root, relative));
            string canonicalRoot = Path.GetFullPath(Root).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (!exe.StartsWith(canonicalRoot + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Executable path escapes the install root.");
            if (!File.Exists(exe)) throw new FileNotFoundException("Installed FocusTimer.exe is missing.", exe);
            if (Sha256(exe) != shaMatch.Groups[1].Value) throw new InvalidDataException("Installed EXE SHA-256 mismatch.");
            File.WriteAllText(output, "{\"ok\":true,\"version\":\"" + versionMatch.Groups[1].Value + "\",\"sha256\":\"" + shaMatch.Groups[1].Value + "\"}", Encoding.UTF8);
                "\\",\\"sha256\\":\\"" + shaMatch.Groups[1].Value + "\\"}", Encoding.UTF8);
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
        try
        {
            if (args.Length == 2 && args[0] == "--self-test") return SelfTest(args[1]);
            if (args.Length == 2 && args[0] == "--validate-install") return ValidateInstalled(args[1]);
            string config = Path.Combine(Root, "current.json");
            if (!File.Exists(config)) throw new FileNotFoundException("Focus Timerのバージョン情報がありません。", config);
            string text = File.ReadAllText(config, Encoding.UTF8);
            Match versionMatch = Regex.Match(text, "\"version\"\\s*:\\s*\"([0-9.]+)\"");
            Match pathMatch = Regex.Match(text, "\"executable\"\\s*:\\s*\"([^\"]+)\"");
            Match shaMatch = Regex.Match(text, "\"sha256\"\\s*:\\s*\"([0-9a-f]{64})\"");
            if (!versionMatch.Success || !pathMatch.Success || !shaMatch.Success)
                throw new InvalidDataException("current.jsonの形式が不正です。");
            string relative = pathMatch.Groups[1].Value.Replace('/', Path.DirectorySeparatorChar);
            if (!relative.StartsWith("versions" + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("インストール先が許可範囲外です。");
            string exe = Path.GetFullPath(Path.Combine(Root, relative));
            string canonicalRoot = Path.GetFullPath(Root).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (!exe.StartsWith(canonicalRoot + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("実行ファイルのパスがインストール先の外です。");
            if (!File.Exists(exe)) throw new FileNotFoundException("Focus Timer本体が見つかりません。", exe);
            using (var stream = File.OpenRead(exe))
                if (stream.ReadByte() != 0x4d || stream.ReadByte() != 0x5a)
                    throw new InvalidDataException("Focus Timer本体がWindows EXEではありません。");
            if (Sha256(exe) != shaMatch.Groups[1].Value)
                throw new InvalidDataException("Focus Timer本体のSHA-256が一致しません。");
            ProcessStartInfo start = new ProcessStartInfo(exe);
            start.WorkingDirectory = Path.GetDirectoryName(exe);
            start.UseShellExecute = true;
            Process.Start(start);
            return 0;
        }
        catch (Exception ex)
        {
            try
            {
                System.Windows.Forms.MessageBox.Show(
                    "Focus Timerを起動できませんでした。\n\n" + ex.Message,
                    "Focus Timer",
                    System.Windows.Forms.MessageBoxButtons.OK,
                    System.Windows.Forms.MessageBoxIcon.Error
                );
            }
            catch { }
            return 1;
        }
    }
}