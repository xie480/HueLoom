"""Real Chrome and isolated queue API: one first-member trial, without a worker."""
import copy,json,os,socket,sys,tempfile,threading,time,uuid
from pathlib import Path
from unittest.mock import patch
import requests,uvicorn
from PIL import Image
from playwright.sync_api import expect,sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import studio,server,workflow,delivery,batch_tools

def test():
    base=Path(os.environ["HUE_TEST_ROOT"])
    with tempfile.TemporaryDirectory(dir=base) as folder,socket.socket() as sock:
        root=Path(folder);works=root/"works";works.mkdir()
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];addr=f"http://127.0.0.1:{port}"
        inventory=set()
        with (patch.multiple(studio,HOME=root,DATABASE=root/"studio.sqlite",WORKS=works),
              patch.object(delivery,"WORKS",works),patch.object(server,"WORKS",works),patch.object(server,"ROOT",root),
              patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(server,"get",side_effect=lambda endpoint:sorted(inventory) if endpoint=="/models/loras" else (_ for _ in ()).throw(AssertionError("No real ComfyUI call")))):
            studio.init(False)
            def api(op,data=None,status=200):
                r=requests.post(addr+"/api/"+op,json=data or {},headers={"X-HueLoom":"local"},timeout=15)
                assert r.status_code==status,(op,r.status_code,r.text[:250])
                return r.json()
            queues={}
            with studio.db() as c:
                for name in ("Anima","Krea2"):
                    spec=workflow.catalog(name)
                    filekey="/lora_name" if name=="Anima" else "/lora"
                    card=next(x for x in spec["cards"] if not x["refine"])
                    file=spec["values"][card["id"]+filekey]
                    inventory.add(file)
                    refs=studio.save(c,"lora",dict(name=name+" demo combo",workflow=name,cards=[
                        dict(id=card["id"],file=file,strength=.3,trigger="first_combo_trigger",enabled=True)]))
                    model=next(p["model"] for p in spec["presets"] if not p["disable_turbo_lora"]) if name=="Anima" else None
                    combo=dict(kind="combo",ref=refs,model=model)
                    single=dict(kind="lora",id=card["id"],file=file,strength=.7,trigger="first_single_trigger",model=model,label="Trial LoRA")
                    options=[("trial combo",combo),("trial single",single)] if name=="Anima" else [("trial Krea",single)]
                    if name=="Anima":
                        other=next(p["model"] for p in spec["presets"] if p["model"]!=model)
                        options.append(("trial checkpoint",dict(kind="checkpoint",model=other)))
                    for label,first in options:
                        queues[label]=batch_tools.manage_preset(c,dict(workflow=name,action="save",name=label,refs=[first,combo],activate=False))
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
                    held=[]
                    page.route("**/api/batch-preset-trial",lambda route:held.append(route))
                    page.goto(addr)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    trial=page.locator("#presetTrialButton")
                    expect(trial).to_be_hidden()
                    def select(label):
                        page.locator('[data-op="batchPreset"]').click()
                        page.locator(".preset-list-card").filter(has_text=label).locator('[data-op="presetSelect"]').click()
                        expect(page.locator(".preset-list-card").filter(has_text=label)).to_contain_text("当前启用")
                        page.locator('#main [data-op="page"][data-key="0"]').click()
                        expect(trial).to_be_visible()
                        expect(trial).to_be_enabled()
                        assert trial.evaluate("e=>!!e.closest('.generation-dock .batch-dock-controls')")
                    def submit(label,name,kind):
                        before=api("state")
                        draft=page.evaluate("JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1'))")
                        trial.click()
                        expect(trial).to_have_text("试生成中…")
                        expect(trial).to_be_disabled()
                        expect(page.locator('[data-op="generate"]')).to_be_disabled()
                        expect(page.locator('[data-op="queueStageOne"]')).to_be_disabled()
                        assert len(held)==1
                        data=held[0].request.post_data_json
                        assert data["payload"]["count"]==1 and data["payload"]["scenes"]==[]
                        response=held[0].fetch();assert response.ok,response.text();result=response.json()
                        assert len(result)==1
                        held.pop().fulfill(response=response)
                        expect(trial).to_have_text("试生成")
                        expect(trial).to_be_enabled()
                        expect(page.locator("#workspaceProgress")).to_contain_text("1 项任务")
                        after=api("state")
                        assert len(after["jobs"])==len(before["jobs"])+1
                        assert after["generation_queue"]==before["generation_queue"]
                        assert after["batch_preset_catalog"]==before["batch_preset_catalog"]
                        assert after["batch_presets"]==before["batch_presets"]
                        assert page.evaluate("JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1'))")==draft
                        plan=api("job",dict(id=result[0]["id"]))
                        assert plan["preset_trial"] and plan["preset_combo"]["kind"]==kind and "queue_snapshot" not in plan
                        assert "trial baseline" in plan["summary"]["positive"]
                        assert "trial slot" in plan["summary"]["positive"]
                        assert "ignored storyboard" not in plan["summary"]["positive"]
                        assert plan["summary"]["model"]==queues[label]["refs"][0]["model"] if name=="Anima" else True
                        assert len(plan["summary"]["loras"])==(0 if kind=="checkpoint" else 1)
                        if kind!="checkpoint":
                            assert plan["summary"]["loras"][0]["strength"]==(.3 if kind=="combo" else .7)
                        if name=="Anima":
                            assert plan["config"]["values"]["2151:3/value"]=="trial negative,"
                        else:
                            assert plan["config"]["values"]["539/value"]=="trial negative,"
                        return result[0]["id"]
                    select("trial combo")
                    page.locator('[data-param="2151:1/value"]').check()
                    page.locator('[data-param="2151:2/value"]').fill("trial baseline")
                    page.locator('[data-param="2151:3/value"]').fill("trial negative")
                    page.locator('[data-op="addPositiveSlot"]').click()
                    page.locator('[data-positive-slot]').first.fill("trial slot")
                    page.locator('[data-form="count"]').fill("4")
                    page.locator('[data-form="scenes"]').fill("ignored storyboard")
                    page.locator('[data-form="scenes"]').press("Tab")
                    first=submit("trial combo","Anima","combo")
                    # Simulate a successful worker result using a synthetic image;
                    # verify the same workbench gallery shows the trial result.
                    with studio.db() as c:
                        ident=first+"-1-0";path=works/(ident+".png")
                        Image.new("RGB",(80,60),"pink").save(path)
                        c.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,first,str(path),"保留",path.stat().st_size,"{}",studio.digest(path),studio.now()))
                        c.execute("update jobs set state='完成' where id=?",(first,))
                        studio.manifest(c,first)
                    expect(page.locator("#workspaceArt img")).to_have_count(1,timeout=15000)
                    page.locator(".generation-dock").screenshot(path=str(base/"preset-trial-desktop.png"))
                    # A pending snapshot disables trial and the API refuses it;
                    # removing the draft restores the same named preset.
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(trial).to_be_disabled()
                    expect(page.locator("#dockPresetStatus")).to_contain_text("处理后可试生成")
                    pending=api("state")["generation_queue"]
                    state=api("state")
                    req={"rev":queues["trial combo"]["rev"],"queue_id":queues["trial combo"]["id"],"confirmed":True,"request_id":uuid.uuid4().hex,"payload":page.evaluate("currentGenerationPayload(true)")}
                    api("batch-preset-trial",req,400)
                    assert api("state")["generation_queue"]==pending
                    api("queue-remove",dict(id=pending[0]["id"],token=pending[0]["token"],confirmed=True))
                    page.reload()
                    expect(trial).to_be_enabled()
                    for kind in ("single","checkpoint"):
                        label="trial "+kind
                        select(label)
                        submit(label,"Anima",kind if kind=="checkpoint" else "lora")
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    expect(trial).to_be_hidden()
                    select("trial Krea")
                    page.locator('[data-param="537/value"]').fill("trial baseline")
                    page.locator('[data-param="539/value"]').fill("trial negative")
                    page.locator('[data-op="addPositiveSlot"]').click()
                    page.locator('[data-positive-slot]').first.fill("trial slot")
                    page.locator('[data-form="count"]').fill("5")
                    page.locator('[data-form="scenes"]').fill("ignored storyboard")
                    page.locator('[data-form="scenes"]').press("Tab")
                    page.set_viewport_size({"width":390,"height":844})
                    expect(trial).to_be_visible()
                    assert trial.evaluate("e=>{const b=e.getBoundingClientRect();return b.left>=0&&b.right<=innerWidth}")
                    page.locator(".generation-dock").screenshot(path=str(base/"preset-trial-mobile.png"))
                    submit("trial Krea","Krea2","lora")
                    assert not errors,errors
                    browser.close()
                    print("Real Chrome: preview first entry, all three kinds / Krea2, one frozen candidate, conflict, late response, saved state, result gallery and mobile")
            finally:
                service.should_exit=True;thread.join(10);assert not thread.is_alive()
if __name__=="__main__":test()
