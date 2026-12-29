import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
import anima_cards
import workflow
import server
import studio
import delivery
import restore
import sqlite3
from contextlib import closing


def image(color):
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), color).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def config(spec):
    return {k: deepcopy(spec[k]) for k in ("name", "version", "values", "anima_layout")}


class AnimaCardTests(unittest.TestCase):
    def setUp(self):
        base = Path(r"D:\Codex\HueLoom\temp")
        temp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "input").mkdir()
        self.original = workflow.HOME
        (self.home / "mapping.json").write_bytes((self.original / "mapping.json").read_bytes())
        for module, key, value in [(workflow,"HOME",self.home),(server,"ROOT",self.home)]:
            ctx=patch.object(module,key,value);ctx.start();self.addCleanup(ctx.stop)
        self.client=TestClient(server.app,base_url="http://"+server.HOST)
        self.spec=workflow.catalog("Anima")
        self.source_hash=workflow.digest(workflow.source("Anima"))
        self.model="test-source.safetensors"

    def tearDown(self):
        self.assertEqual(workflow.digest(workflow.source("Anima")),self.source_hash)

    def post(self,op,payload,expected=200):
        r=self.client.post("/api/"+op,json=payload,headers={"X-HueLoom":"local"})
        self.assertEqual(r.status_code,expected,r.text[:250])
        return r.json()

    def edit(self,spec,action,**kwargs):
        with patch.object(server,"get",return_value=[self.model]):
            return self.post("anima-card-edit",{"action":action,"config":config(spec),"default_layout":spec["default_layout"],**kwargs})

    def test_add_remove_real_chain_both_variants_and_saved_history(self):
        # Use the real scanned source graph, but never submit any GPU job.
        original=workflow.compile_plan(config(self.spec),"fixture")
        result=self.edit(self.spec,"add",group=anima_cards.STYLE,file=self.model)
        key=result["changed"]; spec=result["catalog"]
        self.assertEqual(len(spec["cards"]),len(self.spec["cards"])+1)
        self.assertEqual(spec["display_order"][-1],key)
        self.assertEqual(workflow.catalog("Anima")["anima_layout"],spec["anima_layout"])
        current=config(spec); current["values"][key+"/enabled"]=True
        current["values"][key+"/trigger_words"]="fixture"
        for enabled in (True,False):
            current["values"]["reference/enabled"]=enabled
            plan=workflow.compile_plan(current,"fixture")
            self.assertEqual(plan["graph"][key]["inputs"]["lora_name"],self.model)
            self.assertTrue(plan["graph"][key]["inputs"]["enabled"])
            self.assertIn(self.model,[x["file"] for x in plan["summary"]["loras"]])
            self.assertIn(key,anima_cards._chain(plan["graph"],plan["graph"]["2131"]["inputs"]["main_triggers"][0]))
        # Existing scene cards remain linked; deletion truly removes API node.
        removed=self.edit(spec,"delete",id=key)["catalog"]
        self.assertEqual(len(removed["cards"]),len(self.spec["cards"]))
        self.assertNotIn(key,workflow.compile_plan(config(removed),"fixture")["graph"])
        self.assertIn(key,workflow.compile_plan(current,"fixture")["graph"])
        self.assertEqual(workflow.compile_plan(config(self.spec),"fixture")["graph"],original["graph"])

    def test_remove_original_head_middle_tail_and_add_aux(self):
        entry,nodes=workflow.mapping("Anima")
        real=entry["graph"]
        chain=anima_cards._chain(real,real["2131"]["inputs"]["main_triggers"][0])
        for candidate in (chain[0],chain[len(chain)//2],chain[-1]):
            layout={"added":[],"removed":[candidate],"order":[]}
            s=workflow.catalog("Anima",layout)
            plan=workflow.compile_plan(config(s),"fixture")
            actual=anima_cards._chain(plan["graph"],plan["graph"]["2131"]["inputs"]["main_triggers"][0])
            self.assertEqual(actual,[k for k in chain if k!=candidate])
        result=self.edit(self.spec,"add",group=anima_cards.AUX,file=self.model)
        key=result["changed"]; plan=workflow.compile_plan(config(result["catalog"]),"fixture")
        self.assertEqual(plan["graph"]["2131"]["inputs"]["main_triggers"][0],key)
        self.assertEqual(plan["graph"]["1269"]["inputs"]["lora_stack"][0],key)

    def test_order_does_not_change_api(self):
        ids=[c["id"] for c in self.spec["cards"] if c["group"]!="画风辅助" and not c["refine"]]
        result=self.edit(self.spec,"move",id=ids[0],target=ids[1],after=True)
        before=workflow.compile_plan(config(self.spec),"fixture")["graph"]
        after=workflow.compile_plan(config(result["catalog"]),"fixture")["graph"]
        self.assertEqual(before,after)

    def test_bad_model_and_stale_default_refused(self):
        with patch.object(server,"get",return_value=[self.model]):
            payload={"action":"add","config":config(self.spec),"default_layout":self.spec["default_layout"],"group":anima_cards.STYLE,"file":"bogus.safetensors"}
            self.post("anima-card-edit",payload,400)
        self.edit(self.spec,"add",group=anima_cards.STYLE,file=self.model)
        with patch.object(server,"get",return_value=[self.model]):
            payload["file"]=self.model
            self.post("anima-card-edit",payload,400)

    def test_reference_multi_upload_cover_replace_remove_and_validation(self):
        self.spec=self.edit(self.spec,"add",group=anima_cards.STYLE,file=self.model)["catalog"]
        key=self.spec["anima_layout"]["added"][0]["id"]
        c=config(self.spec)
        before=workflow.compile_plan(c,"fixture")["graph"]
        p={"config":c,"id":key,"action":"upload","expected":[],"images":[image("red"),image("blue")]}
        r=self.post("anima-card-refs",p);refs=r["refs"]
        self.assertEqual(len(refs),2)
        self.assertEqual(next(x for x in r["catalog"]["cards"] if x["id"]==key)["ref_profiles"][self.model],refs)
        self.assertEqual(self.client.get("/media/anima_cards/"+refs[0]).status_code,200)
        p.update(action="cover",expected=refs,target=refs[1],images=[])
        reordered=self.post("anima-card-refs",p)["refs"]
        self.assertEqual(reordered,refs[::-1])
        p.update(action="replace",expected=reordered,target=reordered[0],images=[image("green")])
        changed=self.post("anima-card-refs",p)["refs"]
        self.assertEqual(len(changed),2);self.assertNotEqual(changed[0],reordered[0])
        p.update(action="remove",expected=changed,target=changed[1],images=[])
        self.assertEqual(len(self.post("anima-card-refs",p)["refs"]),1)
        self.assertTrue((self.home/"input"/"anima_cards"/refs[0]).exists())
        p.update(action="upload",expected=[changed[0]],images=[image("white"),"not-base64"])
        self.post("anima-card-refs",p,400)
        s=workflow.catalog("Anima");self.assertEqual(next(x for x in s["cards"] if x["id"]==key)["ref_profiles"][self.model],[changed[0]])
        p.update(expected=[],images=[image("white")]);self.post("anima-card-refs",p,400)
        self.assertEqual(workflow.compile_plan(c,"fixture")["graph"],before)

    def test_gallery_refs_multi_import_and_originals_unchanged(self):
        spec=self.edit(self.spec,"add",group=anima_cards.STYLE,file=self.model)["catalog"]
        key=spec["anima_layout"]["added"][0]["id"]
        works=self.home/"works";works.mkdir()
        originals={}
        with patch.object(studio,"HOME",self.home), patch.object(studio,"DATABASE",self.home/"gallery.sqlite"), patch.object(studio,"WORKS",works), patch.object(delivery,"WORKS",works):
            studio.init(import_combos=False)
            for ident,color in [("art-one","red"),("art-two","blue")]:
                path=works/(ident+".png")
                raw=base64.b64decode(image(color));path.write_bytes(raw)
                originals[path]=raw
                with studio.db() as c:
                    c.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,"fixture-job",str(path),"待验收",len(raw),"{}","fixture",studio.now()))
            p={"config":config(spec),"id":key,"action":"upload","expected":[],"gallery_ids":["art-one","missing"]}
            self.post("anima-card-refs",p,400)
            self.assertEqual(anima_cards.read_refs(self.home),{})
            p["gallery_ids"]=["art-one","art-one"];self.post("anima-card-refs",p,400)
            p["gallery_ids"]=["art-one","art-two"]
            result=self.post("anima-card-refs",p)
            self.assertEqual(len(result["refs"]),2)
            for path,raw in originals.items():self.assertEqual(path.read_bytes(),raw)
            self.assertEqual({(self.home/"input"/"anima_cards"/name).read_bytes() for name in result["refs"]},set(originals.values()))

    def test_backup_sidecar_restores_layout_and_refs(self):
        spec=self.edit(self.spec,"add",group=anima_cards.STYLE,file=self.model)["catalog"]
        key=spec["anima_layout"]["added"][0]["id"]
        self.post("anima-card-refs",{"config":config(spec),"id":key,"action":"upload","expected":[],"images":[image("blue")]})
        db=self.home/"studio.sqlite"
        with closing(sqlite3.connect(db)) as c:
            c.execute("create table jobs(state text)")
            c.commit()
        with patch.object(delivery,"HOME",self.home), patch.object(delivery,"DATABASE",db), patch.object(restore,"HOME",self.home):
            snapshot=Path(delivery.backup())
            self.assertTrue(snapshot.with_suffix(".anima-cards.json").exists())
            destination=self.home/"restored"
            restore.recover(snapshot,destination)
        for name in ("anima-card-layout.json","anima-card-references.json"):
            self.assertEqual(json.loads((destination/name).read_text(encoding="utf8")),json.loads((self.home/name).read_text(encoding="utf8")))


if __name__ == "__main__":
    unittest.main()
