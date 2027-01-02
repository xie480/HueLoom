"""Real Chrome against the installed native selector; set HUE_ANIMA_PLUGIN_ROOT to the Comfy root."""
import re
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

                    prompt.fill("main unchanged")
                    page.locator('[data-op="addPositiveSlot"]').click()
                    slot=page.locator('[data-positive-slot="0"]')
                    slot.fill("custom unchanged")
                    library=page.locator("#animaLibraryText")
                    expect(library).to_have_value("")
                    expect(page.locator('[data-library-enabled]')).to_be_checked()
                    expect(page.locator('[data-op="animaPicker"]')).to_have_count(1)
                    expect(page.locator(".anima-library-slot [data-op=removePositiveSlot],.anima-library-slot [data-positive-slot-name]")).to_have_count(0)
                    library.fill("keep existing")
                    page.screenshot(path=str(test_root/"fixed-library-desktop.png"))
                    negative=page.locator('[data-param="2151:3/value"]')
                    negative.fill("negative unchanged")
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(page.locator("#dockQueueClear")).to_be_visible()
                    snapshot_id=api("state")["generation_queue"][0]["id"]
                    frozen=api("queue-detail",{"id":snapshot_id})["requests"]
                    page.locator('[data-op="animaPicker"]').click()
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
                    for _ in range(100):
                        if 0<cards.count()<48:break
                        page.wait_for_timeout(100)
                    print("filtered",cards.count()); assert 0<cards.count()<48
                    cards.first.click()
                    expect(cards.first).to_have_attribute("aria-checked","true")
                    cards.nth(1).click()
                    expect(cards.nth(1)).to_have_attribute("aria-checked","true")
                    page.screenshot(path=str(test_root/"native-picker-desktop.png"))
                    frame.locator('[data-action="apply"]').first.click()
                    expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    value=library.input_value()
                    assert value.startswith("keep existing, ") and len(value)>len("keep existing, "),value
                    page.locator('[data-op="animaPicker"]').click()
                    frame=page.frame_locator(".anima-picker-dialog iframe")
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible()
                    shell_bounds=frame.locator(".anima-sel-shell").bounding_box()
                    overlay_bounds=frame.locator(".anima-sel-overlay").bounding_box()
                    page.mouse.move(shell_bounds["x"]+40,shell_bounds["y"]+20)
                    page.mouse.down()
                    page.mouse.move(overlay_bounds["x"]+2,overlay_bounds["y"]+2,steps=7)
                    page.mouse.up()
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible()
                    page.mouse.click(overlay_bounds["x"]+2,overlay_bounds["y"]+2)
                    expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    assert library.input_value()==value
                    page.locator('[data-op="animaPicker"]').click()
                    frame=page.frame_locator(".anima-picker-dialog iframe")
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible()
                    page.mouse.click(4,4)
                    expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    assert library.input_value()==value
                    # Real native My Tags selection demonstrates dedup/LoRA cleanup and read-only boundary.
                    page.locator('[data-op="animaPicker"]').click()
                    frame=page.frame_locator(".anima-picker-dialog iframe")
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible()
                    frame.locator('[data-action="kind"][data-kind="my_tags"]').click()
                    frame.locator('[data-action="toolbar-tool"]').first.click()
                    nested=frame.locator(".anima-sel-dialog")
                    expect(nested).to_be_visible()
                    card_bounds=nested.locator(".anima-sel-dialog-card").bounding_box()
                    nested_bounds=nested.bounding_box()
                    page.mouse.move(card_bounds["x"]+15,card_bounds["y"]+15)
                    page.mouse.down()
                    page.mouse.move(nested_bounds["x"]+3,nested_bounds["y"]+3,steps=7)
                    page.mouse.up()
                    expect(nested).to_be_visible()
                    page.mouse.click(nested_bounds["x"]+3,nested_bounds["y"]+3)
                    expect(nested).not_to_be_visible()
                    expect(frame.locator(".anima-sel-overlay")).to_be_visible()
                    frame.locator(".anima-sel-card").first.click()
                    frame.locator('[data-action="apply"]').first.click()
                    expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    value=library.input_value()
                    assert value.count("keep existing")==1 and "unique synthetic" in value and "ignore" not in value,value
                    assert prompt.input_value()=="main unchanged," and slot.input_value()=="custom unchanged,"
                    page.locator('[data-op=toggleAnimaLibrary]').click()
                    expect(library).not_to_be_visible()
                    page.locator('[data-library-enabled]').uncheck()
                    page.reload()
                    expect(library).not_to_be_visible()
                    expect(page.locator('[data-library-enabled]')).not_to_be_checked()
                    assert library.input_value()==value
                    page.locator('[data-op=toggleAnimaLibrary]').click()
                    expect(library).to_be_visible()
                    page.locator('[data-op=queueStageOne]').click()
                    expect(page.locator("#dockQueueButton")).to_contain_text("2 组")
                    group=api("state")["generation_queue"][1]
                    disabled=api("queue-detail",{"id":group["id"]})["requests"]
                    assert all("unique synthetic" not in item["prompts"]["positive"] and "custom unchanged" in item["prompts"]["positive"] for item in disabled)
                    # Change workflows without affecting the saved library draft.
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    expect(page.locator('[data-op=animaPicker],#animaLibraryText')).to_have_count(0)
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(0).click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    expect(library).to_have_value(value)
                    expect(page.locator('[data-library-enabled]')).not_to_be_checked()
                    page.locator('[data-library-enabled]').check()
                    page.set_viewport_size({"width":390,"height":844})
                    page.locator('[data-op="animaPicker"]').click()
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
                    assert library.input_value().startswith("keep existing, ") and prompt.input_value()=="main unchanged," and slot.input_value()=="custom unchanged,"
                    assert "forged" not in library.input_value()
                    page.screenshot(path=str(test_root/"fixed-library-mobile.png"))
                    page.set_viewport_size({"width":1440,"height":950})
                    saved=library.input_value()
                    page.locator('[data-op=new][data-key=full]').click()
                    page.locator('#modal [data-keyfield=name]').fill("fixed library synthetic combo")
                    page.locator('#modal [data-op=save]').click()
                    expect(page.locator('.loaded-combo')).to_contain_text("fixed library synthetic combo")
                    page.locator('[data-op=clearAnimaLibrary]').click()
                    expect(library).to_have_value("")
                    page.locator('[data-op=pickCombo]').click()
                    page.locator('[data-combo-search*="fixed library synthetic combo"] [data-op=pickApply]').click()
                    expect(page.locator("#modal")).not_to_be_visible()
                    expect(library).to_have_value("")
                    # Restore the fixture by explicit input for the later native-picker/queue test.
                    library.fill(saved)
                    library.press("Tab")
                    page.locator('[data-library-enabled]').check()
                    expect(library).to_have_value(saved)
                    with patch.object(anima_picker,"ROOT",root/"missing-plugin"):
                        page.locator('[data-op="animaPicker"]').click()
                        frame=page.frame_locator(".anima-picker-dialog iframe")
                        expect(frame.locator("#pickerError")).to_be_visible(timeout=10000)
                        frame.locator("#pickerClose").click()
                        expect(page.locator(".anima-picker-dialog")).to_have_count(0)
                    assert negative.input_value()=="negative unchanged," and api("queue-detail",{"id":snapshot_id})["requests"]==frozen
                    page.locator('[data-op=queueStageOne]').click()
                    expect(page.locator("#dockQueueButton")).to_contain_text("3 组")
                    enabled_group=api("state")["generation_queue"][2]["id"]
                    enabled=api("queue-detail",{"id":enabled_group})["requests"][0]["prompts"]["positive"]
                    assert enabled.startswith("main unchanged, keep existing,") and enabled.endswith("custom unchanged"),enabled
                    # Publish the frozen fixture to its isolated queue only; no worker/Comfy invocation.
                    page.locator('[data-op=generate]').click()
                    expect(page.locator("#dockQueueButton")).to_have_attribute("aria-label",re.compile("0 组"))
                    jobs=api("state")["jobs"]
                    history=next(j for j in jobs if "unique synthetic" in j["plan"]["summary"]["positive"])
                    page.locator('[data-op=clearAnimaLibrary]').click()
                    page.evaluate("id=>action('reuse',id)",history["id"])
                    expect(library).to_have_value(saved)
                    expect(page.locator('[data-library-enabled]')).to_be_checked()
                    assert prompt.input_value()=="main unchanged," and slot.input_value()=="custom unchanged,"
                    assert api("job",{"id":history["id"]})["config"]["positive_slots"][0]["text"]==saved
                    assert external and all(url.startswith(("https://cdn.jsdelivr.net/gh/nregret/", "https://raw.githubusercontent.com/nregret/", "https://blobs.animadex.net/Outputs/thumbs/")) for url in external),set(external)
                    print("native picker OK",len(value),len(slot.input_value()),"errors",errors)
                    assert not errors,errors
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(timeout=10)

if __name__ == "__main__":
    test()
