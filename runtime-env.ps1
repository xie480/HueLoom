# Configurable user-local paths. Existing author-style installations retain their paths.
# Set HUE_HOME, HUE_WORKS, HUE_SCRATCH, HUE_SAU and COMFY_ROOT before invocation to override them.
if (!$env:HUE_HOME) {
    $env:HUE_HOME = if (Test-Path 'D:\AIStudio\HueLoom') { 'D:\AIStudio\HueLoom' } else { Join-Path $env:LOCALAPPDATA 'HueLoom' }
}
if (!$env:HUE_WORKS) {
    $env:HUE_WORKS = if (Test-Path 'D:\AIStudio\Works') { 'D:\AIStudio\Works' } else { Join-Path $env:HUE_HOME 'works' }
}
if (!$env:HUE_SCRATCH) {
    $env:HUE_SCRATCH = if (Test-Path 'D:\Codex\HueLoom') { 'D:\Codex\HueLoom' } else { Join-Path $env:HUE_HOME 'scratch' }
}
if (!$env:HUE_SAU) { $env:HUE_SAU = Join-Path $env:HUE_SCRATCH 'social-auto-upload' }
if (!$env:COMFY_ROOT) {
    $env:COMFY_ROOT = if (Test-Path 'E:\AI\ComfyUI_windows_portable\ComfyUI') { 'E:\AI\ComfyUI_windows_portable\ComfyUI' } else { Join-Path $env:HUE_HOME 'ComfyUI' }
}
$env:TEMP = $env:TMP = Join-Path $env:HUE_SCRATCH 'temp'
$env:UV_CACHE_DIR = Join-Path $env:HUE_SCRATCH 'cache'
$env:PYTHONUTF8 = '1'
