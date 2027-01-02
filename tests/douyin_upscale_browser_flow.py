"""Real Chrome + real HueLoom worker, with only ComfyUI transport/results synthetic."""
import socket,sys,threading,time,os
from pathlib import Path
from unittest.mock import patch
import uvicorn
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_douyin_upscale import PublicationUpscaleTest
import studio,server,douyin_upscale as up

def test():
    case=PublicationUpscaleTest()
    case.setUp()
    try:
        cuts=dict(images=["右","全图","左"],cover="左",split=40)
        fields=case.fields([case.a],cuts)
        prior=case.api("save",version=[None,0],fields=fields)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];addr=f"http://127.0.0.1:{port}"
            with (patch.object(server,"HOST",f"127.0.0.1:{port}"),
                  patch.object(server,"ROOT",case.root),
                  patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False})):
                svc=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error",lifespan="off"))
                thr=threading.Thread(target=svc.run,kwargs={"sockets":[sock]},daemon=True);thr.start()
                try:
                    for _ in range(100):
                        if svc.started:break
                        time.sleep(.1)
                    assert svc.started
                    with sync_playwright() as engine:
                        browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                        page=browser.new_page(viewport={"width":1440,"height":950})
                        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                        errors=[];page.on("pageerror",lambda ex:errors.append(str(ex)))
                        page.goto(addr)
                        page.locator('nav [data-key="5"]').click()
                        expect(page.locator("#dy-strip button")).to_have_count(3)
                        page.locator("#dy-body").fill("未保存的正文也应保留")
                        expect(page.locator("#dy-split")).to_have_value("40")
                        page.locator('[data-dy="upscale"]').click()
                        expect(page.locator("#dy-upscale-progress")).to_be_visible()
                        expect(page.locator('[data-dy="prepare"]')).to_be_disabled()
                        with studio.db() as c:
                            operation=c.execute(f"select * from {up.TABLE}").fetchone()
                            task=up.view(c,operation)
                            assert task["total"]==1
                            assert task["fields"]["cuts"]==cuts
                            assert task["fields"]["body"]=="未保存的正文也应保留"
                            assert c.execute("select count(*) from jobs where json_extract(plan,'$.publication_upscale') is not null").fetchone()[0]==1
                        # Reload while the queued operation is still unfinished.
                        page.reload()
                        page.locator('nav [data-key="5"]').click()
                        expect(page.locator("#dy-upscale-progress")).to_be_visible()
                        case.finish(task["jobs"][0])
                        enlarged=task["jobs"][0]["id"]+"-900104-0"
                        expect(page.locator("#dy-source")).to_have_value(enlarged,timeout=15000)
                        expect(page.locator("#dy-upscale-progress")).not_to_be_visible()
                        expect(page.locator("#dy-body")).to_have_value("未保存的正文也应保留")
                        expect(page.locator("#dy-split")).to_have_value("40")
                        expect(page.locator("#dy-strip button")).to_have_count(3)
                        assert page.locator("#dy-strip button").evaluate_all("els=>els.map(e=>e.dataset.id)")==cuts["images"]
                        assert all(enlarged in p for p in page.locator("#dy-strip img").evaluate_all("els=>els.map(e=>e.getAttribute('src'))"))
                        expect(page.locator("#dy-image")).to_have_attribute("src","/media/art/"+enlarged)
                        expect(page.locator('[data-dy="prepare"]')).to_be_enabled()
                        page.set_viewport_size({"width":390,"height":844})
                        expect(page.locator('[data-dy="upscale"]')).to_be_visible()
                        assert page.evaluate("document.documentElement.scrollWidth")<=390
                        assert not errors, errors
                        browser.close()
                    with studio.db() as c:
                        assert c.execute("select count(*) from records where kind=?",(up.prep.POST,)).fetchone()[0]==3
                        previous=studio.record(c,prior[0],2)["data"]
                        assert previous["images"]==["a"] and previous["body"]=="未保存的正文也应保留"
                        saved=studio.record(c,prior[0],3)["data"]
                        assert saved["images"]==[enlarged] and saved["cuts"]==cuts
                        assert "folder" not in saved
                    case.assert_originals()
                    print("PASS: real Chrome, actual serial queue and worker archive, reload recovery, 3 slices from one 2x source, unsaved copy and proportions preserved, no submission")
                finally:
                    svc.should_exit=True;thr.join(10)
    finally:
        case.doCleanups()

if __name__=="__main__":test()
