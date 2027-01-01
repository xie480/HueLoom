"""每日云端探索候选的本机收件箱：只处理经用户授权的结构化 JSON。"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import unicodedata
from datetime import date as calendar_date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from studio import encode, now, record, safe_name, save

SCHEMA_VERSION = 2
SUPPORTED_SCHEMA_VERSIONS = (1, SCHEMA_VERSION)
STORY_FORMS = ('单图情境', '多人反应集', '连续小剧场')
GROUPS = (
    "明日方舟", "重返未来1999", "Nikke", "崩坏三", "学院偶像大师", "蔚蓝档案",
    "赛马娘", "MyGO", "Ave Mujica", "FGO", "梦限大", "热门番剧",
)
CATEGORIES = ("小剧场", "精美插画")
STATES = ("pending", "confirmed", "ignored", "deleted")
MAX_PER_GROUP = 3
MAX_CANDIDATES = len(GROUPS) * MAX_PER_GROUP
MAX_PAYLOAD_BYTES = 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}\Z")
# 只保留常见内容身份参数，不扩散跟踪标识或临时访问令牌。
SOURCE_QUERY_KEYS = {"v", "id", "aid", "bvid", "note_id", "item_id", "p", "video_id"}


def setup(c):
    """独立增量表；不改变既有 records、jobs、art 或云端计划 inbox。"""
    # 不使用 executescript，避免它隐式提交现有业务事务。
    c.execute("""
        create table if not exists discovery_runs(
            id text primary key, day text not null, digest text not null,
            coverage text not null, receipt text not null, imported_at text not null)
    """)
    c.execute("""
        create table if not exists discovery_candidates(
            id text primary key, fingerprint text not null unique,
            day text not null, topic_group text not null, category text not null,
            payload text not null,
            status text not null check(status in ('pending','confirmed','ignored','deleted')),
            run_id text not null, stamp text not null, topic_id text, topic_rev integer)
    """)
    c.execute("create index if not exists discovery_by_day on discovery_candidates(day, status, topic_group, category)")
    c.execute("create index if not exists discovery_runs_by_day on discovery_runs(day, imported_at)")


def canonical(obj):
    """计算重放校验摘要，字段顺序不影响同一批次的校验。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def text(value, field, limit, empty=False):
    """约束字符串的类型、长度与控制字符，禁止将任意对象当作说明。"""
    if not isinstance(value, str) or len(value) > limit or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value):
        raise ValueError(f"{field} 文本格式或长度无效")
    value = value.strip()
    if not empty and not value:
        raise ValueError(f"缺少 {field}")
    return value


def fields(value, required, optional=()):
    """只允许公开协议字段，避免传入账号、凭据和任意命令。"""
    if not isinstance(value, dict) or not set(required) <= value.keys() or not value.keys() <= set(required) | set(optional):
        raise ValueError("结构化候选字段无效")
    return value


def ident(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("无效稳定编号")
    return value


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("日期必须为 YYYY-MM-DD")
    return calendar_date.fromisoformat(value).isoformat()


def group(value):
    if value not in GROUPS:
        raise ValueError("不支持的题材群")
    return value


def category(value):
    if value not in CATEGORIES:
        raise ValueError("候选必须属于小剧场或精美插画")
    return value


def public_url(value):
    """只保存公开 HTTPS 来源链接，不进行网络请求或读取用户浏览器。"""
    value = text(value, "来源链接", 2048)
    if any(x.isspace() for x in value) or "\\" in value:
        raise ValueError("来源链接格式无效")
    try:
        parts = urlsplit(value)
        hostname = (parts.hostname or "").lower().rstrip(".").encode("idna").decode("ascii")
        port = parts.port
    except (ValueError, UnicodeError) as exc:
        raise ValueError("来源链接格式无效") from exc
    if (parts.scheme.lower() != "https" or not hostname or "." not in hostname
            or parts.username is not None or parts.password is not None
            or port not in (None, 443) or hostname.endswith((".local", ".internal", ".localhost"))
            or hostname in ("localhost", "localhost.localdomain")):
        raise ValueError("来源必须为公开 HTTPS 原作地址")
    try:
        # IP 字面量不作为可核验的公开作品地址。
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise ValueError("来源必须为公开作品域名")
    if not re.fullmatch(r"[a-z0-9.-]+", hostname):
        raise ValueError("来源域名无效")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
                             if k in SOURCE_QUERY_KEYS))
    path = parts.path.rstrip("/") or "/"
    if path == "/" and not query:
        raise ValueError("来源需要指向具体作品，不是平台首页")
    return urlunsplit(("https", hostname, path, query, ""))


