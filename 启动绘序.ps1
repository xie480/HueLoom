param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$runtime = 'D:\AIStudio\HueLoom\runtime\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:TEMP = $env:TMP = 'D:\Codex\HueLoom\temp'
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
if (!$NoBrowser) { Start-Process $address }
Write-Output $address
