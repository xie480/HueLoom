"""Chrome + 回环 API 验证两类组合的保存、分类、筛选、完整组合末尾删除。"""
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
import studio


def test():
    test_root=Path(os.environ["HUE_TEST_ROOT"]).resolve()
    with tempfile.TemporaryDirectory(dir=test_root) as folder, socket.socket() as sock:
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
                fixtures=[]
                for i,name in enumerate(("Anima","Krea2","Anima"),1):
                    cfg=api("catalog",dict(name=name))
                    for key in ("groups","cards","presets","profile"):cfg.pop(key,None)
                    fixtures.append(api("save",dict(kind="full",data=dict(name=f"原完整组合{i}",config=cfg)))[0])
                with sync_playwright() as engine:
                    browser=engine.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
                    ctx=browser.new_context(viewport={"width":1440,"height":900})
                    page=ctx.new_page()
                    page.set_default_timeout(15000)
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(address+"/") else r.abort())
                    page.goto(address)
                    expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                    page.locator('nav [data-key="3"]').click()
                    expect(page.locator('[data-op="deleteFullCombo"]')).to_have_count(3)
                    page.locator('[data-op="manageComboCategories"]').click()
                    # The natural click-first flow must open a focused naming field, not an alert.
                    page.locator('[data-op="addComboCategory"]').click()
                    expect(page.locator("#hue-dialog-input")).to_be_visible()
                    expect(page.locator("#hue-dialog-input")).to_be_focused()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#hue-dialog-input-error")).to_have_text("请输入 1 至 60 字的分类名称")
                    expect(page.locator("#hue-dialog-input")).to_be_focused()
                    page.locator("#hue-dialog-input").fill("   ")
                    page.keyboard.press("Enter")
                    expect(page.locator("#hue-dialog-input-error")).to_be_visible()
                    expect(page.locator("#hue-dialog-input")).to_have_value("   ")
                    page.screenshot(path=str(test_root/"combo-category-name-validation.png"), animations="disabled")
                    page.locator("#hue-dialog-input").fill("取消新增")
                    page.keyboard.press("Escape")
                    expect(page.locator("#hue-dialog")).not_to_be_visible()
                    assert api("state")["combo_categories"] == []
                    for name in ("角色","背景"):
                        page.locator('[data-op="addComboCategory"]').click()
                        expect(page.locator("#hue-dialog-input")).to_have_value("")
                        page.locator("#hue-dialog-input").fill(name)
                        page.screenshot(path=str(test_root/"combo-category-name-input.png"), animations="disabled")
                        if name == "角色":
                            page.keyboard.press("Enter")
                        else:
                            page.locator("#hue-dialog-confirm").click()
                        expect(page.locator("#hue-dialog")).not_to_be_visible()
                        expect(page.locator("#sheet")).to_contain_text(name)
                    page.locator('[data-op="addComboCategory"]').click()
                    page.locator("#hue-dialog-input").fill("角色")
                    page.keyboard.press("Enter")
                    expect(page.locator("#hue-dialog-input-error")).to_have_text("分类名称已存在")
                    expect(page.locator("#hue-dialog-input")).to_have_value("角色")
                    page.locator("#hue-dialog-cancel").click()
                    cats={x["name"]:x["id"] for x in api("state")["combo_categories"]}
                    a,b=cats["角色"],cats["背景"]
                    page.locator(f'[data-op="renameComboCategory"][data-key="{b}"]').click()
                    expect(page.locator("#hue-dialog-input")).to_be_visible()
                    expect(page.locator("#hue-dialog-input")).to_have_value("背景")
                    page.locator("#hue-dialog-input").fill("")
                    page.keyboard.press("Enter")
                    expect(page.locator("#hue-dialog-input-error")).to_be_visible()
                    page.locator("#hue-dialog-input").fill("取消重命名")
                    page.locator("#hue-dialog-cancel").click()
                    assert next(x for x in api("state")["combo_categories"] if x["id"]==b)["name"]=="背景"
                    page.locator(f'[data-op="renameComboCategory"][data-key="{b}"]').click()
                    page.locator("#hue-dialog-input").fill("角色")
                    page.keyboard.press("Enter")
                    expect(page.locator("#hue-dialog-input-error")).to_have_text("分类名称已存在")
                    expect(page.locator("#hue-dialog-input")).to_have_value("角色")
                    page.locator("#hue-dialog-input").fill("场景")
                    page.keyboard.press("Enter")
                    expect(page.locator("#hue-dialog")).not_to_be_visible()
                    expect(page.locator("#sheet")).to_contain_text("场景")
                    page.keyboard.press("Escape")

                    def choose(ident,label):
                        page.locator("#"+ident+" + .select-trigger").click()
                        page.locator("#"+ident+"-menu").get_by_role("option",name=label,exact=True).click()

                    page.locator('[data-op="new"][data-key="full"]').click()
                    page.locator('[data-keyfield="name"]').fill("分类完整组合")
                    choose("saveComboCategory","角色")
                    page.locator('[data-op="save"]').click()
                    expect(page.locator("#toast")).to_have_text("已保存 · 分类完整组合")
                    records=api("state")["records"]
                    full=next(x["id"] for x in records if x["data"]["name"]=="分类完整组合")
                    assert next(x for x in records if x["id"]==full)["category_id"]==a
                    page.locator('nav [data-key="0"]').click()
                    checkbox=page.locator('.lora-groups [data-card-id] input[type="checkbox"]').first
                    checkbox.check()
                    page.locator('nav [data-key="3"]').click()
                    page.locator('[data-op="new"][data-key="lora"]').click()
                    page.locator('[data-keyfield="name"]').fill("分类LoRA")
                    choose("saveComboCategory","角色")
                    page.locator('[data-op="save"]').click()
                    expect(page.locator("#toast")).to_have_text("已保存 · 分类LoRA")
                    lora=next(x["id"] for x in api("state")["records"] if x["data"]["name"]=="分类LoRA")
                    choose("comboCategoryFilter","角色")
                    expect(page.locator('main article[data-combo-category]:visible')).to_have_count(2)
                    page.screenshot(path=str(test_root/"combo-categories-filter.png"))
                    page.locator(f'[data-op="moveComboCategory"][data-key="{full}@1"]').click()
                    choose("moveComboCategorySelect","场景")
                    page.locator('[data-op="confirmMoveComboCategory"]').click()
                    expect(page.locator("#toast")).to_have_text("已更新分类")
                    expect(page.locator('main article[data-combo-category]:visible')).to_have_count(1)
                    page.locator('[data-op="manageComboCategories"]').click()
                    page.locator(f'[data-op="deleteComboCategory"][data-key="{a}"]').click()
                    page.locator("#hue-dialog-cancel").click()
                    expect(page.locator(f'[data-op="deleteComboCategory"][data-key="{a}"]')).to_be_visible()
                    page.locator(f'[data-op="deleteComboCategory"][data-key="{a}"]').click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator(f'[data-op="deleteComboCategory"][data-key="{a}"]')).to_have_count(0)
                    page.keyboard.press("Escape")
                    assert next(x for x in api("state")["records"] if x["id"]==lora)["category_id"]==""
                    page.reload()
                    page.locator('nav [data-key="3"]').click()
                    expect(page.locator('[data-op="deleteFullCombo"]')).to_have_count(4)
                    for key in [full,*fixtures]:
                        page.locator(f'[data-op="deleteFullCombo"][data-key="{key}@1"]').click()
                        page.locator("#hue-dialog-confirm").click()
                        expect(page.locator("#toast")).to_have_text("已删除完整组合")
                        expect(page.locator(f'[data-op="deleteFullCombo"][data-key="{key}@1"]')).to_have_count(0)
                    expect(page.locator('[data-op="deleteFullCombo"]')).to_have_count(0)
                    page.locator(f'[data-op="deleteLoraCombo"][data-key="{lora}@1"]').click()
                    page.locator("#hue-dialog-confirm").click()
                    expect(page.locator("#toast")).to_have_text("已删除 LoRA 组合")
                    page.reload()
                    page.locator('nav [data-key="3"]').click()
                    assert not api("state")["records"]
                    assert not errors,errors
                    browser.close()
                    print("Chrome: category create/rename/select/save/filter/move/delete, last full and LoRA; no resurrection")
            finally:
                service.should_exit=True
                thread.join(10)
                assert not thread.is_alive()


if __name__=="__main__":test()
