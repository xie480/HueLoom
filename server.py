"""绘序回环 API，浏览器与 Skill 共享同一命令入口。"""

import io
import copy
import base64
import re
import json
import os
import shutil
import socket
import subprocess
import threading
import uuid
from pathlib import Path

import requests
import uvicorn
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image

from bridge import ROOT, scan, HOME, digest, source
from monitor import STEPS, listen
import douyin_prep
import douyin_upscale
import douyin_profile
from delivery import account_args, asset, backup, edited, handoff, sau
from studio import (WORKS, db, decide, encode, get, init, prepare, record, save, transition, worker, cancel_batch,
                    delete_combo, move_combo_category, mutate_combo_category, combo_category)
from workflow import SEEDS, STUDIO, catalog
import workflow
import anima_cards
import krea_cards
import lora_import
import gallery_import
import folder_focus
import discovery
import generation_queue
import batch_tools
import anima_picker
import comic_export
from starlette.concurrency import run_in_threadpool
from comfy_connection import health as comfy_health, recover as comfy_recover, stop_when_idle
from browser_lifecycle import BrowserLifecycle

PORT = 8177
HOST = f"127.0.0.1:{PORT}"
def generation_idle():
    with db() as c:
        return not c.execute(
            "select 1 from jobs where state in ('排队','运行','提交中','取消中') limit 1"
        ).fetchone()


browser_lifecycle = BrowserLifecycle(generation_idle, stop_when_idle)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=browser_lifecycle.lifespan)


@app.websocket("/browser-presence")
async def browser_presence(websocket: WebSocket):
    """Only pages from the actual local workbench may hold a browser session."""
    headers = websocket.headers
    if headers.get("host") != HOST or headers.get("origin") != "http://" + HOST:
        await websocket.close(code=1008)
        return
    if not browser_lifecycle.opened():
        await websocket.close(code=1013)
        return
    try:
        await websocket.accept()
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass
    finally:
        browser_lifecycle.closed()


@app.middleware("http")
async def local(request: Request, call_next):
    """限定回环 Host、写请求来源和内容类型，禁止浏览器缓存图库。"""
    headers = request.headers
    if headers.get("host") != HOST or headers.get("origin", "http://" + HOST) != "http://" + HOST:
        return Response(status_code=403)
    if request.method == "POST" and headers.get("x-hueloom") != "local":
        return Response(status_code=403)
    if request.url.path in ("/api/anima-card-refs", "/api/combo-refs"):
        length = headers.get("content-length")
        if length and (not length.isdigit() or int(length) > 56 * 1024 * 1024):
            return JSONResponse({"error": "参考图请求超过大小限制"}, status_code=413)
    if request.url.path == "/api/douyin-profile-save":
        length = headers.get("content-length")
        if length and (not length.isdigit() or int(length) > 4 * 1024 * 1024 + 4096):
            return JSONResponse({"error": "头像不能超过 3 MB"}, status_code=413)
    if browser_lifecycle.stopping:
        return JSONResponse({"error": "绘序正在安全退出，请重新启动服务"}, status_code=503)
    browser_lifecycle.http_active += 1
    try:
        response = await call_next(request)
    finally:
        browser_lifecycle.http_active -= 1
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; connect-src 'self' ws://{HOST}; frame-ancestors 'none'; object-src 'none'"
        # 漫画编辑器仅用本地 Blob 解码过滤后的 SVG，用 data URL 展示分镜缩略图。
        + ("; img-src 'self' blob: data:" if request.url.path == "/comic.html" else "")
    )
    if request.url.path == "/anima-picker.html":
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; img-src 'self' data: blob: "
            "https://cdn.jsdelivr.net/gh/nregret/AnimaTags-DB@1c4bf5bde9acba5b54396f0bdc9807f09b68bf9c/images/ "
            "https://raw.githubusercontent.com/nregret/AnimaTags-DB/1c4bf5bde9acba5b54396f0bdc9807f09b68bf9c/images/ "
            "https://cdn.jsdelivr.net/gh/nregret/Dressing-doll@main/images/ "
            "https://raw.githubusercontent.com/nregret/Dressing-doll/main/images/ "
            "https://blobs.animadex.net/Outputs/thumbs/; "
            "frame-ancestors 'self'; object-src 'none'; base-uri 'none'; form-action 'none'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Embedder-Policy"] = "credentialless"
    return response


