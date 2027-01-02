"""Native gallery import: verify, copy durably, register, then remove selected original."""
import ctypes
import hashlib
import os
import secrets
import sqlite3
import shutil
import stat
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from PIL import Image

import lora_import
import studio
from art_layout import IMAGE_DIR, METADATA_DIR, child_directory

GROUP = "外部导入"
EXTENSIONS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
MAX_FILES = 50
_LOCK = threading.Lock()
_PENDING = None


def source(raw, works):
    path = Path(raw)
    if not path.is_absolute() or path.suffix.lower() not in EXTENSIONS:
        raise ValueError("仅支持 PNG、JPG、JPEG、WebP 图片")
    actual = path.resolve(strict=True)
    info = path.lstat()
    if (actual != path or actual.is_relative_to(works) or lora_import._reparse(info)
            or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size):
        raise ValueError("源文件不安全或已位于作品库")
    try:
        with Image.open(actual) as image:
            if image.format != EXTENSIONS[actual.suffix.lower()]:
                raise ValueError("图片格式与扩展名不一致")
            image.verify()
        with Image.open(actual) as image:
            image.load()
    except (SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("图片无效或尺寸超限") from exc
    if lora_import._identity(actual.lstat()) != lora_import._identity(info):
        raise ValueError("图片在核对时发生变化")
    return actual, lora_import._identity(info)


def target_folder(works, date, create=False):
    base = Path(works).absolute()
    if base.resolve() != base:
        raise ValueError("作品库根目录不安全")
    if create:
        base.mkdir(parents=True, exist_ok=True)
    group = child_directory(base, GROUP)
    folder = child_directory(group, date + "-" + GROUP)
    images = child_directory(folder, IMAGE_DIR)
    metadata = child_directory(folder, METADATA_DIR)
    if create:
        for child in (group, folder, images, metadata):
            child.mkdir(exist_ok=True)
    return images


def plan(paths):
    if not 0 < len(paths) <= MAX_FILES:
        raise ValueError(f"每次最多选择 {MAX_FILES} 张作品")
    works = studio.WORKS.absolute()
    stamp = studio.now()
    target = target_folder(works, stamp[:10])
    entries = [source(p, works) for p in paths]
    if len({os.path.normcase(str(p)) for p, _ in entries}) != len(entries):
        raise ValueError("选中了重复文件")
    return secrets.token_urlsafe(32), time.monotonic() + 300, works, stamp, target, entries


def prepare():
    global _PENDING
    if not _LOCK.acquire(blocking=False):
        raise ValueError("作品导入正在进行")
    try:
        _PENDING = None
        if not lora_import._LOCK.acquire(blocking=False):
            raise ValueError("已有文件选择器正在使用")
        try:
            files = lora_import.native_pick(images=True)
        finally:
            lora_import._LOCK.release()
        if not files:
            return {"cancelled": True}
        _PENDING = plan(files)
        token, _, _, _, target, entries = _PENDING
        return {"token": token, "target": str(target), "files": [
            {"source": str(src), "name": src.name, "size": identity[2]} for src, identity in entries
        ]}
    finally:
        _LOCK.release()


@contextmanager
def locked_source(path):
    """Keep the selected file identity stable through commit and removal on Windows."""
    if os.name != "nt":
        with path.open("rb") as stream:
            yield stream, path.unlink
        return
    import msvcrt
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.SetFileInformationByHandle.restype = wintypes.BOOL
    # GENERIC_READ | DELETE, share only reads, OPEN_EXISTING, OPEN_REPARSE_POINT.
    handle = kernel.CreateFileW(str(path), 0x80010000, 1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(fd, "rb") as stream:
        def remove():
            # FileDispositionInfo: mark exactly the opened file, not a swapped pathname.
            disposition = ctypes.c_ubyte(1)
            if not kernel.SetFileInformationByHandle(handle, 4, ctypes.byref(disposition), ctypes.sizeof(disposition)):
                raise ctypes.WinError(ctypes.get_last_error())
        yield stream, remove


def import_image(src, identity, works, stamp, target):
    """An import-only provenance container retains compatibility with existing art manifests."""
    key = uuid.uuid4().hex
    dest = target / (key + src.suffix.lower())
    manifest_path = target.parent / METADATA_DIR / (key + ".json")
    manifest_temp = manifest_path.with_suffix(".tmp")
    if any(os.path.lexists(p) for p in (dest, manifest_path, manifest_temp)):
        raise ValueError("归档文件名冲突，请重试")
    if target_folder(works, stamp[:10]) != target:
        raise ValueError("归档目录已变化")
    owned = False
    registered = False
    try:
        with locked_source(src) as (stream, remove):
            if lora_import._identity(src.lstat()) != identity or os.fstat(stream.fileno()).st_size != identity[2]:
                raise ValueError("源文件已发生变化")
            with dest.open("xb") as output:
                owned = True
                shutil.copyfileobj(stream, output)
                output.flush()
                os.fsync(output.fileno())
            stream.seek(0)
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            with dest.open("rb") as saved:
                copied_digest = hashlib.file_digest(saved, "sha256").hexdigest()
            if dest.stat().st_size != identity[2] or copied_digest != digest:
                raise ValueError("归档副本校验失败")
            plan_data = {"external_import": True, "group": GROUP, "date": stamp[:10], "title": src.stem}
            with studio.db() as c:
                c.execute("insert into jobs values(?,?,?,?,?,?,?)",
                          (key, "外部导入", studio.encode(plan_data), None, None, "", stamp))
                c.execute("insert into art values(?,?,?,?,?,?,?,?)",
                          (key, key, str(dest), "保留", identity[2],
                           studio.encode({"source_kind": "external_import", "original_name": src.name}),
                           digest, stamp))
                studio.manifest(c, key)
            registered = True
            try:
                if lora_import._identity(src.lstat()) != identity:
                    raise ValueError("源文件已变化，保留原文件")
                remove()
            except (OSError, ValueError) as exc:
                return {"id": key, "name": src.name, "destination": str(dest), "source": str(src), "warning": str(exc)}
        if os.path.lexists(src):
            return {"id": key, "name": src.name, "destination": str(dest), "source": str(src),
                    "warning": "源文件仍存在，请核对，图库副本已保留"}
        return {"id": key, "name": src.name, "destination": str(dest)}
    except Exception:
        # Never sacrifice the original to a failed database/manifest write. If commit
        # outcome is uncertain, preserve the copy rather than deleting registered art.
        if owned and not registered:
            try:
                with studio.db() as c:
                    if not c.execute("select 1 from art where id=?", (key,)).fetchone():
                        dest.unlink(missing_ok=True)
                        manifest_path.unlink(missing_ok=True)
                        manifest_temp.unlink(missing_ok=True)
            except Exception:
                pass
        raise


def confirm(token, accepted):
    global _PENDING
    with _LOCK:
        if not _PENDING or not isinstance(token, str) or not secrets.compare_digest(token, _PENDING[0]):
            raise ValueError("导入确认已失效，请重新选择")
        _, expires, works, stamp, target, entries = _PENDING
        _PENDING = None
        if accepted is not True:
            return {"cancelled": True}
        if time.monotonic() > expires or studio.WORKS.absolute() != works or target_folder(works, stamp[:10]) != target:
            raise ValueError("导入确认已过期或目标目录变化")
        for path, identity in entries:
            if source(str(path), works) != (path, identity):
                raise ValueError(f"源文件已发生变化：{path.name}")
        target_folder(works, stamp[:10], create=True)
        moved, retained, failed = [], [], []
        for path, identity in entries:
            try:
                result = import_image(path, identity, works, stamp, target)
                (retained if "warning" in result else moved).append(result)
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                failed.append({"name": path.name, "source": str(path), "error": str(exc)})
        return {"moved": moved, "retained": retained, "failed": failed}
