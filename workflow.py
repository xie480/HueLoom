"""从原生 API 图派生可编辑参数，提交前按卡链重新构造执行摘要。"""

import json
import re
import sys
from copy import deepcopy
from pathlib import Path
from secrets import randbelow

from PIL import Image
import requests

from bridge import HOME, ROOT, URL, digest, source
import anima_cards
import krea_cards

sys.path.append(str(ROOT / "custom_nodes/ComfyUI-EasyUseAnima"))
def _build_advanced_prompts(*args):
    # Only the Anima path requires the user-installed custom node.
    from easyuse_anima.prompt.advanced import _build_advanced_prompts as build
    return build(*args)

# 键来自 checkpoint_cards.js，值是展开子图后的实际 API 输入。
PROFILE = {
    "model": "890:1365/unet_name",
    "steps": "890:905/steps_total",
    "cfg": "890:905/cfg",
    "sampler": "890:905/sampler_name",
    "scheduler": "890:905/scheduler",
    "refine_steps": "890:905/refiner_step",
    "refine_cfg": "1633:1612/cfg",
    "refine_sampler": "1633:1612/sampler_name",
    "refine_scheduler": "1633:1612/scheduler",
    "denoise": "1633:1612/denoise",
    "scale": "1633:1811/scale_by",
    "upscale": "2124/model_name",
    "positive": "2177:2178/value",
    "negative": "2177:2179/value",
    "override_negative": "2177:2181/value",
}
STUDIO = "1945/advanced_fields"
SEEDS = {"Anima": ["890:1864/seed"], "Krea2": ["504/seed", "19/seed"]}
SEED_MODES = frozenset(("random", "default", "custom"))
SAVERS = {"Anima": ["775"], "Krea2": ["512", "515"]}
PRE_UPSCALE_SAVER = "900105"
LOCKED = {
    "Image Saver",
    "SaveImage",
    "PreviewBridge",
    "Civitai Hash Fetcher (Image Saver)",
    "ShowText|pysssss",
    "PromptExpand",
    "TorchCompileModelAdvanced",
}


def mapping(name):
    """返回指定版本图和原节点，源文件变化时要求重扫。"""
    entry = json.loads((HOME / "mapping.json").read_text(encoding="utf8"))[name]
    if entry["version"] != digest(source(name)):
        raise ValueError("工作流已变化，请重新扫描并核对组合")
    nodes = json.loads(source(name).read_bytes())["nodes"]
    return entry, {str(n["id"]): n for n in nodes}


def chain(graph, tail):
    """沿 previous 反查卡片，再恢复执行顺序；拒绝断链或环。"""
    result = []
    while tail:
        node = graph[tail]
        if node["class_type"] != "AnimaLoRACard" or tail in result:
            raise ValueError("LoRA 链异常")
        result.append(tail)
        tail = node["inputs"].get("previous", [None])[0]
    return result[::-1]


def images(props):
    """兼容插件单图与相册属性，返回文件名列表。"""
    return props.get("images") or ([props["image"]] if props.get("image") else [])