@app.get("/anima-picker/extensions/local/{name}")
def anima_picker_module(name: str):
    return anima_picker.module(name)


@app.get("/anima-tools/{name:path}")
def anima_picker_library(name: str, request: Request):
    return anima_picker.local_library(request, name)


def frozen_preview_loras(plan):
    """Display the actual frozen generation summary, not enabled cards in today's workbench."""
    members = plan.get("summary", {}).get("loras")
    if not isinstance(members, list):
        return None
    config = plan.get("config", {})
    values = config.get("values", {})
    candidates = []
    for key, enabled in values.items():
        if enabled is not True or not key.endswith(("/enabled", "/on")):
            continue
        node, flag = key.rsplit("/", 1)
        filename = values.get(node + ("/lora_name" if flag == "enabled" else "/lora"))
        if filename:
            candidates.append((node, filename, values.get(node + "/strength")))
    result = []
    for member in members:
        if not isinstance(member, dict) or not member.get("file"):
            continue
        ident = member.get("id")
        if not ident:
            matches = [node for node, filename, strength in candidates
                       if filename == member["file"] and strength == member.get("strength")]
            ident = matches[0] if len(matches) == 1 else None
        result.append(dict(member, id=ident))
    return result


def combo_preview_members(data, catalogs):
    """Resolve legacy members without a node id only when the matching source card is unique."""
    members = data.get("cards", [])
    name = data.get("workflow") or "Anima"
    if not members or all(member.get("id") for member in members):
        return members
    if name not in catalogs:
        try:
            spec = catalog(name)
            field = "/lora_name" if name == "Anima" else "/lora"
            catalogs[name] = [(card["id"], spec["values"].get(card["id"] + field)) for card in spec["cards"]]
        except (ValueError, KeyError, OSError, TypeError):
            catalogs[name] = []
    result = []
    for member in members:
        ident = member.get("id")
        if not ident:
            matches = [node for node, filename in catalogs[name] if filename == member.get("file")]
            ident = matches[0] if len(matches) == 1 else None
        result.append(dict(member,id=ident))
    return result


def state(c, light=False):
    """列表只传索引和摘要，详情按需读取。"""
    jobs = []
    for row in c.execute("select * from jobs order by rowid desc"):
        plan = json.loads(row["plan"])
        step = STEPS.get(row["remote"], {})
        stage = plan.get("graph", {}).get(str(step.get("node")), {}).get("class_type", "")
        jobs.append(
            {
                **dict(row),
                "progress": dict(step, stage=stage),
                "plan": {k: v for k, v in plan.items() if k not in ("graph", "config")},
                "workflow": plan.get("config", {}).get("name"),
                "preview_loras": frozen_preview_loras(plan),
            }
        )
    arts = [dict(r, info=json.loads(r["info"])) for r in c.execute("select * from art where status<>? order by rowid desc", ("已删除",))]
    result = dict(jobs=jobs, art=arts, generation_queue=generation_queue.listing(c), **batch_tools.state(c))
    if not light:
        records = []
        catalogs = {}
        previews = {row["id"]: json.loads(row["refs"]) for row in c.execute("select id,refs from combo_previews")}
        seen = set()
        deleted_combos = set()
        categories = [dict(row) for row in c.execute("select * from combo_categories order by rowid")]
        assignments = {row["id"]: row["category_id"] for row in c.execute("select * from combo_category_members")}
        for r in c.execute("select * from records order by rowid desc"):
            data = json.loads(r["data"])
            # 删除标记先于早期版本出现；从可选择的组合库隐藏该编号的所有版本。
            if r["kind"] in ("lora", "full"):
                if data.get("deleted"):
                    deleted_combos.add(r["id"])
                if r["id"] in deleted_combos:
                    continue
            refs = [item["file"] for item in data.pop("refs", [])]
            custom = r["id"] not in seen and r["kind"] in ("full", "lora") and r["id"] in previews
            seen.add(r["id"])
            if custom:
                refs = previews[r["id"]]
            config = data.pop("config", None)
            preview_cards = []
            if r["kind"] == "full" and config:
                data["workflow"] = config["name"]
                values = config["values"]
                for key, enabled in values.items():
                    if key.endswith("/enabled") and enabled is True:
                        card_id = key.rsplit("/", 1)[0]
                        if card_id + "/lora_name" in values:
                            preview_cards.append(dict(id=card_id, file=values[card_id + "/lora_name"]))
                    elif key.endswith("/on") and enabled is True:
                        card_id = key.rsplit("/", 1)[0]
                        if card_id + "/lora" in values:
                            preview_cards.append(dict(id=card_id, file=values[card_id + "/lora"]))
            if r["kind"] == "lora":
                preview_cards = combo_preview_members(data, catalogs)
            item = dict(r, data=data, refs=refs, refs_custom=custom, preview_cards=preview_cards)
            if r["kind"] in ("lora", "full"):
                item["category_id"] = assignments.get(r["id"], "")
            records.append(item)
        result["records"] = records
        result["combo_categories"] = categories
    return result


