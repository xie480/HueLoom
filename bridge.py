"""仅在扫描时使用隔离浏览器，交给已安装的扩展展开子图。"""

import hashlib
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

HOME = Path(os.getenv("HUE_HOME", r"D:\AIStudio\HueLoom"))
ROOT = Path(os.getenv("COMFY_ROOT", r"E:\AI\ComfyUI_windows_portable\ComfyUI"))
URL = "http://127.0.0.1:8188"
FILES = {
    "Anima": os.getenv("HUE_ANIMA_WORKFLOW", "anima_AIO_comic_v1 (turbo) - LoRA Cards + Refine V2.json"),
    "Krea2": os.getenv("HUE_KREA2_WORKFLOW", "Krea2_V2.2_Q4_8GB_Refine.json"),
}


def source(name):
    """按工作流名返回只读源文件路径。"""
    base = (ROOT / "user/default/workflows").resolve()
    path = (base / FILES[name]).resolve()
    if path.parent != base or path.suffix.lower() != ".json":
        raise ValueError("Workflow must be a JSON filename in the configured workflows directory")
    return path


def digest(path):
    """计算文件内容版本，避免仅凭文件名复用旧映射。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scan():
    """调用真实 graphToPrompt 生成两份 API 图，失败时不替换缓存。"""
    HOME.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", args=["--disable-gpu"])
        page = browser.new_page()
        # 只允许本机查询，禁止前端自动保存和提交任务。
        page.route("**/*", guard)
        page.goto(URL, wait_until="domcontentloaded")
        page.wait_for_function("window.app?.graph && window.app?.canvas", timeout=90000)
        page.wait_for_timeout(3500)
        data = {}
        for name in FILES:
            path = source(name)
            version = digest(path)
            raw = json.loads(path.read_bytes())
            result = page.evaluate(
                """async graph => {
              await app.loadGraphData(graph, true, false, 'HueLoom-inspect.json')
              const {output} = await app.graphToPrompt()
              const graphs = {graph:output}
              const adapter = app.graph._nodes.find(n=>n.type==='AnimaRefAdapter')
              if(adapter) {
                const initial=adapter.mode
                adapter.mode=0
                graphs.reference=(await app.graphToPrompt()).output
                adapter.mode=initial
                graphs.defaultReference=initial===0
                if(initial===0) {
                  adapter.mode=4
                  graphs.graph=(await app.graphToPrompt()).output
                  adapter.mode=initial
                }
              }
              return graphs
            }""",
                raw,
            )
            print(name, len(result["graph"]), flush=True)
            if not result["graph"] or version != digest(path):
                raise ValueError("工作流为空或扫描期间发生变化")
            data[name] = dict(version=version, **result)
        browser.close()
        temp = HOME / "mapping.tmp"
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        temp.replace(HOME / "mapping.json")


def guard(route):
    """拦截外部访问与写请求，不将画布提交到 ComfyUI。"""
    req = route.request
    if req.url.startswith(URL + "/") and req.method == "GET":
        route.continue_()
    else:
        route.abort()


if __name__ == "__main__":
    scan()
