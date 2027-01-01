"""Chrome + 回环 FastAPI，验证 LoRA 删除确认、组合选择器和草稿边界。"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import requests
import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
import studio


def test():
    """仅使用指定合成工作流和独立数据库，不启动生成执行器。"""
    test_root = Path(os.environ["HUE_TEST_ROOT"]).resolve()
    with tempfile.TemporaryDirectory(dir=test_root) as folder, socket.socket() as sock:
        root = Path(folder)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        with (patch.object(studio, "HOME", root),
              patch.object(studio, "DATABASE", root / "studio.sqlite"),
              patch.object(studio, "WORKS", root / "works"),
              patch.object(server, "HOST", f"127.0.0.1:{port}"),
              patch.object(server, "comfy_health", return_value={"state":"offline","can_restart":False}),
              patch.object(server, "get", side_effect=AssertionError("不允许访问真实 ComfyUI"))):
            studio.init(import_combos=False)

            def api(op, data=None):
                """请求独立本机服务，异常立即停止测试。"""
                response = requests.post(address + "/api/" + op, json=data or {},
                                         headers={"X-HueLoom":"local"}, timeout=10)
                response.raise_for_status()
                return response.json()

            service = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port,
                                                     log_level="error", lifespan="off"))
            thread = threading.Thread(target=service.run, kwargs={"sockets":[sock]}, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if service.started:
                        break
                    time.sleep(.1)
                assert service.started
                a, _ = api("save", dict(kind="lora", data=dict(name="Anima待删除", workflow="Anima", cards=[])))
                api("save", dict(kind="lora", key=a, rev=1, data=dict(name="Anima待删除", workflow="Anima", cards=[])))
                k, _ = api("save", dict(kind="lora", data=dict(name="Krea2保留", workflow="Krea2", cards=[])))
                with sync_playwright() as engine:
                    browser = engine.chromium.launch(channel="chrome", headless=True, args=["--disable-gpu"])
                    context = browser.new_context(viewport={"width":1440,"height":900})
                    page = context.new_page()
                    page.set_default_timeout(12000)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(address + "/") else route.abort())
                    page.goto(address)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator('nav [data-key="3"]').click()
                    delete = page.locator(f'[data-op="deleteLoraCombo"][data-key="{a}@2"]')
                    expect(delete).to_be_visible()
                    expect(page.locator(f'[data-op="deleteLoraCombo"][data-key="{a}@1"]')).to_have_count(0)
                    delete.click()
                    expect(page.locator("#hue-dialog-confirm")).to_have_text("确认删除")
                    page.locator("#hue-dialog-cancel").click()
                    expect(delete).to_be_visible()
                    assert {a,k} <= {item["id"] for item in api("state")["records"]}
                    page.locator(f'[data-op="apply"][data-key="{a}@2"]').click()
                    expect(page.locator(".loaded-combo")).to_contain_text("Anima待删除")
                    before = page.evaluate("""()=>JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1')).Anima.config""")
                    page.locator('nav [data-key="3"]').click()
                    delete.click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#toast")).to_have_text("已删除 LoRA 组合")
                    expect(page.locator(f'[data-op="apply"][data-key^="{a}@"]')).to_have_count(0)
                    expect(page.locator(f'[data-op="deleteLoraCombo"][data-key="{k}@1"]')).to_be_visible()
                    page.locator('nav [data-key="0"]').click()
                    expect(page.locator(".loaded-combo")).to_have_count(0)
                    after = page.evaluate("""()=>JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1')).Anima.config""")
                    assert before == after
                    page.locator('[data-op="pickCombo"]').click()
                    expect(page.locator(f'[data-op="pickApply"][data-key^="{a}@"]')).to_have_count(0)
                    page.keyboard.press("Escape")
                    page.reload()
                    page.locator('nav [data-key="3"]').click()
                    expect(page.locator(f'[data-op="deleteLoraCombo"][data-key^="{a}@"]')).to_have_count(0)
                    expect(page.locator(f'[data-op="deleteLoraCombo"][data-key="{k}@1"]')).to_be_visible()
                    page.screenshot(path=str(test_root/"combo-delete-survivor.png"))
                    page.locator(f'[data-op="deleteLoraCombo"][data-key="{k}@1"]').click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#toast")).to_have_text("已删除 LoRA 组合")
                    assert not api("state")["records"]
                    assert not errors, errors
                    browser.close()
                    print("LoRA deletion: Chrome + real loopback API; cancel, both models, all versions, preserved drafts, reload passed")
            finally:
                service.should_exit = True
                thread.join(10)
                assert not thread.is_alive()


if __name__ == "__main__":
    test()