def normalized(value):
    """去除纯格式差异，不把同来源下不同原创意图合并。"""
    return "".join(ch for ch in unicodedata.normalize("NFKC", value).casefold() if ch.isalnum())


def normalize_candidate(item, version=1):
    common = ("id", "group", "category", "title", "summary", "characters", "direction", "source")
    optional = ("persona", "intent_key", "ip")
    if version == 1:
        fields(item, (*common, "panels"), optional)
    elif version == SCHEMA_VERSION:
        required = ("format", "relationships", "conflict") if isinstance(item, dict) and item.get("category") == "小剧场" else ("popularity",)
        fields(item, (*common, "canon", *required), optional)
    else:
        raise ValueError("不支持的探索候选协议版本")
    result = dict(id=ident(item["id"]), group=group(item["group"]), category=category(item["category"]),
                  title=text(item["title"], "原创标题", 160), summary=text(item["summary"], "原创简述", 3000),
                  direction=text(item["direction"], "原创方向", 1200),
                  persona=text(item.get("persona", ""), "代入身份", 160, empty=True))
    result["ip"] = text(item.get("ip", result["group"]), "实际 IP", 160)
    if result["group"] == "热门番剧" and result["ip"] == result["group"]:
        raise ValueError("热门番剧候选必须提供实际番剧 IP")
    if result["category"] == "小剧场" and not result["persona"]:
        raise ValueError("小剧场必须标明用户的第一人称代入身份")
    chars = item["characters"]
    if not isinstance(chars, list) or len(chars) > 12 or (result["category"] == "小剧场" and not chars):
        raise ValueError("角色列表无效")
    result["characters"] = [text(x, "角色", 100) for x in chars]
    # 明确的语义键有助于云端在改标题后保持同一方向的身份；否则用标题和方向。
    if "intent_key" in item:
        result["intent_key"] = text(item["intent_key"], "原创意图稳定键", 160)
    src = fields(item["source"], ("url", "author", "type", "evidence"), ("title", "published_at"))
    result["source"] = dict(url=public_url(src["url"]), author=text(src["author"], "来源作者", 160),
                            type=text(src["type"], "来源形式", 80), evidence=text(src["evidence"], "证据范围", 3000),
                            title=text(src.get("title", ""), "原作标题", 200, empty=True),
                            published_at=text(src.get("published_at", ""), "原作发布时间", 80, empty=True))
    if version == SCHEMA_VERSION:
        # A v2 brief is a premise, not a storyboard or a final model prompt.
        result["schema_version"] = version
        if not result["characters"] or len({normalized(x) for x in result["characters"]}) != len(result["characters"]):
            raise ValueError("需要不重复的角色列表")
        raw_canon = item["canon"]
        if not isinstance(raw_canon, list) or not 1 <= len(raw_canon) <= 8:
            raise ValueError("需要 1–8 项原作设定依据")
        result["canon"] = []
        for entry in raw_canon:
            fields(entry, ("url", "title", "evidence"))
            result["canon"].append(dict(url=public_url(entry["url"]),
                                        title=text(entry["title"], "原作依据标题", 200),
                                        evidence=text(entry["evidence"], "原作设定依据", 3000)))
        if result["category"] == "小剧场":
            if item["format"] not in STORY_FORMS:
                raise ValueError("小剧场形式无效")
            if item["format"] == "多人反应集" and len(result["characters"]) < 2:
                raise ValueError("多人反应集至少需要两名角色")
            result.update(format=item["format"],
                          relationships=text(item["relationships"], "人物关系", 3000),
                          conflict=text(item["conflict"], "核心情绪冲突", 3000))
        else:
            if result["persona"]:
                raise ValueError("精美插画不要求用户代入身份")
            result["popularity"] = text(item["popularity"], "角色人气及热度证据", 3000)
        return result
    panels = item["panels"]
    if not isinstance(panels, list) or not 1 <= len(panels) <= 12:
        raise ValueError("需要 1–12 项分镜或画面描述")
    result["panels"] = []
    for panel in panels:
        fields(panel, ("visual", "caption"))
        result["panels"].append(dict(visual=text(panel["visual"], "画面", 1600),
                                     caption=text(panel["caption"], "原创文案", 800, empty=True)))
    return result


def fingerprint(item):
    intent = item.get("intent_key") or item["title"] + "\n" + item["direction"]
    key = normalized(intent)
    if not key:
        raise ValueError("原创意图不能为空")
    return digest([item["group"], item["ip"], item["category"], item["source"]["url"], key])


