"""使用独立数据库与合成图验证图文交接，禁止真实打开网页。"""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import delivery
import douyin_prep as prep
import studio


class PhotoTests(unittest.TestCase):
    """为每个用例建立独立保留作品和草稿。"""

    def setUp(self):
        """在临时工作目录生成透明图，接管系统打开调用。"""
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        works = root / "art"
        works.mkdir()
        self.enterContext(patch.multiple(studio, HOME=root, DATABASE=root / "test.sqlite", WORKS=works))
        self.enterContext(patch.object(delivery, "WORKS", works))
        self.opened = self.enterContext(patch.object(prep.os, "startfile", create=True))
        self.folder_opened = self.enterContext(patch.object(prep.folder_focus, "open_folder"))
        studio.init(False)
        self.path = works / "one.png"
        Image.new("RGBA", (80, 60)).save(self.path)
        digest = studio.digest(self.path)
        with studio.db() as c:
            c.execute("insert into art values(?,?,?,?,?,?,?,?)",
                      ("one", "job", str(self.path), "待验收", self.path.stat().st_size, "{}", digest, studio.now()))
        self.fields = dict(account="画室", title="山水", body="", tags="#风景", declaration="含 AI 生成内容",
                           visibility="公开", rights=True, plan="", images=["one"], cover="one",
                           hashes={"one": digest}, ratio="1:1")
        self.request = dict(action="prepare", fields=self.fields, version=[None, 0], confirmed=True)

    def test_split_export(self):
        """验证奇数宽度无遗漏、右图封面、全图及源图摘要。"""
        image = Image.new("RGB", (81, 60), "red")
        image.paste("blue", (40, 0, 81, 60))
        image.save(self.path)
        digest = studio.digest(self.path)
        with studio.db() as c:
            c.execute("update art set hash=?", (digest,))
        cuts = dict(images=["左", "右", "全图"], cover="右", split=50)
        self.fields.update(hashes={"one": digest}, cuts=cuts, ratio="原图")
        version = prep.run(self.request)["version"]
        with studio.db() as c:
            folder = Path(studio.record(c, *version)["data"]["folder"])
        files = sorted(folder.glob("*.jpg"))
        self.assertEqual([p.name for p in files], ["01-左.jpg", "02-右-封面.jpg", "03-全图.jpg"])
        for path, width, channel in zip(files, (40, 41, 81), (0, 2, 0)):
            with Image.open(path) as frame:
                self.assertEqual(frame.size, (width, 60))
                self.assertGreater(frame.getpixel((4, 4))[channel], 230)
        self.assertEqual(studio.digest(self.path), digest)

    def test_cut_template(self):
        """拒绝混合轴、重复分区、越界比例、素材注入及二次裁切。"""
        cuts = dict(images=["下", "上"], cover="下", split=45)
        request = dict(action="cut-template", name="纵向", fields=cuts)
        version = prep.run(request)
        with studio.db() as c:
            self.assertEqual(studio.record(c, *version)["data"], dict(name="纵向", cuts=cuts))
        for change in (dict(images=["上", "右"]), dict(images=["上", "上"]), dict(split=0),
                       dict(split=100), dict(cover="全图"), dict(path="bad")):
            with self.assertRaises(ValueError):
                prep.run(dict(request, fields=dict(cuts, **change)))
        self.fields["cuts"] = cuts
        with self.assertRaises(ValueError):
            prep.run(self.request)

    def test_snapshot(self):
        """确认副本独立、透明白底和快照不随重试改变。"""
        version = prep.run(self.request)["version"]
        with studio.db() as c:
            data = studio.record(c, *version)["data"]
        folder = Path(data["folder"])
        with Image.open(folder / "01-作品-封面.jpg") as image:
            self.assertEqual(image.size, (60, 60))
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
        self.assertEqual(studio.digest(self.path), self.fields["hashes"]["one"])
        opened = prep.run(dict(action="open", version=version))
        self.assertEqual(opened["warnings"], [])
        version = opened["version"]
        self.assertEqual([x.args[0] for x in self.opened.call_args_list], [prep.UPLOAD])
        self.folder_opened.assert_called_once_with(folder)
        self.fields["title"] = "新版"
        prep.run(dict(self.request, version=version))
        self.assertEqual(json.loads((folder.parent / "顺序.json").read_text(encoding="utf8"))["title"], "山水")

    def test_checks(self):
        """拒绝未确认、重复、超量、错误封面、已删除与过期稿件。"""
        for changes in (dict(images=["one"] * 2),
                        dict(images=["one"] * 36), dict(images=[]), dict(cover="two"),
                        dict(hashes={"one": "wrong"}), dict(ratio="../")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                prep.run(dict(self.request, fields=dict(self.fields, **changes)))
        with studio.db() as c:
            c.execute("update art set status='已删除'")
        with self.assertRaises(ValueError):
            prep.run(self.request)

    def test_blank_metadata_local_preparation(self):
        # The API accepts a fresh draft without any caption or removed form fields.
        fields={k:self.fields[k] for k in ("images","cover","hashes","ratio")}
        result=prep.run(dict(action="prepare",fields=fields,version=[None,0]))
        self.assertEqual(result["caption"],"")
        with studio.db() as c:
            data=studio.record(c,*result["version"])["data"]
        self.assertEqual(data["title"],"")
        self.assertEqual(data["account"],"")
        self.assertFalse(data["rights"])
        self.assertFalse(data["platform_requirements_confirmed"])
        self.assertTrue(data["local_preparation_only"])
        self.assertEqual(data["visibility"],"")
        path=Path(data["folder"]).parent
        self.assertEqual((path / "文案.txt").read_text(encoding="utf-8"),"")
        self.assertEqual(len(list(Path(data["folder"]).glob("*.jpg"))),1)
        manifest=json.loads((path / "顺序.json").read_text(encoding="utf-8"))
        self.assertFalse(manifest["platform_requirements_confirmed"])
        self.opened.assert_not_called()

    def test_legacy_fields_preserved_without_blocking(self):
        old_version=prep.run(dict(self.request,action="save"))
        with studio.db() as c:
            old=studio.record(c,*old_version)["data"]
        fields={k:self.fields[k] for k in ("images","cover","hashes","ratio","title","body","tags")}
        result=prep.run(dict(action="prepare",fields=fields,version=old_version))
        with studio.db() as c:
            self.assertEqual(studio.record(c,*old_version)["data"],old)
            new=studio.record(c,*result["version"])["data"]
        for key in ("account","declaration","visibility","rights","plan"):
            self.assertEqual(new[key],old[key])
        self.assertFalse(new["platform_requirements_confirmed"])
        self.assertEqual(result["caption"],prep.caption(fields))

    def test_title_limit_and_legacy(self):
        for title in ("", "标"*20, "a"*20, "😀"*20):
            result=prep.run(dict(self.request, action="save",fields=dict(self.fields,title=title)))
            with studio.db() as c:
                self.assertEqual(studio.record(c,*result)["data"]["title"],title)
        for title in ("标"*21,"a"*21,"😀"*21):
            for action in ("save","prepare"):
                with self.assertRaisesRegex(ValueError,"20"):
                    prep.run(dict(self.request,action=action,fields=dict(self.fields,title=title)))
            with self.assertRaisesRegex(ValueError,"20"):
                prep.run(dict(action="template",name="fixture",fields={"title":title}))
        # Simulate a pre-existing draft from the old version, no migration.
        legacy="标"*25
        with studio.db() as c:
            old_version=studio.save(c,prep.POST,dict(self.fields,title=legacy,name=legacy,state="草稿"))
            immutable=studio.record(c,*old_version)["data"]
        result=prep.run(dict(action="prepare",fields=dict(self.fields,title=legacy),version=old_version))
        self.assertEqual(result["caption"].splitlines()[0],legacy)
        with studio.db() as c:
            self.assertEqual(studio.record(c,*old_version)["data"],immutable)
        with self.assertRaisesRegex(ValueError,"20"):
            prep.run(dict(action="prepare",fields=dict(self.fields,title="标"*24),version=result["version"]))
        revised=prep.run(dict(action="save",fields=dict(self.fields,title="😀"*20),version=result["version"]))
        with studio.db() as c:
            self.assertEqual(studio.record(c,*revised)["data"]["title"],"😀"*20)

    def test_missing_changed(self):
        """缺失与外部修改必须记录失败。"""
        self.path.rename(self.path.with_suffix(".bak"))
        for expected in ("找不到", "变化"):
            result = prep.run(self.request)
            self.assertIn(expected, result["error"])
            self.path.write_bytes(b"invalid")
        self.opened.assert_not_called()
        self.folder_opened.assert_not_called()

    def test_large(self):
        """用缩小的预算分别触发像素和输出字节限制。"""
        for key in ("MAX_PIXELS", "MAX_BYTES"):
            with patch.object(prep, key, 1):
                self.assertIn("error", prep.run(self.request))

    def test_real_large_and_format(self):
        """真实构造超过像素预算的 PNG 和伪装成图片的文本。"""
        Image.new("L", (6500, 6200)).save(self.path)
        with self.assertRaisesRegex(ValueError, "4000"):
            prep.export_image(self.path, studio.digest(self.path), None, studio.HOME / "large.jpg")
        self.path.write_bytes(b"not an image")
        with self.assertRaises(OSError):
            prep.export_image(self.path, studio.digest(self.path), None, studio.HOME / "bad.jpg")

    def test_write_failure(self):
        """模拟磁盘失败，不能交接或误报成功。"""
        with patch.object(Image.Image, "save", side_effect=OSError("disk")):
            result = prep.run(self.request)
        with self.assertRaises(ValueError):
            prep.run(dict(action="open", version=result["version"]))
        self.opened.assert_not_called()
        self.folder_opened.assert_not_called()

    def test_escape(self):
        """拒绝作品根目录之外的同名文件和伪造目录。"""
        with studio.db() as c:
            c.execute("update art set path=?", (str(studio.HOME / self.path.name),))
        with self.assertRaises(ValueError):
            prep.run(self.request)
        self.assertTrue(prep.open_package(dict(folder=str(studio.HOME))))
        self.opened.assert_not_called()
        self.folder_opened.assert_not_called()

    def test_report(self):
        """拒绝域名混淆、缺失时间及陈旧回填。"""
        version = prep.run(self.request)["version"]
        report = dict(action="report", version=version, state="已发布", actual="2025-01-01T10:00")
        for url in ("", "https://www.douyin.com.evil/note/1", "javascript:alert(1)", "https://douyin.com@evil.com"):
            with self.assertRaises(ValueError):
                prep.run(dict(report, link=url))
        report["link"] = "https://www.douyin.com/note/1"
        with self.assertRaises(ValueError):
            prep.run(dict(report, actual=""))
        prep.run(report)
        with self.assertRaises(ValueError):
            prep.run(report)

    def test_parallel(self):
        """两个标签争用同一版本，只有一个版本可以提交。"""
        version = prep.run(dict(self.request, action="save"))
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(prep.run, dict(self.request, version=version)) for _ in range(2)]
        self.assertEqual(sum(isinstance(f.exception(), ValueError) for f in futures), 1)
        self.assertEqual(len(list((studio.HOME / "douyin").iterdir())), 1)

    def test_legacy(self):
        """旧版交接保持原路径且拒绝新稿，图文也不能改写旧稿。"""
        with studio.db() as c:
            old = studio.save(c, "release", dict(name="旧", state="草稿", platform="douyin", account="test",
                                                images=["one"], rights=True, declaration=True))
            self.assertEqual(delivery.handoff(c, *old)["files"], [str(self.path)])
        with self.assertRaises(ValueError):
            prep.run(dict(self.request, version=old))
        new = prep.run(dict(self.request, action="save"))
        with studio.db() as c, self.assertRaises(ValueError):
            delivery.handoff(c, *new)
