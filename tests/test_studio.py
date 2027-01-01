"""在隔离数据库和目录中验证共享服务，绝不提交真实生成。"""

from contextlib import closing
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import delivery
import comfy_connection
import server
import studio
import workflow


class StudioTests(unittest.TestCase):
    """使用已扫描的本机工作流和独立测试库验证执行边界。"""

    def setUp(self):
        """隔离作品和数据库，保留真实工作流映射。"""
        temp = tempfile.TemporaryDirectory(dir=r"D:\Codex\HueLoom\temp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for module in (studio, delivery):
            for name, path in dict(
                DATABASE=self.root / "data.sqlite", WORKS=self.root / "works", HOME=self.root
            ).items():
                mock = patch.object(module, name, path)
                mock.start()
                self.addCleanup(mock.stop)
        studio.init()
        self.client = TestClient(server.app, base_url="http://" + server.HOST)
        self.config = workflow.catalog("Anima")
        for name in ("groups", "cards", "presets", "profile"):
            del self.config[name]
        self.values = self.config["values"]
        self.values["890:1864/seed"] = None

    def test_comfy_recovery_guard(self):
        """Use exact portable command and refuse accidental or duplicate starts."""
        root = self.root / "portable"
        root.mkdir()
        exe = root / "python.exe"
        exe.touch()
        (root / "main.py").touch()
        output = root / "output"
        output.mkdir()
        with (
            patch.object(comfy_connection, "ROOT", root),
            patch.object(comfy_connection, "HOME", self.root),
            patch.object(comfy_connection, "EXE", exe),
            patch.object(comfy_connection, "LAUNCH", None),
            patch.object(comfy_connection, "LAUNCHED_AT", 0),
            patch.object(comfy_connection, "output_directory", return_value=output),
            patch.object(comfy_connection, "health", return_value={"state":"offline"}) as health,
            patch.object(comfy_connection, "processes", return_value=[]) as processes,
            patch.object(comfy_connection, "port_owners", return_value=set()),
            patch.object(comfy_connection, "port_open", return_value=False),
            patch.object(comfy_connection.subprocess, "Popen") as launch,
            patch.object(comfy_connection.os, "kill") as kill
        ):
            with self.assertRaises(ValueError):
                comfy_connection.recover(False)
            health.return_value={"state":"connected"}
            self.assertEqual(comfy_connection.recover(True)["state"],"connected")
            launch.assert_not_called()
            health.return_value={"state":"offline"}
            processes.return_value=[(12345,"existing-process")]
            self.assertEqual(comfy_connection.recover(True,start_only=True)["state"],"offline")
            launch.assert_not_called()
            kill.assert_not_called()
            processes.return_value=[]
            result=comfy_connection.recover(True,start_only=True)
            self.assertEqual(result["state"],"starting")
            command=launch.call_args.args[0]
            self.assertEqual(command,[str(exe),"-s",str(root/"main.py"),"--windows-standalone-build","--disable-auto-launch","--output-directory",str(output)])
            kill.assert_not_called()

    def test_port_owner_probe_localized_windows_output(self):
        """UTF-8 mode must not misdecode Windows netstat output or skip safety checks."""
        from subprocess import CompletedProcess

        data = "\u6d3b\u52a8\u8fde\u63a5\r\n".encode("gbk") + (
            b"  TCP  127.0.0.1:8188  0.0.0.0:0  LISTENING  456\r\n"
            b"  TCP  127.0.0.1:8177  0.0.0.0:0  LISTENING  789\r\n"
            b"  TCP  127.0.0.1:8188  127.0.0.1:9000  ESTABLISHED  456\r\n"
        )
        with patch.object(comfy_connection.subprocess, "run", return_value=CompletedProcess([],0,data,b"")) as run:
            self.assertEqual(comfy_connection.port_owners(),{456})
            self.assertNotIn("text",run.call_args.kwargs)
            run.return_value=CompletedProcess([],0,b"",b"")
            with self.assertRaises(ValueError):
                comfy_connection.port_owners()
            run.return_value=CompletedProcess([],0,None,b"")
            with self.assertRaises(ValueError):
                comfy_connection.port_owners()

    def test_generation_seed_modes_and_frozen_replay(self):
        key = "890:1864/seed"
        default = workflow.catalog("Anima")["values"][key]
        self.config["seed_modes"] = {key: "default"}
        self.values[key] = None  # mode, not a typed number, selects the native default
        with patch.object(workflow, "randbelow", side_effect=AssertionError("default must not randomize")):
            first = workflow.compile_plan(self.config, "seed-default")
            self.assertEqual(first["summary"]["seeds"], [default])
            self.assertEqual(first["graph"]["890:1864"]["inputs"]["seed"], default)
            self.assertEqual(workflow.compile_plan(first["config"],"seed-default"),first)
        self.assertIsNone(self.values[key])
        self.assertNotIn("seed_modes_resolved", self.config)
        self.config["seed_modes"] = {key: "random"}
        self.values[key] = 111  # stale form value cannot override explicit random
        with patch.object(workflow,"randbelow",side_effect=[321,654]) as random:
            a=workflow.compile_plan(self.config,"r1")
            b=workflow.compile_plan(self.config,"r2")
            replay=workflow.compile_plan(a["config"],"r1")
            self.assertEqual(random.call_count,2)
        self.assertEqual(a["summary"]["seeds"],[321])
        self.assertEqual(b["summary"]["seeds"],[654])
        self.assertEqual(a,replay)
        self.assertEqual(a["config"]["seed_modes"],{key:"random"})
        self.assertIs(a["config"]["seed_modes_resolved"],True)
        self.config["seed_modes"] = {key: "custom"}
        for value in (None,-1,0.5,2**53,True):
            self.values[key]=value
            with self.assertRaises(ValueError):
                workflow.compile_plan(self.config,"bad-seed")
        for value in (0,2**53-1):
            self.values[key]=value
            self.assertEqual(workflow.compile_plan(self.config,"valid-seed")["summary"]["seeds"],[value])
        for value in (None, {}, {key:"unknown"}, {key:"random","extra":"custom"}):
            self.config["seed_modes"]=value
            with self.assertRaises(ValueError):
                workflow.compile_plan(self.config,"invalid-mode")
        self.config.pop("seed_modes")
        self.values[key]=123  # legacy numeric inputs mean custom; legacy null means random
        self.assertEqual(workflow.compile_plan(self.config,"legacy")["config"]["seed_modes"],{key:"custom"})
        self.values[key]=None
        with patch.object(workflow,"randbelow",return_value=42):
            self.assertEqual(workflow.compile_plan(self.config,"legacy")["config"]["seed_modes"],{key:"random"})

    def test_krea_independent_seed_modes(self):
        spec=workflow.catalog("Krea2")
        primary,secondary=workflow.SEEDS["Krea2"]
        cfg=dict(spec,values=dict(spec["values"]),seed_modes={primary:"custom",secondary:"default"})
        cfg["values"][primary]=123456
        cfg["values"][secondary]=None
        plan=workflow.compile_plan(cfg,"krea-seed")
        self.assertEqual(plan["summary"]["seeds"],[123456,spec["values"][secondary]])
        self.assertEqual(plan["graph"]["504"]["inputs"]["seed"],123456)
        self.assertEqual(plan["graph"]["19"]["inputs"]["seed"],spec["values"][secondary])
        self.assertEqual(plan["config"]["seed_modes"],cfg["seed_modes"])
        cfg["seed_modes"]={primary:"default",secondary:"random"}
        with patch.object(workflow,"randbelow",return_value=42):
            plan=workflow.compile_plan(cfg,"krea-mixed")
        self.assertEqual(plan["summary"]["seeds"],[spec["values"][primary],42])
        self.assertEqual(plan["graph"]["504"]["inputs"]["seed"],spec["values"][primary])
        self.assertEqual(plan["graph"]["19"]["inputs"]["seed"],42)

    def test_prompt_editor_comma_model_positive_boundary(self):
        for card in workflow.catalog("Anima")["cards"]:
            self.values[card["id"] + "/enabled"] = False
        self.values.update({"2151:1/value": True, "2151:2/value": "base,",
                            "2151:3/value": "negative,", "2177:2180/value": True,
                            "2177:2178/value": "model prompt,", "2177:2181/value": False})
        plan = workflow.compile_plan(self.config, "comma-test")
        self.assertEqual(plan["summary"]["positive"], "base, model prompt,")
        self.assertEqual(plan["graph"]["2151:2"]["inputs"]["value"], "base")
        self.assertEqual(plan["graph"]["2177:2178"]["inputs"]["value"], "model prompt,")
        self.assertEqual(plan["config"]["values"]["2151:2/value"], "base,")
        self.assertEqual(plan["config"]["values"]["2151:3/value"], "negative,")
        self.assertEqual(self.values["2151:2/value"], "base,")

    def test_positive_slots_anima(self):
        """附加槽只影响有效主正向；真实原生图、摘要与复用配置一致。"""
        import copy
        for card in workflow.catalog("Anima")["cards"]:
            self.values[card["id"] + "/enabled"] = False
        self.values.update({"2151:1/value": False, "2177:2180/value": False,
                            "890:1864/seed": 123})
        fields = json.loads(self.values[workflow.STUDIO])
        for field in fields:
            if field["pane"] == "positive":
                field["text"] = "inactive old prompt"
                field["enabled"] = field["label"] == "General Tags" and field["id"] == "positive_general"
                if field["enabled"]:
                    field["text"] = "base, "
        self.values[workflow.STUDIO] = json.dumps(fields)
        baseline = workflow.compile_plan(self.config, "slot-test")
        self.config["positive_slots"] = [" ", "", ",\n"]
        empty = workflow.compile_plan(self.config, "slot-test")
        self.assertEqual(empty["graph"], baseline["graph"])
        self.assertEqual(empty["summary"], baseline["summary"])
        raw = [" first, ", "", " (second, detail:1.2) ", "third"]
        self.config["positive_slots"] = copy.deepcopy(raw)
        plan = workflow.compile_plan(self.config, "slot-test")
        graph_fields = json.loads(plan["graph"]["1945"]["inputs"]["advanced_fields"])
        native = next(f for f in graph_fields if f["enabled"] and f["pane"] == "positive")
        self.assertEqual(native["text"], "base, first, (second, detail:1.2), third")
        self.assertRegex(plan["summary"]["positive"], r"base, first, .*second.*detail.*third")
        self.assertEqual(plan["summary"]["negative"], baseline["summary"]["negative"])
        self.assertEqual(plan["config"]["values"][workflow.STUDIO], self.values[workflow.STUDIO])
        self.assertEqual(plan["config"]["positive_slots"], raw)
        self.assertEqual(workflow.compile_plan(plan["config"], "slot-test")["graph"], plan["graph"])
        # 测试正向复用同一组槽位，普通 Studio 仍原封不动。
        self.values.update({"2151:1/value": True, "2151:2/value": "testbase",
                            "2151:3/value": "neg", "2177:2181/value": False})
        plan = workflow.compile_plan(self.config, "slot-test")
        self.assertEqual(plan["summary"]["positive"], "testbase, first, (second, detail:1.2), third")
        self.assertEqual(plan["graph"]["2151:2"]["inputs"]["value"], plan["summary"]["positive"])
        self.assertEqual(plan["graph"]["1945"]["inputs"]["advanced_fields"], self.values[workflow.STUDIO])
        self.assertEqual(plan["summary"]["negative"], "neg")
        # 原主正向全部禁用时，附加槽仍生效、禁用内容不回来。
        for field in fields:
            if field["pane"] == "positive":
                field["enabled"] = False
        self.values.update({"2151:1/value": False, workflow.STUDIO: json.dumps(fields)})
        plan = workflow.compile_plan(self.config, "slot-test")
        self.assertIn("first", plan["summary"]["positive"])
        self.assertNotIn("inactive old prompt", plan["summary"]["positive"])
        self.assertNotIn("base", plan["summary"]["positive"])

    def test_positive_slots_krea(self):
        """首采按顺序拼接；触发词与二采、负向保持既有独立语义。"""
        spec = workflow.catalog("Krea2")
        config = {k: spec[k] for k in ("name", "version", "values", "krea_layout")}
        values = config["values"]
        for card in spec["cards"]:
            values[card["id"] + "/on"] = False
        first = next(c for c in spec["cards"] if not c["refine"])
        second = next(c for c in spec["cards"] if c["refine"])
        for card, word in ((first, "firsttrigger"), (second, "secondtrigger")):
            prefix = card["id"] + "/"
            values.update({prefix + "on": True, prefix + "strength": 1.0,
                           prefix + "trigger_words": word})
        values.update({"537/value": "base, ", "539/value": "negative", "18/text": "independent",
                       "504/seed": 123, "19/seed": 456})
        config["positive_slots"] = ["alpha", " ", "beta, "]
        plan = workflow.compile_plan(config, "slot-test")
        self.assertEqual(plan["summary"]["positive"], "firsttrigger, base, alpha, beta")
        self.assertEqual(plan["graph"]["537"]["inputs"]["value"], plan["summary"]["positive"])
        self.assertEqual(plan["summary"]["second"], "secondtrigger, independent")
        self.assertEqual(plan["graph"]["18"]["inputs"]["text"], plan["summary"]["second"])
        self.assertEqual(plan["summary"]["negative"], "negative")
        self.assertEqual(plan["config"]["values"]["537/value"], "base, ")
        values["537/value"] = ""
        self.assertEqual(workflow.compile_plan(config, "slot-test")["summary"]["positive"],
                         "firsttrigger, alpha, beta")
        for invalid in (None, "alpha", [1], [{"text": "alpha"}]):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "槽位"):
                workflow.compile_plan(dict(config, positive_slots=invalid), "slot-test")

    def test_named_positive_slots(self):
        """新对象与旧字符串混用，名称不参与生成；关闭的内容持久保留。"""
        import copy
        mixed = ["legacy alpha",
                 {"name":"disabled title", "text":"inactive content", "enabled":False},
                 {"name":"enabled title", "text":"beta, ", "enabled":True},
                 {"name":"empty title", "text":" ", "enabled":True},
                 {"name":"last title", "text":"omega", "enabled":True}]
        expected = ["legacy alpha", "beta", "omega"]
        self.assertEqual(workflow.positive_slot_texts({"positive_slots":mixed}), expected)
        config=self.config
        config["positive_slots"]=copy.deepcopy(mixed)
        for card in workflow.catalog("Anima")["cards"]:
            self.values[card["id"] + "/enabled"] = False
        self.values.update({"2151:1/value": True, "2151:2/value": "base",
                            "2151:3/value": "neg", "2177:2180/value": False,
                            "2177:2181/value": False, "890:1864/seed": 123})
        joined="base, legacy alpha, beta, omega"
        plan=workflow.compile_plan(config,"slot-test")
        self.assertEqual(plan["summary"]["positive"],joined)
        self.assertEqual(plan["graph"]["2151:2"]["inputs"]["value"],joined)
        self.assertEqual(plan["summary"]["negative"],"neg")
        self.assertEqual(plan["config"]["positive_slots"],mixed)
        config["positive_slots"][1]["enabled"]=True
        self.assertEqual(plan["config"]["positive_slots"],mixed)
        self.assertIn("inactive content",workflow.compile_plan(config,"slot-test")["summary"]["positive"])
        config["positive_slots"]=copy.deepcopy(mixed)
        # 普通模式同样跳过关闭槽，原 Studio 字段保持独立。
        self.values["2151:1/value"]=False
        fields=json.loads(self.values[workflow.STUDIO])
        for field in fields:
            if field["pane"]=="positive":
                field["enabled"]=field["label"]=="General Tags" and field["id"]=="positive_general"
                if field["enabled"]: field["text"]="base"
        self.values[workflow.STUDIO]=json.dumps(fields)
        plan=workflow.compile_plan(config,"slot-test")
        native=next(f for f in json.loads(plan["graph"]["1945"]["inputs"]["advanced_fields"])
                    if f["enabled"] and f["pane"]=="positive")
        self.assertEqual(native["text"],joined)
        self.assertEqual(plan["summary"]["positive"],joined)
        # 完整组合保存和回读不丢关闭槽，也不改写旧字符串。
        with studio.db() as c:
            key, rev=studio.save(c,"full",{"name":"slots combo", "config":config})
            saved=studio.record(c,key,rev)["data"]["config"]
            self.assertEqual(saved["positive_slots"],mixed)
            self.assertEqual(workflow.compile_plan(saved,"slot-test")["summary"]["positive"],joined)
        krea=workflow.catalog("Krea2")
        krea={k:krea[k] for k in ("name","version","values","krea_layout")}
        for card in workflow.catalog("Krea2")["cards"]:
            krea["values"][card["id"] + "/on"]=False
        krea["values"].update({"537/value":"base","539/value":"negative","18/text":"second"})
        krea["positive_slots"]=copy.deepcopy(mixed)
        plan=workflow.compile_plan(krea,"slot-test")
        self.assertEqual(plan["graph"]["537"]["inputs"]["value"],joined)
        self.assertEqual(plan["summary"]["positive"],joined)
        self.assertEqual(plan["summary"]["negative"],"negative")
        self.assertEqual(plan["summary"]["second"],"second")
        for bad in ({"name":7,"text":"bad","enabled":True},
                    {"name":"bad","text":8,"enabled":False},
                    {"name":"bad","text":"bad","enabled":1},
                    {"name":"bad","text":"bad"}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError,"槽位"):
                workflow.positive_slot_texts({"positive_slots":[bad]})

    def test_fixed_anima_library_slot(self):
        library={"kind":"anima_library","name":"提示词库","text":"library tags","enabled":True}
        ordinary={"name":"提示词库","text":"ordinary legacy tags","enabled":True}
        self.values.update({"2151:1/value":True,"2151:2/value":"main base","2151:3/value":"negative","2177:2181/value":False})
        self.config["positive_slots"]=[library,ordinary]
        plan=workflow.compile_plan(self.config,"library-test")
        self.assertEqual(plan["graph"]["2151:2"]["inputs"]["value"],"main base, library tags, ordinary legacy tags")
        self.assertEqual(plan["summary"]["negative"],"negative")
        library["enabled"]=False
        disabled=workflow.compile_plan(self.config,"library-test")
        self.assertEqual(disabled["graph"]["2151:2"]["inputs"]["value"],"main base, ordinary legacy tags")
        self.assertTrue(plan["config"]["positive_slots"][0]["enabled"])
        self.assertEqual(plan["config"]["positive_slots"][0]["text"],"library tags")
        for slots in ([ordinary,library],[library,library]):
            with self.assertRaises(ValueError):
                workflow.positive_slot_texts({"name":"Anima","positive_slots":slots})
        with self.assertRaises(ValueError):
            workflow.positive_slot_texts({"name":"Krea2","positive_slots":[library]})

    def test_composition_boost_bidirectional(self):
        import copy
        self.values.update({"2151:1/value":True,"2151:2/value":"base","2151:3/value":"negative",
                            "2177:2180/value":False,"2177:2181/value":False,"890:1864/seed":123})
        self.config["positive_slots"]=[{"kind":"anima_library","name":"提示词库","text":"library","enabled":True},"other"]
        baseline=workflow.compile_plan(self.config,"boost")
        boost={"enabled":False,"positive":"dynamic angle,","negative":"symmetry,"}
        self.config["composition_boost"]=boost
        disabled=workflow.compile_plan(self.config,"boost")
        self.assertEqual(disabled["graph"],baseline["graph"])
        self.assertEqual(disabled["summary"],baseline["summary"])
        boost["enabled"]=True
        enabled=workflow.compile_plan(self.config,"boost")
        self.assertEqual(enabled["graph"]["2151:2"]["inputs"]["value"],"base, library, other, dynamic angle")
        self.assertEqual(enabled["graph"]["2151:3"]["inputs"]["value"],"negative, symmetry")
        self.assertEqual(enabled["summary"]["negative"],"negative, symmetry")
        self.assertEqual(enabled["config"]["values"]["2151:3/value"],"negative")
        self.assertEqual(enabled["summary"]["sampling"],baseline["summary"]["sampling"])
        boost["negative"]="new negative"
        self.assertEqual(enabled["config"]["composition_boost"]["negative"],"symmetry,")
        self.assertEqual(enabled["graph"]["2151:3"]["inputs"]["value"],"negative, symmetry")
        # Model override is the effective negative source; leave the original test text alone.
        self.values.update({"2177:2181/value":True,"2177:2179/value":"override"})
        override=workflow.compile_plan(self.config,"boost")
        self.assertEqual(override["graph"]["2177:2179"]["inputs"]["value"],"override, new negative")
        self.assertEqual(override["graph"]["2151:3"]["inputs"]["value"],"negative")
        self.assertEqual(override["summary"]["negative"],"override, new negative")
        # Normal prompt Studio: append ordinary negative conditioning without changing quality/AMG settings.
        self.values.update({"2151:1/value":False,"2177:2181/value":False})
        fields=json.loads(self.values[workflow.STUDIO])
        for field in fields:
            if field["pane"]=="negative":
                field["enabled"]=field["type"]=="general"
                field["text"]="native negative" if field["enabled"] else "native quality"
        self.values[workflow.STUDIO]=json.dumps(fields)
        for amg in (False,True):
            self.values["1945/use_negative_anima_mod_guidance"]=amg
            plain=workflow.compile_plan(dict(self.config,composition_boost={**boost,"enabled":False}),"boost")
            actual=workflow.compile_plan(self.config,"boost")
            extended=json.loads(actual["graph"]["1945"]["inputs"]["advanced_fields"])
            self.assertIn("new negative",actual["summary"]["negative"])
            self.assertEqual(actual["summary"]["guidance"],plain["summary"]["guidance"])
            self.assertEqual(actual["summary"]["sampling"],plain["summary"]["sampling"])
            self.assertEqual(actual["config"]["values"][workflow.STUDIO],self.values[workflow.STUDIO])
            self.assertEqual(extended[-1]["pane"],"negative")
            self.assertEqual(extended[-1]["type"],"general")
            self.assertEqual(extended[-1]["text"],"new negative")
        self.values.update({"2177:2181/value":True,"2177:2179/value":"override native"})
        normal_override=workflow.compile_plan(self.config,"boost")
        self.assertEqual(normal_override["summary"]["negative"],"override native, new negative")
        self.assertEqual(normal_override["graph"]["2177:2179"]["inputs"]["value"],"override native, new negative")
        self.assertNotIn("negative_hueloom_composition_boost",normal_override["graph"]["1945"]["inputs"]["advanced_fields"])
        for bad in (None,[],{"enabled":1,"positive":"","negative":""},{"enabled":True,"positive":4,"negative":""}):
            with self.assertRaises(ValueError):
                workflow.composition_boost_texts({"name":"Anima","composition_boost":bad})
        with self.assertRaises(ValueError):
            workflow.composition_boost_texts({"name":"Krea2","composition_boost":boost})

    def test_composition_boost_storyboard(self):
        self.values.update({"2151:1/value":True,"2151:2/value":"base","2151:3/value":"neg","2177:2180/value":False,"2177:2181/value":False})
        self.config["positive_slots"]=["slot old"]
        self.config["composition_boost"]={"enabled":True,"positive":"perspective,","negative":"symmetry,"}
        with studio.db() as c:
            plans=server.workbench_batch(c,dict(title="boost",config=self.config,scenes=["scene one","scene two"],count=1),frozen=True)
        for item,scene in zip(plans,["scene one","scene two"]):
            plan=item["plan"]
            self.assertEqual(plan["graph"]["2151:2"]["inputs"]["value"],scene+", perspective")
            self.assertEqual(plan["graph"]["2151:3"]["inputs"]["value"],"neg, symmetry")
            self.assertNotIn("positive_slots",plan["config"])
        self.assertEqual(self.config["values"]["2151:2/value"],"base")
        self.assertEqual(self.config["positive_slots"],["slot old"])

    def test_positive_slots_storyboard(self):
        """现有逐行分镜覆盖主正向，不会叠加普通槽位或污染当前草稿。"""
        self.values.update({"2151:1/value": True, "2151:2/value": "base"})
        self.config["positive_slots"] = ["slot alpha", {"name":"beta", "text":"slot beta", "enabled":True}]
        with studio.db() as c:
            plans = server.workbench_batch(c, dict(title="slot", config=self.config,
                                                  scenes=["scene one", "scene two"], count=1), frozen=True)
        for item, scene in zip(plans, ["scene one", "scene two"]):
            plan = item["plan"]
            self.assertIn(scene, plan["summary"]["positive"])
            self.assertNotIn("slot alpha", plan["summary"]["positive"])
            self.assertEqual(plan["graph"]["2151:2"]["inputs"]["value"], scene)
            self.assertNotIn("positive_slots", plan["config"])
        self.assertEqual(self.config["positive_slots"], ["slot alpha", {"name":"beta", "text":"slot beta", "enabled":True}])

    def test_direct_generate_and_scoped_batch_cancellation(self):
        headers={"X-HueLoom":"local"}
        self.config["values"]["1736:1987/batch_size"]=2
        payload={"config":self.config,"count":3,"confirmed":True}
        bad=self.client.post("/api/generate",json={**payload,"count":1.5},headers=headers)
        self.assertEqual(bad.status_code,400)
        bad=self.client.post("/api/generate",json={**payload,"confirmed":False},headers=headers)
        self.assertEqual(bad.status_code,400)
        with studio.db() as c:
            self.assertEqual(c.execute("select count(*) from jobs").fetchone()[0],0)
        result=self.client.post("/api/generate",json=payload,headers=headers)
        self.assertEqual(result.status_code,200)
        ids=[p["id"] for p in result.json()]
        with studio.db() as c:
            entries=c.execute("select * from jobs order by rowid").fetchall()
            self.assertEqual(len(entries),3)
            self.assertTrue(all(json.loads(r["plan"])["config"]["values"]["1736:1987/batch_size"]==1 for r in entries))
            self.assertTrue(all(r["confirmed"] and r["state"]=="排队" for r in entries))
            batch_id=json.loads(entries[0]["plan"])["batch"]
            c.execute("update jobs set state='完成' where id=?",(ids[0],))
            c.execute("update jobs set state='运行',remote='remote-owned' where id=?",(ids[1],))
            other,_=studio.prepare(c,self.config,"unrelated")
            studio.transition(c,other,"确认生成")
        result=self.client.post("/api/cancel-batch",json={"batch":batch_id},headers=headers)
        self.assertEqual(set(result.json()),set(ids[1:]))
        with studio.db() as c:
            statuses={r["id"]:r["state"] for r in c.execute("select id,state from jobs")}
        self.assertEqual(statuses,{ids[0]:"完成",ids[1]:"取消中",ids[2]:"取消",other:"排队"})
        with patch.object(studio,"get",return_value={"system":{"argv":["--output-directory",str(self.root)]}}), patch.object(studio.requests,"post") as post:
            post.return_value.json.return_value={"cancelled":True}
            self.assertTrue(studio.tick())
            post.assert_called_once_with(studio.URL+"/api/jobs/remote-owned/cancel",timeout=10)
        with studio.db() as c:
            self.assertEqual(c.execute("select state from jobs where id=?",(ids[1],)).fetchone()[0],"取消")
            self.assertEqual(c.execute("select state from jobs where id=?",(other,)).fetchone()[0],"排队")

    def test_frozen_batch_snapshot_queue(self):
        """验证真实编译快照、确认边界、提交顺序、重放与整批取消范围。"""
        import copy
        headers={"X-HueLoom":"local"}
        def post(op,payload,code=200):
            r=self.client.post("/api/"+op,json=payload,headers=headers)
            self.assertEqual(r.status_code,code,r.text)
            return r.json()
        self.values["2151:1/value"]=True
        self.values["2151:2/value"]="frozen first visual"
        a="a"*32; b="b"*32; removed="c"*32
        first={"request_id":a,"config":copy.deepcopy(self.config),"title":"queue first","count":2}
        post("queue-stage",first)
        self.assertTrue(post("queue-stage",first)["replay"])
        post("queue-stage",dict(first,title="conflict"),400)
        # 编辑同一个配置对象后加入另一组，不能改变第一组冻结图。
        self.values["2151:2/value"]="frozen second visual"
        second={"request_id":b,"config":copy.deepcopy(self.config),"title":"queue second","count":1}
        post("queue-stage",second)
        post("queue-stage",dict(second,request_id=removed,title="removed draft"))
        post("queue-remove",{"id":removed,"confirmed":True})
        queue=post("state",{})["generation_queue"]
        self.assertEqual([x["id"] for x in queue],[a,b])
        self.assertIn("frozen first visual",queue[0]["prompts"][0]["positive"])
        self.assertIn("frozen second visual",queue[1]["prompts"][0]["positive"])
        with studio.db() as c:
            self.assertEqual(c.execute("select count(*) from jobs").fetchone()[0],0)
            # 一个晚于草稿创建但先确认的普通任务应仍在队列前面。
            older,_=studio.prepare(c,self.config,"already queued")
            studio.transition(c,older,"确认生成")
        post("queue-start",{"ids":[b,a],"confirmed":True},400)
        post("queue-start",{"ids":[a,b],"confirmed":False},400)
        ids=[x["id"] for x in post("queue-start",{"ids":[a,b],"confirmed":True})]
        self.assertEqual(len(ids),3)
        self.assertEqual([x["id"] for x in post("queue-start",{"ids":[a,b],"confirmed":True})],ids)
        self.assertEqual(post("state",{})["generation_queue"],[])
        with studio.db() as c:
            rows=c.execute("select * from jobs order by rowid").fetchall()
            self.assertEqual([r["id"] for r in rows],[older,*ids])
            plans=[json.loads(r["plan"]) for r in rows[1:]]
            self.assertEqual([x["queue_snapshot"] for x in plans],[a,a,b])
            self.assertEqual(len(set(x["batch"] for x in plans)),1)
            self.assertIn("frozen first visual",plans[0]["summary"]["positive"])
            self.assertIn("frozen first visual",plans[1]["summary"]["positive"])
            self.assertIn("frozen second visual",plans[2]["summary"]["positive"])
            self.assertNotEqual(plans[0]["summary"]["seeds"],plans[1]["summary"]["seeds"])
            self.assertTrue(all(row["state"]=="排队" and row["confirmed"] for row in rows))
            group=plans[0]["batch"]
        self.assertEqual(set(post("cancel-batch",{"batch":group})),set(ids))
        with studio.db() as c:
            self.assertEqual(c.execute("select state from jobs where id=?",(older,)).fetchone()[0],"排队")

    def test_frozen_queue_worker_serial(self):
        headers={"X-HueLoom":"local"}
        a="d"*32; b="e"*32
        for key in (a,b):
            r=self.client.post("/api/queue-stage",json={"request_id":key,"config":self.config,
                                "title":key,"count":1},headers=headers)
            self.assertEqual(r.status_code,200,r.text)
        r=self.client.post("/api/queue-start",json={"ids":[a,b],"confirmed":True},headers=headers)
        self.assertEqual(r.status_code,200)
        ids=[x["id"] for x in r.json()]
        stats={"system":{"argv":["--output-directory",str(self.root)],"ram_free":1024}}
        def mock_get(endpoint):
            if endpoint=="/system_stats": return stats
            if endpoint=="/queue": return {"queue_running":[[0,"remote1"]],"queue_pending":[]}
            if endpoint.startswith("/history/"): return {}
            raise AssertionError(endpoint)
        with patch.object(studio,"get",side_effect=mock_get),patch.object(studio,"check_assets"),patch.object(studio.requests,"post") as post:
            post.return_value.ok=True
            post.return_value.json.side_effect=[{"prompt_id":"remote1"},{"prompt_id":"remote2"}]
            self.assertTrue(studio.tick())
            self.assertEqual(post.call_args.kwargs["json"]["extra_data"]["hueloom"],ids[0])
            self.assertTrue(studio.tick())
            self.assertEqual(post.call_count,1)
            # Simulate completed archive; next tick may submit the second job.
            with studio.db() as c:
                c.execute("UPDATE jobs SET state='完成' WHERE id=?",(ids[0],))
            self.assertTrue(studio.tick())
            self.assertEqual(post.call_count,2)
            self.assertEqual(post.call_args.kwargs["json"]["extra_data"]["hueloom"],ids[1])

    def test_cancel_during_submission_recovers_receipt(self):
        """Never submit an ambiguous request again; cancel only its recovered prompt."""
        with studio.db() as c:
            ident,_=studio.prepare(c,self.config,"pending-receipt")
            studio.transition(c,ident,"确认生成")
            c.execute("update jobs set state='提交中' where id=?",(ident,))
            studio.request_cancel(c,ident)
        responses=[
            {"system":{"argv":["--output-directory",str(self.root)]}},
            {"queue_running":[],"queue_pending":[[0,"remote-recovered",{},{"hueloom":ident}]]},
            {},
        ]
        with patch.object(studio,"get",side_effect=responses),patch.object(studio.requests,"post") as post:
            self.assertTrue(studio.tick())
            post.assert_not_called()
        with studio.db() as c:
            row=c.execute("select state,remote from jobs where id=?",(ident,)).fetchone()
            self.assertEqual(tuple(row),("取消中","remote-recovered"))

    def test_comfy_recovery_blocks_active_job(self):
        """Recovery cannot interrupt confirmed HueLoom work."""
        headers={"X-HueLoom":"local"}
        with studio.db() as c:
            key, _ = studio.prepare(c, self.config, "queued-test")
            studio.transition(c,key,"\u786e\u8ba4\u751f\u6210")
        with patch.object(server, "comfy_recover") as recover:
            response=self.client.post("/api/comfy-recover",json={"confirmed":True},headers=headers)
            self.assertEqual(response.status_code,400)
            recover.assert_not_called()

    def test_scan(self):
        """重复导入不增量，也不会生成默认组合。"""
        studio.init()
        with studio.db() as c:
            self.assertEqual(
                [tuple(r) for r in c.execute("select kind,count(*) from records group by kind")],
                [("lora", 9)],
            )

    def test_reference_catalog_and_media(self):
        """Real catalog reference albums are complete, paths are restricted."""
        spec = workflow.catalog("Anima")
        self.assertTrue(any(len(card["refs"]) > 1 for card in spec["cards"]))
        self.assertTrue(any(len(preset["refs"]) > 1 for preset in spec["presets"]))
        for preset in spec["presets"]:
            for file in preset["refs"]:
                path = server.ROOT / "input/anima_checkpoint_examples" / file
                self.assertTrue(path.is_file())
                response = self.client.get("/media/anima_checkpoint_examples/" + file + "?thumb=true")
                self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/media/anima_checkpoint_examples/missing.webp").status_code, 404)

    def test_profiles(self):
        """所有预设写入真实模型、调度和提示路由。"""
        for p in workflow.catalog("Anima")["presets"]:
            workflow.apply_profile(self.values, p)
            plan = workflow.compile_plan(self.config, "test")
            self.assertEqual(plan["graph"]["890:1365"]["inputs"]["unet_name"], p["model"])
            self.assertEqual(plan["graph"]["890:905"]["inputs"]["scheduler"], p["scheduler"])
            if p["override_negative"]:
                self.assertEqual(plan["summary"]["negative"], p["negative"])

    def test_chain(self):
        """中间禁用卡片不丢弃下游，精修仅二采生效。"""
        cards = workflow.catalog("Anima")["cards"]
        for i, card in enumerate(cards):
            key = card["id"]
            self.values[key + "/enabled"] = i in (0, 2, len(cards) - 1)
            self.values[key + "/trigger_words"] = "word" + str(i)
        self.values.update(
            {
                "2140/value": True,
                "2131/use_refine": True,
                "2151:1/value": True,
                "2151:2/value": "tea",
                "2189/switch": True,
            }
        )
        p = workflow.compile_plan(self.config, "test")
        self.assertEqual(p["summary"]["positive"], "word0, word2, tea")
        self.assertEqual(p["summary"]["second"], f"word0, word2, word{len(cards) - 1}, tea")
        self.assertTrue(p["graph"]["2189"]["inputs"]["switch"])
        self.assertEqual(p["graph"][cards[2]["id"]]["inputs"]["previous"][0], cards[1]["id"])

    def test_reference(self):
        """旁路与启用适配器分别使用原生展开图。"""
        for enabled in (True, False):
            self.values["reference/enabled"] = enabled
            self.assertEqual("2116" in workflow.compile_plan(self.config, "test")["graph"], enabled)

    def test_krea(self):
        """验证真实 Krea 双加载器的独立开关。"""
        spec = workflow.catalog("Krea2")
        spec["values"]["535/lora_1/on"] = False
        spec["values"]["536/lora_1/on"] = True
        p = workflow.compile_plan(spec, "test")
        self.assertFalse(p["graph"]["535"]["inputs"]["lora_1"]["on"])
        self.assertTrue(p["graph"]["536"]["inputs"]["lora_1"]["on"])

    def test_version(self):
        """旧题材引用保持原版本，过期编辑冲突被拒绝。"""
        with studio.db() as c:
            combo = dict(name="测试", config=self.config)
            binding = studio.save(c, "full", combo)
            topic = studio.save(c, "topic", dict(name="茶", binding=binding))
            self.values["2140/value"] = True
            studio.save(c, "full", combo, *binding)
            self.assertEqual(studio.record(c, *topic)["data"]["binding"], binding)
            self.assertFalse(studio.record(c, *binding)["data"]["config"]["values"]["2140/value"])
            with self.assertRaises(ValueError):
                studio.save(c, "full", combo, *binding)

    def test_optional_free_creation(self):
        """Free creation can omit title, character, count, storyboards and topic."""
        headers = {"X-HueLoom": "local"}
        def submit(**fields):
            response = self.client.post("/api/plan", json=dict(config=self.config, **fields), headers=headers)
            self.assertEqual(response.status_code, 200)
            return response.json()
        first = submit()
        self.assertEqual(len(first), 1)
        self.assertRegex(first[0]["title"], r"^创作-[0-9a-f]{12}$")
        plan = self.client.post("/api/job", json={"id": first[0]["id"]}, headers=headers).json()
        self.assertEqual(plan["group"], "自由创作")
        self.assertIsNone(plan["topic"])
        self.assertEqual(plan["character"], "")
        self.assertEqual(plan["title"], first[0]["title"])
        second = submit(title=" ", count="", character="", scenes=["", " "])
        self.assertEqual(len(second), 1)
        self.assertNotEqual(second[0]["title"], first[0]["title"])
        self.assertEqual(second[0]["summary"]["positive"], first[0]["summary"]["positive"])
        multiple = submit(count=2)
        self.assertEqual(len(multiple), 2)
        self.assertEqual(multiple[0]["title"], multiple[1]["title"])
        named = submit(title="explicit-title")
        self.assertEqual(named[0]["title"], "explicit-title")
        with studio.db() as c:
            self.assertEqual(c.execute("select count(*) from jobs where confirmed is not null").fetchone()[0], 0)

    def test_batch(self):
        """分镜使用不同随机种子，确认后不可重复确认，暂停可恢复。"""
        with studio.db() as c:
            plans = server.batch(c, dict(title="测试", config=self.config, scenes=["tea", "tree"], count=2))
            self.assertEqual(len(set(x["summary"]["seeds"][0] for x in plans)), 4)
            key = plans[0]["id"]
            self.assertFalse(c.execute("select confirmed from jobs where id=?", (key,)).fetchone()[0])
            studio.transition(c, key, "确认生成")
            with self.assertRaises(ValueError):
                studio.transition(c, key, "确认生成")
            for op in ("暂停", "恢复", "取消"):
                studio.transition(c, key, op)
        self.assertFalse(studio.tick())

    def test_guard(self):
        """未授权跨站请求、过期配置和路径穿越失败。"""
        self.assertEqual(self.client.post("/api/state", json={}).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/state", json={}, headers={"X-HueLoom": "local", "Origin": "https://example.org"}
            ).status_code,
            403,
        )
        with self.assertRaises(ValueError):
            studio.safe_name("../路径")
        self.config["version"] = "invalid"
        with self.assertRaises(ValueError):
            workflow.compile_plan(self.config, "test")

    def fixture(self, c):
        """在临时目录构造测试输出，走真实归档函数并返回记录。"""
        key, plan = studio.prepare(c, self.config, "作品")
        folder = self.root / "HueLoom" / key
        folder.mkdir(parents=True)
        Image.new("RGB", (32, 32), "blue").save(folder / "sample.png")
        ref = dict(filename="sample.png", type="output", subfolder="HueLoom/" + key)
        studio.archive(c, key, plan, {"outputs": {"775": {"images": [ref]}}}, self.root)
        return c.execute("select * from art").fetchone()

    def test_files(self):
        """截图副本只留一份，硬链接存在时拒绝删除，验收后清理。"""
        with studio.db() as c:
            row = self.fixture(c)
            self.assertFalse(Path(json.loads(row["info"])["source"]).exists())
            path = Path(row["path"])
            self.assertEqual(path.parent.name, "images")
            self.assertTrue((path.parent.parent / "metadata" / (row["job"]+".json")).is_file())
            self.assertFalse((path.parent / (row["job"]+".json")).exists())
            link = self.root / "shared.png"
            link.hardlink_to(path)
            with self.assertRaises(ValueError):
                studio.decide(c, row["id"], "删除")
            link.unlink()
            studio.decide(c, row["id"], "保留")
            self.assertEqual(studio.decide(c, row["id"], "删除"), row["size"])
            self.assertFalse(path.exists())
            self.assertIsNone(c.execute("select * from art where id=?", (row["id"],)).fetchone())
            self.assertFalse((path.parent.parent / "metadata" / (row["job"]+".json")).exists())
            self.assertIsNotNone(c.execute("select * from jobs where id=?", (row["job"],)).fetchone())
        self.assertEqual(self.client.get("/media/art/" + row["id"]).status_code, 404)

    def test_delete_removes_only_selected_art_and_legacy_tombstones(self):
        """Keep sibling assets and their metadata; never retain deleted image rows."""
        with studio.db() as c:
            first=self.fixture(c)
            path=Path(first["path"])
            key=first["job"]
            sibling_id=key+"-extra-1"
            sibling=path.with_name(sibling_id+".png")
            Image.new("RGB",(16,16),"green").save(sibling)
            c.execute("insert into art values(?,?,?,?,?,?,?,?)",
                      (sibling_id,key,str(sibling),"保留",sibling.stat().st_size,"{}",studio.digest(sibling),studio.now()))
            studio.manifest(c,key)
            path.unlink()
            c.execute("update art set status=? where id=?",("已删除",first["id"]))
            self.assertEqual(studio.prune_deleted_art(c),1)
            self.assertEqual(studio.prune_deleted_art(c),0)
            self.assertTrue(sibling.is_file())
            self.assertIsNone(c.execute("select * from art where id=?",(first["id"],)).fetchone())
            self.assertEqual(c.execute("select count(*) from art where job=?",(key,)).fetchone()[0],1)
            meta=json.loads((path.parent.parent / "metadata" / (key+".json")).read_text(encoding="utf8"))
            self.assertEqual([item["id"] for item in meta["files"]],[sibling_id])
            studio.decide(c,sibling_id,"删除")
            self.assertFalse(sibling.exists())
            self.assertFalse((path.parent.parent / "metadata" / (key+".json")).exists())
            self.assertEqual(c.execute("select count(*) from art where job=?",(key,)).fetchone()[0],0)

    def test_release(self):
        """所有未删除素材可交接，二次交接冲突，禁止清理引用。"""
        with studio.db() as c:
            row = self.fixture(c)
            data = dict(
                name="测试",
                state="草稿",
                rights=True,
                declaration="AI",
                platform="douyin",
                account="test",
                images=[row["id"]],
            )
            c.execute("update art set status=? where id=?", ("待验收", row["id"]))
            version = studio.save(c, "release", data)
            self.assertEqual(delivery.handoff(c, *version)["files"], [row["path"]])
            with self.assertRaises(ValueError):
                delivery.handoff(c, *version)
            with self.assertRaises(ValueError):
                studio.decide(c, row["id"], "删除")

    def test_export(self):
        """拒绝明文凭据，备份可打开。"""
        with studio.db() as c:
            with self.assertRaises(ValueError):
                studio.save(c, "setting", dict(name="测试", token="invalid"))
        with closing(studio.sqlite3.connect(delivery.backup())) as c:
            self.assertEqual(c.execute("pragma integrity_check").fetchone()[0], "ok")

    def test_cloud_idempotency(self):
        """离线文本按来源去重，更改不能冒用原确认编号。"""
        payload = dict(
            key="source-01", kind="proposal", data=dict(name="系列", source="https://example.org/test")
        )
        with studio.db() as c:
            first = server.sync_cloud(c, payload)
            self.assertEqual(first, server.sync_cloud(c, payload))
            payload["data"]["name"] = "变更"
            with self.assertRaises(ValueError):
                server.sync_cloud(c, payload)

    def test_edited_version(self):
        """历史待验收作品也可另存，原图不被替换。"""
        with studio.db() as c:
            row = self.fixture(c)
            folder = self.root / "edits"
            folder.mkdir()
            edited = folder / "edited.png"
            Image.new("RGB", (16, 16), "red").save(edited)
            c.execute("update art set status=? where id=?", ("待验收", row["id"]))
            child = delivery.edited(c, row["id"], edited, "编辑")
            saved, dest = delivery.asset(c, child)
            self.assertTrue(dest.exists())
            self.assertTrue(Path(row["path"]).exists())
            self.assertEqual(saved["status"], "保留")

    def test_http_plan(self):
        """走 HTTP 冻结原图配置，不进入执行队列。"""
        headers = {"X-HueLoom": "local"}
        result = self.client.post(
            "/api/plan", json={"config": self.config, "title": "HTTP 测试"}, headers=headers
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(len(result.json()), 1)
        self.assertFalse(studio.tick())
        jobs = self.client.post("/api/state", json={}, headers=headers).json()["jobs"]
        self.assertEqual(jobs[0]["state"], "待确认")
        self.assertIsNone(jobs[0]["confirmed"])

    def test_file_change(self):
        """已有文件被用户替换后，禁止按数据库旧记录删除。"""
        with studio.db() as c:
            row = self.fixture(c)
            path = Path(row["path"])
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                studio.decide(c, row["id"], "删除")
            self.assertTrue(path.exists())

    def test_frozen_positive_prompt(self):
        """原图、已删除原图的独立放大均复制冻结正向词，不拿当前工作台值。"""
        with studio.db() as c:
            row = self.fixture(c)
            plan = json.loads(c.execute("select plan from jobs where id=?", (row["job"],)).fetchone()[0])
            expected = plan["summary"]["positive"]
            self.assertEqual(server.command(c,"positive-prompt",{"id":row["id"]})["positive"],expected)
            upscale_job = "b"*32
            c.execute("insert into jobs values(?,?,?,?,?,?,?)",
                      (upscale_job,"完成",studio.encode({"upscale":True,"origin":row["id"],"summary":{}}),"","","",studio.now()))
            self.assertEqual(server.frozen_positive(c,upscale_job),expected)
            studio.decide(c,row["id"],"删除")
            self.assertEqual(server.frozen_positive(c,upscale_job),expected)
            with self.assertRaises(ValueError):
                server.frozen_positive(c,"z"*32)
