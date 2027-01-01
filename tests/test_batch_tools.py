"""Scoped batch operations, independently frozen presets, synthetic files only."""
import copy,io,json,os,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from PIL import Image
import batch_tools,server,studio,workflow

class BatchToolsTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=os.environ["HUE_TEST_ROOT"])
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name); self.works=root/"works";self.works.mkdir()
        for key,value in dict(HOME=root,DATABASE=root/"studio.sqlite",WORKS=self.works).items():
            guard=patch.object(studio,key,value);guard.start();self.addCleanup(guard.stop)
        studio.init(False)
        self.inventory=set()
        guard=patch.object(server,'get',side_effect=lambda endpoint: sorted(self.inventory) if endpoint=='/models/loras' else self.fail('Unexpected network access'))
        guard.start();self.addCleanup(guard.stop)
        self.client=TestClient(server.app,base_url="http://"+server.HOST)
        self.headers={"X-HueLoom":"local"}
    def call(self,op,data=None,status=200):
        r=self.client.post("/api/"+op,json=data or {},headers=self.headers)
        self.assertEqual(r.status_code,status,r.text)
        return r.json()
    def config(self,name="Anima"):
        cfg=workflow.catalog(name)
        for k in ("groups","cards","presets","profile"):cfg.pop(k,None)
        cfg["seed_modes"]={k:"random" for k in workflow.SEEDS[name]}
        if name=="Anima":
            cfg["values"]["2151:1/value"]=True
            cfg["values"]["2151:2/value"]="baseline positive"
            cfg["values"]["2151:3/value"]="baseline negative"
            cfg["positive_slots"]=[dict(name="extra",enabled=True,text="slot extra",collapsed=False)]
        else:
            cfg["values"]["537/value"]="baseline Krea positive"
            cfg["values"]["539/value"]="baseline Krea negative"
            cfg["seed_modes"][workflow.SEEDS[name][-1]]="custom"
            cfg["values"][workflow.SEEDS[name][-1]]=98765
        return cfg
    def combos(self,name):
        cfg=self.config(name);layoutkey="anima_layout" if name=="Anima" else "krea_layout"
        spec=workflow.catalog(name,cfg[layoutkey]); card=next(x for x in spec["cards"] if not x["refine"])
        filekey="/lora_name" if name=="Anima" else "/lora";flag="/enabled" if name=="Anima" else "/on"
        file=spec["values"][card["id"]+filekey]
        self.inventory.add(file)
        with studio.db() as c:
            a=studio.save(c,"lora",dict(name="组合甲",workflow=name,cards=[dict(id=card["id"],file=file,strength=.35,trigger="trigger_a",enabled=True)]))
            full=copy.deepcopy(cfg)
            for x in spec["cards"]: full["values"][x["id"]+flag]=False
            full["values"][card["id"]+flag]=True
            full["values"][card["id"]+"/strength"]=.75
            full["values"][card["id"]+"/trigger_words"]="trigger_b"
            if name=="Anima":full["values"]["2151:2/value"]="old must not leak"
            else:full["values"]["537/value"]="old must not leak"
            b=studio.save(c,"full",dict(name="组合乙",config=full))
        return a,b
    def test_presets_repeat_order_and_freeze_current_config(self):
        for name in ("Anima","Krea2"):
            a,b=self.combos(name)
            cfg=self.config(name)
            preset=self.call("batch-preset-save",dict(workflow=name,expected_rev=0,enabled=True,refs=[b,a,b]))
            self.assertEqual(preset["refs"],[b,a,b])
            request=dict(request_id=uuid.uuid4().hex,rev=1,confirmed=True,
                         payload=dict(config=cfg,count=1,title="合成预定",scenes=[]))
            result=self.call("batch-preset-generate",request)
            self.assertEqual(self.call("batch-preset-generate",request),result)
            plans=[self.call("job",dict(id=r["id"])) for r in result]
            self.assertEqual([p["preset_combo"]["id"] for p in plans],[b[0],a[0],b[0]])
            self.assertEqual([p["summary"]["loras"][0]["strength"] for p in plans],[.75,.35,.75])
            for p in plans:
                self.assertIn("baseline",p["summary"]["positive"])
                self.assertNotIn("old must not leak",p["summary"]["positive"])
                self.assertIn("negative",p["summary"]["negative"])
                if name=="Anima": self.assertIn("slot extra",p["summary"]["positive"])
                else: self.assertEqual(p["summary"]["seeds"][-1],98765)
            self.assertEqual(len({p["summary"]["seeds"][0] for p in plans}),3)
            # Change only the next run's baseline. Old plans remain byte-for-byte frozen.
            new=copy.deepcopy(request);new["request_id"]=uuid.uuid4().hex
            key="2151:2/value" if name=="Anima" else "537/value"
            new["payload"]["config"]["values"][key]="new prompt"
            new_result=self.call("batch-preset-generate",new)
            self.assertTrue(all("new prompt" in self.call("job",dict(id=r["id"]))["summary"]["positive"] for r in new_result))
            self.assertEqual([self.call("job",dict(id=r["id"])) for r in result],plans)
            self.assertEqual(self.call("state")["batch_presets"][name],preset)
            self.call("batch-preset-save",dict(workflow=name,expected_rev=0,enabled=False,refs=[]),400)
            self.call("batch-preset-save",dict(workflow=name,expected_rev=1,enabled=False,refs=[a,b]))
    def test_preset_trial_only_first_entry_idempotent_and_isolated(self):
        for name in ("Anima","Krea2"):
            a,b=self.combos(name)
            spec=workflow.catalog(name)
            cfg=self.config(name)
            flag="/enabled" if name=="Anima" else "/on"
            filekey="/lora_name" if name=="Anima" else "/lora"
            card=next(x for x in spec["cards"] if not x["refine"])
            file=spec["values"][card["id"]+filekey]
            model=next(p["model"] for p in spec["presets"] if not p["disable_turbo_lora"]) if name=="Anima" else None
            combos=[dict(kind="combo",ref=b,model=model),dict(kind="combo",ref=a,model=model)]
            single=dict(kind="lora",id=card["id"],file=file,strength=.53,trigger="trial_trigger",model=model,label="single trial")
            first_entries=[combos[0],single]
            if name=="Anima":
                checkpoint=next(p["model"] for p in spec["presets"] if p["model"]!=model)
                first_entries.append(dict(kind="checkpoint",model=checkpoint))
            for ref in first_entries:
                queue=self.call("batch-preset-manage",dict(workflow=name,action="save",name="trial-"+ref["kind"],refs=[ref,combos[1]],activate=True))
                baseline=self.call("state")["batch_preset_catalog"][name]
                with studio.db() as c:
                    before=list(c.execute("select * from generation_snapshots"))
                payload=dict(config=copy.deepcopy(cfg),count=7,scenes=["must not override current prompt"],title="trial")
                req=dict(request_id=uuid.uuid4().hex,confirmed=True,rev=queue["rev"],queue_id=queue["id"],payload=payload)
                self.call("batch-preset-trial",dict(req,confirmed=False),400)
                self.call("batch-preset-trial",dict(req,rev=queue["rev"]+1),400)
                result=self.call("batch-preset-trial",req)
                self.assertEqual(len(result),1)
                self.assertEqual(self.call("batch-preset-trial",req),result)
                self.call("batch-preset-generate",req,400)
                plan=self.call("job",dict(id=result[0]["id"]))
                self.assertTrue(plan["preset_trial"])
                self.assertEqual(plan["batch"],req["request_id"])
                self.assertNotIn("queue_snapshot",plan)
                self.assertEqual(plan["preset_combo"]["kind"],ref["kind"])
                self.assertIn("baseline",plan["summary"]["positive"])
                self.assertNotIn("must not override",plan["summary"]["positive"])
                self.assertNotIn("old must not leak",plan["summary"]["positive"])
                if name=="Anima":
                    self.assertIn("slot extra",plan["summary"]["positive"])
                    self.assertEqual(plan["config"]["values"]["2151:3/value"],cfg["values"]["2151:3/value"])
                    self.assertEqual(plan["summary"]["model"],ref["model"])
                    self.assertEqual(plan["graph"]["1736:1987"]["inputs"]["batch_size"],1)
                else:
                    self.assertEqual(plan["summary"]["seeds"][-1],98765)
                    self.assertEqual(plan["graph"]["508"]["inputs"]["batch_size"],1)
                if ref["kind"]=="checkpoint":
                    self.assertEqual(plan["summary"]["loras"],[])
                else:
                    self.assertEqual(len(plan["summary"]["loras"]),1)
                    self.assertEqual(plan["summary"]["loras"][0]["strength"],.75 if ref["kind"]=="combo" else .53)
                    self.assertIn("trigger_b" if ref["kind"]=="combo" else "trial_trigger",
                                  plan["summary"]["positive"])
                self.assertEqual(self.call("state")["batch_preset_catalog"][name],baseline)
                self.assertEqual(payload["config"],cfg)
                with studio.db() as c:
                    self.assertEqual([tuple(r) for r in c.execute("select * from generation_snapshots")],[tuple(r) for r in before])
                    self.assertEqual(c.execute("select state from jobs where id=?",(result[0]["id"],)).fetchone()[0],"排队")
            # A snapshot created in another tab is neither consumed nor changed.
            staged=self.call("queue-stage",dict(request_id=uuid.uuid4().hex,config=cfg,count=1,scenes=[],title="pending"))
            pending=self.call("state")["generation_queue"]
            nextreq=dict(req,request_id=uuid.uuid4().hex)
            self.call("batch-preset-trial",nextreq,400)
            self.assertEqual(self.call("state")["generation_queue"],pending)
            self.call("queue-remove",dict(id=staged["id"],token=pending[0]["token"],confirmed=True))
            self.call("batch-preset-manage",dict(workflow=name,action="select",id=None))
            self.call("batch-preset-trial",nextreq,400)

    def test_named_queues_legacy_list_and_selected_version_isolation(self):
        a,b=self.combos("Anima")
        legacy=self.call("batch-preset-save",dict(workflow="Anima",expected_rev=0,enabled=True,refs=[a]))
        data=dict(workflow="Anima",action="save",id=None,name="A",refs=[b])
        one=self.call("batch-preset-manage",data)
        two=self.call("batch-preset-manage",dict(data,name="B",refs=[a,b]))
        self.call("batch-preset-manage",dict(data,name="a"),400)
        self.assertEqual(self.call("state")["batch_presets"]["Anima"],legacy)
        cat=self.call("state")["batch_preset_catalog"]["Anima"]
        self.assertEqual([x["id"] for x in cat["items"]],["legacy",one["id"],two["id"]])
        self.assertEqual(cat["active"],"legacy")
        self.call("batch-preset-manage",dict(workflow="Krea2",action="select",id=one["id"],expected_rev=1),400)
        self.call("batch-preset-manage",dict(workflow="Anima",action="select",id=one["id"],expected_rev=1))
        req=dict(request_id=uuid.uuid4().hex,rev=1,queue_id=two["id"],confirmed=True,payload=dict(config=self.config(),count=1,scenes=[]))
        self.call("batch-preset-generate",req,400)
        req["queue_id"]=one["id"]
        generated=self.call("batch-preset-generate",req)
        self.assertEqual(self.call("job",dict(id=generated[0]["id"]))["preset_combo"]["id"],b[0])
        self.call("batch-preset-manage",dict(data,id=one["id"],expected_rev=0),400)
        self.call("batch-preset-manage",dict(workflow="Anima",action="delete",id=one["id"],expected_rev=1),400)
        self.call("batch-preset-manage",dict(workflow="Anima",action="delete",id=one["id"],expected_rev=1,confirmed=True))
        cat=self.call("state")["batch_preset_catalog"]["Anima"]
        self.assertEqual(cat["active"],None)
        self.assertEqual([x["id"] for x in cat["items"]],["legacy",two["id"]])
        self.assertEqual(len(self.call("state")["jobs"]),1)
        self.assertEqual(self.call("state")["batch_preset_catalog"]["Krea2"],dict(items=[],active=None))

    def test_missing_and_incompatible_preset_and_existing_drafts(self):
        a,b=self.combos("Anima")
        k,_=self.combos("Krea2")
        self.call("batch-preset-save",dict(workflow="Anima",expected_rev=0,enabled=True,refs=[k]),400)
        self.call("batch-preset-save",dict(workflow="Anima",expected_rev=0,enabled=True,refs=[a,b]))
        cfg=self.config()
        req=dict(request_id=uuid.uuid4().hex,rev=1,confirmed=True,payload=dict(config=cfg,count=1,scenes=[]))
        self.call("queue-stage",dict(req["payload"],request_id=uuid.uuid4().hex))
        self.call("batch-preset-generate",req,400)
        rows=self.call("state")["generation_queue"]
        self.call("queue-clear",dict(ids=[x["id"] for x in rows],tokens=[x["token"] for x in rows],confirmed=True))
        self.call("delete-combo",dict(id=a[0],rev=a[1],confirmed=True))
        self.call("batch-preset-generate",req,400)
        self.assertEqual(self.call("state")["jobs"],[])
        self.assertEqual(self.call("state")["generation_queue"],[])
    def test_exact_inventory_keys_rollback_after_valid_first_group(self):
        a,b=self.combos("Anima")
        spec=workflow.catalog("Anima")
        card=next(x for x in spec["cards"] if not x["refine"])
        missing="nested\\renamed.safetensors"
        with studio.db() as c:
            bad=studio.save(c,"lora",dict(name="缺失模型组",workflow="Anima",
                cards=[dict(id=card["id"],file=missing,strength=.8,trigger="bad",enabled=True)]))
        self.inventory.add("renamed.safetensors")
        self.call("batch-preset-save",dict(workflow="Anima",expected_rev=0,enabled=True,refs=[a,bad,b]))
        req=dict(request_id=uuid.uuid4().hex,rev=1,confirmed=True,payload=dict(config=self.config(),count=1,scenes=[]))
        error=self.call("batch-preset-generate",req,400)
        self.assertIn(missing,error["error"])
        self.assertIn("缺失模型组",error["error"])
        self.assertEqual(self.call("state")["jobs"],[])
        self.assertEqual(self.call("state")["generation_queue"],[])
        with studio.db() as c:
            self.assertEqual(c.execute("select count(*) from generation_snapshots").fetchone()[0],0)
        self.inventory.add(missing)
        result=self.call("batch-preset-generate",req)
        self.assertEqual(len(result),3)
        self.assertEqual(self.call("job",dict(id=result[1]["id"]))["summary"]["loras"][0]["file"],missing)
    def test_seed_default_custom_reference_and_failed_job_isolation(self):
        a,b=self.combos("Anima")
        self.call("batch-preset-save",dict(workflow="Anima",expected_rev=0,enabled=True,refs=[a,b]))
        cfg=self.config()
        cfg["values"]["reference/enabled"]=True
        input_root=self.works.parent/"fake-comfy"
        (input_root/"input").mkdir(parents=True)
        refs=[]
        with patch.object(server,"ROOT",input_root):
            for color in ("red","blue"):
                buf=io.BytesIO();Image.new("RGB",(8,8),color).save(buf,format="PNG")
                raw=buf.getvalue()
                response=self.client.post("/reference",content=raw,headers=self.headers)
                self.assertEqual(response.status_code,200)
                refs.append((response.json()["image"],raw))
        self.assertNotEqual(refs[0][0],refs[1][0])
        for path,raw in refs:
            self.assertEqual((input_root/"input"/path).read_bytes(),raw)
        cfg["values"]["1744/image"]=refs[0][0]
        cfg["values"]["2117/image"]=refs[1][0]
        seed=workflow.SEEDS["Anima"][0]
        default=workflow.catalog("Anima")["values"][seed]
        for mode,value in (("default",default),("custom",123456),("random",None)):
            cfg["seed_modes"][seed]=mode
            cfg["values"][seed]=value if value is not None else 42
            req=dict(request_id=uuid.uuid4().hex,rev=1,confirmed=True,payload=dict(config=cfg,count=1,scenes=[]))
            result=self.call("batch-preset-generate",req)
            plans=[self.call("job",dict(id=r["id"])) for r in result]
            for i,p in enumerate(plans):
                self.assertEqual(p["config"]["values"]["1744/image"],refs[0][0])
                self.assertEqual(p["config"]["values"]["2117/image"],refs[1][0])
                self.assertEqual(p["graph"]["1744"]["inputs"]["image"],refs[0][0])
                self.assertEqual(p["graph"]["2117"]["inputs"]["image"],refs[1][0])
                self.assertTrue(p["config"]["values"]["reference/enabled"])
                self.assertEqual(p["config"]["seed_modes"][seed],mode)
                self.assertEqual(p["summary"]["loras"][0]["trigger"],"trigger_a" if i==0 else "trigger_b")
                self.assertIn("slot extra",p["summary"]["positive"])
                if mode!="random":self.assertEqual(p["summary"]["seeds"][0],value)
            if mode=="random":self.assertNotEqual(plans[0]["summary"]["seeds"],plans[1]["summary"]["seeds"])
            with studio.db() as c:
                c.execute("update jobs set state='失败',detail='synthetic failure' where id=?",(result[0]["id"],))
            self.assertEqual(self.call("job",dict(id=result[1]["id"])),plans[1])
            with studio.db() as c:
                self.assertEqual(c.execute("select state from jobs where id=?",(result[1]["id"],)).fetchone()[0],"排队")
            self.assertEqual(self.call("batch-preset-generate",req),result)
            with studio.db() as c:
                c.execute("update jobs set state='取消' where id=?",(result[0]["id"],))
            self.assertEqual(self.call("batch-preset-generate",req),result)
        self.assertEqual(len(self.call("state")["jobs"]),6)
    def test_hide_all_22_groups_in_one_completed_queue(self):
        batch=uuid.uuid4().hex
        with studio.db() as c:
            for i in range(22):
                key=uuid.uuid4().hex
                plan=dict(graph={},config={"name":"Anima"},summary={"loras":[]},batch=batch,queue_snapshot=uuid.uuid4().hex)
                c.execute("insert into jobs values(?,?,?,?,?,?,?)",(key,"完成",studio.encode(plan),studio.now(),None,"",studio.now()))
        preview=self.call("batch-preview",dict(batch=batch))
        self.assertEqual(len(preview["job_ids"]),22)
        self.assertEqual(self.call("batch-hide",dict(batch=batch,confirmed=True,token=preview["token"]))["jobs"],22)
        state=self.call("state")
        self.assertEqual(len(state["jobs"]),22)
        self.assertEqual(state["hidden_batches"],[batch])
        self.assertEqual(self.call("progress")["hidden_batches"],[batch])

    def fixtures(self,count=3):
        batch=uuid.uuid4().hex; other=uuid.uuid4().hex
        paths={}
        with studio.db() as c:
            for n,key in enumerate([batch]*count+[other]):
                job=uuid.uuid4().hex; plan=dict(graph={},config={"name":"Anima"},summary={"loras":[]},batch=key,title="测试",group="测试",date="2027-01-01")
                c.execute("insert into jobs values(?,?,?,?,?,?,?)",(job,"完成",studio.encode(plan),studio.now(),None,"",studio.now()))
                ident=f"{job}-1-0";path=self.works/(ident+".png")
                Image.new("RGB",(10,10),"pink").save(path);paths[ident]=path
                c.execute("insert into art values(?,?,?,?,?,?,?,?)",(ident,job,str(path),"保留",path.stat().st_size,"{}",studio.digest(path),studio.now()))
                studio.manifest(c,job)
        return batch,other,paths
    def test_hide_only_preserves_jobs_and_files(self):
        batch,other,paths=self.fixtures()
        preview=self.call("batch-preview",dict(batch=batch))
        before=self.call("state")
        self.call("batch-hide",dict(batch=batch,token=preview["token"],confirmed=False),400)
        self.call("batch-hide",dict(batch=batch,token="wrong",confirmed=True),400)
        self.call("batch-hide",dict(batch=batch,token=preview["token"],confirmed=True))
        after=self.call("state")
        self.assertEqual(after["jobs"],before["jobs"])
        self.assertEqual(after["art"],before["art"])
        self.assertEqual(after["hidden_batches"],[batch])
        self.assertTrue(all(p.is_file() for p in paths.values()))
    def test_keep_selection_only_targets_current_batch_and_uses_receipt(self):
        batch,other,paths=self.fixtures()
        preview=self.call("batch-preview",dict(batch=batch))
        ids=[a["id"] for a in preview["arts"]]
        outside=next(x for x in paths if x not in ids)
        req=dict(batch=batch,token=preview["token"],keep=[ids[0]],request_id=uuid.uuid4().hex,confirmed=True)
        self.call("batch-prune",dict(req,keep=[]),400)
        self.call("batch-prune",dict(req,keep=[outside]),400)
        self.call("batch-prune",dict(req,token="wrong"),400)
        self.call("batch-prune",dict(req,confirmed=False),400)
        self.assertTrue(all(p.is_file() for p in paths.values()))
        result=self.call("batch-prune",req)
        self.assertIsNone(result["error"])
        self.assertEqual(result["deleted"],ids[1:])
        self.assertEqual(result,self.call("batch-prune",req))
        self.assertTrue(paths[ids[0]].is_file() and paths[outside].is_file())
        self.assertTrue(all(not paths[x].exists() for x in ids[1:]))
        self.assertEqual(len(self.call("state")["jobs"]),4)
    def test_prune_preflights_shared_or_changed_before_deleting(self):
        batch,other,paths=self.fixtures()
        preview=self.call("batch-preview",dict(batch=batch))
        ids=[a["id"] for a in preview["arts"]]
        req=dict(batch=batch,token=preview["token"],keep=[ids[0]],request_id=uuid.uuid4().hex,confirmed=True)
        with studio.db() as c:
            c.execute("insert into records values('published',1,'douyin_photo',?,?)",(studio.encode(dict(images=[ids[2]])),studio.now()))
        self.call("batch-prune",req,400)
        self.assertTrue(all(p.is_file() for p in paths.values()))
        with studio.db() as c:
            c.execute("update jobs set state='运行' where id=?",(ids[0].split("-")[0],))
        self.call("batch-preview",dict(batch=batch),400)
        self.call("batch-prune",req,400)
        self.assertTrue(all(p.is_file() for p in paths.values()))


    def test_clear_batch_all_results_and_replay(self):
        batch,other,paths=self.fixtures(22)
        preview=self.call("batch-preview",dict(batch=batch))
        ids=[a["id"] for a in preview["arts"]]
        self.assertEqual(len(ids),22)
        outside=next(x for x in paths if x not in ids)
        req=dict(batch=batch,token=preview["token"],request_id=uuid.uuid4().hex,confirmed=True)
        self.call("batch-clear",dict(req,confirmed=False),400)
        self.call("batch-clear",dict(req,token="wrong"),400)
        self.call("batch-clear",dict(req,keep=[ids[0]]),400)
        self.assertTrue(all(p.is_file() for p in paths.values()))
        result=self.call("batch-clear",req)
        self.assertTrue(result["cleared"])
        self.assertEqual(result["deleted"],ids)
        self.assertEqual(result["remaining"],[])
        self.assertIsNone(result["error"])
        self.assertEqual(self.call("batch-clear",req),result)
        self.assertTrue(paths[outside].is_file())
        self.assertTrue(all(not paths[x].exists() for x in ids))
        state=self.call("state")
        self.assertEqual(state["hidden_batches"],[batch])
        self.assertEqual([a["id"] for a in state["art"]],[outside])
        self.assertEqual(len(state["jobs"]),23)

    def test_clear_preflight_and_partial_retry_never_hides_remaining(self):
        batch,other,paths=self.fixtures()
        preview=self.call("batch-preview",dict(batch=batch))
        ids=[a["id"] for a in preview["arts"]]
        outside=next(x for x in paths if x not in ids)
        req=dict(batch=batch,token=preview["token"],request_id=uuid.uuid4().hex,confirmed=True)
        with studio.db() as c:
            c.execute("insert into records values('protected',1,'douyin_photo',?,?)",(studio.encode(dict(images=[ids[-1]])),studio.now()))
        blocked=self.call("batch-clear",req)
        self.assertFalse(blocked["cleared"])
        self.assertEqual(blocked["deleted"],[])
        self.assertEqual(blocked["remaining"],ids)
        self.assertTrue(blocked["error"])
        self.assertTrue(all(p.is_file() for p in paths.values()))
        self.assertEqual(self.call("state")["hidden_batches"],[])
        with studio.db() as c:
            c.execute("update records set data=? where id='protected'",(studio.encode(dict(images=[ids[-1]],archived=True)),))
        original=studio.decide
        def fail_second(c,ident,*args,**kwargs):
            if ident==ids[1]:raise OSError("合成文件操作失败")
            return original(c,ident,*args,**kwargs)
        with patch.object(studio,"decide",side_effect=fail_second):
            partial=self.call("batch-clear",req)
        self.assertFalse(partial["cleared"])
        self.assertEqual(partial["deleted"],ids[:1])
        self.assertEqual(partial["remaining"],ids[1:])
        self.assertEqual(self.call("state")["hidden_batches"],[])
        self.assertFalse(paths[ids[0]].exists())
        self.assertTrue(all(paths[x].is_file() for x in ids[1:]+[outside]))
        final=self.call("batch-clear",req)
        self.assertTrue(final["cleared"])
        self.assertEqual(final["deleted"],ids)
        self.assertEqual(final["remaining"],[])
        self.assertEqual(self.call("batch-clear",req),final)
        self.assertTrue(paths[outside].is_file())

    def test_clear_empty_terminal_batch_but_not_running(self):
        batch=uuid.uuid4().hex
        with studio.db() as c:
            key=uuid.uuid4().hex
            plan=dict(graph={},config={"name":"Anima"},summary={"loras":[]},batch=batch)
            c.execute("insert into jobs values(?,?,?,?,?,?,?)",(key,"运行",studio.encode(plan),studio.now(),None,"",studio.now()))
        self.call("batch-preview",dict(batch=batch),400)
        self.call("batch-clear",dict(batch=batch,token="wrong",request_id=uuid.uuid4().hex,confirmed=True),400)
        with studio.db() as c:
            c.execute("update jobs set state='失败' where id=?",(key,))
        preview=self.call("batch-preview",dict(batch=batch))
        self.assertEqual(preview["arts"],[])
        result=self.call("batch-clear",dict(batch=batch,token=preview["token"],request_id=uuid.uuid4().hex,confirmed=True))
        self.assertTrue(result["cleared"])
        self.assertEqual(result["deleted"],[])
        self.assertEqual(self.call("state")["hidden_batches"],[batch])
        self.assertEqual(len(self.call("state")["jobs"]),1)
