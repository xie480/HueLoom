"""用独立数据库、合成分镜和 Chrome 验证漫画编辑，不启动工作线程。"""

import hashlib
import sys
import threading
import time
import uuid
from pathlib import Path

import uvicorn
from PIL import Image, ImageDraw, ImageChops
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import delivery
import server
import studio


def synthetic(path, size):
    """按指定尺寸绘制几何风景与猫，写入隔离测试目录。"""
    image = Image.new("RGB", size, "#9ec3c3")
    pen = ImageDraw.Draw(image)
    pen.ellipse((60, 65, 400, 405), fill="#f8dcaf")
    pen.polygon(
        [(0, 350), (320, 205), (750, 430), (900, 280), (900, 1200), (0, 1200)],
        fill="#547779",
    )
    pen.rectangle((0, 685, 1200, 1200), fill="#313d4c")
    pen.ellipse((180, 650, 720, 1370), fill="#dd8154")
    pen.polygon(
        [(170, 582), (167, 306), (370, 470), (535, 470), (740, 320), (721, 610)],
        fill="#dd8154",
    )
    pen.ellipse((155, 420, 740, 887), fill="#dd8154")
    for x in (322, 575):
        pen.ellipse((x - 60, 520, x + 60, 663), fill="#fff5d8")
        pen.ellipse((x - 23, 520, x + 28, 618), fill="#282636")
        for y in range(3):
            pen.line(
                (x, 735 + y * 21, x + (245 if x > 400 else -245), 680 + y * 65),
                "#402d26",
                6,
            )
    pen.polygon([(418, 666), (486, 666), (452, 700)], fill="#602e31")
    image.save(path)


def check():
    """启动临时端口，验证实际图库入口、编辑器和无损导出。"""
    work = Path(r"D:\Codex\HueLoom\comic-tests") / uuid.uuid4().hex
    work.mkdir(parents=True)
    print(work, flush=True)
    studio.DATABASE = work / "test.sqlite"
    studio.HOME = delivery.WORKS = studio.WORKS = work
    studio.init(import_combos=False)
    original = work / "synthetic.png"
    second = work / "landscape.png"
    synthetic(original, (900, 1200))
    synthetic(second, (1200, 800))
    digest = hashlib.sha256(original.read_bytes()).digest()
    with studio.db() as c:
        plan = dict(
            graph={},
            title="雨后",
            group="测试",
            date="12/27",
            character="猫",
            summary={"model": "Anima"},
        )
        c.execute(
            "insert into jobs values(?,?,?,?,?,?,?)",
            ("a" * 32, "完成", studio.encode(plan), "", "", "", studio.now()),
        )
        c.execute(
            "insert into art values(?,?,?,?,?,?,?,?)",
            (
                "synthetic",
                "a" * 32,
                str(original),
                "保留",
                original.stat().st_size,
                "{}",
                digest.hex(),
                studio.now(),
            ),
        )
    server.HOST = "127.0.0.1:18179"
    service = uvicorn.Server(
        uvicorn.Config(server.app, host="127.0.0.1", port=18179, log_level="error")
    )
    thread = threading.Thread(target=service.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if service.started:
                break
            time.sleep(0.05)
        assert service.started
        with sync_playwright() as engine:
            profile = work / "profile"
            context = engine.chromium.launch_persistent_context(
                profile,
                channel="chrome",
                args=["--disable-gpu"],
                viewport={"width": 1440, "height": 940},
                accept_downloads=True,
            )
            # 只允许测试库合成图，禁止读取工作台上的真实卡片和参考图。
            context.route(
                "**/media/**",
                lambda r: (
                    r.continue_()
                    if "/media/art/synthetic" in r.request.url
                    else r.abort()
                ),
            )
            context.route(
                "**/api/comfy*", lambda r: r.fulfill(json={"state": "offline"})
            )
            home = context.new_page()
            home.goto("http://" + server.HOST)
            home.locator('#nav [data-key="2"]').click(timeout=15000)
            with context.expect_page() as opened:
                home.locator('.art-card [data-op="comic"]').click()
            page = opened.value
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console", lambda m: print(m.text[:200]) if m.type == "error" else None
            )
            try:
                exercise(page, work, second)
                assert not errors, errors
                assert hashlib.sha256(original.read_bytes()).digest() == digest
                expect(page.locator("#saved")).to_have_text("✓ 已保存")
            finally:
                print(errors, page.locator("#notice").text_content(), flush=True)
                page.screenshot(path=work / "last.png")
                context.close()
            # 用同一隔离配置重启整个浏览器，验证持久化位图可重新解码。
            with engine.chromium.launch_persistent_context(
                profile, channel="chrome"
            ) as reopened:
                restored = reopened.new_page()
                restored.goto("http://" + server.HOST + "/comic.html")
                expect(restored.locator(".layer")).to_have_count(3)
                expect(restored.locator(".layer").first).to_contain_text("ok.svg")
                expect(restored.locator("#frames button")).to_have_count(2)
                with restored.expect_download() as final:
                    restored.locator("#export").click()
                    restored.get_by_text("下载 PNG", exact=True).click()
                final.value.save_as(work / "restart.png")
                with Image.open(work / "restart.png") as restored_image:
                    assert restored_image.size == (900, 1200)
                    assert restored_image.getpixel((405, 555))[:3] == (255, 0, 0)
            with engine.chromium.launch(channel="chrome") as browser:
                exercise_gallery(browser, work, original, second)
            print("PASS", flush=True)
    finally:
        service.should_exit = True
        thread.join(5)


