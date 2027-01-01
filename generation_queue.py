"""本机待生成快照队列；用户确认后原子提交。"""
import hashlib
import json
import re
import uuid

from studio import encode, now
from workflow import SEEDS

MAX_QUEUE_JOBS = 100


def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS generation_snapshots(
        id TEXT PRIMARY KEY, request_digest TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('draft','launched','removed')),
        plans TEXT NOT NULL, preview TEXT NOT NULL, stamp TEXT NOT NULL, launched_batch TEXT)""")


def snapshot_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("无效快照编号")
    return value


def drafts(c):
    setup(c)
    return c.execute("SELECT * FROM generation_snapshots WHERE state='draft' ORDER BY rowid").fetchall()


def queue_token(entries):
    """按独立请求编号顺序核对快照版本，不读取模型文件或重新编译。"""
    return hashlib.sha256(encode([entry["id"] for entry in entries]).encode("utf8")).hexdigest()


def freeze_lora_names(c, entries):
    """Snapshot presentation metadata separately from the actual generation plan."""
    row = c.execute("""
        SELECT data FROM records r WHERE kind='setting'
        AND rev=(SELECT max(rev) FROM records WHERE id=r.id)
        AND json_extract(data,'$.name')='LoRA 节点命名'
        AND NOT coalesce(json_extract(data,'$.archived'),0)
        ORDER BY rowid DESC LIMIT 1
    """).fetchone()
    aliases = json.loads(row[0]).get("aliases", {}) if row else {}
    if not isinstance(aliases, dict):
        aliases = {}
    for entry in entries:
        plan = entry["plan"]
        workflow = plan["config"]["name"]
        names = []
        for member in plan["summary"]["loras"]:
            selected = plan.get("preset_combo", {})
            alias = (selected.get("name") if selected.get("kind") == "lora" and selected.get("file") == member["file"]
                     else aliases.get(workflow + ":" + str(member.get("id", ""))))
            names.append(alias.strip() if isinstance(alias, str) and alias.strip() else member["file"])
        entry["lora_display_names"] = names


def display_loras(entry):
    members = entry["plan"]["summary"]["loras"]
    names = entry.get("lora_display_names")
    if isinstance(names, list) and len(names) == len(members):
        return [dict(member, display_name=name) if isinstance(name, str) and name.strip() else member
                for member, name in zip(members, names)]
    return members


def view(key, entries, stamp):
    first = entries[0]["plan"]
    prompts = []
    seen = set()
    for entry in entries:
        summary = entry["plan"]["summary"]
        prompt = {key: summary.get(key, "") for key in ("positive", "negative", "second")}
        token = encode(prompt)
        if token not in seen:
            seen.add(token)
            prompts.append(prompt)
    return dict(id=key, title=first["title"], workflow=first["config"]["name"],
                model=first["summary"]["model"], count=len(entries), size=first["summary"]["size"],
                final_upscale=first["summary"].get("final_upscale", False),
                overwrite_upscale=first["config"].get("overwrite_upscale", False),
                loras=display_loras(entries[0]), prompts=prompts, stamp=stamp, token=queue_token(entries))


def listing(c):
    # 高频 progress 轮询仅取紧凑摘要，不反复解析大型冻结工作流。
    setup(c)
    result = []
    for row in c.execute("SELECT id,preview FROM generation_snapshots WHERE state='draft' ORDER BY rowid").fetchall():
        preview = json.loads(row["preview"])
        if "token" not in preview:
            # 旧版草稿在首次读取时仅补摘要令牌，不改变冻结请求。
            entries = json.loads(c.execute("SELECT plans FROM generation_snapshots WHERE id=?", (row["id"],)).fetchone()[0])
            preview["token"] = queue_token(entries)
            c.execute("UPDATE generation_snapshots SET preview=? WHERE id=?", (encode(preview), row["id"]))
        result.append(preview)
    return result


def draft_entries(c, key, token=None):
    """读取指定草稿，令牌用于拒绝已变化的请求列表。"""
    key = snapshot_id(key)
    setup(c)
    row = c.execute("SELECT * FROM generation_snapshots WHERE id=? AND state='draft'", (key,)).fetchone()
    if not row:
        raise ValueError("快照已变化，请刷新队列")
    entries = json.loads(row["plans"])
    if token is not None and token != queue_token(entries):
        raise ValueError("待生成请求已变化，请刷新队列")
    return row, entries


def request_view(entry, index):
    """从冻结计划提取单张可读请求，不传回庞大 API 图。"""
    plan = entry["plan"]
    config, summary = plan["config"], plan["summary"]
    workflow = config["name"]
    modes = config.get("seed_modes") or {}
    seeds = [{"mode":modes.get(key, "unknown"), "value":value}
             for key, value in zip(SEEDS[workflow], summary["seeds"])]
    result = dict(id=entry["id"], order=index, state="draft", count=1,
                  title=plan["title"], workflow=workflow, model=summary["model"], size=summary["size"],
                  loras=display_loras(entry), seeds=seeds,
                  prompts={k:summary.get(k,"") for k in ("positive","negative","second")},
                  final_upscale=summary.get("final_upscale", False),
                  overwrite_upscale=config.get("overwrite_upscale", False))
    return result


def detail(c, data):
    """按需查询一组待生成快照内的全部冻结独立请求。"""
    row, entries = draft_entries(c, data.get("id"))
    return dict(id=row["id"], token=queue_token(entries), state="draft",
                title=entries[0]["plan"]["title"], requests=[request_view(e,i+1) for i,e in enumerate(entries)])



def stage(c, data, freeze):
    """同一请求重复只返回既有快照；编译后冻结实际图、种子、参数。"""
    setup(c)
    key = snapshot_id(data["request_id"])
    payload = {k: v for k, v in data.items() if k != "request_id"}
    fingerprint = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                           allow_nan=False).encode("utf8")).hexdigest()
    existing = c.execute("SELECT * FROM generation_snapshots WHERE id=?", (key,)).fetchone()
    if existing:
        if existing["request_digest"] != fingerprint:
            raise ValueError("同一快照请求内容已变化，请重新加入")
        return dict(id=key, state=existing["state"], replay=True)
    used = sum(row["count"] for row in listing(c))
    plans = freeze(payload, key)
    if not plans or used + len(plans) > MAX_QUEUE_JOBS:
        raise ValueError(f"待生成批次最多 {MAX_QUEUE_JOBS} 项任务")
    freeze_lora_names(c, plans)
    stamp = now()
    c.execute("INSERT INTO generation_snapshots VALUES(?,?,'draft',?,?,?,null)",
              (key, fingerprint, encode(plans), encode(view(key, plans, stamp)), stamp))
    return dict(id=key, state="draft", count=len(plans), replay=False)


def remove(c, data):
    """只移除尚未生成的指定快照，保留编号防止迟到请求复活。"""
    if data.get("confirmed") is not True:
        raise ValueError("请确认移除待生成快照")
    row, _ = draft_entries(c, data.get("id"), data.get("token"))
    if data.get("token") is None and json.loads(row["preview"]).get("token_required"):
        raise ValueError("待生成请求已变化，请刷新队列")
    key = row["id"]
    c.execute("UPDATE generation_snapshots SET state='removed',plans='[]',preview='{}' WHERE id=? AND state='draft'", (key,))
    return key


def remove_request(c, data):
    """只移除当前快照内的一个冻结请求，保留其他请求的精确顺序和配置。"""
    if data.get("confirmed") is not True or not isinstance(data.get("token"), str):
        raise ValueError("请确认移除指定待生成请求")
    row, entries = draft_entries(c, data.get("id"), data["token"])
    target = snapshot_id(data.get("request_id"))
    remaining = [entry for entry in entries if entry["id"] != target]
    if len(remaining) != len(entries) - 1:
        raise ValueError("待生成请求已变化，请刷新队列")
    if not remaining:
        c.execute("UPDATE generation_snapshots SET state='removed',plans='[]',preview='{}' WHERE id=?", (row["id"],))
        return dict(id=row["id"], count=0, state="removed")
    preview = view(row["id"], remaining, row["stamp"])
    # 旧客户端只核对组编号，单项变化后必须刷新并携带请求令牌。
    preview["token_required"] = True
    c.execute("UPDATE generation_snapshots SET plans=?,preview=? WHERE id=?",
              (encode(remaining), encode(preview), row["id"]))
    return dict(id=row["id"], count=len(remaining), state="draft")


def checked_queue(rows, data):
    """核对用户见到的全部快照及请求令牌，拒绝清空或执行其他标签页新加入的内容。"""
    ids, tokens = data.get("ids"), data.get("tokens")
    if ids != [row["id"] for row in rows] or tokens != [queue_token(json.loads(row["plans"])) for row in rows]:
        raise ValueError("待生成队列已发生变化，请刷新后重新确认")


def clear(c, data):
    """一次事务清空已确认的草稿队列，不接触已提交任务。"""
    if data.get("confirmed") is not True:
        raise ValueError("请确认清空待生成请求")
    rows = drafts(c)
    checked_queue(rows, data)
    count = sum(len(json.loads(row["plans"])) for row in rows)
    c.execute("UPDATE generation_snapshots SET state='removed',plans='[]',preview='{}' WHERE state='draft'")
    return dict(groups=len(rows), count=count)


def launch(c, data):
    """按快照/分镜/张数顺序在真实 jobs 尾部插入，不改写既有任务。"""
    if data.get("confirmed") is not True:
        raise ValueError("请确认执行批次队列")
    ids = data["ids"]
    if not isinstance(ids, list) or not ids or len(ids) > MAX_QUEUE_JOBS:
        raise ValueError("待生成快照列表无效")
    ids = [snapshot_id(key) for key in ids]
    if len(set(ids)) != len(ids):
        raise ValueError("快照编号重复")
    rows = drafts(c)
    if ids != [row["id"] for row in rows]:
        ordered = [c.execute("SELECT * FROM generation_snapshots WHERE id=?", (key,)).fetchone()
                   for key in ids]
        if (all(row and row["state"] == "launched" for row in ordered)
                and len({row["launched_batch"] for row in ordered}) == 1
                and ids == [r[0] for r in c.execute(
                    "SELECT id FROM generation_snapshots WHERE launched_batch=? ORDER BY rowid",
                    (ordered[0]["launched_batch"],))]):
            previews = [json.loads(row["preview"]) for row in ordered]
            if ("tokens" in data and data["tokens"] != [p.get("token") for p in previews]
                    or "tokens" not in data and any(p.get("token_required") for p in previews)):
                raise ValueError("待生成队列已发生变化，请刷新后重新确认")
            return [dict(id=job) for row in ordered for job in json.loads(row["plans"])]
        raise ValueError("待生成队列已发生变化，请刷新后重新确认")
    if "tokens" in data:
        checked_queue(rows, data)
    elif any(json.loads(row["preview"]).get("token_required") for row in rows):
        raise ValueError("待生成请求已变化，请刷新后重新确认")
    launch_id = uuid.uuid4().hex
    result = []
    stamp = now()
    for row in rows:
        entries = json.loads(row["plans"])
        job_ids = []
        for entry in entries:
            key, plan = entry["id"], entry["plan"]
            plan = dict(plan, batch=launch_id, queue_snapshot=row["id"])
            c.execute("INSERT INTO jobs VALUES(?,'排队',?,?,null,'',?)",
                      (key, encode(plan), stamp, stamp))
            job_ids.append(key)
            result.append(dict(id=key))
        receipt = dict(token=queue_token(entries), token_required=bool(json.loads(row["preview"]).get("token_required")))
        c.execute("UPDATE generation_snapshots SET state='launched',plans=?,preview=?,launched_batch=? WHERE id=?",
                  (encode(job_ids), encode(receipt), launch_id, row["id"]))
    return result
