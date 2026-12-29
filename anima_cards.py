"""Anima workbench topology and reference metadata. The source workflow is immutable.
Only its effective API graph is rewritten, and saved configs keep their own topology.
"""
from copy import deepcopy
import base64
import hashlib
import io
import json
import os
import re
import threading
import time
from pathlib import Path
from uuid import uuid4
from PIL import Image

STYLE = "画风"
AUX = "画风辅助"
REFINE = "精修"
EMPTY = {"added": [], "removed": [], "order": []}
LOCK = threading.RLock()
MAX_IMAGES = 20
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 40 * 1024 * 1024


def _group(node):
    title = node.get("title", "")
    return AUX if title.startswith(AUX) else REFINE if title.startswith(REFINE) else STYLE


def _chain(graph, tail):
    result = []
    while tail:
        if tail in result or graph.get(tail, {}).get("class_type") != "AnimaLoRACard":
            raise ValueError("Anima LoRA 链异常")
        result.append(tail)
        tail = graph[tail]["inputs"].get("previous", [None])[0]
    return result[::-1]


def empty_layout():
    return deepcopy(EMPTY)


def read_json(path, default):
    if not path.exists():
        return deepcopy(default)
    return json.loads(path.read_text(encoding="utf8"))


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (path.name + "." + uuid4().hex + ".tmp")
    try:
        with tmp.open("x", encoding="utf8") as out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def read_default(home, version):
    stored = read_json(home / "anima-card-layout.json", {})
    if stored.get("version") != version:
        # Keep the previous file, but never apply IDs from a changed source.
        return empty_layout()
    return stored["layout"]


def normalize_layout(layout, graph, nodes):
    if not isinstance(layout, dict) or set(layout) != set(EMPTY):
        raise ValueError("LoRA 布局格式无效")
    added, removed, order = (layout[k] for k in ("added", "removed", "order"))
    if not all(isinstance(x, list) for x in (added, removed, order)) or len(added) > 200:
        raise ValueError("LoRA 布局无效")
    base = {k for k, n in nodes.items() if n["type"] == "AnimaLoRACard" and _group(n) != REFINE}
    if any(not isinstance(x, str) or x not in base for x in removed) or len(set(removed)) != len(removed):
        raise ValueError("不能删除非画风 LoRA 节点或重复节点")
    ids = set()
    for item in added:
        if not isinstance(item, dict) or set(item) != {"id", "group", "file"}:
            raise ValueError("新增 LoRA 节点格式无效")
        key, group, file = (item[k] for k in ("id", "group", "file"))
        if not isinstance(key, str) or not re.fullmatch(r"[1-9][0-9]{12,15}", key) or key in graph or key in nodes or key in ids:
            raise ValueError("新增 LoRA 节点编号冲突")
        if group not in (STYLE, AUX) or not isinstance(file, str) or not file or len(file) > 500:
            raise ValueError("新增 LoRA 分类或文件无效")
        ids.add(key)
    visible = (base - set(removed)) | ids
    if not visible:
        raise ValueError("至少保留一张首采 LoRA 卡片；可关闭其启用开关")
    if any(not isinstance(k, str) or k not in visible for k in order) or len(set(order)) != len(order):
        raise ValueError("LoRA 显示顺序无效")
    return deepcopy(layout)


def effective_graph(graph, nodes, layout):
    """Preserve relative execution order; modify the actual API links, not the DOM."""
    graph = deepcopy(graph)
    nodes = deepcopy(nodes)
    layout = normalize_layout(layout, graph, nodes)
    main = lambda: _chain(graph, graph["2131"]["inputs"]["main_triggers"][0])
    for item in layout["added"]:
        key, group, file = (item[k] for k in ("id", "group", "file"))
        current = main()
        # The original graph puts style before auxiliary. Insert at the group end.
        same = [i for i, c in enumerate(current) if _group(nodes[c]) == group]
        index = same[-1] + 1 if same else (0 if group == STYLE else len(current))
        previous = current[index - 1] if index else None
        successor = current[index] if index < len(current) else None
        inputs = {"enabled": False, "lora_name": file, "strength": 1.0, "trigger_words": ""}
        if previous:
            inputs["previous"] = [previous, 0]
        title = ("画风辅助" if group == AUX else "主生成") + " · LoRA"
        if successor:
            graph[successor]["inputs"]["previous"] = [key, 0]
        else:
            # The old tail fans out to triggers, stack and cards consumers.
            for node in graph.values():
                for port, value in node["inputs"].items():
                    if isinstance(value, list) and len(value) == 2 and value[0] == previous:
                        node["inputs"][port] = [key, value[1]]
        graph[key] = {"class_type": "AnimaLoRACard", "inputs": inputs, "_meta": {"title": title}}
        nodes[key] = {"type": "AnimaLoRACard", "title": title, "properties": {"animaProfiles": {file: {"words": ""}}}}
    # Remove in chain order so any rewired previous always resolves to a live node.
    for key in [c for c in main() if c in layout["removed"]]:
        previous = graph[key]["inputs"].get("previous", [None])[0]
        for node_id, node in graph.items():
            if node_id == key:
                continue
            for port, value in list(node["inputs"].items()):
                if isinstance(value, list) and len(value) == 2 and value[0] == key:
                    if previous:
                        node["inputs"][port] = [previous, value[1]]
                    elif node["class_type"] == "AnimaLoRACard" and port == "previous":
                        del node["inputs"][port]
                    else:
                        raise ValueError("该节点仍有独立输出引用，无法安全删除")
        del graph[key]
        del nodes[key]
    current = main()
    expected = {k for k, n in nodes.items() if n["type"] == "AnimaLoRACard" and _group(n) != REFINE}
    if set(current) != expected:
        raise ValueError("首采 LoRA 链未完整连接")
    for node in graph.values():
        for value in node["inputs"].values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and value[0] in layout["removed"]:
                raise ValueError("删除后仍有悬空 LoRA 连接")
    return graph, nodes