def normalize_coverage(raw, candidates):
    """记录真实覆盖结果和不足原因；未说明的群不能被计为已完成。"""
    if not isinstance(raw, list) or len(raw) > len(GROUPS):
        raise ValueError("覆盖记录无效")
    result = {}
    for item in raw:
        fields(item, ("group", "attempted", "note"), ("status",))
        name = group(item["group"])
        if name in result or type(item["attempted"]) is not bool:
            raise ValueError("覆盖群重复或 attempted 无效")
        status = item.get("status", "limited" if item["attempted"] else "not_attempted")
        if status not in ("completed", "limited", "not_attempted") or (status != "not_attempted") != item["attempted"]:
            raise ValueError("覆盖状态与实际检索情况冲突")
        count = sum(c["group"] == name for c in candidates)
        if count and not item["attempted"]:
            raise ValueError("未检索的群不能有候选")
        result[name] = dict(group=name, attempted=item["attempted"], status=status,
                            note=text(item["note"], "检索及限制说明", 1600), count=count, target=MAX_PER_GROUP)
    for name in GROUPS:
        if name not in result:
            count = sum(c["group"] == name for c in candidates)
            result[name] = dict(group=name, attempted=None, status="unreported", note="未提供此群覆盖回执",
                                count=count, target=MAX_PER_GROUP)
    return [result[name] for name in GROUPS]