def batch(c, data, *, frozen=False, batch_id=None):
    """把候选数与逐行分镜拆成同批独立计划，整体确认。"""
    raw_count = data.get("count")
    if raw_count is None or (isinstance(raw_count,str) and not raw_count.strip()):
        count = 1
    elif isinstance(raw_count,bool) or not re.fullmatch(r"[0-9]+", str(raw_count).strip()):
        raise ValueError("生成张数必须为正整数")
    else:
        count = int(raw_count)
    raw_scenes = data.get("scenes") or []
    if not isinstance(raw_scenes, list) or not all(isinstance(scene, str) for scene in raw_scenes):
        raise ValueError("分镜必须是提示词列表")
    scenes = [scene for scene in raw_scenes if scene.strip()] or [None]
    if not 1 <= count * len(scenes) <= 100:
        raise ValueError("每批 1 至 100 张")
    result = []
    batch_id = batch_id or uuid.uuid4().hex
    raw_title = data.get("title")
    if raw_title is not None and not isinstance(raw_title, str):
        raise ValueError("作品标题必须是文本")
    # Generate one stable title for the entire batch, including all storyboard candidates.
    title = (raw_title or "").strip() or ("创作-" + batch_id[:12])
    for scene in scenes:
        config = copy.deepcopy(data["config"])
        values = config["values"]
        if scene:
            # 分镜完整替换当前主正向文本（含附加槽位），保留其他原生字段。
            workflow.positive_slot_texts(config)
            config.pop("positive_slots", None)
            if config["name"] == "Krea2":
                values["537/value"] = scene
            elif values["2151:1/value"]:
                values["2151:2/value"] = scene
            else:
                fields = json.loads(values[STUDIO])
                field = next(
                    f
                    for f in fields
                    if f["enabled"] and f["pane"] == "positive" and f["label"] == "General Tags"
                )
                field["text"] = scene
                values[STUDIO] = encode(fields)
        for _ in range(count):
            key, plan = prepare(
                c, config, title, data.get("topic"), batch_id, data.get("character") or "",
                **({"persist": False} if frozen else {})
            )
            if frozen:
                result.append(dict(id=key, plan=plan))
            else:
                result.append(dict(id=key, summary=plan["summary"], title=plan["title"], group=plan["group"]))
    return result


def workbench_batch(c, data, *, frozen=False, batch_id=None):
    """工作台可见张数控制独立任务，而非隐式 latent 批次。"""
    data = copy.deepcopy(data)
    config = data["config"]
    native_batch = {"Anima":"1736:1987/batch_size","Krea2":"508/batch_size"}.get(config["name"])
    if native_batch in config["values"]:
        config["values"][native_batch] = 1
    return batch(c, data, frozen=frozen, batch_id=batch_id)


def frozen_positive(c, job_id):
    """读取生成时冻结的正向提示词；放大作品沿用原图，不重新编译当前配置。"""
    visited = set()
    while job_id and job_id not in visited:
        visited.add(job_id)
        row = c.execute("select plan from jobs where id=?", (job_id,)).fetchone()
        if not row:
            break
        plan = json.loads(row[0])
        summary = plan.get("summary") or {}
        if not plan.get("upscale"):
            positive = summary.get("positive")
            if isinstance(positive, str):
                return positive
            break
        positive = summary.get("source_positive")
        if isinstance(positive, str):
            return positive
        origin = plan.get("origin")
        if not isinstance(origin, str):
            break
        parent = c.execute("select job from art where id=?", (origin,)).fetchone()
        # 原图已删除时，归档编号仍明确指向已保存的原任务。
        if parent:
            job_id = parent[0]
        elif re.fullmatch(r"[a-f0-9]{32}-[0-9]+-[0-9]+", origin):
            job_id = origin.split("-", 1)[0]
        else:
            break
    raise ValueError("该作品没有可追溯的正向提示词")


