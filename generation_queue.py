"""本机待生成快照队列；用户确认后原子提交。"""
import hashlib
import json
import re
import uuid

from studio import encode, now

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
                loras=first["summary"]["loras"], prompts=prompts, stamp=stamp)


def listing(c):
    # 高频 progress 轮询仅取紧凑摘要，不反复解析大型冻结工作流。
    setup(c)
    return [json.loads(row[0]) for row in c.execute(
        "SELECT preview FROM generation_snapshots WHERE state='draft' ORDER BY rowid")]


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
    stamp = now()
    c.execute("INSERT INTO generation_snapshots VALUES(?,?,'draft',?,?,?,null)",
              (key, fingerprint, encode(plans), encode(view(key, plans, stamp)), stamp))
    return dict(id=key, state="draft", count=len(plans), replay=False)


def remove(c, data):
    """只移除尚未生成的指定快照，保留编号防止迟到请求复活。"""
    if data.get("confirmed") is not True:
        raise ValueError("请确认移除待生成快照")
    key = snapshot_id(data["id"])
    setup(c)
    if not c.execute("UPDATE generation_snapshots SET state='removed',plans='[]',preview='{}' WHERE id=? AND state='draft'",
                     (key,)).rowcount:
        raise ValueError("快照已变化，请刷新队列")
    return key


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
            return [dict(id=job) for row in ordered for job in json.loads(row["plans"])]
        raise ValueError("待生成队列已发生变化，请刷新后重新确认")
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
        c.execute("UPDATE generation_snapshots SET state='launched',plans=?,preview='{}',launched_batch=? WHERE id=?",
                  (encode(job_ids), launch_id, row["id"]))
    return result
