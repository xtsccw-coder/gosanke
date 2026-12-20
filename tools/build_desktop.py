"""Compile the Windows GUI with the Windows .NET Framework compiler and a pinned WebView2 SDK."""
import hashlib
import io
import os
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

SDK = "1.0.3537.50"
URL = f"https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{SDK}/microsoft.web.webview2.{SDK}.nupkg"
SHA256 = "5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa"
SDK_FILES = {
    "Microsoft.Web.WebView2.Core.dll": "lib/net462/Microsoft.Web.WebView2.Core.dll",
    "Microsoft.Web.WebView2.WinForms.dll": "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
    "WebView2Loader.dll": "runtimes/win-x64/native/WebView2Loader.dll",
    "LICENSE.txt": "LICENSE.txt",
    "NOTICE.txt": "NOTICE.txt",
}


def desktop(root, version, sdk_path=None):
    if sdk_path is None:
        with urllib.request.urlopen(URL, timeout=90) as response:
            sdk = response.read(32 * 1024 * 1024)
    else:
        sdk = sdk_path.read_bytes()
    if hashlib.sha256(sdk).hexdigest() != SHA256:
        raise ValueError("WebView2 SDK SHA-256 mismatch")
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        with zipfile.ZipFile(io.BytesIO(sdk)) as archive:
            for name, entry in SDK_FILES.items():
                data = archive.read(entry)
                (tmp / name).write_bytes(data)
                yield "desktop/" + name, data
        (tmp / "Version.cs").write_text(
            'using System.Reflection;\n[assembly: AssemblyProduct("AI 讨论助手 (gosanke)")]\n'
            '[assembly: AssemblyTitle("AI 讨论助手 (gosanke)")]\n'
            '[assembly: AssemblyDescription("让多个 AI 分别出主意，互相检查，给你一份结论。")]\n'
            f'[assembly: AssemblyVersion("{version}.0")]\n[assembly: AssemblyFileVersion("{version}.0")]\n',
            encoding="utf-8")
        for source, exe in (("Launcher", "gosanke.exe"), ("Window", "desktop/gosanke-window.exe")):
            command = [str(compiler), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/codepage:65001",
                       "/win32icon:" + str(root / "gosanke/static/icon.ico"),
                       "/win32manifest:" + str(root / "desktop/app.manifest"),
                       "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
                       "/out:" + Path(exe).name]
            if source == "Window":
                command.extend(["/reference:System.Security.dll", str(root / "desktop/Credential.cs")])
                command.extend("/reference:" + n for n in SDK_FILES if n.startswith("Microsoft."))
            subprocess.run(command + ["Version.cs", str(root / f"desktop/{source}.cs")], cwd=tmp, check=True)
            yield exe, (tmp / Path(exe).name).read_bytes()
        yield "desktop/SOURCE.txt", f"Microsoft.Web.WebView2 {SDK}\n{URL}\nSHA256 {SHA256}\n".encode()
