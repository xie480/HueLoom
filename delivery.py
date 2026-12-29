"""作品衍生版本、发布确认与本机备份。"""

import os
import re
from contextlib import closing
import sqlite3
import subprocess
import uuid
from pathlib import Path

from PIL import Image

from bridge import HOME, digest
import anima_cards
from studio import DATABASE, WORKS, encode, manifest, now, record, save

SAU = Path(os.getenv("HUE_SAU", r"D:\Codex\HueLoom\social-auto-upload"))
CREATORS = {
    "douyin": "https://creator.douyin.com/creator-micro/home",
    "xiaohongshu": "https://creator.xiaohongshu.com/publish/publish",
    "bilibili": "https://member.bilibili.com/platform/upload/video/frame",
}


def asset(c, ident, retained=False):
    """按受管编号取得原图，发布与编辑仅接受已保留的作品。"""
    row = c.execute("select * from art where id=?", (ident,)).fetchone()
    if not row or row["status"] == "已删除" or retained and row["status"] not in ("保留", "成片"):
        raise ValueError("请先保留指定作品")
    path = Path(row["path"])
    if path.stem != ident or not path.resolve().is_relative_to(WORKS.resolve()):
        raise ValueError("非受管文件")
    return row, path


def edited(c, ident, filename, instruction):
    """导入用户授权 Image2 的新文件，保留源图和编辑指令。"""
    row, path = asset(c, ident, True)
    src = Path(filename).resolve()
    if not src.is_relative_to((HOME / "edits").resolve()):
        raise ValueError("仅导入编辑收件箱内图片")
    with Image.open(src) as im:
        im.verify()
    key = uuid.uuid4().hex
    dest = path.with_name(key + src.suffix)
    src.rename(dest)
    c.execute(
        "insert into art values(?,?,?,'待验收',?,?,?,?)",
        (
            key,
            row["job"],
            str(dest),
            dest.stat().st_size,
            encode(dict(parent=ident, instruction=instruction)),
            digest(dest),
            now(),
        ),
    )
    manifest(c, row["job"])
    return key


def account_args(platform, account):
    """构造隔离账号参数，拒绝路径和未知平台。"""
    if platform not in CREATORS or not re.fullmatch(r"[\w-]{1,48}", account):
        raise ValueError("账号别名仅允许文字、数字、下划线和短横线")
    return [str(SAU / ".venv/Scripts/sau.exe"), platform]


def sau(args):
    """调用本机 CLI，不在响应、数据库或日志中返回凭据。"""
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(SAU.parent / "browsers"))
    return subprocess.run(args, cwd=SAU, env=env, capture_output=True, timeout=900).returncode


def handoff(c, key, rev):
    """核对指定发布版本，生成有序素材目录供平台原生声明和投稿。"""
    item = record(c, key, rev)
    data = item["data"]
    if item["kind"] != "release" or data["state"] != "草稿" or not data["rights"] or not data["declaration"]:
        raise ValueError("请确认授权、AI 声明及未提交的草稿")
    account_args(data["platform"], data["account"])
    paths = [asset(c, ident, True)[1] for ident in data["images"]]
    if not paths:
        raise ValueError("请指定有序成片")
    # 使用快捷访问清单，不复制图像或创建隐蔽缓存。
    data["state"] = "待平台确认"
    version = save(c, "release", data, key, rev)
    return dict(version=version, url=CREATORS[data["platform"]], files=list(map(str, paths)), data=data)


def backup():
    """创建仅含本机业务库的 SQLite 一致快照，独立于登录目录和像素文件。"""
    dest = HOME / "backup" / (uuid.uuid4().hex + ".sqlite")
    dest.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as src, closing(sqlite3.connect(dest)) as target:
        src.backup(target)
        if target.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise ValueError("备份完整性检查失败")
    with anima_cards.LOCK:
        metadata = {name: anima_cards.read_json(HOME / name, {}) for name in ("anima-card-layout.json", "anima-card-references.json", "krea-card-layout.json") if (HOME / name).is_file()}
        if metadata:
            anima_cards.atomic_json(dest.with_suffix(".anima-cards.json"), metadata)
    return str(dest)
