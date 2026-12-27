$ErrorActionPreference='Stop'
. "$PSScriptRoot\runtime-env.ps1"
$base = Join-Path $HOME '.agents\skills'
$target = Join-Path $base 'hueloom'
$upload = Join-Path $base 'douyin-upload'
if (Test-Path $target) { throw '已存在 hueloom，请核对既有安装后更新' }
New-Item -ItemType Directory -Force $base | Out-Null
Copy-Item -LiteralPath "$PSScriptRoot\skill\hueloom" -Destination $target -Recurse
$external = Join-Path $env:HUE_SAU 'skills\douyin-upload'
if (!(Test-Path $upload) -and (Test-Path $external)) {
    Copy-Item -LiteralPath $external -Destination $upload -Recurse
} elseif (!(Test-Path $upload)) {
    Write-Warning 'Optional douyin-upload Skill is not installed; HueLoom Skill can still be used.'
}
Write-Output "HueLoom Skill installed to $target"
