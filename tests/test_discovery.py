"""候选导入、去重、删除墓碑和原子确认回归；全部使用合成数据和隔离库。"""
import copy
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import discovery
import server
import studio


def candidate(ident="candidate-01", group="明日方舟", category="小剧场", title="合成题材·雨后的约定",
              url="https://example.org/works/01?utm_source=synthetic"):
    return dict(id=ident, group=group, category=category, title=title, summary="合成测试简述",
                characters=["测试角色"], persona="博士" if category == "小剧场" else "",
                direction="合成原创意图",
                source=dict(url=url, author="合成作者", type="图文", evidence="测试：1–2/2，非真实检索"),
                panels=[dict(visual="雨后的测试画面，暖色室内光", caption="合成配文")])


def bundle(items=(), run_id="test-run-1", date="2026-12-27", coverage=None):
    return dict(schema_version=1, run_id=run_id, date=date, candidates=list(items),
                coverage=[] if coverage is None else coverage)


def brief(ident="brief-01", group="明日方舟", category="小剧场",
          form="连续小剧场", title="合成新题材", url="https://example.org/brief/01"):
    item = candidate(ident, group, category, title, url)
    item.pop("panels")
    item["canon"] = [dict(url="https://example.org/canon/character",title="合成设定",
                          evidence="合成人物设定证据")]
    if category == "小剧场":
        item.update(format=form, relationships="合成关系", conflict="合成冲突")
        if form == "多人反应集":
            item["characters"].append("测试角色乙")
    else:
        item["popularity"] = "合成长期人气与近期热点依据"
    return item


