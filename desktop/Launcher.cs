using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class Launcher
{
    internal static bool Chinese = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh";
    internal static string L(string zh, string en) { return Chinese ? zh : en; }

    [STAThread]
    static int Main(string[] args)
    {
        bool test = args.Length == 1 && args[0] == "--self-test";
        if (args.Length != 0 && !test) return 2;
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string key;
        using (var hash = SHA256.Create())
            key = BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(root.ToUpperInvariant()))).Replace("-", "");
        if (test) key += Guid.NewGuid().ToString("N");
        string error = L("请完整解压到可写目录，或用 Start.cmd 查看详细提示。",
                         "Extract the full ZIP to a writable folder or run Start.cmd for details.");
        int code = 1;
        try
        {
            bool first;
            using (var restore = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\gosanke-show-" + key, out first))
            {
                if (!first) { restore.Set(); return 0; }
                string python = Path.Combine(root, "runtime", "python.exe");
                string script = Path.Combine(root, "tools", "start_windows.py");
                if (!File.Exists(python) || !File.Exists(script)) throw new FileNotFoundException();
                var start = new ProcessStartInfo(python, "-I -B -X utf8 \"" + script + "\" --desktop");
                start.WorkingDirectory = root;
                start.UseShellExecute = false;
                start.CreateNoWindow = true;
                start.RedirectStandardOutput = true;
                start.RedirectStandardError = true;
                start.EnvironmentVariables["GOSANKE_DESKTOP_ID"] = key;
                start.EnvironmentVariables.Remove("GOSANKE_DESKTOP_TEST");
                if (test)
                {
                    start.EnvironmentVariables["GOSANKE_DESKTOP_TEST"] = "1";
                    start.EnvironmentVariables["GOSANKE_NO_LOCAL_CONFIG"] = "1";
                }
                using (var process = Process.Start(start))
                {
                    process.BeginOutputReadLine();
                    process.BeginErrorReadLine();
                    process.WaitForExit();
                    code = process.ExitCode;
                }
            }
            if (code == 0) return 0;
            if (code == 21 && !test)
            {
                var choice = MessageBox.Show(
                    L("桌面窗口需要 Microsoft Edge WebView2 运行时。是否打开微软官方下载页？安装后重新打开本程序即可。\n\n也可以选“否”，用同目录的 Start.cmd 打开浏览器版。",
                      "Microsoft Edge WebView2 Runtime is missing. Open Microsoft's download page? Reopen gosanke after installing it.\n\nChoose No to use Start.cmd in the program folder instead."),
                    "gosanke · WebView2", MessageBoxButtons.YesNo, MessageBoxIcon.Information, MessageBoxDefaultButton.Button2);
                if (choice == DialogResult.Yes)
                    Process.Start(new ProcessStartInfo("https://developer.microsoft.com/microsoft-edge/webview2/") { UseShellExecute = true });
                else
                    Process.Start(new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "explorer.exe"),
                        "/select,\"" + Path.Combine(root, "Start.cmd") + "\"") { UseShellExecute = true });
                return code;
            }
            else if (code == 22)
                error = L("工作台窗口未能加载，请重新启动或使用 Start.cmd。",
                          "The workbench window could not load. Restart or use Start.cmd.");
        }
        catch (Exception) { code = 1; }
        if (!test) MessageBox.Show(error, L("AI 讨论助手 · gosanke 启动失败", "gosanke startup failed"),
                                   MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return code;
    }
}
