"""Real Chrome regression: importing LoRA combinations never replaces creative configuration."""
import os,socket,sys,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
import uvicorn
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio,server,delivery,workflow


def test():
    base=Path(os.environ["HUE_TEST_ROOT"])
    with tempfile.TemporaryDirectory(dir=base) as tmp,socket.socket() as sock:
        root=Path(tmp);works=root/"works";works.mkdir()
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];addr=f"http://127.0.0.1:{port}"
        with (patch.multiple(studio,HOME=root,DATABASE=root/"studio.sqlite",WORKS=works),
              patch.object(delivery,"WORKS",works),patch.object(server,"WORKS",works),patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(server,"get",side_effect=AssertionError("No real ComfyUI"))):
            studio.init(False)
            for model in ("Anima","Krea2"):
                spec=workflow.catalog(model)
                cards=[c for c in spec["cards"] if not c["refine"]][:2]
                flag,filename=("enabled","lora_name") if model=="Anima" else ("on","lora")
                members=[dict(id=c["id"],file=spec["values"][c["id"]+"/"+filename],strength=.65,trigger="member"+str(i),enabled=i==0) for i,c in enumerate(cards)]
                cfg={k:v for k,v in spec.items() if k not in ("groups","cards","presets","profile")}
                prompt="2151:2/value" if model=="Anima" else "537/value"
                cfg["values"][prompt]="old creative prompt"
                for c in spec["cards"]:cfg["values"][c["id"]+"/"+flag]=False
                for m in members:
                    key=m["id"]+"/";cfg["values"][key+flag]=m["enabled"];cfg["values"][key+"strength"]=m["strength"];cfg["values"][key+"trigger_words"]=m["trigger"]
                with studio.db() as c:
                    import uuid
                    c.execute("insert into records values(?,?,?,?,?)",(uuid.uuid4().hex,1,"lora",studio.encode(dict(name=model+" old child",workflow=model,cards=members,prompt="old prompt",config=cfg)),studio.now()))
                    studio.save(c,"full",dict(name=model+" full",config=cfg))
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True);thread.start()
            try:
                for _ in range(100):
                    if service.started:break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    page=browser.new_page(viewport={"width":1440,"height":950})
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(addr)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    for model in ("Anima","Krea2"):
                        if model=="Krea2":
                            page.locator("#workflow + .select-trigger").click()
                            page.locator("#workflow-menu [role=option]").nth(1).click()
                            expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                        if model=="Anima":page.locator('[data-param="2151:1/value"]').check()
                        pk,nk=("2151:2/value","2151:3/value") if model=="Anima" else ("537/value","539/value")
                        page.locator(f'[data-param="{pk}"]').fill("new creative")
                        page.locator(f'[data-param="{nk}"]').fill("new negative")
                        page.locator('[data-op="addPositiveSlot"]').click()
                        page.locator('[data-positive-slot="0"]').fill("ordinary extra")
                        page.locator('[data-op="togglePositiveSlot"]').click()
                        if model=="Anima":
                            page.locator('#animaLibraryText').fill("library")
                            page.locator('[data-op="toggleAnimaLibrary"]').click()
                            page.locator('[data-op="toggleCompositionBoost"]').click()
                            page.locator('[data-composition-prompt="positive"]').fill("dynamic")
                            page.locator('[data-composition-prompt="negative"]').fill("negative boost")
                            page.locator('[data-composition-enabled]').check()
                            page.locator('[data-op="toggleCompositionBoost"]').click()
                        def snapshot():
                            return page.evaluate("""()=>{const c=config(),lo=new Set(spec.cards.flatMap(keys));return {values:Object.fromEntries(Object.entries(c.values).filter(([k])=>!lo.has(k))),seed_modes:c.seed_modes,slots:c.positive_slots,boost:c.composition_boost,fold:positiveSlotCollapsed,libraryFold:animaLibraryCollapsed,boostFold:compositionBoostCollapsed,form:{...form}}}""")
                        before=snapshot()
                        page.locator('[data-op="pickCombo"]').click()
                        page.locator('[data-combo-search]').filter(has_text=model+" old child").locator('[data-op="pickApply"]').click()
                        expect(page.locator("#modal")).not_to_be_visible()
                        assert snapshot()==before,(model,"child altered non-LoRA")
                        assert page.evaluate("()=>members().length")==1,page.evaluate("()=>members()")
                        assert page.evaluate("()=>members()[0].trigger")=="member0,"
                        page.locator('[data-op="pickCombo"]').click()
                        page.locator('[data-combo-search]').filter(has_text=model+" full").locator('[data-op="pickApplyLora"]').click()
                        expect(page.locator("#modal")).not_to_be_visible()
                        assert snapshot()==before,(model,"full-only altered non-LoRA")
                        assert page.evaluate("()=>members().length")==1,page.evaluate("()=>members()")
                        page.locator('[data-op="pickCombo"]').click()
                        page.locator('[data-combo-search]').filter(has_text=model+" full").locator('[data-op="pickApply"]').click()
                        expect(page.locator("#modal")).not_to_be_visible()
                        assert "old creative prompt" in page.evaluate("k=>config().values[k]",pk)
                    assert not errors,errors
                    browser.close()
                print("PASS: Anima/Krea2 legacy LoRA, full-only and explicit complete load, exact non-LoRA configuration retained")
            finally:
                service.should_exit=True;thread.join(10)


if __name__=="__main__":test()
