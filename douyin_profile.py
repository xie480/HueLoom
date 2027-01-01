"""Local-only Douyin phone-preview identity; never part of posting payloads."""
import base64
import binascii
import hashlib
import io
import json
import os
import tempfile
import threading
import unicodedata
from pathlib import Path

from PIL import Image, ImageOps
import studio

MAX_BYTES = 3 * 1024 * 1024
MAX_SIDE = 4096
AVATAR_SIZE = 256
FORMATS = {"PNG", "JPEG", "WEBP"}
LOCK = threading.RLock()


def path():
    return studio.HOME / "douyin-preview-profile.json"


def read():
    p = path()
    if not p.exists():
        return {"nickname": "", "avatar": ""}
    if p.is_symlink() or p.resolve().parent != studio.HOME.resolve():
        raise ValueError("头像配置路径无效")
    data = json.loads(p.read_text(encoding="utf-8"))
    return {"nickname": data["nickname"], "avatar": data["avatar"]}


def public(data=None):
    data = read() if data is None else data
    return {"nickname": data["nickname"], "avatar": hashlib.sha256(data["avatar"].encode()).hexdigest() if data["avatar"] else ""}


def normalize_avatar(encoded):
    if not isinstance(encoded, str) or len(encoded) > ((MAX_BYTES + 2) // 3) * 4:
        raise ValueError("头像不能超过 3 MB")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_BYTES:
            raise ValueError("头像不能超过 3 MB")
        with Image.open(io.BytesIO(raw)) as image:
            if (image.format not in FORMATS or max(image.size) > MAX_SIDE
                    or getattr(image, "n_frames", 1) != 1):
                raise ValueError("仅支持单帧 PNG、JPEG、WebP，最长边不超过 4096 像素")
            image = ImageOps.fit(ImageOps.exif_transpose(image).convert("RGBA"),
                                 (AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS)
            image.info.clear()
            result = io.BytesIO()
            image.save(result, format="PNG")
        return base64.b64encode(result.getvalue()).decode("ascii")
    except (binascii.Error, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("请选择有效的 PNG、JPEG 或 WebP 图片") from exc


def save(request):
    with LOCK:
        return _save(request)


def _save(request):
    name = request.get("nickname")
    if not isinstance(name, str):
        raise ValueError("昵称必须为文本")
    name = name.strip().removeprefix("@").strip()
    if len(name) > 64 or any(unicodedata.category(char) == "Cc" for char in name):
        raise ValueError("昵称最长 64 个字符，不能包含控制字符")
    old = read()
    action = request.get("avatar_action", "keep")
    if action not in ("keep", "replace", "clear"):
        raise ValueError("头像操作无效")
    avatar = old["avatar"] if action == "keep" else ""
    if action == "replace":
        avatar = normalize_avatar(request.get("avatar"))
    data = {"nickname": name, "avatar": avatar}
    dest = path()
    dest.parent.mkdir(exist_ok=True, parents=True)
    # Store one current local profile atomically; no original file or metadata retained.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=dest.parent,
                                     prefix=".douyin-profile-", suffix=".tmp", delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(data, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        except Exception:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)
    return public(data)


def avatar():
    value = read()["avatar"]
    return base64.b64decode(value, validate=True) if value else None