def upscale(c, ident, overwrite=False):
    """复用原插件四节点独立放大流程，仅加载用户指定的归档源图。"""
    if type(overwrite) is not bool:
        raise ValueError("覆盖原图必须为布尔值")
    row, path = asset(c, ident)
    original = json.loads(c.execute("select plan from jobs where id=?", (row["job"],)).fetchone()[0])
    if original.get("external_import") or original.get("publication_upscale"):
        raise ValueError("该作品没有可复用的生图配置，请从发布管理放大")
    config = original["config"]
    if config["name"] != "Anima":
        raise ValueError("当前工作流未提供独立放大")
    key, plan = prepare(c, config, original["title"], original["topic"], origin=ident)
    model = config["values"]["2124/model_name"]
    plan["upscale"] = True
    plan["overwrite_upscale"] = overwrite
    plan["summary"] = dict(model=model, source=str(path), operation="独立放大", overwrite_upscale=overwrite)
    try:
        plan["summary"]["source_positive"] = frozen_positive(c, row["job"])
    except ValueError:
        # 历史放大图可能已无法追溯，放大不依赖文本提示词。
        pass
    plan["graph"] = {
        "900101": dict(
            class_type="LoadImage", inputs=dict(image=f"HueLoom/{key}/input{path.suffix} [output]")
        ),
        "900102": dict(class_type="UpscaleModelLoader", inputs=dict(model_name=model)),
        "900103": dict(
            class_type="ImageUpscaleWithModel", inputs=dict(image=["900101", 0], upscale_model=["900102", 0])
        ),
        "900104": dict(
            class_type="SaveImage",
            inputs=dict(images=["900103", 0], filename_prefix=f"HueLoom/{key}/upscaled"),
        ),
    }
    c.execute("update jobs set plan=? where id=?", (encode(plan), key))
    return [dict(id=key, summary=plan["summary"])]


def command(c, op, data):
    """执行单事务命令，所有用户决定都需明确的操作类型。"""
    if op in ("state", "progress"):
        return state(c, op == "progress")
    if op == "record":
        item = record(c, data["id"], data["rev"])
        if item["kind"] in ("full", "lora"):
            item["category_id"] = combo_category(c, item["id"])
        return item
    if op in ("delete-lora-combo", "delete-combo"):
        return delete_combo(c, data.get("id"), data.get("rev"), data.get("confirmed"), only_lora=op=="delete-lora-combo")
    if op == "combo-category":
        return mutate_combo_category(c, data.get("action"), data.get("id"), data.get("name"),
                                     data.get("expected_name"), data.get("confirmed"))
    if op == "combo-category-move":
        return move_combo_category(c, data.get("id"), data.get("rev"), data.get("category_id"), data.get("expected_category"))
    if op == "save":
        if data["kind"] in (douyin_prep.POST, douyin_prep.TEMPLATE, douyin_prep.CUT_TEMPLATE):
            raise ValueError("请从发布管理操作")
        if data["kind"] == "release" and data["data"].get("video"):
            path = (HOME / "videos" / data["data"]["video"]).resolve()
            if path.parent != (HOME / "videos").resolve() or path.suffix.lower() != ".mp4":
                raise ValueError("视频必须在绘序视频目录中")
            data["data"]["videoHash"] = digest(path)
        preview = data.pop("preview", None)
        if preview is not None:
            return save_combo_preview(c, data, preview)
        return save(c, **data)
    if op == "sync":
        return sync_cloud(c, data)
    if op == "candidate-import":
        return discovery.import_candidates(c, data)
    if op == "candidate-list":
        return discovery.list_candidates(c, data)
    if op == "candidate-action":
        return discovery.act(c, data)
    if op == "plan":
        return batch(c, data)
    if op == "generate":
        # Explicit workbench click authorizes the whole frozen batch atomically.
        # Skill and cloud planning still use /plan and separate confirmation.
        if data.get("confirmed") is not True:
            raise ValueError("请先确认生成")
        plans = workbench_batch(c,data)
        for plan in plans:
            transition(c,plan["id"],"确认生成")
        return plans
    if op == "batch-preview":
        return batch_tools.batch_preview(c,data)
    if op == "batch-hide":
        return batch_tools.hide(c,data)
    if op == "batch-preset-manage":
        return batch_tools.manage_preset(c,data)
    if op == "batch-preset-save":
        return batch_tools.save_preset(c,data)
    if op in ("batch-preset-generate","batch-preset-trial"):
        return batch_tools.generate_preset(c,data,lambda payload,key:workbench_batch(c,payload,frozen=True,batch_id=key),lambda:get("/models/loras"),trial=op=="batch-preset-trial")
    if op == "queue-stage":
        return generation_queue.stage(c, data, lambda payload, key:
            workbench_batch(c, payload, frozen=True, batch_id=key))
    if op == "queue-remove":
        return generation_queue.remove(c, data)
    if op == "queue-detail":
        return generation_queue.detail(c, data)
    if op == "queue-remove-request":
        return generation_queue.remove_request(c, data)
    if op == "queue-clear":
        return generation_queue.clear(c, data)
    if op == "queue-start":
        return generation_queue.launch(c, data)
    if op == "cancel-batch":
        return cancel_batch(c,data["batch"])
    if op == "upscale":
        return upscale(c, data["id"], data.get("overwrite", False))
    if op == "positive-prompt":
        row, _ = asset(c, data["id"])
        return {"positive": frozen_positive(c, row["job"])}
    if op == "job":
        row = c.execute("select plan from jobs where id=?", (data["id"],)).fetchone()
        return json.loads(row[0])
    if op == "task":
        for key in data["ids"]:
            transition(c, key, data["action"])
        return data["ids"]

    if op == "edited":
        return edited(c, **data)
    if op == "handoff":
        return handoff(c, **data)
    raise ValueError("未知操作")


