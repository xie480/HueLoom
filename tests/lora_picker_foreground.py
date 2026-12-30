"""Opt-in Windows regression: actual picker recovers its Z order, then cancel it.

Run interactively on Windows; no model files are selected or moved.
"""
import base64
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lora_import


def check():
    if os.name != "nt":
        raise RuntimeError("Windows desktop required")
    user = ctypes.WinDLL("user32", use_last_error=True)
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = (enum_proc, wintypes.LPARAM)
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user.IsWindowVisible.argtypes = (wintypes.HWND,)
    user.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.IsWindow.argtypes = (wintypes.HWND,)
    user.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
    user.EnumWindows.restype = wintypes.BOOL
    user.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    encoded = base64.b64encode(lora_import._PICKER.encode("utf-16-le")).decode("ascii")
    reference = user.GetForegroundWindow()
    def above_reference(hwnd):
        # The style bit alone did not prove the dialog was ahead of Chrome.
        if not reference or reference == hwnd or not user.IsWindow(reference) or user.GetWindowLongW(reference, -20) & 8:
            return True
        order = []
        @enum_proc
        def visit(hwnd, _):
            order.append(hwnd)
            return True
        user.EnumWindows(visit, 0)
        return hwnd in order and reference in order and order.index(hwnd) < order.index(reference)
    with subprocess.Popen([str(shell), "-NoProfile", "-STA", "-NonInteractive", "-EncodedCommand", encoded],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW) as process:
        try:
            deadline = time.monotonic() + 20
            found = None
            while time.monotonic() < deadline and process.poll() is None:
                matches = []

                @enum_proc
                def visit(hwnd, _):
                    pid = wintypes.DWORD()
                    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    if pid.value == process.pid and user.IsWindowVisible(hwnd):
                        title, kind = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(64)
                        user.GetWindowTextW(hwnd, title, len(title))
                        user.GetClassNameW(hwnd, kind, len(kind))
                        if title.value == "HueLoom - Select LoRA files" and kind.value == "#32770":
                            matches.append(hwnd)
                    return True

                user.EnumWindows(visit, 0)
                for hwnd in matches:
                    if user.GetWindowLongW(hwnd, -20) & 0x00000008:  # WS_EX_TOPMOST
                        found = hwnd
                        break
                if found:
                    break
                time.sleep(0.075)
            assert found, "Actual native file chooser did not become topmost"
            # Reproduce a late shell/owner Z-order change after the first promotion.
            # Only demote our own test HWND, never any production browser or dialog.
            time.sleep(0.35)  # past the old single 75 ms promotion tick
            assert user.SetWindowPos(found, wintypes.HWND(-2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
            recovered = False
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline and process.poll() is None:
                if user.GetWindowLongW(found, -20) & 8 and above_reference(found):
                    time.sleep(0.4)
                    if user.GetWindowLongW(found, -20) & 8 and above_reference(found):
                        recovered = True
                        break
                time.sleep(0.075)
            assert recovered, "Actual picker failed to recover after a late Z-order change"
            # Cancel only the test's own dialog, never a production picker.
            assert user.PostMessageW(found, 0x0010, 0, 0)  # WM_CLOSE
            stdout, stderr = process.communicate(timeout=15)
            assert process.returncode == 0, stderr.decode(errors="replace")
            assert json.loads(base64.b64decode(stdout.strip(), validate=True)) == []
            print("PASS: actual picker recovered late Z order and stayed above reference; native cancellation returned []")
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)


if __name__ == "__main__":
    check()
