"""真实 Chrome + 隔离回环服务，验证候选文件导入、筛选、详情、确认与删除。"""
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_discovery import bundle, candidate
import server
import studio

sys.path.insert(0, str(ROOT / "skill/hueloom/scripts"))
import loom


def choose(page, key, label):
    page.locator(f'[aria-controls="candidate-{key}-menu"]').click()
    page.locator(f'#candidate-{key}-menu').get_by_role("option", name=label, exact=True).click()


def cli_file(path):
    """使用真正 CLI 参数解析和 HTTP 请求，BASE 仅在测试中指向隔离端口。"""
    output = io.StringIO()
    with patch.object(sys, "argv", ["loom.py", "candidate-import", "--file", str(path)]), contextlib.redirect_stdout(output):
        loom.main()
    return json.loads(output.getvalue())


def test():
    test_root = Path(os.environ["HUE_TEST_ROOT"]).resolve()
    test_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=test_root) as work, socket.socket() as sock:
        root = Path(work)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        # Keep production state, ComfyUI health, and worker submission entirely out of this test.
        with (patch.object(studio, "HOME", root), patch.object(studio, "DATABASE", root / "synthetic.sqlite"),
              patch.object(studio, "WORKS", root / "works"),
              patch.object(server, "HOST", f"127.0.0.1:{port}"),
              patch.object(server, "comfy_health", return_value={"state":"offline","version":"","can_restart":True}),
              patch.object(server, "catalog", side_effect=ValueError("合成测试：没有兼容 ComfyUI")),
              patch.object(loom, "BASE", f"http://127.0.0.1:{port}")):
            studio.init(import_combos=False)
            with studio.db() as conn:
                conn.execute("insert into records values('test-combo',1,'full',?,?)",
                             (studio.encode({"name":"合成完整组合"}), studio.now()))
            service=uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="error", lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(80):
                    if service.started: break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    context=browser.new_context(viewport={"width":1280,"height":850})
                    page=context.new_page()
                    page.set_default_timeout(10000)
                    errors=[]
                    page.on("pageerror",lambda e: errors.append(str(e)))
                    requested=[]
                    page.route("**/*",lambda route: (requested.append(route.request.url),route.continue_()) if route.request.url.startswith(loom.BASE+"/") else route.abort())
                    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: {
                        writeText: async text => { window.__candidateClipboard = text; }
                    }});""")
                    page.goto(loom.BASE)
                    expect(page.locator('#main')).to_contain_text("尚未加载兼容工作流")
                    navigation=[("0","生图工作台"),("2","作品图库"),("6","预定批次"),("3","组合管理"),("4","探索与任务"),("5","发布管理")]
                    buttons=page.locator('#nav button[data-op="page"]')
                    expect(buttons).to_have_count(6)
                    for index,(key,title) in enumerate(navigation):
                        button=buttons.nth(index)
                        expect(button).to_have_attribute("data-key",key)
                        expect(button.locator('svg')).to_be_visible()
                        expect(button).to_have_accessible_name(title)
                        expect(button).to_contain_text(title)
                        button.click()
                        if key=="6":
                            expect(page.locator("#toast")).to_contain_text("加载工作流")
                            continue
                        expect(page.locator('#main h1')).to_have_text(title)
                        expect(page.locator('#nav button.active')).to_have_attribute("data-key",key)
                    expect(page.locator('#nav [data-op="comic"]')).to_have_accessible_name("漫画编辑")
                    expect(page.locator('#nav button').last).to_have_attribute("data-op","comic")
                    page.locator('[data-op="page"][data-key="4"]').click()
                    expect(page.locator('#candidateInbox')).to_be_visible()
                    page.locator('[data-op="explore"]').click()
                    expect(page.locator("#toast")).to_contain_text("已复制探索请求")
                    handoff=page.evaluate("window.__candidateClipboard")
                    assert "每群目标 3 项" in handoff and "0 候选" in handoff and "结构化候选 JSON" in handoff
                    assert "不调用 Codex、Windows" in handoff and "不得生成或发布" in handoff

                    expect(page.locator('#candidateContent')).to_contain_text("尚未收到结构化探索包")
                    a=candidate("test-a",title="合成题材·拒绝复现")
                    a["summary"]='<img src="https://example.org/evil"> 合成文本应安全转义'
                    a["source"]["evidence"]="测试：实际核验范围 1–2/2"
                    a["panels"]=[dict(visual="第一分镜：暖光下角色伸手",caption="第一句"),dict(visual="第二分镜：雨夜角色回望",caption="第二句 <img src=evil>")]
                    b=candidate("test-b",title="合成题材·确认")
                    c=candidate("test-c",group="Nikke",category="精美插画",title="合成插画·暖光",url="https://example.org/illustrations/03")
                    cover=[dict(group="明日方舟",attempted=True,status="completed",note="合成检索已完成"),
                           dict(group="Nikke",attempted=True,status="limited",note="合成检索受限")]
                    packet=bundle([a,b,c],coverage=cover)
                    path=root/"packet.json"
                    path.write_text(json.dumps(packet,ensure_ascii=False),encoding="utf8")
                    imported=cli_file(path)
                    assert imported["imported"]==3
                    # Polling imports the actual records; no page reload is required.
                    expect(page.locator('#candidateContent .candidate-card')).to_have_count(3,timeout=15000)
                    expect(page.locator('#candidateSummary')).to_contain_text("3 待筛选")
                    expect(page.locator('#candidateReceipts,.candidate-receipt')).to_have_count(0)
                    receipts=loom.call("candidate-list",{"date":"2026-12-27"})["runs"]
                    assert sum(x["attempted"] is True for x in receipts[0]["coverage"])==2
                    assert any(x["note"]=="合成检索受限" for x in receipts[0]["coverage"])
                    page.screenshot(path=str(test_root/"candidate-inbox-desktop.png"),full_page=True,animations="disabled")
                    choose(page,"group","Nikke")
                    expect(page.locator('.candidate-card')).to_have_count(1)
                    expect(page.locator('.candidate-card')).to_contain_text("暖光")
                    choose(page,"category","小剧场")
                    expect(page.locator('.candidate-card')).to_have_count(0)
                    choose(page,"group","全部题材群")
                    expect(page.locator('.candidate-card')).to_have_count(2)
                    page.locator('[data-candidate-id="test-a"] [data-op="candidateDetail"]').click()
                    expect(page.locator('#sheet')).to_contain_text("实际核验范围 1–2/2")
                    expect(page.locator('#sheet')).to_contain_text("博士")
                    expect(page.locator('#sheet img')).to_have_count(0)
                    expect(page.locator('#sheet a')).to_have_attribute("href","https://example.org/works/01")
                    prompts=page.locator('#sheet .candidate-ai')
                    expect(prompts).to_have_count(2)
                    expect(page.locator('[data-candidate-id="test-a"]')).to_contain_text("2 张独立画面")
                    for index, token, excluded in [(0,"第一分镜：暖光下角色伸手","第二分镜：雨夜角色回望"),(1,"第二分镜：雨夜角色回望","第一分镜：暖光下角色伸手")]:
                        panel=prompts.nth(index)
                        expect(panel.locator('[data-model]')).to_have_count(2)
                        copied={}
                        for model in ("Anima","Krea2"):
                            target=panel.locator(f'[data-model="{model}"]')
                            target.locator('summary').click()
                            expect(target.locator('pre')).to_contain_text(token)
                            target.get_by_role('button',name=f"复制{model}提示词").click()
                            expect(target.locator('[role="status"]')).to_have_text("已复制")
                            prompt=page.evaluate("window.__candidateClipboard")
                            assert token in prompt and excluded not in prompt
                            assert "正向提示词：" in prompt and "负向提示词：" in prompt and "博士" in prompt
                            assert prompt==target.locator('pre').text_content()
                            assert "https://example.org" not in prompt
                            copied[model]=prompt
                        assert "Danbooru/Anima" in copied["Anima"] and "逗号分隔的标签列表" in copied["Anima"]
                        assert "Krea2" in copied["Krea2"] and "英文自然语言画面描述" in copied["Krea2"]
                        assert "非自然语言叙述" not in copied["Krea2"] and copied["Anima"]!=copied["Krea2"]
                    expect(page.locator('#sheet img')).to_have_count(0)
                    page.screenshot(path=str(test_root/"candidate-inbox-detail.png"),animations="disabled")
                    expect(page.locator('#sheet [data-op="candidateDelete"]')).to_have_count(0)
                    expect(page.locator('#sheet [data-op="candidateAdopt"]')).to_have_text("已采用")
                    page.locator('#sheet [data-op="candidateIgnore"]').click()
                    expect(page.locator("#hue-dialog")).to_contain_text("保留候选记录与作品")
                    page.screenshot(path=str(test_root/"candidate-confirm-dialog.png"),animations="disabled")
                    page.keyboard.press("Escape")
                    expect(page.locator("#modal")).to_be_visible()
                    expect(page.locator('[data-candidate-id="test-a"]')).to_be_visible()
                    page.locator('#sheet [data-op="candidateIgnore"]').click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator('[data-candidate-id="test-a"]')).to_have_count(0)
                    expect(page.locator('[data-candidate-id="test-b"] [data-op="candidateAdopt"]')).to_have_text("已采用")
                    page.locator('[data-candidate-id="test-b"] [data-op="candidateAdopt"]').click()
                    expect(page.locator("#main h1")).to_have_text("探索与任务")
                    expect(page.locator("#toast")).to_contain_text("已采用候选")
                    # Adoption does not need a compatible workflow and does not open the workbench.
                    adopted=loom.call("candidate-list",{"date":"all","status":"confirmed"})["candidates"][0]
                    assert adopted["topic"] is None and adopted["id"]=="test-b"
                    assert adopted["feedback_revision"]==1
                    expect(page.locator('[data-candidate-id="test-b"]')).to_have_count(0)
                    saved=loom.call("state",{})
                    assert not [r for r in saved["records"] if r["kind"]=="topic"]
                    assert not saved["jobs"] and not saved["art"]
                    choose(page,"category","精美插画")
                    expect(page.locator('[data-candidate-id="test-c"]')).to_be_visible()
                    page.locator('[data-candidate-id="test-c"] [data-op="candidateDetail"]').click()
                    expect(page.locator('#sheet .candidate-ai')).to_have_count(1)
                    for model in ("Anima","Krea2"):
                        page.locator('#sheet').get_by_role('button',name=f"复制{model}提示词").click()
                        prompt=page.evaluate("window.__candidateClipboard")
                        assert model in prompt and "精美插画" in prompt and "第 1 / 1 张" in prompt and "博士" not in prompt
                    page.set_viewport_size({"width":390,"height":844})
                    page.locator('#sheet [data-model="Krea2"] summary').click()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    page.set_viewport_size({"width":1280,"height":850})
                    page.locator('[data-op="close"]').click()
                    page.locator('[data-candidate-id="test-c"] [data-op="candidateIgnore"]').click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator('[data-candidate-id="test-c"]')).to_have_count(0)
                    assert cli_file(path)["replay"] is True
                    duplicate=candidate("new-id",title=a["title"],url="https://example.org/works/01/#tracking")
                    report=loom.call("candidate-import",bundle([duplicate],"next-day","2026-12-28"))
                    assert report["duplicates"]==1 and report["duplicate_items"][0]["status"]=="ignored"
                    # Explicit manual upload accepts a genuine JSON envelope, not a Page document.
                    zero=bundle([], "zero-run", "2026-12-29")
                    path2=root/"zero.json"
                    path2.write_text(json.dumps(zero,ensure_ascii=False),encoding="utf8")
                    page.locator('#candidateFileInput').set_input_files(path2)
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator('#candidateSummary')).to_contain_text("2026-12-29")
                    assert loom.call('candidate-list',{'date':'2026-12-29'})['runs'][0]['run_id']=='zero-run'
                    choose(page,"date","2026-12-27")
                    choose(page,"category","小剧场 / 精美插画")
                    choose(page,"status","全部状态")
                    expect(page.locator('.candidate-card')).to_have_count(3)
                    expect(page.locator('[data-candidate-id="test-a"]')).to_contain_text("已忽略")
                    expect(page.locator('[data-candidate-id="test-b"]')).to_contain_text("已采用")
                    expect(page.locator('[data-candidate-id="test-c"]')).to_contain_text("已忽略")
                    expect(page.locator("#candidateSummary")).to_contain_text("2 已忽略")
                    expect(page.locator("#candidateSummary")).not_to_contain_text("已删除")
                    choose(page,"status","已采用")
                    expect(page.locator(".candidate-card")).to_have_count(1)
                    choose(page,"status","已忽略")
                    expect(page.locator(".candidate-card")).to_have_count(2)
                    page.locator('[data-candidate-id="test-a"] [data-op="candidateAdopt"]').click()
                    expect(page.locator(".candidate-card")).to_have_count(1)
                    choose(page,"status","已采用")
                    expect(page.locator(".candidate-card")).to_have_count(2)
                    page.locator('[data-candidate-id="test-a"] [data-op="candidateIgnore"]').click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator(".candidate-card")).to_have_count(1)
                    with studio.db() as conn:
                        from discovery import read_feedback
                        feedback = read_feedback(conn,{})
                        assert feedback["counts"]=={"adopted":1,"ignored":2}
                        assert {i["id"]:i["revision"] for i in feedback["items"]}=={"test-a":3,"test-b":1,"test-c":1}
                    choose(page,"status","全部状态")
                    fresh = candidate("test-d", group="Nikke", category="精美插画", title="跨日新候选", url="https://example.org/illustrations/04")
                    assert loom.call("candidate-import", bundle([fresh], "fresh-run", "2026-12-28"))["imported"] == 1
                    choose(page,"date","全部日期")
                    expect(page.locator('#candidateSummary')).to_contain_text("全部日期")
                    expect(page.locator('.candidate-card')).to_have_count(4)
                    assert any(r['date']=='2026-12-28' for r in loom.call('candidate-list',{'date':'all'})['runs'])
                    choose(page,"group","Nikke")
                    expect(page.locator('.candidate-card')).to_have_count(2)
                    choose(page,"status","待筛选")
                    expect(page.locator('.candidate-card')).to_have_count(1)
                    expect(page.locator('[data-candidate-id="test-d"]')).to_be_visible()
                    choose(page,"date","2026-12-27")
                    expect(page.locator('.candidate-card')).to_have_count(0)
                    choose(page,"date","最新探索日")
                    expect(page.locator('#candidateSummary')).to_contain_text("2026-12-29")
                    page.set_viewport_size({"width":390,"height":844})
                    page.screenshot(path=str(test_root/"candidate-inbox-mobile.png"),full_page=True,animations="disabled")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), "mobile horizontal overflow"
                    assert not errors, errors
                    assert all(url.startswith(loom.BASE+"/") for url in requested)
                    browser.close()
                    print("candidate inbox: actual Chrome + CLI + loopback API; desktop/mobile, all state transitions passed")
            finally:
                service.should_exit=True
                thread.join(10)
                assert not thread.is_alive()


if __name__ == "__main__":
    test()
