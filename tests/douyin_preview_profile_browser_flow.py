"""Real Chrome: profile on the actual publishing page, synthetic avatar and draft only."""
import io,json,os,socket,sys,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
import requests,uvicorn
from PIL import Image
from playwright.sync_api import expect,sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import studio,server,delivery,douyin_profile

def test():
    base=Path(os.environ["HUE_TEST_ROOT"])
    with tempfile.TemporaryDirectory(dir=base) as folder,socket.socket() as sock:
        root=Path(folder);works=root/"works";works.mkdir()
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];addr=f"http://127.0.0.1:{port}"
        with (patch.multiple(studio,HOME=root,DATABASE=root/"studio.sqlite",WORKS=works),
              patch.object(delivery,"WORKS",works),patch.object(server,"WORKS",works),patch.object(server,"ROOT",root),
              patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(server,"get",side_effect=AssertionError("No real ComfyUI call")),
              patch.object(server.douyin_prep,"open_package",return_value=[]) as opened):
            studio.init(False)
            path=works/"sample.png";Image.new("RGB",(320,480),"beige").save(path)
            avatar=root/"avatar.png";Image.new("RGB",(300,180),"purple").save(avatar)
            digest=studio.digest(path)
            fields=dict(account="draft account",title="preview title",body="preview body",tags="#sample",declaration="待核对",visibility="公开",
                        rights=False,plan="",images=["sample"],cover="sample",hashes={"sample":digest},ratio="原图")
            import douyin_prep
            with studio.db() as c:
                plan=dict(graph={},config={"name":"Anima"},summary={"loras":[]},group="Fixture",title="Synthetic",date="2027-01-02")
                c.execute("insert into jobs values(?,?,?,?,?,?,?)",("job","完成",studio.encode(plan),"","","",studio.now()))
                c.execute("insert into art values(?,?,?,?,?,?,?,?)",
                             ("sample","job",str(path),"保留",path.stat().st_size,"{}",digest,studio.now()))
            legacy_title="标"*25
            fields["title"]=legacy_title
            with studio.db() as c:
                version=studio.save(c,douyin_prep.POST,dict(fields,name=legacy_title,state="草稿"))
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True);thread.start()
            try:
                for _ in range(100):
                    if service.started:break
                    time.sleep(.1)
                assert service.started
                def api(op,data=None,status=200):
                    r=requests.post(addr+"/api/"+op,json=data or {},headers={"X-HueLoom":"local"},timeout=15)
                    assert r.status_code==status,(op,r.status_code,r.text[:250])
                    return r.json()
                with sync_playwright() as e:
                    browser=e.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    page=browser.new_page(viewport={"width":1440,"height":950})
                    page.set_default_timeout(12000)
                    page.add_init_script("Object.defineProperty(navigator, 'clipboard', {value:{writeText:async text=>{window.__copied=text}}}); window.__copied='unchanged';")
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                    errors=[];page.on("pageerror",lambda exc:errors.append(str(exc)))
                    page.goto(addr)
                    def publishing():
                        page.locator('[data-op="page"][data-key="5"]').click()
                        expect(page.locator('[data-dy="profile"]')).to_be_visible()
                        expect(page.locator('#dy-phone')).to_be_visible()
                    publishing()
                    expect(page.locator(".dy-copy strong")).to_have_text("@draft account")
                    expect(page.locator("#dy-title")).to_have_value(legacy_title)
                    expect(page.locator("#dy-title-count")).to_contain_text("25 / 20")
                    assert requests.get(addr+"/douyin-preview-avatar").status_code==404
                    page.locator("#dy-title").fill("unsaved caption")
                    page.locator('[data-dy="profile"]').click()
                    expect(page.locator(".dy-profile-dialog")).to_be_visible()
                    page.locator("#dy-profile-nickname").fill("Demo user")
                    page.locator("#dy-profile-file").set_input_files({"name":"wrong.svg","mimeType":"image/svg+xml","buffer":b"<svg/>"})
                    expect(page.locator("#dy-profile-error")).to_be_visible()
                    expect(page.locator(".dy-profile-dialog [type=submit]")).to_be_disabled()
                    page.locator("#dy-profile-file").set_input_files(avatar)
                    expect(page.locator(".dy-profile-dialog [type=submit]")).to_be_enabled()
                    page.locator(".dy-profile-dialog [type=submit]").click()
                    expect(page.locator(".dy-profile-dialog")).to_have_count(0)
                    expect(page.locator(".dy-copy strong")).to_have_text("@Demo user")
                    expect(page.locator("#dy-title")).to_have_value("unsaved caption")
                    expect(page.locator("#dy-account,#dy-plan,#dy-declaration,#dy-visibility,#dy-rights")).to_have_count(0)
                    expect(page.locator("#dy-text")).to_contain_text("unsaved caption")
                    expect(page.locator(".dy-avatar img")).to_have_attribute("src",r"/douyin-preview-avatar?v="+api("douyin-profile")["avatar"])
                    page.wait_for_function("document.querySelector('.dy-avatar img').naturalWidth===256")
                    assert page.locator(".dy-record img").get_attribute("src").startswith("/media/art/")
                    page.locator("#dy-expand").click()
                    expect(page.locator(".dy-author strong")).to_have_text("Demo user")
                    page.wait_for_function("document.querySelector('.dy-author img').naturalWidth===256")
                    page.locator("#dy-back").click()
                    page.locator('[data-dy="profile"]').click()
                    expect(page.locator("#dy-profile-nickname")).to_have_value("Demo user")
                    page.locator("#dy-profile-nickname").fill("not saved")
                    page.locator('[data-profile-cancel]').click()
                    expect(page.locator(".dy-copy strong")).to_have_text("@Demo user")
                    page.reload()
                    publishing()
                    expect(page.locator(".dy-copy strong")).to_have_text("@Demo user")
                    expect(page.locator("#dy-title")).to_have_value(legacy_title)
                    page.set_viewport_size({"width":390,"height":844})
                    page.locator('[data-dy="profile"]').click()
                    expect(page.locator("#dy-profile-nickname")).to_have_value("Demo user")
                    dialog=page.locator(".dy-profile-dialog")
                    box=dialog.bounding_box()
                    assert box["x"]>=0 and box["x"]+box["width"]<=391
                    page.locator("#dy-profile-clear").click()
                    page.locator("#dy-profile-nickname").fill("")
                    page.locator(".dy-profile-dialog [type=submit]").click()
                    expect(page.locator(".dy-copy strong")).to_have_text("@draft account")
                    assert requests.get(addr+"/douyin-preview-avatar").status_code==404
                    with studio.db() as c:
                        assert studio.record(c,*version)["data"]["title"]==legacy_title
                        assert c.execute("select count(*) from records").fetchone()[0]==1
                    assert api("douyin-profile")=={"nickname":"","avatar":""}
                    with studio.db() as c:
                        c.execute("delete from records")
                    page.reload()
                    page.locator('[data-op="page"][data-key="5"]').click()
                    expect(page.locator('#dy-phone')).to_have_count(0)
                    page.locator('[data-dy="profile"]').click()
                    expect(page.locator(".dy-profile-dialog")).to_be_visible()
                    page.locator("#dy-profile-nickname").fill("empty-page profile")
                    page.locator(".dy-profile-dialog [type=submit]").click()
                    expect(page.locator(".dy-profile-dialog")).to_have_count(0)
                    assert api("douyin-profile")["nickname"]=="empty-page profile"
                    assert requests.post(addr+"/api/douyin-profile-save",json={"nickname":"unauthorized"}).status_code==403
                    # Real entry point: select an artwork from the gallery and prepare blank fields.
                    page.set_viewport_size({"width":1440,"height":950})
                    page.locator('nav [data-key="2"]').click()
                    page.locator('[data-art="sample"]').check()
                    page.locator('[data-op="photo"]').click()
                    expect(page.locator("#dy-title")).to_have_value("")
                    title=page.locator("#dy-title")
                    counter=page.locator("#dy-title-count")
                    expect(counter).to_have_text("0 / 20")
                    title.fill("字"*20)
                    expect(title).to_have_value("字"*20)
                    expect(counter).to_have_text("20 / 20")
                    title.fill("字"*21)
                    expect(title).to_have_value("字"*20)
                    title.fill("")
                    title.evaluate("""(input)=>{input.value='字'.repeat(21);
                        input.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertFromPaste'}));}""")
                    expect(title).to_have_value("字"*20)
                    title.fill("😀"*21)
                    expect(title).to_have_value("😀"*20)
                    expect(counter).to_have_text("20 / 20")
                    title.fill("")
                    title.evaluate("""(input)=>{input.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));
                        input.value='字'.repeat(21);
                        input.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true}));}""")
                    expect(title).to_have_value("字"*21)
                    title.evaluate("(input)=>input.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}))")
                    expect(title).to_have_value("字"*20)
                    expect(counter).to_have_text("20 / 20")
                    title.fill("")
                    title.focus()
                    cdp=page.context.new_cdp_session(page)
                    cdp.send("Input.imeSetComposition",{"text":"字"*21,"selectionStart":21,"selectionEnd":21})
                    cdp.send("Input.insertText",{"text":"字"*21})
                    expect(title).to_have_value("字"*20)
                    expect(counter).to_have_text("20 / 20")
                    cdp.detach()
                    title.fill("")
                    expect(counter).to_have_text("0 / 20")
                    expect(page.locator("#dy-body")).to_have_value("")
                    expect(page.locator("#dy-tags")).to_have_value("")
                    expect(page.locator("#dy-account,#dy-plan,#dy-declaration,#dy-visibility,#dy-rights")).to_have_count(0)
                    page.locator('[data-dy="prepare"]').click()
                    expect(page.locator('#hue-dialog')).to_be_hidden()
                    expect(page.locator(".dy-result")).to_be_visible()
                    expect(page.locator("#toast")).to_contain_text("已准备素材")
                    assert page.evaluate("window.__copied")=="unchanged"
                    assert opened.call_count==1
                    with studio.db() as c:
                        record=json.loads(c.execute("select data from records where kind='douyin_photo' order by rev desc limit 1").fetchone()[0])
                    assert record["title"]=="" and not record["rights"] and not record["platform_requirements_confirmed"]
                    package=Path(record["folder"]).parent
                    assert (package / "文案.txt").read_text(encoding="utf-8")==""
                    assert len(list(Path(record["folder"]).glob("*.jpg")))==1
                    page.locator("#dy-title").fill("Title")
                    page.locator("#dy-body").fill("Description")
                    page.locator("#dy-tags").fill("#tag")
                    page.locator('[data-dy="prepare"]').click()
                    expect(page.locator('#hue-dialog')).to_be_hidden()
                    expect(page.locator("#toast")).to_contain_text("已准备并复制")
                    assert opened.call_count==2
                    assert page.evaluate("window.__copied")=="Title\nDescription\n#tag"
                    with studio.db() as c:
                        current=json.loads(c.execute("select data from records where kind='douyin_photo' order by rev desc limit 1").fetchone()[0])
                    assert Path(current["folder"]).parent != package
                    assert (Path(current["folder"]).parent / "文案.txt").read_text(encoding="utf-8")=="Title\nDescription\n#tag"
                    assert (package / "文案.txt").read_text(encoding="utf-8")==""
                    assert api("douyin-profile")["nickname"]=="empty-page profile"
                    assert not errors,errors
                    browser.close()
                print("Real Chrome: actual publishing settings, local avatar and nickname, feed/detail, draft preserved, reload, cancel, narrow and reset; direct blank and normal preparation with real packages and mocked platform handoff; 20/21 code-point title, paste and IME boundaries, legacy unchanged")
            finally:
                service.should_exit=True;thread.join(timeout=10)

if __name__=="__main__":test()
