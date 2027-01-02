import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import contextmanager
from types import SimpleNamespace
from PIL import Image
import gallery_import as importer
import lora_import
import studio

class GalleryImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory(dir=os.getenv("HUE_TEST_ROOT",r"D:\Codex\HueLoom\temp")))
        self.root=Path(self.tmp)
        self.works=self.root/"works"
        self.enterContext(patch.multiple(studio, HOME=self.root, WORKS=self.works, DATABASE=self.root/"gallery.sqlite"))
        studio.init(False)

    def file(self, path, color="pink"):
        path.parent.mkdir(parents=True,exist_ok=True)
        Image.new("RGB",(80,60),color).save(path)
        return path

    def select(self,*paths):
        with patch.object(lora_import,"native_pick",return_value=list(map(str,paths))) as picker:
            plan=importer.prepare()
            picker.assert_called_once_with(images=True)
            return plan

    def test_multi_move_same_name_and_metadata(self):
        a=self.file(self.root/"a"/"same.png")
        b=self.file(self.root/"b"/"same.png","blue")
        originals=[p.read_bytes() for p in (a,b)]
        plan=self.select(a,b)
        self.assertTrue(a.exists() and b.exists())
        result=importer.confirm(plan["token"],True)
        self.assertEqual(result["failed"],[])
        self.assertEqual(result["retained"],[])
        self.assertEqual(len(result["moved"]),2)
        self.assertFalse(a.exists() or b.exists())
        with studio.db() as c:
            rows=c.execute("select * from art order by rowid").fetchall()
            self.assertEqual(len(rows),2)
            for row,raw in zip(rows,originals):
                dest=Path(row["path"])
                self.assertEqual(dest.read_bytes(),raw)
                self.assertEqual(dest.stem,row["id"])
                self.assertEqual(studio.verified_image(row),(80,60))
                j=c.execute("select * from jobs where id=?",(row["job"],)).fetchone()
                p=json.loads(j["plan"])
                self.assertTrue(p["external_import"])
                self.assertNotIn("config",p)
                self.assertNotIn("summary",p)
                self.assertIsNone(j["confirmed"])
                self.assertEqual(j["state"],"外部导入")
                manifest=studio.manifest_file(row["job"],dest.parent)
                self.assertEqual(json.loads(manifest.read_text(encoding="utf8"))["files"][0]["hash"],row["hash"])
            studio.decide(c,rows[0]["id"],"删除")
        self.assertFalse(Path(rows[0]["path"]).exists())
        self.assertTrue(Path(rows[1]["path"]).exists())

    def test_cancel_and_modified_source_and_invalid_file(self):
        a=self.file(self.root/"image.png")
        p=self.select(a)
        self.assertEqual(importer.confirm(p["token"],False),{"cancelled":True})
        self.assertTrue(a.is_file())
        p=self.select(a)
        self.file(a,"blue")
        with self.assertRaises(ValueError):
            importer.confirm(p["token"],True)
        bad=self.root/"not-image.png";bad.write_bytes(b"broken")
        with self.assertRaises(OSError):
            self.select(bad)
        managed=self.file(self.works/"existing.png")
        with self.assertRaises(ValueError):
            self.select(managed)
        self.assertTrue(a.exists() and bad.exists() and managed.exists())

    def test_manifest_failure_leaves_original_and_no_registration(self):
        a=self.file(self.root/"image.webp")
        p=self.select(a)
        with patch.object(studio,"manifest",side_effect=OSError("fixture failure")):
            result=importer.confirm(p["token"],True)
        self.assertEqual(len(result["failed"]),1)
        self.assertTrue(a.exists())
        with studio.db() as c:
            self.assertEqual(c.execute("select count(*) from art").fetchone()[0],0)
            self.assertEqual(c.execute("select count(*) from jobs").fetchone()[0],0)
        self.assertEqual(list(self.works.rglob("*.webp")),[])

    def test_collision_never_overwrites(self):
        a=self.file(self.root/"selected.jpg")
        p=self.select(a)
        target=Path(p["target"]);target.mkdir(parents=True)
        key="a"*32
        existing=self.file(target/(key+".jpg"),"blue")
        before=existing.read_bytes()
        with patch.object(importer.uuid,"uuid4",return_value=SimpleNamespace(hex=key)):
            result=importer.confirm(p["token"],True)
        self.assertEqual(len(result["failed"]),1)
        self.assertTrue(a.exists())
        self.assertEqual(existing.read_bytes(),before)

    def test_source_disposition_failure_retains_registered_copy(self):
        a=self.file(self.root/"selected.jpeg")
        original=a.read_bytes()
        p=self.select(a)
        @contextmanager
        def denied(path):
            with path.open("rb") as stream:
                def refuse():
                    raise PermissionError("source removal denied by fixture")
                yield stream,refuse
        with patch.object(importer,"locked_source",denied):
            result=importer.confirm(p["token"],True)
        self.assertEqual(result["moved"],[])
        self.assertEqual(len(result["retained"]),1)
        self.assertEqual(a.read_bytes(),original)
        self.assertEqual(Path(result["retained"][0]["destination"]).read_bytes(),original)
        with studio.db() as c:
            self.assertEqual(c.execute("select count(*) from art").fetchone()[0],1)

    def test_cross_volume_move(self):
        other=os.getenv("HUE_TEST_CROSS_VOLUME")
        if not other or Path(other).drive.lower()==self.root.drive.lower():
            self.skipTest("provide an isolated temp directory on another volume")
        with tempfile.TemporaryDirectory(dir=other) as remote:
            a=self.file(Path(remote)/"cross.png")
            raw=a.read_bytes()
            p=self.select(a)
            result=importer.confirm(p["token"],True)
            self.assertEqual(len(result["moved"]),1)
            self.assertFalse(a.exists())
            self.assertEqual(Path(result["moved"][0]["destination"]).read_bytes(),raw)

if __name__=="__main__":
    unittest.main()
