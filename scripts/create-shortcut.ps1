# 在桌面创建 FirmScope 快捷方式（只创建，不运行）。用法：powershell -File scripts\create-shortcut.ps1
$root = Split-Path $PSScriptRoot -Parent
$desktop = [Environment]::GetFolderPath("Desktop")
$lnk = Join-Path $desktop "FirmScope.lnk"
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath = "powershell.exe"
$s.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $root 'start.ps1')`""
$s.WorkingDirectory = $root
$s.Description = "FirmScope 财报研究"
# 图标 = 网页左上角标识（scripts\make-icons.ps1 生成）
$ico = Join-Path $root "frontend\public\favicon.ico"
if (Test-Path $ico) { $s.IconLocation = "$ico,0" }
$s.Save()
Write-Host "已创建：$lnk"
