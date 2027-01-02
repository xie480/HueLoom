"""本机版本库、串行任务与作品归档。"""

import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import requests
from PIL import Image

from bridge import HOME, URL, digest, source
from art_layout import IMAGE_DIR, METADATA_DIR, child_directory, metadata_directory
from monitor import CLIENT
from workflow import SAVERS, PRE_UPSCALE_SAVER, check_assets, compile_plan, imports

WORKS = Path(os.getenv("HUE_WORKS", r"D:\AIStudio\Works"))
DATABASE = HOME / "studio.sqlite"
KINDS = {"topic", "full", "lora", "proposal", "draft", "release", "setting", "feedback", "douyin_photo", "douyin_template", "douyin_cut"}


def now():
    """返回带时区的本机时间。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def encode(value):
    """统一 SQLite 与归档 JSON 格式。"""
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


@contextmanager
def db():
    """提供串行写事务，在异常时回滚并关闭连接。"""
    conn = sqlite3.connect(DATABASE, timeout=15, isolation_level="IMMEDIATE")
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute("begin immediate")
            yield conn
    finally:
        conn.close()


def init(import_combos=True):
    """建立数据表并按锁定卡片快照去重，重复启动不设置默认。"""
    HOME.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.executescript("""
        create table if not exists records(id text, rev integer, kind text, data text,
            stamp text, primary key(id, rev));
        create table if not exists combo_previews(id text primary key, refs text not null);
        create table if not exists combo_categories(id text primary key, name text not null unique);
        create table if not exists combo_category_members(id text primary key, category_id text not null);
        create table if not exists jobs(id text primary key, state text, plan text,
            confirmed text, remote text, detail text, stamp text);
        create table if not exists art(id text primary key, job text, path text unique,
            status text, size integer, info text, hash text, stamp text);
        """)
        removed = prune_deleted_art(c)
        if removed:
            print(f"Removed {removed} legacy deleted artwork records.", flush=True)
        if not import_combos:
            return
        for item in imports():
            key = uuid.uuid5(uuid.NAMESPACE_URL, encode(item["cards"])).hex
            c.execute("insert or ignore into records values(?,1,'lora',?,?)", (key, encode(item), now()))


def record(c, key, rev):
    """精确读取指定版本，不自动升级。"""
    row = c.execute("select * from records where id=? and rev=?", (key, rev)).fetchone()
    if not row:
        raise ValueError("版本不存在")
    if row["kind"] in ("lora", "full") and c.execute(
        "select 1 from records where id=? and kind in ('lora','full') and json_extract(data,'$.deleted')=1", (key,)
    ).fetchone():
        raise ValueError("组合已删除")
    return dict(row, data=json.loads(row["data"]))


def save(c, kind, data, key=None, rev=0, category_id=None, expected_category=None):
    """追加不可变记录，拒绝并发覆盖及未绑定的正式题材。"""
    if re.search(r'"(?:token|api[_-]?key|password|cookie|authorization|secret)"\s*:', encode(data), re.I):
        raise ValueError("禁止写入登录凭据")
    if kind not in KINDS or not data["name"].strip():
        raise ValueError("名称或类型无效")
    if kind in ("lora", "full") and data.get("deleted"):
        raise ValueError("请通过删除组合操作确认删除")
    if category_id is not None and kind not in ("lora", "full"):
        raise ValueError("仅组合支持分类")
    key = key or uuid.uuid4().hex
    last = c.execute("select kind,rev,data from records where id=? order by rev desc", (key,)).fetchone()
    if (last and (last["kind"] != kind or last["rev"] != rev)) or (not last and rev):
        raise ValueError("记录已变化，请刷新")
    if last and last["kind"] in ("lora", "full") and json.loads(last["data"]).get("deleted"):
        raise ValueError("组合已删除")
    if category_id is not None:
        validate_combo_category(c, category_id)
        if expected_category is not None and combo_category(c, key) != expected_category:
            raise ValueError("组合分类已变化，请刷新")
    if kind == "topic" or (kind == "setting" and data["name"] == "默认组合"):
        combo = record(c, *data["binding"])
        if combo["kind"] != "full" or combo["data"].get("archived"):
            raise ValueError("请指定有效完整组合")
    if kind == "release":
        if data["state"] == "已发布" and not data.get("link", "").startswith("https://"):
            raise ValueError("必须先核实实际链接")
        for image in data["images"]:
            if not c.execute(
                "select 1 from art where id=? and status<>'已删除'", (image,)
            ).fetchone():
                raise ValueError("只能使用未删除的素材")
    if kind == "full" and not data.get("archived"):
        compile_plan(data["config"], key)
    c.execute("insert into records values(?,?,?,?,?)", (key, rev + 1, kind, encode(data), now()))
    if category_id is not None:
        write_combo_category(c, key, category_id)
    return [key, rev + 1]


def current_combo(c, key, rev):
    """验证待操作的组合为最新版本，拒绝无效或已删除记录。"""
    if not isinstance(key, str) or not key or type(rev) is not int or rev < 1:
        raise ValueError("组合编号或版本无效")
    item = record(c, key, rev)
    if item["kind"] not in ("lora", "full"):
        raise ValueError("只能操作组合")
    if c.execute("select max(rev) from records where id=?", (key,)).fetchone()[0] != rev:
        raise ValueError("组合已变化，请刷新")
    return item


def delete_combo(c, key, rev, confirmed, only_lora=False):
    """删除可选组合入口，阻止破坏有效题材、默认设置和冻结历史。"""
    if confirmed is not True:
        raise ValueError("请先确认删除组合")
    item = current_combo(c, key, rev)
    if only_lora and item["kind"] != "lora":
        raise ValueError("只能删除 LoRA 子组合")
    if item["kind"] == "full":
        dependencies = c.execute("""
            select kind,count(*) n from records r
            where r.rev=(select max(rev) from records where id=r.id)
            and not coalesce(json_extract(r.data,'$.archived'),0)
            and json_extract(r.data,'$.binding[0]')=?
            and (kind='topic' or (kind='setting' and json_extract(r.data,'$.name')='默认组合'))
            group by kind
        """, (key,)).fetchall()
        counts = {r["kind"]: r["n"] for r in dependencies}
        if counts:
            reasons = []
            if counts.get("topic"):
                reasons.append(f'{counts["topic"]} 个有效题材仍绑定此组合，请先换绑或归档题材')
            if counts.get("setting"):
                reasons.append("此组合仍为默认组合，请先取消默认或切换默认组合")
            raise ValueError("；".join(reasons))
    # 追加墓碑保留历史版本及模型文件；旧导入组合不因重启而复活。
    tombstone = dict(name=item["data"]["name"], archived=True, deleted=True)
    c.execute("insert into records values(?,?,?,?,?)", (key, rev + 1, item["kind"], encode(tombstone), now()))
    write_combo_category(c, key, "")
    return {"id": key, "rev": rev + 1, "deleted": True}


def combo_category(c, key):
    """分类是组合的展示元数据，与不可变版本和生成快照独立。"""
    row = c.execute("select category_id from combo_category_members where id=?", (key,)).fetchone()
    return row[0] if row else ""


def validate_combo_category(c, category_id):
    """空字符串表示未分类，拒绝过期分类和无效参数。"""
    if not isinstance(category_id, str):
        raise ValueError("分类编号无效")
    if category_id and not c.execute("select 1 from combo_categories where id=?", (category_id,)).fetchone():
        raise ValueError("分类已变化，请刷新")


def write_combo_category(c, key, category_id):
    """只更新展示关联，不增删任何组合版本。"""
    if category_id:
        c.execute("insert into combo_category_members values(?,?) on conflict(id) do update set category_id=excluded.category_id",
                  (key, category_id))
    else:
        c.execute("delete from combo_category_members where id=?", (key,))


def move_combo_category(c, key, rev, category_id, expected_category):
    """移动已保存组合到指定分类，校验原分类以防止并发覆盖。"""
    current_combo(c, key, rev)
    validate_combo_category(c, category_id)
    if not isinstance(expected_category, str) or combo_category(c, key) != expected_category:
        raise ValueError("组合分类已变化，请刷新")
    write_combo_category(c, key, category_id)
    return {"id": key, "category_id": category_id}


def mutate_combo_category(c, action, category_id=None, name=None, expected_name=None, confirmed=False):
    """命名、重命名或删除用户分类；删除分类仅解除其中的组合关联。"""
    if action not in ("create", "rename", "delete"):
        raise ValueError("分类操作无效")
    if action == "create":
        category_id = None
    else:
        if not isinstance(category_id, str) or not category_id:
            raise ValueError("分类编号无效")
        current = c.execute("select name from combo_categories where id=?", (category_id,)).fetchone()
        if not current or current["name"] != expected_name:
            raise ValueError("分类已变化，请刷新")
    if action == "delete":
        if confirmed is not True:
            raise ValueError("请先确认删除分类")
        c.execute("delete from combo_category_members where category_id=?", (category_id,))
        c.execute("delete from combo_categories where id=?", (category_id,))
        return {"id": category_id, "deleted": True}
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60 or re.search(r"[\x00-\x1f\x7f]", name):
        raise ValueError("请输入 1 至 60 字的分类名称")
    name = name.strip()
    if name in ("未分类", "全部分类"):
        raise ValueError("分类名称与系统选项重复")
    if any(row["id"] != category_id and row["name"].casefold() == name.casefold()
           for row in c.execute("select * from combo_categories")):
        raise ValueError("分类名称已存在")
    if action == "create":
        category_id = uuid.uuid4().hex
        c.execute("insert into combo_categories values(?,?)", (category_id, name))
    else:
        c.execute("update combo_categories set name=? where id=?", (name, category_id))
    return {"id": category_id, "name": name}


def safe_name(text):
    """限制作品路径为单个合法 Windows 文件名。"""
    if (
        not text.strip(" .")
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', text)
        or text.endswith((" ", "."))
        or os.path.isreserved(text)
    ):
        raise ValueError("题材或标题含无效路径字符")
    return text


def prepare(c, config, title, topic=None, batch=None, character="", origin=None, persist=True):
    """冻结计划与随机种子，返回待确认编号；无确认不排队。"""
    key = uuid.uuid4().hex
    plan = compile_plan(config, key)
    group = "自由创作"
    if topic:
        item = record(c, *topic)
        if item["kind"] != "topic" or item["data"].get("archived"):
            raise ValueError("题材已归档或无效")
        group = item["data"]["name"]
        combo = record(c, *item["data"]["binding"])["data"]["config"]
        if combo["version"] != config["version"]:
            raise ValueError("题材工作流不匹配")
        plan["binding"] = item["data"]["binding"]
    plan.update(
        title=safe_name(title),
        group=safe_name(group),
        topic=topic,
        batch=batch or key,
        character=character,
        origin=origin,
        date=now()[:10],
    )
    if persist:
        c.execute("insert into jobs values(?,'待确认',?,null,null,'',?)", (key, encode(plan), now()))
    return key, plan


CANCELABLE = ("待确认", "暂停", "排队", "运行", "提交中", "取消中")


def request_cancel(c, key):
    """Cancel unsent work immediately; let the worker cancel only the matching remote ID."""
    row = c.execute("select state from jobs where id=?", (key,)).fetchone()
    if not row or row["state"] not in CANCELABLE:
        return False
    if row["state"] == "取消中":
        return True
    state = "取消中" if row["state"] in ("运行", "提交中") else "取消"
    c.execute("update jobs set state=?,detail='' where id=?", (state,key))
    return True


def cancel_batch(c, batch_id):
    """Atomically cancel only the unfinished members of one batch."""
    if not isinstance(batch_id,str) or not re.fullmatch(r"[a-f0-9]{32}",batch_id):
        raise ValueError("Invalid batch ID")
    jobs = c.execute("select id from jobs where json_extract(plan,'$.batch')=?", (batch_id,)).fetchall()
    if not jobs:
        raise ValueError("Batch no longer exists")
    return [row["id"] for row in jobs if request_cancel(c,row["id"])]


def transition(c, key, action):
    """Validate transitions; repeated confirmation must not enqueue twice."""
    if action == "取消":
        if not request_cancel(c,key):
            raise ValueError("任务状态已改变")
        return
    states = {
        "确认生成": (["待确认"], "排队"),
        "暂停": (["排队"], "暂停"),
        "恢复": (["暂停"], "排队"),
    }
    allowed, dest = states[action]
    row = c.execute("select * from jobs where id=?", (key,)).fetchone()
    if not row or row["state"] not in allowed:
        raise ValueError("任务状态已改变")
    c.execute(
        "update jobs set state=?,confirmed=coalesce(confirmed,?) where id=?",
        (dest, now() if action == "确认生成" else None, key),
    )


def manifest_file(key, folder):
    """Validate the job-owned metadata path before replacing or removing it."""
    folder = Path(folder).resolve()
    if not folder.is_relative_to(WORKS.resolve()) or not re.fullmatch(r"[a-f0-9]{32}", key):
        raise ValueError("Invalid managed manifest path")
    dest = metadata_directory(WORKS, folder) / (key + ".json")
    if dest.is_symlink():
        raise ValueError("Manifest is a symbolic link")
    if dest.exists():
        if not dest.is_file() or json.loads(dest.read_text(encoding="utf8")).get("id") != key:
            raise ValueError("Manifest identity mismatch")
    return dest


def manifest(c, key, empty_folder=None):
    """Keep metadata only for remaining artwork; remove an empty owned manifest."""
    job = c.execute("select * from jobs where id=?", (key,)).fetchone()
    files = [dict(r, info=json.loads(r["info"])) for r in c.execute(
        "select * from art where job=? and status<>?", (key, "已删除")
    )]
    if files:
        image_folder = Path(files[0]["path"]).parent
        if any(Path(item["path"]).parent != image_folder for item in files):
            raise ValueError("同一任务的作品目录不一致")
        dest = manifest_file(key, image_folder)
        dest.parent.mkdir(exist_ok=True)
        temp = dest.with_suffix(".tmp")
        if temp.is_symlink():
            raise ValueError("Manifest temporary path is a symbolic link")
        temp.write_text(encode(dict(job, plan=json.loads(job["plan"]), files=files)), encoding="utf8")
        temp.replace(dest)
    elif empty_folder is not None:
        dest = manifest_file(key, empty_folder)
        dest.unlink(missing_ok=True)


def prune_deleted_art(c):
    """Migrate only old artwork tombstones whose image is demonstrably absent."""
    removed = 0
    jobs = c.execute("select distinct job from art where status=?", ("已删除",)).fetchall()
    for job in jobs:
        key = job["job"]
        rows = c.execute("select * from art where job=? and status=?", (key, "已删除")).fetchall()
        paths = [Path(row["path"]) for row in rows]
        if not paths or any(
            path.exists() or path.is_symlink() or path.stem != row["id"]
            or not path.resolve().is_relative_to(WORKS.resolve())
            for path, row in zip(paths, rows)
        ):
            continue
        folders = {path.parent.resolve() for path in paths}
        if len(folders) != 1:
            continue
        folder = paths[0].parent
        try:
            manifest_file(key, folder)
        except (ValueError, OSError, AttributeError):
            print("Skipped unverified legacy manifest:", key, flush=True)
            continue
        c.execute("delete from art where job=? and status=?", (key, "已删除"))
        manifest(c, key, folder)
        removed += len(rows)
    return removed


def archive(c, key, plan, history, output):
    """仅接收本任务隔离目录的输出，同卷移动避免保留副本。"""
    folder = WORKS / plan["group"] / (plan["date"] + "-" + plan["title"])
    if not folder.resolve().is_relative_to(WORKS.resolve()):
        raise ValueError("作品目录越界")
    folder.mkdir(parents=True, exist_ok=True)
    # 旧任务重试沿用原目录；新任务使用独立图片和元数据子目录。
    savers = ["900104"] if plan.get("upscale") else list(SAVERS[plan["config"]["name"]])
    if not plan.get("upscale") and PRE_UPSCALE_SAVER in plan["graph"]:
        savers.insert(0, PRE_UPSCALE_SAVER)
    image_folder = child_directory(folder, IMAGE_DIR)
    metadata_folder = child_directory(folder, METADATA_DIR)
    existing = {Path(row["path"]).parent.resolve() for row in c.execute(
        "select path from art where job=?", (key,)
    )}
    flat = any((folder / (f"{key}-{saver}-{index}" + Path(ref["filename"]).suffix)).exists()
               for saver in savers for index, ref in enumerate(history["outputs"][saver]["images"]))
    if existing - {folder.resolve(), image_folder.resolve()} or len(existing) > 1:
        raise ValueError("任务归档目录冲突")
    if folder.resolve() in existing or (not existing and flat):
        image_folder = folder
    else:
        image_folder.mkdir(exist_ok=True)
        metadata_folder.mkdir(exist_ok=True)
    for saver in savers:
        refs = history["outputs"][saver]["images"]
        if not refs:
            raise ValueError("无图片输出")
        for index, ref in enumerate(refs):
            src = (output / ref["subfolder"] / ref["filename"]).resolve()
            if ref["type"] != "output" or src.parent != output.resolve() / "HueLoom" / key:
                raise ValueError("输出不属于本次任务")
            ident = f"{key}-{saver}-{index}"
            dest = image_folder / (ident + src.suffix)
            if src.is_file() and not dest.exists():
                src.rename(dest)
            if not dest.is_file() or src.exists():
                raise ValueError("归档冲突")
            c.execute(
                "insert or ignore into art values(?,?,?,'保留',?,?,?,?)",
                (
                    ident,
                    key,
                    str(dest),
                    dest.stat().st_size,
                    encode({"source": str(src)}),
                    digest(dest),
                    now(),
                ),
            )
    c.execute("update jobs set state='完成',detail='' where id=?", (key,))
    manifest(c, key)


def verified_image(row):
    """核验归档文件身份、完整性和实际解码尺寸；不信任远端尺寸。"""
    path = Path(row["path"])
    if (path.is_symlink() or path.stem != row["id"]
            or not path.resolve().is_relative_to(WORKS.resolve())
            or not path.is_file() or path.stat().st_size != row["size"]
            or digest(path) != row["hash"]):
        raise ValueError("归档图片身份或哈希不匹配")
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        image.load()
        return image.size


def finish_upscale(c, key, plan):
    """仅在成功归档事务已提交后覆盖；任何条件不符都保留原图。"""
    independent = plan.get("upscale") is True
    overwrite = plan.get("overwrite_upscale") is True if independent else (
        plan.get("config", {}).get("overwrite_upscale") is True
        and PRE_UPSCALE_SAVER in plan.get("graph", {})
        and plan["config"].get("name") == "Anima"
        and plan["config"]["values"].get("2189/switch") is True
    )
    if not overwrite:
        return
    if c.execute("select state from jobs where id=?", (key,)).fetchone()[0] != "完成":
        return
    saver = "900104" if independent else "775"
    results = c.execute(
        "select * from art where job=? and id like ? order by id", (key, key+"-"+saver+"-%")
    ).fetchall()
    if independent:
        source = c.execute("select * from art where id=?", (plan["origin"],)).fetchone()
        originals = [source] if source else []
    else:
        originals = c.execute("select * from art where job=? and id like ? order by id",
            (key, key+"-"+PRE_UPSCALE_SAVER+"-%")).fetchall()
    if not originals or len(originals) != len(results):
        raise ValueError("放大前后图片数量不一致")
    for original, result in zip(originals, results):
        if not independent and original["id"].rsplit("-", 1)[-1] != result["id"].rsplit("-", 1)[-1]:
            raise ValueError("放大前后图片索引不一致")
        if original["status"] == "已删除" or result["status"] == "已删除":
            raise ValueError("放大前后图片状态已变更")
        before = verified_image(original)
        after = verified_image(result)
        saved = manifest_file(result["job"], Path(result["path"]).parent)
        if not saved.is_file():
            raise ValueError("放大结果尚无归档清单")
        if not any(item["id"] == result["id"] and item["hash"] == result["hash"]
                   and item["path"] == result["path"]
                   for item in json.loads(saved.read_text(encoding="utf8"))["files"]):
            raise ValueError("放大结果与归档清单不一致")
        if not all(b < a for b, a in zip(before, after)):
            raise ValueError("归档图片尺寸没有放大")
    for original in originals:
        decide(c, original["id"], "删除")


def validate_art_removal(c, row, path):
    """Preflight the existing managed-art deletion safeguards."""
    ident = row["id"]
    if (
        path.stat().st_nlink > 1
        or c.execute(
            "select 1 from jobs where state in ('待确认','排队','暂停','运行','提交中','取消中') and json_extract(plan,'$.origin')=?",
            (ident,),
        ).fetchone()
    ):
        raise ValueError("仍有共享引用")
    if c.execute(
        """select 1 from records r,json_each(r.data,'$.images') i
            where kind='release' and i.value=? and r.rev=(select max(rev) from records where id=r.id)
            and not coalesce(json_extract(r.data,'$.archived'),0)""",
        (ident,),
    ).fetchone():
        raise ValueError("作品仍被发布记录引用")
    # Verify the owned metadata before unlinking the image, then remove its row.
    manifest_file(row["job"], path.parent)


def decide(c, ident, action, info=None):
    """保留、标记成片或按文件身份删除，返回释放的逻辑字节数。"""
    row = c.execute("select * from art where id=?", (ident,)).fetchone()
    if not row or row["status"] == "已删除" or action not in ("保留", "成片", "删除", "备注"):
        raise ValueError("验收操作无效")
    path = Path(row["path"])
    if not path.resolve().is_relative_to(WORKS.resolve()) or path.stem != ident or path.is_symlink():
        raise ValueError("拒绝操作非受管文件")
    if digest(path) != row["hash"]:
        raise ValueError("文件已被修改")
    meta = json.loads(row["info"])
    meta.update(info or {})
    released = 0
    if action == "删除":
        validate_art_removal(c, row, path)
        path.unlink()
        released = row["size"]
        c.execute("delete from art where id=?", (ident,))
        manifest(c, row["job"], path.parent)
        return released
    c.execute(
        "update art set status=?,info=? where id=?",
        (row["status"] if action == "备注" else action, encode(meta), ident),
    )
    manifest(c, row["job"])
    return released


def get(endpoint):
    """查询 ComfyUI 接口，保留真实错误。"""
    result = requests.get(URL + endpoint, timeout=15)
    result.raise_for_status()
    return result.json()


def diagnosis(status):
    """提取执行错误的节点及原因，不将整段节点清单作为错误提示。"""
    for event, data in reversed(status["messages"]):
        if event == "execution_error":
            reason = data["exception_message"].strip()
            if data["node_type"] == "Masks Combine Batch" and "non-empty TensorList" in reason:
                reason += "。修复节点未收到蒙版。请核对画面是否包含检测目标，再确认是否调整开关。"
            return f"{data['node_id']} · {data['node_type']} · {reason}"
    return status["status_str"]


def tick():
    """处理一个队列步骤，提交结果不明时保留现场，禁止自动重发。"""
    with db() as c:
        row = c.execute("""select * from jobs where state in ('排队','运行','提交中','取消中')
            and confirmed is not null order by state='排队',rowid limit 1""").fetchone()
    if not row:
        return False
    key = row["id"]
    plan = json.loads(row["plan"])
    try:
        stats = get("/system_stats")["system"]
        args = stats["argv"]
        output = (
            Path(args[args.index("--output-directory") + 1])
            if "--output-directory" in args
            else source("Anima").parents[3] / "output"
        )
        if row["state"] == "取消中" and row["remote"]:
            # ComfyUI's scoped cancellation is atomic against another job starting.
            response = requests.post(URL + "/api/jobs/" + row["remote"] + "/cancel", timeout=10)
            response.raise_for_status()
            if response.json()["cancelled"] is True:
                with db() as c:
                    c.execute("update jobs set state='取消',detail='' where id=? and state='取消中'", (key,))
                if plan.get("publication_upscale"):
                    import douyin_upscale
                    douyin_upscale.cleanup_input(output,key)
                    douyin_upscale.on_terminal(plan)
                return True
            # If completion won the race, keep its output rather than discarding it.
            result = get("/history/" + row["remote"]).get(row["remote"])
            if result is None:
                raise ValueError("未能确认任务取消，请核对 ComfyUI 历史")
            if not result["status"]["completed"] or result["status"]["status_str"] != "success":
                if any(event == "execution_interrupted" for event, _ in result["status"]["messages"]):
                    with db() as c:
                        c.execute("update jobs set state='取消',detail='' where id=?", (key,))
                    if plan.get("publication_upscale"):
                        import douyin_upscale
                        douyin_upscale.cleanup_input(output,key)
                        douyin_upscale.on_terminal(plan)
                    return True
                raise ValueError(diagnosis(result["status"]))
            with db() as c:
                archive(c,key,plan,result,output)
            if plan.get("publication_upscale"):
                import douyin_upscale
                douyin_upscale.cleanup_input(output,key)
        elif row["state"] == "运行":
            result = get("/history/" + row["remote"]).get(row["remote"])
            if result is None:
                queue = get("/queue")
                if not any(i[1] == row["remote"] for i in queue["queue_running"] + queue["queue_pending"]):
                    if not get("/history/" + row["remote"]):
                        raise ValueError("队列和历史均无此任务，请人工核验后操作")
                return True
            if not result["status"]["completed"] or result["status"]["status_str"] != "success":
                raise ValueError(diagnosis(result["status"]))
            with db() as c:
                # Recheck cancellation while holding the transaction lock.
                cancelled = c.execute("select state from jobs where id=?", (key,)).fetchone()[0] == "取消中"
                archive(c, key, plan, result, output)
            try:
                if plan.get("publication_upscale"):
                    import douyin_upscale
                    douyin_upscale.cleanup_input(output,key)
                elif plan.get("upscale"):
                    src = Path(plan["summary"]["source"])
                    link = output / "HueLoom" / key / ("input" + src.suffix)
                    if link.exists() and link.samefile(src):
                        link.unlink()
                if not cancelled:
                    with db() as c:
                        finish_upscale(c, key, plan)
            except (ValueError, KeyError, OSError) as exc:
                # Output was already committed; never discard it or fail unrelated jobs.
                with db() as c:
                    c.execute("update jobs set detail=? where id=?",
                              ("放大完成，覆盖原图未能全部执行：" + str(exc), key))
        elif row["state"] in ("提交中","取消中"):
            # 响应丢失时按受管编号找回真实回执，不重新 POST。
            queue = get("/queue")
            items = queue["queue_running"] + queue["queue_pending"]
            items.extend(h["prompt"] for h in get("/history?max_items=100").values())
            matches = {i[1] for i in items if i[3].get("hueloom") == key}
            if len(matches) != 1:
                raise ValueError("上次提交回执未知，请核对 ComfyUI 历史，禁止重复提交")
            with db() as c:
                c.execute("update jobs set state=case when state='取消中' then state else '运行' end,remote=?,detail='' where id=?", (matches.pop(), key))
        else:
            conf = plan["config"]
            if digest(source(conf["name"])) != conf["version"]:
                raise ValueError("工作流版本已变化")
            if stats["ram_free"] <= 0:
                raise ValueError("无可用内存")
            if plan.get("upscale"):
                row_art = None
                with db() as c:
                    row_art = c.execute("select * from art where id=?", (plan["origin"],)).fetchone()
                folder = output / "HueLoom" / key
                folder.mkdir(parents=True, exist_ok=True)
                if plan.get("publication_upscale"):
                    import douyin_upscale
                    douyin_upscale.stage_input(plan,row_art,folder)
                else:
                    if row_art is None:
                        raise ValueError("放大源图不存在")
                    src = Path(row_art["path"])
                    if row_art["status"] == "已删除" or digest(src) != row_art["hash"]:
                        raise ValueError("放大源图已变更")
                    (folder / ("input" + src.suffix)).hardlink_to(src)
            else:
                check_assets(plan)
            with db() as c:
                if not c.execute(
                    "update jobs set state='提交中' where id=? and state='排队'", (key,)
                ).rowcount:
                    return True
            response = requests.post(
                URL + "/prompt",
                json=dict(prompt=plan["graph"], client_id=CLIENT, extra_data={"hueloom": key}),
                timeout=60,
            )
            if not response.ok:
                raise ValueError(response.text[:1600])
            remote = response.json()["prompt_id"]
            with db() as c:
                c.execute("update jobs set state=case when state='取消中' then state else '运行' end,remote=?,detail='' where id=?", (remote, key))
    except (requests.ConnectionError, requests.Timeout) as exc:
        with db() as c:
            c.execute("update jobs set detail=? where id=?", (str(exc), key))
    except (ValueError, KeyError, OSError, requests.HTTPError) as exc:
        with db() as c:
            # A stale worker snapshot must never pause unrelated queues after
            # the user successfully cancelled a not-yet-submitted job.
            failed = c.execute("update jobs set state='失败',detail=? where id=? and state!='取消'", (str(exc), key)).rowcount
            if failed and not plan.get("publication_upscale"):
                c.execute("update jobs set state='暂停' where state='排队'")
    if plan.get("publication_upscale"):
        # Finalize the durable operation after archive commit, independently of
        # browser presence; an operation error must not mark other jobs failed.
        import douyin_upscale
        douyin_upscale.on_terminal(plan)
    return True


def worker():
    """单个本机服务进程按序处理任务。"""
    while True:
        time.sleep(2 if tick() else 1)
