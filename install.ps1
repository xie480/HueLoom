$ErrorActionPreference = 'Stop'
$base = 'D:\AIStudio\HueLoom'
$env:TEMP = $env:TMP = 'D:\Codex\HueLoom\temp'
$env:UV_CACHE_DIR = 'D:\Codex\HueLoom\cache'
$env:PYTHONUTF8 = '1'
$py = "$base\runtime\Scripts\python.exe"
New-Item -ItemType Directory -Force $env:TEMP,"$base\edits","$base\videos" | Out-Null
if (!(Test-Path $py)) {
    uv venv "$base\runtime" --python 3.13
    if ($LASTEXITCODE) { throw '创建虚拟环境失败' }
}
uv pip install --python $py -r "$PSScriptRoot\requirements.txt"
if ($LASTEXITCODE) { throw '安装本机依赖失败' }
if (!(Test-Path "$base\mapping.json")) {
    & $py -B "$PSScriptRoot\bridge.py"
    if ($LASTEXITCODE) { throw '工作流扫描失败' }
}
