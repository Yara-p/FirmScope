#!/bin/bash
# 在 Mac 上把 make_release.py 生成的 FirmScope-mac-<日期>.zip 转成 dmg（不签名、不公证）。
# 用法：bash scripts/make-mac-dmg.sh ~/Downloads/FirmScope-mac-20261215.zip
# 朋友第一次打开 dmg 里的 install.command 会被系统拦下：系统设置 → 隐私与安全性 → 仍要打开（见 docs/朋友安装说明.md）。
set -euo pipefail
ZIP="${1:?用法：bash make-mac-dmg.sh <FirmScope-mac-日期.zip>}"
[[ "$(uname)" == "Darwin" ]] || { echo "只能在 Mac 上运行（需要 hdiutil）"; exit 1; }
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
ditto -x -k "$ZIP" "$WORK"
chmod +x "$WORK"/FirmScope/*.command
OUTDMG="$(dirname "$ZIP")/$(basename "$ZIP" .zip).dmg"
hdiutil create -volname "FirmScope" -srcfolder "$WORK/FirmScope" -ov -format UDZO "$OUTDMG"
echo "已生成：$OUTDMG"
