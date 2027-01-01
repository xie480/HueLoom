"""Real Chrome + loopback only: reusable presets, result selection and hidden batch history."""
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
            key=card["id"];file=spec["values"][key+"/lora_name"];inventory.append(file)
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
                    expect(page.locator('#main > .bar [data-op="jumpLora"],#main > .bar [data-op="results"],#main > .bar [data-op="snapshots"]')).to_have_count(0)
                    expect(page.locator('#main > .bar [data-op="params"]')).to_have_count(1)
                    expect(page.locator('#loraHeading [data-op="refreshLoras"]')).to_be_visible()
                    expect(page.locator('#workspaceResults')).to_be_visible()
                    expect(page.locator('.generation-dock #dockQueueButton')).to_be_visible()
                    expect(page.locator('#snapshotQueueContent,.snapshot-queue')).to_have_count(0)
                    page.locator('#main > .bar').first.screenshot(path=str(base/"workbench-top-no-shortcuts.png"),animations="disabled")
                    page.locator('[data-op="batchPreset"]').click()
                    page.locator('[data-op="presetNew"]').click()
                    page.locator("#presetName").fill("顺序测试")
                    for label in ["测试组合甲","测试组合乙","测试组合甲"]:
                        page.locator('[data-op="presetPick"]').click()
                        page.locator('.preset-pick-card').filter(has_text=label).locator('input').check()
                        page.locator('[data-op="presetPickConfirm"]').click()
                    expect(page.locator("#presetRows article")).to_have_count(3)
                    page.locator('[data-op="presetUp"][data-key="1"]').click()
                    expect(page.locator("#presetRows article").first).to_contain_text("测试组合乙")
                    page.locator('[data-op="presetRemove"][data-key="2"]').click()
                    expect(page.locator("#presetRows article")).to_have_count(2)
                    page.locator('[data-op="presetPick"]').click()
                    page.locator('.preset-pick-card').filter(has_text="测试组合乙").locator('input').check()
                    page.locator('[data-op="presetPickConfirm"]').click()
                    page.screenshot(path=str(base/"preset-batch-editor.png"),animations="disabled")
                    page.locator('[data-op="presetSave"]').click()
                    expect(page.locator('.preset-list-card')).to_have_count(1)
                    page.locator('[data-op="presetSelect"]').click()
                    expect(page.locator('.preset-list-card')).to_contain_text("当前启用")
                    page.locator('#main [data-op="page"][data-key="0"]').click()
                    expect(page.locator('[data-op="generate"]')).to_contain_text("预定批次")
                    expect(page.locator(".generation-dock #dockPresetStatus")).to_contain_text("顺序测试 · 3 组")
                    assert [x["ref"] for x in api("state")["batch_presets"]["Anima"]["refs"]]==[combos[1],combos[0],combos[1]]
                    page.reload()
                    expect(page.locator('[data-op="generate"]')).to_contain_text("预定批次")
                    page.locator('[data-param="2151:1/value"]').check()
                    page.locator('[data-param="2151:2/value"]').fill("browser baseline first")
                    page.locator('[data-op="toggleCompositionBoost"]').click()
                    page.locator('[data-composition-prompt="positive"]').fill("preset boost positive")
                    page.locator('[data-composition-prompt="negative"]').fill("preset boost negative")
                    page.locator('[data-composition-enabled]').check()
                    page.locator('[data-form="count"]').fill("1")
                    page.locator('[data-form="scenes"]').fill("")
                    page.locator('[data-op="generate"]').click()
                    page.locator("#hue-dialog-cancel").click()
                    assert len(api("state")["jobs"])==1
                    page.locator('[data-op="generate"]').click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#workspaceProgress")).to_contain_text("3 项任务")
                    expect(page.locator("#batchCleanup")).not_to_be_visible()
                    state=api("state")
                    plans=[api("job",dict(id=j["id"])) for j in reversed(state["jobs"]) if j["id"]!=job]
                    assert [p["preset_combo"]["id"] for p in plans]==[combos[1][0],combos[0][0],combos[1][0]]
                    assert all("browser baseline first" in p["summary"]["positive"] and "preset boost positive" in p["summary"]["positive"] and "preset boost negative" in p["summary"]["negative"] for p in plans)
                    assert all(p["config"]["composition_boost"]["enabled"] for p in plans)
                    page.locator('[data-composition-prompt="positive"]').fill("later unrelated boost")
                    for j in state["jobs"]:
                        if j["id"]==job:continue
                        frozen=api("job",dict(id=j["id"]))
                        assert "later unrelated boost" not in frozen["summary"]["positive"]
                        assert frozen["config"]["composition_boost"]["positive"]=="preset boost positive,"
                    assert len({p["summary"]["seeds"][0] for p in plans})==3
                    paths={}
                    with studio.db() as c:
                        for j in state["jobs"]:
                            if j["id"]==job:continue
                            ident=j["id"]+"-1-0";path=works/(ident+".png")
                            Image.new("RGB",(80,60),"pink").save(path);paths[ident]=path
                            c.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,j["id"],str(path),"保留",path.stat().st_size,"{}",studio.digest(path),studio.now()))
                            c.execute("update jobs set state='完成' where id=?",(j["id"],))
                            studio.manifest(c,j["id"])
                    expect(page.locator("#workspaceArt [data-batch-art]")).to_have_count(3,timeout=15000)
                    expect(page.locator("#workspaceArt img").first).to_be_visible()
                    page.locator("#workspaceArt img").first.scroll_into_view_if_needed()
                    for _ in range(50):
                        if page.locator("#workspaceArt img").evaluate_all("nodes=>nodes.every(i=>i.complete&&i.naturalWidth>0)"):break
                        time.sleep(.1)
                    assert page.locator("#workspaceArt img").evaluate_all("nodes=>nodes.every(i=>i.complete&&i.naturalWidth>0)")
                    assert page.locator("#workspaceArt .art-select").first.evaluate("n=>{const a=n.getBoundingClientRect(),b=n.closest('article').getBoundingClientRect();return a.top-b.top<25&&b.right-a.right<25}")
                    expect(page.locator('[data-op="batchHide"]')).to_be_visible()
                    cleanup=page.get_by_role("button",name="一键清理批次")
                    expect(cleanup).to_be_visible()
                    expect(cleanup).to_be_enabled()
                    assert cleanup.evaluate("n=>n.closest('.workbench-results-head')!==null&&!n.closest('#workspaceResultsBody')")
                    assert cleanup.evaluate("n=>getComputedStyle(n).borderTopColor==='rgb(163, 46, 55)'")
                    page.locator("#resultsToggle").click()
                    expect(page.locator("#workspaceResultsBody")).not_to_be_visible()
                    expect(cleanup).to_be_visible()
                    page.locator(".workbench-results-head").screenshot(path=str(base/"batch-cleanup-visible-desktop.png"),animations="disabled")
                    page.set_viewport_size({"width":390,"height":844})
                    expect(cleanup).to_be_visible()
                    assert cleanup.evaluate("n=>{const a=n.getBoundingClientRect(),p=n.closest('.workbench-results-head').getBoundingClientRect();return a.left>=p.left-1&&a.right<=p.right+1&&a.right<=innerWidth}")
                    expect(page.locator("#resultsToggle")).to_be_visible()
                    expect(page.locator(".workbench-results-head").get_by_role("button",name="作品图库")).to_be_visible()
                    page.locator(".workbench-results-head").screenshot(path=str(base/"batch-cleanup-visible-mobile.png"),animations="disabled")
                    page.set_viewport_size({"width":1440,"height":950})
                    page.locator("#resultsToggle").click()

                    page.locator('[data-op="batchPrune"]').click()
                    expect(page.locator("#toast")).to_contain_text("至少勾选一张")
                    first=page.locator("#workspaceArt [data-batch-art]").first
                    kept=first.get_attribute("data-batch-art");first.check()
                    expect(page.locator("#batchSelectionCount")).to_have_text("已选 1 / 3 张")
                    page.locator("#workspaceArt").screenshot(path=str(base/"batch-result-selection.png"),animations="disabled")
                    page.locator('[data-op="batchPrune"]').click()
                    page.locator("#hue-dialog-cancel").click()
                    assert all(p.is_file() for p in paths.values())
                    page.locator('[data-op="batchPrune"]').click()
                    expect(page.locator("#hue-dialog-message")).to_contain_text("永久删除其余 2 张")
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#workspaceArt [data-batch-art]")).to_have_count(1)
                    assert paths[kept].is_file() and other_path.is_file()
                    assert all(not p.exists() for ident,p in paths.items() if ident!=kept)
                    page.locator('[data-op="batchHide"]').click()
                    page.locator("#hue-dialog-cancel").click()
                    expect(page.locator("#workspaceArt [data-batch-art]")).to_have_count(1)
                    assert paths[kept].is_file() and other_path.is_file()
                    page.locator("#resultsToggle").click()
                    expect(page.locator("#workspaceResultsBody")).not_to_be_visible()
                    page.locator('[data-op="batchHide"]').click()
                    expect(page.locator("#hue-dialog-message")).to_contain_text("永久删除本批全部 1 张作品")
                    expect(page.locator("#hue-dialog-message")).to_contain_text("3 项已结束任务")
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#batchCleanup")).not_to_be_visible()
                    assert not paths[kept].exists() and other_path.is_file()
                    page.locator("#resultsToggle").click()
                    expect(page.locator("#workspaceProgress")).to_contain_text("暂无生成任务")
                    page.reload()
                    expect(page.locator("#workspaceProgress")).to_contain_text("暂无生成任务")
                    expect(page.locator("#batchCleanup")).not_to_be_visible()
                    page.locator('nav [data-key="2"]').click()
                    expect(page.locator("#artGrid .art-card")).to_have_count(1)
                    page.locator('nav [data-key="0"]').click()
                    page.locator('[data-param="2151:2/value"]').fill("browser baseline second")
                    page.locator('[data-op="generate"]').click();page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#workspaceProgress")).to_contain_text("3 项任务")
                    latest=api("state")["jobs"][:3]
                    assert all("browser baseline second" in api("job",dict(id=j["id"]))["summary"]["positive"] for j in latest)
                    # Existing one-time frozen snapshots are explicitly prioritized even with a preset enabled.
                    page.locator('.generation-dock [data-op="queueStageOne"]').click()
                    expect(page.locator("#dockQueueButton")).to_have_text("待生成快照 · 1 组 / 1 项")
                    expect(page.locator("#dockPresetStatus")).to_contain_text("本次优先已有快照")
                    expect(page.locator('.generation-dock [data-op="generate"]')).to_have_text("生成队列 · 1 项")
                    page.locator(".generation-dock").screenshot(path=str(base/"batch-dock-preset-priority.png"),animations="disabled")
                    page.locator('[data-op="generate"]').click()
                    expect(page.locator("#workspaceProgress")).to_contain_text("1 项任务")
                    one=api("state")["jobs"][0]
                    assert "preset_combo" not in api("job",dict(id=one["id"]))
                    assert api("state")["batch_presets"]["Anima"]["enabled"]
                    page.locator('[data-op="batchPreset"]').click()
                    page.locator('[data-op="presetDisable"]').click()
                    expect(page.locator('[data-op="presetSelect"]')).to_be_visible()
                    page.locator('#main [data-op="page"][data-key="0"]').click()
                    expect(page.locator('[data-op="generate"]')).to_have_text("生成")
                    page.locator('[data-op="generate"]').click()
                    expect(page.locator("#workspaceProgress")).to_contain_text("1 项任务")
                    assert not errors,errors
                    browser.close()
                    print("Chrome isolated: reusable ordered preset, cancel/generate, scoped selection, durable history hide, ordinary generation")
            finally:
                service.should_exit=True;thread.join(10);assert not thread.is_alive()

if __name__=="__main__":test()
