"""隔离 API 测试：仅删除 LoRA 组合的可选入口，而非模型、版本或任务。"""

import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import generation_queue
import server
import studio


class LoraComboDeletionTests(unittest.TestCase):
    """在独立数据库中通过真实 FastAPI 路由验证删除边界。"""

    def setUp(self):
        """隔离数据库、工作目录及服务请求。"""
        temp = tempfile.TemporaryDirectory(dir=os.environ["HUE_TEST_ROOT"])
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name, value in dict(HOME=self.root, DATABASE=self.root / "studio.sqlite",
                                WORKS=self.root / "works").items():
            guard = patch.object(studio, name, value)
            guard.start()
            self.addCleanup(guard.stop)
        studio.init(import_combos=False)
        self.client = TestClient(server.app, base_url="http://" + server.HOST)
        self.headers = {"X-HueLoom": "local"}

    def call(self, op, payload=None, status=200):
        """使用真实 API 并核对状态码。"""
        response = self.client.post("/api/" + op, json=payload or {}, headers=self.headers)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def create(self, name="合成组合", workflow="Anima", key=None, rev=0, archived=False):
        """按业务入口保存一个合成的 LoRA 子组合。"""
        return self.call("save", dict(kind="lora", key=key, rev=rev, data=dict(
            name=name, workflow=workflow, cards=[dict(id="fixture", file="fixture.safetensors",
                                                      enabled=True, strength=0.7)], archived=archived)))

    def remove(self, key, rev, confirmed=True, status=200):
        """只通过显式删除接口发出确认。"""
        return self.call("delete-lora-combo", dict(id=key, rev=rev, confirmed=confirmed), status)

    def visible(self):
        """读取当前组合库中的所有可见记录。"""
        return {x["id"] for x in self.call("state")["records"]}

    def test_confirmed_latest_only(self):
        """拒绝取消、未确认、旧版本和布尔版本号；确认后隐藏全部历史。"""
        key, rev = self.create()
        self.assertEqual(self.remove(key, rev, False, 400)["error"], "请先确认删除组合")
        self.remove(key, rev, 1, 400)
        self.remove(key, True, True, 400)
        self.create(key=key, rev=rev)
        self.remove(key, rev, True, 400)
        self.assertIn(key, self.visible())
        self.assertEqual(self.remove(key, 2), dict(id=key, rev=3, deleted=True))
        self.assertNotIn(key, self.visible())
        self.remove(key, 2, True, 400)
        for version in (1, 2, 3):
            self.call("record", dict(id=key, rev=version), 400)
        self.call("save", dict(kind="lora", key=key, rev=3,
                               data=dict(name="复活", cards=[])), 400)
        self.call("combo-refs", dict(id=key, rev=2, action="remove", expected=[], target="x"), 400)
        with studio.db() as c:
            rows = c.execute("select rev,data from records where id=? order by rev", (key,)).fetchall()
            self.assertEqual([x["rev"] for x in rows], [1, 2, 3])
            self.assertEqual(json.loads(rows[0]["data"])["cards"][0]["file"], "fixture.safetensors")
            self.assertTrue(json.loads(rows[-1]["data"])["deleted"])

    def test_scope_and_same_name(self):
        """同名维持独立编号，完整组合、题材和另一模型均不误删。"""
        a, ar = self.create(workflow="Anima")
        k, kr = self.create(workflow="Krea2")
        with studio.db() as c:
            c.execute("insert into records values('full',1,'full',?,?)", (studio.encode(dict(name="完整组合")), studio.now()))
            c.execute("insert into records values('topic',1,'topic',?,?)", (studio.encode(dict(name="题材")), studio.now()))
        self.remove("full", 1, True, 400)
        self.remove("topic", 1, True, 400)
        self.remove("missing", 1, True, 400)
        self.remove(a, ar)
        self.assertEqual(self.visible(), {k, "full", "topic"})
        self.remove(k, kr)
        self.assertEqual(self.visible(), {"full", "topic"})

    def test_archived_and_reimport(self):
        """归档组合可删除，重新执行导入也不会恢复已删除编号。"""
        key, rev = self.create(archived=True)
        self.remove(key, rev)
        imported = dict(name="旧导入组合", cards=[dict(id="fixture", file="fixture.safetensors",
                                                       strength=0.7, enabled=True)])
        legacy_id = uuid.uuid5(uuid.NAMESPACE_URL, studio.encode(imported["cards"])).hex
        with patch.object(studio, "imports", return_value=[imported]):
            studio.init()
            self.assertIn(legacy_id, self.visible())
            self.remove(legacy_id, 1)
            studio.init()
        self.assertNotIn(key, self.visible())
        self.assertNotIn(legacy_id, self.visible())

    def test_files_and_frozen_data_unchanged(self):
        """保留模型、参考图、作品路径、任务、快照以及其他组合的原始数据。"""
        key, rev = self.create()
        model = self.root / "fixture.safetensors"
        reference = self.root / "reference.png"
        artwork = self.root / "artwork.png"
        for path, content in ((model,b"fixture model"),(reference,b"fixture reference"),(artwork,b"fixture artwork")):
            path.write_bytes(content)
        with studio.db() as c:
            generation_queue.setup(c)
            c.execute("insert into combo_previews values(?,?)", (key, studio.encode([reference.name])))
            c.execute("insert into jobs values('job','完成',?,null,null,'',?)",
                      (studio.encode(dict(graph={}, config=dict(name="Anima"), summary={}, title="冻结任务")), studio.now()))
            c.execute("insert into art values('art','job',?,'保留',1,'{}','hash',?)", (str(artwork), studio.now()))
            c.execute("insert into generation_snapshots values(?,?,?,?,?,?,?)",
                      ("a"*32, "digest", "draft", "[]", studio.encode(dict(id="a"*32)), studio.now(), None))
            before = {table:[tuple(row) for row in c.execute("select * from " + table)]
                      for table in ("jobs","art","generation_snapshots","combo_previews")}
        self.remove(key, rev)
        with studio.db() as c:
            for table, rows in before.items():
                self.assertEqual([tuple(row) for row in c.execute("select * from " + table)], rows)
        self.assertEqual(model.read_bytes(), b"fixture model")
        self.assertEqual(reference.read_bytes(), b"fixture reference")
        self.assertEqual(artwork.read_bytes(), b"fixture artwork")


if __name__ == "__main__":
    unittest.main()
