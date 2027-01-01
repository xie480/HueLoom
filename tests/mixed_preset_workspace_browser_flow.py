"""Real Chrome mixed preset workspace: ordered model/LoRA types, isolation and compatibility."""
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
            card=next(x for x in spec["cards"] if not x["refine"])
            key=card["id"];file=spec["values"][key+"/lora_name"];inventory.extend(spec["values"][c["id"]+"/lora_name"] for c in spec["cards"])
            with studio.db() as c:
                combos=[studio.save(c,"lora",dict(name=name,workflow="Anima",cards=[dict(id=key,file=file,strength=w,trigger=t,enabled=True)]))
                        for name,w,t in [("测试组合甲",.25,"trigger_a"),("测试组合乙",.75,"trigger_b")]]
                # A separate already completed batch must remain untouched.
                job=uuid.uuid4().hex;other_batch=uuid.uuid4().hex
                other_plan=dict(graph={},config={"name":"Anima"},summary={"loras":[]},title="另一个批次",group="其他",date="2027-01-01",batch=other_batch)
                c.execute("insert into jobs values(?,?,?,?,?,?,?)",(job,"完成",studio.encode(other_plan),studio.now(),None,"",studio.now()))
                other_id=job+"-1-0";other_path=works/(other_id+".png")
                Image.new("RGB",(80,60),"blue").save(other_path)
                c.execute("insert into art values(?,?,?,?,?,?,?,?)",(other_id,job,str(other_path),"保留",other_path.stat().st_size,"{}",studio.digest(other_path),studio.now()))
                studio.manifest(c,job)
            with studio.db() as c:
                import batch_tools
                batch_tools.save_preset(c,{"workflow":"Anima","expected_rev":0,"enabled":False,"refs":[combos[0]]})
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
                    models=[x["model"] for x in spec["presets"]]
                    turbo=next(x for x in models if "turbo" in x.lower())
                    others=[x for x in models if x!=turbo]
                    assert len(others)==2
                    before=api("state")["batch_presets"]["Anima"]
                    assert before["refs"]==[combos[0]]
                    page.locator('[data-op="batchPreset"]').click()
                    expect(page.locator("#main h1")).to_have_text("预定队列")
                    expect(page.locator(".preset-list-card")).to_have_count(1)
                    page.locator('[data-op="presetEdit"][data-key="legacy"]').click()
                    rows=page.locator("#presetRows article")
                    expect(rows).to_have_count(1)
                    expect(rows.nth(0).locator("#preset-model-0")).to_have_value(turbo)
                    assert api("state")["batch_presets"]["Anima"]==before
                    page.locator('[data-op="presetList"]').click()
                    page.locator('[data-op="presetNew"]').click()
                    page.locator("#presetName").fill("混合测试")
                    page.locator('[data-op="presetPick"]').click()
                    page.locator('.preset-pick-card').filter(has_text="测试组合甲").locator("input").check()
                    page.locator('[data-op="presetPickKind"][data-key="lora"]').click()
                    page.locator('.preset-pick-card').filter(has_not_text=file).first.locator("input").check()
                    page.locator('[data-op="presetPickKind"][data-key="checkpoint"]').click()
                    for model in others:
                        page.locator('.preset-pick-card').filter(has_text=model).locator("input").check()
                    expect(page.locator('#presetPickCount')).to_have_text("已选择 4 项")
                    page.screenshot(path=str(base/"named-preset-picker-desktop.png"),animations="disabled")
                    page.set_viewport_size({"width":390,"height":844})
                    page.screenshot(path=str(base/"named-preset-picker-mobile.png"),animations="disabled")
                    page.set_viewport_size({"width":1440,"height":950})
                    page.locator('[data-op="presetPickConfirm"]').click()
                    expect(rows).to_have_count(4)
                    rows.nth(1).locator("[data-preset-strength]").fill("0.42")
                    rows.nth(1).locator("[data-preset-trigger]").fill("single_test_trigger")
                    expect(rows.nth(2)).to_contain_text("不加载 LoRA")
                    expect(rows.nth(3)).to_contain_text("不加载 LoRA")
                    page.locator('[data-op="presetUp"][data-key="2"]').click()
                    expect(rows.nth(1)).to_contain_text(others[0])
                    page.locator('[aria-controls="preset-model-2-menu"]').click()
                    page.locator('#preset-model-2-menu').get_by_role("option",name=others[1],exact=True).click()
                    page.locator('#nav [data-op="page"][data-key="0"]').click()
                    expect(page.locator("#hue-dialog")).to_be_visible()
                    page.locator("#hue-dialog-cancel").click()
                    expect(rows).to_have_count(4)
                    page.screenshot(path=str(base/"mixed-preset-workspace-desktop.png"),animations="disabled")
                    page.set_viewport_size({"width":390,"height":844})
                    page.screenshot(path=str(base/"mixed-preset-workspace-mobile.png"),animations="disabled")
                    assert page.locator("#main").evaluate("e=>e.scrollWidth<=innerWidth")
                    page.set_viewport_size({"width":1440,"height":950})
                    page.locator('[data-op="presetSave"]').click()
                    expect(page.locator(".preset-list-card")).to_have_count(2)
                    expect(page.locator("#toast")).to_contain_text("已保存预定队列")
                    named=page.locator(".preset-list-card").filter(has_text="混合测试")
                    named.locator('[data-op="presetSelect"]').click()
                    expect(named).to_contain_text("当前启用")
                    saved=api("state")["batch_presets"]["Anima"]
                    assert [r["kind"] for r in saved["refs"]]==["combo","checkpoint","lora","checkpoint"]
                    assert [r["model"] for r in saved["refs"]]==[turbo,others[0],others[1],others[1]]
                    assert saved["refs"][2]["strength"]==.42 and saved["refs"][2]["trigger"]=="single_test_trigger"
                    assert api("state")["batch_preset_catalog"]["Anima"]["items"][0]["refs"]==before["refs"]
                    page.locator('#main [data-op="page"][data-key="0"]').click()
                    page.reload()
                    expect(page.locator('[data-op="generate"]')).to_contain_text("预定批次")
                    # Set a currently enabled, unrelated LoRA; no entry may inherit it.
                    page.locator('[data-op=off]').click()
                    unrelated=next(c for c in spec["cards"] if c["id"]!=key and not c["refine"])
                    page.locator('[data-param="'+unrelated["id"]+'/enabled"]').check()
                    page.locator('[data-param="2151:1/value"]').check()
                    page.locator('[data-param="2151:2/value"]').fill("shared_creation_baseline")
                    # Re-open the new page from nav, confirm persisted order, return.
                    page.locator('#nav [data-op=page][data-key="6"]').click()
                    page.locator(".preset-list-card").filter(has_text="混合测试").locator('[data-op="presetEdit"]').click()
                    expect(rows).to_have_count(4)
                    expect(rows.nth(2).locator("[data-preset-strength]")).to_have_value("0.42")
                    page.locator('#nav [data-op=page][data-key="0"]').click()
                    page.locator('[data-op=generate]').click()
                    expect(page.locator("#hue-dialog")).to_be_visible()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#workspaceProgress")).to_contain_text("4 项任务")
                    jobs=api("state")["jobs"]
                    plans=[api("job",{"id":j["id"]}) for j in reversed(jobs) if j["id"]!=job]
                    assert len(plans)==4
                    assert [p["summary"]["model"] for p in plans]==[turbo,others[0],others[1],others[1]]
                    assert [p["preset_combo"]["kind"] for p in plans]==["combo","checkpoint","lora","checkpoint"]
                    assert [len(p["summary"]["loras"]) for p in plans]==[1,0,1,0]
                    assert plans[0]["summary"]["loras"][0]["trigger"]=="trigger_a"
                    assert plans[2]["summary"]["loras"][0]["trigger"]=="single_test_trigger"
                    assert plans[2]["summary"]["loras"][0]["strength"]==.42
                    assert all("shared_creation_baseline" in p["summary"]["positive"] for p in plans)
                    assert all("single_test_trigger" not in plans[i]["summary"]["positive"] for i in (0,1,3))
                    assert all("trigger_a" not in plans[i]["summary"]["positive"] for i in (1,2,3))
                    assert len({p["summary"]["seeds"][0] for p in plans})==4
                    for i in (1,3):
                        cfg=plans[i]["config"]["values"]
                        assert not any(v for k,v in cfg.items() if k.endswith("/enabled") and k.rsplit("/",1)[0] in {c["id"] for c in spec["cards"]})
                        assert not any(cfg[c["id"]+"/trigger_words"] for c in spec["cards"])
                    expect(page.locator('[data-param="'+unrelated["id"]+'/enabled"]')).to_be_checked()
                    # Reject an incompatible/missing checkpoint without existing mutation.
                    res=requests.post(addr+"/api/batch-preset-manage",json={"workflow":"Anima","action":"save","id":saved["id"],"name":saved["name"],"expected_rev":saved["rev"],"refs":[{"kind":"checkpoint","model":"missing-checkpoint"}]},headers={"X-HueLoom":"local"},timeout=10)
                    assert res.status_code==400
                    assert api("state")["batch_presets"]["Anima"]==saved
                    incompatible=dict(saved["refs"][2],file="fixture/turbo.safetensors",model=others[0])
                    res=requests.post(addr+"/api/batch-preset-manage",json={"workflow":"Anima","action":"save","id":saved["id"],"name":saved["name"],"expected_rev":saved["rev"],"refs":[incompatible]},headers={"X-HueLoom":"local"},timeout=10)
                    assert res.status_code==400 and "Turbo" in res.json()["error"]
                    # Missing later single-LoRA file rolls the entire mixed generation back.
                    missing=saved["refs"][2]["file"]
                    inventory[:]=[f for f in inventory if f!=missing]
                    with studio.db() as c:
                        old_counts=(c.execute("select count(*) from jobs").fetchone()[0],c.execute("select count(*) from generation_snapshots").fetchone()[0])
                    payload=page.evaluate("currentGenerationPayload()")
                    rejected=requests.post(addr+"/api/batch-preset-generate",json={"rev":saved["rev"],"queue_id":saved["id"],"payload":payload,"confirmed":True,"request_id":uuid.uuid4().hex},headers={"X-HueLoom":"local"},timeout=15)
                    assert rejected.status_code==400,rejected.text
                    with studio.db() as c:
                        assert old_counts==(c.execute("select count(*) from jobs").fetchone()[0],c.execute("select count(*) from generation_snapshots").fetchone()[0])
                    # Krea2 is a separate saved queue with no fabricated Anima checkpoint.
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    page.locator('[data-op=batchPreset]').click()
                    expect(page.locator(".preset-list-card")).to_have_count(0)
                    page.locator('[data-op="presetNew"]').click()
                    page.locator("#presetName").fill("Krea 测试")
                    page.locator('[data-op="presetPick"]').click()
                    expect(page.locator(".preset-pick-tabs button")).to_have_count(2)
                    page.locator('[data-op="presetPickKind"][data-key="lora"]').click()
                    page.locator('.preset-pick-card input').first.check()
                    page.locator('[data-op="presetPickConfirm"]').click()
                    expect(rows).to_have_count(1)
                    rows.nth(0).locator("[data-preset-strength]").fill("0.55")
                    rows.nth(0).locator("[data-preset-trigger]").fill("krea_isolated")
                    page.locator('[data-op=presetSave]').click()
                    expect(page.locator(".preset-list-card")).to_have_count(1)
                    page.locator('[data-op="presetSelect"]').click()
                    expect(page.locator(".preset-list-card")).to_contain_text("当前启用")
                    states=api("state")["batch_presets"]
                    assert states["Anima"]==saved
                    assert states["Krea2"]["refs"][0]["kind"]=="lora" and states["Krea2"]["refs"][0]["model"] is None
                    inventory.append(states["Krea2"]["refs"][0]["file"])
                    page.locator('#main [data-op=page][data-key="0"]').click()
                    page.locator('[data-op=generate]').click();page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#workspaceProgress")).to_contain_text("1 项任务")
                    kjob=api("state")["jobs"][0]
                    kplan=api("job",{"id":kjob["id"]})
                    assert kplan["config"]["name"]=="Krea2" and len(kplan["summary"]["loras"])==1
                    assert kplan["summary"]["loras"][0]["strength"]==.55 and kplan["summary"]["loras"][0]["trigger"]=="krea_isolated"
                    assert api("state")["batch_presets"]["Anima"]==saved
                    assert not errors,errors
                    print("mixed preset real Chrome: legacy untouched until save, standalone page, combo/single/checkpoint order, Turbo defaults, per-row model/weight/trigger, responsive, dirty navigation, independent frozen requests, zero LoRA checkpoint, missing later file atomic rollback and separate Krea2 queue")
                    browser.close()
            finally:
                service.should_exit=True;thread.join(10);assert not thread.is_alive()

if __name__=="__main__":test()
