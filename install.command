#!/bin/bash
# FirmScope 安装（Mac）：复制到 ~/FirmScope → 检查 Python / Claude Code → 建 backend/.venv 并装依赖
# → 生成 backend/.env → 建数据库 → 导入行业基准 → 在“应用程序”里创建 FirmScope 启动图标。可以重复运行。
# 用法：在 dmg 或解压后的文件夹里双击“install.command”（第一次会被系统拦下，见安装说明）。
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/FirmScope"

step() { printf "\n\033[36m== %s\033[0m\n" "$1"; }
ok()   { printf "   \033[32m%s\033[0m\n" "$1"; }
warn() { printf "   \033[33m%s\033[0m\n" "$1"; }
ask()  { local a; read -r -p "$1 [Y/n] " a; [[ -z "$a" || "$a" =~ ^[Yy] ]]; }

echo "FirmScope 安装"
echo "所有数据只保存在这台电脑上；AI 功能使用你自己的 Claude 订阅（或你自己的 API key）。"

# ---------------------------------------------------------------- 0. 复制到 ~/FirmScope（dmg 是只读的）
if [[ "$SRC" != "$DEST" ]]; then
  step "0/6 复制程序到 $DEST"
  mkdir -p "$DEST"
  # 更新时保留自己的数据、配置和虚拟环境
  rsync -a --delete --exclude ".venv/" --exclude "backend/data/" --exclude "backend/.env" "$SRC/" "$DEST/"
  xattr -dr com.apple.quarantine "$DEST" 2>/dev/null || true
  chmod +x "$DEST"/*.command
  ok "已复制。接下来在 $DEST 里继续安装"
  exec "$DEST/install.command"
fi
cd "$DEST"

# ---------------------------------------------------------------- 1. Python 3.11+
step "1/6 检查 Python 3.11 或更新版本"
find_python() {
  local c
  for c in python3.13 python3.12 python3.11 python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
           /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      command -v "$c"; return 0
    fi
  done
  return 1
}
if ! PY="$(find_python)"; then
  warn "没有找到 Python 3.11+。"
  if command -v brew >/dev/null 2>&1 && ask "用 Homebrew 安装 Python 3.12？"; then
    brew install python@3.12
    PY="$(find_python)" || true
  fi
  if [[ -z "${PY:-}" ]]; then
    warn "请从 https://www.python.org/downloads/macos/ 下载安装 Python 3.12，然后重新双击 install.command。"
    open "https://www.python.org/downloads/macos/" || true
    read -r -p "按回车退出" _; exit 1
  fi
fi
ok "Python：$PY"

# ---------------------------------------------------------------- 2. Claude Code
step "2/6 检查 Claude Code（AI 功能需要）"
export PATH="$HOME/.local/bin:$PATH"
if command -v claude >/dev/null 2>&1; then
  ok "已安装：$(command -v claude)"
else
  warn "没有找到 Claude Code。解读、总结、聊天需要它；SEC 数据、指标、红旗不需要。"
  if ask "现在用官方安装命令安装 Claude Code？（curl -fsSL https://claude.ai/install.sh | bash）"; then
    curl -fsSL https://claude.ai/install.sh | bash || warn "安装没有完成"
  fi
  if command -v claude >/dev/null 2>&1; then ok "已安装：$(command -v claude)"; else warn "跳过。以后可以在 FirmScope 页面的“AI 未开启”里按步骤安装。"; fi
fi
command -v claude >/dev/null 2>&1 && echo "   登录：在“终端”里运行 claude，按提示用你自己的 Claude 订阅登录。"

# ---------------------------------------------------------------- 3. 虚拟环境和依赖
step "3/6 安装后端依赖（第一次需要几分钟）"
VPY="$DEST/backend/.venv/bin/python"
[[ -x "$VPY" ]] || "$PY" -m venv "$DEST/backend/.venv"
"$VPY" -m pip install --disable-pip-version-check -q --upgrade pip
"$VPY" -m pip install --disable-pip-version-check -q -r "$DEST/backend/requirements.txt"
ok "依赖已安装"

# ---------------------------------------------------------------- 4. backend/.env
step "4/6 配置 backend/.env"
ENVF="$DEST/backend/.env"
if [[ -f "$ENVF" ]]; then
  ok "已存在，保留不改（要修改请用“文本编辑”打开 $ENVF）"
else
  echo "   SEC 要求每个请求带上你的名字和邮箱（只发给 SEC，用来联系滥用者）。"
  NAME=""; while [[ -z "$NAME" ]]; do read -r -p "   你的名字（英文或拼音）: " NAME; done
  EMAIL=""; while [[ ! "$EMAIL" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]]; do read -r -p "   你的邮箱: " EMAIL; done
  echo "   Alpha Vantage 免费 key 用于股价和估值（申请：https://www.alphavantage.co/support/#api-key ）。"
  read -r -p "   Alpha Vantage key（没有就直接回车，以后再填）: " AV
  NAME="$NAME" EMAIL="$EMAIL" AV="$AV" "$VPY" - "$DEST/backend/.env.example" "$ENVF" <<'PYEOF'
import os, re, sys
text = open(sys.argv[1], encoding="utf-8").read()
text = re.sub(r"(?m)^SEC_USER_AGENT=.*$", lambda m: f"SEC_USER_AGENT={os.environ['NAME']} {os.environ['EMAIL']}", text)
text = re.sub(r"(?m)^ALPHAVANTAGE_API_KEY=.*$", lambda m: f"ALPHAVANTAGE_API_KEY={os.environ['AV']}", text)
open(sys.argv[2], "w", encoding="utf-8").write(text)
PYEOF
  chmod 600 "$ENVF"
  ok "已生成 backend/.env（其他可选项见文件里的说明）"
fi

# ---------------------------------------------------------------- 5. 数据库
step "5/6 建数据库"
(cd "$DEST/backend" && "$VPY" -m alembic upgrade head)
ok "数据库：backend/data/firmscope.db"
[[ -f "$DEST/frontend/dist/index.html" ]] || { warn "缺少 frontend/dist（网页文件），请重新下载安装包"; exit 1; }

# ---------------------------------------------------------------- 6. 行业基准 + 启动图标
step "6/6 下载行业基准数据、创建启动图标"
(cd "$DEST/backend" && "$VPY" -m app.pipeline.setup_data) || warn "行业基准没有全部导入（不影响其他功能，以后重新运行安装即可）"
APP="$HOME/Applications/FirmScope.app"
mkdir -p "$HOME/Applications"
rm -rf "$APP"
# 本机生成的小程序：在“终端”里运行 start.command（窗口保持打开，关掉即退出）
osacompile -o "$APP" -e "tell application \"Terminal\"
  activate
  do script \"'$DEST/start.command'\"
end tell" && ok "已创建：$APP（可以拖到程序坞）" || warn "没能创建启动图标，以后双击 $DEST/start.command 启动"

echo
printf "\033[32m安装完成。以后打开“应用程序 → FirmScope”（或双击 %s/start.command）启动。\033[0m\n" "$DEST"
if ask "现在启动 FirmScope？"; then exec "$DEST/start.command"; fi
