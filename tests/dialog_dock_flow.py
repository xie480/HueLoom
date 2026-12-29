"""Real Chrome geometry and scrolling checks for shared modal chrome and generation dock."""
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

def is_clickable(locator):
    return locator.evaluate("""n=>{const r=n.getBoundingClientRect();
    return r.width>0&&r.height>0&&r.top>=0&&r.bottom<=innerHeight&&
    n.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))}""")

def fixed_close(page, modal, scroller):
    close=page.locator(modal+' .dialog-close')
    body=page.locator(scroller)
    expect(close).to_be_visible()
    page.wait_for_timeout(280)  # Wait for the existing opening motion.
    assert body.evaluate('n=>n.scrollHeight>n.clientHeight'), 'test requires overflow'
    before=close.bounding_box()
    body.evaluate('n=>n.scrollTop=n.scrollHeight')
    assert body.evaluate('n=>n.scrollTop>0'), 'body did not scroll'
    after=close.bounding_box()
    assert abs(before["y"]-after["y"])<1 and abs(before["x"]-after["x"])<1
    assert is_clickable(close), 'close blocked after scroll'
    close.click()
    expect(page.locator(modal)).not_to_be_visible()

def check():
    original=workflow.HOME
    with tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp") as folder:
        path=Path(folder);(path/"input").mkdir()
        (path/"mapping.json").write_bytes((original/"mapping.json").read_bytes())
        workflow.HOME=server.ROOT=studio.HOME=delivery.HOME=path
        studio.DATABASE=path/"studio.sqlite";studio.WORKS=delivery.WORKS=path/"works"
        studio.init(import_combos=False)
        server.HOST="127.0.0.1:18180"
        service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=18180,log_level="error"))
        thread=threading.Thread(target=service.run,daemon=True);thread.start()
        try:
            for _ in range(100):
                if service.started:break
                time.sleep(.1)
            assert service.started
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="chrome",args=["--disable-gpu"])
                for width,height in [(1450,750),(390,680)]:
                    page=browser.new_page(viewport={"width":width,"height":height})
                    page.goto("http://"+server.HOST)
                    page.wait_for_selector('[data-op="addAnimaCard"]')
                    generate=page.locator('.generation-dock [data-op="generate"]')
                    expect(generate).to_be_visible()
                    assert is_clickable(generate),(width,'not clickable at top')
                    jump=page.locator('#pageJump')
                    up=jump.locator('button[data-direction="up"]')
                    down=jump.locator('button[data-direction="down"]')
                    expect(jump).to_have_attribute('data-position','top')
                    expect(up).not_to_be_visible()
                    expect(down.locator('span')).to_be_visible()
                    assert is_clickable(down)

                    def check_middle():
                        page.evaluate('window.scrollTo(0,(document.scrollingElement.scrollHeight-innerHeight)/2)')
                        expect(jump).to_have_attribute('data-position','middle')
                        for arrow in (up,down):
                            expect(arrow).to_be_visible()
                            expect(arrow.locator('span')).not_to_be_visible()
                            assert is_clickable(arrow), (width,'arrow obscured')
                        dock=page.locator('.generation-dock').bounding_box()
                        jb=jump.bounding_box()
                        assert jb['x']+jb['width']<=dock['x'] or jb['y']+jb['height']<=dock['y']

                    check_middle()
                    down.click()
                    expect(jump).to_have_attribute('data-position','bottom')
                    assert page.evaluate('document.scrollingElement.scrollHeight-innerHeight-scrollY<=12')
                    expect(down).not_to_be_visible()
                    expect(up.locator('span')).to_be_visible()
                    assert is_clickable(up)
                    up.click()
                    page.wait_for_function('()=>window.scrollY<=1')
                    expect(jump).to_have_attribute('data-position','top')
                    check_middle()
                    up.click()
                    page.wait_for_function('()=>window.scrollY<=1')
                    expect(jump).to_have_attribute('data-position','top')
                    down.click()
                    expect(jump).to_have_attribute('data-position','bottom')
                    up.click()
                    page.wait_for_function('()=>window.scrollY<=1')
                    expect(jump).to_have_attribute('data-position','top')

                    before=generate.bounding_box()
                    page.evaluate('window.scrollTo(0,document.documentElement.scrollHeight)')
                    page.wait_for_timeout(100)
                    assert page.evaluate('window.scrollY')>0
                    after=generate.bounding_box()
                    assert abs(before['y']-after['y'])<1 and abs(before['x']-after['x'])<1,(before,after)
                    assert is_clickable(generate),(width,'not clickable at bottom')
                    page.evaluate('window.scrollTo(0,0)')
                    page.locator('[data-op="addAnimaCard"]').first.click()
                    expect(page.locator('#modalTitle')).to_be_visible()
                    # Use a shorter viewport on desktop and mobile to reliably
                    # exercise the actual model picker overflowing its body.
                    page.set_viewport_size({"width":width,"height":390})
                    fixed_close(page,'#modal','#sheet')
                    page.set_viewport_size({"width":width,"height":height})
                    page.locator('#nav [data-op="page"][data-key="2"]').click()
                    expect(page.locator('.generation-dock')).to_have_count(0)
                    page.close()
                page=browser.new_page(viewport={"width":480,"height":300})
                page.goto("http://"+server.HOST+"/comic.html")
                page.locator('#projects').click()
                expect(page.locator('#panelTitle')).to_be_visible()
                # The panel has few projects in a clean fixture. Add test-only
                # rows to exercise the same shared body and real close control.
                page.locator('#content').evaluate("""n=>{for(let i=0;i<20;i++){const p=document.createElement('p');p.textContent='Layout fixture '+i;n.append(p)}}""")
                fixed_close(page,'#panel','#content')
                browser.close()
            print("PASS: desktop/mobile fixed generation dock; actual overflowing model picker and comic panel; click targets and nav isolation")
        finally:
            service.should_exit=True;thread.join(timeout=10)

if __name__=="__main__":check()
