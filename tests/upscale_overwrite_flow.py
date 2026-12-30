"""Real Chrome UI covering explicit overwrite options on an isolated API service."""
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
import delivery
import workflow
import server


def check():
    with tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp") as folder:
        root=Path(folder)
        (root/"mapping.json").write_bytes((workflow.HOME/"mapping.json").read_bytes())
        workflow.HOME=server.ROOT=studio.HOME=delivery.HOME=root
        studio.DATABASE=root/"studio.sqlite"
        studio.WORKS=delivery.WORKS=root/"works"
        studio.init(import_combos=False)
        config=workflow.catalog("Anima")
        for name in ("groups","cards","presets","profile"):
            config.pop(name)
        config["values"]["2189/switch"]=False
        with studio.db() as c:
            job,plan=studio.prepare(c,config,"Browser fixture")
            output=root/"HueLoom"/job
            output.mkdir(parents=True)
            Image.new("RGB",(32,32),"blue").save(output/"sample.png")
            studio.archive(c,job,plan,{"outputs":{"775":{"images":[{"filename":"sample.png","type":"output","subfolder":"HueLoom/"+job}]}}},root)
            ident=c.execute("select id from art where job=?",(job,)).fetchone()[0]

        server.HOST="127.0.0.1:18231"
        service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=18231,log_level="error"))
        thread=threading.Thread(target=service.run,daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if service.started: break
                time.sleep(.1)
            assert service.started
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="chrome",args=["--disable-gpu"])
                page=browser.new_page(viewport={"width":1450,"height":810})
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto("http://"+server.HOST)
                switch=page.locator('[data-param="2189/switch"]')
                option=page.locator('[data-overwrite-upscale]')
                expect(switch).to_be_visible()
                if switch.is_checked():switch.uncheck()
                expect(option).to_have_count(0)
                switch.check()
                expect(option).to_be_visible()
                expect(option).not_to_be_checked()
                option.check()
                expect(option).to_be_checked()
                switch.uncheck()
                expect(option).to_have_count(0)
                switch.check()
                expect(option).not_to_be_checked()
                option.check()
                page.locator('.generation-dock [data-op="generate"]').click()
                expect(page.locator("#workspaceProgress")).to_contain_text("排队 1",timeout=15000)
                with studio.db() as c:
                    # browser submits the frozen config; no worker starts generation
                    plans=[json.loads(r[0]) for r in c.execute("select plan from jobs where state='排队'")]
                    assert len(plans)==1 and plans[0]["config"]["overwrite_upscale"] is True
                page.locator('#nav [data-op="page"][data-key="2"]').click()
                upscale=page.locator('[data-op="upscale"][data-key="'+ident+'"]')
                expect(upscale).to_be_visible()
                dialog=page.locator('#hue-dialog')
                upscale.click()
                expect(dialog).to_be_visible()
                expect(dialog.locator('#hue-dialog-alternative')).to_be_focused()
                page.keyboard.press("Escape")
                expect(dialog).not_to_be_visible()
                with studio.db() as c:
                    assert c.execute("select count(*) from jobs where json_extract(plan,'$.upscale')=1").fetchone()[0]==0
                for button,overwrite in [("#hue-dialog-alternative",False),("#hue-dialog-confirm",True)]:
                    upscale.click()
                    dialog.locator(button).click()
                    expect(page.locator('#modalTitle')).to_be_visible()
                    with studio.db() as c:
                        plan=json.loads(c.execute("select plan from jobs where json_extract(plan,'$.upscale')=1 order by rowid desc limit 1").fetchone()[0])
                        assert plan["overwrite_upscale"] is overwrite
                    page.locator('#modal .dialog-close').click()
                assert not errors,errors
                browser.close()
            print("PASS: real Chrome final-upscale conditional default off, payload snapshot, safe focus/escape and both explicit standalone choices")
        finally:
            service.should_exit=True
            thread.join(timeout=10)

if __name__=="__main__":check()
