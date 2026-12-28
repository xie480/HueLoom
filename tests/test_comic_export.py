"""用隔离图库验证漫画另存、覆盖和写入失败。"""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from fastapi.testclient import TestClient

import delivery
import server
import studio


class ComicExportTest(unittest.TestCase):
    """每个用例拥有独立任务、作品目录和数据库。"""

    def setUp(self):
        """注册隔离环境和固定尺寸的合成分镜。"""
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(studio, HOME=root, WORKS=root, DATABASE=root / "db"))
        self.enterContext(patch.object(delivery, "WORKS", root))
        self.client = TestClient(server.app, base_url="http://" + server.HOST)
        studio.init(False)
        self.job = "a" * 32
        with studio.db() as c:
            c.execute("insert into jobs values(?,?,?,?,?,?,?)",
                      (self.job, "完成", "{}", "", "", "", studio.now()))
        self.manifest = root / (self.job + ".json")
        data = io.BytesIO()
        Image.new("RGB", (32, 20), "red").save(data, "PNG")
        self.raw = data.getvalue()

    def seed(self, ext, split=False):
        """按后缀创建受管原图，记录导入版本。"""
        folder = studio.WORKS
        if split:
            album = folder / "group" / "album"
            folder = album / "images"
            folder.mkdir(parents=True)
            self.manifest = album / "metadata" / (self.job + ".json")
        self.path = folder / (ext + "." + ext)
        Image.new("RGB", (32, 20), "blue").save(self.path)
        self.expected = studio.digest(self.path)
        with studio.db() as c:
            c.execute("insert into art values(?,?,?,?,?,?,?,?)",
                      (ext, self.job, str(self.path), "保留", self.path.stat().st_size,
                       '{"note":"备注"}', self.expected, studio.now()))
            studio.manifest(c, self.job)

    def send(self, mode, confirmed=False):
        """模拟浏览器写请求，返回 HTTP 响应。"""
        return self.client.post("/comic/save/" + self.path.stem,
                                params=dict(expected=self.expected, mode=mode, confirmed=confirmed),
                                headers={"x-hueloom": "local"}, content=self.raw)

    def test_formats(self):
        """核对文件格式、状态、记录和并发版本冲突。"""
        for ext, fmt in [("png", "PNG"), ("jpg", "JPEG"), ("webp", "WEBP")]:
            self.seed(ext)
            self.assertEqual(self.send("replace").status_code, 400)
            copy = self.send("copy").json()
            self.assertEqual(studio.digest(self.path), self.expected)
            self.assertEqual(self.send("replace", True).status_code, 200)
            self.assertEqual(self.send("replace", True).status_code, 400)
            rows = {r["id"]: r for r in json.loads(self.manifest.read_text("utf8"))["files"]}
            self.assertEqual(rows[ext]["info"]["note"], "备注")
            self.assertEqual(rows[ext]["status"], "保留")
            self.assertEqual(rows[copy["id"]]["status"], "待验收")
            for key in (ext, copy["id"]):
                path = Path(rows[key]["path"])
                self.assertEqual(path.parent, self.path.parent)
                self.assertEqual(studio.digest(path), rows[key]["hash"])
                self.assertEqual(path.stat().st_size, rows[key]["size"])
                with Image.open(path) as image:
                    self.assertEqual(image.format, fmt)

    def test_rollback(self):
        """清单写失败时，图库记录和磁盘均应恢复。"""
        self.seed("png")
        before = self.manifest.read_bytes()
        with patch.object(studio, "manifest", side_effect=OSError("故障")):
            for mode in ("copy", "replace"):
                self.assertEqual(self.send(mode, True).status_code, 400)
                self.assertEqual(self.manifest.read_bytes(), before)
                self.assertEqual(studio.digest(self.path), self.expected)
                self.assertEqual(list(studio.WORKS.glob("*.png")), [self.path])
                with studio.db() as c:
                    self.assertEqual([r["hash"] for r in c.execute("select * from art")], [self.expected])

    def test_external_change(self):
        """磁盘内容变化时拒绝覆盖。"""
        self.seed("png")
        self.path.write_bytes(b"changed")
        self.assertEqual(self.send("replace", True).status_code, 400)
        self.assertEqual(self.path.read_bytes(), b"changed")

    def test_bad_frame(self):
        """拒绝错误格式、损坏图片及意外缩放，不触碰原图。"""
        self.seed("png")
        for fmt, size in [("JPEG", (32, 20)), ("PNG", (16, 10))]:
            data = io.BytesIO()
            Image.new("RGB", size, "red").save(data, fmt)
            self.raw = data.getvalue()
            self.assertEqual(self.send("replace", True).status_code, 400)
        self.raw = b"broken"
        self.assertEqual(self.send("replace", True).status_code, 400)
        self.assertEqual(studio.digest(self.path), self.expected)

    def test_manifest_collision(self):
        """导出不能覆盖任务目录内的同名临时文件。"""
        self.seed("png")
        pending = self.manifest.with_suffix(".tmp")
        pending.write_bytes(b"pending")
        self.assertEqual(self.send("replace", True).status_code, 400)
        self.assertEqual(pending.read_bytes(), b"pending")
        self.assertEqual(studio.digest(self.path), self.expected)

    def test_unmanaged_and_linked_files(self):
        """即使摘要相同，也不得写入目录外的文件或共享硬链接。"""
        self.seed("png")
        original = self.path
        alias = original.with_name("shared.png")
        alias.hardlink_to(original)
        self.assertEqual(self.send("replace", True).status_code, 400)
        self.assertEqual(studio.digest(alias), self.expected)
        with patch.object(delivery, "WORKS", original.parent / "other"):
            self.assertEqual(self.send("copy").status_code, 400)
            self.assertEqual(self.send("replace", True).status_code, 400)
        self.assertEqual(studio.digest(original), self.expected)

    def test_deleted_and_missing_job(self):
        """已删除作品及失去任务归属的记录都不能重新写入。"""
        self.seed("png")
        with studio.db() as c:
            c.execute("update art set status='已删除'")
        self.assertEqual(self.send("replace", True).status_code, 400)
        with studio.db() as c:
            c.execute("update art set status='保留'")
            c.execute("delete from jobs")
        self.assertEqual(self.send("replace", True).status_code, 400)
        self.assertEqual(studio.digest(self.path), self.expected)

    def test_split_layout_copy_replace(self):
        """分目录后另存、覆盖、清单仍正确，不在 images 写 JSON。"""
        self.seed("png", split=True)
        result = self.send("copy")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.send("replace", True).status_code, 200)
        data = json.loads(self.manifest.read_text("utf8"))
        self.assertEqual(len(data["files"]), 2)
        self.assertTrue(all(Path(r["path"]).parent == self.path.parent for r in data["files"]))
        self.assertFalse(list(self.path.parent.glob("*.json")))
