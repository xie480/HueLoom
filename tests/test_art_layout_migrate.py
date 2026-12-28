"""迁移与历史布局回归：使用隔离数据库和合成图片。"""

from contextlib import closing
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import art_layout_migrate as migrate
import studio


class ArtMigrationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.works = self.root / "works"
        self.album = self.works / "group" / "album"
        self.album.mkdir(parents=True)
        self.db = self.root / "studio.sqlite"
        self.enterContext(patch.multiple(studio, HOME=self.root, DATABASE=self.db, WORKS=self.works))
        studio.init(False)
        self.job = "a" * 32
        self.ident = self.job + "-775-0"
        self.old = self.album / (self.ident + ".png")
        self.old.write_bytes(b"synthetic-image")
        self.manifest = self.album / (self.job + ".json")
        with studio.db() as c:
            c.execute("insert into jobs values(?,?,?,?,?,?,?)",
                      (self.job, "完成", studio.encode({"summary": {"positive": "test"}}),
                       "", "", "", studio.now()))
            c.execute("insert into art values(?,?,?,?,?,?,?,?)",
                      (self.ident, self.job, str(self.old), "保留", self.old.stat().st_size,
                       "{}", studio.digest(self.old), studio.now()))
            studio.manifest(c, self.job)
            c.execute("insert into jobs values(?,?,?,?,?,?,?)",
                      ("b"*32, "暂停", studio.encode({"summary": {"source":str(self.old)}}),
                       "", "", "", studio.now()))

    def preview(self):
        with closing(sqlite3.connect(self.db)) as c:
            return migrate.build_plan(c, self.works)

    def test_migration_and_replay(self):
        p = self.preview()
        before = self.manifest.read_bytes()
        digest = studio.digest(self.old)
        result = migrate.apply(self.db, self.works, self.root/"backup", p["fingerprint"])
        self.assertEqual(result["status"], "saved")
        self.assertEqual(result["moved"], 2)
        self.assertFalse(self.old.exists())
        self.assertFalse(self.manifest.exists())
        new = self.album/"images"/self.old.name
        new_meta = self.album/"metadata"/self.manifest.name
        self.assertEqual(studio.digest(new), digest)
        self.assertEqual((self.root/"backup"/"originals"/"group"/"album"/self.manifest.name).read_bytes(), before)
        self.assertEqual(json.loads(new_meta.read_bytes())["files"][0]["path"], str(new))
        with studio.db() as c:
            row = c.execute("select * from art").fetchone()
            self.assertEqual(row["path"], str(new))
            self.assertEqual(row["status"], "保留")
            self.assertEqual(json.loads(c.execute("select plan from jobs where id=?", ("b"*32,)).fetchone()[0])["summary"]["source"], str(new))
            studio.decide(c, self.ident, "备注", {"note":"unchanged layout"})
        self.assertTrue(new_meta.exists())
        self.assertFalse((new.parent/self.manifest.name).exists())
        self.assertEqual(migrate.apply(self.db, self.works, self.root/"second", self.preview()["fingerprint"])["status"], "unchanged")

    def test_conflict_and_active_job(self):
        plan = self.preview()
        with studio.db() as c:
            c.execute("update jobs set state='运行' where id=?", (self.job,))
        with self.assertRaises(ValueError):
            migrate.apply(self.db, self.works, self.root/"backup", plan["fingerprint"])
        self.assertTrue(self.old.exists())
        with studio.db() as c:
            c.execute("update jobs set state='完成' where id=?", (self.job,))
        target = self.album/"images"/self.old.name
        target.parent.mkdir()
        target.write_bytes(b"unrelated")
        with self.assertRaises(ValueError):
            self.preview()
        self.assertEqual(target.read_bytes(), b"unrelated")

    def test_rollback_when_copy_fails(self):
        plan = self.preview()
        with patch.object(migrate.shutil,"copyfileobj",side_effect=OSError("fixture failure")):
            with self.assertRaises(OSError):
                migrate.apply(self.db, self.works, self.root/"backup", plan["fingerprint"])
        self.assertTrue(self.old.exists())
        self.assertTrue(self.manifest.exists())
        self.assertFalse((self.album/"images"/self.old.name).exists())
        with studio.db() as c:
            self.assertEqual(c.execute("select path from art").fetchone()[0],str(self.old))
