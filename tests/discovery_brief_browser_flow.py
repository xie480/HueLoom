"""Real Chrome + isolated service: V1/V2 candidate UI, clipboard, topic and work association."""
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
from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from test_discovery import candidate, bundle, brief, bundle_v2
import server
import studio


def test():
    test_root=Path(os.environ["HUE_TEST_ROOT"]).resolve()
    with tempfile.TemporaryDirectory(dir=test_root) as folder,socket.socket() as sock:
        root=Path(folder); works=root/"works"; works.mkdir()
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        address=f"http://127.0.0.1:{port}"
        with (patch.multiple(studio,HOME=root,WORKS=works,DATABASE=root/"studio.sqlite"),
              patch.object(server,"WORKS",works),
              patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(server,"get",side_effect=AssertionError("No real ComfyUI"))):
            studio.init(import_combos=False)

            def api(op,data=None):
                r=requests.post(address+"/api/"+op,json=data or {},headers={"X-HueLoom":"local"},timeout=10)
                r.raise_for_status()
                return r.json()

            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,
                                                   log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if service.started: break
                    time.sleep(.1)
                assert service.started
                cfg=api("catalog",dict(name="Anima"))
                for key in ("groups","cards","presets","profile"): cfg.pop(key,None)
                api("save",dict(kind="full",data=dict(name="合成完整组合",config=cfg)))
                old=candidate("legacy",title="合成旧分镜")
                old["panels"]=[dict(visual="第一图旧画面",caption="第一句"),dict(visual="第二图旧画面",caption="第二句")]
                assert api("candidate-import",bundle([old]))["imported"]==1
                for i in range(14):
                    assert api("candidate-import",bundle([],f"historical-{i}","2026-12-26"))["imported"]==0
                old_receipts=api("candidate-list",{"date":"all"})["runs"]
                assert len(old_receipts)==15

                items=[brief("single",form="单图情境",title="合成单图情境"),
                       brief("reaction",form="多人反应集",title="合成多人反应"),
                       brief("series",form="连续小剧场",title="合成连续"),
                       brief("illustration",group="Nikke",category="精美插画",title="合成插画")]
                items[-1]["direction"]="推荐画幅：横图（16:9）。合成构图方向。【BGM备选·仅投稿参考，不写入剧情/分镜/生图提示词】Piano: A Beautiful Song（Piano Collections NieR:Automata）；幻昼3.0 (纯音版)（合成作者）；City In Slow time（Prologue，公开榜元数据）。曲目来源：https://example.org/music；抖音投稿可用性未核验。"
                items[0]["direction"]="合成原创框架。\n【BGM备选·仅投稿参考】\n1. Someone In The Crowd(纯音乐) — BlastW\n2. Tomorrow — Kevin Penkin\n3. Piano: Vague Hope — Piano Collections NieR:Automata\n可用性：未核验"
                fixture=root/"v2.json"
                packet=bundle_v2(items)
                fixture.write_text(json.dumps(packet,ensure_ascii=False),encoding="utf-8")
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    context=browser.new_context(viewport={"width":1440,"height":950},
                                                permissions=["clipboard-read","clipboard-write"])
                    page=context.new_page()
                    page.set_default_timeout(15000)
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(address+"/") else route.abort())
                    page.goto(address)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator('nav [data-key="4"]').click()
                    expect(page.locator('[data-candidate-id="legacy"]')).to_be_visible()
                    before_copy=api("candidate-list",{"date":"all"})["candidates"]
                    anchor=page.locator('[data-candidate-id="legacy"] [data-op="candidateQuickCopy"]')
                    pop=page.locator('.candidate-copy-popover')
                    legacy_copies={}
                    for i,token in enumerate(("第一图旧画面","第二图旧画面")):
                        for model in ("Anima","Krea2"):
                            anchor.click()
                            expect(pop).to_be_visible()
                            expect(page.locator('#modal')).not_to_be_visible()
                            button=pop.get_by_role("button",name=f"复制{model}提示词").nth(i)
                            button.click()
                            copied=page.evaluate("navigator.clipboard.readText()")
                            assert token in copied and ("第二图旧画面" if i==0 else "第一图旧画面") not in copied
                            expect(pop).to_have_count(0)
                            legacy_copies[i,model]=copied
                    assert api("candidate-list",{"date":"all"})["candidates"]==before_copy
                    page.locator('[data-candidate-id="legacy"] [data-op="candidateDetail"]').click()
                    expect(page.locator('#sheet .candidate-ai')).to_have_count(2)
                    for i,token in enumerate(("第一图旧画面","第二图旧画面")):
                        page.locator('#sheet .candidate-ai').nth(i).get_by_role("button",name="复制Anima提示词").click()
                        copied=page.evaluate("navigator.clipboard.readText()")
                        assert token in copied and ("第二图旧画面" if i==0 else "第一图旧画面") not in copied
                        assert "Gemini" not in copied and "正向提示词：" in copied
                        assert copied==legacy_copies[i,"Anima"]
                        page.locator('#sheet .candidate-ai').nth(i).get_by_role("button",name="复制Krea2提示词").click()
                        assert page.evaluate("navigator.clipboard.readText()")==legacy_copies[i,"Krea2"]
                    page.locator('#modal [data-op="close"]').click()
                    page.locator('#candidateFileInput').set_input_files(fixture)
                    page.locator('#hue-dialog-confirm').click()
                    expect(page.locator('.candidate-card')).to_have_count(4)
                    art=page.locator('[data-candidate-id="illustration"]')
                    expect(art.locator('.candidate-orientation')).to_have_text("推荐画幅横图（16:9）")
                    expect(art.locator('.candidate-direction')).to_have_text("原创方向 合成构图方向。")
                    expect(art.locator('.candidate-track')).to_have_count(3)
                    for i,title in enumerate(("Piano: A Beautiful Song","幻昼3.0 (纯音版)","City In Slow time")):
                        button=art.locator('.candidate-track').nth(i)
                        expect(button).to_have_text(title)
                        button.focus()
                        page.keyboard.press("Enter")
                        assert page.evaluate("navigator.clipboard.readText()")==title
                    story=page.locator('[data-candidate-id="single"]')
                    expect(story.locator('.candidate-orientation')).to_have_count(0)
                    expect(story.locator('.candidate-track')).to_have_count(3)
                    story.locator('.candidate-track').first.click()
                    assert page.evaluate("navigator.clipboard.readText()")=="Someone In The Crowd(纯音乐)"
                    expect(page.locator('[data-candidate-id="reaction"] .candidate-bgm')).to_have_count(0)
                    art.locator('[data-op="candidateDetail"]').click()
                    expect(page.locator('#sheet .candidate-track')).to_have_count(3)
                    page.locator('#sheet .candidate-track').nth(1).click()
                    assert page.evaluate("navigator.clipboard.readText()")=="幻昼3.0 (纯音版)"
                    page.locator('#sheet').get_by_role("button",name="复制Anima提示词").click()
                    copied=page.evaluate("navigator.clipboard.readText()")
                    assert "推荐画幅：横图（16:9）" in copied
                    assert "Piano: A Beautiful Song" not in copied and "https://example.org/music" not in copied and "BGM备选" not in copied
                    page.locator('#modal [data-op="close"]').click()
                    art.scroll_into_view_if_needed()
                    page.screenshot(path=str(test_root/"candidate-orientation-bgm-desktop.png"))
                    page.set_viewport_size({"width":390,"height":844})
                    art.scroll_into_view_if_needed()
                    assert art.locator('.candidate-track').nth(1).bounding_box()["width"] <= 390
                    page.screenshot(path=str(test_root/"candidate-orientation-bgm-mobile.png"))
                    page.set_viewport_size({"width":1440,"height":950})

                    page.locator('[aria-controls="candidate-date-menu"]').click()
                    page.locator('#candidate-date-menu').get_by_role("option",name="全部日期",exact=True).click()
                    expect(page.locator('.candidate-card')).to_have_count(5)
                    expect(page.locator('#candidateReceipts,.candidate-receipt')).to_have_count(0)
                    expect(page.locator('.candidate-card').first).to_be_in_viewport()
                    page.screenshot(path=str(test_root/"discovery-v2-inbox-no-receipts.png"),animations="disabled")
                    receipts=api("candidate-list",{"date":"all"})["runs"]
                    assert [r for r in receipts if r["run_id"]!="brief-run"]==old_receipts

                    for item in items:
                        key=item["id"]
                        candidate_before=api("candidate-list",{"date":"all"})["candidates"]
                        anchor=page.locator(f'[data-candidate-id="{key}"] [data-op="candidateQuickCopy"]')
                        quick_copies={}
                        for model in ("Anima","Krea2"):
                            anchor.click()
                            expect(pop).to_be_visible()
                            expect(page.locator('#modal')).not_to_be_visible()
                            # The compact box is near its anchor and within viewport.
                            ab=anchor.bounding_box(); pb=pop.bounding_box()
                            assert 0<=pb["x"] and pb["x"]+pb["width"]<=page.viewport_size["width"]
                            assert abs(pb["y"]+pb["height"]-ab["y"])<10 or abs(pb["y"]-ab["y"]-ab["height"])<10
                            if key=="single" and model=="Anima":
                                page.screenshot(path=str(test_root/"candidate-copy-anchored-desktop.png"))
                            pop.get_by_role("button",name=f"复制{model}提示词").click()
                            quick_copies[model]=page.evaluate("navigator.clipboard.readText()")
                            expect(pop).to_have_count(0)
                        if key=="illustration":
                            page.set_viewport_size({"width":390,"height":844})
                            anchor.click()
                            expect(pop).to_be_visible()
                            pb=pop.bounding_box(); ab=anchor.bounding_box()
                            assert pb["x"]>=0 and pb["x"]+pb["width"]<=390
                            assert abs(pb["y"]+pb["height"]-ab["y"])<10 or abs(pb["y"]-ab["y"]-ab["height"])<10
                            page.screenshot(path=str(test_root/"candidate-copy-anchored-mobile.png"))
                            pop.get_by_role("button",name="复制Anima提示词").click()
                            assert page.evaluate("navigator.clipboard.readText()")==quick_copies["Anima"]
                            expect(pop).to_have_count(0)
                            page.set_viewport_size({"width":1440,"height":950})
                        anchor.click()
                        page.keyboard.press("Escape")
                        expect(pop).to_have_count(0)
                        anchor.click()
                        anchor.click()
                        expect(pop).to_have_count(0)
                        anchor.click()
                        expect(pop).to_be_visible()
                        page.mouse.click(2,2)
                        expect(pop).to_have_count(0)
                        assert api("candidate-list",{"date":"all"})["candidates"]==candidate_before
                        page.locator(f'[data-candidate-id="{key}"] [data-op="candidateDetail"]').click()
                        expect(page.locator('#sheet')).to_contain_text("原作设定依据")
                        expect(page.locator('#sheet .candidate-ai')).to_have_count(0)
                        expect(page.locator('#sheet [data-model]')).to_have_count(2)
                        if item["category"]=="小剧场":
                            for term in (item["format"],"人物关系","核心冲突","第一人称代入","Gemini 创作委托"):
                                expect(page.locator('#sheet')).to_contain_text(term)
                        else:
                            for term in ("插画情境","构图方向","人气依据"):
                                expect(page.locator('#sheet')).to_contain_text(term)
                        for model in ("Anima","Krea2"):
                            model_panel=page.locator(f'#sheet [data-model="{model}"]')
                            model_panel.locator("summary").click()
                            model_panel.get_by_role("button",name=f"复制{model}提示词").click()
                            expect(model_panel.locator('[role="status"]')).to_have_text("已复制")
                            prompt=page.evaluate("navigator.clipboard.readText()")
                            assert model in prompt and prompt.replace("\r\n","\n")==model_panel.locator("pre").text_content(), (model,repr(prompt[:90]),repr(model_panel.locator("pre").text_content()[:90]))
                            assert item["title"] in prompt and "原作设定依据" in prompt and "OOC" in prompt
                            assert prompt==quick_copies[model]
                            if item["category"]=="小剧场":
                                assert "禁止为用户编写任何直接或间接台词" in prompt and "Gemini" in prompt
                                single="只设计一张"
                                reaction="不要求连续剧情"
                                series="设计连贯小剧场"
                                if key=="reaction":
                                    assert "测试角色乙" in prompt and "每个角色分开呈现" in prompt
                                    assert reaction in prompt and single not in prompt and series not in prompt
                                    assert "不强制固定数量" not in prompt
                                elif key=="single":
                                    assert single in prompt and reaction not in prompt and series not in prompt
                                    assert "不强制固定数量" not in prompt and "画面数由创作需要合理决定" not in prompt
                                else:
                                    assert series in prompt and "不强制固定数量" in prompt
                                    assert single not in prompt and reaction not in prompt
                            else:
                                assert "优先单角色" in prompt and "极端透视" in prompt
                            model_panel.locator("summary").click()
                        if key in ("reaction","illustration"):
                            page.screenshot(path=str(test_root/f"discovery-v2-{key}.png"),animations="disabled")
                        page.locator('#modal [data-op="close"]').click()
                    expect(page.locator('nav [data-key="1"]')).to_have_count(0)
                    # Explicit adoption is independent; bringing an adopted candidate into the workbench only changes title and character.
                    page.locator('nav [data-key="0"]').click()
                    page.locator('[data-form="title"]').fill("original title")
                    page.locator('[data-form="character"]').fill("original role")
                    page.locator('[data-form="scenes"]').fill("preserve storyboard,")
                    page.locator('[data-param="2151:1/value"]').check()
                    page.locator('[data-param="2151:2/value"]').fill("synthetic test")
                    before=page.evaluate("JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1')).Anima")
                    page.locator('nav [data-key="4"]').click()
                    page.locator('[data-candidate-id="reaction"] [data-op="candidateAdopt"]').click()
                    expect(page.locator('#main h1')).to_have_text("探索与任务")
                    expect(page.locator('[data-candidate-id="reaction"]')).to_have_count(0)
                    assert page.evaluate("JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1')).Anima")==before
                    page.locator('[aria-controls="candidate-status-menu"]').click()
                    page.locator('#candidate-status-menu').get_by_role("option",name="已采用",exact=True).click()
                    action=page.locator('[data-candidate-id="reaction"] [data-op="candidateCreate"]')
                    action.click()
                    expect(page.locator('#hue-dialog')).to_be_visible()
                    page.locator('#hue-dialog-cancel').click()
                    expect(action).to_be_visible()
                    assert not api("state")["jobs"]
                    action.click()
                    page.locator('#hue-dialog-confirm').click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    expect(page.locator('[data-form="title"]')).to_have_value(items[1]["title"])
                    expect(page.locator('[data-form="character"]')).to_have_value("、".join(items[1]["characters"]))
                    expect(page.locator('[data-form="scenes"]')).to_have_value("preserve storyboard,")
                    after=page.evaluate("JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1')).Anima")
                    assert after["config"]==before["config"]
                    snapshot=api("state")
                    assert not [r for r in snapshot["records"] if r["kind"]=="topic"]
                    assert snapshot["jobs"]==snapshot["art"]==[]
                    adopted=api("candidate-list",{"date":"all","status":"confirmed"})["candidates"]
                    assert any(r["id"]=="reaction" and r["topic"] is None for r in adopted)
                    page.locator('[data-form="scenes"]').fill("")
                    page.locator('[data-form="count"]').fill("1")
                    page.locator('[data-op="generate"]').click()
                    for _ in range(30):
                        result=api("state")
                        if len(result["jobs"])==1:break
                        time.sleep(.1)
                    assert len(result["jobs"])==1 and result["jobs"][0]["plan"]["topic"] is None
                    assert result["jobs"][0]["plan"]["title"]==items[1]["title"]
                    # A genuine older accepted topic, still reachable without opening a management page.
                    combo=next(r for r in snapshot["records"] if r["kind"]=="full")
                    legacy=api("candidate-action",{"id":"legacy","action":"confirm","confirmed":True,
                               "topic":{"name":"historical topic","binding":[combo["id"],combo["rev"]],"summary":"old summary"}})
                    tr=legacy["topic"]
                    api("save",dict(kind="draft",data=dict(name="old revision",topic=tr,summary="old draft")))
                    page.locator('nav [data-key="4"]').click()
                    page.reload()
                    page.locator('nav [data-key="4"]').click()
                    old_archive=page.locator('#legacyTopicArchive')
                    expect(old_archive).to_be_visible()
                    expect(old_archive.locator('article:visible')).to_have_count(0)
                    old_archive.locator('summary').click()
                    expect(old_archive.locator('article')).to_have_count(2)
                    page.set_viewport_size({"width":390,"height":844})
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    page.set_viewport_size({"width":1440,"height":950})
                    expect(old_archive.locator('[data-op="edit"],[data-op="archive"],[data-op="new"]')).to_have_count(0)
                    old_archive.locator(f'[data-op="enter"][data-key="{tr[0]}@{tr[1]}"]').click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator('[data-param="2151:1/value"]').check()
                    page.locator('[data-param="2151:2/value"]').fill("synthetic legacy test")
                    page.locator('[data-form="scenes"]').fill("")
                    page.locator('[data-form="count"]').fill("1")
                    page.locator('[data-op="generate"]').click()
                    for _ in range(30):
                        result=api("state")
                        if len(result["jobs"])==2:break
                        time.sleep(.1)
                    assert len(result["jobs"])==2
                    assert sum(job["plan"]["topic"]==tr for job in result["jobs"])==1
                    with studio.db() as conn:
                        for i,job in enumerate(result["jobs"]):
                            ident="fixture-"+str(i);path=works/(ident+".png")
                            Image.new("RGB",(80,60),"pink").save(path)
                            conn.execute("insert into art values(?,?,?,?,?,?,?,?)",
                                         (ident,job["id"],str(path),"保留",path.stat().st_size,
                                          studio.encode(dict(title=ident)),studio.digest(path),studio.now()))
                            conn.execute("update jobs set state=? where id=?",("完成",job["id"]))
                    page.reload()
                    page.locator('nav [data-key="4"]').click()
                    page.locator('#legacyTopicArchive summary').click()
                    page.locator(f'[data-op="history"][data-key="{tr[0]}@{tr[1]}"]').click()
                    expect(page.locator('#artGrid .art-card:visible')).to_have_count(1)
                    page.locator('[data-op="clearTopicHistory"]').click()
                    expect(page.locator('#artGrid .art-card:visible')).to_have_count(2)
                    # Manual proposal remains a direct creative entry.
                    page.locator('nav [data-key="4"]').click()
                    page.locator('[data-op="new"][data-key="proposal"]').click()
                    page.locator('[data-keyfield="name"]').fill("manual proposal")
                    page.locator('[data-keyfield="summary"]').fill("manual creative brief")
                    page.locator('#sheet [data-op="save"]').click()
                    page.locator('[data-op="proposalCreate"]').click()
                    expect(page.locator('#hue-dialog')).to_be_visible()
                    page.locator('#hue-dialog-confirm').click()
                    expect(page.locator('[data-form="title"]')).to_have_value("manual proposal")
                    assert len([r for r in api("state")["records"] if r["kind"]=="topic"])==1
                    assert api("candidate-import",bundle([old]))["replay"]
                    assert api("candidate-import",packet)["replay"]
                    assert not errors,errors
                    browser.close()
                    print("Chrome: V1 original clipboard, V2 four forms, real clipboard, UI import, direct adoption, retained parameters, historical works, manual proposal")
            finally:
                service.should_exit=True
                thread.join(10)
                assert not thread.is_alive()


if __name__=="__main__":test()
