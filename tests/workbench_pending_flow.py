"""隔离 Chrome 回归。用合成 Krea2 配置延迟提交，无需工作流、服务或 GPU。"""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
ORIGIN = "http://127.0.0.1:19852/"


def check():
    """验证生成期间的互斥、输入保留和晚到响应，不向本机发出网络请求。"""
    requests = []
    state = dict(art=[], jobs=[], records=[], generation_queue=[])
    catalog = dict(
        name="Krea2", version="fixture", groups={}, presets=[], profile={}, cards=[],
        krea_layout=dict(added=[], removed=[], order=[]),
        values={"508/width": 832, "508/height": 1216, "537/value": "",
                "539/value": "", "18/text": "", "504/seed": 1, "19/seed": 1},
    )

    def respond(route):
        """按已知资源响应请求，保留生成请求供测试控制返回时机。"""
        path = route.request.url.removeprefix(ORIGIN)
        if path == "api/generate":
            requests.append(route)
        elif path in ("api/state", "api/progress"):
            route.fulfill(json=state)
        elif path == "api/catalog":
            route.fulfill(json=catalog)
        elif path == "api/comfy-status":
            route.fulfill(json=dict(state="offline", can_restart=False))
        elif path == "browser-presence.js":
            route.fulfill(body="", content_type="text/javascript")
        elif path in ("", "app.js", "style.css", "dialog.js", "favicon.svg"):
            route.fulfill(path=WEB / (path or "index.html"))
        else:
            route.abort()

    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", args=["--disable-gpu"])
        page = browser.new_page(reduced_motion="reduce")
        page.route("**/*", respond)
        page.goto(ORIGIN)
        generate = page.locator('[data-op="generate"]')
        stage = page.locator('[data-op="queueStage"]')
        prompt = page.locator('[data-param="537/value"]')
        generate.click()
        expect(stage).to_be_disabled()
        expect(generate).to_have_attribute("aria-busy", "true")
        prompt.fill("late edit")
        requests.pop().fulfill(json=[dict(id="first")])
        expect(stage).to_be_enabled()
        expect(prompt).to_be_focused()
        expect(prompt).to_have_value("late edit")

        generate.click()
        page.locator('[data-op="new"][data-key="full"]').click()
        name = page.locator('[data-keyfield="name"]')
        name.fill("未完成的组合")
        requests.pop().fulfill(json=[dict(id="second")])
        expect(generate).to_be_enabled()
        expect(name).to_be_visible()
        expect(name).to_have_value("未完成的组合")
        page.keyboard.press("Escape")

        generate.click()
        page.locator('nav [data-key="2"]').click()
        requests.pop().fulfill(status=400, json={"error": "合成失败"})
        expect(page.locator("#toast")).to_have_text("合成失败")
        expect(page.locator("main h1")).to_have_text("作品图库")
        browser.close()


if __name__ == "__main__":
    check()
