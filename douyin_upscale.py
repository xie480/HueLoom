"""Transactional publication-only upscale orchestration on the existing serial ComfyUI queue."""
import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
import uuid
from pathlib import Path

from PIL import Image, ImageOps

import douyin_prep as prep
import studio
import workflow

SCALE = 2
# The mapped Anima upscaler is checked against the actual installed model list.
# Explicitly prefer the current native 2x model rather than multiplying a 4x model.
MODEL = "2x-AnimeSharpV4_Fast_RCAN_PU.safetensors"
TABLE = "douyin_upscale_operations"
ACTIVE = {"等待", "运行"}
FAILED = {"失败", "取消"}
FINISHED = "完成"
ID = re.compile(r"[a-f0-9]{32}")


def setup(c):
    c.execute(f"""create table if not exists {TABLE}(
        id text primary key, source_id text, source_rev integer not null,
        snapshot text not null, fingerprint text not null, jobs text not null,
        state text not null, result text, error text not null, stamp text not null)""")


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("无效的放大操作编号")
    return value


def normalized(path, expected):
    """Read the exact frozen source, and match publication's EXIF/white alpha rules."""
    if not path.is_file() or path.stat().st_size > 100_000_000:
        raise ValueError("源图不存在或超过 100 MB")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("源图已变化")
    with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as im:
        if getattr(im, "is_animated", False) or im.width * im.height * SCALE * SCALE > prep.MAX_PIXELS:
            raise ValueError("2× 放大后须在 4000 万像素内，且仅支持静态图片")
        rgba = ImageOps.exif_transpose(im).convert("RGBA")
    canvas = Image.new("RGB", rgba.size, "white")
    canvas.paste(rgba, mask=rgba.getchannel("A"))
    return canvas


def graph(key, width, height):
    return {
        "900101": dict(class_type="LoadImage", inputs=dict(image=f"HueLoom/{key}/input.png [output]")),
        "900102": dict(class_type="UpscaleModelLoader", inputs=dict(model_name=MODEL)),
        "900103": dict(class_type="ImageUpscaleWithModel",
                       inputs=dict(image=["900101", 0], upscale_model=["900102", 0])),
        "900105": dict(class_type="ImageScale",
                       inputs=dict(image=["900103", 0], upscale_method="lanczos",
                                   width=width, height=height, crop="disabled")),
        "900104": dict(class_type="SaveImage",
                       inputs=dict(images=["900105", 0], filename_prefix=f"HueLoom/{key}/upscaled")),
    }


def start(c, request, get):
    setup(c)
    ident = identifier(request.get("request_id"))
    # Snapshot fingerprint includes complete fields and prior immutable version.
    payload = {"version": request["version"], "fields": request["fields"]}
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf8")).hexdigest()
    repeat = c.execute(f"select * from {TABLE} where id=?", (ident,)).fetchone()
    if repeat:
        if repeat["fingerprint"] != fingerprint:
            raise ValueError("同一放大操作内容已变化")
        return view(c, repeat)
    old = prep.previous(c, request)
    data = prep.validated_draft(request["fields"], old)
    paths = prep.sources(c, data)
    source_id, source_rev = request["version"]
    active = c.execute(f"""select * from {TABLE}
        where state in ('等待','运行') and
        ((source_id is not null and source_id=?) or (source_id is null and ? is null and fingerprint=?))""",
                       (source_id, source_id, fingerprint)).fetchone()
    if active:
        raise ValueError("当前稿件已有放大操作进行中")
    mapped = workflow.mapping("Anima")[0]
    if MODEL not in get("/models/upscale_models"):
        raise ValueError(f"缺少已配置的 2× 放大模型：{MODEL}")
    jobs = []
    # Read and validate every input before enqueueing any request.
    for ident_src, path in zip(data["images"], paths):
        image = normalized(path, data["hashes"][ident_src])
        width, height = (n * SCALE for n in image.size)
        if max(width, height) > 16384:
            raise ValueError("放大后尺寸超过 ComfyUI 节点限制")
        key = uuid.uuid4().hex
        jobs.append({"id": key, "origin": ident_src, "width": width, "height": height})
    for item in jobs:
        key, source_art = item["id"], item["origin"]
        plan = dict(
            publication_upscale=ident, upscale=True, overwrite_upscale=False,
            title="投稿放大-" + ident[:8], group="投稿放大", date=studio.now()[:10],
            origin=source_art, batch=ident, character="", topic=None,
            # Only the mapped workflow version is used by the worker. No fake
            # checkpoint, prompt, LoRA or seed is attached to this operation.
            config={"name": "Anima", "version": mapped["version"]},
            summary={"model": MODEL, "operation": "投稿原图 2× 放大", "source_hash": data["hashes"][source_art],
                     "source": str(paths[data["images"].index(source_art)]), "size": [item["width"], item["height"]]},
            graph=graph(key, item["width"], item["height"]),
        )
        stamp = studio.now()
        c.execute("insert into jobs values(?,?,?,?,?,?,?)",
                  (key, "排队", studio.encode(plan), stamp, None, "", stamp))
    c.execute(f"insert into {TABLE} values(?,?,?,?,?,?,?,?,?,?)",
              (ident, source_id, source_rev, studio.encode(data), fingerprint, studio.encode(jobs),
               "等待", None, "", studio.now()))
    return view(c, c.execute(f"select * from {TABLE} where id=?", (ident,)).fetchone())


