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
                long_cards=[x for x in spec["cards"] if not x["refine"] and "turbo" not in spec["values"][x["id"]+"/lora_name"].lower()][:9]
                assert len(long_cards)==9
                long_members=[dict(id=x["id"],file=spec["values"][x["id"]+"/lora_name"],strength=.3,trigger="",enabled=True) for x in long_cards]
                long_aliases=["Synthetic LoRA "+str(i+1)+" : "+"complete long readable label "*4 for i in range(len(long_cards))]
                long_aliases[-1]="长名称测试"+("LongUnbrokenAlias"*8)
                inventory.extend(m["file"] for m in long_members)
                studio.save(c,"setting",dict(name="LoRA 节点命名",aliases={"Anima:"+m["id"]:alias for m,alias in zip(long_members,long_aliases)}))
                long_combo=studio.save(c,"lora",dict(name=long_name,workflow="Anima",cards=long_members))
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
                    drawer=dock.locator("#dockLoraDrawer")
                    rows=drawer.locator("li")
                    expect(button).to_have_attribute("aria-expanded","false")
                    expect(drawer).not_to_be_visible()
                    expect(button).to_contain_text("1 个 LoRA")
                    button.click()
                    expect(button).to_have_attribute("aria-expanded","true")
                    expect(drawer).to_be_visible()
                    expect(rows).to_have_count(1)
                    expect(rows.first).to_have_text(long_aliases[0])
                    page.screenshot(path=str(base/"dock-lora-drawer-desktop.png"))
                    button.click()
                    expect(drawer).not_to_be_visible()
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
                    button.click()
                    expect(drawer).to_be_visible()
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(drawer).not_to_be_visible()
                    expect(button).to_have_text("待生成快照 · 1 组 / 1 项")
                    strength.fill("0.4")
                    expect(button).to_have_text("待生成快照 · 1 组 / 1 项")
                    dock.locator("#dockQueueClear").click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(button).to_contain_text("自定义")
                    expect(button).to_have_attribute("aria-expanded","false")
                    expect(drawer).not_to_be_visible()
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
                    expect(button).to_contain_text("9 个 LoRA")
                    page.screenshot(path=str(base/"dock-lora-drawer-collapsed.png"))
                    button.click()
                    expect(rows).to_have_count(9)
                    page.screenshot(path=str(base/"dock-lora-drawer-desktop-nine.png"))
                    button.click()
                    page.set_viewport_size({"width":390,"height":844})
                    expect(button).to_contain_text("Long synthetic combo")
                    assert button.evaluate("n=>n.scrollWidth<=n.clientWidth+1 && n.getBoundingClientRect().right<=innerWidth")
                    assert long_name.strip() in button.inner_text() and long_name in button.get_attribute("title")
                    expect(button).to_contain_text("9 个 LoRA")
                    button.click()
                    expect(drawer).to_be_visible()
                    expect(rows).to_have_count(9)
                    assert rows.all_text_contents()==long_aliases
                    assert drawer.evaluate("n=>n.scrollHeight>n.clientHeight && n.scrollWidth<=n.clientWidth+1")
                    assert rows.last.evaluate("n=>{n.scrollIntoView({block:'nearest'});const r=n.getBoundingClientRect(),d=n.closest('#dockLoraDrawer').getBoundingClientRect();return r.bottom<=d.bottom+2}")
                    assert dock.locator('[data-op=generate]').evaluate("n=>{const r=n.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}")
                    scroll_before=drawer.evaluate("n=>n.scrollTop")
                    page.wait_for_timeout(2500)
                    expect(drawer).to_be_visible()
                    assert abs(drawer.evaluate("n=>n.scrollTop")-scroll_before)<2
                    page.screenshot(path=str(base/"dock-lora-drawer-mobile.png"))
                    # Updating a real active toggle keeps drawer open and synchronizes all rows.
                    page.locator('[data-param="'+long_members[-1]["id"]+'/enabled"]').uncheck()
                    expect(rows).to_have_count(8)
                    expect(button).to_contain_text("自定义")
                    expect(drawer).to_be_visible()
                    page.locator('[data-param="'+long_members[-1]["id"]+'/enabled"]').check()
                    expect(rows).to_have_count(9)
                    expect(button).to_contain_text("Long synthetic combo")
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
                    button.click()
                    expect(drawer).to_be_visible()
                    dock.locator('[data-op=batchPreset]').click()
                    page.locator('[data-op="presetNew"]').click()
                    page.locator("#presetName").fill("Dock 测试")
                    page.locator('[data-op="presetPick"]').click()
                    page.locator('.preset-pick-card').filter(has_text="Synthetic Dock Full").locator('input').check()
                    page.locator('[data-op="presetPickConfirm"]').click()
                    page.locator('[data-op="presetSave"]').click()
                    expect(page.locator('.preset-list-card')).to_have_count(1)
                    page.locator('[data-op="presetSelect"]').click()
                    expect(page.locator('.preset-list-card')).to_contain_text("当前启用")
                    page.locator('#main [data-op=page][data-key="0"]').click()
                    expect(dock.locator("#dockPresetStatus")).to_be_visible()
                    expect(button).to_have_text("待生成快照 · 0 组 / 0 项")
                    expect(drawer).not_to_be_visible()
                    dock.locator('[data-op=batchPreset]').click()
                    page.locator('[data-op="presetDisable"]').click()
                    expect(page.locator('[data-op="presetSelect"]')).to_be_visible()
                    page.locator('#main [data-op=page][data-key="0"]').click()
                    expect(button).to_contain_text("Synthetic Dock Full")
                    expect(button).to_have_attribute("aria-expanded","false")
                    saved=next(x for x in api("state")["records"] if x["kind"]=="full" and x["data"]["name"]=="Synthetic Dock Full")
                    api("delete-combo",{"id":saved["id"],"rev":saved["rev"],"confirmed":True})
                    page.evaluate("async()=>{await sync();render()}")
                    expect(button).to_contain_text("自定义")
                    assert "Synthetic Dock Full" not in button.inner_text() and file in button.get_attribute("title")
                    assert not errors,errors
                    print("dock: empty/current named, modified, restored, no active, queue priority, refine gates, narrow complete drawer, full combo, reload and Krea")
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(timeout=10)

if __name__=="__main__":
    test()
