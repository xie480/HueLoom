"""Krea2 native rgthree slots, independent of the Anima topology.

The original GUI graph is read-only. Dynamic slots are real native loader
inputs in the effective API graph; neither sampler nor model/CLIP links change.
"""
from copy import deepcopy
import re
import time

import anima_cards

GROUPS = {"首采": "535", "二采": "536"}
CLASS = "Power Lora Loader (rgthree)"
LAYOUT_FILE = "krea-card-layout.json"


def read_default(home, version):
    data = anima_cards.read_json(home / LAYOUT_FILE, {})
    return data["layout"] if data.get("version") == version else anima_cards.empty_layout()


def ports(graph):
    result = {}
    for group, node in GROUPS.items():
        loader = graph.get(node, {})
        if loader.get("class_type") != CLASS:
            raise ValueError("Krea2 LoRA 加载器不兼容")
        for port, value in loader["inputs"].items():
            if port.startswith("lora_"):
                if not re.fullmatch(r"lora_[1-9][0-9]*", port) or not isinstance(value, dict) or not {"on", "lora", "strength"} <= value.keys():
                    raise ValueError("Krea2 LoRA 项不兼容")
                result[node + "/" + port] = group
    return result


def effective_graph(graph, layout):
    base = ports(graph)
    if not isinstance(layout, dict) or set(layout) != set(anima_cards.EMPTY):
        raise ValueError("Krea2 LoRA 布局无效")
    added, removed, order = (layout[k] for k in ("added", "removed", "order"))
    if not all(isinstance(x, list) for x in (added, removed, order)) or len(added) > 200:
        raise ValueError("Krea2 LoRA 布局无效")
    if any(not isinstance(k, str) or k not in base for k in removed) or len(set(removed)) != len(removed):
        raise ValueError("Krea2 LoRA 删除项无效")
    seen = set(base)
    for item in added:
        if not isinstance(item, dict) or set(item) != {"id", "group", "file"}:
            raise ValueError("Krea2 LoRA 新增项无效")
        key, group, file = item["id"], item["group"], item["file"]
        if not isinstance(group, str) or group not in GROUPS or not isinstance(key, str) or not re.fullmatch(GROUPS[group] + r"/lora_[1-9][0-9]{12,18}", key) or key in seen:
            raise ValueError("Krea2 LoRA 编号或分类无效")
        if not isinstance(file, str) or not file or len(file) > 500:
            raise ValueError("Krea2 LoRA 文件无效")
        seen.add(key)
    visible = seen - set(removed)
    if any(not isinstance(k, str) or k not in visible for k in order) or len(set(order)) != len(order):
        raise ValueError("Krea2 LoRA 显示顺序无效")
    result = deepcopy(graph)
    for key in removed:
        node, port = key.split("/")
        del result[node]["inputs"][port]
    for item in added:
        node, port = item["id"].split("/")
        result[node]["inputs"][port] = {"on": False, "lora": item["file"], "strength": 1.0}
    return result


def applies(slot):
    """Match rgthree's actual model/CLIP strength gate (single or split)."""
    strength = slot["strength"]
    clip = slot.get("strengthTwo")
    return slot["on"] is True and (strength != 0 or (clip if clip is not None else strength) != 0)


def visible_order(cards, layout):
    current = [c["id"] for c in cards]
    return [k for k in layout["order"] if k in current] + [k for k in current if k not in layout["order"]]


def edit_layout(layout, cards, action, key=None, group=None, file=None, target=None, after=False):
    result = deepcopy(layout)
    visible = {c["id"]: c for c in cards}
    if action == "add":
        if group not in GROUPS or not isinstance(file, str) or not file:
            raise ValueError("请选择 Krea2 LoRA 分类及模型")
        suffix = max([time.time_ns(), *(int(k.rsplit("_", 1)[1])+1 for k in visible)])
        key = GROUPS[group] + "/lora_" + str(suffix)
        result["added"].append({"id": key, "group": group, "file": file})
        result["order"] = visible_order(cards, layout) + [key]
        return result, key
    if key not in visible:
        raise ValueError("Krea2 LoRA 卡片不存在")
    if action == "delete":
        if any(i["id"] == key for i in result["added"]):
            result["added"] = [i for i in result["added"] if i["id"] != key]
        else:
            result["removed"].append(key)
        result["order"] = [i for i in result["order"] if i != key]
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
