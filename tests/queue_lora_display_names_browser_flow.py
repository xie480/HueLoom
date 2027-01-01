"""Real Chrome frozen LoRA display names and exact-path legacy resolution."""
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
                    catalog=api("catalog",{"name":"Anima"})
                    ids=[c["id"] for c in catalog["cards"] if not c["refine"]][:3]
                    first,second,third=ids
                    paths=["anima/alpha/same.safetensors","anima/beta/same.safetensors","anima/gamma/same.safetensors"]
                    aliases={"Anima:"+first:"旧甲","Anima:"+second:"旧乙","Anima:"+third:"未启用同名"}
                    setting=api("save",{"kind":"setting","data":{"name":"LoRA 节点命名","aliases":aliases}})
                    page.reload()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator('[data-op=off]').click()
                    def set_file(ident,path,suffix="/lora_name"):
                        card=page.locator('[data-card-id="'+ident+'"]')
                        card.locator("details summary").click()
                        card.locator('[data-param="'+ident+suffix+'"]').fill(path)
                        card.locator('.card-title b').click()
                    for ident,path in zip(ids,paths):
                        set_file(ident,path)
                    for checkbox in page.locator('[data-card-id] input[type=checkbox]').all(): checkbox.uncheck()
                    for ident in ids[:2]:
                        page.locator('[data-param="'+ident+'/enabled"]').check()
                    dock=page.locator(".generation-dock")
                    dock.locator('[data-op=queueStageOne]').click()
                    expect(dock.locator("#dockQueueButton")).to_have_text("待生成快照 · 1 组 / 1 项")
                    new=api("state")["generation_queue"][0]
                    assert [m["display_name"] for m in new["loras"]]==["旧甲","旧乙"],new["loras"]
                    dock.locator('[data-op=queueStageOne]').click()
                    expect(dock.locator("#dockQueueButton")).to_have_text("待生成快照 · 2 组 / 2 项")
                    legacy=api("state")["generation_queue"][1]
                    with studio.db() as c:
                        row=c.execute("select plans,preview from generation_snapshots where id=?",(legacy["id"],)).fetchone()
                        plans=json.loads(row["plans"]);preview=json.loads(row["preview"])
                        for item in plans:
                            item.pop("lora_display_names",None)
                            # Simulate the legacy row with exact path but no node ID.
                            item["plan"]["summary"]["loras"][1].pop("id",None)
                        for member in preview["loras"]:member.pop("display_name",None)
                        preview["loras"][1].pop("id",None)
                        c.execute("update generation_snapshots set plans=?,preview=? where id=?",(studio.encode(plans),studio.encode(preview),legacy["id"]))
                    def snapshot_rows():
                        with studio.db() as c:
                            return [tuple(row) for row in c.execute("select id,plans,preview from generation_snapshots order by rowid")]
                    original=snapshot_rows()
                    new_aliases=dict(aliases,**{"Anima:"+first:"新甲","Anima:"+second:"新乙"})
                    api("save",{"kind":"setting","key":setting[0],"rev":setting[1],"data":{"name":"LoRA 节点命名","aliases":new_aliases}})
                    page.reload();expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    dock.locator("#dockQueueButton").click()
                    rows=page.locator("#snapshotQueueContent .snapshot-row")
                    expect(rows).to_have_count(2)
                    rows.nth(0).locator("summary").click()
                    rows.nth(1).locator("summary").click()
                    expect(rows.nth(0)).to_contain_text("旧甲 · ")
                    expect(rows.nth(0)).to_contain_text("旧乙 · ")
                    expect(rows.nth(1)).to_contain_text("新甲 · ")
                    expect(rows.nth(1)).to_contain_text("新乙 · ")
                    page.locator('[data-op=queueDetail][data-key="'+legacy["id"]+'"]').click()
                    page.locator("#sheet details summary").first.click()
                    expect(page.locator("#sheet")).to_contain_text("新乙 · ")
                    page.locator('[data-op=queueBack]').click()
                    page.locator('#modal [data-op=close]').click()
                    # A reused card alias with a different actual model cannot label the old path.
                    set_file(first,"anima/replaced/same.safetensors")
                    dock.locator("#dockQueueButton").click()
                    rows.nth(0).locator("summary").click()
                    rows.nth(1).locator("summary").click()
                    expect(rows.nth(0)).to_contain_text("旧甲 · ")
                    expect(rows.nth(1)).to_contain_text(paths[0]+" · ")
                    expect(rows.nth(1)).not_to_contain_text("新甲")
                    expect(rows.nth(1)).not_to_contain_text("未启用同名")
                    expect(rows.nth(1)).to_contain_text("新乙 · ")
                    page.screenshot(path=str(test_root/"queue-lora-display-names.png"),animations="disabled")
                    page.locator('[data-op=queueDetail][data-key="'+new["id"]+'"]').click()
                    page.locator("#sheet details summary").first.click()
                    expect(page.locator("#sheet")).to_contain_text("旧甲 · ")
                    expect(page.locator("#sheet")).to_contain_text("旧乙 · ")
                    # Reading and renaming does not mutate a frozen plan, weight, trigger or preview.
                    assert snapshot_rows()==original
                    page.locator('#modal [data-op=close]').click()
                    krea=api("catalog",{"name":"Krea2"})
                    kid=krea["cards"][0]["id"]
                    new_aliases["Krea2:"+kid]="独立 Krea 展示名"
                    api("save",{"kind":"setting","key":setting[0],"rev":setting[1]+1,"data":{"name":"LoRA 节点命名","aliases":new_aliases}})
                    page.reload();expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(1).click()
                    expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                    set_file(kid,paths[1],"/lora")
                    for checkbox in page.locator('[data-card-id] input[type=checkbox]').all(): checkbox.uncheck()
                    page.locator('[data-param="'+kid+'/on"]').check()
                    dock.locator('[data-op=queueStageOne]').click()
                    expect(dock.locator("#dockQueueButton")).to_have_text("待生成快照 · 3 组 / 3 项")
                    kentry=api("state")["generation_queue"][2]
                    with studio.db() as c:
                        row=c.execute("select plans,preview from generation_snapshots where id=?",(kentry["id"],)).fetchone()
                        plans=json.loads(row["plans"]);preview=json.loads(row["preview"])
                        for item in plans:item.pop("lora_display_names",None)
                        for member in preview["loras"]:member.pop("display_name",None)
                        c.execute("update generation_snapshots set plans=?,preview=? where id=?",(studio.encode(plans),studio.encode(preview),kentry["id"]))
                    original=snapshot_rows()
                    page.locator("#workflow + .select-trigger").click()
                    page.locator("#workflow-menu [role=option]").nth(0).click()
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.reload();expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    dock.locator("#dockQueueButton").click()
                    rows.nth(2).locator("summary").click()
                    expect(rows.nth(2)).to_contain_text("独立 Krea 展示名 · ")
                    expect(rows.nth(2)).not_to_contain_text("新乙 · ")
                    page.locator('[data-op=queueDetail][data-key="'+kentry["id"]+'"]').click()
                    page.locator("#sheet details summary").first.click()
                    expect(page.locator("#sheet")).to_contain_text("独立 Krea 展示名 · ")
                    assert snapshot_rows()==original
                    assert not errors,errors
                    print("queue names: newly frozen names, changed aliases, legacy exact path without id, reused node and basename collision fallback, both list/detail, inactive Krea exact-path lookup, frozen plans byte-identical")
                    browser.close()
            finally:
                service.should_exit=True
                thread.join(10)
                assert not thread.is_alive()


if __name__=="__main__":test()
