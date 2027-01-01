"""Real Chrome verifies aspect choice, rounded dimensions, manual edits, swap and reload."""
import os,sys,socket,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
import uvicorn
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio,server

def test():
    base=Path(os.environ['HUE_TEST_ROOT'])
    with tempfile.TemporaryDirectory(dir=base) as tmp,socket.socket() as sock:
        root=Path(tmp); works=root/'works'; works.mkdir()
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]; addr=f'http://127.0.0.1:{port}'
        with (patch.multiple(studio,HOME=root,WORKS=works,DATABASE=root/'aspect.sqlite'),
              patch.object(server,'HOST',f'127.0.0.1:{port}'),
              patch.object(server,'comfy_health',return_value={'state':'offline','can_restart':False}),
              patch.object(server,'get',side_effect=AssertionError('No real ComfyUI request'))):
            studio.init(False)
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
                    page.set_default_timeout(5000)
                    errors=[];page.on('pageerror',lambda ex:errors.append(str(ex)))
                    page.route('**/*',lambda r:r.continue_() if r.request.url.startswith(addr+'/') else r.abort())
                    page.goto(addr)
                    def select(key,value):
                        page.locator(f'#{key} + button').click()
                        page.locator(f'#{key}-menu [data-choice="{value}"]').click()
                    def verify(key,label):
                        expect(page.locator('#aspect')).to_have_value(key,timeout=2000)
                        expect(page.locator('#aspect + button span')).to_have_text(label)
                        expect(page.locator(f'#aspect-menu [data-choice="{key}"]')).to_have_attribute('aria-selected','true')
                        expect(page.locator('#aspect-menu [aria-selected="true"]')).to_have_count(1)
                    for name,prefix in [('Anima','1945/resolution_custom_'),('Krea2','508/')]:
                        if name=='Krea2': select('workflow',name)
                        w=page.locator(f'[data-param="{prefix}width"]');h=page.locator(f'[data-param="{prefix}height"]')
                        expect(w).to_be_visible()
                        w.fill('1096');h.fill('1096')
                        select('aspect','1.5');verify('1.5','2 : 3')
                        assert int(h.input_value())>int(w.input_value())
                        select('aspect','0.66666667');verify('0.66666667','3 : 2')
                        assert int(w.input_value())>int(h.input_value())
                        select('aspect','1');verify('1','1 : 1')
                        assert w.input_value()==h.input_value()
                        select('aspect','1.77777778');verify('1.77777778','9 : 16')
                        before=(w.input_value(),h.input_value())
                        page.locator('[data-op="swapDimensions"]').click()
                        verify('0.5625','16 : 9')
                        assert (w.input_value(),h.input_value())==before[::-1]
                        page.reload();verify('0.5625','16 : 9')
                        w.fill('768');h.fill('1152');verify('1.5','2 : 3')
                        expect(h).to_be_focused()
                        h.fill('1232');verify('','\u81ea\u5b9a\u4e49')
                        h.fill('');verify('','\u81ea\u5b9a\u4e49')
                        select('aspect','1');verify('','\u81ea\u5b9a\u4e49')
                        assert h.input_value()=='' and w.input_value()=='768'
                        h.fill('1152');verify('1.5','2 : 3')
                        page.screenshot(path=base/(name+'-aspect.png'))
                    assert not errors,errors
                    browser.close()
                print('Aspect: Anima and Krea2 actual Chrome; choice, rounded dimensions, swap, reload, input focus and custom passed.')
            finally:
                svc.should_exit=True;thread.join(10)

if __name__=='__main__':test()
