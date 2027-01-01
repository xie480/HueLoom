"""组合分类及完整组合删除的实际 API 回归。"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import server
import studio
import workflow


class ComboCategoryTests(unittest.TestCase):
    """以独立 SQLite 和临时素材验证两类组合及依赖边界。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=os.environ["HUE_TEST_ROOT"])
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name, path in dict(HOME=root, DATABASE=root/"studio.sqlite", WORKS=root/"works").items():
            guard = patch.object(studio, name, path)
            guard.start()
            self.addCleanup(guard.stop)
        studio.init(import_combos=False)
        self.client = TestClient(server.app, base_url="http://"+server.HOST)
        self.headers = {"X-HueLoom":"local"}

    def call(self, op, data=None, status=200):
        response = self.client.post("/api/"+op, json=data or {}, headers=self.headers)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def add_category(self, name):
        return self.call("combo-category", dict(action="create",name=name))["id"]

    def create_combo(self, kind="lora", model="Anima", name="组合", category=None):
        data = dict(name=name)
        if kind == "full":
            data["config"] = workflow.catalog(model)
            for key in ("groups","cards","presets","profile"):
                data["config"].pop(key, None)
        else:
            data.update(workflow=model, cards=[])
        request=dict(kind=kind,data=data)
        if category is not None:
            request["category_id"]=category
        return self.call("save",request)

    def remove(self,key,rev,confirmed=True,status=200):
        return self.call("delete-combo",dict(id=key,rev=rev,confirmed=confirmed),status)

    def state(self):
        return self.call("state")

    def test_last_three_full_then_empty(self):
        """末尾三个和最后一个完整组合都可删，两模型通用且留存历史。"""
        keys=[self.create_combo(kind="full",model=n) for n in ("Anima","Krea2","Anima")]
        self.assertEqual(len(self.state()["records"]),3)
        for count,(key,rev) in zip((2,1,0),keys):
            self.remove(key,rev,False,400)
            self.remove(key,rev)
            self.assertEqual(len(self.state()["records"]),count)
            self.call("record",dict(id=key,rev=rev),400)
            with studio.db() as c:
                rows=c.execute("select rev,data from records where id=? order by rev",(key,)).fetchall()
                self.assertEqual(len(rows),2)
                self.assertIn("config",json.loads(rows[0]["data"]))
                self.assertTrue(json.loads(rows[1]["data"])["deleted"])
        studio.init(import_combos=False)
        self.assertEqual(self.state()["records"],[])

    def test_full_dependencies_and_historical_reference(self):
        """有效题材和默认绑定先解除，历史版本及生成记录不被修改。"""
        key,rev=self.create_combo(kind="full")
        other,ov=self.create_combo(kind="full")
        topic,tr=self.call("save",dict(kind="topic",data=dict(name="题材",binding=[key,rev])))
        default,dr=self.call("save",dict(kind="setting",data=dict(name="默认组合",binding=[key,rev])))
        with studio.db() as c:
            c.execute("insert into jobs values('old-job','完成',?,null,null,'',?)",
                (studio.encode(dict(graph={},config=dict(name="Anima"),summary={},binding=[key,rev])),studio.now()))
            before=tuple(c.execute("select * from jobs").fetchone())
        error=self.remove(key,rev,True,400)["error"]
        self.assertIn("题材",error)
        self.assertIn("默认组合",error)
        self.call("save",dict(kind="topic",key=topic,rev=tr,data=dict(name="题材",binding=[other,ov])))
        self.call("save",dict(kind="setting",key=default,rev=dr,data=dict(name="默认组合",binding=[key,rev],archived=True)))
        self.remove(key,rev)
        with studio.db() as c:
            self.assertEqual(tuple(c.execute("select * from jobs").fetchone()),before)
            old=c.execute("select data from records where id=? and rev=1",(topic,)).fetchone()
            self.assertEqual(json.loads(old[0])["binding"],[key,rev])
        self.call("save",dict(kind="topic",data=dict(name="不得重新绑定",binding=[key,rev])),400)

    def test_classification_create_save_move_rename_delete(self):
        """新增分类并用于两模型两类组合，移动/删除分类不改配置版本。"""
        a=self.add_category("角色")
        b=self.add_category("场景")
        self.call("combo-category",dict(action="create",name="角色"),400)
        self.call("combo-category",dict(action="create",name="未分类"),400)
        full,fv=self.create_combo(kind="full",model="Krea2",category=a)
        lora,lv=self.create_combo(model="Anima",category=a)
        old,ov=self.create_combo()
        with studio.db() as c:
            before=[tuple(row) for row in c.execute("select * from records order by rowid")]
        visible={r["id"]:r["category_id"] for r in self.state()["records"]}
        self.assertEqual(visible,{full:a,lora:a,old:""})
        self.call("combo-category-move",dict(id=lora,rev=lv,category_id=b,expected_category=""),400)
        self.call("combo-category-move",dict(id=lora,rev=lv,category_id=b,expected_category=a))
        self.assertEqual(self.call("record",dict(id=lora,rev=lv))["category_id"],b)
        self.call("combo-category",dict(action="rename",id=b,expected_name="场景",name="背景"))
        self.call("combo-category",dict(action="delete",id=a,expected_name="角色",confirmed=False),400)
        self.call("combo-category",dict(action="delete",id=b,expected_name="场景",confirmed=True),400)
        self.call("combo-category",dict(action="delete",id=a,expected_name="角色",confirmed=True))
        state=self.state()
        self.assertEqual({r["id"]:r["category_id"] for r in state["records"]},{full:"",lora:b,old:""})
        self.assertEqual(state["combo_categories"],[dict(id=b,name="背景")])
        with studio.db() as c:
            self.assertEqual([tuple(row) for row in c.execute("select * from records order by rowid")],before)
        self.call("combo-category",dict(action="delete",id=b,expected_name="背景",confirmed=True))
        studio.init(import_combos=False)
        self.assertEqual({r["category_id"] for r in self.state()["records"]},{""})

    def test_invalid_save_and_stale_category(self):
        """不存在的分类或过期分类写入不会创建组合或覆盖配置。"""
        a=self.add_category("角色")
        key,rev=self.create_combo(category=a)
        self.call("save",dict(kind="lora",data=dict(name="无效",cards=[]),category_id="missing"),400)
        self.call("combo-category-move",dict(id=key,rev=rev,category_id="",expected_category=a))
        self.call("save",dict(kind="lora",key=key,rev=rev,data=dict(name="旧表单",cards=[]),
                            category_id=a,expected_category=a),400)
        self.assertEqual(len(self.state()["records"]),1)
        self.remove(key,rev)
        self.assertEqual(self.state()["records"],[])
        self.assertEqual(self.state()["combo_categories"],[dict(id=a,name="角色")])


if __name__=="__main__":
    unittest.main()
