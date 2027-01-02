"""Real Chrome, isolated API, actual image moves; HUE_NATIVE_TEST=1 enables the real Windows picker."""
import os,sys,socket,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext
from PIL import Image
import uvicorn
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio,server,delivery,lora_import

def test():
    base=Path(os.environ["HUE_TEST_ROOT"])
    native=os.getenv("HUE_NATIVE_TEST")=="1"
    with tempfile.TemporaryDirectory(dir=base) as tmp,socket.socket() as sock:
        root=Path(tmp); works=root/"works"; works.mkdir()
        original=root/"source";original.mkdir()
        files=[original/"banana.png",original/"image2.webp"]
        for i,p in enumerate(files): Image.new("RGB",(80,60),["pink","blue"][i]).save(p)
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]; addr=f"http://127.0.0.1:{port}"
        with (patch.multiple(studio,HOME=root,WORKS=works,DATABASE=root/"gallery.sqlite"),
              patch.object(delivery,"WORKS",works),patch.object(server,"WORKS",works),
              patch.object(server,"HOST",f"127.0.0.1:{port}"),
              (nullcontext() if native else patch.object(lora_import,"native_pick",return_value=list(map(str,files)))),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(server,"get",side_effect=AssertionError("No real ComfyUI call"))):
            studio.init(False)
            svc=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error",lifespan="off"))
            thread=threading.Thread(target=svc.run,kwargs={"sockets":[sock]},daemon=True);thread.start()
            try:
                for _ in range(100):
                    if svc.started:break
                    time.sleep(.1)
                assert svc.started
                with sync_playwright() as e:
                    browser=e.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    page=browser.new_page(viewport={"width":1366,"height":920})
                    errors=[];page.on("pageerror",lambda ex:errors.append(str(ex)))
                    page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(addr+"/") else route.abort())
                    page.goto(addr)
                    page.locator('nav [data-key="2"]').click()
                    page.locator('[data-op="importGallery"]').click()
                    if native:
                        from gallery_native_picker import choose
                        choose(files)
                    expect(page.locator("#hue-dialog-message")).to_contain_text("banana.png")
                    expect(page.locator("#hue-dialog-message")).to_contain_text("image2.webp")
                    assert all(p.exists() for p in files)
                    page.keyboard.press("Escape")
                    expect(page.locator("#hue-dialog")).not_to_be_visible()
                    assert all(p.exists() for p in files)
                    page.locator('[data-op="importGallery"]').click()
                    if native: choose(files)
                    page.locator("#hue-dialog-confirm").click()
                    cards=page.locator("#artGrid .art-card")
                    expect(cards).to_have_count(2)
                    expect(cards.first).to_contain_text("外部导入 · 无生成参数")
                    expect(cards.locator('[data-op="retry"],[data-op="copyPositive"],[data-op="reuse"],[data-op="upscale"]')).to_have_count(0)
                    assert not any(p.exists() for p in files)
                    # Poll directly through Playwright instead of page.wait_for_function,
                    # whose internal eval may be denied by the application's strict CSP.
                    for _ in range(50):
                        if cards.locator("img").evaluate_all("imgs=>imgs.length===2&&imgs.every(i=>i.complete&&i.naturalWidth>0)"):
                            break
                        page.wait_for_timeout(100)
                    else:
                        raise AssertionError("Both gallery thumbnails must load")
                    page.locator("#search").fill("banana")
                    expect(cards.locator("visible=true")).to_have_count(1)
                    page.locator("#search").fill("")
                    page.locator("nav [data-key='4']").click()
                    expect(page.locator("#jobs [data-state='外部导入']")).to_have_count(0)
                    page.locator("nav [data-key='2']").click()
                    expect(cards).to_have_count(2)
                    assert not errors,errors
                    browser.close()
                with studio.db() as c:
                    assert c.execute("select count(*) from art").fetchone()[0]==2
                    assert c.execute("select count(*) from jobs where confirmed is not null").fetchone()[0]==0
                print("PASS: "+("native Windows chooser + " if native else "")+"Chrome import, cancellation, two-file move, thumbnails, filter, no generation actions")
            finally:
                svc.should_exit=True;thread.join(10)
if __name__=="__main__":test()
