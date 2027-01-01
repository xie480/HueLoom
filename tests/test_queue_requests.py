"""通过真实本机 API 验证批次中的独立冻结请求。"""
import copy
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


class QueueRequestTests(unittest.TestCase):
    """隔离数据库和工作流，不启动生成执行器。"""

    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=os.environ["HUE_TEST_ROOT"])
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        for key,value in dict(HOME=root,DATABASE=root/"studio.sqlite",WORKS=root/"works").items():
            guard=patch.object(studio,key,value)
            guard.start()
            self.addCleanup(guard.stop)
        studio.init(import_combos=False)
        self.client=TestClient(server.app,base_url="http://"+server.HOST)
        self.headers={"X-HueLoom":"local"}

    def call(self,op,data=None,status=200):
        response=self.client.post("/api/"+op,json=data or {},headers=self.headers)
        self.assertEqual(response.status_code,status,response.text)
        return response.json()

    def payload(self,key,name="Anima",count=1,scenes=None):
        config=workflow.catalog(name)
        for k in ("groups","cards","presets","profile"):config.pop(k,None)
        keys=workflow.SEEDS[name]
        config["seed_modes"]={k:"random" for k in keys}
        if name=="Krea2":
            config["seed_modes"][keys[-1]]="custom"
            config["values"][keys[-1]]=987654
        else:
            config["values"]["2151:1/value"]=True
            config["values"]["2151:2/value"]="frozen direct prompt"
        return dict(request_id=key,config=config,count=count,scenes=scenes or [],title="合成批次")

    def queue(self):
        return self.call("state")["generation_queue"]

    def refs(self):
        rows=self.queue()
        return dict(ids=[r["id"] for r in rows],tokens=[r["token"] for r in rows],confirmed=True)

    def entries(self,key):
        with studio.db() as c:
            return json.loads(c.execute("select plans from generation_snapshots where id=?",(key,)).fetchone()[0])

    def test_single_request_and_fifo_launch(self):
        """删除中间请求不重编译、重排或覆盖其他冻结项；执行及重放核对令牌。"""
        a,b="a"*32,"b"*32
        first=self.payload(a,count=2,scenes=["first scene","second scene"])
        self.call("queue-stage",first)
        self.call("queue-stage",self.payload(b,name="Krea2"))
        prior=self.entries(a)
        other=self.entries(b)
        original=self.refs()
        detail=self.call("queue-detail",dict(id=a))
        self.assertEqual([r["id"] for r in detail["requests"]],[r["id"] for r in prior])
        for entry,request in zip(prior,detail["requests"]):
            summary=entry["plan"]["summary"]
            self.assertEqual(request["count"],1)
            self.assertEqual(request["state"],"draft")
            self.assertEqual(request["model"],summary["model"])
            self.assertEqual(request["size"],summary["size"])
            self.assertEqual(request["loras"],summary["loras"])
            self.assertEqual(request["prompts"]["positive"],summary["positive"])
            self.assertEqual(request["seeds"],[dict(mode="random",value=summary["seeds"][0])])
        self.assertIn("first scene",detail["requests"][0]["prompts"]["positive"])
        self.assertIn("second scene",detail["requests"][2]["prompts"]["positive"])
        krea=self.call("queue-detail",dict(id=b))["requests"][0]
        self.assertEqual(krea["seeds"][1],dict(mode="custom",value=987654))
        removal=dict(id=a,token=detail["token"],request_id=prior[1]["id"],confirmed=True)
        self.call("queue-remove-request",dict(removal,confirmed=False),400)
        self.call("queue-remove-request",removal)
        self.assertEqual(self.entries(a),[prior[0],prior[2],prior[3]])
        self.assertEqual(self.entries(b),other)
        self.assertTrue(self.call("queue-stage",first)["replay"])
        self.assertEqual(len(self.entries(a)),3)
        self.call("queue-remove-request",dict(removal,request_id=prior[0]["id"]),400)
        self.call("queue-start",original,400)
        self.call("queue-start",dict(ids=[a,b],confirmed=True),400)
        self.call("queue-remove",dict(id=a,confirmed=True),400)
        refs=self.refs()
        expected=[prior[i]["id"] for i in (0,2,3)]+[other[0]["id"]]
        result=self.call("queue-start",refs)
        self.assertEqual([r["id"] for r in result],expected)
        self.assertEqual(self.call("queue-start",refs),result)
        self.call("queue-start",original,400)
        self.call("queue-start",dict(ids=[a,b],confirmed=True),400)
        with studio.db() as c:
            rows=c.execute("select id,state,plan from jobs order by rowid").fetchall()
            self.assertEqual([r["id"] for r in rows],expected)
            self.assertTrue(all(r["state"]=="排队" for r in rows))
            for row,entry in zip(rows,[prior[0],prior[2],prior[3],other[0]]):
                plan=json.loads(row["plan"])
                self.assertEqual(plan["config"],entry["plan"]["config"])
                self.assertEqual(plan["graph"],entry["plan"]["graph"])
        self.assertEqual(self.queue(),[])
        self.call("queue-detail",dict(id=a),400)
        self.call("queue-remove-request",removal,400)

    def test_clear_and_last_request(self):
        """清空草稿须确认并核对当前列表，不能删除已提交的作业。"""
        a,b,c,d=("a"*32,"b"*32,"c"*32,"d"*32)
        self.call("queue-stage",self.payload(a))
        launched=self.call("queue-start",self.refs())
        self.call("queue-stage",self.payload(b))
        detail=self.call("queue-detail",dict(id=b))
        result=self.call("queue-remove-request",dict(id=b,token=detail["token"],request_id=detail["requests"][0]["id"],confirmed=True))
        self.assertEqual(result["state"],"removed")
        self.assertEqual(self.queue(),[])
        p=self.payload(c,count=2)
        self.call("queue-stage",p)
        stale=self.refs()
        self.call("queue-stage",self.payload(d,count=3))
        self.call("queue-clear",stale,400)
        self.call("queue-clear",dict(self.refs(),confirmed=False),400)
        with studio.db() as con:
            jobs=[tuple(row) for row in con.execute("select * from jobs order by rowid")]
        self.assertEqual(self.call("queue-clear",self.refs()),dict(groups=2,count=5))
        self.assertEqual(self.queue(),[])
        self.assertEqual(self.call("queue-stage",p)["state"],"removed")
        with studio.db() as con:
            self.assertEqual([tuple(row) for row in con.execute("select * from jobs order by rowid")],jobs)
            self.assertEqual(con.execute("select id from jobs").fetchone()[0],launched[0]["id"])
        studio.init(import_combos=False)
        self.assertEqual(self.queue(),[])

    def test_old_preview_migration_preserves_plan(self):
        """旧版摘要缺少令牌时只补元数据，冻结图和种子字节保持不变。"""
        a="a"*32
        self.call("queue-stage",self.payload(a,count=2))
        with studio.db() as c:
            row=c.execute("select plans,preview from generation_snapshots where id=?",(a,)).fetchone()
            plans=row["plans"]
            preview=json.loads(row["preview"])
            preview.pop("token")
            c.execute("update generation_snapshots set preview=? where id=?",(studio.encode(preview),a))
        refreshed=self.queue()[0]
        self.assertEqual(refreshed["count"],2)
        self.assertEqual(self.call("queue-detail",dict(id=a))["token"],refreshed["token"])
        with studio.db() as c:
            self.assertEqual(c.execute("select plans from generation_snapshots where id=?",(a,)).fetchone()[0],plans)


if __name__=="__main__":unittest.main()
