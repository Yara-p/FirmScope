# FirmScope 安装（Windows）：检查 Python / Claude Code → 建 backend\.venv 并装依赖 → 生成 backend\.env
# → 建数据库 → 导入行业基准 → 创建桌面快捷方式。可以重复运行（已完成的步骤会跳过）。
# 用法：双击「安装 FirmScope.bat」，或 powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Ok($t) { Write-Host "   $t" -ForegroundColor Green }
function Warn($t) { Write-Host "   $t" -ForegroundColor Yellow }
function Ask($q, $default = "Y") {
    $a = Read-Host "$q [$(if ($default -eq 'Y') { 'Y/n' } else { 'y/N' })]"
    if (-not $a) { $a = $default }
    return $a -match '^[Yy]'
}
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    $local = Join-Path $HOME ".local\bin"
    if ((Test-Path $local) -and ($env:Path -notlike "*$local*")) { $env:Path = "$local;$env:Path" }
}

# 从网上下载的压缩包里的文件带「来自互联网」标记，解除后 PowerShell 才允许运行本目录的脚本
Get-ChildItem $root -Recurse -File -Include *.ps1, *.bat -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue

Write-Host "FirmScope 安装" -ForegroundColor Cyan
Write-Host "所有数据只保存在这台电脑上；AI 功能使用你自己的 Claude 订阅（或你自己的 API key）。"

# ---------------------------------------------------------------- 1. Python 3.11+
Step "1/6 检查 Python 3.11 或更新版本"
function Find-Python {
    $ErrorActionPreference = "Continue"   # py -3.x 不存在时会写 stderr，不能当成致命错误
    foreach ($v in "3.13", "3.12", "3.11") {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            $exe = & py "-$v" -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
        }
    }
    foreach ($name in "python", "python3") {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notlike "*WindowsApps*") {
            $ok = & $cmd.Source -c "import sys; print(int(sys.version_info >= (3, 11)))" 2>$null
            if ($ok -eq "1") { return $cmd.Source }
        }
    }
    return $null
}
$python = Find-Python
if (-not $python) {
    Warn "没有找到 Python 3.11+。"
    if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Ask "用 winget 安装 Python 3.12？")) {
        winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
        Refresh-Path
        $python = Find-Python
    }
    if (-not $python) {
        Warn "请从 https://www.python.org/downloads/ 安装 Python 3.12（安装时勾选 Add python.exe to PATH），然后重新运行本安装。"
        Read-Host "按回车退出"; exit 1
    }
}
Ok "Python：$python"

# ---------------------------------------------------------------- 2. Claude Code（AI 功能用，可稍后再装）
Step "2/6 检查 Claude Code（AI 功能需要）"
Refresh-Path
$claude = Get-Command claude -ErrorAction SilentlyContinue
if ($claude) {
    Ok "已安装：$($claude.Source)"
} else {
    Warn "没有找到 Claude Code。解读、总结、聊天需要它；SEC 数据、指标、红旗不需要。"
    if (Ask "现在用官方安装命令安装 Claude Code？（irm https://claude.ai/install.ps1 | iex）") {
        Invoke-RestMethod https://claude.ai/install.ps1 | Invoke-Expression
        Refresh-Path
        $claude = Get-Command claude -ErrorAction SilentlyContinue
    }
    if ($claude) { Ok "已安装：$($claude.Source)" } else { Warn "跳过。以后可以在 FirmScope 页面的「AI 未开启」里按步骤安装。" }
}
if ($claude) {
    Write-Host "   登录：安装完成后，在新开的 PowerShell 里运行 claude，按提示用你自己的 Claude 订阅登录。"
}

# ---------------------------------------------------------------- 3. 虚拟环境和依赖
Step "3/6 安装后端依赖（第一次需要几分钟）"
$venvPy = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    & $python -m venv (Join-Path $backend ".venv")
    if ($LASTEXITCODE) { throw "创建虚拟环境失败" }
}
& $venvPy -m pip install --disable-pip-version-check -q --upgrade pip
& $venvPy -m pip install --disable-pip-version-check -q -r (Join-Path $backend "requirements.txt")
if ($LASTEXITCODE) { throw "安装依赖失败（检查网络后重新运行）" }
Ok "依赖已安装"

# ---------------------------------------------------------------- 4. backend\.env
Step "4/6 配置 backend\.env"
$envFile = Join-Path $backend ".env"
if (Test-Path $envFile) {
    Ok "已存在，保留不改（要修改请用记事本打开 backend\.env）"
} else {
    Write-Host "   SEC 要求每个请求带上你的名字和邮箱（只发给 SEC，用来联系滥用者）。"
    do { $name = (Read-Host "   你的名字（英文或拼音）").Trim() } while (-not $name)
    do { $email = (Read-Host "   你的邮箱").Trim() } while ($email -notmatch '^[^@\s]+@[^@\s]+\.[^@\s]+$')
    Write-Host "   Alpha Vantage 免费 key 用于股价和估值（申请：https://www.alphavantage.co/support/#api-key ）。"
    $av = (Read-Host "   Alpha Vantage key（没有就直接回车，以后再填）").Trim()
    $text = Get-Content (Join-Path $backend ".env.example") -Raw -Encoding UTF8
    $text = $text -replace '(?m)^SEC_USER_AGENT=.*$', "SEC_USER_AGENT=$name $email"
    $text = $text -replace '(?m)^ALPHAVANTAGE_API_KEY=.*$', "ALPHAVANTAGE_API_KEY=$av"
    [IO.File]::WriteAllText($envFile, $text, (New-Object Text.UTF8Encoding($false)))
    Ok "已生成 backend\.env（其他可选项见文件里的说明）"
}

# ---------------------------------------------------------------- 5. 数据库 + 前端
Step "5/6 建数据库、准备网页"
Push-Location $backend
try {
    & $venvPy -m alembic upgrade head
    if ($LASTEXITCODE) { throw "数据库初始化失败" }
} finally { Pop-Location }
Ok "数据库：backend\data\firmscope.db"
if (Test-Path (Join-Path $frontend "dist\index.html")) {
    Ok "网页已预先构建"
} else {
    # 从源码安装时才需要 Node
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        $nodeDir = Join-Path $env:ProgramFiles "nodejs"
        if (Test-Path $nodeDir) { $env:Path = "$nodeDir;$env:Path" }
    }
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "缺少 frontend\dist，且没有 Node.js（https://nodejs.org）无法构建网页" }
    Push-Location $frontend
    try {
        npm install; if ($LASTEXITCODE) { throw "npm install 失败" }
        npm run build; if ($LASTEXITCODE) { throw "npm run build 失败" }
    } finally { Pop-Location }
    Ok "网页已构建"
}

# ---------------------------------------------------------------- 6. 行业基准 + 快捷方式
Step "6/6 下载行业基准数据、创建桌面快捷方式"
Push-Location $backend
try { & $venvPy -m app.pipeline.setup_data } finally { Pop-Location }
if ($LASTEXITCODE) { Warn "行业基准没有全部导入（不影响其他功能，以后重新运行安装即可）" }
& (Join-Path $root "scripts\create-shortcut.ps1")

Write-Host ""
Write-Host "安装完成。以后双击桌面上的 FirmScope 图标启动（启动窗口不要关，关掉即退出）。" -ForegroundColor Green
if (Ask "现在启动 FirmScope？") { & (Join-Path $root "start.ps1") }
