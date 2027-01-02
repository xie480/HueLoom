"""Composition boost, real browser and isolated fixture only."""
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
                    page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(address+"/") else route.abort())
                    page.goto(address)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator('[data-param="2151:1/value"]').check()
                    prompt=page.locator('[data-param="2151:2/value"]')

                    prompt.fill("main body")
                    negative=page.locator('[data-param="2151:3/value"]')
                    negative.fill("negative body")
                    boost=page.locator(".composition-boost-slot")
                    enable=boost.locator('[data-composition-enabled]')
                    pos=boost.locator('[data-composition-prompt="positive"]')
                    neg=boost.locator('[data-composition-prompt="negative"]')
                    expect(boost).to_have_count(1)
                    expect(enable).not_to_be_checked()
                    expect(pos).not_to_be_visible()
                    boost.locator('[data-op="toggleCompositionBoost"]').click()
                    expect(pos).to_have_value("dynamic composition, dynamic angle, perspective, depth of field, dramatic lighting,")
                    expect(neg).to_have_value("symmetry,")
                    page.locator('[data-op="addPositiveSlot"]').click()
                    extra=page.locator('[data-positive-slot="0"]')
                    extra.fill("ordinary slot")
                    page.locator('#animaLibraryText').fill("library tags")
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(page.locator("#dockQueueButton")).to_contain_text("1 组")
                    first_id=api("state")["generation_queue"][0]["id"]
                    first=api("queue-detail",{"id":first_id})["requests"]
                    assert "dynamic composition" not in first[0]["prompts"]["positive"]
                    assert "symmetry" not in first[0]["prompts"]["negative"]
                    pos.fill("impact positive")
                    neg.fill("impact negative")
                    enable.check()
                    page.reload()
                    expect(enable).to_be_checked()
                    expect(pos).to_have_value("impact positive,")
                    expect(neg).to_have_value("impact negative,")
                    assert prompt.input_value()=="main body," and negative.input_value()=="negative body,"
                    assert extra.input_value()=="ordinary slot," and page.locator('#animaLibraryText').input_value()=="library tags,"
                    boost.scroll_into_view_if_needed()
                    page.screenshot(path=str(test_root/"composition-boost-desktop.png"))
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(page.locator("#dockQueueButton")).to_contain_text("2 组")
                    second_id=api("state")["generation_queue"][1]["id"]
                    second=api("queue-detail",{"id":second_id})["requests"][0]
                    assert "main body, library tags, ordinary slot, impact positive" in second["prompts"]["positive"],second
                    assert "negative body, impact negative" in second["prompts"]["negative"],second
                    assert api("queue-detail",{"id":first_id})["requests"]==first
                    page.locator('[data-op=new][data-key=full]').click()
                    page.locator('#modal [data-keyfield=name]').fill("synthetic boost combo")
                    page.locator('#modal [data-op=save]').click()
                    expect(page.locator('.loaded-combo')).to_contain_text("synthetic boost combo")
                    pos.fill("other positive")
                    neg.fill("other negative")
                    enable.uncheck()
                    extra.fill("other slot")
                    page.locator('#animaLibraryText').fill("other library")
                    page.locator('[data-op="togglePositiveSlot"]').click()
                    page.locator('[data-op="toggleAnimaLibrary"]').click()
                    boost.locator('[data-op="toggleCompositionBoost"]').click()
                    page.locator('[data-op=pickCombo]').click()
                    page.locator('[data-combo-search*="synthetic boost combo"] [data-op=pickApply]').click()
                    expect(pos).not_to_be_visible()
                    expect(extra).not_to_be_visible()
                    expect(page.locator('#animaLibraryText')).not_to_be_visible()
                    page.locator('[data-op="togglePositiveSlot"]').click()
                    page.locator('[data-op="toggleAnimaLibrary"]').click()
                    boost.locator('[data-op="toggleCompositionBoost"]').click()
                    expect(extra).to_have_value("other slot,")
                    expect(page.locator('#animaLibraryText')).to_have_value("other library,")
                    expect(pos).to_have_value("other positive,")
                    expect(neg).to_have_value("other negative,")
                    expect(enable).not_to_be_checked()
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    expect(boost).to_have_count(0)
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(0).click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    expect(pos).to_have_value("other positive,")
                    expect(enable).not_to_be_checked()
                    page.set_viewport_size({"width":390,"height":844})
                    boost.scroll_into_view_if_needed()
                    page.screenshot(path=str(test_root/"composition-boost-mobile.png"))
                    assert boost.evaluate("n=>n.getBoundingClientRect().width<=innerWidth")
                    page.set_viewport_size({"width":1440,"height":950})
                    page.locator('[data-op="generate"]').click()
                    expect(page.locator("#dockQueueButton")).to_have_attribute("aria-label",re.compile("0 组"))
                    jobs=api("state")["jobs"]
                    history=next(j for j in jobs if "impact positive" in j["plan"]["summary"]["positive"])
                    enable.uncheck()
                    page.evaluate("id=>action('reuse',id)",history["id"])
                    expect(enable).to_be_checked()
                    assert api("job",{"id":history["id"]})["config"]["composition_boost"]=={"enabled":True,"positive":"impact positive,","negative":"impact negative,"}
                    assert not errors,errors
                    print("composition boost Chrome: defaults/off, edit/on, persistence, combined prompts, saved combo, Krea isolation, narrow, historical replay")
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(timeout=10)

if __name__=="__main__":
    test()
