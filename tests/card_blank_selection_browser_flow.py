"""Real Chrome click-to-select cards and interaction exclusions."""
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
                    preview=page.locator("#imagePreview")
                    def blank(card):
                        card.scroll_into_view_if_needed()
                        return card.evaluate("""card=>{
                            const r=card.getBoundingClientRect()
                            for(let y=Math.max(1,Math.ceil(r.top)+3);y<Math.min(innerHeight-1,r.bottom-2);y+=5)
                              for(let x=Math.max(1,Math.ceil(r.left)+3);x<Math.min(innerWidth-1,r.right-2);x+=5)
                                if(document.elementFromPoint(x,y)===card)return [x,y]
                            throw Error('No visible card padding')
                        }""")
                    def click_blank(card): page.mouse.click(*blank(card))
                    def text_click(card,selector):
                        point=card.locator(selector).first.evaluate("""e=>{
                          const r=document.createRange();r.selectNodeContents(e)
                          const b=r.getClientRects()[0];return [b.left+b.width/2,b.top+b.height/2]
                        }""")
                        page.mouse.click(*point)
                    def toggle_twice(card,checkbox):
                        before=checkbox.is_checked()
                        click_blank(card);expect(checkbox).to_be_checked(checked=not before)
                        click_blank(card);expect(checkbox).to_be_checked(checked=before)
                    batch=page.locator('.art-card:has([data-batch-art])').first
                    expect(batch).to_be_visible()
                    bcheck=batch.locator('[data-batch-art]')
                    toggle_twice(batch,bcheck)
                    click_blank(batch);expect(bcheck).to_be_checked()
                    expect(page.locator("#batchSelectionCount")).to_contain_text("1 /")
                    text_click(batch,"h3");expect(bcheck).to_be_checked()
                    batch.locator('[data-image-preview]').click()
                    expect(preview).to_be_visible()
                    page.locator("#previewClose").click();expect(bcheck).to_be_checked()
                    batch.locator('[data-op=trace]').click();expect(main).to_be_visible()
                    main.locator('[data-op=close]').click();expect(bcheck).to_be_checked()
                    bcheck.focus();page.keyboard.press("Space");expect(bcheck).not_to_be_checked()
                    # LoRA member card uses its existing enabled checkbox and group/dock update.
                    lora=page.locator('[data-card-id][data-select-card]').first
                    lcheck=lora.locator('input[type=checkbox]')
                    toggle_twice(lora,lcheck)
                    prior=lcheck.is_checked()
                    text_click(lora,".card-title b");expect(lcheck).to_be_checked(checked=prior)
                    lora.locator('input[type=number]').first.click();expect(lcheck).to_be_checked(checked=prior)
                    lora.locator('[data-op=renameCard]').click();expect(main).to_be_visible()
                    main.locator('[data-op=close]').click();expect(lcheck).to_be_checked(checked=prior)
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    kcard=page.locator('[data-card-id][data-select-card]').first
                    toggle_twice(kcard,kcard.locator('input[type=checkbox]'))
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(0).click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    # Gallery selection uses a separate state from the current batch.
                    page.locator('#nav [data-op=page][data-key="2"]').click()
                    art=page.locator('.art-card:has([data-art])').first
                    check=art.locator('[data-art]')
                    toggle_twice(art,check)
                    text_click(art,"h3");expect(check).not_to_be_checked()
                    # Actual selection of a title does not alter card selection.
                    title=art.locator("h3")
                    title.scroll_into_view_if_needed()
                    ends=title.evaluate("""e=>{const r=document.createRange();r.selectNodeContents(e);const b=r.getBoundingClientRect();return [b.left+1,b.right-1,(b.top+b.bottom)/2]}""")
                    page.mouse.move(ends[0],ends[2]);page.mouse.down();page.mouse.move(ends[1],ends[2],steps=8);page.mouse.up()
                    assert page.evaluate("window.getSelection().toString().length")>0
                    expect(check).not_to_be_checked()
                    page.evaluate("window.getSelection().removeAllRanges()")
                    # A drag from padding is not a click, even if mouseup is still in card.
                    x,y=blank(art);page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+30,y,steps=4);page.mouse.up()
                    expect(check).not_to_be_checked()
                    # A disabled checkbox stays disabled even when clicking eligible padding.
                    check.evaluate("e=>e.disabled=true")
                    click_blank(art);expect(check).not_to_be_checked()
                    check.evaluate("e=>e.disabled=false")
                    check.click();expect(check).to_be_checked()
                    click_blank(art);expect(check).not_to_be_checked()
                    page.set_viewport_size({"width":390,"height":844})
                    toggle_twice(art,check)
                    click_blank(art);expect(check).to_be_checked()
                    page.screenshot(path=str(base/"card-blank-selection-mobile.png"))
                    click_blank(art);expect(check).not_to_be_checked()
                    # Shared reference picker: same card markup for all existing callers.
                    page.set_viewport_size({"width":1440,"height":950})
                    page.locator('#nav [data-op=page][data-key="0"]').click()
                    page.locator('[data-op=new][data-key=full]').click()
                    main.locator('[data-op=editorGalleryRefs]').click()
                    rcard=main.locator('[data-ref-gallery-card]').first
                    rcheck=rcard.locator('[data-ref-gallery-id]')
                    toggle_twice(rcard,rcheck)
                    click_blank(rcard);expect(rcheck).to_be_checked()
                    expect(main.locator("#refGalleryCount")).to_contain_text("1 / 20")
                    rcard.locator('[data-image-preview]').click();expect(preview).to_be_visible()
                    page.locator("#previewClose").click();expect(rcheck).to_be_checked()
                    # Native label and keyboard still toggle exactly once.
                    rcard.locator("label span").click();expect(rcheck).not_to_be_checked()
                    rcheck.focus();page.keyboard.press("Space");expect(rcheck).to_be_checked()
                    page.screenshot(path=str(base/"card-blank-selection-reference.png"))
                    click_blank(rcard);expect(rcheck).not_to_be_checked()
                    main.locator('[data-op=close]').click();expect(main.locator('[data-keyfield=name]')).to_be_visible()
                    main.locator('[data-op=close]').click();expect(main).not_to_be_visible()
                    touch=browser.new_page(viewport={"width":390,"height":844},has_touch=True,is_mobile=True)
                    touch.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                    touch.goto(addr)
                    touch.locator('#nav [data-op=page][data-key="2"]').tap()
                    touchcard=touch.locator('.art-card:has([data-art])').first
                    touchscreen=touchcard.locator('[data-art]')
                    touch.touchscreen.tap(*blank(touchcard));expect(touchscreen).to_be_checked()
                    touch.touchscreen.tap(*blank(touchcard));expect(touchscreen).not_to_be_checked()
                    touch.close()
                    assert all((works/name).read_bytes()==raw for name,raw in before.items())
                    assert not errors,errors
                    print("card selection: batch, gallery, Anima/Krea2 LoRA, reference picker, text/image/button/input exceptions, disabled, drag, text selection, keyboard, mobile touch and no mutation")
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(timeout=10)

if __name__=="__main__":
    test()
