$ErrorActionPreference='Stop'
$base = Join-Path $HOME '.agents\skills'
$target = Join-Path $base 'hueloom'
$upload = Join-Path $base 'douyin-upload'
if (Test-Path $target) { throw '已存在 hueloom，请核对既有安装后更新' }
New-Item -ItemType Directory -Force $base | Out-Null
Copy-Item -LiteralPath "$PSScriptRoot\skill\hueloom" -Destination $target -Recurse
if (!(Test-Path $upload)) {
    Copy-Item -LiteralPath 'D:\Codex\HueLoom\social-auto-upload\skills\douyin-upload' -Destination $upload -Recurse
}
& 'D:\AIStudio\HueLoom\runtime\Scripts\python.exe' -B "$target\scripts\loom.py" progress | ConvertFrom-Json | Select-Object -ExpandProperty jobs | Select-Object id,state
