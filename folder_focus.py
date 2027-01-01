"""Open one trusted Windows directory and raise the exact Explorer window once."""
import base64
import os
import subprocess
from pathlib import Path

# The existing LoRA picker uses bounded SetWindowPos and a foreground attempt;
# Explorer is a different process, so identify its actual directory via Shell.Windows.
_SCRIPT = r"""
$target=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('TARGET_B64'))
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class HueLoomFolderFocus {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr hwnd, int command);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int w, int h, uint flags);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, IntPtr pid);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint a, uint b, bool attach);
    [DllImport("user32.dll", EntryPoint="GetWindowLongW")] static extern int GetWindowLong(IntPtr hwnd, int index);
    public static bool Raise(IntPtr hwnd) {
        if(!IsWindow(hwnd)) return false;
        if(IsIconic(hwnd)) ShowWindowAsync(hwnd, 9);
        bool originallyTopmost=(GetWindowLong(hwnd,-20)&8)!=0;
        uint own=GetCurrentThreadId(), foreground=GetWindowThreadProcessId(GetForegroundWindow(),IntPtr.Zero);
        bool attached=foreground!=0&&foreground!=own&&AttachThreadInput(own,foreground,true);
        try {
            // A bounded promotion puts the exact Explorer window over the browser;
            // remove only the temporary topmost flag before returning.
            SetWindowPos(hwnd,new IntPtr(-1),0,0,0,0,0x0001|0x0002|0x0040);
            SetForegroundWindow(hwnd);
        } finally {
            if(!originallyTopmost) SetWindowPos(hwnd,new IntPtr(-2),0,0,0,0,0x0001|0x0002|0x0010);
            if(attached) AttachThreadInput(own,foreground,false);
        }
        return GetForegroundWindow()==hwnd;
    }
}
"@ -ErrorAction Stop
$shell=New-Object -ComObject Shell.Application
function Find-Target {
    foreach($w in $shell.Windows()){
        try{
            if([IO.Path]::GetFileName($w.FullName) -ine 'explorer.exe'){continue}
            $path=$w.Document.Folder.Self.Path
            if([string]::Equals($path,$target,[StringComparison]::OrdinalIgnoreCase)){
                return [IntPtr][long]$w.HWND
            }
        }catch{}
    }
    return [IntPtr]::Zero
}
$hwnd=Find-Target
if($hwnd -eq [IntPtr]::Zero){$shell.Explore($target)}
$timer=[Diagnostics.Stopwatch]::StartNew()
do {
    $hwnd=Find-Target
    if($hwnd -ne [IntPtr]::Zero -and [HueLoomFolderFocus]::Raise($hwnd)){
        # Let Explorer finish its initial show before confirming focus.
        Start-Sleep -Milliseconds 180
        if([HueLoomFolderFocus]::GetForegroundWindow() -eq $hwnd){
            [Console]::WriteLine("focused:" + $hwnd.ToInt64())
            exit 0
        }
    }
    Start-Sleep -Milliseconds 100
}while($timer.ElapsedMilliseconds -lt 5000)
exit 2
"""


def open_folder(path):
    """Resolve an already caller-validated directory; fail honestly if focus is denied."""
    folder=Path(path).resolve(strict=True)
    if not folder.is_dir():
        raise OSError("目录不存在")
    if os.name!="nt":
        raise OSError("仅支持 Windows 资源管理器")
    shell=Path(os.environ.get("SystemRoot",r"C:\\Windows"))/"System32/WindowsPowerShell/v1.0/powershell.exe"
    target=base64.b64encode(str(folder).encode("utf8")).decode("ascii")
    script=base64.b64encode(_SCRIPT.replace("TARGET_B64",target).encode("utf-16-le")).decode("ascii")
    try:
        result=subprocess.run([str(shell),"-NoProfile","-STA","-NonInteractive","-EncodedCommand",script],
                              capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise OSError("无法打开指定资源管理器目录") from exc
    if result.returncode or not result.stdout.strip().startswith(b"focused:"):
        raise OSError("资源管理器目录未能确认置于前台")
    try:
        return int(result.stdout.strip().split(b":",1)[1])
    except ValueError as exc:
        raise OSError("资源管理器未返回有效窗口") from exc
