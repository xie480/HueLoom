"""Native Windows LoRA file import: select, confirm, then move without overwrite."""
import base64
import ctypes
import json
import os
import secrets
import stat
import subprocess
import threading
import time
from pathlib import Path

EXTENSIONS = {".safetensors", ".sft"}
MAX_FILES = 20
PLAN_SECONDS = 300
_LOCK = threading.Lock()
_PENDING = None

# The native dialog returns absolute paths; browser File objects cannot.
_PICKER = r'''
Add-Type -AssemblyName System.Windows.Forms
# A transparent topmost owner does not make the shell's actual common dialog
# topmost. The shell can also reorder it after the first promotion. Stabilize
# only this STA thread's picker during its bounded initial show period.
Add-Type -ReferencedAssemblies System.Windows.Forms,System.Drawing -TypeDefinition @"
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

public static class HueLoomPickerForeground {
    private delegate bool EnumWindowProc(IntPtr hwnd, IntPtr data);
    [DllImport("kernel32.dll")] private static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] private static extern bool EnumThreadWindows(uint threadId, EnumWindowProc callback, IntPtr data);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool IsWindow(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumWindowProc callback, IntPtr data);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll", EntryPoint = "GetWindowLongW")] private static extern int GetWindowLong(IntPtr hwnd, int index);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr hwnd, StringBuilder name, int count);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int count);
    [DllImport("user32.dll")] private static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr hwnd);
    private static readonly IntPtr HwndTopmost = new IntPtr(-1);
    private const uint SwpNoSize = 0x0001, SwpNoMove = 0x0002, SwpNoActivate = 0x0010, SwpShowWindow = 0x0040;
    private const int GwlExStyle = -20, WsExTopmost = 0x00000008;
    private const int StabilizeMilliseconds = 1500;

    private static bool AboveReference(IntPtr hwnd, IntPtr reference) {
        if (reference == IntPtr.Zero || reference == hwnd || !IsWindow(reference) || !IsWindowVisible(reference)) return true;
        bool found = false;
        EnumWindows((window, data) => {
            if (window == hwnd) { found = true; return false; }
            return window != reference;
        }, IntPtr.Zero);
        return found;
    }

    public static DialogResult Show(OpenFileDialog dialog, IWin32Window owner, IntPtr reference) {
        uint threadId = GetCurrentThreadId();
        var visibleFor = new Stopwatch();
        bool promoted = false;
        bool activationAttempted = false;
        using (var timer = new Timer { Interval = 75 }) {
            timer.Tick += (sender, args) => {
                EnumThreadWindows(threadId, (hwnd, data) => {
                    if (!IsWindowVisible(hwnd)) return true;
                    var kind = new StringBuilder(64);
                    var title = new StringBuilder(256);
                    GetClassName(hwnd, kind, kind.Capacity);
                    GetWindowText(hwnd, title, title.Capacity);
                    if (kind.ToString() != "#32770" || title.ToString() != dialog.Title) return true;
                    if (!visibleFor.IsRunning) visibleFor.Start();

                    // Raising a background window and activating it are distinct:
                    // foreground restrictions must not prevent a real Z-order change.
                    // The shell may reorder the window during ShowDialog initialization.
                    if (!promoted || (GetWindowLong(hwnd, GwlExStyle) & WsExTopmost) == 0 || !AboveReference(hwnd, reference)) {
                        promoted = SetWindowPos(hwnd, HwndTopmost, 0, 0, 0, 0, SwpNoMove | SwpNoSize | SwpShowWindow | SwpNoActivate);
                    }
                    if (promoted && !activationAttempted) {
                        activationAttempted = true;
                        IntPtr foreground = GetForegroundWindow();
                        if (foreground == reference || foreground == owner.Handle || foreground == hwnd) SetForegroundWindow(hwnd);
                    }
                    // Only correct initial placement; don't fight later intentional focus changes.
                    if (visibleFor.ElapsedMilliseconds >= StabilizeMilliseconds) timer.Stop();
                    return false;
                }, IntPtr.Zero);
            };
            timer.Start();
            try { return dialog.ShowDialog(owner); }
            finally { timer.Stop(); }
        }
    }
}
"@ -ErrorAction Stop
$dialog = New-Object System.Windows.Forms.OpenFileDialog
$dialog.Title = "HueLoom - Select LoRA files"
$dialog.Filter = "LoRA (safetensors)|*.safetensors;*.sft"
$dialog.Multiselect = $true
$dialog.CheckFileExists = $true
$dialog.CheckPathExists = $true
$dialog.RestoreDirectory = $true
$reference = [HueLoomPickerForeground]::GetForegroundWindow()
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.Opacity = 0
try {
    $owner.Show()
    $owner.Activate()
    $files = @()
    if ([HueLoomPickerForeground]::Show($dialog, $owner, $reference) -eq [System.Windows.Forms.DialogResult]::OK) {
        $files = @($dialog.FileNames)
    }
    $json = ConvertTo-Json -InputObject $files -Compress
    [Console]::WriteLine([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($json)))
} finally {
    $dialog.Dispose()
    $owner.Dispose()
}
'''