def bundle_v2(items=(), run_id="brief-run", date="2027-01-01"):
    return dict(bundle(items,run_id,date), schema_version=2)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.executescript("""
        create table records(id text, rev integer, kind text, data text,
            stamp text, primary key(id, rev));
        create table jobs(id text primary key);
        create table art(id text primary key);
        create table inbox(id text primary key, result text, payload text);
        """)
        self.db.execute("insert into records values('combo',1,'full','{\"name\":\"Synthetic combo\"}','test')")
        self.db.commit()

    def run_tx(self, fn, data):
        with self.db:
            self.db.execute("begin immediate")
            return fn(self.db, data)

    def imp(self, payload):
        return self.run_tx(discovery.import_candidates, payload)

    def listing(self, **payload):
        return self.run_tx(discovery.list_candidates, payload)

    def action(self, **payload):
        return self.run_tx(discovery.act, payload)

    def test_v2_forms_and_v1_replay_are_independent(self):
        old = bundle([candidate()], "old-run")
        self.imp(old)
        original = self.listing(date="2026-12-27")["candidates"][0]["data"]
        new = bundle_v2([
            brief("single",form="单图情境",title="合成单图"),
            brief("reaction",form="多人反应集",title="合成反应集"),
            brief("series",form="连续小剧场",title="合成连贯"),
            brief("illustration",group="Nikke",category="精美插画",title="合成插画"),
        ])
        result = self.imp(new)
        self.assertEqual(result["imported"],4)
        listing = self.listing(date="2027-01-01")["candidates"]
        self.assertEqual({r["data"]["format"] for r in listing if r["category"]=="小剧场"},set(discovery.STORY_FORMS))
        self.assertTrue(all(r["data"]["schema_version"]==2 and "panels" not in r["data"] for r in listing))
        self.assertTrue(self.imp(new)["replay"])
        self.assertTrue(self.imp(old)["replay"])
        self.assertEqual(self.listing(date="2026-12-27")["candidates"][0]["data"],original)
        self.assertNotIn("schema_version",original)
        self.assertIn("panels",original)
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0],0)
        confirmed = self.action(id="reaction",action="confirm",confirmed=True,
                                topic=dict(name="合成正式题材",binding=["combo",1],summary="合成框架"))
        self.assertEqual(confirmed["status"],"confirmed")
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0],0)
        self.assertEqual(self.db.execute("select count(*) from art").fetchone()[0],0)

    def test_v2_rejects_storyboard_and_invalid_structures(self):
        good = brief(form="多人反应集")
        for fields_to_change in [
            dict(panels=[]),dict(caption="禁止"),dict(prompt="禁止"),
            dict(format="其他"),dict(characters=["甲"]),dict(characters=["甲","甲"]),
            dict(persona=""),dict(relationships=""),dict(conflict=""),dict(canon=[]),
            dict(canon=[dict(url="http://example.org/canon",title="合成",evidence="合成")]),
            dict(canon=[dict(url="https://example.org/canon",title="合成",evidence="合成",prompt="禁止")]),
        ]:
            with self.subTest(fields=fields_to_change):
                bad = dict(good,**fields_to_change)
                with self.assertRaises(ValueError):
                    self.imp(bundle_v2([bad]))
        for changes in [dict(popularity=""),dict(characters=[]),dict(persona="博士"),dict(format="单图情境")]:
            with self.subTest(illustration=changes):
                bad = dict(brief(category="精美插画"),**changes)
                with self.assertRaises(ValueError):
                    self.imp(bundle_v2([bad]))
        self.assertEqual(self.listing(date="all")["candidates"],[])

    def test_v2_same_original_intent_dedupes_v1(self):
        entry = candidate()
        self.imp(bundle([entry]))
        updated = brief(ident="new-id",title=entry["title"],url=entry["source"]["url"])
        result = self.imp(bundle_v2([updated]))
        self.assertEqual(result["duplicates"],1)
        self.assertEqual(result["duplicate_items"][0]["existing_id"],entry["id"])
        self.assertIn("panels",self.listing(date="all")["candidates"][0]["data"])

    def test_exact_replay_and_run_conflict(self):
        p = bundle([candidate()])
        first = self.imp(p)
        self.assertEqual((first["imported"], first["replay"]), (1, False))
        replay = self.imp(dict(reversed(list(p.items()))))
        self.assertTrue(replay["replay"])
        self.assertEqual(replay["added_ids"], first["added_ids"])
        changed = copy.deepcopy(p)
        changed["candidates"][0]["summary"] = "不同"
        with self.assertRaises(ValueError):
            self.imp(changed)
        self.assertEqual(self.listing()["counts"]["pending"], 1)
        self.assertEqual(len(self.listing()["runs"]), 1)

    def test_cross_day_source_normalization_and_distinct_intent(self):
        one = candidate()
        self.imp(bundle([one]))
        duplicate = candidate("another-id", url="https://EXAMPLE.ORG/works/01/#tracking")
        different = candidate("another-idea", title="合成题材·新的原创意图", url=duplicate["source"]["url"])
        report = self.imp(bundle([duplicate, different], "test-run-2", "2026-12-28"))
        self.assertEqual((report["imported"], report["duplicates"]), (1, 1))
        self.assertEqual(report["duplicate_items"][0]["existing_id"], one["id"])
        self.assertEqual(self.listing()["candidates"][0]["id"], different["id"])
        self.assertEqual(self.listing(date="2026-12-27")["candidates"][0]["id"], one["id"])

    def test_intent_key_survives_title_change(self):
        one = dict(candidate(), intent_key="scene:rain-and-promise")
        self.imp(bundle([one]))
        other = dict(candidate("different-id", title="改名", url="https://example.org/works/01"), intent_key=one["intent_key"])
        self.assertEqual(self.imp(bundle([other], "later", "2026-12-28"))["duplicates"], 1)

    def test_delete_ignore_no_reappearance(self):
        self.imp(bundle([candidate(), candidate("candidate-02", title="第二个方向")]))
        for ident, action in [("candidate-01", "delete"), ("candidate-02", "ignore")]:
            result = self.action(id=ident, action=action, confirmed=True)
            self.assertEqual(result["status"], "ignored")
            self.assertEqual(self.action(id=ident, action=action, confirmed=True), result)
        self.assertEqual(self.listing()["candidates"], [])
        hidden = self.listing(status="ignored")["candidates"]
        self.assertEqual([r["status"] for r in hidden], ["ignored", "ignored"])
        self.assertEqual(hidden[0]["data"]["title"], candidate()["title"])
        again = self.imp(bundle([candidate("new-id"), candidate("new-id-2", title="第二个方向")], "new-day", "2026-12-28"))
        self.assertEqual((again["imported"], again["duplicates"]), (0, 2))
        self.assertEqual({x["status"] for x in again["duplicate_items"]}, {"ignored"})
        self.assertEqual(self.listing()["candidates"], [])
        with self.assertRaises(ValueError):
            self.action(id="candidate-01", action="confirm", confirmed=True, topic=dict(name="不复活", binding=["combo", 1]))
        profile=discovery.read_feedback(self.db,{})
        self.assertEqual(profile["counts"], {"adopted":0,"ignored":2})
        self.assertEqual(self.db.execute("select count(*) from discovery_feedback").fetchone()[0],2)

    def test_explicit_profile_revisions_and_legacy_tombstones(self):
        new = brief("current",title="今夜的合成情境")
        new["direction"] = "框架；【系列归属·仅创作本项】合成系列；共同母题；本项角度【BGM备选】\n1. 合成曲目"
        new["intent_key"] = "synthetic-unique"
        self.imp(bundle_v2([new, brief("legacy-deleted",title="历史删除"), brief("legacy-ignored",title="历史忽略")]))
        with self.db:
            self.db.execute("update discovery_candidates set status='deleted',payload='{}' where id='legacy-deleted'")
            self.db.execute("update discovery_candidates set status='ignored' where id='legacy-ignored'")
        empty = discovery.read_feedback(self.db,{})
        self.assertEqual(empty["total"],0)
        ignored = self.listing(status="ignored")["candidates"]
        self.assertEqual({r["status"] for r in ignored},{"deleted","ignored"})
        for old in ("legacy-deleted","legacy-ignored"):
            with self.assertRaises(ValueError):
                self.action(id=old,action="adopt",confirmed=True)
        self.action(id="legacy-deleted",action="ignore",confirmed=True)
        self.assertEqual(discovery.read_feedback(self.db,{})["total"],0)

        self.action(id="current",action="adopt",confirmed=True)
        self.action(id="current",action="adopt",confirmed=True)
        p = discovery.read_feedback(self.db,{})
        self.assertEqual(p["counts"],{"adopted":1,"ignored":0})
        self.assertEqual(p["items"][0]["revision"],1)
        self.assertEqual(p["items"][0]["series"],"合成系列")
        self.assertEqual(p["items"][0]["intent_key"],"synthetic-unique")
        self.assertTrue(p["latest_feedback_at"])
        self.assertNotIn("source",p["items"][0])
        self.assertNotIn("direction",p["items"][0])
        self.assertNotIn("合成曲目",str(p))
        self.action(id="current",action="delete",confirmed=True)
        self.action(id="current",action="ignore",confirmed=True)
        p = discovery.read_feedback(self.db,{})
        self.assertEqual(p["counts"],{"adopted":0,"ignored":1})
        self.assertEqual(p["items"][0]["revision"],2)
        self.assertEqual(self.db.execute("select count(*) from discovery_feedback").fetchone()[0],2)
        self.action(id="current",action="adopt",confirmed=True)
        self.assertEqual(discovery.read_feedback(self.db,{})["items"][0]["revision"],3)
        with self.db:
            # Administrative clear is not a user preference and cannot create a feedback event.
            self.db.execute("update discovery_candidates set status='deleted',payload='{}' where id='current'")
        self.assertEqual(discovery.read_feedback(self.db,{})["counts"],{"adopted":1,"ignored":0})
        self.assertEqual(self.db.execute("select count(*) from discovery_feedback").fetchone()[0],3)
        with self.assertRaises(ValueError):
            self.action(id="current",action="adopt",confirmed=True)
        self.assertTrue(self.imp(bundle_v2([new, brief("legacy-deleted",title="历史删除"), brief("legacy-ignored",title="历史忽略")]))["replay"])
        self.assertEqual(discovery.read_feedback(self.db,{})["total"],1)
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0],0)
        self.assertEqual(self.db.execute("select count(*) from art").fetchone()[0],0)

    def test_coverage_and_zero_candidates(self):
        complete = [dict(group=g, attempted=True, status="completed", note="合成覆盖，无候选") for g in discovery.GROUPS]
        receipt = self.imp(bundle([], coverage=complete))
        self.assertEqual(receipt["coverage_status"], "completed")
        self.assertEqual(receipt["received"], 0)
        self.assertEqual(self.listing()["dates"], ["2026-12-27"])
        partial = self.imp(bundle([], "limited", "2026-12-28", coverage=[
            dict(group="明日方舟", attempted=True, status="limited", note="合成访问限制")]))
        self.assertEqual(partial["coverage_status"], "limited")
        self.assertEqual(len(partial["coverage"]), 12)
        self.assertEqual(partial["coverage"][1]["status"], "unreported")

    def test_atomic_failed_import(self):
        self.imp(bundle([]))
        invalid = candidate("bad", url="javascript:alert(1)")
        with self.assertRaises(ValueError):
            self.imp(bundle([candidate(), invalid], "bad-run"))
        self.assertEqual(self.listing()["counts"]["pending"], 0)
        self.assertEqual(len(self.listing()["runs"]), 1)
        self.imp(bundle([candidate()], "good-run"))
        # Reusing a stable id with other intent rolls back earlier writes in the same packet.
        conflict = candidate(title="不一样的意图")
        with self.assertRaises(ValueError):
            self.imp(bundle([candidate("new-in-packet", title="前置合法"), conflict], "collision"))
        self.assertEqual(self.listing()["counts"]["pending"], 1)

    def test_caps_and_invalid_fields(self):
        self.imp(bundle([]))
        invalid = [
            dict(candidate(), persona=""), dict(candidate(), token="secret"),
            dict(candidate(), source=dict(url="https://user:pass@example.org/private", author="x", type="图文", evidence="x")),
            dict(candidate(), source=dict(url="https://127.0.0.1/test", author="x", type="图文", evidence="x")),
            dict(candidate(), group="未知"), dict(candidate(), panels=[]),
        ]
        for item in invalid:
            with self.subTest(item=item.get("id")):
                with self.assertRaises(ValueError):
                    self.imp(bundle([item], "bad"))
        items = [candidate("x"+str(i), title="不同"+str(i)) for i in range(4)]
        with self.assertRaises(ValueError):
            self.imp(bundle(items, "too-many"))
        self.imp(bundle(items[:3], "first-three"))
        with self.assertRaises(ValueError):
            self.imp(bundle(items[3:], "too-many-later"))
        self.assertEqual(self.listing()["counts"]["pending"], 3)

    def test_adopt_without_topic_preserves_candidate_and_legacy_status(self):
        self.imp(bundle([candidate()]))
        original=self.listing()["candidates"][0]["data"]
        with self.assertRaises(ValueError):
            self.action(id="candidate-01",action="adopt",confirmed=False)
        with self.assertRaises(ValueError):
            self.action(id="candidate-01",action="adopt",confirmed=True,topic={})
        result=self.action(id="candidate-01",action="adopt",confirmed=True)
        self.assertEqual(result,{"id":"candidate-01","status":"confirmed","topic":None})
        self.assertEqual(self.action(id="candidate-01",action="adopt",confirmed=True),result)
        current=self.listing(status="confirmed")["candidates"][0]
        self.assertEqual(current["data"],original)
        self.assertIsNone(current["topic"])
        self.assertEqual(self.db.execute("select count(*) from records where kind='topic'").fetchone()[0],0)
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0],0)

    def test_confirm_requires_binding_and_user_approval(self):
        self.imp(bundle([candidate()]))
        topic = dict(name="合成正式题材", binding=["combo", 1], summary="用户核对后总结")
        with self.assertRaises(ValueError):
            self.action(id="candidate-01", action="confirm", confirmed=False, topic=topic)
        with self.assertRaises(ValueError):
            self.action(id="candidate-01", action="confirm", confirmed=True,
                        topic=dict(topic, binding=["missing", 1]))
        self.assertEqual(self.listing()["counts"]["pending"], 1)
        self.assertEqual(self.db.execute("select count(*) from records where kind='topic'").fetchone()[0], 0)
        result = self.action(id="candidate-01", action="confirm", confirmed=True, topic=topic)
        self.assertEqual(result["status"], "confirmed")
        saved = studio.record(self.db, *result["topic"])
        self.assertEqual(saved["data"]["discovery_candidate_id"], "candidate-01")
        self.assertEqual(saved["data"]["source"], "https://example.org/works/01")
        self.assertEqual(self.action(id="candidate-01", action="confirm", confirmed=True, topic=topic), result)
        self.assertEqual(self.action(id="candidate-01", action="adopt", confirmed=True), result)
        self.assertEqual(self.db.execute("select count(*) from records where kind='topic'").fetchone()[0], 1)
        self.assertEqual(self.db.execute("select count(*) from jobs").fetchone()[0], 0)
        self.assertEqual(self.db.execute("select count(*) from art").fetchone()[0], 0)
        self.assertEqual(self.db.execute("select count(*) from inbox").fetchone()[0], 0)

    def test_all_groups_full_daily_target_and_concrete_anime(self):
        coverage = [dict(group=g, attempted=True, status="completed", note="合成回执") for g in discovery.GROUPS]
        items = []
        for index, group in enumerate(discovery.GROUPS):
            for slot in range(3):
                item = candidate(f"group-{index}-{slot}", group=group, title=f"合成不同方向 {index}-{slot}")
                if group == "热门番剧":
                    item["ip"] = "合成番剧名称"
                items.append(item)
        self.assertEqual(self.imp(bundle(items, coverage=coverage))["imported"], 36)
        self.assertEqual(self.listing()["counts"]["pending"], 36)
        with self.assertRaises(ValueError):
            self.imp(bundle([candidate("new-anime", group="热门番剧")], "missing-ip", "2026-12-28"))

    def test_filter_group_category_and_date(self):
        self.imp(bundle([candidate(), candidate("2", group="Nikke", category="精美插画")]))
        self.assertEqual(len(self.listing(group="Nikke", category="精美插画")["candidates"]), 1)
        self.assertEqual(self.listing(group="明日方舟", category="精美插画")["candidates"], [])
        self.assertEqual(self.listing(date="2000-01-01")["candidates"], [])

    def test_all_dates_filters_counts_and_receipts(self):
        self.assertEqual(self.listing(date="all")["date"], "all")
        self.assertEqual(self.listing(date="all")["candidates"], [])
        self.imp(bundle([candidate(), candidate("old-nikke", group="Nikke", category="精美插画")]))
        self.imp(bundle([candidate("new-ark", title="新的方向"), candidate("new-nikke", group="Nikke", category="精美插画", title="Nikke新方向")], "next", "2026-12-28"))
        self.action(id="old-nikke", action="ignore", confirmed=True)
        self.imp(bundle([], "empty", "2026-12-29"))
        self.assertEqual(self.listing()["candidates"], [])
        all_rows = self.listing(date="all", status="all")
        self.assertEqual(all_rows["counts"]["pending"], 3)
        self.assertEqual(all_rows["counts"]["ignored"], 1)
        self.assertEqual([r["date"] for r in all_rows["candidates"]], ["2026-12-28"]*2+["2026-12-27"]*2)
        self.assertEqual([r["date"] for r in all_rows["runs"]], ["2026-12-29","2026-12-28","2026-12-27"])
        self.assertEqual([r["id"] for r in self.listing(date="all", group="Nikke", category="精美插画")["candidates"]], ["new-nikke"])
        self.assertEqual([r["id"] for r in self.listing(date="all", group="Nikke", status="ignored")["candidates"]], ["old-nikke"])
        self.assertEqual(len(self.listing(date="2026-12-27", status="all")["candidates"]), 2)
        with self.assertRaises(ValueError):
            self.listing(date="invalid")

    def test_real_loopback_api_isolated(self):
        # Only a synthetic SQLite database inside the explicitly selected test root.
        sandbox = Path(os.getenv("HUE_TEST_ROOT", str(Path("D:/Codex/HueLoom/temp") if Path("D:/Codex").exists() else Path(tempfile.gettempdir()) / "HueLoom-test"))).resolve()
        sandbox.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=sandbox) as folder:
            root = Path(folder)
            with (patch.object(studio,"HOME",root), patch.object(studio,"DATABASE",root/"synthetic.sqlite"),
                  patch.object(studio,"WORKS",root/"works")):
                studio.init(import_combos=False)
                client = TestClient(server.app, base_url="http://"+server.HOST)
                headers = {"X-HueLoom":"local"}
                p = bundle([candidate()])
                self.assertEqual(client.post("/api/candidate-import",json=p).status_code,403)
                result = client.post("/api/candidate-import",json=p,headers=headers)
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(result.json()["imported"],1)
                self.assertEqual(client.post("/api/candidate-list",json={},headers=headers).json()["counts"]["pending"],1)
                self.assertEqual(client.post("/api/candidate-action",json={"id":"candidate-01","action":"delete","confirmed":True},headers=headers).status_code,200)
                self.assertTrue(client.post("/api/candidate-import",json=p,headers=headers).json()["replay"])
                self.assertEqual(client.post("/api/candidate-list",json={},headers=headers).json()["candidates"],[])
                self.assertEqual(client.post("/api/state",json={},headers=headers).json()["jobs"],[])
