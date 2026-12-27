param([switch]$SkipScan)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\runtime-env.ps1"
$base = $env:HUE_HOME
$py = "$base\runtime\Scripts\python.exe"
New-Item -ItemType Directory -Force $env:TEMP,"$base\edits","$base\videos" | Out-Null
if (!(Test-Path $py)) {
    uv venv "$base\runtime" --python 3.13
    if ($LASTEXITCODE) { throw '创建虚拟环境失败' }
}
uv pip install --python $py -r "$PSScriptRoot\requirements.txt"
if ($LASTEXITCODE) { throw '安装本机依赖失败' }
if (!$SkipScan -and !(Test-Path "$base\mapping.json")) {
    if (!(Test-Path (Join-Path $env:COMFY_ROOT 'main.py'))) {
        Write-Warning 'ComfyUI is not configured. Set COMFY_ROOT and rerun install.ps1, or use -SkipScan for the standalone comic editor.'
        return
    }
    & $py -B "$PSScriptRoot\bridge.py"
    if ($LASTEXITCODE) { throw '工作流扫描失败' }
}
