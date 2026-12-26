"""从原生 API 图派生可编辑参数，提交前按卡链重新构造执行摘要。"""
import json
import re
from copy import deepcopy
from pathlib import Path
from secrets import randbelow

from PIL import Image
import requests

from bridge import HOME, ROOT, URL, digest, source

# 键来自 checkpoint_cards.js，值是展开子图后的实际 API 输入。
PROFILE = {
    "model": "890:1365/unet_name", "steps": "890:905/steps_total",
    "cfg": "890:905/cfg", "sampler": "890:905/sampler_name",
    "scheduler": "890:905/scheduler", "refine_steps": "890:905/refiner_step",
    "refine_cfg": "1633:1612/cfg", "refine_sampler": "1633:1612/sampler_name",
    "refine_scheduler": "1633:1612/scheduler", "denoise": "1633:1612/denoise",
    "scale": "1633:1811/scale_by", "upscale": "2124/model_name",
    "positive": "2177:2178/value", "negative": "2177:2179/value",
    "override_negative": "2177:2181/value",
}
STUDIO = "1945/advanced_fields"
SEEDS = {"Anima": ["890:1864/seed"], "Krea2": ["504/seed", "19/seed"]}
SAVERS = {"Anima": ["775"], "Krea2": ["512", "515"]}
LOCKED = {"Image Saver", "SaveImage", "PreviewBridge", "Civitai Hash Fetcher (Image Saver)",
          "ShowText|pysssss", "PromptExpand", "TorchCompileModelAdvanced"}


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


def catalog(name):
    """返回 GUI 与 CLI 共用的可编辑标量、预设及有序卡片。"""
    entry, nodes = mapping(name)
    graph = entry["graph"]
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
        for n in nodes.values():
            if n["type"] == "AnimaCheckpointCard":
                presets.append(n["properties"]["preset"])
        for port in ("main_triggers", "refine"):
            for key in chain(graph, graph["2131"]["inputs"][port][0]):
                props = nodes[key]["properties"]["animaProfiles"]
                file = values[key + "/lora_name"]
                cards.append(dict(id=key, group=groups[key].split(" ·")[0],
                                  refs=images(props.get(file, {})), refine=port == "refine"))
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
                    cards.append(dict(id=ident, group="首采" if key == "535" else "二采",
                                      refs=[], refine=key == "536"))
    return dict(name=name, version=entry["version"], values=values, groups=groups,
                cards=cards, presets=presets, profile=PROFILE if presets else {})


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
                    evidence = {i: n["inputs"] for i, n in api.items()
                                if n["class_type"] in ("EasyUseAnimaPromptStudioAdvanced",
                                "AnimaLoRACard", "PrimitiveStringMultiline")}
            refs.append(dict(file=filename, evidence=evidence))
        yield dict(name=node.get("title", "锁定组合") + " #" + str(node["id"]),
                   cards=combo["cards"], refs=refs)


def apply_profile(values, preset):
    """按原插件规则应用模型参数及提示词路由。"""
    for field, key in PROFILE.items():
        values[key] = preset[field]
    values["2177:2180/value"] = bool(preset["positive"].strip())


def compile_plan(config, job):
    """编译已选版本与输入；只改 API 副本，不接受客户端传入节点或连接。"""
    name = config["name"]
    spec = catalog(name)
    if config["version"] != spec["version"]:
        raise ValueError("配置版本过期")
    values = deepcopy(config["values"])
    if values.keys() != spec["values"].keys():
        raise ValueError("参数集合不匹配")
    graph = mapping(name)[0]["graph"]
    for key in SEEDS[name]:
        if values[key] is None:
            values[key] = randbelow(2**52)
    active = []
    if name == "Anima":
        preset = next(p for p in spec["presets"] if p["model"] == values[PROFILE["model"]])
        quality = values["2140/value"]
        fields = json.loads(values[STUDIO])
        texts = {}
        for pane in ("positive", "negative"):
            texts[pane] = ", ".join(f["text"].strip() for f in fields if f["enabled"]
                                    and f["pane"] == pane and f["text"].strip()
                                    and not (f["type"] == "quality" and values[
                                        "1945/use_" + ("negative_" if pane == "negative" else "") + "anima_mod_guidance"]))
        test = values["2151:1/value"]
        pos = values["2151:2/value"] if test else texts["positive"]
        neg = values["2151:3/value"] if test else texts["negative"]
        if values["2177:2180/value"]:
            pos += ", " + values[PROFILE["positive"]]
        if values[PROFILE["override_negative"]]:
            neg = values[PROFILE["negative"]]
        for card in spec["cards"]:
            key = card["id"] + "/"
            file = values[key + "lora_name"]
            if preset["disable_turbo_lora"] and re.search(r"(^|[_-])turbo([._-]|$)", Path(file).name, re.I):
                values[key + "enabled"] = False
            if values[key + "enabled"] and (not card["refine"] or quality and values["2131/use_refine"]):
                words = values[key + "trigger_words"].replace("\n", ",").split(",")
                active.append(dict(file=file, strength=values[key + "strength"], refine=card["refine"],
                                   trigger=", ".join(w.strip() for w in words if w.strip())))
        graph["775"]["inputs"].update(path="HueLoom/" + job, filename="original", show_preview=True)
        model = preset["model"]
    else:
        model = values["497:494/unet_name"]
        pos, neg = values["537/value"], values["539/value"]
        for card in spec["cards"]:
            key = card["id"] + "/"
            if values[key + "on"]:
                active.append(dict(file=values[key + "lora"], strength=values[key + "strength"],
                                   refine=card["refine"], trigger=""))
        for saver in SAVERS[name]:
            graph[saver]["inputs"]["filename_prefix"] = f"HueLoom/{job}/{saver}"
    for key, value in values.items():
        default = spec["values"][key]
        if type(value) != type(default) and not ({type(value), type(default)} <= {float, int}):
            raise ValueError("参数类型不匹配 " + key)
        node, *path = key.split("/")
        target = graph[node]["inputs"]
        for segment in path[:-1]:
            target = target[segment]
        target[path[-1]] = value
    words = [c["trigger"] for c in active if c["trigger"] and not c["refine"]]
    all_words = [c["trigger"] for c in active if c["trigger"]]
    summary = dict(model=model, positive=", ".join(words + [pos]), negative=neg,
                   second=", ".join(all_words + [pos]) if name == "Anima" and quality else "",
                   loras=active, seeds=[values[k] for k in SEEDS[name]])
    return dict(graph=graph, summary=summary, config=dict(config, values=values))


def check_assets(plan):
    """执行前核对模型和 LoRA，禁止缺失时隐式替换。"""
    summary = plan["summary"]
    for folder, names in (("diffusion_models", [summary["model"]]),
                          ("loras", [c["file"] for c in summary["loras"]])):
        files = requests.get(URL + "/models/" + folder, timeout=10).json()
        for name in names:
            if name not in files and [Path(f).name for f in files].count(name) != 1:
                raise ValueError("资源缺失或不唯一 " + name)
