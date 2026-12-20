using System;
using System.Drawing;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

// Only the server's saved endpoint and a random binding are accepted over stdin.
// Never put the entered value in a command line, browser field, clipboard or log.
internal static class Credential
{
    static string L(string zh, string en)
    {
        return CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh" ? zh : en;
    }

    static void Send(string text)
    {
        byte[] data = Encoding.ASCII.GetBytes(text);
        using (var stream = Console.OpenStandardOutput()) stream.Write(data, 0, data.Length);
    }

    internal static int Run()
    {
        try
        {
            string action = Console.ReadLine();
            string kind = Console.ReadLine();
            string address = Console.ReadLine();
            byte[] binding = Convert.FromBase64String(Console.ReadLine());
            if (binding.Length != 32 || (kind != "openai-api" && kind != "anthropic-api") ||
                (action != "save" && action != "replace" && action != "remove")) return 1;
            Uri url;
            if (!Uri.TryCreate(address, UriKind.Absolute, out url) || url.UserInfo != "" ||
                !(url.Scheme == "https" || (url.Scheme == "http" && url.IsLoopback))) return 1;
            bool remove = action == "remove";
            string verb = remove ? L("删除密钥", "Remove key") : action == "save" ?
                L("加密保存", "Save encrypted key") : L("替换密钥", "Replace key");
            using (var dialog = new Form())
            using (var input = new TextBox())
            {
                dialog.Text = "gosanke · " + verb;
                dialog.FormBorderStyle = FormBorderStyle.FixedDialog;
                dialog.StartPosition = FormStartPosition.CenterScreen;
                dialog.AutoScaleMode = AutoScaleMode.Dpi;
                dialog.ClientSize = new Size(520, 321);
                dialog.MinimizeBox = dialog.MaximizeBox = false;
                dialog.Font = new Font("Segoe UI", 10);
                dialog.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                dialog.Controls.Add(new Label { Text = L("请核对接收密钥的服务地址", "Check where the key will be sent") + "  ·  " + kind,
                    AutoSize = false, Bounds = new Rectangle(22, 18, 478, 26) });
                dialog.Controls.Add(new TextBox { Text = address, ReadOnly = true, Multiline = true, TabStop = false,
                    ScrollBars = ScrollBars.Vertical, Bounds = new Rectangle(22, 48, 476, 62) });
                dialog.Controls.Add(new Label { Text = remove ?
                    L("删除后，用到这份密钥的议题将无法继续调用该服务。此操作不会撤销服务商账户中的密钥。",
                      "Topics using this key will lose access. This does not revoke the key with your provider.") :
                    L("只粘贴 API 密钥。Windows 会用当前用户身份加密保存。请勿向不信任的服务提供密钥。",
                      "Paste only the API key. Windows encrypts it for your account. Only use a trusted service."),
                    Bounds = new Rectangle(22, 122, 476, 59) });
                input.Bounds = new Rectangle(22, 185, 476, 32);
                input.UseSystemPasswordChar = true;
                input.MaxLength = 8193;
                input.Visible = !remove;
                dialog.Controls.Add(input);
                var error = new Label { Bounds = new Rectangle(22, 220, 476, 35), ForeColor = Color.Firebrick };
                dialog.Controls.Add(error);
                var cancel = new Button { Text = L("取消", "Cancel"), DialogResult = DialogResult.Cancel,
                    Bounds = new Rectangle(232, 265, 100, 34) };
                var ok = new Button { Text = verb, Bounds = new Rectangle(343, 265, 155, 34) };
                ok.Click += (s, e) => {
                    if (!remove && (input.Text.Length < 1 || input.Text.Length > 8192 ||
                        Array.Exists(input.Text.ToCharArray(), c => c < 33 || c > 126)))
                    {
                        error.Text = L("密钥不能为空，也不能含空格或换行。", "Enter a key without spaces or line breaks.");
                        return;
                    }
                    dialog.DialogResult = DialogResult.OK;
                };
                dialog.Controls.Add(cancel);
                dialog.Controls.Add(ok);
                dialog.CancelButton = cancel;
                dialog.Shown += (s, e) => { dialog.Activate(); if (remove) cancel.Focus(); else input.Focus(); };
                if (dialog.ShowDialog() != DialogResult.OK) return 2;
                if (remove) { Send("REMOVE"); return 0; }
                byte[] plain = Encoding.ASCII.GetBytes(input.Text);
                input.Clear();
                try { Send(Convert.ToBase64String(ProtectedData.Protect(plain, binding, DataProtectionScope.CurrentUser))); }
                finally { Array.Clear(plain, 0, plain.Length); }
                return 0;
            }
        }
        catch (Exception) { return 1; }
    }
}
