"""Isolated worker contract; no real GPU or production data."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
from PIL import Image
from fastapi.testclient import TestClient

import delivery
import douyin_prep as prep
import douyin_upscale as up
import server
import studio


class PublicationUpscaleTest(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.root=Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp")))
        self.works=self.root/"works";self.works.mkdir()
        self.output=self.root/"comfy-output";self.output.mkdir()
        self.stack.enter_context(patch.multiple(studio, HOME=self.root,WORKS=self.works,DATABASE=self.root/"db.sqlite"))
        self.stack.enter_context(patch.object(delivery,"WORKS",self.works))
        self.stack.enter_context(patch.object(server,"get",side_effect=lambda p:[up.MODEL] if p=="/models/upscale_models" else (_ for _ in ()).throw(AssertionError(p))))
        studio.init(False)
        self.client=TestClient(server.app,base_url="http://"+server.HOST)
        self.headers={"X-HueLoom":"local"}
        self.a=self.art("a","pink")
        self.b=self.art("b","blue")
        self.raw={p:Path(p).read_bytes() for p in (self.a["path"],self.b["path"])}

    def art(self,ident,color):
        path=self.works/(ident+".png")
        Image.new("RGB",(120,80),color).save(path)
        stamp=studio.now()
        with studio.db() as c:
            c.execute("insert into jobs values(?,?,?,?,?,?,?)",(ident,"外部导入",studio.encode(dict(external_import=True,title=ident,group="Fixture",date="2027-01-02")),None,None,"",stamp))
            c.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,ident,str(path),"保留",path.stat().st_size,"{}",studio.digest(path),stamp))
            return dict(c.execute("select * from art where id=?",(ident,)).fetchone())

    def fields(self, arts, cuts=None):
        f=dict(title="原稿标题",body="文字与正文",tags="#测试",images=[x["id"] for x in arts],
               hashes={x["id"]:x["hash"] for x in arts},cover=arts[-1]["id"],ratio="原图")
        if cuts:f["cuts"]=cuts
        return f

    def api(self, action, status=200, **fields):
        r=self.client.post("/api/douyin",json=dict(action=action,**fields),headers=self.headers)
        self.assertEqual(r.status_code,status,r.text)
        return r.json()

    def start(self, f, version=None, ident="c"*32):
        return self.api("upscale-start",request_id=ident,version=version or [None,0],fields=f)

    def tick(self, responses, post=None):
        def get(endpoint):
            if endpoint=="/system_stats":return {"system":{"argv":["--output-directory",str(self.output)],"ram_free":100}}
            return responses[endpoint]
        with patch.object(studio,"get",side_effect=get),patch.object(studio.requests,"post",side_effect=post) as send:
            self.assertTrue(studio.tick())
            return send

    def finish(self, task, size=(240,160), fail=False):
        key=task["id"];remote="remote-"+key
        class Response:
            ok=True
            def json(self):return {"prompt_id":remote}
        submitted=self.tick({},post=lambda *a,**k:Response())
        graph=submitted.call_args.kwargs["json"]["prompt"]
        self.assertEqual(graph["900102"]["inputs"]["model_name"],up.MODEL)
        self.assertEqual(graph["900105"]["inputs"],dict(image=["900103",0],width=240,height=160,crop="disabled",upscale_method="lanczos"))
        folder=self.output/"HueLoom"/key
        self.assertTrue((folder/"input.png").is_file())
        with Image.open(folder/"input.png") as im:self.assertEqual(im.size,(120,80))
        output=folder/"result.png";Image.new("RGB",size,"purple").save(output)
        result=dict(status=dict(completed=True,status_str="error" if fail else "success",messages=[]),
                    outputs={"900104":{"images":[dict(filename="result.png",type="output",subfolder="HueLoom/"+key)]}})
        self.tick({"/history/"+remote:{remote:result}})

    def read(self, v):
        with studio.db() as c:return studio.record(c,*v)["data"]
    def assert_originals(self):
        for p,raw in self.raw.items():self.assertEqual(Path(p).read_bytes(),raw)

    def test_split_draft_preserves_geometry_and_old_version(self):
        f=self.fields([self.a],dict(images=["右","全图","左"],cover="左",split=40))
        v=self.api("save",version=[None,0],fields=f)
        task=self.start(f,v)
        self.assertEqual(task["total"],1)
        self.assertEqual(self.start(f,v)["jobs"],task["jobs"])
        self.assertEqual(self.read(v)["images"],["a"])
        self.finish(task["jobs"][0])
        result=self.api("upscale-status",request_id=task["id"])
        self.assertEqual(result["state"],"完成")
        self.assertEqual(result["version"],[v[0],v[1]+1])
        final=self.read(result["version"])
        self.assertEqual(final["cuts"],f["cuts"])
        self.assertEqual(final["title"],f["title"])
        self.assertEqual(final["body"],f["body"])
        self.assertEqual(final["tags"],f["tags"])
        self.assertNotEqual(final["images"],["a"])
        self.assertEqual(final["cover"],final["images"][0])
        with studio.db() as c:
            paths=prep.sources(c,final)
            new=paths[0]
            with Image.open(new) as im:self.assertEqual(im.size,(240,160))
            for part,size in (("右",(144,160)),("全图",(240,160)),("左",(96,160))):
                dest=self.root/(part+".jpg")
                prep.export_image(new,final["hashes"][final["images"][0]],None,dest,part,40)
                with Image.open(dest) as im:self.assertEqual(im.size,size)
        self.assert_originals()
        self.assertEqual(self.read(v)["images"],["a"])
        self.assertFalse((self.output/"HueLoom"/task["jobs"][0]["id"]/"input.png").exists())

    def test_multiple_originals_and_atomic_finalization(self):
        f=self.fields([self.b,self.a])
        other=self.api("save",version=[None,0],fields=self.fields([self.b]))
        task=self.start(f)
        self.finish(task["jobs"][0])
        pending=self.api("upscale-status",request_id=task["id"])
        self.assertEqual(pending["done"],1)
        self.assertIsNone(pending["version"])
        self.finish(task["jobs"][1])
        result=self.api("upscale-status",request_id=task["id"])
        final=self.read(result["version"])
        self.assertEqual(result["version"][1],2)
        original=self.read([result["version"][0],1])
        self.assertEqual(original["images"],["b","a"])
        self.assertEqual(final["images"],[x["id"]+"-900104-0" for x in task["jobs"]])
        self.assertEqual(final["cover"],final["images"][1])
        self.assertEqual(self.read(other)["images"],["b"])
        self.assert_originals()

    def test_failure_wrong_dimensions_and_concurrent_revision(self):
        for i,mode in enumerate(("wrong-size","revision")):
            with self.subTest(mode=mode):
                f=self.fields([self.a])
                old=self.api("save",version=[None,0],fields=f)
                task=self.start(f,old,ident=str(i+1)*32)
                if mode=="revision":
                    latest=self.api("save",version=old,fields=dict(f,body="另一个版本"))
                else:latest=old
                self.finish(task["jobs"][0],size=(1,1) if mode=="wrong-size" else (240,160))
                result=self.api("upscale-status",request_id=task["id"])
                self.assertEqual(result["state"],"失败")
                self.assertIsNone(result["version"])
                self.assertEqual(self.read(latest)["images"],["a"])
        self.assert_originals()

    def test_cancel_preserves_and_stale_hash_refused(self):
        f=self.fields([self.a,self.b])
        task=self.start(f)
        cancel=self.api("upscale-cancel",request_id=task["id"])
        self.assertEqual(cancel["state"],"取消")
        self.assertTrue(all(x["state"]=="取消" for x in cancel["jobs"]))
        self.assert_originals()
        f["hashes"]["a"]="bad"
        self.api("upscale-start",status=400,request_id="d"*32,version=[None,0],fields=f)

    def test_failed_member_does_not_pause_unrelated_jobs(self):
        task=self.start(self.fields([self.a,self.b]))
        with studio.db() as c:
            stamp=studio.now()
            c.execute("insert into jobs values(?,?,?,?,?,?,?)",("unrelated","排队","{}",stamp,None,"",stamp))
        self.finish(task["jobs"][0],fail=True)
        result=self.api("upscale-status",request_id=task["id"])
        self.assertEqual(result["state"],"失败")
        self.assertEqual([j["state"] for j in result["jobs"]],["失败","取消"])
        with studio.db() as c:
            self.assertEqual(c.execute("select state from jobs where id='unrelated'").fetchone()[0],"排队")
            self.assertEqual(c.execute("select count(*) from records where kind=?",(prep.POST,)).fetchone()[0],0)
        self.assert_originals()

    def test_second_revision_failure_rolls_back_original_snapshot(self):
        task=self.start(self.fields([self.a]))
        save=studio.save
        count=0
        def fail_second(*args,**kwargs):
            nonlocal count
            count+=1
            if count==2:raise ValueError("synthetic revision commit failure")
            return save(*args,**kwargs)
        with patch.object(studio,"save",side_effect=fail_second):
            self.finish(task["jobs"][0])
        result=self.api("upscale-status",request_id=task["id"])
        self.assertEqual(result["state"],"失败")
        self.assertIsNone(result["version"])
        with studio.db() as c:
            self.assertEqual(c.execute("select count(*) from records where kind=?",(prep.POST,)).fetchone()[0],0)
        self.assert_originals()

if __name__=="__main__":unittest.main()
