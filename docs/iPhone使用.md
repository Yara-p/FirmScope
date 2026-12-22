# 在 iPhone 上使用 FirmScope

手机只是一个窗口。数据和 AI 对话都在你的电脑上运行，AI 用的是电脑上已登录的 Claude Code，也就是你自己的订阅额度。整个过程零费用，手机上不保存任何密钥。

访问走 Tailscale 私人网络里的 HTTPS（`tailscale serve`）：只有登录你 Tailscale 账号的设备才能打开，**不是**对公网开放的 Funnel。

## 一、电脑上（只做一次）

1. **装好 Tailscale 并登录**（电脑应该已经装过，见 `docs/本机部署.md`）。
2. **在 Tailscale 网页后台打开两个开关**：打开 https://login.tailscale.com/admin/dns
   - MagicDNS：选 Enable（已开就跳过）。
   - HTTPS Certificates：选 Enable HTTPS。
   - 注意：开 HTTPS 后，电脑名和网络名会出现在公开的证书记录里。别人只能看到这个名字，连不进来。如果电脑名含真实姓名，先去 Machines 页面改成普通名字，比如 `firmscope-pc`。
3. **启动 FirmScope**：双击桌面快捷方式，或在仓库根目录运行 `.\start.ps1`。
4. **开启私网 HTTPS**（普通 PowerShell 即可，设一次，重启电脑后自动恢复）：
   ```powershell
   & "C:\Program Files\Tailscale\tailscale.exe" serve --bg 8000
   ```
   命令会打印一个网址，形如 `https://电脑名.xxxx.ts.net`，记下来。第一次运行时如果提示要在网页上同意，按提示点一下就行。
   - 查看状态：`& "C:\Program Files\Tailscale\tailscale.exe" serve status`
   - 关闭：`& "C:\Program Files\Tailscale\tailscale.exe" serve reset`
5. **不让电脑睡眠**（插电时）：
   ```powershell
   powercfg /change standby-timeout-ac 0
   ```
6. （可选）**登录 Windows 后自动启动 FirmScope**：Win+R 输入 `shell:startup` 回车，把桌面上的 FirmScope 快捷方式复制进打开的文件夹。之后每次登录都会自动启动，不需要管理员权限。

## 二、iPhone 上

1. App Store 安装 **Tailscale**，用和电脑**同一个账号**登录，按提示允许添加 VPN 配置，然后把开关打开（Connected）。
2. 用 **Safari** 打开第一部分第 4 步记下的 `https://电脑名.xxxx.ts.net`。设了口令的话先输入口令。
3. 点底部的 **分享按钮**（方框加向上箭头）→ **添加到主屏幕**。确认“作为 Web App 打开”是开着的 → **添加**。
4. 之后从主屏幕的 FirmScope 图标打开：全屏，没有地址栏，用起来像 App。

## 三、日常使用

- **划词提问**：长按页面上的文字选中，选区下方会出现「解释 / 引用」，点一下就带进 AI 对话。系统的“拷贝”菜单照常在上方。
- **AI 对话**：右下角圆形按钮，手机上全屏显示。键盘上的换行键用于换行，点「发送」发出。
- **目录**：左下角按钮显示当前板块，点开可以跳转。
- **表格**：左右滑动看更多年份或公司，指标名那一列固定不动。
- **打不开时**：会显示“连不上电脑”。检查三件事：电脑开机且没睡眠、FirmScope 在运行、手机 Tailscale 开着，然后点「重试」。

## 四、注意

- 电脑关机、睡眠或 FirmScope 没运行，手机就用不了。
- 手机上的 AI 对话消耗的是电脑上 Claude 订阅的额度，和在电脑上用一样。
- 不要运行 `tailscale funnel`，那会对公网开放。如果确实要开放，按 `docs/本机部署.md` 先设口令。
- 不想用 HTTPS 了：运行上面的 `serve reset`。手机仍可以用 `http://电脑名:8000` 打开（需要 `docs/本机部署.md` 里的防火墙规则），但连不上时没有提示页。