def catalog(name, layout=None):
    """返回 GUI 与 CLI 共用的可编辑标量、预设及有序卡片。"""
    entry, nodes = mapping(name)
    graph = entry.get("reference", entry["graph"])
    manager = anima_cards if name == "Anima" else krea_cards
    default_layout = manager.read_default(HOME, entry["version"])
    layout = default_layout if layout is None else layout
    reference_overrides = anima_cards.read_refs(HOME)
    if name == "Anima":
        graph, nodes = anima_cards.effective_graph(graph, nodes, layout)
    else:
        graph = krea_cards.effective_graph(graph, layout)
    values = {}
    groups = {}
    for key, node in graph.items():
        cls = node["class_type"]
        if cls in LOCKED:
            continue
        groups[key] = nodes.get(key, {}).get("title") or cls
        for param, value in node["inputs"].items():
            if isinstance(value, (str, int, float)) and param not in ("expression", "➕ Add Lora"):
                values[key + "/" + param] = value
    cards = []
    presets = []
    if name == "Anima":
        values["reference/enabled"] = entry["defaultReference"]
        for n in nodes.values():
            if n["type"] == "AnimaCheckpointCard":
                props = n["properties"]
                preset = props["preset"]
                presets.append(dict(preset, refs=props.get("examples", {}).get(preset["model"], [])))
        for port in ("main_triggers", "refine"):
            for key in chain(graph, graph["2131"]["inputs"][port][0]):
                props = nodes[key]["properties"]["animaProfiles"]
                file = values[key + "/lora_name"]
                ref_profiles = {name: images(profile) for name, profile in props.items() if images(profile)}
                ref_profiles.update(reference_overrides.get(key, {}))
                cards.append(
                    dict(
                        id=key,
                        group=groups[key].split(" ·")[0],
                        refs=ref_profiles.get(file, []),
                        ref_profiles=ref_profiles,
                        refine=port == "refine",
                    )
                )
        if len(cards) != sum(n["type"] == "AnimaLoRACard" for n in nodes.values()):
            raise ValueError("卡片数量与串联映射不一致")
        for key in [*PROFILE.values(), STUDIO, "2189/switch", "2151:1/value"]:
            if key not in values:
                raise ValueError("缺少映射 " + key)
    else:
        for key in ("535", "536"):
            for port, item in graph[key]["inputs"].items():
                if port.startswith("lora_"):
                    ident = key + "/" + port
                    for field in ("on", "lora", "strength"):
                        values[ident + "/" + field] = item[field]
                    # HueLoom-owned metadata: native rgthree has no trigger input.
                    values[ident + "/trigger_words"] = ""
                    profiles = reference_overrides.get(ident, {})
                    cards.append(dict(id=ident, group="首采" if key == "535" else "二采",
                                      refs=profiles.get(item["lora"], []), ref_profiles=profiles, refine=key == "536"))
    result = dict(
        name=name,
        version=entry["version"],
        values=values,
        groups=groups,
        cards=cards,
        presets=presets,
        profile=PROFILE if presets else {},
    )
    result.update({("anima_layout" if name == "Anima" else "krea_layout"): layout},
                  default_layout=default_layout, display_order=manager.visible_order(cards, layout))
    return result


def imports():
    """导入锁定快照；EXIF 的实际卡片单独保存，不当作锁定配置。"""
    _, nodes = mapping("Anima")
    for node in nodes.values():
        combo = node.get("properties", {}).get("lockedCombo")
        if not combo:
            continue
        refs = []
        for filename in images(combo):
            path = ROOT / "input/anima_combo_examples" / Path(filename).name
            evidence = {}
            if path.is_file():
                with Image.open(path) as im:
                    raw = im.getexif().get(272, "")
                if isinstance(raw, str) and raw.startswith("prompt:"):
                    api = json.loads(raw[7:])
                    evidence = {
                        i: n["inputs"]
                        for i, n in api.items()
                        if n["class_type"]
                        in ("EasyUseAnimaPromptStudioAdvanced", "AnimaLoRACard", "PrimitiveStringMultiline")
                    }
            refs.append(dict(file=filename, evidence=evidence))
        yield dict(
            name=node.get("title", "锁定组合") + " #" + str(node["id"]), cards=combo["cards"], refs=refs
        )


def is_turbo_lora(file):
    """与 Checkpoint 卡片相同的 Turbo 专用 LoRA 文件命名规则。"""
    return bool(re.search(r"(^|[_-])turbo([._-]|$)", Path(file).name, re.I))


def apply_profile(values, preset):
    """按原插件规则应用模型参数及提示词路由。"""
    for field, key in PROFILE.items():
        values[key] = preset[field]
    values["2177:2180/value"] = bool(preset["positive"].strip())


def compatible_values(config, spec):
    """Upgrade only missing Krea2 trigger metadata, never replace archived inputs."""
    values = deepcopy(config["values"])
    if spec["name"] == "Krea2":
        for card in spec["cards"]:
            key = card["id"] + "/trigger_words"
            values.setdefault(key, "")
    return values


def krea_prompt(base, members):
    words = [c["trigger"] for c in members if c["trigger"]]
    return ", ".join(words + ([base] if base.strip() else [])) if words else base


def positive_slot_texts(config):
    """读取旧字符串或命名槽位，仅拼接开启且非空的正文。"""
    slots = config.get("positive_slots", [])
    if not isinstance(slots, list):
        raise ValueError("正向提示词槽位必须为列表")
    texts = []
    for index, slot in enumerate(slots):
        if isinstance(slot, dict) and slot.get("kind") == "anima_library":
            if index != 0 or config.get("name") != "Anima":
                raise ValueError("\u63d0\u793a\u8bcd\u5e93\u69fd\u4f4d\u683c\u5f0f\u65e0\u6548")
        if isinstance(slot, str):
            text, enabled = slot, True
        elif (isinstance(slot, dict) and isinstance(slot.get("name"), str)
              and isinstance(slot.get("text"), str) and type(slot.get("enabled")) is bool):
            text, enabled = slot["text"], slot["enabled"]
        else:
            raise ValueError("正向提示词槽位格式无效")
        if enabled and (text := text.strip(" ,\t\r\n")):
            texts.append(text)
    return texts


