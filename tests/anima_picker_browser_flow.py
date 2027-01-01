"""Real Chrome against the installed native selector; set HUE_ANIMA_PLUGIN_ROOT to the Comfy root."""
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

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import server
import studio
import anima_picker
from fastapi.responses import JSONResponse


def test():
    """只运行独立 HTTP 服务和合成数据，绝不启动执行器。"""
    test_root=Path(os.environ["HUE_TEST_ROOT"]).resolve()
    with tempfile.TemporaryDirectory(dir=test_root) as folder,socket.socket() as sock:
        root=Path(folder)
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        address=f"http://127.0.0.1:{port}"
        with (patch.object(studio,"HOME",root),
              patch.object(studio,"DATABASE",root/"studio.sqlite"),
              patch.object(studio,"WORKS",root/"works"),
              patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(anima_picker,"ROOT",Path(os.environ["HUE_ANIMA_PLUGIN_ROOT"])),
              patch.object(anima_picker,"local_library",side_effect=lambda request,name:JSONResponse({} if name=="favorites" else {"path":"","categories":[],"items":[{"id":"synthetic","name":"Synthetic Tags","tags":"keep existing, @ignore_me, <lora:ignore:1>, unique synthetic","path":[],"cover":""}]})),
              patch.object(server,"get",side_effect=AssertionError("不允许访问真实 ComfyUI"))):
            studio.init(import_combos=False)
            def api(op,data=None):
                response=requests.post(address+"/api/"+op,json=data or {},
                                       headers={"X-HueLoom":"local"},timeout=10)
                response.raise_for_status()
                return response.json()
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,
                                                   log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if service.started:break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    context=browser.new_context(viewport={"width":1440,"height":950})
                    page=context.new_page()
                    page.set_default_timeout(15000)
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    external=[]
                    def route_request(route):
                        if route.request.url.startswith(address+"/"):
                            route.continue_()
                        else:
                            external.append(route.request.url)
                            route.abort()
                    page.route("**/*",route_request)
                    page.goto(address)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator('[data-param="2151:1/value"]').check()
                    prompt=page.locator('[data-param="2151:2/value"]')

                    prompt.fill("keep existing")
                    negative=page.locator('[data-param="2151:3/value"]')
                    negative.fill("negative unchanged")
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(page.locator("#dockQueueClear")).to_be_visible()
                    snapshot_id=api("state")["generation_queue"][0]["id"]
                    frozen=api("queue-detail",{"id":snapshot_id})["requests"]
                    page.locator('[data-op="animaPicker"][data-key="main"]').click()
                    frame=page.frame_locator(".anima-picker-dialog iframe")
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible(timeout=25000)
                    expect(frame.locator('[data-action="kind"]')).to_have_count(8)
                    expect(frame.locator('[data-kind="artist"]')).to_have_count(0)
                    print("native tabs:",frame.locator('[data-action="kind"]').all_text_contents())
                    frame.locator('[data-action="kind"][data-kind="pose"]').click()
                    search=frame.locator(".anima-sel-search input")
                    search.fill("sitting")
                    page.wait_for_timeout(300)
                    frame.locator(".anima-sel-card").first.wait_for()
                    cards=frame.locator(".anima-sel-card")
                    print("filtered",cards.count()); assert 0<cards.count()<48
                    cards.first.click()
                    expect(cards.first).to_have_attribute("aria-checked","true")
                    cards.nth(1).click()
                    expect(cards.nth(1)).to_have_attribute("aria-checked","true")
                    page.screenshot(path=str(test_root/"native-picker-desktop.png"))
                    frame.locator('[data-action="apply"]').first.click()
                    expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    value=prompt.input_value()
                    assert value.startswith("keep existing, ") and len(value)>len("keep existing, "),value
                    page.locator('[data-op="animaPicker"][data-key="main"]').click()
                    frame=page.frame_locator(".anima-picker-dialog iframe")
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible()
                    frame.locator('[data-action="close"]').last.click()
                    expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    assert prompt.input_value()==value
                    # Real native My Tags selection demonstrates dedup/LoRA cleanup and read-only boundary.
                    page.locator('[data-op="animaPicker"][data-key="main"]').click()
                    frame=page.frame_locator(".anima-picker-dialog iframe")
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible()
                    frame.locator('[data-action="kind"][data-kind="my_tags"]').click()
                    frame.locator(".anima-sel-card").first.click()
                    frame.locator('[data-action="apply"]').first.click()
                    expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    value=prompt.input_value()
                    assert value.count("keep existing")==1 and "unique synthetic" in value and "ignore" not in value,value
                    page.locator('[data-op="addPositiveSlot"]').click()
                    slot=page.locator('[data-positive-slot="0"]')
                    slot.fill("custom")
                    page.set_viewport_size({"width":390,"height":844})
                    page.locator('[data-op="animaPicker"][data-key="0"]').click()
                    frame=page.frame_locator(".anima-picker-dialog iframe")
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible()
                    # A parent-window forgery cannot apply even with the observed session nonce.
                    page.evaluate("""() => { const frame=document.querySelector('.anima-picker-dialog iframe');window.postMessage({source:'hueloom-anima-picker',nonce:frame.src.split('#')[1],type:'apply',text:'forged'},location.origin) }""")
                    expect(page.locator(".anima-picker-dialog")).to_be_visible()
                    frame.locator('[data-action="kind"][data-kind="pose"]').click()
                    frame.locator(".anima-sel-card").first.click()
                    page.screenshot(path=str(test_root/"native-picker-mobile.png"))
                    frame.locator('[data-action="apply"]').first.click()
                    expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    assert slot.input_value().startswith("custom, ") and prompt.input_value()==value
                    assert "forged" not in slot.input_value()
                    with patch.object(anima_picker,"ROOT",root/"missing-plugin"):
                        page.locator('[data-op="animaPicker"][data-key="0"]').click()
                        frame=page.frame_locator(".anima-picker-dialog iframe")
                        expect(frame.locator("#pickerError")).to_be_visible(timeout=10000)
                        frame.locator("#pickerClose").click()
                        expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    assert negative.input_value()=="negative unchanged," and api("queue-detail",{"id":snapshot_id})["requests"]==frozen
                    assert external and all(url.startswith(("https://cdn.jsdelivr.net/gh/nregret/", "https://raw.githubusercontent.com/nregret/", "https://blobs.animadex.net/Outputs/thumbs/")) for url in external),set(external)
                    print("native picker OK",len(value),len(slot.input_value()),"errors",errors)
                    assert not errors,errors
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(timeout=10)

if __name__ == "__main__":
    test()