def exercise(page, work, second):
    """操作真实控件，验证不同视口、素材内容与下载图片像素。"""
    el = page.locator
    expect(el("#dimensions")).to_have_text("900 × 1200")
    el("#files").set_input_files(second)
    expect(el("#frames button")).to_have_count(2)
    el("#earlier").click()
    el("#frames button").last.click()
    expect(el("#dimensions")).to_have_text("900 × 1200")
    previews = set()
    total = 0
    for group in ["气泡", "文字", "拟声", "情绪", "特效", "旁白"]:
        page.get_by_role("button", name=group, exact=True).click()
        urls = el("#library canvas").evaluate_all("nodes=>nodes.map(n=>n.toDataURL())")
        assert len(set(urls)) >= 10, group
        previews.update(urls)
        total += len(urls)
        # 所有非透明像素居中，收藏和标题保留独立空间。
        assert el("#library canvas").evaluate_all("""nodes => nodes.every(canvas => {
          const {width:w, height:h} = canvas
          const data = canvas.getContext('2d').getImageData(0,0,w,h).data
          let x0=w, x1=-1, y0=h, y1=-1
          for(let i=3; i<data.length; i+=4) {
            if(!data[i]) continue
            const x=(i>>2)%w, y=Math.floor((i>>2)/w)
            x0=Math.min(x0,x)
            x1=Math.max(x1,x)
            y0=Math.min(y0,y)
            y1=y
          }
          const star=canvas.closest('.tile').querySelector('.star')
          return x1>=0 && Math.min(x0,y0,w-x1-1,h-y1-1)>=7 &&
            Math.abs(x0+x1+1-w)<=3 && Math.abs(y0+y1+1-h)<=3 &&
            star.getBoundingClientRect().bottom <= canvas.getBoundingClientRect().top
        })"""), group
    print("distinct previews", len(previews), flush=True)
    assert total == 127
    assert len(previews) >= 100
    el("#search").fill("椭圆")
    expect(el(".tile")).to_have_count(1)
    el(".star").click()
    el(".tile button").first.click()
    el("#search").fill("")
    page.get_by_role("button", name="气泡", exact=True).click()
    el("#props textarea").fill("下雨啦！")
    box = el("#view").bounding_box()
    k = min((box["width"] - 48) / 900, (box["height"] - 48) / 1200)
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    mouse = page.mouse
    mouse.move(x, y)
    mouse.down()
    mouse.move(x + 206 * k, y - 368 * k, steps=8)
    mouse.up()
    mouse.move(x + (206 - 0.26 * 340) * k, y + (-368 + 0.77 * 200) * k)
    mouse.down()
    mouse.move(x + 68 * k, y - 95 * k, steps=6)
    mouse.up()
    assert float(page.get_by_label("尾 Y").input_value()) > 1
    el("#undo").click()
    assert float(page.get_by_label("尾 Y").input_value()) == 0.77
    el("#redo").click()
    el("#copy").click()
    el("#delete").click()
    expect(el(".layer")).to_have_count(1)
    el(".layer button").first.click()
    expect(el("#saved")).to_have_text("✓ 已保存")
    page.screenshot(path=work / "desktop.png")
    el("#saveStyle").click()
    el("#hue-dialog-input").fill("常用对白")
    el("#hue-dialog-confirm").click()
    expect(el(".tile")).to_contain_text("常用对白")
    el(".tile button").first.drag_to(el("#view"))
    expect(el(".layer")).to_have_count(2)
    el("#delete").click()
    el("#script").click()
    el("#content textarea").fill("1 | 旁白 | 翌日\n2 | 竖长 | じーっ")
    page.get_by_text("分配到分镜").click()
    expect(el(".layer")).to_have_count(2)
    el(".layer").first.locator("button").first.click()
    assert float(page.get_by_label("X", exact=True).input_value()) < 450
    el(".layer").first.get_by_text("锁定", exact=True).click()
    expect(el("#delete")).to_be_disabled()
    el(".layer").first.get_by_text("解锁", exact=True).click()
    el(".layer").first.get_by_text("隐藏", exact=True).click()
    el(".layer").first.get_by_text("显示", exact=True).click()
    el("#down").click()
    expect(el(".layer").last).to_contain_text("じーっ")
    el(".layer").first.locator("button").first.click(modifiers=["Shift"])
    expect(el(".layer.active")).to_have_count(2)
    page.keyboard.press("Control+d")
    expect(el(".layer")).to_have_count(4)
    page.keyboard.press("Delete")
    expect(el(".layer")).to_have_count(2)
    expect(el("#saved")).to_have_text("✓ 已保存")
    page.reload()
    expect(el(".layer")).to_have_count(2)
    el("#favorite").click()
    expect(el(".tile")).to_have_count(1)
    el("#plus").click()
    with page.expect_download() as download:
        el("#export").click()
        page.get_by_text("下载 PNG", exact=True).click()
    download.value.save_as(work / "export.png")
    # 以浏览器沙盒目录替代系统选择器，真实写入并读回两份 PNG。
    page.evaluate("window.showDirectoryPicker=()=>navigator.storage.getDirectory()")
    el("#batch").click()
    expect(el("#notice")).to_contain_text("已导出 2 张")
    sizes = page.evaluate("""async()=>{
        const root=await navigator.storage.getDirectory()
        const result=[]
        for await(const dir of root.values()){
            if(!dir.name.startsWith('HueLoom-'))continue
            for(const name of ['001.png','002.png']){
                const file=await (await dir.getFileHandle(name)).getFile()
                const bitmap=await createImageBitmap(file)
                result.push([bitmap.width,bitmap.height])
                bitmap.close()
            }
        }
        return result
    }""")
    assert sizes == [[1200, 800], [900, 1200]]
    # 在自动化环境验证无目录选择器时的逐图下载路径。
    page.evaluate("window.showDirectoryPicker=undefined")
    files = []
    page.on("download", lambda file: files.append(file))
    el("#batch").click()
    for _ in range(60):
        if len(files) == 2:
            break
        page.wait_for_timeout(100)
    assert len(files) == 2
    for i, file in enumerate(files):
        file.save_as(work / f"batch{i}.png")
    with Image.open(work / "batch0.png") as a, Image.open(work / "batch1.png") as b:
        assert a.size == (1200, 800) and b.size == (900, 1200)
        assert (
            ImageChops.difference(b, Image.open(work / "export.png")).getbbox(
                alpha_only=False
            )
            is None
        )
        assert ImageChops.difference(
            b.convert("RGB"), Image.open(work / "synthetic.png")
        ).getbbox()
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(reduced_motion="reduce")
    el("#fit").click()
    expect(el("#notice")).to_be_hidden(timeout=6000)
    page.screenshot(path=work / "mobile.png")
    el("#assets").set_input_files(
        {
            "name": "bad.svg",
            "mimeType": "image/svg+xml",
            "buffer": b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        }
    )
    expect(el("#notice")).to_contain_text("SVG")
    el("#assets").set_input_files(
        {
            "name": "ok.svg",
            "mimeType": "image/svg+xml",
            "buffer": b'<svg xmlns="http://www.w3.org/2000/svg" width="90" height="90"><circle cx="30" cy="30" r="25" fill="red"/></svg>',
        }
    )
    expect(el(".tile").last).to_contain_text("ok.svg")
    el("#showLeft").click()
    el(".tile").last.locator("button").first.click()
    el("#showRight").click()
    expect(el("#layers")).to_be_visible()
    expect(el(".layer").first).to_contain_text("ok.svg")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def exercise_gallery(browser, work, original, second):
    """从首页导航进入空工程，测试多选顺序、文字预览、文件授权和跨页刷新。"""
    with studio.db() as c:
        c.execute(
            "insert into art values(?,?,?,?,?,?,?,?)",
            ("landscape", "a" * 32, str(second), "保留", second.stat().st_size,
             "{}", studio.digest(second), studio.now()),
        )
        studio.manifest(c, "a" * 32)
    before = studio.digest(second)
    context = browser.new_context(viewport={"width": 1366, "height": 850})
    context.set_default_timeout(6500)
    context.route("**/api/comfy*", lambda r: r.fulfill(json={"state": "offline"}))
    home = context.new_page()
    home.goto("http://" + server.HOST)
    home.locator('#nav [data-key="2"]').click()
    with context.expect_page() as opened:
        home.locator('#nav [data-op="comic"]').click()
    page = opened.value
    el = page.locator
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    expect(el("#saved")).to_have_text("✓ 已保存")
    el("#pickGallery").click()
    tiles = el("#artPicker button")
    expect(tiles).to_have_count(2)
    tiles.first.click()
    tiles.last.click()
    tiles.first.click()
    tiles.first.click()
    expect(tiles.first.locator("span")).to_have_text("2")
    expect(tiles.last.locator("span")).to_have_text("1")
    el("#artPicker img").evaluate_all("images=>Promise.all(images.map(i=>i.decode()))")
    expect(el("#frameOrder img")).to_have_count(2)
    assert "synthetic" in el("#frameOrder img").first.get_attribute("src")
    el("#frameOrder img").evaluate_all("images=>Promise.all(images.map(i=>i.decode()))")
    page.screenshot(path=work / "picker.png")
    el("#content .primary").click()
    expect(el("#frames button")).to_have_count(2)
    expect(el("#dimensions")).to_have_text("1200 × 800")
    el("#frames button").first.click()
    expect(el("#dimensions")).to_have_text("900 × 1200")
    el("#frames button").last.click()
    expect(el("#dimensions")).to_have_text("1200 × 800")
    el(".tile button").first.click()
    el("#props textarea").fill("夏天 Aa")
    el("#props summary").filter(has_text="字体").click()
    samples = el("#props details[open] canvas")
    expect(samples).to_have_count(10)
    expect(samples.first).to_have_attribute("width", "480")
    assert len(set(samples.evaluate_all("nodes=>nodes.map(n=>n.toDataURL())"))) > 1
    page.screenshot(path=work / "fonts.png")
    el("#props").get_by_text("KaiTi", exact=True).click()
    el("#props summary").filter(has_text="字重").click()
    el("#props").get_by_text("400", exact=True).click()
    el("#props summary").filter(has_text="字效").click()
    el("#props").get_by_text("阴影", exact=True).click()
    sample = el(".specimen")
    previous = sample.evaluate("n=>n.toDataURL()")
    page.get_by_label("模糊 %滑块").fill("38")
    expect(page.get_by_label("模糊 %", exact=True)).to_have_value("38")
    assert previous != sample.evaluate("n=>n.toDataURL()")
    el("#props summary").filter(has_text="字距与描边").click()
    page.get_by_label("字描边", exact=True).fill("5")
    expect(page.get_by_label("字描边滑块")).to_have_value("5")
    assert studio.digest(second) == before
    el("#export").click()
    el("#content .primary").click()
    expect(el("#notice")).to_contain_text("已另存")
    expect(home.locator("#artGrid .art-card")).to_have_count(3)
    assert studio.digest(second) == before
    el("#export").click()
    el("#content .danger").click()
    expect(el("#hue-dialog-cancel")).to_be_focused()
    el("#hue-dialog-cancel").click()
    expect(el("#panel")).to_be_visible()
    assert studio.digest(second) == before
    el("#content .danger").click()
    el("#hue-dialog-confirm").click()
    expect(el("#notice")).to_contain_text("已覆盖")
    after = studio.digest(second)
    assert after != before
    expect(home.locator('img[src*="landscape"]')).to_have_attribute(
        "src", "/media/art/landscape?thumb=true&v=" + after
    )
    page.get_by_role("button", name="特效", exact=True).click()
    el(".tile button").first.click()
    expect(el("#props textarea")).to_have_count(0)
    expect(page.get_by_label("密度滑块")).to_be_visible()
    el("#files").set_input_files(original)
    expect(el("#frames button")).to_have_count(3)
    el(".tile button").first.click()
    # 仅替换系统选择器，写入浏览器隔离文件系统内的真实句柄。
    page.evaluate("""async () => {
      const dir = await navigator.storage.getDirectory()
      window.showSaveFilePicker = () => dir.getFileHandle('copy.png', {create:true})
      const handle = await dir.getFileHandle('synthetic.png', {create:true})
      const stream = await handle.createWritable()
      await stream.write(await (await fetch('/media/art/synthetic')).blob())
      await stream.close()
      window.showOpenFilePicker = async () => [handle]
    }""")
    el("#export").click()
    el("#content").get_by_text("另存为 PNG…").click()
    expect(el("#notice")).to_contain_text("已保存到 copy.png")
    # 再次选中已有文件时，另存路径不得默默覆盖。
    el("#export").click()
    el("#content").get_by_text("另存为 PNG…").click()
    expect(el("#notice")).to_contain_text("未写入已有文件")
    el("#export").click()
    el("#content .danger").click()
    el("#hue-dialog-confirm").click()
    expect(el("#notice")).to_contain_text("已保存到 synthetic.png")
    assert page.evaluate("""async () => {
      const dir = await navigator.storage.getDirectory()
      const sizes = []
      for(const name of ['copy.png','synthetic.png']){
        const file = await (await dir.getFileHandle(name)).getFile()
        sizes.push(file.size)
      }
      return sizes[0] > 0 && sizes[0] === sizes[1]
    }""")
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(reduced_motion="reduce")
    el("#gallery").click()
    expect(tiles).to_have_count(3)
    tiles.last.click()
    el("#panel img").evaluate_all("images=>Promise.all(images.map(i=>i.decode()))")
    page.screenshot(path=work / "picker-mobile.png")
    assert el("#panel").evaluate("n=>n.scrollWidth<=n.clientWidth")
    assert not errors, errors


if __name__ == "__main__":
    check()
