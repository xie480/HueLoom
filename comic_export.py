"""漫画编辑器的受管图库导出，文件身份仅取自本机数据库。"""

import io
import json
import os
import shutil
import uuid
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps

import studio
from delivery import asset

MAX_SIDE = 8192
MAX_PIXELS = 16_000_000
MAX_BYTES = 80 * 1024 * 1024
FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


def encode_frame(raw, source, target):
    """校验合成 PNG 与原图的显示尺寸，将单帧按原格式编码至临时文件。"""
    fmt = FORMATS.get(source.suffix.lower())
    with Image.open(source) as original, Image.open(io.BytesIO(raw)) as image:
        if (image.format != "PNG" or original.format != fmt
                or image.is_animated or getattr(original, "is_animated", False)):
            raise ValueError("只支持格式匹配的静态 PNG、JPEG、WebP")
        for frame in (image, original):
            if max(frame.size) > MAX_SIDE or frame.width * frame.height > MAX_PIXELS:
                raise ValueError("分镜尺寸超过限制")
        if image.size != ImageOps.exif_transpose(original).size:
            raise ValueError("分镜与原图尺寸不同")
        image.load()
        if fmt == "JPEG":
            image.convert("RGB").save(target, fmt, quality=95)
        elif fmt == "WEBP":
            image.save(target, fmt, lossless=True)
        else:
            image.save(target, fmt)


def save_frame(ident, expected, mode, confirmed, raw):
    """按导入摘要另存或确认覆盖，返回新身份。事务提交失败时恢复图片和清单。"""
    if mode not in ("copy", "replace") or (mode == "replace" and confirmed is not True):
        raise ValueError("覆盖原图需要确认")
    replace = mode == "replace"
    # 同目录暂存保证替换不跨卷。回滚回调保留到 SQLite 提交成功。
    with ExitStack() as files, ExitStack() as rollback:
        with studio.db() as c:
            row, source = asset(c, ident)
            if not c.execute("select 1 from jobs where id=?", (row["job"],)).fetchone():
                raise ValueError("作品关联任务不存在，无法更新清单")
            if source.is_symlink() or source.stat().st_nlink != 1:
                raise ValueError("拒绝写入链接文件")
            if expected != row["hash"] or studio.digest(source) != expected:
                raise ValueError("原图已更改，请重新导入")
            key = ident if replace else uuid.uuid4().hex
            dest = source.with_stem(key)
            manifest = studio.manifest_file(row["job"], source.parent)
            # 既有清单写入器使用固定临时名，不能覆盖残留或他人同名文件。
            pending = manifest.with_suffix(".tmp")
            if pending.exists() or pending.is_symlink():
                raise ValueError("目录内已有待处理的任务清单，请先检查")
            scratch = Path(files.enter_context(TemporaryDirectory(dir=source.parent)))
            staged = scratch / "frame"
            encode_frame(raw, source, staged)
            digest = studio.digest(staged)
            stamp = studio.now()
            if replace:
                info = json.loads(row["info"])
                info["comic"] = dict(previous=expected, edited=stamp)
                c.execute(
                    "update art set size=?,info=?,hash=?,stamp=? where id=?",
                    (staged.stat().st_size, studio.encode(info), digest, stamp, key),
                )
                backup = scratch / "original"
                shutil.copy2(source, backup)
                if studio.digest(backup) != expected or studio.digest(source) != expected:
                    raise ValueError("保存期间原图已更改")
                staged.replace(dest)
                rollback.callback(backup.replace, dest)
            else:
                info = dict(parent=ident, instruction="漫画编辑", sourceHash=expected)
                c.execute(
                    "insert into art values(?,?,?,'待验收',?,?,?,?)",
                    (key, row["job"], str(dest), staged.stat().st_size,
                     studio.encode(info), digest, stamp),
                )
                # 排他创建，绝不替换同名文件。
                os.link(staged, dest)
                rollback.callback(dest.unlink)
            if manifest.exists():
                saved = scratch / "manifest"
                shutil.copy2(manifest, saved)
                rollback.callback(saved.replace, manifest)
            else:
                rollback.callback(manifest.unlink, missing_ok=True)
            rollback.callback(pending.unlink, missing_ok=True)
            studio.manifest(c, row["job"])
        rollback.pop_all()
    return dict(id=key, hash=digest, name=dest.name)