def visible_order(cards, layout):
    current = [c["id"] for c in cards if not c["refine"]]
    current.sort(key=int)
    return [k for k in layout["order"] if k in current] + [k for k in current if k not in layout["order"]]


def edit_layout(layout, cards, action, key=None, group=None, file=None, target=None, after=False):
    """Return a prospective layout; caller validates it against both graphs before persistence."""
    result = deepcopy(layout)
    visible = {c["id"]: c for c in cards if not c["refine"]}
    if action == "add":
        if group not in (STYLE, AUX) or not isinstance(file, str) or not file:
            raise ValueError("请选择 LoRA 模型及分类")
        next_id = str(max([int(time.time()*1000), *(int(k)+1 for k in visible if k.isdigit())]))
        result["added"].append({"id": next_id, "group": group, "file": file})
        result["order"] = visible_order(cards, layout) + [next_id]
        return result, next_id
    if key not in visible:
        raise ValueError("LoRA 卡片不存在")
    if action == "delete":
        if len(visible) < 2:
            raise ValueError("至少保留一张首采 LoRA 卡片")
        if any(c["id"] == key for c in result["added"]):
            result["added"] = [c for c in result["added"] if c["id"] != key]
        else:
            result["removed"].append(key)
        result["order"] = [k for k in result["order"] if k != key]
    elif action == "move":
        if target not in visible or target == key or visible[target]["group"] != visible[key]["group"]:
            raise ValueError("只能在同组内调整显示顺序")
        order = visible_order(cards, layout)
        order.remove(key)
        order.insert(order.index(target) + int(after is True), key)
        result["order"] = order
    else:
        raise ValueError("未知 LoRA 操作")
    return result, key


def read_refs(home):
    return read_json(home / "anima-card-references.json", {})


def _validate_image(encoded):
    if not isinstance(encoded, str) or len(encoded) > ((MAX_IMAGE_BYTES + 2) // 3) * 4:
        raise ValueError("参考图单张不得超过 10 MB")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if not raw or len(raw) > MAX_IMAGE_BYTES:
            raise ValueError("参考图大小无效")
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > 25_000_000:
                raise ValueError("仅支持 JPEG、PNG 或 WebP，最大 2500 万像素")
            suffix = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[im.format]
            im.verify()
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("参考图无效或无法解码") from exc
    return raw, "hue-" + hashlib.sha256(raw).hexdigest() + "." + suffix


def mutate_refs(root, folder_kind, refs, action, target=None, encoded=None):
    """Reference removal unlinks metadata only; never deletes original or uploaded images."""
    refs = list(dict.fromkeys(refs))
    if action in ("upload", "replace"):
        if action == "replace" and (target not in refs or not isinstance(encoded, list) or len(encoded) != 1):
            raise ValueError("\u8bf7\u9009\u62e9\u4e00\u5f20\u5f85\u66ff\u6362\u7684\u53c2\u8003\u56fe")
        if not isinstance(encoded, list) or not 1 <= len(encoded) <= MAX_IMAGES:
            raise ValueError("一次最多选择 20 张参考图")
        if any(not isinstance(x, str) for x in encoded) or sum(len(x) for x in encoded) > ((MAX_TOTAL_BYTES+2)//3)*4:
            raise ValueError("本次参考图不得超过 40 MB")
        checked = [_validate_image(x) for x in encoded]
        if sum(len(raw) for raw,_ in checked) > MAX_TOTAL_BYTES:
            raise ValueError("本次参考图不得超过 40 MB")
        folder = root / "input" / folder_kind
        if folder.resolve() != (root / "input").resolve() / folder_kind:
            raise ValueError("参考图目录异常")
        folder.mkdir(parents=True, exist_ok=True)
        for raw, name in checked:
            dest = folder / name
            if dest.is_symlink():
                raise ValueError("参考图文件异常")
            if dest.exists():
                if hashlib.sha256(dest.read_bytes()).hexdigest() != hashlib.sha256(raw).hexdigest():
                    raise ValueError("参考图同名冲突")
            else:
                with dest.open("xb") as out:
                    out.write(raw)
            if action == "replace":
                refs = list(dict.fromkeys(name if x == target else x for x in refs))
            elif name not in refs:
                refs.append(name)
    elif action == "remove" and target in refs:
        refs.remove(target)
    elif action == "cover" and target in refs:
        refs.remove(target)
        refs.insert(0, target)
    else:
        raise ValueError("参考图操作无效")
    return refs


def edit_refs(home, root, key, file, refs, action, target=None, encoded=None):
    refs = mutate_refs(root, "anima_cards", refs, action, target, encoded)
    data = read_refs(home)
    data.setdefault(key, {})[file] = refs
    atomic_json(home / "anima-card-references.json", data)
    return refs
