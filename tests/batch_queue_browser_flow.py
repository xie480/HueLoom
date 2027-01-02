"""Chrome +真实工作流编译 + 隔离数据库；不启动执行器或提交 GPU。"""
import re
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import requests
import uvicorn
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
import studio


def test():
    test_root = Path(os.environ["HUE_TEST_ROOT"]).resolve()
    test_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=test_root) as folder, socket.socket() as sock:
        root = Path(folder)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        with (patch.object(studio, "HOME", root),
              patch.object(studio, "DATABASE", root / "studio.sqlite"),
              patch.object(studio, "WORKS", root / "works"),
              patch.object(server, "HOST", f"127.0.0.1:{port}"),
              patch.object(server, "comfy_health", return_value={"state":"offline","can_restart":False})):
            studio.init(import_combos=False)
            def api(op, data={}):
                r=requests.post(address+"/api/"+op,json=data,headers={"X-HueLoom":"local"},timeout=10)
                r.raise_for_status()
                return r.json()
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if service.started: break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    context=browser.new_context(viewport={"width":1280,"height":850})
                    page=context.new_page()
                    page.set_default_timeout(15000)
                    errors=[]
                    page.on("pageerror",lambda e: errors.append(str(e)))
                    page.route("**/*",lambda route: route.continue_() if route.request.url.startswith(address+"/") else route.abort())
                    page.goto(address)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    expect(page.locator('#dockQueueButton')).to_have_attribute("aria-label",re.compile("0 组 / 0 项"))
                    expect(page.locator('[data-op=resetField]')).to_have_count(0)
                    def choose_seed_mode(i,mode):
                        page.locator(f'#seedMode{i} + .select-trigger').click()
                        page.locator(f'#seedMode{i}-menu [data-choice="{mode}"]').click()
                        expect(page.locator(f'#seedMode{i}')).to_have_value(mode)
                    def seed_draft(name):
                        return page.evaluate("""name=>JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1'))[name].config""",name)
                    anima_seed="890:1864/seed"
                    anima_default=api("catalog",{"name":"Anima"})["values"][anima_seed]
                    anima_input=page.locator(f'[data-param="{anima_seed}"]')
                    expect(page.locator('#seedMode0')).to_have_value("random")
                    expect(anima_input).to_have_count(0)
                    assert seed_draft("Anima")["values"][anima_seed] is None
                    # Old numeric drafts are custom, old blank drafts random.
                    page.evaluate("""key=>{
                        const storage='hueloom-workbench-drafts-v1',draft=JSON.parse(localStorage.getItem(storage))
                        delete draft.Anima.config.seed_modes
                        draft.Anima.config.values[key]=7654321
                        localStorage.setItem(storage,JSON.stringify(draft))
                    }""",anima_seed)
                    page.reload()
                    expect(page.locator('#seedMode0')).to_have_value("custom")
                    expect(anima_input).to_have_value("7654321")
                    for invalid in ("-1","0.5","9007199254740992",""):
                        anima_input.fill(invalid)
                        page.locator('[data-op=queueStage]').click()
                        expect(page.locator('#toast')).to_contain_text("9007199254740991")
                        expect(page.locator('#dockQueueButton')).to_have_attribute("aria-label",re.compile("0 组 /"))
                    anima_input.fill("0")
                    assert seed_draft("Anima")["values"][anima_seed]==0
                    choose_seed_mode(0,"random")
                    expect(anima_input).to_have_count(0)
                    assert seed_draft("Anima")["values"][anima_seed] is None
                    choose_seed_mode(0,"default")
                    expect(anima_input).to_have_count(0)
                    assert seed_draft("Anima")["values"][anima_seed]==anima_default
                    page.reload()
                    expect(page.locator('#seedMode0')).to_have_value("default")
                    expect(anima_input).to_have_count(0)
                    # Unit-level coverage of the exact sanitizer used by the page.
                    cases=[
                        ("1girl, <lora:renh-000030:1.0>, portrait", "1girl, portrait"),
                        ("<LORA : name (v2), detail : -0.75>, @artist, (red, blue:1.1)\n<lora:other:+.5>, text@example.com", "(red, blue:1.1), text@example.com"),
                        ("<lora:first:1><LoRA:second:0.>, <lora:third:1e-2>", ""),
                        ("1girl <lora:inline:1>, (eyes:1.25), <other:name:1>", "1girl, (eyes:1.25), <other:name:1>"),
                        ("  (red, blue:1.1), text@example.com, <lora:missing>\n", "  (red, blue:1.1), text@example.com, <lora:missing>\n"),
                        ("<lora:incomplete:1.0, <lora:bad:unknown>", "<lora:incomplete:1.0, <lora:bad:unknown>"),
                    ]
                    for source, expected in cases:
                        assert page.evaluate("(text) => stripAtTriggerTags(text, true)",source)==expected
                    assert page.evaluate("(text) => stripAtTriggerTags(text)", "@old, <lora:original:1>, portrait")=="<lora:original:1>, portrait"
                    for source,expected in [("", ""), ("  ",""), ("tag","tag,"), ("tag,","tag,"), ("tag,  ","tag,"), ("标签，","标签,"), ("标签，英文","标签，英文,"), ("(eyes:1.25)","(eyes:1.25),")]:
                        assert page.evaluate("(text) => withTrailingComma(text)",source)==expected

                    def paste_text(locator, text):
                        return locator.evaluate("""(el, text) => {
                            el.select()
                            const clipboardData = new DataTransfer()
                            clipboardData.setData('text/plain', text)
                            const event = new ClipboardEvent('paste',{clipboardData,bubbles:true,cancelable:true})
                            el.dispatchEvent(event)
                            return event.defaultPrevented
                        }""",text)

                    # Anima normal Studio fields use the same filter; names / negative remain untouched.
                    original_studio=page.locator('textarea[data-field]').first
                    original_text=original_studio.input_value()
                    assert paste_text(original_studio,"<lora:renh-000030:1.0>, (eyes:1.25), @style, portrait")
                    expect(original_studio).to_have_value("(eyes:1.25), portrait,")
                    assert paste_text(original_studio,"<LoRA : untouched : -.5>, @only")
                    expect(original_studio).to_have_value("(eyes:1.25), portrait,")
                    assert not paste_text(original_studio,"ordinary, (tag:1.2)")
                    original_studio.fill("manual")
                    expect(original_studio).to_have_value("manual")
                    original_studio.press("End")
                    original_studio.press("a")
                    expect(original_studio).to_have_value("manuala")
                    original_studio.press("Tab")
                    expect(original_studio).to_have_value("manuala,")
                    original_studio.fill(original_text)
                    original_studio.press("Tab")
                    # 旧版本草稿的字符串槽位在首次加载后转换为默认开启对象。
                    page.evaluate("""() => {
                        const key='hueloom-workbench-drafts-v1'
                        const state=JSON.parse(localStorage.getItem(key))
                        state.Anima.config.positive_slots=['legacy draft text']
                        delete state.Anima.positiveSlotCollapsed
                        localStorage.setItem(key,JSON.stringify(state))
                    }""")
                    page.reload()
                    slots=page.locator('[data-positive-slot]')
                    slot_names=page.locator('[data-positive-slot-name]')
                    slot_enabled=page.locator('[data-positive-slot-enabled]')
                    folds=page.locator('[data-op=togglePositiveSlot]')
                    removes=page.locator('[data-op=removePositiveSlot]')
                    expect(slots).to_have_count(1)
                    expect(slots.nth(0)).to_be_visible()
                    expect(folds.nth(0)).to_have_attribute('aria-expanded','true')
                    expect(slots.nth(0)).to_have_value("legacy draft text,")
                    expect(slot_names.nth(0)).to_have_value("")
                    expect(slot_enabled.nth(0)).to_be_checked()
                    # 键盘折叠不会更改原配置；重新打开仍记住折叠。
                    def draft_config(model):
                        return page.evaluate("""name =>
                            JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1'))[name].config""",model)
                    old_config=draft_config("Anima")
                    folds.nth(0).press("Enter")
                    expect(slots.nth(0)).to_be_hidden()
                    expect(folds.nth(0)).to_have_attribute("aria-expanded","false")
                    expect(folds.nth(0)).to_have_attribute("aria-controls","positiveSlot0")
                    expect(folds.nth(0)).to_have_attribute("aria-label","展开正向槽位 1")
                    expect(slot_enabled.nth(0)).to_be_visible()
                    expect(slot_names.nth(0)).to_be_visible()
                    expect(removes.nth(0)).to_be_visible()
                    assert draft_config("Anima")==old_config
                    page.reload()
                    expect(slots.nth(0)).to_be_hidden()
                    expect(slots.nth(0)).to_have_value("legacy draft text,")
                    folds.nth(0).click()
                    expect(slots.nth(0)).to_be_visible()
                    expect(folds.nth(0)).to_have_attribute("aria-label","收起正向槽位 1")
                    removes.nth(0).click()
                    expect(slots).to_have_count(0)
                    primary=page.locator('[data-lora-section="画风 LoRA"]')
                    auxiliary=page.locator('[data-lora-section="画风辅助 LoRA"]')
                    first=primary.locator('input[type=checkbox]').first
                    second=auxiliary.locator('input[type=checkbox]').first
                    first.set_checked(True);second.set_checked(True)
                    trigger=auxiliary.locator('[data-param$="/trigger_words"]').first
                    trigger.evaluate("el => el.closest('details').open=true")
                    trigger.fill("@actual_trigger")
                    expect(trigger).to_have_value("@actual_trigger")
                    trigger.press("Tab")
                    expect(trigger).to_have_value("@actual_trigger,")
                    assert not paste_text(trigger,"@kept, <lora:literal:1>")
                    trigger.evaluate("""el => {
                        el.value='@actual_trigger，'
                        el.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertFromPaste'}))
                    }""")
                    expect(trigger).to_have_value("@actual_trigger,")
                    scenes=page.locator('[data-form=scenes]')
                    scenes.evaluate("el => {const details=el.closest('details');if(details) details.open=true}")
                    scenes.fill("first scene\n\nsecond scene，")
                    scenes.press("Tab")
                    expect(scenes).to_have_value("first scene,\n\nsecond scene,")
                    scenes.fill("")
                    scenes.press("Tab")
                    primary.locator('[data-op=offGroup]').click()
                    expect(first).not_to_be_checked()
                    expect(second).to_be_checked()
                    # 关闭仅影响当前组，计数和按钮同时更新。
                    expect(primary.locator('.group-summary small')).to_have_attribute('data-active', 'false')
                    expect(primary.locator('[data-op=offGroup]')).to_be_disabled()
                    expect(auxiliary.locator('.group-summary small')).to_have_attribute('data-active', 'true')
                    page.locator('[data-param="2151:1/value"]').set_checked(True)
                    test_positive=page.locator('[data-param="2151:2/value"]')
                    assert paste_text(test_positive,"<lora:renh-000030:1.0>, first snapshot positive, @artist")
                    expect(test_positive).to_have_value("first snapshot positive,")
                    test_negative=page.locator('[data-param="2151:3/value"]')
                    old_negative=test_negative.input_value()
                    assert not paste_text(test_negative,"<lora:negative:1>, @negative")
                    test_negative.evaluate("""el => {
                        el.value='blur, @negative'
                        el.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertFromPaste'}))
                    }""")
                    expect(test_negative).to_have_value("blur, @negative,")
                    test_negative.fill(old_negative)
                    test_negative.press("Tab")
                    # 添加、删中间槽、空槽、粘贴过滤和即刻刷新持久化。
                    for _ in range(5):
                        page.locator('[data-op=addPositiveSlot]').click()
                    slots=page.locator('[data-positive-slot]')
                    expect(slots).to_have_count(5)
                    slots.nth(0).fill("ordered alpha, ")
                    slot_names.nth(0).fill("alpha title <custom>")
                    slots.nth(1).fill("remove me")
                    slots.nth(2).fill(" ")
                    assert paste_text(slots.nth(3),"<lora:slot:1>, @slot_trigger, ordered omega, <LORA : slot2 : -.5>")
                    expect(slots.nth(3)).to_have_value("ordered omega,")
                    slots.nth(4).fill("inactive content")
                    slot_names.nth(4).fill("disabled title")
                    slot_enabled.nth(4).set_checked(False)
                    folds.nth(0).click()
                    folds.nth(3).click()
                    folds.nth(4).click()
                    removes.nth(1).click()
                    expect(slots).to_have_count(4)
                    expect(slots.nth(2)).to_have_value("ordered omega,")
                    expect(slots.nth(0)).to_be_hidden()
                    expect(slots.nth(1)).to_be_visible()
                    expect(slots.nth(2)).to_be_hidden()
                    expect(slots.nth(3)).to_be_hidden()
                    page.reload()
                    expect(slots).to_have_count(4)
                    expect(slots.nth(0)).to_be_hidden()
                    expect(slots.nth(1)).to_be_visible()
                    expect(slots.nth(2)).to_be_hidden()
                    expect(slots.nth(3)).to_be_hidden()
                    expect(slots.nth(0)).to_have_value("ordered alpha,")
                    expect(slot_names.nth(0)).to_have_value("alpha title <custom>")
                    expect(slots.nth(0)).to_have_attribute("aria-label","alpha title <custom>")
                    expect(slots.nth(2)).to_have_value("ordered omega,")
                    expect(slots.nth(3)).to_have_value("inactive content,")
                    expect(slot_names.nth(3)).to_have_value("disabled title")
                    expect(slot_enabled.nth(3)).not_to_be_checked()
                    # 真实界面完整组合保存、回读；手动载入只替换 LoRA。
                    page.locator('[data-op=new][data-key=full]').click()
                    page.locator('#modal [data-keyfield=name]').fill("named and toggled test")
                    page.locator('#modal [data-op=save]').click()
                    expect(page.locator('.loaded-combo')).to_contain_text("named and toggled test")
                    saved_combo=next(r for r in api("state")["records"]
                                     if r["kind"]=="full" and r["data"]["name"]=="named and toggled test")
                    saved_record=api("record",{"id":saved_combo["id"],"rev":saved_combo["rev"]})
                    assert "positiveSlotCollapsed" not in saved_record["data"]["config"]
                    assert saved_record["data"]["config"]["values"]["2151:2/value"]=="first snapshot positive,"
                    assert saved_record["data"]["config"]["seed_modes"]=={anima_seed:"default"}
                    assert saved_record["data"]["config"]["values"][anima_seed]==anima_default
                    assert saved_record["data"]["config"]["positive_slots"][3]["text"]=="ordered omega,"
                    folds.nth(3).click()
                    slots.nth(3).fill("temporary edit")
                    slot_enabled.nth(3).set_checked(True)
                    page.locator('[data-op=pickCombo]').click()
                    page.locator('[data-combo-search*="named and toggled test"] [data-op=pickApply]').click()
                    expect(slots.nth(3)).to_have_value("temporary edit,")
                    expect(slot_enabled.nth(3)).to_be_checked()
                    expect(slot_names.nth(0)).to_have_value("alpha title <custom>")
                    expect(page.locator('#seedMode0')).to_have_value("default")
                    expect(anima_input).to_have_count(0)
                    # 工作台本身的折叠状态不可被组合覆盖。
                    for i in (0,2):
                        expect(slots.nth(i)).to_be_hidden()
                    for i in (1,3):
                        expect(slots.nth(i)).to_be_visible()
                    # 为后续独立队列回归主动恢复测试文本，而不是借助组合载入。
                    slots.nth(3).fill("inactive content")
                    slot_enabled.nth(3).set_checked(False)
                    before_fold=draft_config("Anima")
                    folds.nth(0).click()
                    folds.nth(0).click()
                    folds.nth(3).click()
                    expect(slots.nth(0)).to_be_hidden()
                    expect(slot_enabled.nth(0)).to_be_checked()
                    assert draft_config("Anima")==before_fold
                    page.locator('#positiveSlots').screenshot(path=str(test_root/'positive-slot-collapse.png'))
                    expect(page.locator('[data-param="2151:2/value"]')).to_have_value("first snapshot positive,")
                    page.locator('[data-param="2189/switch"]').set_checked(True)
                    page.locator('[data-overwrite-upscale]').set_checked(True)
                    page.locator('[data-form=title]').fill("first frozen")
                    page.locator('[data-form=count]').fill("2")
                    page.locator('[data-op=queueStage]').click()
                    expect(page.locator('#dockQueueButton')).to_contain_text("1 组 /")
                    expect(page.locator('[data-op=generate]')).to_have_text("生成队列 · 2 项")
                    assert api("state")["jobs"]==[]
                    first_queue=api("state")["generation_queue"][0]
                    choose_seed_mode(0,"custom")
                    anima_input.fill("6789")
                    assert "first snapshot positive, ordered alpha, ordered omega" in first_queue["prompts"][0]["positive"]
                    assert "@actual_trigger" in first_queue["prompts"][0]["positive"]
                    assert ",," not in first_queue["prompts"][0]["positive"]
                    assert all(t not in first_queue["prompts"][0]["positive"] for t in
                               ("remove me","inactive content","alpha title","disabled title"))
                    folds.nth(0).click()
                    slots.nth(0).fill("changed after snapshot")
                    slot_names.nth(0).fill("changed name")
                    folds.nth(0).click()
                    expect(slots.nth(0)).to_be_hidden()
                    slot_enabled.nth(3).set_checked(True)
                    assert api("state")["generation_queue"][0]==first_queue
                    assert first_queue["final_upscale"] is True and first_queue["overwrite_upscale"] is True
                    page.locator('#dockQueueButton').click()
                    expect(page.locator('#snapshotQueueContent')).to_contain_text("放大覆盖原图")
                    page.locator('#modal [data-op=close]').click()
                    page.locator('[data-param="2189/switch"]').set_checked(False)
                    auxiliary.locator('[data-op=offGroup]').click()
                    expect(second).not_to_be_checked()
                    # Different prompt / LoRA configuration and different workflow: staging does not mutate first snapshot.
                    page.locator('#workflow + .select-trigger').click()
                    page.locator('#workflow-menu [role=option]').nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    expect(slots).to_have_count(0)
                    krea_primary,krea_secondary="504/seed","19/seed"
                    krea_defaults=api("catalog",{"name":"Krea2"})["values"]
                    for i in (0,1): expect(page.locator(f'#seedMode{i}')).to_have_value("random")
                    choose_seed_mode(0,"custom")
                    krea_input=page.locator(f'[data-param="{krea_primary}"]')
                    krea_input.fill("123456")
                    choose_seed_mode(1,"default")
                    expect(page.locator(f'[data-param="{krea_secondary}"]')).to_have_count(0)
                    krea_positive=page.locator('[data-param="537/value"]')
                    assert paste_text(krea_positive,"second snapshot positive, <lora:krea-primary:1>")
                    expect(krea_positive).to_have_value("second snapshot positive,")
                    krea_second=page.locator('[data-param="18/text"]')
                    assert paste_text(krea_second,"<lora:second:0.3>, independent second")
                    expect(krea_second).to_have_value("independent second,")
                    krea_negative=page.locator('[data-param="539/value"]')
                    assert not paste_text(krea_negative,"<lora:negative:1>, @negative")
                    krea_negative.fill("bad quality，")
                    krea_negative.press("Tab")
                    expect(krea_negative).to_have_value("bad quality,")
                    page.locator('[data-op=addPositiveSlot]').click()
                    assert paste_text(slots.nth(0),"<LoRA:krea-slot:+0.5>, krea slot")
                    expect(slots.nth(0)).to_have_value("krea slot,")
                    slot_names.nth(0).fill("krea title")
                    page.locator('[data-op=addPositiveSlot]').click()
                    slots.nth(1).fill("krea disabled content")
                    slot_names.nth(1).fill("disabled krea title")
                    slot_enabled.nth(1).set_checked(False)
                    folds.nth(0).click()
                    expect(slots.nth(0)).to_be_hidden()
                    expect(slots.nth(1)).to_be_visible()
                    page.locator('[data-form=title]').fill("second frozen")
                    page.locator('[data-form=count]').fill("1")
                    page.locator('[data-op=queueStage]').click()
                    expect(page.locator('#dockQueueButton')).to_contain_text("2 组 /")
                    assert api("state")["generation_queue"][0]==first_queue
                    page.reload()
                    expect(page.locator('#dockQueueButton')).to_contain_text("2 组 /")
                    expect(page.locator('[data-op=generate]')).to_have_text("生成队列 · 3 项")
                    expect(page.locator('#seedMode0')).to_have_value("custom")
                    expect(krea_input).to_have_value("123456")
                    expect(page.locator('#seedMode1')).to_have_value("default")
                    expect(slots).to_have_count(2)
                    expect(slots.nth(0)).to_be_hidden()
                    expect(slots.nth(1)).to_be_visible()
                    expect(slots.nth(0)).to_have_value("krea slot,")
                    expect(slot_names.nth(0)).to_have_value("krea title")
                    expect(slots.nth(1)).to_have_value("krea disabled content,")
                    expect(slot_enabled.nth(1)).not_to_be_checked()
                    # 返回 Anima 恢复自己的槽位；再次切换仍恢复 Krea2。
                    page.locator('#workflow + .select-trigger').click()
                    page.locator('#workflow-menu [role=option]').nth(0).click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    expect(page.locator('#seedMode0')).to_have_value("custom")
                    expect(anima_input).to_have_value("6789")
                    expect(slots).to_have_count(4)
                    expect(slots.nth(0)).to_be_hidden()
                    expect(slots.nth(1)).to_be_visible()
                    expect(slots.nth(3)).to_be_hidden()
                    expect(slots.nth(0)).to_have_value("changed after snapshot,")
                    expect(slot_names.nth(0)).to_have_value("changed name")
                    expect(slot_enabled.nth(3)).to_be_checked()
                    page.locator('#workflow + .select-trigger').click()
                    page.locator('#workflow-menu [role=option]').nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    expect(slots.nth(0)).to_be_hidden()
                    expect(slots.nth(1)).to_be_visible()
                    expect(slots.nth(0)).to_have_value("krea slot,")
                    page.locator('[data-param="537/value"]').fill("unsaved current prompt")
                    page.evaluate("window.scrollTo(0, Math.min(1100,document.documentElement.scrollHeight-innerHeight))")
                    before=page.evaluate("scrollY")
                    assert before>100
                    page.locator('[data-op=generate]').click()
                    expect(page.locator('#dockQueueButton')).to_have_attribute("aria-label",re.compile("0 组 /"))
                    expect(page.locator('#workspaceProgress')).to_contain_text("排队 3")
                    assert abs(page.evaluate("scrollY")-before)<40
                    rows=api("state")["jobs"]
                    assert len(rows)==3
                    assert [x["plan"]["title"] for x in reversed(rows)]==["first frozen","first frozen","second frozen"]
                    assert all("unsaved current prompt" not in x["plan"]["summary"]["positive"] for x in rows)
                    assert all("first snapshot positive, ordered alpha, ordered omega" in x["plan"]["summary"]["positive"] for x in rows if x["workflow"]=="Anima")
                    assert all("second snapshot positive, krea slot" in x["plan"]["summary"]["positive"] for x in rows if x["workflow"]=="Krea2")
                    assert all("changed after snapshot" not in x["plan"]["summary"]["positive"] and "inactive content" not in x["plan"]["summary"]["positive"] and "krea disabled content" not in x["plan"]["summary"]["positive"] for x in rows)
                    # 读取已确认任务实际冻结的 API 图，排除仅预览拼接成功。
                    with studio.db() as conn:
                        stored=[json.loads(row[0]) for row in conn.execute("select plan from jobs")]
                    for plan in stored:
                        assert "positiveSlotCollapsed" not in plan["config"]
                        assert plan["config"]["seed_modes_resolved"] is True
                        if plan["config"]["name"]=="Anima":
                            assert plan["config"]["seed_modes"]=={anima_seed:"default"}
                            assert plan["summary"]["seeds"]==[anima_default]
                            assert plan["graph"]["890:1864"]["inputs"]["seed"]==anima_default
                            assert plan["graph"]["2151:2"]["inputs"]["value"]=="first snapshot positive, ordered alpha, ordered omega"
                            assert plan["config"]["values"]["2151:2/value"]=="first snapshot positive,"
                            assert plan["config"]["positive_slots"]==[
                                {"kind":"anima_library","name":"提示词库","text":"","enabled":True},
                                {"name":"alpha title <custom>","text":"ordered alpha,","enabled":True},
                                {"name":"","text":"","enabled":True},
                                {"name":"","text":"ordered omega,","enabled":True},
                                {"name":"disabled title","text":"inactive content,","enabled":False}]
                        else:
                            assert plan["config"]["seed_modes"]=={krea_primary:"custom",krea_secondary:"default"}
                            assert plan["summary"]["seeds"]==[123456,krea_defaults[krea_secondary]]
                            assert plan["graph"]["504"]["inputs"]["seed"]==123456
                            assert plan["graph"]["19"]["inputs"]["seed"]==krea_defaults[krea_secondary]
                            assert plan["graph"]["537"]["inputs"]["value"]==plan["summary"]["positive"]
                            assert "second snapshot positive, krea slot" in plan["graph"]["537"]["inputs"]["value"]
                            assert plan["config"]["values"]["537/value"]=="second snapshot positive,"
                            assert plan["config"]["values"]["18/text"]=="independent second,"
                            assert "independent second," in plan["graph"]["18"]["inputs"]["text"]
                            assert plan["config"]["values"]["539/value"]=="bad quality,"
                            assert plan["config"]["positive_slots"]==[
                                {"name":"krea title","text":"krea slot,","enabled":True},
                                {"name":"disabled krea title","text":"krea disabled content,","enabled":False}]
                            assert "krea disabled content" not in plan["graph"]["537"]["inputs"]["value"]
                    assert all(x["confirmed"] and x["state"]=="排队" for x in rows)
                    assert len({x["plan"]["batch"] for x in rows})==1
                    assert all(x["plan"]["summary"]["overwrite_upscale"] is True for x in rows if x["workflow"]=="Anima")
                    assert not any(x["plan"]["summary"].get("overwrite_upscale") for x in rows if x["workflow"]=="Krea2")
                    expect(page.locator('#stickyCancel button')).to_be_visible()
                    page.locator('#stickyCancel button').click()
                    expect(page.locator('#workspaceProgress')).to_contain_text("取消 3")
                    # Historical continue/fixed-seed buttons dispatch the same action handler.
                    # Use a frozen Krea job ID and verify the real workbench after each action.
                    history=next(j for j in rows if j["workflow"]=="Krea2")
                    page.evaluate("id=>action('retry',id)",history["id"])
                    expect(page.locator('#seedMode0')).to_have_value("custom")
                    expect(krea_input).to_have_value("123456")
                    expect(page.locator('#seedMode1')).to_have_value("default")
                    page.evaluate("id=>action('reuse',id)",history["id"])
                    for i in (0,1): expect(page.locator(f'#seedMode{i}')).to_have_value("random")
                    expect(krea_input).to_have_count(0)
                    assert api("job",{"id":history["id"]})["config"]["seed_modes"]=={krea_primary:"custom",krea_secondary:"default"}
                    page.locator('[data-form=title]').fill("random seed replay")
                    page.locator('[data-form=count]').fill("2")
                    page.locator('[data-op=queueStage]').click()
                    expect(page.locator('#dockQueueButton')).to_contain_text("1 组 /")
                    page.locator('[data-op=generate]').click()
                    expect(page.locator('#workspaceProgress')).to_contain_text("排队 2")
                    random_rows=[j for j in api("state")["jobs"] if j["plan"]["title"]=="random seed replay"]
                    assert len(random_rows)==2
                    random_plans=[api("job",{"id":j["id"]}) for j in random_rows]
                    assert random_plans[0]["summary"]["seeds"]!=random_plans[1]["summary"]["seeds"]
                    for frozen in random_plans:
                        assert frozen["config"]["seed_modes"]=={krea_primary:"random",krea_secondary:"random"}
                        assert frozen["config"]["seed_modes_resolved"] is True
                        assert frozen["graph"]["504"]["inputs"]["seed"]==frozen["summary"]["seeds"][0]
                        assert frozen["graph"]["19"]["inputs"]["seed"]==frozen["summary"]["seeds"][1]
                    page.locator('#stickyCancel button').click()
                    expect(page.locator('#workspaceProgress')).to_contain_text("取消 2")
                    page.evaluate("id=>action('retry',id)",random_rows[0]["id"])
                    for i,key in enumerate((krea_primary,krea_secondary)):
                        expect(page.locator(f'#seedMode{i}')).to_have_value("custom")
                        expect(page.locator(f'[data-param="{key}"]')).to_have_value(str(random_plans[0]["summary"]["seeds"][i]))
                    assert api("job",{"id":random_rows[0]["id"]})["config"]["seed_modes"]=={krea_primary:"random",krea_secondary:"random"}
                    assert not errors,errors
                    browser.close()
                    print("batch queue: real Chrome, two models / frozen prompts / LoRA groups / refresh / FIFO launch / scroll / cancel")
            finally:
                service.should_exit=True
                thread.join(10)
                assert not thread.is_alive()


if __name__=="__main__":
    test()
