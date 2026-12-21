using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.RegularExpressions;
using System.Windows.Forms;

internal static class SetupLauncher
{
    private const string BaseDirectory = @"D:\墨读安装临时";
    private static string Quote(string arg)
    {
        return "\"" + Regex.Replace(arg, "(\\\\*)\"|(\\\\+)$", m =>
            m.Groups[1].Success ? m.Groups[1].Value + m.Groups[1].Value + "\\\"" : m.Value + m.Value) + "\"";
    }

    [STAThread]
    private static int Main(string[] args)
    {
        if (!Directory.Exists(@"D:\"))
        {
            MessageBox.Show("墨读安装包需要 D 盘，用于安装和解包。", "墨读安装");
            return 1;
        }
        string folder = Path.Combine(BaseDirectory, Guid.NewGuid().ToString("N"));
        string installer = Path.Combine(folder, "Modu-Installer.exe");
        try
        {
            Directory.CreateDirectory(folder);
            // Resolve the actual volume before handing it to a program that extracts files.
            if ((File.GetAttributes(BaseDirectory) & FileAttributes.ReparsePoint) != 0 ||
                (File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("D 盘安装临时目录不能是目录联接。");
            using (Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("ModuPayload"))
            using (var file = new FileStream(installer, FileMode.CreateNew, FileAccess.Write))
                payload.CopyTo(file);
            var start = new ProcessStartInfo(installer)
            {
                WorkingDirectory = folder, UseShellExecute = false,
                Arguments = string.Join(" ", args.Select(Quote))
            };
            foreach (string name in new[] { "TEMP", "TMP", "TMPDIR" }) start.EnvironmentVariables[name] = folder;
            using (Process setup = Process.Start(start))
            {
                setup.WaitForExit();
                return setup.ExitCode;
            }
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "墨读安装", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        finally
        {
            try
            {
                if (File.Exists(installer)) File.Delete(installer);
                if (Directory.Exists(folder)) Directory.Delete(folder);
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }
}
