param([switch]$NoBrowser, [switch]$NoComfy)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\runtime-env.ps1"
$runtime = Join-Path $env:HUE_HOME 'runtime\Scripts\python.exe'
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
$address = 'http://127.0.0.1:8177/'
if (!(Test-Path $runtime)) { throw '请先运行 install.ps1' }
# 避免重复启动串行任务服务。
if (!(Get-NetTCPConnection -State Listen -LocalPort 8177 -ErrorAction SilentlyContinue)) {
    $process = Start-Process -FilePath $runtime -ArgumentList '-B','server.py' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardError "$env:TEMP\service.err" -RedirectStandardOutput "$env:TEMP\service.out" -PassThru
    for ($i=0; $i -lt 60; $i++) {
        Start-Sleep -Milliseconds 500
        if ($process.HasExited) { throw "启动失败，查看 $env:TEMP\service.err" }
        if (Get-NetTCPConnection -State Listen -LocalPort 8177 -ErrorAction SilentlyContinue) { break }
    }
}
$response = Invoke-WebRequest -UseBasicParsing $address
if ($response.Content -notmatch 'HueLoom') { throw '8177 端口已被其他程序占用' }
# Only start a stopped ComfyUI. The backend adds --disable-auto-launch and never
# terminates an existing process in this automatic startup path.
if (!$NoComfy) {
    try {
        $headers = @{ 'X-HueLoom' = 'local' }
        $status = Invoke-RestMethod -Method Post -Uri "${address}api/comfy-start" -Headers $headers -ContentType 'application/json' -Body '{"confirmed":true}' -TimeoutSec 30
        Write-Output ("ComfyUI: " + $status.state)
        if ($status.detail) { Write-Output $status.detail }
    } catch {
        Write-Warning ("ComfyUI 暂未启动；绘序仍可使用，请在顶部连接状态处核对。 " + $_.Exception.Message)
    }
}
if (!$NoBrowser) { Start-Process $address }
Write-Output $address
