"""离线迁移平铺作品：预览、验证、备份、提交，再移走原目录中的文件。"""

import argparse
import hashlib
import json
import shutil
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from art_layout import IMAGE_DIR, METADATA_DIR, child_directory

ACTIVE = ("排队", "运行", "提交中", "取消中")


def sha(path):
    """计算真实文件内容摘要。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")


def safe_file(path, works):
    """只接受作品根目录内的普通单链接文件。"""
    p = Path(path)
    if (not p.is_absolute() or p.resolve() != p or not p.is_relative_to(works)
            or p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1):
        raise ValueError(f"文件身份异常：{p}")
    return p


def remap(value, mapping):
    """只替换完整路径值，不用字符串全局搜索改写提示词。"""
    if isinstance(value, dict):
        return {key: remap(item, mapping) for key, item in value.items()}
    if isinstance(value, list):
        return [remap(item, mapping) for item in value]
    if isinstance(value, str):
        return mapping.get(value, value)
    return value


def build_plan(conn, works):
    """核对每个数据库记录和任务清单，生成可审阅、可重复的迁移计划。"""
    works = Path(works).resolve()
    if not works.is_dir():
        raise ValueError("作品根目录不存在")
    conn.row_factory = sqlite3.Row
    active = conn.execute("select count(*) from jobs where state in (?,?,?,?)", ACTIVE).fetchone()[0]
    rows = conn.execute("select * from art order by id").fetchall()
    by_job = defaultdict(list)
    job_paths = defaultdict(set)
    images = []
    for row in rows:
        if row["status"] == "已删除":
            raise ValueError("存在未清理的历史删除记录，请先核对")
        p = safe_file(row["path"], works)
        if p.stem != row["id"] or p.stat().st_size != row["size"] or sha(p) != row["hash"]:
            raise ValueError(f"作品摘要不匹配：{p.name}")
        rel = p.relative_to(works)
        job_paths[row["job"]].add(p.parent)
        if len(rel.parts) == 4 and p.parent.name == IMAGE_DIR:
            continue
        if len(rel.parts) != 3:
            raise ValueError(f"未经支持的作品布局：{p.parent}")
        target = child_directory(p.parent, IMAGE_DIR) / p.name
        if target.exists() or target.is_symlink():
            raise ValueError(f"目标已存在：{target}")
        images.append(dict(id=row["id"], job=row["job"], old=str(p), new=str(target),
                           old_hash=row["hash"], new_hash=row["hash"], size=row["size"]))
        by_job[row["job"]].append(row)

    mapping = {item["old"]: item["new"] for item in images}
    jobs = conn.execute("select id,plan from jobs order by id").fetchall()
    updates = {}
    for job in jobs:
        plan = json.loads(job["plan"])
        new = remap(plan, mapping)
        if new != plan:
            updates[job["id"]] = (job["plan"], encode(new).decode("utf-8"))
    metas = []
    for job, group in sorted(by_job.items()):
        if len(job_paths[job]) != 1:
            raise ValueError(f"任务归档目录不一致：{job}")
        album = Path(group[0]["path"]).parent
        source = safe_file(album / (job + ".json"), works)
        target = child_directory(album, METADATA_DIR) / source.name
        if target.exists() or target.is_symlink():
            raise ValueError(f"目标清单已存在：{target}")
        raw = source.read_bytes()
        data = json.loads(raw)
        if data.get("id") != job or not isinstance(data.get("files"), list):
            raise ValueError(f"清单身份不匹配：{source}")
        expected = {(r["id"], r["path"], r["hash"]) for r in group}
        actual = {(r.get("id"), r.get("path"), r.get("hash")) for r in data["files"]}
        if expected != actual or len(actual) != len(data["files"]):
            raise ValueError(f"清单引用不匹配：{source}")
        converted = encode(remap(data, mapping))
        metas.append(dict(job=job, old=str(source), new=str(target),
                          old_hash=hashlib.sha256(raw).hexdigest(),
                          new_hash=hashlib.sha256(converted).hexdigest(), size=len(raw),
                          converted=converted))
    # 不允许悄悄修改已经分目录的任务清单；这种部分迁移先人工核对。
    if (set(updates) & set(job_paths)) - set(by_job):
        raise ValueError("已有分目录清单引用待迁移图片，需要人工核对")
    public = images + [{k: v for k, v in item.items() if k != "converted"} for item in metas]
    fingerprint = hashlib.sha256(encode(dict(files=public, jobs={
        k: [hashlib.sha256(x.encode("utf-8")).hexdigest() for x in v] for k, v in updates.items()
    }))).hexdigest()
    return dict(images=images, metas=metas, updates=updates, files=public,
                fingerprint=fingerprint, active=active)


def summary(plan):
    return dict(images=len(plan["images"]), json=len(plan["metas"]),
                referenced_jobs=len(plan["updates"]), active_jobs=plan["active"],
                fingerprint=plan["fingerprint"],
                directories=sorted({str(Path(x["old"]).parent) for x in plan["files"]}),
                bytes=sum(x["size"] for x in plan["files"]))


def apply(db, works, backup, expected):
    """仅在离线状态执行。复制新布局并提交路径后，将平铺原件移入本机备份。"""
    db, works, backup = Path(db).resolve(), Path(works).resolve(), Path(backup).resolve()
    if backup.is_relative_to(works) or backup.exists():
        raise ValueError("备份目录必须是作品库外的全新目录")
    uri = db.as_uri()
    created = []
    committed = False
    with closing(sqlite3.connect(uri+"?mode=rw", uri=True, timeout=15)) as conn:
        conn.execute("begin immediate")
        try:
            plan = build_plan(conn, works)
            if plan["fingerprint"] != expected:
                raise ValueError("迁移计划已变化，请重新预览")
            if plan["active"]:
                raise ValueError("仍有运行/排队任务，拒绝迁移")
            if not plan["files"]:
                conn.rollback()
                return dict(summary(plan), status="unchanged")
            backup.mkdir(parents=True, exist_ok=False)
            with closing(sqlite3.connect(uri+"?mode=ro", uri=True)) as source, closing(
                    sqlite3.connect(backup/"studio-before.sqlite")) as target:
                source.backup(target)
                if target.execute("pragma quick_check").fetchone()[0] != "ok":
                    raise ValueError("迁移前 SQLite 快照损坏")
            (backup/"plan.json").write_bytes(encode(dict(
                fingerprint=expected, files=plan["files"], status="prepared")))
            for item in plan["images"] + plan["metas"]:
                src = safe_file(item["old"], works)
                dest = Path(item["new"])
                sub = child_directory(dest.parent.parent, dest.parent.name)
                if sub != dest.parent or not sub.is_relative_to(works) or sha(src) != item["old_hash"]:
                    raise ValueError("迁移期间文件身份变化")
                sub.mkdir(exist_ok=True)
                if dest.exists() or dest.is_symlink():
                    raise ValueError("目标已存在")
                if "converted" in item:
                    with dest.open("xb") as out:
                        created.append(dest)
                        out.write(item["converted"])
                else:
                    # 先独占创建，再登记回滚；写入中途故障也不影响原文件。
                    with dest.open("xb") as out:
                        created.append(dest)
                        with src.open("rb") as f:
                            shutil.copyfileobj(f, out)
                    shutil.copystat(src, dest)
                if sha(dest) != item["new_hash"] or sha(src) != item["old_hash"]:
                    raise ValueError("文件迁移摘要校验失败")
            for item in plan["images"]:
                if conn.execute("update art set path=? where id=? and path=? and hash=?",
                                (item["new"], item["id"], item["old"], item["old_hash"])).rowcount != 1:
                    raise ValueError("图库记录发生变化")
            for key, (old, new) in plan["updates"].items():
                if conn.execute("update jobs set plan=? where id=? and plan=?",
                                (new, key, old)).rowcount != 1:
                    raise ValueError("来源路径记录已变化")
            if conn.execute("pragma quick_check").fetchone()[0] != "ok":
                raise ValueError("迁移后 SQLite 校验失败")
            conn.commit()
            committed = True
        finally:
            if not committed:
                conn.rollback()
                # 仅清理本次创建的目标，不触碰旧文件或已有目录。
                for dest in reversed(created):
                    if dest.is_file() and not dest.is_symlink():
                        dest.unlink()
    # 数据库已指向验证后的新文件，原件可安全移至备份。任一失败均保留原件，
    # 不回退已提交的图像引用，也不删除旧数据；plan.json 可供人工复核补迁。
    moved = 0
    pending = []
    for item in plan["files"]:
        try:
            src = safe_file(item["old"], works)
            new = safe_file(item["new"], works)
            original = backup/"originals"/src.relative_to(works)
            if sha(src) != item["old_hash"] or sha(new) != item["new_hash"] or original.exists():
                raise ValueError("迁移后文件校验失败")
            original.parent.mkdir(parents=True, exist_ok=True)
            src.rename(original)
            if sha(original) != item["old_hash"]:
                raise ValueError("备份摘要校验失败")
            moved += 1
        except (OSError, ValueError) as error:
            pending.append({"file": item["old"], "error": str(error)})
    result = dict(summary(plan), status="cleanup_pending" if pending else "saved",
                  moved=moved, pending=pending, backup=str(backup))
    (backup/"receipt.json").write_bytes(encode(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--works", required=True, type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--apply", metavar="EXPECTED_FINGERPRINT")
    args = parser.parse_args()
    if args.apply:
        if not args.backup:
            parser.error("--apply 必须提供全新 --backup 目录")
        result = apply(args.db, args.works, args.backup, args.apply)
    else:
        with closing(sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro", uri=True)) as conn:
            result = dict(summary(build_plan(conn, args.works)), status="preview")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["status"] == "cleanup_pending" else 0


if __name__ == "__main__":
    raise SystemExit(main())
