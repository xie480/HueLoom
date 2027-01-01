"""Real Chrome, empty queue current LoRA identity, synthetic local service only."""
import json,os,socket,sys,tempfile,threading,time,uuid
from pathlib import Path
from unittest.mock import patch
import requests,uvicorn
from PIL import Image
from playwright.sync_api import expect,sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import studio,server,workflow,delivery

def test():
    base=Path(os.environ["HUE_TEST_ROOT"])
    with tempfile.TemporaryDirectory(dir=base) as folder,socket.socket() as sock:
        root=Path(folder);works=root/"works";works.mkdir()
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];addr=f"http://127.0.0.1:{port}"
        inventory=[]
        with (patch.multiple(studio,HOME=root,DATABASE=root/"studio.sqlite",WORKS=works),
              patch.object(delivery,"WORKS",works),patch.object(server,"WORKS",works),patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(server,"get",side_effect=lambda endpoint:inventory if endpoint=='/models/loras' else (_ for _ in ()).throw(AssertionError('No real ComfyUI call')))):
            studio.init(False)
            def api(op,data=None):
                r=requests.post(addr+"/api/"+op,json=data or {},headers={"X-HueLoom":"local"},timeout=10)
                r.raise_for_status();return r.json()
            spec=workflow.catalog("Anima")
            card=next(x for x in spec["cards"] if not x["refine"] and "turbo" not in spec["values"][x["id"]+"/lora_name"].lower())
            key=card["id"];file=spec["values"][key+"/lora_name"];inventory.append(file)
            refine=next(x for x in spec["cards"] if x["refine"] and "turbo" not in spec["values"][x["id"]+"/lora_name"].lower())
            refine_key=refine["id"];refine_file=spec["values"][refine_key+"/lora_name"];inventory.append(refine_file)
            current=dict(id=key,file=file,strength=.25,trigger="trigger_a",enabled=True)
            with studio.db() as c:
                combo=studio.save(c,"lora",dict(name="Synthetic Dock Alpha",workflow="Anima",cards=[current]))
                long_name="Long synthetic combo " + "visual test name "*8
                long_combo=studio.save(c,"lora",dict(name=long_name,workflow="Anima",cards=[current]))
                partial_combo=studio.save(c,"lora",dict(name="Synthetic Dock Partial",workflow="Anima",cards=[current,dict(id=refine_key,file=refine_file,strength=.5,trigger="",enabled=True)]))
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True);thread.start()
            try:
                for _ in range(100):
                    if service.started:break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as e:
                    browser=e.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    page=browser.new_page(viewport={"width":1440,"height":950})
                    page.set_default_timeout(15000)
                    errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                    page.goto(addr)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()

                    dock=page.locator(".generation-dock")
                    button=dock.locator("#dockQueueButton")
                    def choose(name):
                        page.locator('[data-op="pickCombo"]').click()
                        page.locator('[data-combo-search*="'+name.lower()+'"] [data-op="pickApply"]').click()
                    choose("Synthetic Dock Alpha")
                    expect(button).to_contain_text("Synthetic Dock Alpha")
                    assert file in button.get_attribute("title")
                    assert "0 组 / 0 项" in button.get_attribute("aria-label")
                    page.screenshot(path=str(base/"dock-current-lora-desktop.png"))
                    strength=page.locator('[data-param="'+key+'/strength"]')
                    strength.fill("0.5")
                    expect(button).to_contain_text("自定义")
                    assert "Synthetic Dock Alpha" not in button.inner_text()
                    assert "0.5" in button.get_attribute("title")
                    strength.fill("")
                    expect(button).to_contain_text("自定义")
                    strength.fill("0.25")
                    expect(button).to_contain_text("Synthetic Dock Alpha")
                    on=page.locator('[data-param="'+key+'/enabled"]')
                    on.uncheck()
                    expect(button).to_have_text("未启用 LoRA")
                    on.check()
                    expect(button).to_contain_text("Synthetic Dock Alpha")
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(button).to_have_text("待生成快照 · 1 组 / 1 项")
                    strength.fill("0.4")
                    expect(button).to_have_text("待生成快照 · 1 组 / 1 项")
                    dock.locator("#dockQueueClear").click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(button).to_contain_text("自定义")
                    assert api("state")["generation_queue"]==[]
                    choose("Synthetic Dock Partial")
                    page.locator('[data-param="2140/value"]').uncheck()
                    expect(button).to_contain_text("Synthetic Dock Partial")
                    expect(button).to_contain_text("部分生效")
                    assert refine_file not in button.get_attribute("title")
                    page.locator('[data-param="2140/value"]').check()
                    page.locator('[data-param="2131/use_refine"]').check()
                    expect(button).not_to_contain_text("部分生效")
                    assert refine_file in button.get_attribute("title")
                    choose("Long synthetic combo")
                    page.set_viewport_size({"width":390,"height":844})
                    expect(button).to_contain_text("Long synthetic combo")
                    assert button.evaluate("n=>n.scrollWidth>n.clientWidth && n.getBoundingClientRect().right<=innerWidth")
                    assert long_name in button.get_attribute("title")
                    page.screenshot(path=str(base/"dock-current-lora-mobile.png"))
                    page.set_viewport_size({"width":1440,"height":950})
                    page.locator('[data-op=new][data-key=full]').click()
                    page.locator('#modal [data-keyfield=name]').fill("Synthetic Dock Full")
                    page.locator('#modal [data-op=save]').click()
                    expect(page.locator(".loaded-combo")).to_contain_text("Synthetic Dock Full")
                    expect(button).to_contain_text("Synthetic Dock Full")
                    choose("Synthetic Dock Full")
                    expect(button).to_contain_text("Synthetic Dock Full")
                    page.reload()
                    expect(button).to_contain_text("Synthetic Dock Full")
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    assert "Synthetic Dock Full" not in button.inner_text()
                    page.locator('[data-op="off"]').click()
                    expect(button).to_have_text("未启用 LoRA")
                    krea=api("catalog",{"name":"Krea2"})
                    krea_key=krea["cards"][0]["id"]
                    page.locator('[data-param="'+krea_key+'/on"]').check()
                    page.locator('[data-param="'+krea_key+'/strength"]').fill("0.5")
                    expect(button).to_contain_text("自定义")
                    page.locator('[data-param="'+krea_key+'/strength"]').fill("0")
                    expect(button).to_have_text("未启用 LoRA")
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(0).click()
                    expect(button).to_contain_text("Synthetic Dock Full")
                    saved=next(x for x in api("state")["records"] if x["kind"]=="full" and x["data"]["name"]=="Synthetic Dock Full")
                    api("delete-combo",{"id":saved["id"],"rev":saved["rev"],"confirmed":True})
                    page.evaluate("async()=>{await sync();render()}")
                    expect(button).to_contain_text("自定义")
                    assert "Synthetic Dock Full" not in button.inner_text() and file in button.get_attribute("title")
                    assert not errors,errors
                    print("dock: empty/current named, modified, restored, no active, queue priority, refine gates, narrow ellipsis, full combo, reload and Krea")
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(timeout=10)

if __name__=="__main__":
    test()
