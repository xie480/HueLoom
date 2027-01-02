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
                        # Set real non-default inputs before loading from either combo type.
                        if page.locator("#preset option").count()>1:
                            initial=page.locator("#preset").input_value()
                            other=next((o.get_attribute("value") for o in page.locator("#preset option").all()
                                        if o.get_attribute("value")!=initial and o.is_enabled()),None)
                            if other is not None:
                                page.locator("#preset + .select-trigger").click()
                                page.locator("#preset-menu [role=option]").nth(
                                    next(i for i,o in enumerate(page.locator("#preset option").all()) if o.get_attribute("value")==other)).click()
                        widths=page.evaluate("dimensionKeys()")
                        page.locator(f'[data-param="{widths[0]}"]').fill("832")
                        page.locator(f'[data-param="{widths[1]}"]').fill("1152")
                        page.locator("#seedMode0 + .select-trigger").click()
                        page.locator("#seedMode0-menu [role=option]").last.click()
                        seed=page.evaluate("seeds[spec.name][0]")
                        page.locator(f'[data-param="{seed}"]').fill("123456")
                        if model=="Anima":
                            page.locator('[data-param="2140/value"]').set_checked(True)
                            page.locator('[data-param="2141/value"]').set_checked(True)
                            page.locator('[data-param="2189/switch"]').set_checked(True)
                            page.locator('[data-overwrite-upscale]').check()
                        page.locator('[data-form="title"]').fill("current work")
                        page.locator('[data-form="scenes"]').fill("current storyboard")
                        page.locator('[data-form="count"]').fill("2")
                        page.locator('[data-form="count"]').press("Tab")
                        def snapshot():
                            return page.evaluate("""()=>{const c=config(),lo=new Set(spec.cards.flatMap(keys));return {workflow:spec.name,values:Object.fromEntries(Object.entries(c.values).filter(([k])=>!lo.has(k))),seed_modes:c.seed_modes,slots:c.positive_slots,boost:c.composition_boost,overwrite:c.overwrite_upscale,fold:positiveSlotCollapsed,libraryFold:animaLibraryCollapsed,boostFold:compositionBoostCollapsed,form:{...form}}}""")
                        before=snapshot()
                        for name in (model+" old child", model+" full"):
                            page.locator('[data-op="off"]').click()
                            page.locator('[data-op="pickCombo"]').click()
                            card=page.locator('[data-combo-search]').filter(has_text=name)
                            expect(card.locator('[data-op="pickApply"]')).to_have_count(1)
                            expect(card.locator('[data-op="pickApply"]')).to_have_text("载入")
                            expect(card.locator('[data-op="pickApplyLora"]')).to_have_count(0)
                            expect(card.get_by_role("button",name="载入完整配置",exact=True)).to_have_count(0)
                            card.locator('[data-op="pickApply"]').click()
                            expect(page.locator("#modal")).not_to_be_visible()
                            assert snapshot()==before,(model,name,"altered non-LoRA")
                            assert page.evaluate("()=>members().length")==1,page.evaluate("()=>members()")
                            assert page.evaluate("()=>members()[0].trigger")=="member0,"
                        # The management-library equivalent action has the same invariant.
                        page.locator('[data-op="off"]').click()
                        page.locator('nav [data-key="3"]').click()
                        card=page.locator("#main article").filter(has=page.get_by_role("heading",name=model+" full",exact=True))
                        expect(card.locator('[data-op="apply"]')).to_have_text("载入")
                        card.locator('[data-op="apply"]').click()
                        expect(page.locator('[data-workflow="'+model+'"]')).to_be_visible()
                        assert snapshot()==before,(model,"management card altered non-LoRA")
                        assert page.evaluate("()=>members().length")==1
                        page.reload()
                        expect(page.locator('[data-workflow="'+model+'"]')).to_be_visible()
                        assert snapshot()==before,(model,"reload altered non-LoRA configuration")
                        assert page.evaluate("()=>members().length")==1
                        # Selecting another workflow's combination must fail without a model switch.
                        other_model="Krea2" if model=="Anima" else "Anima"
                        page.locator('[data-op="pickCombo"]').click()
                        page.locator('[data-combo-search]').filter(has_text=other_model+" full").locator('[data-op="pickApply"]').click()
                        expect(page.get_by_role("alertdialog")).to_contain_text("组合与工作流不一致")
                        page.get_by_role("button",name="知道了",exact=True).click()
                        assert snapshot()==before
                        page.locator('#modal [data-op="close"]').click()
                    # Explicit startup default is not the manual card Load action.
                    with studio.db() as c:
                        row=c.execute("select id,rev from records where kind='full' and json_extract(data,'$.name')='Anima full'").fetchone()
                        studio.save(c,"setting",{"name":"默认组合","binding":[row["id"],row["rev"]]})
                    fresh=browser.new_page()
                    fresh.route("**/*",lambda r:r.continue_() if r.request.url.startswith(addr+"/") else r.abort())
                    fresh.goto(addr)
                    expect(fresh.locator('[data-workflow="Anima"]')).to_be_visible()
                    expect(fresh.locator('.loaded-combo')).to_contain_text("Anima full")
                    assert fresh.evaluate("()=>config().values['2151:2/value']")=="old creative prompt,"
                    fresh.close()
                    assert not errors,errors
                    browser.close()
                print("PASS: Anima/Krea2 single Load in picker/management, actual configuration and reload preserve non-LoRA values")
            finally:
                service.should_exit=True;thread.join(10)


if __name__=="__main__":test()
