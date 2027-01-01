"""真实 Chrome + 回环 API：查看、追加、单删、清空待生成请求。"""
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
from playwright.sync_api import expect, sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import server
import studio


def test():
    """只运行独立 HTTP 服务和合成数据，绝不启动执行器。"""
    test_root=Path(os.environ["HUE_TEST_ROOT"]).resolve()
    with tempfile.TemporaryDirectory(dir=test_root) as folder,socket.socket() as sock:
        root=Path(folder)
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        address=f"http://127.0.0.1:{port}"
        with (patch.object(studio,"HOME",root),
              patch.object(studio,"DATABASE",root/"studio.sqlite"),
              patch.object(studio,"WORKS",root/"works"),
              patch.object(server,"HOST",f"127.0.0.1:{port}"),
              patch.object(server,"comfy_health",return_value={"state":"offline","can_restart":False}),
              patch.object(server,"get",side_effect=AssertionError("不允许访问真实 ComfyUI"))):
            studio.init(import_combos=False)
            def api(op,data=None):
                response=requests.post(address+"/api/"+op,json=data or {},
                                       headers={"X-HueLoom":"local"},timeout=10)
                response.raise_for_status()
                return response.json()
            service=uvicorn.Server(uvicorn.Config(server.app,host="127.0.0.1",port=port,
                                                   log_level="error",lifespan="off"))
            thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if service.started:break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    context=browser.new_context(viewport={"width":1440,"height":950})
                    page=context.new_page()
                    page.set_default_timeout(15000)
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(address+"/") else route.abort())
                    page.goto(address)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator('[data-param="2151:1/value"]').check()
                    prompt=page.locator('[data-param="2151:2/value"]')
                    prompt.fill("current single prompt")
                    count=page.locator('[data-form="count"]')
                    scenes=page.locator('[data-form="scenes"]')
                    count.fill("2")
                    scenes.fill("first scene\nsecond scene")
                    page.locator('[data-op="queueStage"]').click()
                    expect(page.locator("#snapshotQueueContent")).to_contain_text("4 项")
                    saved_scenes=scenes.input_value()
                    a=api("state")["generation_queue"][0]["id"]
                    original=api("queue-detail",dict(id=a))["requests"]
                    page.locator(f'[data-op="queueDetail"][data-key="{a}"]').click()
                    expect(page.locator("#sheet [data-op=queueRemoveRequest]")).to_have_count(4)
                    expect(page.locator("#sheet")).to_contain_text("已冻结")
                    expect(page.locator("#sheet")).to_contain_text("模型：")
                    expect(page.locator("#sheet")).to_contain_text("种子 · 随机")
                    page.locator("#sheet details summary").first.click()
                    expect(page.locator("#sheet")).to_contain_text("first scene")
                    page.screenshot(path=str(test_root/"queue-request-details.png"))
                    page.locator("#sheet [data-op=queueRemoveRequest]").nth(1).click()
                    page.locator("#hue-dialog-cancel").click()
                    expect(page.locator("#sheet [data-op=queueRemoveRequest]")).to_have_count(4)
                    page.locator("#sheet [data-op=queueRemoveRequest]").nth(1).click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#sheet [data-op=queueRemoveRequest]")).to_have_count(3)
                    survivor=api("queue-detail",dict(id=a))["requests"]
                    assert [r["id"] for r in survivor]==[original[i]["id"] for i in (0,2,3)]
                    assert all(r["seeds"]==original[i]["seeds"] for r,i in zip(survivor,(0,2,3)))
                    page.locator('#modal [data-op="close"]').click()
                    expect(page.locator("#modal")).not_to_be_visible()
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(page.locator("#snapshotQueueContent")).to_contain_text("2 组 · 4 项")
                    expect(count).to_have_value("2")
                    expect(scenes).to_have_value(saved_scenes)
                    b=api("state")["generation_queue"][1]["id"]
                    single=api("queue-detail",dict(id=b))["requests"]
                    assert len(single)==1 and "current single prompt" in single[0]["prompts"]["positive"]
                    page.locator(f'[data-op="queueDetail"][data-key="{b}"]').click()
                    expect(page.locator("#sheet [data-op=queueRemoveRequest]")).to_have_count(1)
                    page.locator("#sheet [data-op=queueRemoveRequest]").click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#modal")).not_to_be_visible()
                    expect(page.locator("#snapshotQueueContent .snapshot-row")).to_have_count(1)
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(page.locator("#snapshotQueueContent .snapshot-row")).to_have_count(2)
                    b=api("state")["generation_queue"][1]["id"]
                    tail=api("queue-detail",dict(id=b))["requests"][0]["id"]
                    page.screenshot(path=str(test_root/"queue-request-overview.png"))
                    page.locator('[data-op="generate"]').click()
                    expect(page.locator("#snapshotQueueContent .snapshot-row")).to_have_count(0)
                    with studio.db() as c:
                        before=[tuple(row) for row in c.execute("select * from jobs order by rowid")]
                    assert [r[0] for r in before]==[r["id"] for r in survivor]+[tail]
                    page.locator('[data-op="queueStage"]').click()
                    expect(page.locator("#snapshotQueueContent")).to_contain_text("4 项")
                    page.locator('[data-op="queueStageOne"]').click()
                    expect(page.locator("#snapshotQueueContent")).to_contain_text("2 组 · 5 项")
                    page.locator('[data-op="queueClear"]').click()
                    page.locator("#hue-dialog-cancel").click()
                    expect(page.locator("#snapshotQueueContent")).to_contain_text("2 组 · 5 项")
                    page.locator('[data-op="queueClear"]').click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#snapshotQueueContent .snapshot-row")).to_have_count(0)
                    with studio.db() as c:
                        assert [tuple(row) for row in c.execute("select * from jobs order by rowid")]==before
                    page.reload()
                    expect(page.locator("#snapshotQueueContent")).to_contain_text("还没有")
                    assert not errors,errors
                    browser.close()
                    print("Chrome: request detail, append one, cancel/remove middle and last, FIFO launch, cancel/clear pending, existing jobs intact")
            finally:
                service.should_exit=True
                thread.join(10)
                assert not thread.is_alive()


if __name__=="__main__":test()
