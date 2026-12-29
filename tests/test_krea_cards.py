"""Krea2 graph, API, persistence and compatibility against the real scanned source."""
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import anima_cards
import krea_cards
import server
import workflow
import studio
import delivery
import restore
from test_anima_cards import image


def config(spec):
    return {k: deepcopy(spec[k]) for k in ("name", "version", "values", "krea_layout")}


class KreaCardsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=r"D:\\Codex\\HueLoom\\temp")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "input").mkdir()
        (self.home / "mapping.json").write_bytes((workflow.HOME / "mapping.json").read_bytes())
        for module, key, value in [(workflow, "HOME", self.home), (server, "ROOT", self.home)]:
            ctx = patch.object(module, key, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.client = TestClient(server.app, base_url="http://" + server.HOST)
        self.spec = workflow.catalog("Krea2")
        self.anima = workflow.catalog("Anima")
        self.source = workflow.digest(workflow.source("Krea2"))
        self.file = "krea/test.safetensors"

    def tearDown(self):
        self.assertEqual(workflow.digest(workflow.source("Krea2")), self.source)
        self.assertEqual(workflow.catalog("Anima"), self.anima)

    def post(self, op, data, expected=200):
        r = self.client.post("/api/" + op, json=data, headers={"X-HueLoom": "local"})
        self.assertEqual(r.status_code, expected, r.text[:200])
        return r.json()

    def edit(self, spec, action, expected=200, **kwargs):
        with patch.object(server, "get", return_value=[self.file]):
            return self.post("anima-card-edit", dict(config=config(spec), default_layout=spec["default_layout"], action=action, **kwargs), expected)

    def test_both_stages_compile_preserve_original_edges_and_snapshot(self):
        old_cfg = config(self.spec)
        old_cfg.pop("krea_layout")
        old_plan = workflow.compile_plan(old_cfg, "old")
        first = self.edit(self.spec, "add", group="首采", file=self.file)
        second = self.edit(first["catalog"], "add", group="二采", file=self.file)
        a, b = first["changed"], second["changed"]
        self.assertTrue(a.startswith("535/lora_"))
        self.assertTrue(b.startswith("536/lora_"))
        new = second["config"]
        for key in (a, b):
            self.assertFalse(new["values"][key+"/on"])
            new["values"][key+"/on"] = True
            new["values"][key+"/strength"] = 0.75
        plan = workflow.compile_plan(new, "new")
        for k in (a, b):
            node, port = k.split("/")
            self.assertEqual(plan["graph"][node]["inputs"][port], {"on": True, "lora": self.file, "strength": 0.75})
            self.assertIn(k, [c["id"] for c in plan["summary"]["loras"]])
        for key in ("535", "536"):
            for port in ("model", "clip"):
                self.assertEqual(plan["graph"][key]["inputs"][port], old_plan["graph"][key]["inputs"][port])
        for key in ("500", "504", "505", "18", "19"):
            self.assertEqual(plan["graph"][key], old_plan["graph"][key])
        self.assertEqual(workflow.compile_plan(old_cfg, "old"), old_plan)
        moved = self.edit(second["catalog"], "move", id=a, target="535/lora_1", after=False)
        self.assertEqual(list(workflow.compile_plan(moved["config"], "new")["graph"]["535"]["inputs"]),
                         list(plan["graph"]["535"]["inputs"]))
        self.assertEqual(workflow.catalog("Krea2")["krea_layout"], moved["catalog"]["krea_layout"])
        self.assertEqual(len(workflow.catalog("Krea2", anima_cards.empty_layout())["cards"]), len(self.spec["cards"]))

    def test_trigger_stages_raw_config_and_zero_strength(self):
        first = self.edit(self.spec, "add", group="首采", file=self.file)
        second = self.edit(first["catalog"], "add", group="二采", file=self.file)
        cfg = second["config"]
        a,b = first["changed"],second["changed"]
        for card in second["catalog"]["cards"]:
            cfg["values"][card["id"]+"/on"] = False
        cfg["values"].update({
            "537/value":"main scene", "539/value":"negative", "18/text":"refine scene",
            a+"/on":True, a+"/strength":0.75, a+"/trigger_words":" @artist, one\n two ",
            b+"/on":True, b+"/strength":0.8, b+"/trigger_words":" second, @color ",
        })
        stored = deepcopy(cfg)
        plan = workflow.compile_plan(cfg, "trigger")
        self.assertEqual(plan["graph"]["537"]["inputs"]["value"], "@artist, one, two, main scene")
        self.assertEqual(plan["graph"]["18"]["inputs"]["text"], "second, @color, refine scene")
        self.assertEqual(plan["graph"]["539"]["inputs"]["value"], "negative")
        self.assertEqual(plan["summary"]["positive"], plan["graph"]["537"]["inputs"]["value"])
        self.assertEqual(plan["summary"]["second"], plan["graph"]["18"]["inputs"]["text"])
        self.assertEqual(plan["config"]["values"]["537/value"], "main scene")
        self.assertEqual(plan["config"]["values"]["18/text"], "refine scene")
        self.assertEqual(cfg,stored)
        self.assertEqual([m["trigger"] for m in plan["summary"]["loras"]], ["@artist, one, two", "second, @color"])
        for ident,prompt,port in [(a,"537","value"),(b,"18","text")]:
            node,slot = ident.split("/")
            self.assertNotIn("trigger_words", plan["graph"][node]["inputs"][slot])
            for enabled,weight,applied in [(True,0,False),(True,0.75,True),(False,0.75,False)]:
                t=deepcopy(cfg)
                t["values"][ident+"/on"]=enabled
                t["values"][ident+"/strength"]=weight
                p=workflow.compile_plan(t,"case")
                self.assertEqual(ident in [m["id"] for m in p["summary"]["loras"]], applied)
                base = cfg["values"][prompt+"/"+port]
                self.assertEqual(p["graph"][prompt]["inputs"][port] != base,applied)
        self.assertTrue(krea_cards.applies({"on":True,"strength":0,"strengthTwo":0.5}))
        self.assertFalse(krea_cards.applies({"on":True,"strength":0,"strengthTwo":0}))
        legacy = deepcopy(cfg)
        legacy["values"] = {k:v for k,v in legacy["values"].items() if not k.endswith("/trigger_words")}
        raw = workflow.compile_plan(legacy,"legacy")
        self.assertEqual(raw["graph"]["537"]["inputs"]["value"],"main scene")
        self.assertEqual(raw["graph"]["18"]["inputs"]["text"],"refine scene")
        self.assertNotIn(a+"/trigger_words",legacy["values"])
        bad=deepcopy(cfg);bad["values"][a+"/trigger_words"]=None
        with self.assertRaises(ValueError):
            workflow.compile_plan(bad,"bad")

    def test_delete_all_and_readd(self):
        spec = self.spec
        for key in [c["id"] for c in spec["cards"]]:
            spec = self.edit(spec, "delete", id=key)["catalog"]
        self.assertEqual(spec["cards"], [])
        plan = workflow.compile_plan(config(spec), "empty")
        self.assertEqual(plan["summary"]["loras"], [])
        self.assertFalse(krea_cards.ports(plan["graph"]))
        restored = self.edit(spec, "add", group="二采", file=self.file)
        self.assertEqual(len(restored["catalog"]["cards"]), 1)
        self.assertEqual(restored["catalog"]["cards"][0]["group"], "二采")

    def test_references_and_stale_invalid_layout(self):
        self.edit(self.spec, "add", expected=400, group="首采", file="absent")
        first = self.edit(self.spec, "add", group="二采", file=self.file)
        self.edit(self.spec, "add", expected=400, group="首采", file=self.file)
        key = first["changed"]
        cfg = first["config"]
        p = dict(config=cfg, id=key, expected=[], action="upload", images=[image("blue"), image("red")])
        r = self.post("anima-card-refs", p)
        self.assertEqual(len(r["refs"]), 2)
        self.post("anima-card-refs", p, 400)
        p.update(expected=r["refs"], action="cover", target=r["refs"][1])
        r2 = self.post("anima-card-refs", p)
        self.assertEqual(r2["refs"], r["refs"][::-1])
        corrupt = deepcopy(cfg)
        corrupt["krea_layout"]["added"][0]["group"] = "首采"
        self.post("catalog", {"name": "Krea2", "krea_layout": corrupt["krea_layout"]}, 400)
        with self.assertRaises(ValueError):
            workflow.compile_plan(corrupt, "bad")
        self.assertTrue((self.home / "krea-card-layout.json").exists())
        self.assertFalse((self.home / "anima-card-layout.json").exists())


    def test_layout_and_reference_backup_restore(self):
        first = self.edit(self.spec, "add", group="首采", file=self.file)
        self.post("anima-card-refs", dict(config=first["config"], id=first["changed"], expected=[], action="upload", images=[image("blue")]))
        db = self.home / "studio.sqlite"
        with patch.object(studio, "HOME", self.home), patch.object(studio, "DATABASE", db), patch.object(delivery, "HOME", self.home), patch.object(delivery, "DATABASE", db), patch.object(restore, "HOME", self.home):
            studio.init(import_combos=False)
            snapshot = Path(delivery.backup())
            dest = self.home / "restored"
            restore.recover(snapshot, dest)
            for name in ("krea-card-layout.json","anima-card-references.json"):
                self.assertEqual(json.loads((self.home / name).read_text(encoding="utf8")), json.loads((dest / name).read_text(encoding="utf8")))


if __name__ == "__main__":
    unittest.main()
