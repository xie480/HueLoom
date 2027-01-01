"""抖音图文本地准备。只交给系统打开固定入口和新建的素材目录。"""

import hashlib
import io
import os
import re
import tempfile
import uuid
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, ValidationError

import delivery
import studio

UPLOAD = "https://creator.douyin.com/creator-micro/content/upload"
POST = "douyin_photo"
TEMPLATE = "douyin_template"
# 数量与比例参考抖音分享 SDK，文件体积与解码预算是本地策略。
MAX_COUNT = 35
MAX_BYTES = 10 * 1024 ** 2
MAX_PIXELS = 40_000_000
RATIOS = {"原图": None, "3:4": (3, 4), "1:1": (1, 1), "4:3": (4, 3), "9:16": (9, 16)}
LINK = re.compile(r"https://(?:(?:www\.)?douyin\.com/(?:note|video)/[0-9]+|v\.douyin\.com/[\w-]+)/?", re.ASCII)


class Copy(BaseModel):
    """模板仅包含用户填写的偏好，不继承版权确认和提交结果。"""

    model_config = ConfigDict(strict=True, extra="forbid", str_max_length=12000)
    title: str
    body: str
    tags: str
    account: str
    declaration: Literal["待核对", "含 AI 生成内容", "不含 AI 生成内容"]
    visibility: Literal["公开", "朋友可见", "仅自己"]


class Draft(Copy):
    """草稿绑定有序的作品编号、版本及本次计划。"""

    images: list[str] = Field(min_length=1, max_length=MAX_COUNT)
    hashes: dict[str, str]
    cover: str
    ratio: str
    plan: str
    rights: bool


def caption(data):
    """按表单顺序返回可粘贴文案，忽略空段。"""
    return "\n".join(data[k].strip() for k in ("title", "body", "tags") if data[k].strip())


def sources(c, data):
    """核对保留状态和数据库版本，返回有序路径，拒绝重复素材。"""
    ids = data["images"]
    if len(set(ids)) != len(ids) or set(ids) != set(data["hashes"]) or data["cover"] not in ids:
        raise ValueError("图片重复、版本不完整或封面未选")
    paths = []
    for ident in ids:
        row, path = delivery.asset(c, ident, True)
        if row["hash"] != data["hashes"][ident]:
            raise ValueError("素材版本已变化，请从图库重新选择")
        paths.append(path)
    return paths


def export_image(path, expected, ratio, dest):
    """从同一份已校验字节居中裁切并白底合成，返回 JPEG 字节数。"""
    if not path.is_file():
        raise ValueError("找不到源图，请核对图库")
    if path.stat().st_size > 100_000_000:
        raise ValueError("本地源文件上限为 100 MB")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("源图已变化，请核对版本")
    with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as original:
        if original.width * original.height > MAX_PIXELS or getattr(original, "is_animated", False):
            raise ValueError("仅支持 4000 万像素以内的静态图片")
        image = ImageOps.exif_transpose(original).convert("RGBA")
    w, h = image.size
    if ratio:
        x, y = ratio
        scale = min(w // x, h // y)
        if not scale:
            raise ValueError("图片太小，无法裁切")
        image = ImageOps.fit(image, (x * scale, y * scale))
    elif max(w, h) > 2.2 * min(w, h):
        raise ValueError("原图过长，请选择裁切比例")
    canvas = Image.new("RGB", image.size, "white")
    canvas.paste(image, mask=image.getchannel("A"))
    with dest.open("xb") as output:
        canvas.save(output, "JPEG", quality=93)
    if dest.stat().st_size > MAX_BYTES:
        raise ValueError("导出单图超过本地 10 MiB 限制，请缩小素材")
    return dest.stat().st_size


def package(data, paths, staging):
    """写入唯一目录，清单最后完成，失败时不向用户交接半成品。"""
    root = studio.HOME.resolve() / "douyin"
    root.mkdir(exist_ok=True)
    if root.resolve() != root:
        raise ValueError("投稿目录不能是链接")
    folder = root / uuid.uuid4().hex
    work = Path(staging.enter_context(tempfile.TemporaryDirectory(dir=root))) / "package"
    work.mkdir()
    pictures = work / "图片"
    pictures.mkdir()
    files = []
    for index, (ident, path) in enumerate(zip(data["images"], paths), 1):
        name = f"{index:02d}-作品{'-封面' if ident == data['cover'] else ''}.jpg"
        try:
            size = export_image(path, data["hashes"][ident], RATIOS[data["ratio"]], pictures / name)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"第 {index} 张导出失败，请检查格式、空间和权限。{exc}") from exc
        files.append(dict(file=name, id=ident, bytes=size))
    (work / "文案.txt").write_text(caption(data), encoding="utf-8")
    data.update(folder=str(folder / "图片"), prepared=studio.now(), state="已准备，待人工投稿")
    (work / "顺序.json").write_text(studio.encode(dict(data, files=files)), encoding="utf-8")
    return work, folder


