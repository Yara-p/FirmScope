#!/bin/bash
# FirmScope 启动（Mac）：单进程 uvicorn（后端 + 已构建的网页），就绪后打开浏览器。关掉这个终端窗口即退出。
# 仅本机或私有网络（Tailscale）使用，不对公网开放。首次使用先双击 install.command。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
PORT=8000
VPY="$ROOT/backend/.venv/bin/python"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"   # 让后端找到 claude

if [[ ! -x "$VPY" ]]; then echo "还没有安装：请先双击 install.command"; read -r -p "按回车退出" _; exit 1; fi
if [[ ! -f "$ROOT/frontend/dist/index.html" ]]; then echo "缺少 frontend/dist：请重新运行安装"; read -r -p "按回车退出" _; exit 1; fi

if lsof -nP -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1; then
  echo "端口 $PORT 已在使用（多半已在运行），直接打开浏览器。"
  open "http://localhost:$PORT"; exit 0
fi

# 服务就绪后再开浏览器
( for _ in $(seq 1 60); do
    # 任何 HTTP 响应都算就绪（设了口令时 /api/health 返回 401）
    if curl -s -o /dev/null "http://127.0.0.1:$PORT/api/health"; then open "http://localhost:$PORT"; exit 0; fi
    sleep 1
  done ) &

# 运行期间空闲也不让 Mac 睡眠（手机访问需要电脑醒着；合盖仍会睡眠）；FirmScope 退出后恢复
cd "$ROOT/backend"
exec caffeinate -i "$VPY" -m uvicorn app.main:app --host 0.0.0.0 --port $PORT
