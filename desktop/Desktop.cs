using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class Desktop : Form
{
    private readonly string root;
    private readonly bool verify;
    private readonly Label status = new Label();
    private readonly WebView2 web = new WebView2();
    private Process reader;
    private Uri home;
    private bool closing;

    [STAThread]
    private static int Main(string[] args)
    {
        SetProcessDpiAwarenessContext(new IntPtr(-4));
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        string root = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, ".."));
        if (!String.Equals(Path.GetPathRoot(root), "D:\\", StringComparison.OrdinalIgnoreCase))
        {
            MessageBox.Show("请把墨读放到 D 盘后再启动。", "墨读");
            return 1;
        }
        bool verify = Array.IndexOf(args, "--smoke-test") >= 0;
        try
        {
            using (var form = new Desktop(root, verify))
            {
                Application.Run(form);
                return form.ExitCode;
            }
        }
        catch (Exception error)
        {
            if (!verify) MessageBox.Show(error.Message, "墨读");
            return 1;
        }
    }

    [DllImport("user32.dll")]
    private static extern IntPtr GetWindowDpiAwarenessContext(IntPtr window);

    [DllImport("user32.dll")]
    private static extern bool SetProcessDpiAwarenessContext(IntPtr context);

    [DllImport("user32.dll")]
    private static extern bool AreDpiAwarenessContextsEqual(IntPtr first, IntPtr second);

    private int ExitCode { get; set; }

    private Desktop(string root, bool verify)
    {
        this.root = root;
        this.verify = verify;
        Text = "墨读";
        ClientSize = new Size(1280, 820);
        MinimumSize = new Size(660, 460);
        AutoScaleMode = AutoScaleMode.Dpi;
        StartPosition = FormStartPosition.CenterScreen;
        string icon = Path.Combine(root, "web", "modu.ico");
        if (File.Exists(icon)) Icon = new Icon(icon);
        web.Dock = DockStyle.Fill;
        web.Visible = false;
        status.Dock = DockStyle.Fill;
        status.TextAlign = ContentAlignment.MiddleCenter;
        status.Font = new Font("Microsoft YaHei UI", 12);
        status.Text = "正在打开墨读…";
        Controls.Add(web);
        Controls.Add(status);
        Shown += async delegate { await StartReader(); };
        FormClosing += delegate { Shutdown(); };
    }

    private async Task StartReader()
    {
        string scratch = Path.Combine(root, "temp");
        Directory.CreateDirectory(scratch);
        foreach (string name in new[] { "TEMP", "TMP", "TMPDIR" }) Environment.SetEnvironmentVariable(name, scratch);
        string profile = Path.Combine(root, "data", "webview2");
        try
        {
            var environment = await CoreWebView2Environment.CreateAsync(null, profile);
            if (closing) return;
            await web.EnsureCoreWebView2Async(environment);
            if (closing) return;
            var core = web.CoreWebView2;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreDefaultScriptDialogsEnabled = true;
            core.NavigationStarting += delegate(object sender, CoreWebView2NavigationStartingEventArgs e)
            {
                Uri target;
                if (Uri.TryCreate(e.Uri, UriKind.Absolute, out target) &&
                    home != null && target.GetLeftPart(UriPartial.Authority) == home.GetLeftPart(UriPartial.Authority))
                    return;
                e.Cancel = true;
            };
            core.NewWindowRequested += delegate(object sender, CoreWebView2NewWindowRequestedEventArgs e)
            {
                e.Handled = true;
                Uri target;
                if (Uri.TryCreate(e.Uri, UriKind.Absolute, out target) && target.Scheme == "https" && e.IsUserInitiated)
                {
                    try { Process.Start(new ProcessStartInfo(target.AbsoluteUri) { UseShellExecute = true }); }
                    catch (Exception) { MessageBox.Show("无法打开外部链接。", "墨读"); }
                }
            };
            core.NavigationCompleted += async delegate(object sender, CoreWebView2NavigationCompletedEventArgs e)
            {
                if (closing) return;
                if (!e.IsSuccess) { Fail("无法打开本地阅读服务。"); return; }
                web.Visible = true;
                status.Visible = false;
                web.Focus();
                if (verify) await VerifyWindow(core, scratch);
            };

            reader = LaunchService(scratch);
            reader.BeginErrorReadLine();
            Task<string> greeting = reader.StandardOutput.ReadLineAsync();
            if (await Task.WhenAny(greeting, Task.Delay(15000)) != greeting)
                throw new InvalidOperationException("本地阅读服务启动超时。");
            string address = await greeting;
            if (closing) return;
            if (address == null || !Regex.IsMatch(address, @"\Ahttp://127\.0\.0\.1:[0-9]+/[A-Za-z0-9_-]+/\z"))
                throw new InvalidOperationException("无法启动本地阅读服务，请检查运行环境。");
            home = new Uri(address);
            ConsumeOutput(reader.StandardOutput);
            core.Navigate(home.AbsoluteUri);
        }
        catch (WebView2RuntimeNotFoundException)
        {
            Fail("找不到 Microsoft Edge WebView2 Runtime。安装运行时后即可使用桌面窗口。");
        }
        catch (Exception error)
        {
            if (!closing) Fail(error.Message);
        }
    }

    private Process LaunchService(string scratch)
    {
        var start = new ProcessStartInfo
        {
            FileName = Path.Combine(root, "python", "python.exe"),
            Arguments = "-B -X utf8 app/start.py --desktop",
            WorkingDirectory = root,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8
        };
        foreach (string key in new[] { "TEMP", "TMP", "TMPDIR" }) start.EnvironmentVariables[key] = scratch;
        return Process.Start(start);
    }

    private async void ConsumeOutput(StreamReader stream)
    {
        try { while (await stream.ReadLineAsync() != null) { } }
        catch (IOException) { }
        catch (ObjectDisposedException) { }
    }

    private async Task VerifyWindow(CoreWebView2 core, string scratch)
    {
        try
        {
            for (int n = 0; n < 40 && !closing; n++)
            {
                string ready = await core.ExecuteScriptAsync(
                    "Boolean(document.getElementById('vocab') && document.querySelector('.sheet img') && document.getElementById('file'))");
                if (ready == "true")
                {
                    File.WriteAllText(Path.Combine(scratch, "desktop-smoke.txt"),
                        "PASS: WebView2 loaded the local reader and rendered the demo. PerMonitorV2=" + AreDpiAwarenessContextsEqual(GetWindowDpiAwarenessContext(Handle), new IntPtr(-4)) + "; devicePixelRatio=" + await core.ExecuteScriptAsync("window.devicePixelRatio"));
                    Close();
                    return;
                }
                await Task.Delay(250);
            }
            if (!closing) Fail("桌面窗口验证超时。");
        }
        catch (Exception e) { if (!closing) Fail(e.Message); }
    }

    private void Fail(string message)
    {
        ExitCode = 1;
        if (!verify) MessageBox.Show(this, message, "墨读", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        else File.WriteAllText(Path.Combine(root, "temp", "desktop-smoke.txt"), message);
        Close();
    }

    private void Shutdown()
    {
        closing = true;
        if (reader == null) return;
        try
        {
            if (!reader.HasExited)
            {
                reader.StandardInput.Close();
                // The server exits after active requests complete and releases its model itself.
            }
        }
        catch (InvalidOperationException) { }
        catch (IOException) { }
    }
}