def previous(c, request):
    """读取当前图文版本，拒绝旧标签页重放和跨业务修改。"""
    key, rev = request["version"]
    if type(rev) is not int or (key is not None and not isinstance(key, str)):
        raise ValueError("无效的草稿版本")
    if key is None and rev == 0:
        return {}
    item = studio.record(c, key, rev)
    if item["kind"] != POST or c.execute("select max(rev) from records where id=?", (key,)).fetchone()[0] != rev:
        raise ValueError("记录已更新，请刷新核对")
    return item["data"]


def local_time(value):
    """解析本机分钟精度的时间，拒绝日期缺失和时区混用。"""
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError as exc:
        raise ValueError("请填写完整的本地日期与时间") from exc


def run(request):
    """执行一次人工操作，返回新版本和交接反馈，耗时编码不占写锁。"""
    action = request["action"]
    if action == "open":
        with studio.db() as c:
            old = previous(c, request)
            if not old.get("folder"):
                raise ValueError("请先准备素材")
            # 仅记请求时间，系统启动返回不能证明用户成功打开或已提交。
            version = studio.save(c, POST, dict(old, requested=studio.now()), *request["version"])
        return dict(version=version, warnings=open_package(old))
    with studio.db() as c:
        if action == "template":
            try:
                prefs = Copy.model_validate(request["fields"]).model_dump()
            except ValidationError as exc:
                raise ValueError("请检查模板字段和长度") from exc
            return studio.save(c, TEMPLATE, dict(prefs, name=request["name"]))
        old = previous(c, request)
        if action == "report":
            if not old.get("folder"):
                raise ValueError("请先准备素材")
            status = request["state"]
            if status not in ("已提交", "审核中", "已发布", "失败"):
                raise ValueError("请选择实际状态")
            link, actual = request["link"], request["actual"]
            if not isinstance(link, str) or not isinstance(actual, str):
                raise ValueError("链接和时间必须是文本")
            if (link and not LINK.fullmatch(link)) or (status == "已发布" and not (link and actual)):
                raise ValueError("请填写实际发布时间和抖音作品链接（去掉查询参数）")
            if actual and local_time(actual) > datetime.now():
                raise ValueError("实际时间不能在未来")
            return studio.save(c, POST, dict(old, state=status, actual=actual, link=link), *request["version"])
        if action not in ("save", "prepare"):
            raise ValueError("未知投稿操作")
        try:
            data = Draft.model_validate(request["fields"]).model_dump()
        except ValidationError as exc:
            raise ValueError("请检查投稿字段、裁切选项和图片数量（1–35 张）") from exc
        if data["ratio"] not in RATIOS:
            raise ValueError("不支持该裁切比例")
        if data["plan"]:
            local_time(data["plan"])
        paths = sources(c, data)
        data.update(name=data["title"].strip() or "未命名图文", state="待准备" if data["plan"] else "草稿")
        if action == "save":
            return studio.save(c, POST, data, *request["version"])
        if request.get("confirmed") is not True or not data["rights"] or data["declaration"] == "待核对":
            raise ValueError("请确认版权、AI 声明及未重复投稿")
        if not data["account"].strip() or not caption(data):
            raise ValueError("请填写账号别名和文案")
    with ExitStack() as staging:
        try:
            snapshot = data.copy()
            work, folder = package(snapshot, paths, staging)
            data = snapshot
        except (ValueError, OSError) as exc:
            data.update(state="准备失败", error=str(exc))

        # 竞争失败时只清理由本次创建的临时目录，旧版本素材包始终保留。
        with studio.db() as c:
            sources(c, data)
            version = studio.save(c, POST, data, *request["version"])
            if "error" not in data:
                work.rename(folder)
    if "error" in data:
        return dict(version=version, error=data["error"])
    return dict(version=version, caption=caption(data))


def open_package(data):
    """复制结束后仅打开已记录且仍在受管目录内的图片包和固定入口。"""
    pictures = Path(data["folder"])
    root = studio.HOME.resolve() / "douyin"
    if (pictures.parent.parent != root or pictures.name != "图片"
            or not re.fullmatch("[a-f0-9]{32}", pictures.parent.name)
            or pictures.resolve() != pictures or not pictures.is_dir()):
        return ["素材目录不存在或路径异常，未打开投稿页"]
    warnings = []
    for target, label in ((str(pictures), "素材目录"), (UPLOAD, "抖音入口")):
        try:
            os.startfile(target)
        except OSError:
            warnings.append(label + "打开失败")
    return warnings