def job_rows(c, operation):
    jobs = json.loads(operation["jobs"])
    rows = [c.execute("select id,state,detail from jobs where id=?", (item["id"],)).fetchone() for item in jobs]
    return jobs, rows


def view(c, operation):
    jobs, rows = job_rows(c, operation)
    return {"id": operation["id"], "state": operation["state"],
            "source_version": [operation["source_id"], operation["source_rev"]],
            "fields": json.loads(operation["snapshot"]),
            "version": json.loads(operation["result"]) if operation["result"] else None,
            "error": operation["error"],
            "total": len(jobs), "done": sum(row is not None and row["state"] == FINISHED for row in rows),
            "jobs": [dict(row) if row else {"id": job["id"], "state": "失败", "detail": "找不到放大任务"}
                     for job, row in zip(jobs, rows)]}


def stage_input(plan, row, folder):
    """Stage only our own immutable normalized input; never hardlink or alter original."""
    if row is None or row["status"] == "已删除" or row["hash"] != plan["summary"]["source_hash"]:
        raise ValueError("放大原图已变化")
    source = Path(row["path"])
    if source.is_symlink() or source.stem != row["id"] or not source.resolve().is_relative_to(studio.WORKS.resolve()):
        raise ValueError("非受管原图")
    image = normalized(source, row["hash"])
    target = folder / "input.png"
    if folder.resolve()!=folder.absolute() or target.is_symlink():
        raise ValueError("放大临时目录不安全")
    buffer=io.BytesIO()
    image.save(buffer,"PNG")
    raw=buffer.getvalue()
    if target.exists():
        if target.read_bytes()!=raw:
            raise ValueError("放大临时文件冲突")
        return
    with target.open("xb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())


def cleanup_input(output, job):
    folder = output / "HueLoom" / identifier(job)
    path = folder / "input.png"
    try:
        if folder.resolve() == folder.absolute() and not path.is_symlink():
            path.unlink(missing_ok=True)
    except OSError as exc:
        # Never invalidate a committed artifact just because an owned temporary
        # input is still held by ComfyUI/Windows.
        print("Publication upscale input cleanup deferred:", str(exc), flush=True)


def fail(c, operation, error, state="失败"):
    for item in json.loads(operation["jobs"]):
        studio.request_cancel(c, item["id"])
    c.execute(f"update {TABLE} set state=?,error=? where id=?", (state, error, operation["id"]))


def finalize(c, operation):
    if operation["state"] not in ACTIVE:
        return
    jobs, rows = job_rows(c, operation)
    if any(row is None or row["state"] in FAILED for row in rows):
        first = next((row["detail"] for row in rows if row and row["state"] in FAILED and row["detail"]), "")
        fail(c, operation, first or "放大任务失败或被取消，原稿未修改")
        return
    if not all(row["state"] == FINISHED for row in rows):
        c.execute(f"update {TABLE} set state='运行' where id=?", (operation["id"],))
        return
    try:
        version = [operation["source_id"], operation["source_rev"]]
        data = json.loads(operation["snapshot"])
        old = prep.previous(c, {"version": version})
        original = dict(data)
        prep.sources(c, data)
        # Replace only source identifiers, not normalized cut names/order/cover or captions.
        replacements = {}
        for item in jobs:
            origin, key = item["origin"], item["id"]
            source_art = c.execute("select * from art where id=?", (origin,)).fetchone()
            if not source_art or studio.digest(Path(source_art["path"])) != data["hashes"][origin]:
                raise ValueError("原图内容已变化")
            arts = c.execute("select * from art where job=? and status<>'已删除'", (key,)).fetchall()
            if len(arts) != 1 or studio.verified_image(arts[0]) != (item["width"], item["height"]):
                raise ValueError("放大结果数量或 2× 尺寸不正确")
            replacements[origin] = dict(arts[0])
        # Reuse the exact existing export primitive on temporary files to verify
        # every output frame/ratio and platform preparation size constraint.
        data["images"] = [replacements[i]["id"] for i in data["images"]]
        data["cover"] = replacements[data["cover"]]["id"]
        data["hashes"] = {item["id"]: item["hash"] for item in replacements.values()}
        paths = prep.sources(c, data)
        with tempfile.TemporaryDirectory(dir=studio.HOME) as tmp:
            cuts = data.get("cuts")
            frames = cuts or data
            for i, frame in enumerate(frames["images"]):
                source = data["images"][0] if cuts else frame
                path = paths[0] if cuts else paths[i]
                prep.export_image(path, data["hashes"][source], prep.RATIOS[data["ratio"]],
                                  Path(tmp)/f"{i}.jpg", frame if cuts else prep.FULL,
                                  cuts["split"] if cuts else 50)
        # A prepared/published package belongs to the previous immutable version;
        # new pixels need a fresh preparation, never mutate that package.
        # If the original editing snapshot was never saved (including a new
        # unsaved draft), preserve it in visible history before attaching the
        # enlarged images. Both revisions are committed together, or neither is.
        c.execute("savepoint publication_upscale_commit")
        try:
            if not version[0] or any(old.get(k) != v for k,v in original.items()) or old.get("cuts") != original.get("cuts"):
                original.update(name=original["title"].strip() or "未命名图文",
                                state="待准备" if original["plan"] else "草稿")
                version = studio.save(c, prep.POST, original, *version)
            data.update(name=data["title"].strip() or "未命名图文", state="待准备" if data["plan"] else "草稿")
            result = studio.save(c, prep.POST, data, *version)
            c.execute(f"update {TABLE} set state='完成',result=?,error='' where id=?",
                      (studio.encode(result), operation["id"]))
            c.execute("release publication_upscale_commit")
        except BaseException:
            c.execute("rollback to publication_upscale_commit")
            c.execute("release publication_upscale_commit")
            raise
    except (ValueError, OSError, KeyError, Image.DecompressionBombError) as exc:
        fail(c, operation, str(exc))


def status(c, request, cancel=False):
    setup(c)
    ident = identifier(request.get("request_id"))
    operation = c.execute(f"select * from {TABLE} where id=?", (ident,)).fetchone()
    if not operation:
        raise ValueError("未找到放大操作")
    if cancel and operation["state"] in ACTIVE:
        fail(c, operation, "已取消，原稿未修改", "取消")
    else:
        finalize(c, operation)
    return view(c, c.execute(f"select * from {TABLE} where id=?", (ident,)).fetchone())


def on_terminal(plan):
    """Finish even if the browser has closed. Same persisted transaction is idempotent."""
    ident = plan.get("publication_upscale")
    if ident:
        try:
            with studio.db() as c:
                status(c, {"request_id": ident})
        except (ValueError, OSError, sqlite3.Error) as exc:
            print("Publication upscale finalization will retry:", str(exc), flush=True)
