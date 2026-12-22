# FirmScope 本机一键启动：必要时构建前端 → 单进程 uvicorn（后端 + 前端）→ 打开浏览器
# 首次使用先运行 install.ps1（双击「安装 FirmScope.bat」）
# 仅本机或私有网络（Tailscale）使用，不对公网开放。
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$frontend = Join-Path $root "frontend"
$backend = Join-Path $root "backend"
$port = 8000

# Node 只在有前端源码（开发者）时用来重新构建；发给朋友的安装包自带已构建的 frontend\dist，不需要 Node
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    $nodeDir = Join-Path $env:ProgramFiles "nodejs"
    if (Test-Path $nodeDir) { $env:Path = "$nodeDir;$env:Path" }
}
$hasNode = [bool](Get-Command npm -ErrorAction SilentlyContinue)
$hasSrc = Test-Path (Join-Path $frontend "src")

# dist 缺失，或 src / index.html / public / package.json 有比 dist 更新的文件 → 重新构建（需要源码和 Node）
$index = Join-Path $frontend "dist\index.html"
$needBuild = -not (Test-Path $index)
if (-not $needBuild -and $hasSrc -and $hasNode) {
    $built = (Get-Item $index).LastWriteTime
    $newer = Get-ChildItem (Join-Path $frontend "src"), (Join-Path $frontend "public") -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTime -gt $built } | Select-Object -First 1
    $newer = $newer -or ((Get-Item (Join-Path $frontend "index.html")).LastWriteTime -gt $built) -or
        ((Get-Item (Join-Path $frontend "package.json")).LastWriteTime -gt $built)
    $needBuild = [bool]$newer
}
if ($needBuild -and -not ($hasSrc -and $hasNode)) { throw "缺少 frontend\dist：请重新解压安装包，或安装 Node.js 后再运行" }
if ($needBuild) {
    Write-Host "构建前端…"
    Push-Location $frontend
    try {
        if (-not (Test-Path "node_modules")) { npm install; if ($LASTEXITCODE) { throw "npm install 失败" } }
        npm run build
        if ($LASTEXITCODE) { throw "npm run build 失败" }
    } finally { Pop-Location }
}

$py = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "找不到 $py ：请先运行安装（双击「安装 FirmScope.bat」）" }

# 端口已被占用（多半是已在运行）→ 只打开浏览器
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "端口 $port 已在使用，直接打开浏览器。"
    Start-Process "http://localhost:$port"
    exit 0
}

# 服务就绪后再开浏览器（后台等待，不额外启动进程）
Start-Job -ScriptBlock {
    param($p)
    for ($i = 0; $i -lt 60; $i++) {
        # 任何 HTTP 响应都算就绪（设了口令时 /api/health 返回 401）
        $up = $false
        try { Invoke-WebRequest "http://127.0.0.1:$p/api/health" -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true }
        catch { if ($_.Exception.Response) { $up = $true } }
        if ($up) { Start-Process "http://localhost:$p"; return }
        Start-Sleep 1
    }
} -ArgumentList $port | Out-Null

Push-Location $backend
try { & $py -m uvicorn app.main:app --host 0.0.0.0 --port $port } finally { Pop-Location }