def append_positive_slots(base, slots):
    """仅在存在有效槽位时拼接，保留旧配置原文和槽内语法。"""
    if not slots:
        return base
    base = base.strip(" ,\t\r\n")
    return ", ".join(([base] if base else []) + slots)


def with_anima_positive_slots(fields, slots):
    """将槽位编译为原生 General Tags，不修改持久化 Studio 字段。"""
    if not slots:
        return fields
    main = next((f for f in fields if f["pane"] == "positive" and f["label"] == "General Tags" and f["enabled"]), None)
    if main is None:
        # 主字段全部禁用时，槽位仍独立生效；不复活禁用字段的旧文本。
        main = next((f for f in fields if f["pane"] == "positive" and f["label"] == "General Tags"), None)
        if main is None:
            ident = "positive_general_hueloom_slots"
            while any(f.get("id") == ident for f in fields):
                ident += "_"
            main = dict(id=ident, pane="positive", type="general", label="General Tags", height=120,
                        heightMode="auto", pin=False, enabled=True, text="")
            fields.append(main)
        else:
            main.update(enabled=True, text="")
    main["text"] = append_positive_slots(main["text"], slots)
    return fields


def composition_boost_texts(config):
    """An explicit Anima-only pair; old configs and disabled slots add nothing."""
    if "composition_boost" not in config:
        return "", ""
    boost = config["composition_boost"]
    if (config.get("name") != "Anima" or not isinstance(boost, dict)
            or type(boost.get("enabled")) is not bool
            or not isinstance(boost.get("positive"), str)
            or not isinstance(boost.get("negative"), str)):
        raise ValueError("构图强化配置格式无效")
    if not boost["enabled"]:
        return "", ""
    return tuple(boost[key].strip(" ,\t\r\n") for key in ("positive", "negative"))


def with_anima_negative_boost(fields, text):
    """Append to ordinary negative conditioning, never the AMG quality field."""
    ident = "negative_hueloom_composition_boost"
    while any(f.get("id") == ident for f in fields):
        ident += "_"
    fields.append(dict(id=ident, pane="negative", type="general", label="General Tags",
                       height=120, heightMode="auto", pin=False, enabled=True, text=text))


def resolve_generation_seeds(config, values, spec):
    """Freeze selected modes and actual seeds without rewriting old snapshots."""
    keys = SEEDS[spec["name"]]
    modes = config.get("seed_modes")
    resolved = config.get("seed_modes_resolved", False)
    if type(resolved) is not bool:
        raise ValueError("种子冻结状态无效")
    if modes is None and "seed_modes" not in config and not resolved:
        modes = {key: "random" if values[key] is None else "custom" for key in keys}
    if (not isinstance(modes, dict) or set(modes) != set(keys)
            or any(not isinstance(mode,str) or mode not in SEED_MODES for mode in modes.values())):
        raise ValueError("种子模式无效")
    for key, mode in modes.items():
        if not resolved:
            if mode == "random":
                values[key] = randbelow(2**52)
            elif mode == "default":
                values[key] = spec["values"][key]
        value = values[key]
        if type(value) is not int or not 0 <= value < 2**53:
            raise ValueError("种子必须为 0 至 9007199254740991 的整数")
        if mode == "default" and value != spec["values"][key]:
            raise ValueError("默认种子与原工作流不一致")
    config["seed_modes"] = dict(modes)
    config["seed_modes_resolved"] = True