def native_pick(*, images=False):
    if os.name != "nt":
        raise ValueError("仅 Windows 本机支持原生文件选择器")
    # Explicit system PowerShell, not a program from the current directory/PATH.
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = _PICKER if not images else _PICKER.replace("HueLoom - Select LoRA files", "HueLoom - Select artwork images").replace("LoRA (safetensors)|*.safetensors;*.sft", "Images (PNG, JPG, WebP)|*.png;*.jpg;*.jpeg;*.webp")
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        [str(shell), "-NoProfile", "-STA", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, timeout=600, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode:
        raise ValueError("无法打开 Windows 文件选择器")
    try:
        files = json.loads(base64.b64decode(result.stdout.strip(), validate=True))
    except (ValueError, TypeError):
        raise ValueError("文件选择器未返回有效结果") from None
    if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
        raise ValueError("文件选择器结果异常")
    return files


def _reparse(info):
    return bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024))


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _destination(root):
    base = Path(root) / "models" / "loras"
    if not base.is_dir() or _reparse(base.lstat()) or base.is_symlink():
        raise ValueError("ComfyUI 的 LoRA 目录不存在或为链接")
    target = base.resolve(strict=True)
    if target != base.absolute():
        raise ValueError("LoRA 目录包含重定向路径")
    return target


def _source(raw, target):
    path = Path(raw)
    if not path.is_absolute() or path.suffix.lower() not in EXTENSIONS:
        raise ValueError("仅支持 safetensors / sft 本机模型文件")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or _reparse(info) or path.is_symlink() or not info.st_size:
        raise ValueError("不允许移动空文件、目录或链接")
    actual = path.resolve(strict=True)
    if actual.is_relative_to(target.parent):
        raise ValueError("该文件已位于 ComfyUI 模型库，请直接刷新选择")
    dest = target / actual.name
    if os.path.lexists(dest):
        raise ValueError(f"目标已有同名文件：{dest.name}")
    return actual, dest, _identity(info)


def _plan(root, paths):
    target = _destination(root)
    if not 0 < len(paths) <= MAX_FILES:
        raise ValueError(f"每次最多选择 {MAX_FILES} 个 LoRA 文件")
    entries = [_source(p, target) for p in paths]
    if len({os.path.normcase(str(d)) for _, d, _ in entries}) != len(entries):
        raise ValueError("选择的文件存在同名冲突")
    token = secrets.token_urlsafe(32)
    return token, time.monotonic() + PLAN_SECONDS, target, entries


def prepare(root):
    global _PENDING
    if not _LOCK.acquire(blocking=False):
        raise ValueError("已有文件导入操作，请先完成或关闭")
    try:
        _PENDING = None
        files = native_pick()
        if not files:
            return {"cancelled": True}
        _PENDING = _plan(root, files)
        token, _, target, entries = _PENDING
        return {"token": token, "target": str(target), "files": [
            {"source": str(src), "name": dst.name, "size": info[2]} for src, dst, info in entries
        ]}
    finally:
        _LOCK.release()


def _move_windows(src, dst):
    # No MOVEFILE_REPLACE_EXISTING: even a concurrently created target is safe.
    # COPY_ALLOWED enables cross-drive move; WRITE_THROUGH waits for copy flush.
    if os.name != "nt":
        raise ValueError("本机移动仅支持 Windows")
    move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
    move.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
    move.restype = ctypes.c_int
    if not move(str(src), str(dst), 0x2 | 0x8):
        raise ctypes.WinError(ctypes.get_last_error())


def confirm(root, token, accepted):
    global _PENDING
    with _LOCK:
        if not _PENDING or not isinstance(token, str) or not secrets.compare_digest(token, _PENDING[0]):
            raise ValueError("导入确认已失效，请重新选择文件")
        _, expires, target, entries = _PENDING
        _PENDING = None
        if accepted is not True:
            return {"cancelled": True}
        if time.monotonic() > expires or _destination(root) != target:
            raise ValueError("导入确认已过期或目标目录发生变化")
        # Validate every file again before changing any file.
        for src, dst, original in entries:
            now = _source(str(src), target)
            if now != (src, dst, original):
                raise ValueError(f"文件选择后发生变化：{src.name}")
        moved, failed = [], []
        for src, dst, original in entries:
            try:
                if _source(str(src), target) != (src, dst, original):
                    raise ValueError("文件已发生变化")
                _move_windows(src, dst)
                # Windows may report a cross-drive copy even if source deletion
                # was denied: never claim a move unless both postconditions hold.
                if os.path.lexists(src) or not dst.is_file() or dst.stat().st_size != original[2]:
                    raise ValueError("移动结果需要核对，源文件可能仍存在")
                moved.append(dst.name)
            except (OSError, ValueError) as exc:
                failed.append({"name": dst.name, "error": str(exc)})
        return {"moved": moved, "failed": failed}