def sync_cloud(c, data):
    """按个人页面记录编号去重，仅创建提案或待核对计划，不信任外部确认。"""
    key = data["key"]
    if not re.fullmatch(r"[\w-]{1,120}", key):
        raise ValueError("无效云端编号")
    c.execute("create table if not exists inbox(id text primary key, result text, payload text)")
    known = c.execute("select * from inbox where id=?", (key,)).fetchone()
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False)
    if known:
        if known["payload"] != canonical:
            raise ValueError("同一云端编号的计划已更改，请重新确认")
        return json.loads(known["result"])
    if data["kind"] == "proposal":
        item = data["data"]
        if not item.get("source"):
            raise ValueError("云端线索必须提供来源")
        result = save(c, "proposal", item)
    elif data["kind"] == "plan":
        if not data.get("confirmed_at") or not data["data"].get("topic"):
            raise ValueError("缺少云端确认时间或题材版本")
        result = batch(c, data["data"])
    else:
        raise ValueError("不支持的云端记录")
    c.execute("insert into inbox values(?,?,?)", (key, encode(result), canonical))
    return result


@app.post("/reference")
async def reference(request: Request):
    """验证本机参考图并复制到专用输入目录，永不覆盖已有文件。"""
    raw = await request.body()
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP"):
                return JSONResponse({"error": "只支持 JPEG、PNG 或 WebP"}, 400)
            extension = im.format.lower()
            im.verify()
    except (OSError, SyntaxError, ValueError):
        return JSONResponse({"error": "参考图损坏"}, 400)
    folder = ROOT / "input/HueLoom"
    folder.mkdir(exist_ok=True)
    dest = folder / (uuid.uuid4().hex + "." + extension)
    with dest.open("xb") as stream:
        stream.write(raw)
    return {"image": "HueLoom/" + dest.name}



def anima_configuration(data):
    config = data["config"]
    name = config.get("name")
    if name not in ("Anima", "Krea2"):
        raise ValueError("工作流不支持此操作")
    layout = config.get("anima_layout" if name == "Anima" else "krea_layout", anima_cards.empty_layout())
    spec = catalog(name, layout)
    config = dict(config, values=workflow.compatible_values(config, spec))
    if config.get("version") != spec["version"] or set(config.get("values", {})) != set(spec["values"]):
        raise ValueError("LoRA 配置已变化，请刷新后再编辑")
    return config, spec


