"""Real Chrome test for a deterministic tail-free editable comic bubble."""
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from PIL import Image, ImageChops
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import delivery
import server
import studio


def test():
    root=Path(os.environ["HUE_TEST_ROOT"]).resolve()
    with tempfile.TemporaryDirectory(dir=root) as tmp,socket.socket() as sock:
        work=Path(tmp)
        original=work/"source.png"
        Image.new("RGB",(900,1200),"#cedada").save(original)
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        address=f"http://127.0.0.1:{port}"
        with (patch.multiple(studio,HOME=work,WORKS=work,DATABASE=work/"db"),
              patch.object(delivery,"WORKS",work),patch.object(server,"WORKS",work),
              patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"get",side_effect=AssertionError("No real ComfyUI"))):
            studio.init(import_combos=False)
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if service.started:break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    context=browser.new_context(viewport={"width":1440,"height":940},accept_downloads=True)
                    context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(address+"/") else route.abort())
                    page=context.new_page()
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(address+"/comic.html")
                    page.locator("#files").set_input_files(original)
                    expect(page.locator("#dimensions")).to_have_text("900 × 1200")
                    page.locator("#search").fill("手绘无尾")
                    expect(page.locator(".tile")).to_have_count(1)
                    page.locator(".tile button").first.click()
                    expect(page.locator("#props")).to_contain_text("显示尾巴")
                    expect(page.get_by_label("尾 X",exact=True)).to_have_count(0)
                    expect(page.get_by_label("填充",exact=True)).to_have_value("#cfe6bd")
                    expect(page.get_by_role("button",name="竖排",exact=True)).to_be_visible()
                    page.get_by_label("台词").fill("别走！")
                    page.get_by_text("位置、尺寸与旋转",exact=True).click()
                    def numeric(label,value):
                        field=page.get_by_label(label,exact=True)
                        if not field.is_visible():
                            page.get_by_text("位置、尺寸与旋转",exact=True).click()
                        field.fill(str(value))
                        field.press("Tab")
                    for name,value in [("宽",128),("高",430),("X",680),("Y",420)]:
                        numeric(name,value)
                    page.locator(".tile button").first.click()
                    page.get_by_role("button",name="竖排",exact=True).click()
                    expect(page.get_by_role("button",name="横排",exact=True)).to_be_visible()
                    page.get_by_label("台词").fill("等等我")
                    page.get_by_label("填充",exact=True).fill("#ffffff")
                    page.get_by_label("线色",exact=True).fill("#4c2e37")
                    numeric("线宽",6)
                    numeric("透明度 %",80)
                    for name,value in [("宽",370),("高",160),("X",320),("Y",800)]:
                        numeric(name,value)
                    expect(page.locator(".layer")).to_have_count(2)
                    expect(page.locator("#saved")).to_have_text("✓ 已保存")
                    page.screenshot(path=str(root/"comic-handdrawn-bubble-editor.png"))
                    def download(path):
                        with page.expect_download() as result:
                            page.locator("#export").click()
                            page.get_by_text("下载 PNG",exact=True).click()
                        result.value.save_as(path)
                    export=root/"comic-handdrawn-bubble-export.png"
                    download(export)
                    with Image.open(export) as image:
                        assert image.size==(900,1200)
                        # Both adjusted bubbles are visible, no tail outside their bounds.
                        assert image.getpixel((680,255))[:3] == (207,230,189)
                        assert image.getpixel((680,655))[:3] == (206,218,218)
                        assert image.getpixel((320,740))[:3] != (206,218,218)
                    page.reload()
                    expect(page.locator(".layer")).to_have_count(2)
                    expect(page.locator("#dimensions")).to_have_text("900 × 1200")
                    reopened=root/"comic-handdrawn-bubble-reopened.png"
                    download(reopened)
                    with Image.open(export) as old,Image.open(reopened) as new:
                        assert ImageChops.difference(old.convert("RGB"),new.convert("RGB")).getbbox() is None
                    assert not errors,errors
                    context.close()
                    browser.close()
                print("PASS: actual comic editor, vertical/horizontal bubble, color/stroke/opacity, size/position, PNG and restored export")
            finally:
                service.should_exit=True
                thread.join(5)


if __name__=="__main__":test()
