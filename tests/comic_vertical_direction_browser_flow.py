"""Real-Chrome regression for vertical column order, stored layers and PNG output."""
import math
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from PIL import Image, ImageChops
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import delivery
import server
import studio


TEXT = "甲乙\n丙丁"
GLYPHS = list(TEXT.replace("\n", ""))


def test():
    root = Path(os.environ["HUE_TEST_ROOT"]).resolve()
    with tempfile.TemporaryDirectory(dir=root) as tmp, socket.socket() as sock:
        work = Path(tmp)
        original = work / "source.png"
        Image.new("RGB", (900, 1200), "#cedada").save(original)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        with (
            patch.multiple(studio, HOME=work, WORKS=work, DATABASE=work / "db"),
            patch.object(delivery, "WORKS", work),
            patch.object(server, "WORKS", work),
            patch.object(server, "HOST", f"127.0.0.1:{port}"),
            patch.object(server, "get", side_effect=AssertionError("No real ComfyUI")),
        ):
            studio.init(import_combos=False)
            service = uvicorn.Server(uvicorn.Config(
                server.app, host="127.0.0.1", port=port, log_level="error", lifespan="off"
            ))
            thread = threading.Thread(target=service.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if service.started:
                        break
                    time.sleep(.1)
                assert service.started
                with sync_playwright() as engine:
                    browser = engine.chromium.launch(channel="chrome", headless=True, args=["--disable-gpu"])
                    context = browser.new_context(viewport={"width": 1440, "height": 940}, accept_downloads=True)
                    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(address + "/") else route.abort())
                    page = context.new_page()
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    # Observe the actual painter without replacing it; retain actual PNG generation.
                    page.add_init_script("""(() => {
                        const original = CanvasRenderingContext2D.prototype.fillText;
                        window.glyphs = [];
                        CanvasRenderingContext2D.prototype.fillText = function(ch, x, y, ...args) {
                            const surface = this.canvas.id === 'view' ? 'view' :
                                this.canvas.width === 900 && this.canvas.height === 1200 ? 'png' : '';
                            if (surface && '甲乙丙丁'.includes(ch) && ch.length === 1) {
                                const p = this.getTransform().transformPoint({x, y});
                                window.glyphs.push({surface, ch, x:p.x, y:p.y});
                            }
                            return original.call(this, ch, x, y, ...args);
                        };
                    })()""")
                    page.goto(address + "/comic.html")
                    page.locator("#files").set_input_files(original)
                    expect(page.locator("#dimensions")).to_have_text("900 × 1200")

                    def order(button):
                        return page.get_by_role("button", name=button, exact=True)

                    def choose(button):
                        order(button).click()
                        expect(order(button)).to_have_attribute("aria-pressed", "true")
                        expect(page.locator("#saved")).to_have_attribute("data-state", "saved")

                    def numeric(label, value):
                        field = page.get_by_label(label, exact=True)
                        if not field.is_visible():
                            page.get_by_text("位置、尺寸与旋转", exact=True).click()
                        field.fill(str(value))
                        field.press("Tab")

                    def download(name):
                        with page.expect_download() as result:
                            page.locator("#export").click()
                            page.get_by_text("下载 PNG", exact=True).click()
                        path = work / (name + ".png")
                        result.value.save_as(path)
                        expect(page.locator("#export")).to_be_enabled()
                        with Image.open(path) as image:
                            assert image.size == (900, 1200)
                            return image.convert("RGB")

                    def points(surface):
                        rows = page.evaluate("(surface) => window.glyphs.filter(x=>x.surface===surface).slice(-4)", surface)
                        assert [v["ch"] for v in rows] == GLYPHS, rows
                        return [(v["x"], v["y"]) for v in rows]

                    def check_reading_order(rows, direction, deg):
                        t = math.radians(deg)
                        ax, ay = rows[0]
                        coords = [(math.cos(t)*(x-ax)+math.sin(t)*(y-ay),
                                   -math.sin(t)*(x-ax)+math.cos(t)*(y-ay)) for x, y in rows]
                        # Top-to-bottom remains the same inside a column after rotating the layer.
                        assert abs(coords[1][0]) < .01 and coords[1][1] > 1, coords
                        assert abs(coords[3][0]-coords[2][0]) < .01 and coords[3][1]-coords[2][1] > 1, coords
                        assert coords[2][0] * (1 if direction == "ltr" else -1) > 1, coords
                        assert abs(coords[2][1]) < .01, coords

                    def capture(name, direction, deg=0):
                        view = points("view")
                        check_reading_order(view, direction, deg)
                        image = download(name)
                        out = points("png")
                        check_reading_order(out, direction, deg)
                        ratio = math.dist(view[0], view[1]) / math.dist(out[0], out[1])
                        assert ratio > 0
                        # All glyph centers agree between real live canvas and full-size export.
                        for (vx, vy), (ox, oy) in zip(view, out):
                            assert abs((vx-view[0][0]) - (ox-out[0][0])*ratio) < .01
                            assert abs((vy-view[0][1]) - (oy-out[0][1])*ratio) < .01
                            # Real raster data, not just a painter call: each glyph has dark ink.
                            region = image.crop((int(ox)-17, int(oy)-17, int(ox)+18, int(oy)+18))
                            assert any(max(pixel) < 100 or (pixel[0] > 100 and max(pixel[1:]) < 100) for pixel in region.getdata())
                        return image

                    def same(a, b):
                        assert ImageChops.difference(a, b).getbbox() is None

                    page.locator("#search").fill("手绘无尾")
                    expect(page.locator(".tile")).to_have_count(1)
                    page.locator(".tile button").first.click()
                    page.get_by_label("台词").fill(TEXT)
                    numeric("宽", 350)
                    numeric("高", 440)
                    numeric("X", 450)
                    numeric("Y", 600)
                    numeric("字号", 62)
                    expect(order("从右往左")).to_have_attribute("aria-pressed", "true")
                    rtl = capture("rtl", "rtl")
                    choose("从左往右")
                    ltr = capture("ltr", "ltr")
                    assert ImageChops.difference(rtl, ltr).getbbox() is not None
                    page.locator("#undo").click()
                    expect(order("从右往左")).to_have_attribute("aria-pressed", "true")
                    same(rtl, capture("undo", "rtl"))
                    page.locator("#redo").click()
                    expect(order("从左往右")).to_have_attribute("aria-pressed", "true")
                    same(ltr, capture("redo", "ltr"))

                    numeric("旋转 °", 32)
                    rotated = capture("rotated", "ltr", 32)
                    # Persist both the new direction and existing transform across a real reload.
                    page.reload()
                    expect(page.locator(".layer")).to_have_count(1)
                    page.locator(".layer button").first.click()
                    expect(order("从左往右")).to_have_attribute("aria-pressed", "true")
                    same(rotated, capture("rotated-reopened", "ltr", 32))

                    order("竖排").click()
                    expect(order("从右往左")).to_have_count(0)
                    expect(order("从左往右")).to_have_count(0)
                    horizontal = download("horizontal-with-ltr")
                    order("横排").click()
                    expect(order("从左往右")).to_have_attribute("aria-pressed", "true")
                    choose("从右往左")
                    order("竖排").click()
                    same(horizontal, download("horizontal-with-rtl"))
                    order("横排").click()
                    expect(order("从右往左")).to_have_attribute("aria-pressed", "true")
                    current = capture("rtl-before-legacy", "rtl", 32)
                    # Emulate a real pre-feature saved draft by omitting the new field in IndexedDB.
                    expect(page.locator("#saved")).to_have_attribute("data-state", "saved")
                    page.evaluate("""() => new Promise((resolve, reject) => {
                        const request = indexedDB.open('HueLoom-comic', 1);
                        request.onerror = reject;
                        request.onsuccess = () => {
                            const db = request.result;
                            const tx = db.transaction('drafts', 'readwrite');
                            const store = tx.objectStore('drafts');
                            const read = store.get('book');
                            read.onsuccess = () => {
                                const saved = read.result;
                                const project = saved.book.projects[saved.book.active];
                                for (const frame of project.frames) for (const layer of frame.layers) delete layer.verticalOrder;
                                store.put(saved, 'book');
                            };
                            tx.oncomplete = () => { db.close(); resolve(); };
                            tx.onerror = reject;
                        };
                    })""")
                    page.reload()
                    expect(page.locator(".layer")).to_have_count(1)
                    page.locator(".layer button").first.click()
                    expect(order("从右往左")).to_have_attribute("aria-pressed", "true")
                    same(current, capture("legacy", "rtl", 32))
                    # A narrow text area automatically splits one paragraph into columns.
                    numeric("高", 200)
                    page.get_by_label("台词").fill(TEXT.replace("\n", ""))
                    capture("wrapped-rtl", "rtl", 32)
                    choose("从左往右")
                    capture("wrapped-ltr", "ltr", 32)

                    # A separate layer has its own default; switching it does not
                    # affect the first layer, even after saving and reopening.
                    page.get_by_role("button", name="手绘无尾", exact=True).click()
                    expect(page.locator(".layer")).to_have_count(2)
                    expect(order("从右往左")).to_have_attribute("aria-pressed", "true")
                    expect(page.locator("#saved")).to_have_attribute("data-state", "saved")
                    page.reload()
                    expect(page.locator(".layer")).to_have_count(2)
                    page.locator(".layer").last.locator("button").first.click()
                    expect(order("从左往右")).to_have_attribute("aria-pressed", "true")
                    page.locator(".layer").first.locator("button").first.click()
                    expect(order("从右往左")).to_have_attribute("aria-pressed", "true")
                    page.locator("#delete").click()
                    expect(page.locator(".layer")).to_have_count(1)
                    page.locator(".layer").first.locator("button").first.click()
                    page.locator("#delete").click()
                    expect(page.locator(".layer")).to_have_count(0)
                    page.locator("#tabs").get_by_role("button", name="文字", exact=True).click()
                    page.locator("#search").fill("竖排")
                    expect(page.locator(".tile")).to_have_count(1)
                    page.locator(".tile button").first.click()
                    page.get_by_label("台词").fill(TEXT)
                    numeric("宽", 350)
                    numeric("高", 440)
                    numeric("字号", 62)
                    choose("从左往右")
                    standalone = capture("standalone-ltr", "ltr")
                    choose("从右往左")
                    assert ImageChops.difference(standalone, capture("standalone-rtl", "rtl")).getbbox() is not None
                    assert not errors, errors
                    context.close()
                    browser.close()
                print("PASS: actual Chrome bubble + standalone text, both reading orders, preview/PNG parity, undo/redo, rotation, reload, legacy and horizontal unchanged")
            finally:
                service.should_exit = True
                thread.join(5)


if __name__ == "__main__":
    test()