def edit_anima_card(data):
    with anima_cards.LOCK:
        config, spec = anima_configuration(data)
        if data.get("default_layout") != spec["default_layout"]:
            raise ValueError("其他工作台已修改布局，请刷新后再编辑")
        action = data["action"]
        file = data.get("file")
        if action == "add" and file not in get("/models/loras"):
            raise ValueError("所选 LoRA 模型不在本机列表中")
        name = config["name"]
        anima = name == "Anima"
        field = "anima_layout" if anima else "krea_layout"
        manager = anima_cards if anima else krea_cards
        layout, changed = manager.edit_layout(spec[field], spec["cards"], action,
            key=data.get("id"), group=data.get("group"), file=file, target=data.get("target"), after=data.get("after", False))
        # Validate both Anima variants; Krea2 catalog validates its native slots.
        if anima:
            entry, nodes = workflow.mapping(name)
            for graph in ("graph", "reference"):
                if graph in entry:
                    anima_cards.effective_graph(entry[graph], nodes, layout)
        new_spec = catalog(name, layout)
        values = {key: config["values"].get(key, default) for key, default in new_spec["values"].items()}
        new_config = dict(name=name, version=spec["version"], values=values, **{field: layout})
        for key in ("seed_modes", "seed_modes_resolved"):
            if key in config:
                new_config[key] = copy.deepcopy(config[key])
        filename = "anima-card-layout.json" if anima else krea_cards.LAYOUT_FILE
        anima_cards.atomic_json(workflow.HOME / filename, {"version": spec["version"], "layout": layout})
        new_spec["default_layout"] = layout
        return {"catalog": new_spec, "config": new_config, "changed": changed}


def gallery_reference_images(ids, c=None):
    """Resolve only real, active artwork IDs and read bounded local image bytes."""
    if not isinstance(ids, list) or not 1 <= len(ids) <= anima_cards.MAX_IMAGES:
        raise ValueError("一次最多选择 20 张图库参考图")
    if any(not isinstance(ident, str) or not ident or len(ident) > 120 for ident in ids):
        raise ValueError("作品标识无效")
    if len(set(ids)) != len(ids):
        raise ValueError("请勿重复选择相同作品")
    if c is None:
        with db() as connection:
            return gallery_reference_images(ids, connection)
    images, total = [], 0
    for ident in ids:
        _, path = asset(c, ident)
        with path.open("rb") as src:
            raw = src.read(anima_cards.MAX_IMAGE_BYTES + 1)
        if not raw or len(raw) > anima_cards.MAX_IMAGE_BYTES:
            raise ValueError("单张图库参考图不得超过 10 MB")
        total += len(raw)
        if total > anima_cards.MAX_TOTAL_BYTES:
            raise ValueError("本批图库参考图不得超过 40 MB")
        images.append(base64.b64encode(raw).decode("ascii"))
    return images


def save_combo_preview(c, data, preview):
    """Save a full combo version and display-only references in one transaction."""
    if data.get("kind") != "full" or data["data"].get("archived"):
        raise ValueError("仅有效完整组合支持保存参考图")
    if not isinstance(preview, dict) or set(preview) != {"expected", "keep", "gallery_ids"}:
        raise ValueError("参考图选择无效")
    key = data.get("key")
    before = []
    if key:
        item = record(c, key, data["rev"])
        saved = c.execute("select refs from combo_previews where id=?", (key,)).fetchone()
        before = json.loads(saved["refs"]) if saved else [x["file"] for x in item["data"].get("refs", [])]
    keep, ids = preview["keep"], preview["gallery_ids"]
    if preview["expected"] != before:
        raise ValueError("参考图已变化，请刷新后再编辑")
    if not isinstance(keep, list) or not isinstance(ids, list) or len(ids) > anima_cards.MAX_IMAGES:
        raise ValueError("参考图选择无效")
    if keep != [x for x in before if x in keep]:
        raise ValueError("只能保留原有参考图")
    encoded = gallery_reference_images(ids, c) if ids else []
    result = save(c, **data)
    refs = anima_cards.mutate_refs(ROOT, "anima_combo_examples", keep, "upload", encoded=encoded) if encoded else keep
    c.execute("insert into combo_previews(id,refs) values(?,?) on conflict(id) do update set refs=excluded.refs",
              (result[0], encode(refs)))
    return result


