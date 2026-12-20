"""Create a per-user x64 MSI from the checked portable ZIP. Does not install anything."""
import argparse
import hashlib
import io
import json
import re
import subprocess
import tempfile
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

WIX_URL = "https://api.nuget.org/v3-flatcontainer/wix/3.14.1/wix.3.14.1.nupkg"
WIX_SHA256 = "15d50463c73dce31fbea5440ac33af47e92d54d4188166d207e9e39577b8fe0f"
UPGRADE_CODE = uuid.UUID("57864099-7943-4da2-a500-e566cba405aa")
ROOT = Path(__file__).resolve().parents[1]
add = ET.SubElement


def ident(name):
    return "g" + hashlib.sha256(name.encode()).hexdigest()[:24]


def author(files, version):
    wix = ET.Element("Wix", xmlns="http://schemas.microsoft.com/wix/2006/wi")
    product = add(wix, "Product", Id="*", Name="AI 讨论助手 (gosanke)", Manufacturer="xtsccw-coder", Language="2052",
                  Codepage="936", Version=version, UpgradeCode=str(UPGRADE_CODE))
    add(product, "Package", InstallerVersion="500", Compressed="yes", InstallScope="perUser",
        InstallPrivileges="limited", Platform="x64", SummaryCodepage="936")
    add(product, "MajorUpgrade", DowngradeErrorMessage="A newer version of gosanke is already installed.")
    add(product, "MediaTemplate", EmbedCab="yes", CompressionLevel="high")
    add(product, "Icon", Id="gosanke.ico", SourceFile="gosanke/gosanke/static/icon.ico")
    add(product, "Property", Id="ARPPRODUCTICON", Value="gosanke.ico")
    add(product, "UIRef", Id="WixUI_Minimal")
    add(product, "WixVariable", Id="WixUILicenseRtf", Value="license.rtf")
    target = add(product, "Directory", Id="TARGETDIR", Name="SourceDir")
    add(target, "Directory", Id="DesktopFolder")
    add(target, "Directory", Id="ProgramMenuFolder")
    local = add(target, "Directory", Id="LocalAppDataFolder")
    programs = add(local, "Directory", Id="LocalPrograms", Name="Programs")
    dirs = {"": add(programs, "Directory", Id="INSTALLDIR", Name="gosanke")}
    feature = add(product, "Feature", Id="Main", Title="gosanke", Level="1")
    for name in sorted(files):
        parent = ""
        for part in name.split("/")[:-1]:
            key = (parent + "/" + part).lstrip("/")
            if key not in dirs:
                dirs[key] = add(dirs[parent], "Directory", Id=ident("dir/" + key), Name=part)
            parent = key
        cid = ident(name)
        component = add(dirs[parent], "Component", Id=cid, Guid=str(uuid.uuid5(UPGRADE_CODE, name)), Win64="yes")
        add(component, "RegistryValue", Root="HKCU", Key=r"Software\gosanke\InstalledFiles",
            Name=cid, Type="integer", Value="1", KeyPath="yes")
        add(component, "File", Id="f" + cid, Source="gosanke/" + name, Name=name.split("/")[-1])
        if name == "gosanke.exe":
            for location in ("ProgramMenuFolder", "DesktopFolder"):
                add(component, "Shortcut", Id="s" + location, Directory=location, Name="AI 讨论助手 (gosanke)",
                    Description="让多个 AI 分别出主意，互相检查，给你一份结论。",
                    Target="[INSTALLDIR]gosanke.exe", WorkingDirectory="INSTALLDIR", Icon="gosanke.ico")
            shortcuts = component
        add(feature, "ComponentRef", Id=cid)
    # Windows Installer removes only empty program folders. Never recurse into user data.
    for folder in dirs.values():
        add(shortcuts, "RemoveFolder", Id="r" + folder.get("Id"), Directory=folder.get("Id"), On="uninstall")
    return ET.tostring(wix, encoding="utf-8", xml_declaration=True)


def build(out, sdk_path=None):
    archive = out / "gosanke-windows-x64.zip"
    checks = out / "SHA256SUMS.txt"
    digests = {line.split()[1]: line.split()[0] for line in checks.read_text(encoding="ascii").splitlines()}
    data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != digests[archive.name]:
        raise ValueError("Portable ZIP mismatch")
    if sdk_path:
        sdk = sdk_path.read_bytes()
    else:
        with urllib.request.urlopen(WIX_URL, timeout=120) as response:
            sdk = response.read(64 * 1024 * 1024)
    if hashlib.sha256(sdk).hexdigest() != WIX_SHA256:
        raise ValueError("WiX SHA-256 mismatch")
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work).resolve()
        with zipfile.ZipFile(io.BytesIO(sdk)) as wix:
            wix.extractall(tmp)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files = [n.removeprefix("gosanke/") for n in z.namelist()]
            if ("gosanke.exe" not in files or "desktop/gosanke-window.exe" not in files
                    or any(not n.startswith("gosanke/") or not re.fullmatch(r"[\w./-]+", n)
                           or ".." in n.split("/") or "config.local.json" in n for n in z.namelist())):
                raise ValueError("Invalid desktop package")
            version = json.loads(z.read("gosanke/portable.json"))["version"]
            if not re.fullmatch(r"\d+\.\d+\.\d+", version):
                raise ValueError("Invalid installer version")
            z.extractall(tmp)
        license_text = (tmp / "gosanke/LICENSE").read_text(encoding="ascii")
        rtf = r"{\rtf1\ansi\deff0 {\fonttbl{\f0 Segoe UI;}}\f0\fs20 " + license_text.replace("\n", "\\par\n") + "}"
        (tmp / "license.rtf").write_text(rtf, encoding="ascii")
        (tmp / "setup.wxs").write_bytes(author(files, version))
        name = "gosanke-setup-x64.msi"
        subprocess.run([tmp / "tools/candle.exe", "-nologo", "-arch", "x64", "setup.wxs"], cwd=tmp, check=True)
        subprocess.run([tmp / "tools/light.exe", "-nologo", "-ext", "WixUIExtension", "-cultures:zh-cn",
                        "-sval", "-spdb", "-out", name, "setup.wixobj"], cwd=tmp, check=True)
        result = (tmp / name).read_bytes()
    (out / name).write_bytes(result)
    digests[name] = hashlib.sha256(result).hexdigest()
    checks.write_text("".join(f"{digest}  {n}\n" for n, digest in digests.items()), encoding="ascii", newline="\n")
    print(digests[name], name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--wix-sdk", type=Path, help="Path to wix.3.14.1.nupkg")
    args = parser.parse_args()
    build(args.output_dir, args.wix_sdk)