def compile_plan(config, job):
    """编译已选版本与输入；只改 API 副本，不接受客户端传入节点或连接。"""
    config = dict(config)
    slots = positive_slot_texts(config)
    boost_positive, boost_negative = composition_boost_texts(config)
    if boost_positive:
        slots.append(boost_positive)
    if "composition_boost" in config:
        config["composition_boost"] = deepcopy(config["composition_boost"])
    if "positive_slots" in config:
        config["positive_slots"] = deepcopy(config["positive_slots"])
    name = config["name"]
    layout = config.get("anima_layout" if name == "Anima" else "krea_layout", anima_cards.empty_layout())
    spec = catalog(name, layout)
    if config["version"] != spec["version"]:
        raise ValueError("配置版本过期")
    values = compatible_values(config, spec)
    # 早期归档的原图始终旁路参考适配器，按已确认的历史状态迁移。
    if name == "Anima" and "reference/enabled" not in values:
        values["reference/enabled"] = False
        values.update({k: v for k, v in spec["values"].items() if k.startswith("2116/")})
    if values.keys() != spec["values"].keys():
        raise ValueError("参数集合不匹配")
    entry, nodes = mapping(name)
    graph = entry["reference" if values.get("reference/enabled") else "graph"]
    if name == "Anima":
        graph, _ = anima_cards.effective_graph(graph, nodes, layout)
    else:
        graph = krea_cards.effective_graph(graph, layout)
    resolve_generation_seeds(config, values, spec)
    active = []
    if name == "Anima":
        preset = next((p for p in spec["presets"] if p["model"] == values[PROFILE["model"]]), None)
        if preset is None:
            raise ValueError("模型不在当前 Checkpoint 预设中")
        quality = values["2140/value"]
        test = values["2151:1/value"]
        fields = json.loads(values[STUDIO])
        if not test:
            fields = with_anima_positive_slots(fields, slots)
            if boost_negative and not values[PROFILE["override_negative"]]:
                with_anima_negative_boost(fields, boost_negative)
        positive, negative, quality_pos, quality_neg, *_ = _build_advanced_prompts(
            fields,
            values["1945/use_anima_mod_guidance"],
            values["1945/use_negative_anima_mod_guidance"],
            values["1945/pin_trigger_tags_to_front"],
        )
        pos = append_positive_slots(values["2151:2/value"], slots) if test else positive
        neg = values["2151:3/value"] if test else negative
        if values["2177:2180/value"]:
            # The editor keeps a terminal comma, but concatenating model tags
            # must not create a second delimiter at the shared boundary.
            pos = ", ".join(part for part in
                            (pos.rstrip(" ,\t\r\n"), values[PROFILE["positive"]].lstrip(" ,\t\r\n")) if part)
        if values[PROFILE["override_negative"]]:
            neg = append_positive_slots(values[PROFILE["negative"]], [boost_negative]) if boost_negative else values[PROFILE["negative"]]
        elif test and boost_negative:
            neg = append_positive_slots(neg, [boost_negative])
        for card in spec["cards"]:
            key = card["id"] + "/"
            file = values[key + "lora_name"]
            if preset["disable_turbo_lora"] and is_turbo_lora(file):
                values[key + "enabled"] = False
            if values[key + "enabled"] and (not card["refine"] or quality and values["2131/use_refine"]):
                words = values[key + "trigger_words"].replace("\n", ",").split(",")
                active.append(
                    dict(
                        id=card["id"],
                        file=file,
                        strength=values[key + "strength"],
                        refine=card["refine"],
                        trigger=", ".join(w.strip() for w in words if w.strip()),
                    )
                )
        graph["775"]["inputs"].update(path="HueLoom/" + job, filename="original", show_preview=True)
        model = preset["model"]
    else:
        model = values["497:494/unet_name"]
        pos, neg = append_positive_slots(values["537/value"], slots), values["539/value"]
        secondary = values["18/text"]
        for card in spec["cards"]:
            key = card["id"] + "/"
            node, port = card["id"].split("/")
            slot = dict(graph[node]["inputs"][port],
                        on=values[key + "on"], strength=values[key + "strength"])
            words = values[key + "trigger_words"]
            if not isinstance(words, str):
                raise ValueError("LoRA 触发词必须为文本")
            if krea_cards.applies(slot):
                active.append(
                    dict(
                        id=card["id"],
                        file=values[key + "lora"],
                        strength=values[key + "strength"],
                        refine=card["refine"],
                        trigger=", ".join(w.strip() for w in words.replace("\n", ",").split(",") if w.strip()),
                    )
                )
        for saver in SAVERS[name]:
            graph[saver]["inputs"]["filename_prefix"] = f"HueLoom/{job}/{saver}"
    for key, value in values.items():
        default = spec["values"][key]
        if type(value) != type(default) and not ({type(value), type(default)} <= {float, int}):
            raise ValueError("参数类型不匹配 " + key)
        node, *path = key.split("/")
        if name == "Krea2" and key.endswith("/trigger_words"):
            # This is frozen config metadata, not a ComfyUI loader widget.
            continue
        if key == "reference/enabled" or (node not in graph and node in entry.get("reference", {})):
            continue
        if graph[node]["class_type"] == "LoadImage":
            path_value = Path(value)
            if path_value.is_absolute() or ".." in path_value.parts or ":" in value or "[" in value:
                raise ValueError("参考图必须位于 ComfyUI input")
        target = graph[node]["inputs"]
        for segment in path[:-1]:
            target = target[segment]
        target[path[-1]] = value
    words = [c["trigger"] for c in active if c["trigger"] and not c["refine"]]
    all_words = [c["trigger"] for c in active if c["trigger"]]
    if name == "Anima":
        if slots and test:
            graph["2151:2"]["inputs"]["value"] = append_positive_slots(values["2151:2/value"], slots)
        elif not test and (slots or (boost_negative and not values[PROFILE["override_negative"]])):
            graph["1945"]["inputs"]["advanced_fields"] = json.dumps(fields, ensure_ascii=False)
        if boost_negative:
            if values[PROFILE["override_negative"]]:
                graph["2177:2179"]["inputs"]["value"] = neg
            elif test:
                graph["2151:3"]["inputs"]["value"] = neg
    if name == "Anima" and test and values["2177:2180/value"]:
        # A native StringConcatenate node adds the model-positive delimiter.
        graph["2151:2"]["inputs"]["value"] = graph["2151:2"]["inputs"]["value"].rstrip(" ,\t\r\n")
    if name == "Krea2":
        # Two independent model/CLIP loaders: stage 2 is not cumulative.
        pos = krea_prompt(pos, [c for c in active if not c["refine"]])
        secondary = krea_prompt(secondary, [c for c in active if c["refine"]])
        graph["537"]["inputs"]["value"] = pos
        graph["18"]["inputs"]["text"] = secondary
    summary = dict(
        model=model,
        positive=", ".join(words + [pos]) if name == "Anima" else pos,
        negative=neg,
        second=(", ".join(all_words + [pos]) if quality else "") if name == "Anima" else secondary,
        loras=active,
        seeds=[values[k] for k in SEEDS[name]],
    )
    overwrite = config.get("overwrite_upscale", False)
    if type(overwrite) is not bool:
        raise ValueError("覆盖放大前图片必须为布尔值")
    final_upscale = name == "Anima" and values["2189/switch"]
    if overwrite and not final_upscale:
        raise ValueError("仅开启最终放大时可覆盖放大前图片")
    if final_upscale:
        if PRE_UPSCALE_SAVER in graph:
            raise ValueError("放大前保存节点编号冲突")
        graph[PRE_UPSCALE_SAVER] = deepcopy(graph["775"])
        graph[PRE_UPSCALE_SAVER]["inputs"].update(
            filename="pre-upscale", images=graph["2189"]["inputs"]["on_false"]
        )
        graph["775"]["inputs"]["filename"] = "upscaled"
        summary["final_upscale"] = True
        summary["overwrite_upscale"] = overwrite
    if name == "Anima":
        summary["guidance"] = {
            "positive": "" if test else quality_pos,
            "negative": "" if test or values[PROFILE["override_negative"]] else quality_neg,
        }
        summary["switches"] = {
            k: values[k]
            for k in (
                "2140/value",
                "2131/use_refine",
                "2141/value",
                "2142/value",
                "2143/value",
                "2189/switch",
                "2151:1/value",
                "1736:1737/value",
                "reference/enabled",
            )
        }
        summary["sampling"] = {k: values[v] for k, v in PROFILE.items() if k not in ("positive", "negative")}
        summary["size"] = [values["1945/resolution_custom_" + axis] for axis in ("width", "height")]
    else:
        summary["sampling"] = {k: v for k, v in values.items() if k.startswith(("504/", "19/"))}
        summary["size"] = [values["508/width"], values["508/height"]]
    if any(v <= 0 for v in summary["size"]) or any(
        type(v) != int or not 0 <= v < 2**53 for v in summary["seeds"]
    ):
        raise ValueError("尺寸或种子无效")
    return dict(graph=graph, summary=summary, config=dict(config, values=values))


def check_assets(plan):
    """执行前核对模型和 LoRA，禁止缺失时隐式替换。"""
    summary = plan["summary"]
    for folder, names in (
        ("diffusion_models", [summary["model"]]),
        ("loras", [c["file"] for c in summary["loras"]]),
    ):
        files = requests.get(URL + "/models/" + folder, timeout=10).json()
        for name in names:
            if name not in files and [Path(f).name for f in files].count(name) != 1:
                raise ValueError("资源缺失或不唯一 " + name)
