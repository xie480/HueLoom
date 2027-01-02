"""Actual image chooser: target only the test dialog, select two synthetic files."""
import ctypes
from ctypes import wintypes
import time

TITLE = "HueLoom - Select artwork images"

def choose(files):
    user = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    user.EnumWindows.argtypes=(callback_type,wintypes.LPARAM)
    user.IsWindowVisible.argtypes=(wintypes.HWND,)
    user.GetWindowTextW.argtypes=(wintypes.HWND,wintypes.LPWSTR,ctypes.c_int)
    user.GetClassNameW.argtypes=(wintypes.HWND,wintypes.LPWSTR,ctypes.c_int)
    user.GetWindowLongW.argtypes=(wintypes.HWND,ctypes.c_int)
    deadline=time.monotonic()+25
    found=None
    while time.monotonic()<deadline:
        handles=[]
        @callback_type
        def visit(hwnd,_):
            title=ctypes.create_unicode_buffer(256);kind=ctypes.create_unicode_buffer(64)
            user.GetWindowTextW(hwnd,title,len(title));user.GetClassNameW(hwnd,kind,len(kind))
            if title.value==TITLE and kind.value=="#32770" and user.IsWindowVisible(hwnd):
                handles.append(hwnd)
            return True
        user.EnumWindows(visit,0)
        if len(handles)==1 and user.GetWindowLongW(handles[0],-20)&8:
            found=handles[0];break
        time.sleep(.1)
    assert found,"Image picker not visible and topmost"
    time.sleep(1.8)
    # Direct messages to the exact test HWND; no global keyboard or mouse.
    user.EnumChildWindows.argtypes=(wintypes.HWND,callback_type,wintypes.LPARAM)
    user.GetDlgCtrlID.argtypes=(wintypes.HWND,)
    user.GetParent.argtypes=(wintypes.HWND,)
    user.GetParent.restype=wintypes.HWND
    user.SendMessageTimeoutW.argtypes=(wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM,
                                      wintypes.UINT,wintypes.UINT,ctypes.POINTER(ctypes.c_size_t))
    user.SendMessageTimeoutW.restype=wintypes.LPARAM
    children=[]
    @callback_type
    def child(hwnd,_):
        kind=ctypes.create_unicode_buffer(64)
        user.GetClassNameW(hwnd,kind,len(kind))
        ident=user.GetDlgCtrlID(hwnd); parent=user.GetParent(hwnd)
        children.append((hwnd,kind.value,ident,parent))
        return True
    user.EnumChildWindows(found,child,0)
    edits=[hwnd for hwnd,kind,ident,parent in children if kind=="Edit" and
           (ident in (1148,1001) or user.GetDlgCtrlID(parent) in (1148,1001))]
    opens=[hwnd for hwnd,kind,ident,parent in children if kind=="Button" and ident==1]
    if len(edits)!=1 or len(opens)!=1:
        user.PostMessageW(found,0x0010,0,0)
        raise RuntimeError("Test picker controls: "+str([(kind,ident) for _,kind,ident,_ in children if kind in ("Edit","ComboBox","ComboBoxEx32","Button")]))
    names=" ".join('"'+str(p)+'"' for p in files)
    buffer=ctypes.create_unicode_buffer(names)
    response=ctypes.c_size_t()
    if not user.SendMessageTimeoutW(edits[0],0x000C,0,ctypes.addressof(buffer),0x0002,5000,ctypes.byref(response)):
        user.PostMessageW(found,0x0010,0,0)
        raise RuntimeError("Unable to set test image filenames")
    if not user.PostMessageW(opens[0],0x00F5,0,0):
        user.PostMessageW(found,0x0010,0,0)
        raise RuntimeError("Unable to confirm test image filenames")
