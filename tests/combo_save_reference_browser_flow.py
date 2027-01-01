"""Real Chrome full combo editor preview selection, cancellation, persistence and isolation."""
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
              patch.object(delivery,"WORKS",works),patch.object(server,"WORKS",works),patch.object(server,"ROOT",root),patch.object(server,"HOST",f"127.0.0.1:{port}"),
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
            before={x.name:x.read_bytes() for x in works.glob("*.png")}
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
                    field=main.locator('[data-keyfield=name]')
                    state=api("state")
                    ids=[a["id"] for a in state["art"]]
                    start_count=len(state["records"])
                    page.locator('[data-op=new][data-key=full]').click()
                    expect(field).to_be_visible()
                    assert field.evaluate("e=>e.tagName")=="INPUT"
                    assert field.bounding_box()["height"]<55
                    field.fill("Synthetic full preview")
                    main.locator('[data-op=editorGalleryRefs]').click()
                    expect(main.locator("#refGalleryGrid")).to_be_visible()
                    main.locator('[data-ref-gallery-id]').first.check()
                    # Backdrop cancels just the picker, retaining the uncommitted editor.
                    page.mouse.click(4,4)
                    expect(field).to_have_value("Synthetic full preview")
                    expect(main.locator("#editorComboRefs img")).to_have_count(0)
                    main.locator('[data-op=editorGalleryRefs]').click()
                    for ident in ids: main.locator('[data-ref-gallery-id="'+ident+'"]').check()
                    main.locator('[data-op=confirmEditorGalleryRefs]').click()
                    expect(field).to_have_value("Synthetic full preview")
                    expect(main.locator("#editorComboRefs img")).to_have_count(2)
                    assert len(api("state")["records"])==start_count
                    page.screenshot(path=str(base/"combo-save-reference-desktop.png"))
                    main.locator('[data-op=save]').click()
                    expect(main).not_to_be_visible()
                    full=next(r for r in api("state")["records"] if r["data"]["name"]=="Synthetic full preview")
                    assert full["refs_custom"] and len(full["refs"])==2
                    key=full["id"];refs=full["refs"]
                    config=api("record",{"id":key,"rev":1})["data"]["config"]
                    assert all((root/"input"/"anima_combo_examples"/r).is_file() for r in refs)
                    # Stale and nonexistent IDs roll back version and retain current reference association.
                    def rejected(preview):
                        payload={"kind":"full","key":key,"rev":1,"data":{"name":"bad","config":config},"preview":preview}
                        res=requests.post(addr+"/api/save",json=payload,headers={"X-HueLoom":"local"},timeout=10)
                        assert res.status_code==400,res.text
                    rejected({"expected":[],"keep":[],"gallery_ids":ids})
                    rejected({"expected":refs,"keep":refs,"gallery_ids":["missing"]})
                    assert not any(r["id"]==key and r["rev"]!=1 for r in api("state")["records"])
                    page.locator('#nav [data-op=page][data-key="3"]').click()
                    combo=page.locator('[data-combo-ref-key="'+key+'@1"]')
                    expect(combo.locator(".managed-reference")).to_have_count(2)
                    combo.locator("xpath=..").locator('[data-op=edit]').click()
                    expect(main.locator("#editorComboRefs img")).to_have_count(2)
                    main.locator('[data-op=removeEditorSavedRef]').first.click()
                    expect(main.locator("#editorComboRefs img")).to_have_count(1)
                    page.mouse.click(4,4)
                    expect(confirm).to_be_visible()
                    confirm.locator("#hue-dialog-cancel").click()
                    expect(main.locator("#editorComboRefs img")).to_have_count(1)
                    main.locator('[data-op=save]').click()
                    expect(main).not_to_be_visible()
                    second=next(r for r in api("state")["records"] if r["id"]==key and r["rev"]==2)
                    assert len(second["refs"])==1
                    assert api("record",{"id":key,"rev":2})["data"]["config"]==config
                    page.set_viewport_size({"width":390,"height":844})
                    page.reload()
                    page.locator('#nav [data-op=page][data-key="3"]').click()
                    secondcard=page.locator('[data-combo-ref-key="'+key+'@2"]')
                    expect(secondcard.locator(".managed-reference")).to_have_count(1)
                    secondcard.locator("xpath=..").locator('[data-op=edit]').click()
                    expect(field).to_have_value("Synthetic full preview")
                    main.locator('[data-op=clearEditorRefs]').click()
                    main.locator('[data-op=editorGalleryRefs]').click()
                    main.locator('[data-ref-gallery-id="'+ids[0]+'"]').check()
                    main.locator('[data-op=confirmEditorGalleryRefs]').click()
                    expect(main.locator("#editorComboRefs img")).to_have_count(1)
                    page.screenshot(path=str(base/"combo-save-reference-mobile.png"))
                    main.locator('[data-op=save]').click()
                    expect(main).not_to_be_visible()
                    third=next(r for r in api("state")["records"] if r["id"]==key and r["rev"]==3)
                    assert len(third["refs"])==1
                    assert api("record",{"id":key,"rev":3})["data"]["config"]==config
                    assert all((works/name).read_bytes()==raw for name,raw in before.items())
                    assert all((root/"input"/"anima_combo_examples"/r).is_file() for r in refs)
                    assert not errors,errors
                    print("full combo: single line, gallery cancel/selection, save+reload, stale/missing rollback, clear/replace, original images and config unchanged, desktop+mobile")
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(timeout=10)

if __name__=="__main__":
    test()
