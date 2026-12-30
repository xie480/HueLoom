"""Test overwrite only through frozen plans and the real worker archive boundary."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from fastapi.testclient import TestClient

import delivery
import server
import studio
from workflow import PRE_UPSCALE_SAVER, catalog, compile_plan


class UpscaleOverwriteTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp")))
        for module in (studio, delivery):
            for name,path in dict(DATABASE=self.root/"studio.sqlite", WORKS=self.root/"works", HOME=self.root).items():
                self.stack.enter_context(patch.object(module, name, path))
        studio.init(import_combos=False)
        self.client = TestClient(server.app, base_url="http://" + server.HOST)
        self.headers = {"X-HueLoom":"local"}
        self.config = catalog("Anima")
        for name in ("groups","cards","presets","profile"):
            self.config.pop(name)
        self.config["values"]["2189/switch"] = False

    def archive_refs(self, key, savers, corrupt=None):
        folder = self.root/"HueLoom"/key
        folder.mkdir(parents=True, exist_ok=True)
        outputs = {}
        for saver, size in savers.items():
            filename = saver+".png"
            if saver == corrupt:
                (folder/filename).write_bytes(b"corrupt")
            else:
                Image.new("RGB", size, "blue").save(folder/filename)
            outputs[saver] = {"images":[{"filename":filename,"type":"output","subfolder":"HueLoom/"+key}]}
        return {"outputs":outputs,"status":{"completed":True,"status_str":"success","messages":[]}}

    def fixture(self):
        with studio.db() as c:
            key, plan = studio.prepare(c, self.config, "Original")
            studio.archive(c,key,plan,self.archive_refs(key,{"775":(16,16)}),self.root)
            return dict(c.execute("select * from art where job=?",(key,)).fetchone())

    def generate(self, overwrite):
        config = deepcopy(self.config)
        config["values"]["2189/switch"] = True
        config["overwrite_upscale"] = overwrite
        response = self.client.post("/api/generate",json={"config":config,"confirmed":True},headers=self.headers)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()[0]["id"]

    def finish(self, key, result, cancelled=False):
        with studio.db() as c:
            c.execute("update jobs set state=?,remote='remote' where id=?",("取消中" if cancelled else "运行",key))
        get = [{"system":{"argv":["--output-directory",str(self.root)]}},{"remote":result}]
        with patch.object(studio,"get",side_effect=get), patch.object(studio.requests,"post") as post:
            post.return_value.json.return_value={"cancelled":False}
            self.assertTrue(studio.tick())
        with studio.db() as c:
            rows = [dict(r) for r in c.execute("select * from art where job=? order by id",(key,))]
            job = dict(c.execute("select * from jobs where id=?",(key,)).fetchone())
        return rows,job

    def test_final_saver_and_frozen_overwrite(self):
        self.assertNotIn(PRE_UPSCALE_SAVER,compile_plan(self.config,"test")["graph"])
        config = deepcopy(self.config)
        config["values"]["2189/switch"] = True
        config["overwrite_upscale"] = True
        plan = compile_plan(config,"test")
        self.assertEqual(plan["graph"][PRE_UPSCALE_SAVER]["inputs"]["images"],plan["graph"]["2189"]["inputs"]["on_false"])
        self.assertEqual(plan["graph"]["775"]["inputs"]["images"],["2189",0])
        config["overwrite_upscale"] = False
        self.assertIs(plan["summary"]["overwrite_upscale"],True)

    def test_auto_keep_overwrite_cancel_and_corrupt(self):
        unrelated = self.fixture()
        for overwrite,cancelled,corrupt,n in [(False,False,None,2),(True,False,None,1),(True,True,None,2),(True,False,"775",2)]:
            with self.subTest(overwrite=overwrite,cancelled=cancelled,corrupt=corrupt):
                key = self.generate(overwrite)
                rows,job = self.finish(key,self.archive_refs(key,{PRE_UPSCALE_SAVER:(16,16),"775":(32,32)},corrupt),cancelled)
                self.assertEqual(job["state"],"完成")
                self.assertEqual(len(rows),n)
                for row in rows:
                    self.assertTrue(Path(row["path"]).is_file())
                if n == 1:
                    self.assertIn("-775-",rows[0]["id"])
                if corrupt:
                    self.assertIn("覆盖",job["detail"])
                self.assertTrue(Path(unrelated["path"]).is_file())

    def test_standalone_overwrite_keep_and_shared(self):
        for overwrite,linked,expected in [(False,False,True),(True,False,False),(True,True,True)]:
            with self.subTest(overwrite=overwrite,linked=linked):
                original = self.fixture()
                response = self.client.post("/api/upscale",json={"id":original["id"],"overwrite":overwrite},headers=self.headers)
                self.assertEqual(response.status_code,200,response.text)
                key = response.json()[0]["id"]
                with studio.db() as c:
                    studio.transition(c,key,"确认生成")
                root_link=self.root/("linked-"+key+".png")
                if linked: root_link.hardlink_to(Path(original["path"]))
                rows,job=self.finish(key,self.archive_refs(key,{"900104":(32,32)}))
                self.assertEqual(job["state"],"完成")
                self.assertEqual(len(rows),1)
                self.assertEqual(Path(original["path"]).exists(),expected)
                if linked:self.assertIn("覆盖",job["detail"])

    def test_reject_nonboolean_and_disabled_switch(self):
        original = self.fixture()
        response=self.client.post("/api/upscale",json={"id":original["id"],"overwrite":"true"},headers=self.headers)
        self.assertEqual(response.status_code,400)
        config=deepcopy(self.config)
        config["overwrite_upscale"]=True
        response=self.client.post("/api/generate",json={"config":config,"confirmed":True},headers=self.headers)
        self.assertEqual(response.status_code,400)


if __name__ == "__main__":
    unittest.main()
