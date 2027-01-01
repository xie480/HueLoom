"""Chrome +真实工作流编译 + 隔离数据库；不启动执行器或提交 GPU。"""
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
                    expect(page.locator('#snapshotQueueContent')).to_contain_text("还没有")
                    primary=page.locator('[data-lora-section="画风 LoRA"]')
                    auxiliary=page.locator('[data-lora-section="画风辅助 LoRA"]')
                    first=primary.locator('input[type=checkbox]').first
                    second=auxiliary.locator('input[type=checkbox]').first
                    first.set_checked(True);second.set_checked(True)
                    primary.locator('[data-op=offGroup]').click()
                    expect(first).not_to_be_checked()
                    expect(second).to_be_checked()
                    page.locator('[data-param="2151:1/value"]').set_checked(True)
                    page.locator('[data-param="2151:2/value"]').fill("first snapshot positive")
                    # 添加、删中间槽、空槽、粘贴过滤和即刻刷新持久化。
                    for _ in range(4):
                        page.locator('[data-op=addPositiveSlot]').click()
                    slots=page.locator('[data-positive-slot]')
                    expect(slots).to_have_count(4)
                    slots.nth(0).fill("ordered alpha, ")
                    slots.nth(1).fill("remove me")
                    slots.nth(2).fill(" ")
                    slots.nth(3).evaluate("""el => {
                        const clipboardData = new DataTransfer()
                        clipboardData.setData('text/plain', '@slot_trigger, ordered omega')
                        el.dispatchEvent(new ClipboardEvent('paste',{clipboardData,bubbles:true,cancelable:true}))
                    }""")
                    expect(slots.nth(3)).to_have_value("ordered omega")
                    page.locator('[data-op=removePositiveSlot]').nth(1).click()
                    expect(slots).to_have_count(3)
                    expect(slots.nth(2)).to_have_value("ordered omega")
                    page.reload()
                    expect(slots).to_have_count(3)
                    expect(slots.nth(0)).to_have_value("ordered alpha, ")
                    expect(slots.nth(2)).to_have_value("ordered omega")
                    expect(page.locator('[data-param="2151:2/value"]')).to_have_value("first snapshot positive")
                    page.locator('[data-param="2189/switch"]').set_checked(True)
                    page.locator('[data-overwrite-upscale]').set_checked(True)
                    page.locator('[data-form=title]').fill("first frozen")
                    page.locator('[data-form=count]').fill("2")
                    page.locator('[data-op=queueStage]').click()
                    expect(page.locator('#snapshotQueueContent .snapshot-row')).to_have_count(1)
                    expect(page.locator('[data-op=generate]')).to_have_text("生成队列 · 2 项")
                    assert api("state")["jobs"]==[]
                    first_queue=api("state")["generation_queue"][0]
                    assert "first snapshot positive, ordered alpha, ordered omega" in first_queue["prompts"][0]["positive"]
                    assert "remove me" not in first_queue["prompts"][0]["positive"]
                    slots.nth(0).fill("changed after snapshot")
                    assert api("state")["generation_queue"][0]==first_queue
                    assert first_queue["final_upscale"] is True and first_queue["overwrite_upscale"] is True
                    expect(page.locator('#snapshotQueueContent')).to_contain_text("放大覆盖原图")
                    page.locator('[data-param="2189/switch"]').set_checked(False)
                    auxiliary.locator('[data-op=offGroup]').click()
                    expect(second).not_to_be_checked()
                    # Different prompt / LoRA configuration and different workflow: staging does not mutate first snapshot.
                    page.locator('#workflow + .select-trigger').click()
                    page.locator('#workflow-menu [role=option]').nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    expect(slots).to_have_count(0)
                    page.locator('[data-param="537/value"]').fill("second snapshot positive")
                    page.locator('[data-op=addPositiveSlot]').click()
                    slots.nth(0).fill("krea slot")
                    page.locator('[data-form=title]').fill("second frozen")
                    page.locator('[data-form=count]').fill("1")
                    page.locator('[data-op=queueStage]').click()
                    expect(page.locator('#snapshotQueueContent .snapshot-row')).to_have_count(2)
                    assert api("state")["generation_queue"][0]==first_queue
                    page.reload()
                    expect(page.locator('#snapshotQueueContent .snapshot-row')).to_have_count(2)
                    expect(page.locator('[data-op=generate]')).to_have_text("生成队列 · 3 项")
                    expect(slots).to_have_count(1)
                    expect(slots.nth(0)).to_have_value("krea slot")
                    # 返回 Anima 恢复自己的槽位；再次切换仍恢复 Krea2。
                    page.locator('#workflow + .select-trigger').click()
                    page.locator('#workflow-menu [role=option]').nth(0).click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    expect(slots).to_have_count(3)
                    expect(slots.nth(0)).to_have_value("changed after snapshot")
                    page.locator('#workflow + .select-trigger').click()
                    page.locator('#workflow-menu [role=option]').nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    expect(slots.nth(0)).to_have_value("krea slot")
                    page.locator('[data-param="537/value"]').fill("unsaved current prompt")
                    page.evaluate("window.scrollTo(0, Math.min(1100,document.documentElement.scrollHeight-innerHeight))")
                    before=page.evaluate("scrollY")
                    assert before>100
                    page.locator('[data-op=generate]').click()
                    expect(page.locator('#snapshotQueueContent .snapshot-row')).to_have_count(0)
                    expect(page.locator('#workspaceProgress')).to_contain_text("排队 3")
                    assert abs(page.evaluate("scrollY")-before)<40
                    rows=api("state")["jobs"]
                    assert len(rows)==3
                    assert [x["plan"]["title"] for x in reversed(rows)]==["first frozen","first frozen","second frozen"]
                    assert all("unsaved current prompt" not in x["plan"]["summary"]["positive"] for x in rows)
                    assert all("first snapshot positive, ordered alpha, ordered omega" in x["plan"]["summary"]["positive"] for x in rows if x["workflow"]=="Anima")
                    assert all("second snapshot positive, krea slot" in x["plan"]["summary"]["positive"] for x in rows if x["workflow"]=="Krea2")
                    assert all("changed after snapshot" not in x["plan"]["summary"]["positive"] for x in rows)
                    # 读取已确认任务实际冻结的 API 图，排除仅预览拼接成功。
                    with studio.db() as conn:
                        stored=[json.loads(row[0]) for row in conn.execute("select plan from jobs")]
                    for plan in stored:
                        if plan["config"]["name"]=="Anima":
                            assert plan["graph"]["2151:2"]["inputs"]["value"]=="first snapshot positive, ordered alpha, ordered omega"
                            assert plan["config"]["values"]["2151:2/value"]=="first snapshot positive"
                            assert plan["config"]["positive_slots"]==["ordered alpha, "," ","ordered omega"]
                        else:
                            assert plan["graph"]["537"]["inputs"]["value"]==plan["summary"]["positive"]
                            assert "second snapshot positive, krea slot" in plan["graph"]["537"]["inputs"]["value"]
                            assert plan["config"]["values"]["537/value"]=="second snapshot positive"
                            assert plan["config"]["positive_slots"]==["krea slot"]
                    assert all(x["confirmed"] and x["state"]=="排队" for x in rows)
                    assert len({x["plan"]["batch"] for x in rows})==1
                    assert all(x["plan"]["summary"]["overwrite_upscale"] is True for x in rows if x["workflow"]=="Anima")
                    assert not any(x["plan"]["summary"].get("overwrite_upscale") for x in rows if x["workflow"]=="Krea2")
                    expect(page.locator('#stickyCancel button')).to_be_visible()
                    page.locator('#stickyCancel button').click()
                    expect(page.locator('#workspaceProgress')).to_contain_text("取消 3")
                    assert not errors,errors
                    browser.close()
                    print("batch queue: real Chrome, two models / frozen prompts / LoRA groups / refresh / FIFO launch / scroll / cancel")
            finally:
                service.should_exit=True
                thread.join(10)
                assert not thread.is_alive()


if __name__=="__main__":
    test()
