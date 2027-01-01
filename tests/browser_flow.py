"""用独立本机端口和临时数据库验证 GUI 到 Skill 的读写链，不启动执行器。"""

import sys
import json
import tempfile
import threading
import time
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio
import server
import delivery

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill/hueloom/scripts"))
import loom


def check():
    """真实浏览器保存组合、绑定题材并预览计划，验证聊天入口可读同一快照。"""
    folder = Path(r"D:\Codex\HueLoom\temp")
    with tempfile.TemporaryDirectory(dir=folder) as work:
        studio.DATABASE = Path(work) / "ui.sqlite"
        studio.WORKS = delivery.WORKS = Path(work)
        studio.init()
        server.HOST = "127.0.0.1:18177"
        loom.BASE = "http://" + server.HOST
        service = uvicorn.Server(
            uvicorn.Config(server.app, host="127.0.0.1", port=18177, log_level="error")
        )
        thread = threading.Thread(target=service.run, daemon=True)
        thread.start()
        try:
            for _ in range(50):
                if service.started:
                    break
                time.sleep(0.1)
            assert service.started
            with sync_playwright() as engine:
                profile = Path(work) / "browser-profile"
                browser = engine.chromium.launch_persistent_context(
                    profile, channel="chrome", args=["--disable-gpu"],
                    viewport={"width":1280,"height":850}
                )
                page = browser.pages[0]
                page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: {
                    writeText: async text => { window.__hueloomClipboard = text; }
                }});""")
                page.set_default_timeout(6000)
                # Keep user reference pixels local and unobserved; verify actual URLs separately.
                page.route("**/media/**", lambda route: route.fulfill(status=200, content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="2400"><rect width="1400" height="2400" fill="#ddd"/></svg>'))
                # Connection controls: synthetic replies only; never restart real ComfyUI.
                connection={"state":"offline","version":"","can_restart":True}
                asset_requests=[]
                def fake_assets(route):
                    asset_requests.append(connection["state"])
                    route.fulfill(json={"loras":["synthetic-test.safetensors"],"images":["synthetic-reference.png"]})
                page.route("**/api/assets",fake_assets)
                def simulate_recover(route):
                    assert route.request.post_data_json == {"confirmed":True}
                    connection.update(state="starting",version="",can_restart=False)
                    route.fulfill(json=connection)
                page.route("**/api/comfy-status",lambda route:route.fulfill(json=connection))
                page.route("**/api/comfy-recover",simulate_recover)
                page.goto(loom.BASE)
                expect(page.locator(".connection-badge")).to_have_attribute("data-connection-state","offline")
                assert not asset_requests
                page.click('[data-op="recoverComfy"]')
                expect(page.locator("#hue-dialog")).to_be_visible()
                page.locator("#hue-dialog-cancel").click()
                expect(page.locator(".connection-badge")).to_have_attribute("data-connection-state","offline")
                page.click('[data-op="recoverComfy"]')
                page.locator("#hue-dialog-confirm").click()
                expect(page.locator(".connection-badge")).to_have_attribute("data-connection-state","starting")
                connection.update(state="connected",version="0.test",can_restart=False)
                page.click('[data-op="checkComfy"]')
                expect(page.locator(".connection-badge")).to_have_attribute("data-connection-state","connected")
                page.wait_for_selector("[data-card-id]")
                # Manual discovery must ask for the canonical auditable run, not a silent search.
                page.click('[data-op="page"][data-key="4"]')
                page.click('[data-op="explore"]')
                expect(page.locator("#toast")).to_contain_text("已复制探索请求")
                exploration = page.evaluate("window.__hueloomClipboard")
                assert "references/discovery-task.md" in exploration
                assert "每群目标 3 项" in exploration and "0 候选" in exploration and "结构化候选 JSON" in exploration
                assert "不得生成或发布" in exploration and "追加并核验运行报告" in exploration
                assert "Dots 自有云端浏览器" in exploration and "不调用 Codex、Windows" in exploration
                assert "截图核验剧情和文案" in exploration
                page.click('[data-op="cloud"]')
                page.click('[data-op="time"]')
                page.locator("#hue-dialog-input").fill("08:15")
                page.locator("#hue-dialog-confirm").click()
                page.locator("#hue-dialog-confirm").click()
                page.wait_for_function("window.__hueloomClipboard.includes('08:15')")
                schedule_request = page.evaluate("window.__hueloomClipboard")
                assert "Dots 自有任务" in schedule_request and "不启动 Codex 或本机浏览器" in schedule_request
                page.keyboard.press("Escape")
                page.click('[data-op="page"][data-key="0"]')
                page.wait_for_selector("[data-card-id]")
                card = page.locator("[data-card-id]").first
                card.locator("summary").click()
                card.locator(".asset-toggle").click()
                expect(card.locator('[data-asset-value="synthetic-test.safetensors"]')).to_be_visible()
                assert asset_requests == ["connected"]
                page.keyboard.press("Escape")
                card.locator("summary").click()
                assert page.evaluate("getComputedStyle(document.documentElement, '::-webkit-scrollbar').width") == "10px"
                assert page.evaluate("getComputedStyle(document.querySelector('aside'), '::-webkit-scrollbar-thumb').backgroundColor") == "rgb(170, 153, 133)"
                assert page.evaluate("getComputedStyle(document.querySelector('.ref-strip'), '::-webkit-scrollbar').height") == "10px"
                assert page.evaluate("getComputedStyle(document.querySelector('#previewStage'), '::-webkit-scrollbar-thumb').backgroundColor") == "rgb(128, 118, 106)"

                assert page.locator("[data-lora-section]").count() == 2
                width=page.locator('[data-param="1945/resolution_custom_width"]')
                height=page.locator('[data-param="1945/resolution_custom_height"]')
                old_w,old_h=width.input_value(),height.input_value()
                width.fill("768")
                height.fill("1152")
                page.click('[data-op="swapDimensions"]')
                expect(width).to_have_value("1152")
                expect(height).to_have_value("768")
                # Immediate refresh must replay draft values, not native defaults.
                toggle = page.locator('[data-card-id]').first.locator('input[type="checkbox"]').first
                enabled = not toggle.is_checked()
                toggle.set_checked(enabled)
                strength = page.locator('[data-card-id]').first.locator('input[type="number"]').first
                old_strength = strength.input_value()
                strength.fill("0.45")
                page.locator('[data-param="2189/switch"]').set_checked(False)
                prompt = page.locator('textarea[data-field]').first
                before_prompt = prompt.input_value()
                def paste_text(locator, text, select_all=True):
                    locator.focus()
                    if select_all:
                        locator.evaluate("(el) => el.select()")
                    return locator.evaluate("""(el, text) => {
                        const data = new DataTransfer()
                        data.setData('text/plain', text)
                        const event = new ClipboardEvent('paste', {
                            clipboardData: data, bubbles: true, cancelable: true,
                        })
                        el.dispatchEvent(event)
                        return event.defaultPrevented
                    }""", text)

                assert paste_text(prompt, "@artist, synthetic, (@style:0.3), draft, test")
                expect(prompt).to_have_value("synthetic, draft, test,")
                assert paste_text(prompt, "@only")
                expect(prompt).to_have_value("synthetic, draft, test,")
                assert not paste_text(prompt, "ordinary prompt")
                # Manual edits are not filtered.
                prompt.fill("@manual")
                expect(prompt).to_have_value("@manual")
                prompt.fill("synthetic, draft, test")
                # The test-mode positive field uses the same paste filter.
                test_switch = page.locator('[data-param="2151:1/value"]')
                original_switch = test_switch.is_checked()
                test_switch.set_checked(True)
                test_pos=page.locator('[data-param="2151:2/value"]')
                test_neg=page.locator('[data-param="2151:3/value"]')
                original_test_pos=test_pos.input_value()
                assert paste_text(test_pos, "@a, 1girl, (@b:0.5), portrait")
                expect(test_pos).to_have_value("1girl, portrait,")
                assert not paste_text(test_neg, "@negative, blur")
                test_pos.fill(original_test_pos)
                test_switch.set_checked(original_switch)
                page.fill('[data-form="title"]',"draft-restore-test")
                page.reload()
                expect(width).to_have_value("1152")
                expect(height).to_have_value("768")
                assert toggle.is_checked() == enabled
                expect(strength).to_have_value("0.45")
                expect(page.locator('[data-param="2189/switch"]')).not_to_be_checked()
                expect(prompt).to_have_value("synthetic, draft, test,")
                expect(page.locator('[data-form="title"]')).to_have_value("draft-restore-test")
                width.fill(old_w)
                height.fill(old_h)
                strength.fill(old_strength)
                prompt.fill(before_prompt)
                page.fill('[data-form="title"]',"")
                page.click("#resultsToggle")
                expect(page.locator("#workspaceResultsBody")).to_be_hidden()
                page.click("#resultsToggle")
                expect(page.locator("#workspaceResultsBody")).to_be_visible()

                assert page.locator("[data-lora-section]").nth(0).get_attribute("data-lora-section") == "画风 LoRA"
                assert page.locator("[data-lora-section]").nth(1).get_attribute("data-lora-section") == "画风辅助 LoRA"
                for rail in page.locator("[data-lora-section]").all():
                    ids = [int(card.get_attribute("data-card-id")) for card in rail.locator("[data-card-id]").all()]
                    assert ids == sorted(ids)

                # Desktop: the auxiliary rail aligns to the top of the style gallery.
                page.set_viewport_size({"width":1920,"height":1080})
                sections = page.locator("[data-lora-section]")
                first, second = [sections.nth(i).bounding_box() for i in range(2)]
                assert abs(first["y"] - second["y"]) < 2
                assert first["width"] > second["width"]
                assert abs(sections.nth(1).locator(".card").first.bounding_box()["width"] - second["width"]) < 2
                page.set_viewport_size({"width":1280,"height":850})

                galleries = [g for g in page.locator("[data-card-id] .ref-strip").all() if g.locator("a[data-image-preview]").count() > 1]
                assert galleries
                link = galleries[0].locator("a[data-image-preview]").first
                original_url = link.get_attribute("href")
                link.click()
                expect(page.locator("#imagePreview")).to_be_visible()
                expect(page.locator("#previewImage")).to_be_visible()
                assert page.locator("#previewImage").get_attribute("src").endswith(original_url)
                page.keyboard.press("ArrowRight")
                assert not page.locator("#previewImage").get_attribute("src").endswith(original_url)
                expect(page.locator("#previewImage")).to_be_visible()
                stage=page.locator("#previewStage")
                image=page.locator("#previewImage")
                def assert_fit():
                    outer=stage.bounding_box()
                    inner=image.bounding_box()
                    assert inner["width"]<=outer["width"]+1 and inner["height"]<=outer["height"]+1, (outer,inner)
                    assert inner["x"]>=outer["x"]-1 and inner["y"]>=outer["y"]-1
                    assert inner["x"]+inner["width"]<=outer["x"]+outer["width"]+1
                    assert inner["y"]+inner["height"]<=outer["y"]+outer["height"]+1
                    return inner["height"]
                page.wait_for_timeout(150)
                fitted=assert_fit()
                page.click("#previewPlus")
                assert image.bounding_box()["height"] > fitted
                page.click("#previewMinus")
                page.click("#previewZoom")
                page.wait_for_timeout(100)
                assert abs(assert_fit()-fitted)<2
                page.click("#previewActual")
                assert abs(image.bounding_box()["height"]-2400)<2
                page.click("#previewZoom")
                assert_fit()
                stage.hover()
                page.mouse.wheel(0,-120)
                expect(page.locator("#previewScale")).not_to_have_text(str(round(fitted/2400*100))+"%")
                assert image.bounding_box()["height"] > fitted
                page.click("#previewZoom")
                assert_fit()
                page.set_viewport_size({"width":390,"height":844})
                page.wait_for_timeout(200)
                assert_fit()
                page.set_viewport_size({"width":1280,"height":850})
                page.wait_for_timeout(200)
                assert_fit()
                assert len(page.context.pages) == 1
                page.keyboard.press("Escape")
                expect(page.locator("#imagePreview")).to_be_hidden()

                page.locator("#preset + .select-trigger").click()
                page.locator("#preset-menu [role=option]").nth(1).click()
                assert page.locator("aside .ref-strip a").count() == 4
                page.locator("#preset + .select-trigger").click()
                page.keyboard.press("Home")
                page.keyboard.press("Enter")
                page.locator('[data-op="pickCombo"]').click()
                assert page.locator(".combo-picker article").count() == 9
                imported=loom.call("state", {})["records"]
                expected=[r["id"]+"@"+str(r["rev"]) for r in reversed(imported) if r["kind"]=="lora"]
                actual=[b.get_attribute("data-key") for b in page.locator(".combo-picker [data-op=pickApply]").all()]
                assert actual == expected

                assert page.locator(".combo-picker .ref-strip a").count() > 0
                page.locator(".combo-picker .ref-strip a").first.click()
                expect(page.locator("#imagePreview")).to_be_visible()
                assert page.locator("#modal").get_attribute("open") is not None
                page.click("#previewClose")
                expect(page.locator("#imagePreview")).to_be_hidden()
                expect(page.locator("#modal")).to_be_visible()
                assert len(page.context.pages) == 1

                page.locator('[data-op="close"]').click()
                card = page.locator("[data-card-id]").first
                card_id = card.get_attribute("data-card-id")
                card.locator('[data-op="renameCard"]').click()
                page.fill("#cardAlias", "reference-card-test")
                page.click('[data-op="saveAlias"]')
                page.wait_for_selector("#modal", state="hidden")
                expect(page.locator('[data-card-id="'+card_id+'"] .card-title b')).to_have_text("reference-card-test")
                page.reload()
                page.wait_for_selector("[data-card-id]")
                expect(page.locator('[data-card-id="'+card_id+'"] .card-title b')).to_have_text("reference-card-test")
                page.locator('[data-op="new"][data-key="full"]').click()
                page.fill('[data-keyfield="name"]', "本机测试配置")
                page.click('[data-op="save"]')
                page.wait_for_selector("#modal", state="hidden")
                page.click('[data-op="pickCombo"]')
                page.locator(".combo-picker article").filter(has_text="本机测试配置").locator('[data-op="pickApply"]').click()
                page.wait_for_selector(".loaded-combo")
                page.locator(".loaded-combo [data-op=edit]").click()
                page.fill('[data-keyfield="name"]', "renamed-combo-test")
                page.click('[data-op="save"]')
                page.wait_for_selector("#modal", state="hidden")
                assert "renamed-combo-test" in page.locator(".loaded-combo").inner_text()
                page.reload()
                expect(page.locator(".loaded-combo")).to_contain_text("renamed-combo-test")
                page.click('[data-op="pickCombo"]')
                assert "renamed-combo-test" in page.locator(".combo-picker article").last.inner_text()
                page.click('[data-op="close"]')
                page.locator('nav [data-key="3"]').click()
                expect(page.locator("#main article h3").last).to_have_text("renamed-combo-test")
                page.locator('nav [data-key="0"]').click()

                page.set_viewport_size({"width":390,"height":844})
                page.locator("#workflow + .select-trigger").click()
                page.locator("#workflow-menu [role=option]").nth(1).click()
                page.wait_for_selector('[data-lora-section]')
                expect(page.locator('[data-workflow="Krea2"] [data-lora-section]')).to_have_count(2)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                krea_positive = page.locator('[data-param="537/value"]')
                krea_negative = page.locator('[data-param="539/value"]')
                original_krea_positive = krea_positive.input_value()
                assert paste_text(krea_positive, "@a, natural language, (@b:0.7), portrait")
                expect(krea_positive).to_have_value("natural language, portrait,")
                assert not paste_text(krea_negative, "@negative, blur")
                krea_positive.fill("prefix suffix")
                krea_positive.evaluate("(el) => el.setSelectionRange(7, 7)")
                assert paste_text(krea_positive, "@a, middle, @b", False)
                expect(krea_positive).to_have_value("prefix middlesuffix,")
                krea_positive.fill(original_krea_positive)
                krea_width = page.locator('[data-param="508/width"]')
                krea_width.fill("832")
                page.reload()
                expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                expect(krea_width).to_have_value("832")
                page.locator("#workflow + .select-trigger").click()
                page.locator("#workflow-menu [role=option]").first.click()
                expect(page.locator('[data-workflow="Anima"] [data-lora-section]')).to_have_count(2)
                expect(page.locator(".loaded-combo")).to_contain_text("renamed-combo-test")
                page.set_viewport_size({"width":1280,"height":850})
                # Free creation: all four optional fields remain empty.
                page.fill('[data-form="title"]', "")
                page.fill('[data-form="character"]', "")
                page.fill('[data-form="count"]', "")
                page.fill('[data-form="scenes"]', "")
                expect(page.locator("#batchCountTotal")).to_contain_text("1")
                page.click('[data-op="generate"]')
                expect(page.locator("#workspaceProgress")).to_contain_text("排队")
                expect(page.locator("#modal")).to_be_hidden()
                free=loom.call("state", {})["jobs"]
                assert len(free)==1
                assert free[0]["plan"]["topic"] is None
                assert free[0]["plan"]["group"]=="自由创作"
                assert free[0]["plan"]["title"].startswith("创作-")
                assert free[0]["plan"]["title"] in page.locator("#workspaceProgress").inner_text()
                assert free[0]["confirmed"]
                expect(page.locator("#stickyCancel button")).to_be_visible()
                # The isolated worker is never started.
                expect(page.locator("nav button").first).to_have_class("active")
                expect(page.locator("#workspaceResultsBody")).to_be_visible()
                expect(page.locator("#workspaceProgress")).to_contain_text("排队")
                job_id=free[0]["id"]
                remote="simulated-workbench-job"
                with studio.db() as c:
                    c.execute("update jobs set state=?,remote=? where id=?", ("运行",remote,job_id))
                server.STEPS[remote]={"node":"890:905","value":2,"max":8}
                expect(page.locator("#workspaceProgress progress")).to_have_attribute("value","2",timeout=10000)
                expect(page.locator("#workspaceProgress progress")).to_have_attribute("max","8")
                with studio.db() as c:
                    c.execute("update jobs set state=? where id=?",("完成",job_id))
                    c.execute("insert into art values(?,?,?,?,?,?,?,?)",("browser-test-art",job_id,str(Path(work)/"browser-test-art.png"),"待验收",123,"{}","synthetic",studio.now()))
                server.STEPS.pop(remote,None)
                expect(page.locator("#workspaceArt a[data-image-preview]")).to_be_visible(timeout=10000)
                expect(page.locator("#workspaceArt [data-op=保留]")).to_have_count(0)
                expect(page.locator("#workspaceArt [data-op=成片]")).to_have_count(0)
                # A historical raw prompt retains @ tags; only the clipboard is filtered.
                raw_positive = r"@artist, 1girl, (@weighted \(name\):0.3), (blue hair:1.2), @other, detail eyes, text@example.com, (red, blue:1.1)"
                with studio.db() as c:
                    original = json.loads(c.execute("select plan from jobs where id=?", (job_id,)).fetchone()[0])
                    plan = dict(original, summary=dict(original["summary"], positive=raw_positive))
                    c.execute("update jobs set plan=? where id=?", (studio.encode(plan),job_id))
                page.locator('#workspaceArt [data-op="copyPositive"]').click()
                page.wait_for_function("(expected) => window.__hueloomClipboard === expected", arg="1girl, (blue hair:1.2), detail eyes, text@example.com, (red, blue:1.1)")
                assert loom.call("positive-prompt", {"id":"browser-test-art"})["positive"] == raw_positive
                with studio.db() as c:
                    c.execute("update jobs set plan=? where id=?", (studio.encode(original),job_id))

                # Historical pending/retained/final works all have the same gallery actions.
                with studio.db() as c:
                    for ident,status in (("browser-retained","\u4fdd\u7559"),("browser-final","\u6210\u7247")):
                        c.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,job_id,str(Path(work)/(ident+".png")),status,123,"{}","synthetic",studio.now()))
                # Fixture inserts do not emit a workbench event; sync the test page explicitly.
                page.evaluate("() => sync(true)")
                expect(page.locator("#workspaceArt .art-card")).to_have_count(3,timeout=10000)
                expect(page.locator("#workspaceArt [data-op=\u4fdd\u7559]")).to_have_count(0)
                expect(page.locator("#workspaceArt [data-art]")).to_have_count(0)
                page.locator('nav [data-key="2"]').click()
                pending=page.locator('.art-card:has([data-art="browser-test-art"])')
                retained=page.locator('.art-card:has([data-art="browser-retained"]), .art-card:has([data-art="browser-final"])')
                expect(page.locator('#artGrid .art-card')).to_have_count(3)
                expect(page.locator('[data-op=\u4fdd\u7559]')).to_have_count(0)
                expect(page.locator('#status')).to_have_count(0)
                expect(pending.locator("[data-op=\u5220\u9664]")).to_have_count(1)
                expect(retained.locator("[data-op=\u5220\u9664]")).to_have_count(2)
                box=pending.locator(".art-card-header input[data-art]")
                expect(box).to_be_visible()
                assert box.evaluate("(el) => getComputedStyle(el).borderRadius") == "4px"
                header=pending.locator(".art-card-header").bounding_box()
                bounds=box.bounding_box()
                assert bounds["x"] > header["x"] + header["width"] - 45
                box.check()
                expect(box).to_be_checked()
                second=retained.first.locator(".art-card-header input[data-art]")
                second.focus()
                page.keyboard.press("Space")
                expect(second).to_be_checked()
                page.click('[data-op="compare"]')
                expect(page.locator("#modal .pair a[data-image-preview]")).to_have_count(2)
                page.keyboard.press("Escape")
                expect(page.locator("#modal")).to_be_hidden()
                # Previously pending art can go directly into a local photo draft.
                page.click('[data-op="photo"]')
                expect(page.locator('#dy-strip button')).to_have_count(2)
                page.locator('nav [data-key="2"]').click()
                box.uncheck()
                second.uncheck()
                with studio.db() as c:
                    c.execute("delete from art where id in (?,?)",("browser-retained","browser-final"))
                page.locator("nav button").first.click()
                expect(page.locator("#workspaceArt .art-card")).to_have_count(1,timeout=10000)
                page.locator("#workspaceArt a[data-image-preview]").click()
                expect(page.locator("#imagePreview")).to_be_visible()
                page.click("#previewClose")
                page.reload()
                expect(page.locator("#workspaceArt a[data-image-preview]")).to_be_visible()
                assert page.locator("nav button").first.get_attribute("class") == "active"
                page.click("#resultsToggle")
                expect(page.locator("#workspaceResultsBody")).to_be_hidden()
                page.reload()
                expect(page.locator("#workspaceResultsBody")).to_be_hidden()
                page.click("#resultsToggle")
                expect(page.locator("#workspaceArt a[data-image-preview]")).to_be_visible()
                with studio.db() as c:
                    c.execute("delete from art where id=?",("browser-test-art",))
                expect(page.locator("#workspaceArt a[data-image-preview]")).to_have_count(0,timeout=10000)
                expect(page.locator("#workspaceProgress .batch-jobs")).to_have_count(0)

                # Legacy topic is a fixture now; the management page no longer creates topics.
                combo=next(r for r in loom.call("state",{})["records"]
                           if r["kind"]=="full" and r["data"]["name"]=="renamed-combo-test")
                with studio.db() as c:
                    legacy=studio.save(c,"topic",dict(name="测试题材",binding=[combo["id"],combo["rev"]]))
                page.reload()
                page.locator('nav [data-key="4"]').click()
                page.locator('#legacyTopicArchive summary').click()
                page.locator(f'[data-op="enter"][data-key="{legacy[0]}@{legacy[1]}"]').click()
                page.fill('[data-form="title"]', "本机测试")
                page.fill('[data-form="count"]', "2")
                expect(page.locator("#batchCountTotal")).to_contain_text("2")
                page.click('[data-op="generate"]')
                expect(page.locator("#workspaceProgress")).to_contain_text("排队 2")
                jobs = [j for j in loom.call("state", {})["jobs"] if j["plan"]["topic"]]
                assert len(jobs) == 2 and all(
                    j["state"] == "排队" and j["confirmed"] for j in jobs
                )
                assert all(j["plan"]["group"] == "测试题材" for j in jobs)
                assert (
                    jobs[0]["plan"]["summary"]["seeds"]
                    != jobs[1]["plan"]["summary"]["seeds"]
                )
                page.locator("#stickyCancel button").click()
                expect(page.locator("#workspaceProgress")).to_contain_text("取消 2")
                expect(page.locator("#stickyCancel button")).to_have_count(0)
                assert all(j["state"]=="取消" for j in loom.call("state",{})["jobs"] if j["plan"]["topic"])
                assert not studio.tick()
                # The topic intentionally binds its original full-combo version.
                bound_combo = page.locator(".loaded-combo b").inner_text()
                restart_toggle = page.locator('[data-card-id]').first.locator('input[type="checkbox"]').first
                restart_enabled = not restart_toggle.is_checked()
                restart_toggle.set_checked(restart_enabled)
                page.locator('[data-card-id]').first.locator('input[type="number"]').first.fill("0.55")
                page.click("#resultsToggle")
                expect(page.locator("#workspaceResultsBody")).to_be_hidden()
                # Close and restart Chromium with the same isolated profile.
                # Avoid sessionStorage restoration, so only durable draft state can pass.
                browser.close()
                browser = engine.chromium.launch_persistent_context(
                    profile, channel="chrome", args=["--disable-gpu"],
                    viewport={"width":1280,"height":850}
                )
                page = browser.pages[0]
                page.route("**/media/**", lambda route: route.fulfill(status=200, content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="2400"><rect width="1400" height="2400" fill="#ddd"/></svg>'))
                page.route("**/api/comfy-status",lambda route:route.fulfill(json=connection))
                page.goto(loom.BASE)
                expect(page.locator('[data-form="count"]')).to_have_value("2")
                expect(page.locator('[data-form="title"]')).to_have_value("\u672c\u673a\u6d4b\u8bd5")
                expect(page.locator(".loaded-combo b")).to_have_text(bound_combo)
                expect(page.locator('[data-op="detach"]')).to_be_visible()
                assert page.locator('[data-card-id]').first.locator('input[type="checkbox"]').first.is_checked() == restart_enabled
                expect(page.locator('[data-card-id]').first.locator('input[type="number"]').first).to_have_value("0.55")
                expect(page.locator("#workspaceResultsBody")).to_be_hidden()
                assert len(loom.call("state",{})["jobs"])==3
                browser.close()
                print("GUI / Skill / SQLite 双候选确认边界通过")
        finally:
            service.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    check()
