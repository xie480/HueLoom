"""Real Chrome coverage for full and LoRA combo preview editing on an isolated service."""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from PIL import Image
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio
import server
import workflow
import delivery


def check():
    original=workflow.HOME
    with tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp") as folder:
        root=Path(folder)
        previews=root/"input"/"anima_combo_examples";previews.mkdir(parents=True)
        (root/"mapping.json").write_bytes((original/"mapping.json").read_bytes())
        workflow.HOME=server.ROOT=studio.HOME=delivery.HOME=root
        studio.DATABASE=root/"studio.sqlite";studio.WORKS=delivery.WORKS=root/"works";studio.WORKS.mkdir()
        studio.init(import_combos=False)
        paths={}
        for name,color in [("legacy","black"),("red","red"),("blue","blue"),("green","green"),
                           ("gallery-one","orange"),("gallery-two","purple")]:
            path=(previews if name=="legacy" else studio.WORKS if name.startswith("gallery") else root)/(name+".png")
            Image.new("RGB",(48,36),color).save(path)
            paths[name]=path
        original_bytes={name:path.read_bytes() for name,path in paths.items()}
        full={"name":"Complete fixture","config":{"name":"Krea2","values":{}}}
        lora={"name":"Locked fixture","cards":[],"refs":[{"file":"legacy.png","evidence":{"test":1}}]}
        with studio.db() as c:
            for key,kind,data in [("full-fixture","full",full),("lora-fixture","lora",lora)]:
                c.execute("insert into records values(?,1,?,?,?)",(key,kind,studio.encode(data),studio.now()))
            c.execute("insert into jobs values(?,?,?,?,?,?,?)",("gallery-job","\u5b8c\u6210",json.dumps({"title":"Gallery fixture","graph":{}}),"","","",studio.now()))
            for ident in ("gallery-one","gallery-two"):
                path=paths[ident]
                c.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,"gallery-job",str(path),"\u5f85\u9a8c\u6536",path.stat().st_size,json.dumps({"title":ident}),"fixture",studio.now()))
        server.HOST="127.0.0.1:18184"
        service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=18184,log_level="error"))
        thread=threading.Thread(target=service.run,daemon=True);thread.start()
        try:
            for _ in range(100):
                if service.started:break
                time.sleep(.1)
            assert service.started
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="chrome",args=["--disable-gpu"])
                for width,height,key,existing in [(1450,810,"lora-fixture",1),(390,780,"full-fixture",0)]:
                    page=browser.new_page(viewport={"width":width,"height":height})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto("http://"+server.HOST)
                    nav=page.locator('#nav [data-op="page"][data-key="3"]')
                    expect(nav).to_be_visible();nav.click()
                    panel=page.locator('[data-combo-ref-key="'+key+'@1"]')
                    expect(panel).to_be_visible()
                    expect(panel.locator(".managed-reference")).to_have_count(existing)
                    with page.expect_file_chooser() as event:
                        panel.locator('[data-op="uploadComboRefs"]').click()
                    assert event.value.is_multiple()
                    event.value.set_files([str(paths["red"]),str(paths["blue"])])
                    expect(panel.locator(".managed-reference")).to_have_count(existing+2)
                    last=panel.locator(".managed-reference a").last.get_attribute("href")
                    panel.locator('[data-op="coverComboRef"]').last.click()
                    expect(panel.locator(".managed-reference a").first).to_have_attribute("href",last)
                    panel.locator(".managed-reference a").first.click()
                    expect(page.locator("#imagePreview")).to_be_visible()
                    page.locator("#previewNext").click()
                    expect(page.locator("#previewCount")).to_contain_text("2 /")
                    page.locator("#previewClose").click()
                    with page.expect_file_chooser() as event:
                        panel.locator('[data-op="replaceComboRef"]').first.click()
                    assert not event.value.is_multiple()
                    event.value.set_files(str(paths["green"]))
                    expect(panel.locator(".managed-reference a").first).not_to_have_attribute("href",last)
                    panel.locator('[data-op="removeComboRef"]').last.click()
                    expect(page.locator("#hue-dialog")).to_be_visible()
                    page.locator("#hue-dialog-confirm").click()
                    expect(panel.locator(".managed-reference")).to_have_count(existing+1)
                    panel.locator('[data-op="galleryComboRefs"]').click()
                    expect(page.locator("#refGalleryGrid")).to_be_visible()
                    for ident in ("gallery-one","gallery-two"):
                        page.locator("#refGalleryGrid input[data-ref-gallery-id="+ident+"]").check()
                    expect(page.locator("#refGalleryCount")).to_contain_text("2 / 20")
                    page.locator('[data-op="confirmComboGalleryRefs"]').click()
                    expect(page.locator("#modal")).not_to_be_visible()
                    expect(panel.locator(".managed-reference")).to_have_count(existing+3)
                    page.reload()
                    expect(nav).to_be_visible();nav.click()
                    expect(panel.locator(".managed-reference")).to_have_count(existing+3)
                    assert not errors, errors
                    page.close()
                browser.close()
            with studio.db() as c:
                for key,data in [("full-fixture",full),("lora-fixture",lora)]:
                    assert studio.record(c,key,1)["data"]==data
                    assert c.execute("select count(*) from records where id=?",(key,)).fetchone()[0]==1
            for name,path in paths.items():assert path.read_bytes()==original_bytes[name]
            print("PASS: desktop LoRA/mobile full previews, upload/cover/lightbox/replace/unlink/gallery/reload, originals and generation records unchanged")
        finally:
            service.should_exit=True;thread.join(timeout=10)


if __name__=="__main__":check()
