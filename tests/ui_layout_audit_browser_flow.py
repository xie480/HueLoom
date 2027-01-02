"""Read-only visual/layout audit with an isolated service and synthetic in-memory inventory."""
import os,socket,sys,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
import uvicorn
from playwright.sync_api import sync_playwright,expect
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio,server,delivery,workflow



def toolbar_geometry(page, label, width):
    header=page.locator("#main > .page-toolbar")
    expect(header).to_be_visible()
    assert header.locator(".toolbar-actions button.primary:visible").count()<=1,(label,width)
    controls=header.locator(".toolbar-actions button:visible,.toolbar-filters > input:visible,.toolbar-filters .select-trigger:visible")
    # Polling the isolated service may replace the page between locator resolution
    # and evaluation. Sample only the mounted toolbar, not detached old elements.
    for _ in range(10):
        boxes=controls.evaluate_all("""els=>els.map(el=>{const r=el.getBoundingClientRect();return {text:el.textContent.trim()||el.placeholder,x:r.x,y:r.y,w:r.width,h:r.height}})""")
        if boxes and all(b["h"]>0 and b["w"]>0 for b in boxes):
            break
        page.wait_for_timeout(100)
    assert all(abs(b["h"]-38)<=1.0 for b in boxes),(label,width,boxes)
    assert all(b["x"]>=0 and b["x"]+b["w"]<=width+1 for b in boxes),(label,width,boxes)
    for i,a in enumerate(boxes):
        for b in boxes[i+1:]:
            assert not (a["x"]<b["x"]+b["w"]-1 and b["x"]<a["x"]+a["w"]-1 and a["y"]<b["y"]+b["h"]-1 and b["y"]<a["y"]+a["h"]-1),(label,width,a,b)
    if label in ("gallery","combos","discovery"):
        search=header.locator("#search").bounding_box()
        assert search["width"]>=min(width-30,280),(label,width,search)
    if label=="gallery":
        expect(header.locator(".toolbar-actions button")).to_have_count(5)
        expect(header.locator('[data-op="importGallery"]')).to_have_class("primary")
        expect(header.locator('[data-op="删除"]')).to_have_class("toolbar-danger")
        expect(header.locator('[data-op="photo"]')).not_to_have_class("primary")
        assert header.locator(".toolbar-group").count()==2
    if label=="combos":
        for apply in page.locator('article [data-op="apply"]').all():
            assert apply.evaluate("el=>getComputedStyle(el).color")=="rgb(255, 255, 255)"
    print("toolbar",label,width,[(b["text"],round(b["x"]),round(b["y"]),round(b["w"]),round(b["h"])) for b in boxes],flush=True)