def import_candidates(c, data):
    """单事务导入一个不可变运行包；只新增待筛选候选，不创建题材或任务。"""
    fields(data, ("schema_version", "run_id", "date", "candidates"), ("coverage",))
    if type(data["schema_version"]) is not int or data["schema_version"] not in SUPPORTED_SCHEMA_VERSIONS:
        raise ValueError("不支持的探索候选协议版本")
    if len(canonical(data).encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise ValueError("探索包超过 1 MB")
    run_id, run_day = ident(data["run_id"]), day(data["date"])
    raw = data["candidates"]
    if not isinstance(raw, list) or len(raw) > MAX_CANDIDATES:
        raise ValueError("每日最多 36 个候选")
    candidates = [normalize_candidate(item, data["schema_version"]) for item in raw]
    ids = [item["id"] for item in candidates]
    if len(set(ids)) != len(ids):
        raise ValueError("同一运行包存在重复候选编号")
    for name in GROUPS:
        if sum(item["group"] == name for item in candidates) > MAX_PER_GROUP:
            raise ValueError(f"{name} 每次最多 3 项候选")
    coverage = normalize_coverage(data.get("coverage", []), candidates)
    run_digest = digest(data)
    setup(c)
    old = c.execute("select digest,receipt from discovery_runs where id=?", (run_id,)).fetchone()
    if old:
        if old["digest"] != run_digest:
            raise ValueError("同一探索运行编号内容已变化；请保留原包，使用新编号")
        return dict(json.loads(old["receipt"]), replay=True)
    stamp, added, duplicates = now(), [], []
    for item in candidates:
        fp = fingerprint(item)
        existing = c.execute("select id,fingerprint,status from discovery_candidates where id=? or fingerprint=?",
                             (item["id"], fp)).fetchall()
        if existing:
            by_id = next((row for row in existing if row["id"] == item["id"]), None)
            if by_id and by_id["fingerprint"] != fp:
                raise ValueError("稳定候选编号已绑定其他原创意图")
            row = by_id or existing[0]
            duplicates.append(dict(id=item["id"], existing_id=row["id"], status=row["status"]))
            continue
        day_count = c.execute("select count(*) from discovery_candidates where day=? and topic_group=?",
                              (run_day, item["group"])).fetchone()[0]
        if day_count >= MAX_PER_GROUP:
            raise ValueError(f"{item['group']} 此探索日已达到 3 项不同候选")
        c.execute("""insert into discovery_candidates
            (id,fingerprint,day,topic_group,category,payload,status,run_id,stamp)
            values(?,?,?,?,?,?,'pending',?,?)""",
                  (item["id"], fp, run_day, item["group"], item["category"], encode(item), run_id, stamp))
        added.append(item["id"])
    receipt = dict(run_id=run_id, date=run_day, imported=len(added), received=len(candidates),
                   duplicates=len(duplicates), added_ids=added, duplicate_items=duplicates, coverage=coverage,
                   coverage_status="completed" if all(x["status"] == "completed" for x in coverage) else "limited",
                   target=MAX_CANDIDATES, replay=False)
    c.execute("insert into discovery_runs values(?,?,?,?,?,?)",
              (run_id, run_day, run_digest, encode(coverage), encode(receipt), stamp))
    return receipt


def list_candidates(c, data):
    """查询指定探索日并提供覆盖/状态计数；空运行也出现在日期列表。"""
    fields(data, (), ("date", "group", "category", "status"))
    setup(c)
    days = [row[0] for row in c.execute("select distinct day from discovery_runs order by day desc")]
    all_dates = data.get("date") == "all"
    selected_day = "all" if all_dates else (day(data["date"]) if data.get("date") else (days[0] if days else None))
    selected_group = group(data["group"]) if data.get("group") else ""
    selected_category = category(data["category"]) if data.get("category") else ""
    status = data.get("status", "pending")
    if status not in (*STATES, "all"):
        raise ValueError("候选状态无效")
    filters, args = ([], []) if all_dates else (["day=?"], [selected_day])
    for col, val in (("topic_group", selected_group), ("category", selected_category)):
        if val:
            filters.append(col + "=?")
            args.append(val)
    where = " and ".join(filters) or "1=1"
    counts = dict.fromkeys(STATES, 0)
    for row in c.execute(f"select status,count(*) from discovery_candidates where {where} group by status", args):
        counts[row[0]] = row[1]
    if status != "all":
        where += " and status=?"
        args.append(status)
    rows = []
    for row in c.execute(f"select * from discovery_candidates where {where} order by day desc, stamp desc, rowid asc", args):
        payload = json.loads(row["payload"])
        rows.append(dict(id=row["id"], date=row["day"], group=row["topic_group"], category=row["category"],
                         data=payload, status=row["status"], run_id=row["run_id"], stamp=row["stamp"],
                         topic=[row["topic_id"], row["topic_rev"]] if row["topic_id"] else None))
    run_filter = "" if all_dates else " where day=?"
    run_args = () if all_dates else (selected_day,)
    runs = [json.loads(row["receipt"]) for row in c.execute(
        "select receipt from discovery_runs" + run_filter + " order by day desc,imported_at desc,rowid desc", run_args)]
    return dict(date=selected_day, dates=days, groups=list(GROUPS), categories=list(CATEGORIES), counts=counts,
                candidates=rows, runs=runs, target=MAX_CANDIDATES)


def act(c, data):
    """显式用户操作；确认题材沿用已有完整组合校验，且与候选状态原子提交。"""
    fields(data, ("id", "action", "confirmed"), ("topic",))
    if data["confirmed"] is not True:
        raise ValueError("请明确确认候选操作")
    ident_value = ident(data["id"])
    action = data["action"]
    if action not in ("ignore", "delete", "confirm", "adopt"):
        raise ValueError("不支持的候选操作")
    if action == "adopt" and "topic" in data:
        raise ValueError("直接采用不需要题材配置")
    setup(c)
    row = c.execute("select * from discovery_candidates where id=?", (ident_value,)).fetchone()
    if not row:
        raise ValueError("候选不存在")
    target = {"ignore": "ignored", "delete": "deleted", "confirm": "confirmed", "adopt": "confirmed"}[action]
    if row["status"] == target:
        return dict(id=ident_value, status=target,
                    topic=[row["topic_id"], row["topic_rev"]] if row["topic_id"] else None)
    if row["status"] != "pending":
        raise ValueError("候选已处理，不能重复确认或修改")
    topic = None
    if action == "confirm":
        raw = fields(data.get("topic"), ("name", "binding"),
                     ("summary", "rules", "standard", "series", "history", "preference", "source"))
        binding = raw["binding"]
        if (not isinstance(binding, list) or len(binding) != 2 or not isinstance(binding[0], str)
                or type(binding[1]) is not int or binding[1] < 1):
            raise ValueError("请选择完整组合版本")
        item = json.loads(row["payload"])
        topic_data = {key: text(raw.get(key, ""), key, 36000 if key == "summary" else 5000, empty=True)
                      for key in ("summary", "rules", "standard", "series", "history", "preference")}
        topic_data.update(name=safe_name(text(raw["name"], "题材名称", 160)), binding=binding,
                          source=item["source"]["url"], discovery_candidate_id=ident_value)
        topic = save(c, "topic", topic_data)
    # 删除仅移除候选内容，保存永久去重指纹、时间、分类及编号；不会删除作品文件。
    c.execute("update discovery_candidates set status=?,payload=?,topic_id=?,topic_rev=? where id=?",
              (target, "{}" if action == "delete" else row["payload"],
               topic[0] if topic else None, topic[1] if topic else None, ident_value))
    return dict(id=ident_value, status=target, topic=topic)
