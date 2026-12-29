"""Real Chrome + real local ComfyUI inventory; isolated database, topology, and images."""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests
import uvicorn
from PIL import Image
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio
import server
import workflow
import delivery


def check():
    original = workflow.HOME
    source = workflow.source("Anima")
    original_hash = workflow.digest(source)
    inventory = requests.get("http://127.0.0.1:8188/models/loras", timeout=8)
    inventory.raise_for_status()
    models=inventory.json()
    assert len(models)>1
    fresh_model=models[-1]
    with tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp") as folder:
        path=Path(folder); (path/"input").mkdir()
        (path/"mapping.json").write_bytes((original/"mapping.json").read_bytes())
        workflow.HOME=server.ROOT=studio.HOME=delivery.HOME=path
        studio.DATABASE=path/"studio.sqlite"; studio.WORKS=delivery.WORKS=path/"works"
        studio.init(import_combos=False)
        server.HOST="127.0.0.1:18178"
        service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=18178,log_level="error"))
        thread=threading.Thread(target=service.run,daemon=True);thread.start()
        try:
            for _ in range(100):
                if service.started:break
                time.sleep(.1)
            assert service.started
            a=path/"a.png";b=path/"b.png";c=path/"c.png"
            Image.new("RGB",(96,64),"red").save(a)
            Image.new("RGB",(64,96),"blue").save(b)
            Image.new("RGB",(64,64),"green").save(c)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="chrome",args=["--disable-gpu"])
                page=browser.new_page(viewport={"width":1450,"height":950})
                errors=[]; page.on("pageerror",lambda error:errors.append(str(error)))
                page.set_default_timeout(12000)
                # A changing server list: first hide one real model from the
                # earlier response, then allow the fresh request through.
                hide_new={"enabled":True}
                asset_calls=[]
                def asset_response(route):
                    response=route.fetch()
                    data=response.json()
                    asset_calls.append(len(data["loras"]))
                    if hide_new["enabled"]:
                        data["loras"]=[model for model in data["loras"] if model!=fresh_model]
                    route.fulfill(response=response,json=data)
                page.route("**/api/assets",asset_response)
                page.goto("http://"+server.HOST)
                page.wait_for_selector("[data-card-id]")
                expect(page.locator(".connection-badge")).to_have_attribute("data-connection-state","connected")
                original_count=page.locator("[data-card-id]").count()
                # The app calls actual backend and actual ComfyUI model inventory.
                page.locator('[data-op="addAnimaCard"]').first.click()
                expect(page.locator("#animaModel")).to_be_visible()
                expect(page.locator("#animaModelStatus")).to_contain_text("已从 ComfyUI 刷新")
                assert fresh_model not in page.locator("#animaModel").locator("option").evaluate_all("(es)=>es.map(e=>e.value)")
                selected=page.locator("#animaModel").input_value()
                old_calls=len(asset_calls)
                hide_new["enabled"]=False
                page.locator("#modal [data-op=refreshLoras]").click()
                expect(page.locator("#animaModelStatus")).to_contain_text("已从 ComfyUI 刷新")
                page.wait_for_function("(name)=>[...document.querySelector('#animaModel').options].some(o=>o.value===name)",arg=fresh_model)
                assert len(asset_calls)>old_calls
                assert page.locator("#animaModel").input_value()==selected
                page.locator("#animaModel").select_option(index=0)
                page.locator('[data-op="confirmAddAnimaCard"]').click()
                expect(page.locator("[data-card-id]")).to_have_count(original_count+1)
                layout=json.loads((path/"anima-card-layout.json").read_text(encoding="utf8"))["layout"]
                key=layout["added"][0]["id"]
                card=page.locator('[data-card-id="'+key+'"]')
                expect(card).to_be_visible()
                expect(card.locator('[data-param="'+key+'/enabled"]')).not_to_be_checked()
                # Keyboard-accessible buttons and drag are both available.
                group=page.locator("[data-lora-section]").first.locator("[data-card-id]")
                pos=group.count()-1
                anchor=group.nth(pos-1)
                anchor_id=anchor.get_attribute("data-card-id")
                card.locator("[data-drag-card]").drag_to(anchor,target_position={"x":10,"y":8})
                expect(group.nth(pos-1)).to_have_attribute("data-card-id",key)
                card.locator('[data-op="moveAnimaDown"]').click()
                expect(group.nth(pos)).to_have_attribute("data-card-id",key)
                assert anchor_id!=key
                card.locator("[data-anima-ref-upload]").set_input_files([str(a),str(b)])
                expect(card.locator(".managed-reference")).to_have_count(2)
                card.locator('[data-op="coverAnimaRef"]').click()
                expect(card.locator(".ref-cover")).to_have_count(1)
                card.locator("a[data-image-preview]").first.click()
                expect(page.locator("#imagePreview")).to_be_visible()
                expect(page.locator("#previewCount")).to_have_text("1 / 2")
                page.locator("#previewNext").click()
                expect(page.locator("#previewCount")).to_have_text("2 / 2")
                page.locator("#previewClose").click()
                with page.expect_file_chooser() as event:
                    card.locator('[data-op="replaceAnimaRef"]').first.click()
                event.value.set_files(str(c))
                expect(card.locator(".managed-reference")).to_have_count(2)
                page.wait_for_function("(id)=>JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1')).Anima.config.anima_layout.order.includes(id)",arg=key)
                page.reload()
                expect(page.locator('[data-card-id="'+key+'"] .managed-reference')).to_have_count(2)
                card=page.locator('[data-card-id="'+key+'"]')
                card.locator('[data-op="removeAnimaRef"]').first.click()
                expect(page.locator("#hue-dialog")).to_be_visible()
                page.locator("#hue-dialog-confirm").click()
                expect(card.locator(".managed-reference")).to_have_count(1)
                # Pick two artwork originals from the actual isolated gallery.
                studio.WORKS.mkdir(exist_ok=True)
                raw={}
                with studio.db() as db:
                    db.execute("insert into jobs values(?,?,?,?,?,?,?)",("ref-gallery-job","完成",json.dumps({"title":"参考图图库测试","graph":{}}),"","","",studio.now()))
                    for ident,color in [("gallery-one","orange"),("gallery-two","purple")]:
                        img=studio.WORKS/(ident+".png")
                        Image.new("RGB",(48,36),color).save(img)
                        raw[img]=img.read_bytes()
                        db.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,"ref-gallery-job",str(img),"待验收",img.stat().st_size,json.dumps({"title":ident}),"fixture",studio.now()))
                card.locator('[data-op="galleryAnimaRefs"]').click()
                expect(page.locator("#refGalleryGrid")).to_be_visible()
                expect(page.locator("#refGalleryGrid input[data-ref-gallery-id]")).to_have_count(2)
                page.locator("#refGalleryGrid a[data-image-preview]").first.click()
                expect(page.locator("#imagePreview")).to_be_visible()
                page.locator("#previewClose").click()
                page.locator("#refGalleryGrid input[data-ref-gallery-id=gallery-one]").check()
                page.locator("#refGallerySearch").fill("gallery-two")
                page.locator("#refGalleryGrid input[data-ref-gallery-id=gallery-two]").check()
                page.locator("#refGallerySearch").fill("")
                expect(page.locator("#refGalleryCount")).to_contain_text("2 / 20")
                page.locator('[data-op="confirmGalleryRefs"]').click()
                expect(page.locator("#modal")).not_to_be_visible()
                expect(card.locator(".managed-reference")).to_have_count(3)
                for img,original in raw.items():assert img.read_bytes()==original
                card.locator('[data-op="deleteAnimaCard"]').click()
                expect(page.locator("#hue-dialog")).to_be_visible()
                page.locator("#hue-dialog-confirm").click()
                expect(page.locator("[data-card-id]")).to_have_count(original_count)
                page.reload()
                expect(page.locator("[data-card-id]")).to_have_count(original_count)
                assert not errors, errors
                browser.close()
            assert workflow.digest(source)==original_hash
            assert len(json.loads((path/"anima-card-layout.json").read_text(encoding="utf8"))["layout"]["added"])==0
            print("Browser PASS: real model list refresh, add, drag, multi-upload, cover, lightbox navigation, replace, reload, unlink, gallery multi-import, original preservation, delete and persistence.")
        finally:
            service.should_exit=True;thread.join(timeout=10)


if __name__=="__main__":check()
