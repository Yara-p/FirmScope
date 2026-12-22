# 用新标识（与 frontend/src/components/Logo.tsx 同一图形）生成 PWA 图标、apple-touch-icon、favicon.ico。
# 用法（仓库根）：powershell -File scripts\make-icons.ps1
# 只依赖 Windows 自带的 System.Drawing；输出到 frontend/public。
Add-Type -AssemblyName System.Drawing
$root = Split-Path $PSScriptRoot -Parent
$out = Join-Path $root "frontend\public"

function C([string]$hex, [int]$a = 255) {
    $h = $hex.TrimStart('#')
    [System.Drawing.Color]::FromArgb($a, [Convert]::ToInt32($h.Substring(0, 2), 16), [Convert]::ToInt32($h.Substring(2, 2), 16), [Convert]::ToInt32($h.Substring(4, 2), 16))
}

function RoundRect([float]$x, [float]$y, [float]$w, [float]$h, [float]$r) {
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = $r * 2
    $p.AddArc($x, $y, $d, $d, 180, 90)
    $p.AddArc($x + $w - $d, $y, $d, $d, 270, 90)
    $p.AddArc($x + $w - $d, $y + $h - $d, $d, $d, 0, 90)
    $p.AddArc($x, $y + $h - $d, $d, $d, 90, 90)
    $p.CloseFigure()
    $p
}

# 斜向三段渐变：#6366f1 → #3b82f6 → #22d3ee（对应 SVG 的 linearGradient g）
function BrandBrush([float]$x0, [float]$y0, [float]$x1, [float]$y1) {
    $b = New-Object System.Drawing.Drawing2D.LinearGradientBrush((New-Object System.Drawing.PointF($x0, $y0)), (New-Object System.Drawing.PointF($x1, $y1)), (C '#6366f1'), (C '#22d3ee'))
    $blend = New-Object System.Drawing.Drawing2D.ColorBlend(3)
    $blend.Colors = @((C '#6366f1'), (C '#3b82f6'), (C '#22d3ee'))
    $blend.Positions = @([float]0, [float]0.5, [float]1)
    $b.InterpolationColors = $blend
    $b
}

# full：整块方形底（apple-touch / maskable，由系统裁圆角）；inner：图形占比（maskable 安全区用 0.8）
function Draw-Logo([int]$size, [string]$path, [switch]$full, [float]$inner = 1.0) {
    $bmp = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = 'AntiAlias'
    $g.PixelOffsetMode = 'HighQuality'
    $g.Clear([System.Drawing.Color]::Transparent)
    $s = $size / 32.0
    $bg = C '#0b1020'
    if ($full) {
        $g.FillRectangle((New-Object System.Drawing.SolidBrush($bg)), 0, 0, $size, $size)
    }
    # 以中心缩放，把 32 单位坐标映射到像素
    $k = $s * $inner
    $off = ($size - 32 * $k) / 2
    $g.TranslateTransform($off, $off)
    $g.ScaleTransform($k, $k)

    if (-not $full) {
        $rr = RoundRect 1.5 1.5 29 29 9
        $g.FillPath((New-Object System.Drawing.SolidBrush($bg)), $rr)
        $pen = New-Object System.Drawing.Pen((BrandBrush 0 0 32 32), 1.5)
        $g.DrawPath($pen, $rr)
    }
    # 镜头外圈 + 内圈
    $g.DrawEllipse((New-Object System.Drawing.Pen((BrandBrush 6.5 6.5 25.5 25.5), 1.6)), 6.5, 6.5, 19, 19)
    $g.DrawEllipse((New-Object System.Drawing.Pen((C '#22d3ee' 90), 1.0)), 11, 11, 10, 10)
    # 雷达扫描扇形（静态）：-45° 到 0°，向外渐亮
    $sweep = New-Object System.Drawing.Drawing2D.LinearGradientBrush((New-Object System.Drawing.PointF(16, 16)), (New-Object System.Drawing.PointF(25.6, 16)), (C '#22d3ee' 0), (C '#22d3ee' 140))
    $g.FillPie($sweep, 6.5, 6.5, 19, 19, -45, 45)
    # 上行折线 + 终点亮点
    $line = New-Object System.Drawing.Pen([System.Drawing.Color]::White, 1.8)
    $line.StartCap = 'Round'; $line.EndCap = 'Round'; $line.LineJoin = 'Round'
    $pts = [System.Drawing.PointF[]]@(
        (New-Object System.Drawing.PointF(10.5, 19.5)),
        (New-Object System.Drawing.PointF(14, 16)),
        (New-Object System.Drawing.PointF(16.5, 18)),
        (New-Object System.Drawing.PointF(21.5, 12.5)))
    $g.DrawLines($line, $pts)
    $g.FillEllipse((New-Object System.Drawing.SolidBrush((C '#22d3ee'))), 19.9, 10.9, 3.2, 3.2)

    $g.Dispose()
    if ($path) { $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png) }
    $bmp
}

function PngBytes($bmp) {
    $ms = New-Object System.IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    , $ms.ToArray()   # 逗号：防止字节数组被管道拆开
}

Draw-Logo 192 (Join-Path $out "icon-192.png") | Out-Null
Draw-Logo 512 (Join-Path $out "icon-512.png") | Out-Null
Draw-Logo 512 (Join-Path $out "icon-maskable-512.png") -full -inner 0.8 | Out-Null
Draw-Logo 180 (Join-Path $out "apple-touch-icon.png") -full -inner 0.9 | Out-Null

# favicon.ico：16/32/48/256 四种尺寸，PNG 内嵌（Windows Vista+ 支持）；也用作桌面快捷方式图标
$sizes = 16, 32, 48, 256
$images = New-Object System.Collections.ArrayList
foreach ($n in $sizes) { [void]$images.Add([byte[]](PngBytes (Draw-Logo $n ""))) }
$fs = [System.IO.File]::Create((Join-Path $out "favicon.ico"))
$bw = New-Object System.IO.BinaryWriter($fs)
$bw.Write([uint16]0); $bw.Write([uint16]1); $bw.Write([uint16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $n = $sizes[$i]
    $dim = if ($n -ge 256) { 0 } else { $n }
    $bw.Write([byte]$dim); $bw.Write([byte]$dim); $bw.Write([byte]0); $bw.Write([byte]0)
    $bw.Write([uint16]1); $bw.Write([uint16]32)
    $bw.Write([uint32]$images[$i].Length); $bw.Write([uint32]$offset)
    $offset += $images[$i].Length
}
foreach ($img in $images) { $bw.Write($img) }
$bw.Close()
Write-Host "已生成图标：$out"
