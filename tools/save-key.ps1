# 保存力工 API 密钥：用 Windows DPAPI 加密，只有这台电脑上的当前用户能解开。
# 由用户在终端运行并粘贴密钥；调度器与模型不会打印密钥。
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File tools\save-key.ps1 -Name <名称>
# 然后在 config.local.json 的力工配置里写 "api_key_dpapi": "~/.gosanke/keys/<名称>.xml"
param([Parameter(Mandatory)][string]$Name)
$ErrorActionPreference = 'Stop'
if ($Name -match '[\\/:*?"<>|]') { throw '名称里不能有路径字符' }
$dir = Join-Path $HOME '.gosanke\keys'
New-Item -ItemType Directory -Force $dir | Out-Null
$sec = Read-Host "粘贴 $Name 的 API 密钥（输入时不显示）" -AsSecureString
if ($sec.Length -eq 0) { throw '密钥为空，没有保存' }
$file = Join-Path $dir "$Name.xml"
$sec | Export-Clixml -Path $file
Write-Output "已保存：$file"