def test():
    out=Path(os.environ["HUE_TEST_ROOT"])
    with tempfile.TemporaryDirectory(dir=out) as tmp,socket.socket() as sock:
        root=Path(tmp);works=root/"works";works.mkdir()
        source=works/"sample.png";Image.new("RGB",(900,1200),"#cfe0df").save(source)
        inventory=["fixture/alpha.safetensors","fixture/beta.safetensors","fixture/very_long_synthetic_model_name_for_wrapping.safetensors"]
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];addr=f"http://127.0.0.1:{port}"
        with (patch.multiple(studio,HOME=root,DATABASE=root/"studio.sqlite",WORKS=works),
              patch.object(delivery,"WORKS",works),patch.object(server,"WORKS",works),patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(server,"get",side_effect=lambda endpoint:inventory if endpoint=="/models/loras" else [] if endpoint in ("/models/diffusion_models","/models/upscale_models") else {"LoadImage":{"input":{"required":{"image":[[]]}}}} if endpoint=="/object_info/LoadImage" else (_ for _ in ()).throw(AssertionError("No real ComfyUI")))):
            studio.init(False)
            spec=workflow.catalog("Anima")
            card=next(x for x in spec["cards"] if not x["refine"])
            key=card["id"]
            with studio.db() as c:
                import uuid
                studio.save(c,"lora",dict(name="合成组合·较长名称用于排版验证",workflow="Anima",cards=[dict(id=key,file=spec["values"][key+"/lora_name"],strength=1,trigger="",enabled=True)]))
                full=studio.save(c,"full",dict(name="合成完整组合",config={k:v for k,v in spec.items() if k not in ("groups","cards","presets","profile")}))
                studio.save(c,"topic",dict(name="合成题材·场景",summary="测试排版",series="合成",rules="测试",binding=full))
                job=uuid.uuid4().hex
                plan=dict(graph={},config={"name":"Anima"},summary={"loras":[]},title="合成作品",group="合成",date="2027-01-01")
                c.execute("insert into jobs values(?,?,?,?,?,?,?)",(job,"完成",studio.encode(plan),studio.now(),None,"",studio.now()))
                c.execute("insert into art values(?,?,?,?,?,?,?,?)",("sample",job,str(source),"保留",source.stat().st_size,"{}",studio.digest(source),studio.now()))
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True);thread.start()
            try:
                for _ in range(100):
                    if service.started:break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    page=browser.new_page(viewport={"width":1440,"height":950})
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(addr)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    assert page.locator('#nav [data-op="page"]').evaluate_all("els=>els.map(el=>el.dataset.key)")==["0","2","6","3","4","5"]

                    for width,height in [(1440,950),(1024,768),(820,850),(390,844),(320,700)]:
                        page.set_viewport_size({"width":width,"height":height})
                        for key,label,title in [("0","workbench","生图工作台"),("2","gallery","作品图库"),("6","preset","预定队列"),("3","combos","组合管理"),("4","discovery","探索与任务"),("5","publication","发布管理")]:
                            page.locator(f'#nav [data-op="page"][data-key="{key}"]').click()
                            expect(page.locator("#main h1")).to_have_text(title)
                            assert page.locator("select:visible").count()==0,(label,width)
                            dims=page.evaluate("()=>[innerWidth,document.documentElement.scrollWidth,document.querySelector('#main').scrollWidth]")
                            assert dims[1]<=width and dims[2]<=width,(label,dims)
                            print(label,width,dims,flush=True)
                            toolbar_geometry(page,label,width)
                            page.screenshot(path=str(out/f"audit-{label}-{width}.png"))
                        # Old page key redirects to discovery instead of rendering a dead page.
                        page.evaluate("action('page','1')")
                        expect(page.locator("#main h1")).to_have_text("探索与任务")
                        page.locator('#nav [data-op=page][data-key="0"]').click()
                        # The model import dialog uses searchable custom visible list, hidden form value.
                        page.locator('[data-op="addAnimaCard"]').first.click()
                        expect(page.locator('#animaModelList')).to_be_visible()
                        expect(page.locator('#animaModel')).not_to_be_visible()
                        # Service inventory refresh updates the list; search narrows the options.
                        expect(page.locator('#animaModelList [role="option"]')).to_have_count(3)
                        page.locator('#animaModelSearch').fill("beta")
                        expect(page.locator('#animaModelList [role="option"]')).to_have_count(1)
                        page.locator('#animaModelSearch').fill("")
                        options=page.locator('#animaModelList [role="option"]')
                        options.first.focus()
                        page.keyboard.press("ArrowDown");page.keyboard.press("Enter")
                        expect(page.locator('#animaModel')).to_have_value(inventory[1])
                        expect(options.nth(1)).to_have_attribute("aria-selected","true")
                        page.screenshot(path=str(out/f"audit-model-selector-{width}.png"))
                        page.locator('#modal [data-op="close"]').click()
                    for width,height in [(1440,950),(390,844),(320,700)]:
                        page.set_viewport_size({"width":width,"height":height})
                        page.locator('#nav [data-op="page"][data-key="6"]').click()
                        page.locator('[data-op="presetNew"]').click()
                        toolbar_geometry(page,"preset-editor",width)
                        expect(page.locator('[data-op="presetPick"]')).to_be_visible()
                        name=page.locator("#presetName").bounding_box()
                        pick=page.locator('[data-op="presetPick"]').bounding_box()
                        if abs(name["y"]-pick["y"])<10:
                            assert abs(name["y"]+name["height"]-pick["y"]-pick["height"])<=1.5
                        page.screenshot(path=str(out/f"audit-preset-editor-{width}.png"))
                        page.locator('[data-op="presetList"]').click()
                        page.locator('#nav [data-op="page"][data-key="2"]').click()
                        page.locator('#artGrid [data-art]').check()
                        page.locator('.page-toolbar [data-op="删除"]').click()
                        expect(page.locator('#hue-dialog-confirm')).to_be_visible()
                        page.keyboard.press("Escape")
                        expect(page.locator('#artGrid .art-card')).to_have_count(1)
                        page.locator('.page-toolbar [data-op="photo"]').click()
                        toolbar_geometry(page,"publication-draft",width)
                        expect(page.locator('[data-dy="save"]')).to_be_visible()
                        expect(page.locator('[data-dy="prepare"]')).to_have_class("primary")
                        page.screenshot(path=str(out/f"audit-publication-draft-{width}.png"))
                        page.locator('.page-toolbar [data-op="page"]').click()
                        if page.locator('#hue-dialog').is_visible():page.locator('#hue-dialog-confirm').click()
                        expect(page.locator('#main h1')).to_have_text("作品图库")
                    comic=browser.new_page(viewport={"width":1440,"height":950})
                    comic.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                    comic.goto(addr+"/comic.html")
                    comic.locator('#files').set_input_files(source)
                    expect(comic.locator('#dimensions')).to_have_text("900 × 1200")
                    comic.locator('#search').fill("手绘无尾");comic.locator('.tile button').first.click()
                    for width,height in [(1440,950),(390,844)]:
                        comic.set_viewport_size({"width":width,"height":height})
                        assert comic.locator("select:visible").count()==0
                        comic.screenshot(path=str(out/f"audit-comic-{width}.png"))
                    assert not errors,errors
                    browser.close()
                print("PASS: six main pages, comic and model-list keyboard at desktop and narrow widths")
            finally:
                service.should_exit=True;thread.join(10)


if __name__=="__main__":test()