def edit_anima_card_refs(data):
    with anima_cards.LOCK:
        config, spec = anima_configuration(data)
        key = data["id"]
        anima = config["name"] == "Anima"
        card = next((c for c in spec["cards"] if c["id"] == key and (not anima or not c["refine"])), None)
        if card is None:
            raise ValueError("LoRA 卡片不存在")
        file = config["values"][key + ("/lora_name" if anima else "/lora")]
        if not isinstance(file, str) or not file or len(file) > 500:
            raise ValueError("请先选择有效 LoRA 模型")
        # A reference update must not overwrite a concurrent thumbnail operation.
        before = card["ref_profiles"].get(file, [])
        if data.get("expected") != before:
            raise ValueError("参考图已变化，请刷新后再编辑")
        encoded = data.get("images")
        if "gallery_ids" in data:
            if data["action"] != "upload" or encoded:
                raise ValueError("图库导入仅支持新增参考图")
            encoded = gallery_reference_images(data["gallery_ids"])
        refs = anima_cards.edit_refs(workflow.HOME, ROOT, key, file, before, data["action"],
            target=data.get("target"), encoded=encoded)
        return {"id": key, "file": file, "refs": refs, "catalog": catalog(config["name"], spec["anima_layout" if anima else "krea_layout"])}


def edit_combo_refs(data):
    """Edit only display metadata for the latest active combo, leaving saved configuration immutable."""
    action = data["action"]
    encoded = data.get("images")
    if "gallery_ids" in data:
        if action != "upload" or encoded:
            raise ValueError("图库导入仅支持新增参考图")
        encoded = gallery_reference_images(data["gallery_ids"])
    with db() as c:
        item = record(c, data["id"], data["rev"])
        current = c.execute("select max(rev) from records where id=?", (item["id"],)).fetchone()[0]
        if item["kind"] not in ("full", "lora") or item["rev"] != current or item["data"].get("archived"):
            raise ValueError("只能修改当前有效组合")
        saved = c.execute("select refs from combo_previews where id=?", (item["id"],)).fetchone()
        before = json.loads(saved["refs"]) if saved else [x["file"] for x in item["data"].get("refs", [])]
        if data.get("expected") != before:
            raise ValueError("参考图已变化，请刷新后再编辑")
        refs = anima_cards.mutate_refs(ROOT, "anima_combo_examples", before, action,
                                       target=data.get("target"), encoded=encoded)
        c.execute("insert into combo_previews(id,refs) values(?,?) on conflict(id) do update set refs=excluded.refs",
                  (item["id"], encode(refs)))
        return {"id": item["id"], "rev": item["rev"], "refs": refs}


@app.get("/douyin-preview-avatar")
def douyin_preview_avatar():
    try:
        avatar = douyin_profile.avatar()
        return Response(avatar, media_type="image/png") if avatar else Response(status_code=404)
    except (OSError, ValueError, KeyError):
        return Response(status_code=404)


@app.post("/api/{op}")
def execute(op: str, data: dict):
    """处理本机命令，长耗时 I/O 不持有写事务。"""
    try:
        if op == "douyin-profile":
            return douyin_profile.public()
        if op == "douyin-profile-save":
            return douyin_profile.save(data)
        if op == "douyin":
            if data.get("action") in ("upscale-start", "upscale-status", "upscale-cancel"):
                with db() as c:
                    if data["action"] == "upscale-start":
                        return douyin_upscale.start(c,data,get)
                    return douyin_upscale.status(c,data,cancel=data["action"]=="upscale-cancel")
            return douyin_prep.run(data)
        if op == "folder":
            with db() as c:
                _, path = asset(c, data["id"])
                folder = path.parent.resolve(strict=True)
            folder_focus.open_folder(folder)
            return str(folder)
        if op == "batch-prune":
            return batch_tools.prune(data)
        if op == "batch-clear":
            return batch_tools.prune(data,clear=True)
        if op == "decide":
            # 每个决定独立落库，后续文件失败不会回滚已完成的删除记录。
            released = 0
            before = shutil.disk_usage(WORKS).free if data["action"] == "删除" else None
            for ident in dict.fromkeys(data["ids"]):
                with db() as c:
                    released += decide(c, ident, data["action"], data.get("info"))
            return dict(
                bytes=released,
                freeDelta=shutil.disk_usage(WORKS).free - before if before is not None else None,
            )
        if op == "comfy-status":
            return comfy_health()
        if op == "comfy-start":
            return comfy_recover(data.get("confirmed"), start_only=True)
        if op == "comfy-recover":
            with db() as c:
                busy = c.execute("select count(*) from jobs where state in (?,?,?,?)", ("\u8fd0\u884c", "\u6392\u961f", "\u63d0\u4ea4\u4e2d", "\u53d6\u6d88\u4e2d")).fetchone()[0]
            if busy:
                raise ValueError("\u7ed8\u5e8f\u4ecd\u6709\u8fd0\u884c\u6216\u6392\u961f\u4efb\u52a1\uff0c\u4e3a\u907f\u514d\u4e2d\u65ad\u4e0d\u5141\u8bb8\u91cd\u542f")
            return comfy_recover(data.get("confirmed"))
        if op == "catalog":
            return catalog(data["name"], data.get("anima_layout" if data["name"] == "Anima" else "krea_layout"))
        if op == "anima-card-edit":
            return edit_anima_card(data)
        if op == "gallery-import-select":
            return gallery_import.prepare()
        if op == "gallery-import-confirm":
            return gallery_import.confirm(data.get("token"), data.get("confirmed"))
        if op == "lora-import-select":
            return lora_import.prepare(ROOT)
        if op == "lora-import-confirm":
            return lora_import.confirm(ROOT, data.get("token"), data.get("confirmed"))
        if op == "anima-card-refs":
            return edit_anima_card_refs(data)
        if op == "combo-refs":
            return edit_combo_refs(data)
        if op == "scan":
            scan()
            init()
            return list(SEEDS)
        if op == "assets":
            result = {
                kind: get("/models/" + kind) for kind in ("loras", "diffusion_models", "upscale_models")
            }
            result["images"] = get("/object_info/LoadImage")["LoadImage"]["input"]["required"]["image"][0]
            return result
        if op == "backup":
            return backup()
        if op == "check":
            args = account_args(data["platform"], data["account"])
            return {"exit": sau(args + ["check", "--account", data["account"]])}
        with db() as c:
            return command(c, op, data)
    except (ValueError, KeyError, TypeError, OSError, StopIteration, requests.RequestException, subprocess.SubprocessError, Image.DecompressionBombError) as exc:
        return JSONResponse({"error": str(exc) or "缺少必要字段"}, status_code=400)


