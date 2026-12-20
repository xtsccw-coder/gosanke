using System;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class Workbench : Form
{
    readonly bool test;
    readonly string key;
    readonly Uri origin;
    readonly NotifyIcon tray;
    readonly ToolStripMenuItem summary;
    readonly WebView2 view = new WebView2();
    readonly EventWaitHandle restore;
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    readonly DateTime deadline = DateTime.UtcNow.AddSeconds(45);
    readonly bool chinese = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh";
    bool exiting, ready, hinted;
    int code = 22;
    string L(string zh, string en) { return chinese ? zh : en; }

    Workbench(int port, string id)
    {
        key = id;
        test = Environment.GetEnvironmentVariable("GOSANKE_DESKTOP_TEST") == "1";
        restore = EventWaitHandle.OpenExisting(@"Local\gosanke-show-" + key);
        origin = new Uri("http://127.0.0.1:" + port + "/");
        Text = L("AI 讨论助手 · gosanke", "gosanke · AI discussion assistant");
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(480, 380);
        var area = Screen.PrimaryScreen.WorkingArea;
        Size = new Size(Math.Min(1440, area.Width - 40), Math.Min(920, area.Height - 40));
        BackColor = Color.FromArgb(247, 248, 250);
        AutoScaleMode = AutoScaleMode.Dpi;
        view.Dock = DockStyle.Fill;
        view.AllowExternalDrop = false;
        Controls.Add(view);
        if (test) { ShowInTaskbar = false; Opacity = 0; }
        var menu = new ContextMenuStrip();
        menu.Items.Add(L("打开 AI 讨论助手", "Open gosanke"), null, (s, e) => BringBack());
        summary = new ToolStripMenuItem(L("正在启动…", "Starting…")) { Enabled = false };
        menu.Items.Add(summary);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(L("退出工作台（后台议题继续）", "Quit workbench (jobs continue)"), null, (s, e) => Finish(0));
        tray = new NotifyIcon { Text = Text, Icon = Icon, ContextMenuStrip = menu, Visible = !test };
        tray.DoubleClick += (s, e) => BringBack();
        tray.BalloonTipClicked += (s, e) => BringBack();
        timer.Interval = 300;
        timer.Tick += (s, e) => {
            if (restore.WaitOne(0)) BringBack();
            if ((!ready || test) && DateTime.UtcNow > deadline) Finish(22);
        };
        Shown += Start;
        FormClosing += (s, e) => {
            if (!exiting && e.CloseReason == CloseReason.UserClosing && ready)
            {
                e.Cancel = true;
                Hide();
                if (!hinted) Notify(L("工作台已收进托盘。双击图标恢复，右键可退出。",
                                      "Still running in the tray. Double-click to restore or right-click to quit."));
                hinted = true;
            }
            else if (!exiting) code = 0;
        };
        FormClosed += (s, e) => {
            exiting = true;
            timer.Stop();
            tray.Visible = false;
            tray.Dispose();
            menu.Dispose();
            restore.Dispose();
            timer.Dispose();
        };
    }

    void Notify(string text)
    {
        if (!test && !exiting) tray.ShowBalloonTip(4000, Text, text, ToolTipIcon.Info);
    }

    void BringBack()
    {
        if (exiting) return;
        if (!Visible) Show();
        if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        Activate();
        view.Focus();
    }

    void Finish(int result)
    {
        if (exiting) return;
        exiting = true;
        code = result;
        Close();
    }

    async void ReadStatus()
    {
        try
        {
            while (!exiting)
            {
                string line = await Task.Run(() => Console.ReadLine());
                if (exiting) return;
                if (line == null) { Finish(22); return; }
                string[] parts = line.Split(' ');
                int running, waiting;
                if (parts.Length != 3 || !int.TryParse(parts[0], out running) || !int.TryParse(parts[1], out waiting)) continue;
                summary.Text = String.Format(L("运行中 {0} · 待决定 {1}", "Running {0} · Needs input {1}"), running, waiting);
                tray.Text = L("AI 讨论助手", "gosanke") + " · " + summary.Text;
                if (parts[2] == "done") Notify(L("有议题已结束，打开工作台查看结果。", "A topic finished. Open the workbench to see the result."));
                if (parts[2] == "waiting") Notify(L("有议题正在等待你决定。", "A topic needs your input."));
            }
        }
        catch (Exception) { if (!exiting) Finish(22); }
    }

    bool Local(string url)
    {
        Uri target;
        return Uri.TryCreate(url, UriKind.Absolute, out target) && target.Scheme == origin.Scheme &&
               target.Host == origin.Host && target.Port == origin.Port && target.UserInfo.Length == 0;
    }

    async void Start(object sender, EventArgs args)
    {
        timer.Start();
        ReadStatus();
        try
        {
            var profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                       "gosanke", "WebView2", key.Substring(0, 24));
            if (test) profile = Environment.GetEnvironmentVariable("GOSANKE_DESKTOP_TEST_PROFILE");
            var env = await CoreWebView2Environment.CreateAsync(null, profile);
            if (exiting) return;
            await view.EnsureCoreWebView2Async(env);
            if (exiting) return;
            var core = view.CoreWebView2;
            var settings = core.Settings;
            settings.AreHostObjectsAllowed = false;
            settings.IsWebMessageEnabled = false;
            settings.IsStatusBarEnabled = false;
            settings.IsPasswordAutosaveEnabled = false;
            settings.IsGeneralAutofillEnabled = false;
            settings.AreDevToolsEnabled = false;
            settings.AreBrowserAcceleratorKeysEnabled = false;
            settings.AreDefaultContextMenusEnabled = false;
            settings.IsSwipeNavigationEnabled = false;
            core.NavigationStarting += (s, e) => { if (!Local(e.Uri)) e.Cancel = true; };
            core.NewWindowRequested += (s, e) => { e.Handled = true; };
            core.LaunchingExternalUriScheme += (s, e) => { e.Cancel = true; };
            core.PermissionRequested += (s, e) => { e.State = CoreWebView2PermissionState.Deny; };
            core.DownloadStarting += (s, e) => { e.Cancel = true; };
            core.NavigationCompleted += async (s, e) => {
                if (exiting || ready) return;
                if (!e.IsSuccess) { Finish(22); return; }
                ready = true;
                if (!test) return;
                try
                {
                    for (int i = 0; i < 80; i++)
                    {
                        string ok = await core.ExecuteScriptAsync("!!document.querySelector('[data-act=welcomeDemo]')");
                        if (ok == "true")
                        {
                            await core.ExecuteScriptAsync("document.querySelector('[data-act=welcomeDemo]').click()");
                            for (int j = 0; j < 80; j++)
                            {
                                string demo = await core.ExecuteScriptAsync("!!document.querySelector('.welcomeReport')?.textContent.includes('真实模型调用 0 次')");
                                if (demo == "true")
                                {
                                    Close();
                                    if (Visible || exiting) { Finish(24); return; }
                                    restore.Set();
                                    for (int k = 0; k < 20 && !Visible; k++) await Task.Delay(100);
                                    if (!Visible || Local("https://example.invalid/") || !Local(origin.AbsoluteUri))
                                        { Finish(24); return; }
                                    ((ToolStripMenuItem)tray.ContextMenuStrip.Items[3]).PerformClick();
                                    return;
                                }
                                await Task.Delay(150);
                            }
                            break;
                        }
                        await Task.Delay(150);
                    }
                }
                catch (Exception) { }
                Finish(23);
            };
            core.Navigate(origin.AbsoluteUri + (test ? "#welcome" : ""));
        }
        catch (WebView2RuntimeNotFoundException) { Finish(21); }
        catch (Exception) { Finish(22); }
    }

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length == 1 && args[0] == "--credential")
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            return Credential.Run();
        }
        int port;
        string key = Environment.GetEnvironmentVariable("GOSANKE_DESKTOP_ID");
        if (args.Length != 1 || !int.TryParse(args[0], out port) || port < 1 || port > 65535 ||
            String.IsNullOrEmpty(key) || key.Length < 64) return 22;
        try
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var window = new Workbench(port, key))
            {
                Application.Run(window);
                return window.code;
            }
        }
        catch (Exception) { return 22; }
    }
}
