"""Real Chrome + isolated FastAPI gallery acceptance; no platform or GPU calls."""
import os,sys,socket,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import uvicorn
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio,server,delivery

def test():
    base=Path(os.environ['HUE_TEST_ROOT'])
    with tempfile.TemporaryDirectory(dir=base) as tmp,socket.socket() as sock:
        root=Path(tmp); works=root/'works'; works.mkdir()
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]; addr=f'http://127.0.0.1:{port}'
        with (patch.multiple(studio,HOME=root,WORKS=works,DATABASE=root/'gallery.sqlite'),
              patch.object(delivery,'WORKS',works),
              patch.object(server,'WORKS',works),
              patch.object(server,'HOST',f'127.0.0.1:{port}'),
              patch.object(server,'comfy_health',return_value={'state':'offline','can_restart':False}),
              patch.object(server,'get',side_effect=AssertionError('No real ComfyUI call'))):
            studio.init(False)
            job='a'*32; stamp=studio.now()
            plan=dict(graph={},config={'name':'Anima'},summary={'loras':[]},group='Fixture',title='Gallery',date='2027-01-01')
            statuses={'old':'\u5f85\u9a8c\u6536','normal':'\u4fdd\u7559','final':'\u6210\u7247','gone':'\u5df2\u5220\u9664'}
            with studio.db() as c:
                c.execute('insert into jobs values(?,?,?,?,?,?,?)',(job,'\u5b8c\u6210',studio.encode(plan),'','', '',stamp))
                for ident,status in statuses.items():
                    path=works/(ident+'.png')
                    Image.new('RGB',(80,60),'pink').save(path)
                    c.execute('insert into art values(?,?,?,?,?,?,?,?)',(ident,job,str(path),status,path.stat().st_size,studio.encode({'title':ident}),studio.digest(path),stamp))
            svc=uvicorn.Server(uvicorn.Config(server.app,host='127.0.0.1',port=port,log_level='error',lifespan='off'))
            thread=threading.Thread(target=svc.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
            try:
                for _ in range(100):
                    if svc.started: break
                    time.sleep(.1)
                assert svc.started
                with sync_playwright() as e:
                    browser=e.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu'])
                    page=browser.new_page(viewport={'width':1366,'height':920})
                    errors=[];page.on('pageerror',lambda ex:errors.append(str(ex)))
                    page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(addr+'/') else route.abort())
                    page.goto(addr)
                    page.locator('nav [data-key="2"]').click()
                    expect(page.locator('#artGrid .art-card')).to_have_count(3)
                    expect(page.locator('[data-op="\u4fdd\u7559"],#status')).to_have_count(0)
                    expect(page.locator('#meter')).to_contain_text('\u4f5c\u54c1 3')
                    old=page.locator('.art-card:has([data-art="old"])')
                    old.locator('[data-op="\u5220\u9664"]').click()
                    expect(page.locator('#hue-dialog-confirm')).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(old).to_be_visible()
                    old.locator('[data-art]').check()
                    page.locator('[data-op="photo"]').click()
                    expect(page.locator('#dy-strip button')).to_have_count(1)
                    expect(page.locator('#dy-source')).to_have_value('old')
                    page.screenshot(path=base/'gallery-direct-douyin.png')
                    assert not errors, errors
                    browser.close()
                with studio.db() as c:
                    assert {r[0]:r[1] for r in c.execute('select id,status from art')}==statuses
                print('Gallery: real Chrome, all 3 legacy status variants shown; no retain controls; deleted hidden; cancel preserved; old artwork direct Douyin selection; DB unchanged.')
            finally:
                svc.should_exit=True;thread.join(10)

if __name__=='__main__': test()
