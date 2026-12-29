"""End-to-end native Windows picker -> isolated API -> actual file move -> browser refresh."""
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio
import server
import workflow
import delivery

def check():
    original=workflow.HOME
    with tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp") as folder:
        path=Path(folder)
        (path/"input").mkdir()
        target=path/"models"/"loras"
        target.mkdir(parents=True)
        (path/"mapping.json").write_bytes((original/"mapping.json").read_bytes())
        fixture=path/"HueLoom-native-picker-fixture.safetensors"
        fixture.write_bytes(b"isolated test fixture")
        workflow.HOME=server.ROOT=studio.HOME=delivery.HOME=path
        studio.DATABASE=path/"studio.sqlite";studio.WORKS=delivery.WORKS=path/"works"
        studio.init(import_combos=False)
        # Keep the actual running ComfyUI inventory available but expose the
        # isolated fixture only to this separate server, never production.
        real_get=server.get
        def inventory(url):
            value=real_get(url)
            return value+[p.name for p in target.glob("*.safetensors")] if url=="/models/loras" else value
        server.get=inventory
        server.HOST="127.0.0.1:18179"
        service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=18179,log_level="error"))
        thread=threading.Thread(target=service.run,daemon=True);thread.start()
        try:
            for _ in range(100):
                if service.started:break
                time.sleep(.1)
            assert service.started
            print("FIXTURE="+str(fixture),flush=True)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="chrome",args=["--disable-gpu"])
                page=browser.new_page(viewport={"width":1450,"height":950})
                page.set_default_timeout(90000)
                errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto("http://"+server.HOST)
                page.wait_for_selector('[data-op="addAnimaCard"]')
                page.locator('[data-op="addAnimaCard"]').first.click()
                expect(page.locator("#animaModel")).to_be_visible()
                page.locator('[data-op="importAnimaLoras"]').click()
                print("OPENED_PICKER",flush=True)
                expect(page.locator("#hue-dialog")).to_be_visible(timeout=90000)
                expect(page.locator("#hue-dialog-message")).to_contain_text(fixture.name)
                expect(page.locator("#hue-dialog-message")).to_contain_text(str(target))
                assert fixture.exists() and not (target/fixture.name).exists()
                page.locator("#hue-dialog-confirm").click()
                page.wait_for_function("(name)=>document.querySelector('#animaModel').value===name",arg=fixture.name)
                assert not fixture.exists()
                assert (target/fixture.name).read_bytes()==b"isolated test fixture"
                assert not errors,errors
                print("PASS: actual native select, confirmation, Windows move, browser refresh and selection",flush=True)
                browser.close()
        finally:
            service.should_exit=True;thread.join(timeout=10)
if __name__=="__main__":check()
