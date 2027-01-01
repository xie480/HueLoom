"""Real Chrome modal backdrop, dirty guard, nested preview and original comparison geometry."""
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
                for i,size in enumerate(((900,1200),(1200,800))):
                    job=uuid.uuid4().hex
                    plan=dict(graph={},config={"name":"Anima"},summary={"loras":[],"model":"Anima"},title="Synthetic comparison "+str(i),group="test",date="2027-01-01",batch=job)
                    c.execute("insert into jobs values(?,?,?,?,?,?,?)",(job,"完成",studio.encode(plan),studio.now(),None,"",studio.now()))
                    ident=job+"-1-0";path=works/(ident+".png")
                    im=Image.new("RGB",size,("#9bbdc4" if i else "#dcb7a2"))
                    from PIL import ImageDraw
                    pen=ImageDraw.Draw(im);pen.rectangle((10,10,size[0]-10,size[1]-10),outline="#24394b",width=20)
                    pen.ellipse((size[0]//4,size[1]//4,size[0]*3//4,size[1]*3//4),outline="#24394b",width=24)
                    im.save(path)
                    c.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,job,str(path),"保留",path.stat().st_size,"{}",studio.digest(path),studio.now()))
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

                    main=page.locator("#modal")
                    confirm=page.locator("#hue-dialog")
                    outside=lambda:page.mouse.click(4,4)
                    start_count=len(api("state")["records"])
                    page.locator('[data-op=new][data-key=full]').click()
                    expect(main).to_be_visible()
                    outside()
                    expect(main).not_to_be_visible()
                    page.locator('[data-op=new][data-key=full]').click()
                    field=main.locator('[data-keyfield=name]')
                    field.fill("unsaved synthetic")
                    bounds=field.bounding_box()
                    page.mouse.move(bounds["x"]+20,bounds["y"]+12)
                    page.mouse.down()
                    page.mouse.move(4,4,steps=8)
                    page.mouse.up()
                    expect(main).to_be_visible()
                    expect(confirm).not_to_be_visible()
                    outside()
                    expect(confirm).to_be_visible()
                    outside()
                    expect(confirm).not_to_be_visible()
                    expect(main).to_be_visible()
                    expect(field).to_have_value("unsaved synthetic")
                    outside()
                    expect(confirm).to_be_visible()
                    confirm.locator("#hue-dialog-confirm").click()
                    expect(main).not_to_be_visible()
                    assert len(api("state")["records"])==start_count
                    # The new preset page retains unsaved draft protection on navigation.
                    page.locator('[data-op=batchPreset]').click()
                    page.locator('[data-op="presetNew"]').click()
                    page.locator("#presetName").fill("未保存测试")
                    page.locator('[data-op="presetPick"]').click()
                    page.locator('.preset-pick-card input').first.check()
                    page.locator('[data-op="presetPickConfirm"]').click()
                    page.locator('#nav [data-op=page][data-key="0"]').click()
                    expect(confirm).to_be_visible()
                    confirm.locator("#hue-dialog-cancel").click()
                    expect(page.locator("#presetRows article")).to_have_count(1)
                    page.locator('#nav [data-op=page][data-key="0"]').click()
                    confirm.locator("#hue-dialog-confirm").click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    assert not api("state")["batch_presets"].get("Anima",{}).get("refs")
                    # Native app confirmation cannot approve a destructive action on outside click.
                    page.locator('[data-op=queueStageOne]').click()
                    expect(page.locator("#dockQueueClear")).to_be_visible()
                    page.locator("#dockQueueClear").click()
                    expect(confirm).to_be_visible()
                    outside()
                    expect(confirm).not_to_be_visible()
                    assert len(api("state")["generation_queue"])==1
                    page.evaluate("()=>{window.__choice='pending';HueDialog.choose('Synthetic choice').then(v=>window.__choice=v)}")
                    expect(confirm).to_be_visible()
                    outside()
                    expect(confirm).not_to_be_visible()
                    assert page.evaluate("window.__choice") is None
                    page.evaluate("()=>{window.__prompt='pending';HueDialog.prompt('Synthetic prompt').then(v=>window.__prompt=v)}")
                    confirm.locator("#hue-dialog-input").fill("typed but not submitted")
                    outside()
                    expect(confirm).to_be_visible()
                    expect(confirm.locator("#hue-dialog-input-error")).to_be_visible()
                    outside()
                    expect(confirm).not_to_be_visible()
                    assert page.evaluate("window.__prompt") is None
                    page.evaluate("()=>{window.__alert='pending';HueDialog.alert('Synthetic alert').then(v=>window.__alert=v)}")
                    expect(confirm).to_be_visible()
                    outside()
                    expect(confirm).not_to_be_visible()
                    # Two actual synthetic images through the existing gallery compare button.
                    page.locator('#nav [data-key="2"]').click()
                    expect(page.locator("#artGrid .art-card")).to_have_count(2)
                    page.locator(".art-card-header [data-art]").nth(0).check()
                    page.locator(".art-card-header [data-art]").nth(1).check()
                    page.locator('[data-op=compare]').click()
                    expect(main).to_be_visible()
                    pics=main.locator(".comparison-pair img")
                    expect(pics).to_have_count(2)
                    page.wait_for_function("()=>[...document.querySelectorAll('.comparison-pair img')].every(i=>i.complete&&i.naturalWidth>0)")
                    page.wait_for_timeout(300)
                    box=main.bounding_box()
                    print("desktop comparison",box,"image fit boxes",pics.evaluate_all("ns=>ns.map(n=>({w:n.clientWidth,h:n.clientHeight,natural:[n.naturalWidth,n.naturalHeight],fit:getComputedStyle(n).objectFit}))"))
                    assert box["width"]>=1440*.95 and box["height"]>=950*.94
                    assert pics.evaluate_all("ns=>ns.every(n=>n.clientHeight>700 && getComputedStyle(n).objectFit==='contain')")
                    page.screenshot(path=str(base/"expanded-comparison-desktop.png"))
                    main.locator(".comparison-pair a").first.click()
                    preview=page.locator("#imagePreview")
                    expect(preview).to_be_visible()
                    toolbar=preview.locator(".preview-toolbar").bounding_box()
                    page.mouse.move(toolbar["x"]+8,toolbar["y"]+8)
                    page.mouse.down()
                    page.mouse.move(4,4,steps=8)
                    page.mouse.up()
                    expect(preview).to_be_visible()
                    outside()
                    expect(preview).not_to_be_visible()
                    expect(main).to_be_visible()
                    outside()
                    expect(main).not_to_be_visible()
                    # Mobile keeps outside margin and full-width images; scroll without crop.
                    page.set_viewport_size({"width":390,"height":844})
                    page.locator('[data-op=compare]').click()
                    expect(main).to_be_visible()
                    page.wait_for_function("()=>[...document.querySelectorAll('.comparison-pair img')].every(i=>i.complete&&i.naturalWidth>0)")
                    page.wait_for_timeout(300)
                    box=main.bounding_box()
                    assert 360<=box["width"]<=378 and box["x"]>=10
                    assert pics.evaluate_all("ns=>ns[1].getBoundingClientRect().top>ns[0].getBoundingClientRect().top")
                    assert main.locator("#sheet").evaluate("n=>n.scrollWidth<=n.clientWidth+1")
                    page.screenshot(path=str(base/"expanded-comparison-mobile.png"))
                    outside()
                    expect(main).not_to_be_visible()
                    # Comic panels auto-save script text; outside closes only that panel.
                    comic=browser.new_page(viewport={"width":960,"height":780})
                    comic.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                    comic.goto(addr+"/comic.html")
                    comic.locator("#script").click()
                    panel=comic.locator("#panel")
                    expect(panel).to_be_visible()
                    panel.locator("textarea").fill("synthetic persisted script")
                    comic.mouse.click(4,4)
                    expect(panel).not_to_be_visible()
                    comic.locator("#script").click()
                    expect(panel.locator("textarea")).to_have_value("synthetic persisted script")
                    comic.mouse.click(4,4)
                    expect(panel).not_to_be_visible()
                    assert not errors,errors
                    print("modal backdrop: clean/dirty/nested/cancel/drag, comparable originals desktop+mobile, comic script persistence")
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(timeout=10)

if __name__=="__main__":
    test()
