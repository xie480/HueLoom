import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
import delivery
import server
import studio


def image(color):
    buf = io.BytesIO()
    Image.new("RGB", (24, 24), color).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


class ComboPreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "input" / "anima_combo_examples"
        self.folder.mkdir(parents=True)
        self.works = self.root / "works"
        self.works.mkdir()
        for mod, attr, value in [
            (server, "ROOT", self.root), (studio, "HOME", self.root),
            (studio, "DATABASE", self.root / "studio.sqlite"), (studio, "WORKS", self.works),
            (delivery, "WORKS", self.works),
        ]:
            ctx = patch.object(mod, attr, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        studio.init(import_combos=False)
        self.client = TestClient(server.app, base_url="http://" + server.HOST)
        self.original = self.folder / "legacy.png"
        self.original.write_bytes(base64.b64decode(image("black")))
        self.legacy = {"name":"Locked", "cards":[], "refs":[{"file":"legacy.png","evidence":{"old":1}}]}
        self.full = {"name":"Complete", "config":{"name":"Krea2","values":{}}}
        with studio.db() as c:
            for key, kind, data in [("locked","lora",self.legacy),("complete","full",self.full),
                                    ("topic","topic",{"name":"Topic"})]:
                c.execute("insert into records values(?,1,?,?,?)", (key,kind,studio.encode(data),studio.now()))

    def post(self, op, data, status=200):
        response = self.client.post("/api/"+op,json=data,headers={"X-HueLoom":"local"})
        self.assertEqual(response.status_code,status,response.text[:220])
        return response.json()

    def modify(self, key, action, expected, target=None, images=None, status=200, rev=1, **extra):
        data=dict(id=key,rev=rev,action=action,expected=expected,target=target,**extra)
        if images is not None:
            data["images"]=images
        return self.post("combo-refs",data,status)

    def state(self,key,rev=1):
        return next(x for x in self.post("state",{})["records"] if x["id"]==key and x["rev"]==rev)

    def test_existing_upload_cover_replace_remove_and_explicit_empty(self):
        before=self.original.read_bytes()
        self.assertEqual(self.state("locked")["refs"],["legacy.png"])
        uploaded=self.modify("locked","upload",["legacy.png"],images=[image("red"),image("blue")])["refs"]
        self.assertEqual(len(uploaded),3)
        self.assertEqual(self.state("locked")["refs"],uploaded)
        self.assertEqual(self.client.get("/media/anima_combo_examples/"+uploaded[1]).content,base64.b64decode(image("red")))
        ordered=self.modify("locked","cover",uploaded,target=uploaded[2])["refs"]
        self.assertEqual(ordered,[uploaded[2],*uploaded[:2]])
        replaced=self.modify("locked","replace",ordered,target="legacy.png",images=[image("green")])["refs"]
        self.assertEqual(len(replaced),3)
        self.assertNotIn("legacy.png",replaced)
        while replaced:
            replaced=self.modify("locked","remove",replaced,target=replaced[0])["refs"]
        self.assertTrue(self.state("locked")["refs_custom"])
        self.assertEqual(self.state("locked")["refs"],[])
        self.assertEqual(self.original.read_bytes(),before)
        self.assertTrue((self.folder/uploaded[1]).is_file())
        with studio.db() as c:
            self.assertEqual(studio.record(c,"locked",1)["data"],self.legacy)
            self.assertEqual(c.execute("select count(*) from records").fetchone()[0],3)
        self.assertEqual(self.state("complete")["refs"],[])

    def test_gallery_and_validation_and_version_inheritance(self):
        art=self.works/"gallery.png"
        raw=base64.b64decode(image("orange"));art.write_bytes(raw)
        with studio.db() as c:
            c.execute("insert into art values(?,?,?,?,?,?,?,?)",("gallery","job",str(art),"\u5f85\u9a8c\u6536",len(raw),"{}","fixture",studio.now()))
        self.modify("complete","upload",[],gallery_ids=["missing"],status=400)
        self.modify("complete","upload",[],images=[image("red"),"not-base64"],status=400)
        self.assertFalse(self.state("complete")["refs_custom"])
        self.modify("topic","upload",[],images=[image("red")],status=400)
        refs=self.modify("complete","upload",[],gallery_ids=["gallery"])["refs"]
        self.assertEqual(len(refs),1)
        self.assertEqual((self.folder/refs[0]).read_bytes(),raw)
        self.assertEqual(art.read_bytes(),raw)
        self.modify("complete","upload",[],images=[image("red")],status=400)
        with studio.db() as c:
            self.assertEqual(studio.record(c,"complete",1)["data"],self.full)
            c.execute("insert into records values('complete',2,'full',?,?)",
                      (studio.encode({**self.full,"name":"Renamed"}),studio.now()))
        self.assertEqual(self.state("complete",2)["refs"],refs)
        self.assertEqual(self.state("complete",1)["refs"],[])
        self.modify("complete","remove",refs,target=refs[0],status=400,rev=1)
        self.assertEqual(self.modify("complete","remove",refs,target=refs[0],rev=2)["refs"],[])
        studio.init(import_combos=False)
        self.assertEqual(self.state("complete",2)["refs"],[])
        self.assertTrue(self.state("complete",2)["refs_custom"])
        self.assertEqual(art.read_bytes(),raw)


if __name__ == "__main__":
    unittest.main()
