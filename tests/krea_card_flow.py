"""Real Chrome, real Krea2 source and model inventory, isolated writes; no GPU jobs."""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

import requests
import uvicorn
from PIL import Image
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
import studio
import workflow
import delivery


def check():
    original = workflow.HOME
    source = workflow.source("Krea2")
    digest = workflow.digest(source)
    inventory = requests.get("http://127.0.0.1:8188/models/loras", timeout=10)
    inventory.raise_for_status()
    models = inventory.json()
    assert models
    with tempfile.TemporaryDirectory(dir=r"D:\\Codex\\HueLoom\\temp") as folder:
        path = Path(folder)
        (path/"input").mkdir()
        (path/"mapping.json").write_bytes((original/"mapping.json").read_bytes())
        workflow.HOME = server.ROOT = studio.HOME = delivery.HOME = path
        studio.DATABASE = path/"studio.sqlite"
        studio.WORKS = delivery.WORKS = path/"works"
        studio.init(import_combos=False)
        server.HOST = "127.0.0.1:18179"
        service = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=18179, log_level="error"))
        thread = threading.Thread(target=service.run, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if service.started:
                    break
                time.sleep(.1)
            assert service.started
            a = path/"a.png"
            b = path/"b.png"
            Image.new("RGB", (32,24), "blue").save(a)
            Image.new("RGB", (24,32), "green").save(b)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
                page = browser.new_page(viewport={"width":1450,"height":900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto("http://"+server.HOST, wait_until="networkidle")
                page.locator("#workflow + .select-trigger").click()
                page.locator("#workflow-menu [role=option]").nth(1).click()
                expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                initial = page.locator("[data-card-id]").count()
                # Simulate a pre-upgrade browser draft (missing trigger metadata).
                raw_prompt = page.locator('[data-param="537/value"]')
                raw_prompt.fill("old draft kept")
                page.evaluate("""() => {
                  const key='hueloom-workbench-drafts-v1', drafts=JSON.parse(localStorage.getItem(key))
                  const values=drafts.Krea2.config.values
                  for(const k of Object.keys(values))if(k.endsWith('/trigger_words'))delete values[k]
                  localStorage.setItem(key,JSON.stringify(drafts))
                }""")
                page.reload(wait_until="networkidle")
                expect(raw_prompt).to_have_value("old draft kept,")
                for stage in ("首采 LoRA", "二采 LoRA"):
                    group = page.locator('[data-lora-section="'+stage+'"]')
                    n = group.locator("[data-card-id]").count()
                    group.locator('[data-op="addAnimaCard"]').click()
                    expect(page.locator("#animaModelStatus")).to_contain_text("已从 ComfyUI 刷新")
                    page.locator("#animaModel").select_option(index=0)
                    page.locator('[data-op="confirmAddAnimaCard"]').click()
                    expect(group.locator("[data-card-id]")).to_have_count(n+1)
                layout = json.loads((path/"krea-card-layout.json").read_text(encoding="utf8"))["layout"]
                assert len(layout["added"]) == 2
                ids = [x["id"] for x in layout["added"]]
                for ident in ids:
                    card = page.locator('[data-card-id="'+ident+'"]')
                    expect(card.locator('[data-param="'+ident+'/on"]')).not_to_be_checked()
                    card.locator('[data-param="'+ident+'/on"]').check()
                    card.locator("details summary").click()
                    card.locator('[data-param="'+ident+'/trigger_words"]').fill("@test"+str(ids.index(ident)))
                    card.locator('[data-anima-ref-upload]').set_input_files([str(a),str(b)])
                    expect(card.locator(".managed-reference")).to_have_count(2)
                snapshot = page.evaluate("JSON.parse(localStorage.getItem('hueloom-workbench-drafts-v1')).Krea2.config")
                plan = workflow.compile_plan(snapshot,"browser-test")
                for ident in ids:
                    node, port = ident.split("/")
                    assert plan["graph"][node]["inputs"][port]["on"] is True
                    assert ident in [c["id"] for c in plan["summary"]["loras"]]
                assert "@test0" in plan["graph"]["537"]["inputs"]["value"]
                assert "@test1" not in plan["graph"]["537"]["inputs"]["value"]
                assert "@test1" in plan["graph"]["18"]["inputs"]["text"]
                assert "@test0" not in plan["graph"]["18"]["inputs"]["text"]
                assert snapshot["values"]["537/value"]=="old draft kept,"
                page.reload(wait_until="networkidle")
                expect(page.locator('[data-workflow="Krea2"]')).to_be_visible()
                expect(page.locator("[data-card-id]")).to_have_count(initial+2)
                for ident in ids:
                    card = page.locator('[data-card-id="'+ident+'"]')
                    expect(card.locator(".managed-reference")).to_have_count(2)
                    expect(card.locator('[data-param="'+ident+'/on"]')).to_be_checked()
                    expect(card.locator('[data-param="'+ident+'/trigger_words"]')).to_have_value("@test"+str(ids.index(ident))+",")
                # Save and reload both full and LoRA-only combinations, not just a browser draft.
                for kind in ("full","lora"):
                    page.locator('[data-op="new"][data-key="'+kind+'"]').first.click()
                    page.fill('[data-keyfield="name"]',"krea-trigger-"+kind)
                    page.click('[data-op="save"]')
                    page.wait_for_selector("#modal",state="hidden")
                for kind in ("full","lora"):
                    card=page.locator('[data-card-id="'+ids[0]+'"]')
                    card.locator("details summary").click()
                    field=card.locator('[data-param="'+ids[0]+'/trigger_words"]')
                    field.fill("temporary edited")
                    page.click('[data-op="pickCombo"]')
                    page.locator(".combo-picker article").filter(has_text="krea-trigger-"+kind).locator('[data-op="pickApply"]').click()
                    page.wait_for_selector("#modal",state="hidden")
                    expect(field).to_have_value("@test0,")
                page.set_viewport_size({"width":390,"height":780})
                for ident in ids:
                    card = page.locator('[data-card-id="'+ident+'"]')
                    card.locator('[data-op="deleteAnimaCard"]').click()
                    page.get_by_role("button",name="移除节点",exact=True).click()
                    expect(card).to_have_count(0)
                expect(page.locator("[data-card-id]")).to_have_count(initial)
                page.locator("#workflow + .select-trigger").click()
                page.locator("#workflow-menu [role=option]").first.click()
                expect(page.locator('[data-workflow="Anima"]')).to_be_visible()
                assert not (path/"anima-card-layout.json").exists()
                assert not errors, errors
                browser.close()
            assert workflow.digest(source) == digest
            print("Krea2 real Chrome: both stages add, enable, reference upload, compile, reload, mobile delete, Anima unchanged PASS")
        finally:
            service.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    check()