@app.get("/comic/gallery")
def comic_gallery():
    """仅返回分镜选择所需的作品标识、标题和状态。"""
    with db() as c:
        return [dict(r) for r in c.execute("""
            select a.id, a.status, json_extract(j.plan,'$.title') title
            from art a join jobs j on j.id=a.job
            where a.status<>'已删除' order by a.rowid desc
        """)]


@app.post("/comic/save/{ident}")
async def comic_save(request: Request, ident: str, expected: str, mode: str, confirmed: bool = False):
    """限量接收合成 PNG，在线程池校验并保存，拒绝客户端路径。"""
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > comic_export.MAX_BYTES:
            return JSONResponse({"error": "合成图过大"}, 413)
        raw.extend(chunk)
    try:
        return await run_in_threadpool(comic_export.save_frame, ident, expected, mode, confirmed, raw)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        return JSONResponse({"error": str(exc)}, 400)


@app.get("/media/{kind}/{ident}")
def media(kind: str, ident: str, thumb: bool = False):
    """本机按需生成内存缩略图，禁止路径穿越与已删除作品回显。"""
    if kind == "art":
        with db() as c:
            try:
                _, path = asset(c, ident)
            except ValueError:
                return Response(status_code=404)
    elif kind in ("anima_cards", "anima_combo_examples", "anima_checkpoint_examples"):
        base = ROOT / "input" / kind
        path = (base / ident).resolve()
        if path.parent != base or path.suffix.lower() not in (".png", ".webp", ".jpg", ".jpeg"):
            return Response(status_code=403)
    else:
        return Response(status_code=404)
    if not path.is_file():
        return Response(status_code=404)
    if not thumb:
        return FileResponse(path)
    buf = io.BytesIO()
    with Image.open(path) as im:
        im.thumbnail((360, 360))
        im.save(buf, format="WEBP", quality=82)
    return Response(buf.getvalue(), media_type="image/webp")


app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))

if __name__ == "__main__":
    # 先独占回环端口，再启动唯一执行器。映射变更时仍允许用户打开页面重扫。
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", PORT))
        mapping_file = HOME / "mapping.json"
        current = (
            mapping_file.exists()
            and source("Anima").exists()
            and (
                json.loads(mapping_file.read_text(encoding="utf8"))["Anima"]["version"]
                == digest(source("Anima"))
            )
        )
        init(import_combos=current)
        threading.Thread(target=listen, daemon=True).start()
        threading.Thread(target=worker, daemon=True).start()
        service = uvicorn.Server(uvicorn.Config(app, access_log=False))
        browser_lifecycle.server = service
        service.run(sockets=[listener])
