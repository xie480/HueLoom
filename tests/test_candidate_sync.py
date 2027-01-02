"""Headless candidate handoff: real subprocess, isolated synthetic SQLite, no services."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class CandidateSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.db = self.home / "studio.sqlite"
        self.package = self.home / "package.json"
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executescript("""
            create table records(id text, rev integer, kind text, data text, stamp text, primary key(id,rev));
            create table jobs(id text primary key,state text,plan text,confirmed text,remote text,detail text,stamp text);
            create table art(id text primary key,job text,path text,status text,size integer,info text,hash text,stamp text);
            create table inbox(id text primary key, result text, payload text);
            insert into records values('r',1,'topic','{}','stamp');
            insert into jobs values('j','test','{}',null,null,null,'stamp');
            insert into art values('a','j','synthetic','test',5,'{}','sha','stamp');
            insert into inbox values('existing','test','{}');
            """)
        self.payload = {"schema_version": 1,"run_id":"synthetic","date":"2026-12-27",
                        "candidates": [{"id":"synth","group":"Nikke","category":"小剧场",
                            "title":"测试","summary":"测试","characters":["测试"],"persona":"指挥官",
                            "direction":"测试","source":{"url":"https://example.org/test","author":"测试",
                                "type":"图文","evidence":"合成测试"},
                            "panels":[{"visual":"测试","caption":"测试"}]}],"coverage":[]}
        self.package.write_text(json.dumps(self.payload),encoding="utf-8")

    def call(self, *args, db=None, success=True):
        p = subprocess.run([sys.executable,"-B",str(ROOT/"candidate_sync.py"),"--db",
                            str(db or self.db),*args], cwd=self.home,
                           env=dict(os.environ,HUE_HOME=str(self.home/"untouched-home"),
                                    COMFY_ROOT=str(self.home/"missing-comfy"),HUE_WORKS=str(self.home/"missing-works")),
                           capture_output=True,text=True,encoding="utf-8",timeout=30)
        self.assertEqual(p.returncode == 0,success,p.stderr)
        return json.loads(p.stdout if success else p.stderr) if p.returncode != 2 else {}

    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            return {t:(c.execute("select sql from sqlite_master where name=?",(t,)).fetchone(),
                       c.execute("select * from "+t).fetchall())
                    for t in ("records","jobs","art","inbox")}

    def test_real_import_replay_list_and_no_other_writes(self):
        before = self.snapshot()
        first = self.call("import","--file",str(self.package))
        self.assertEqual((first["imported"],first["replay"]),(1,False))
        replay = self.call("import","--file",str(self.package))
        self.assertEqual((replay["added_ids"],replay["replay"]),(first["added_ids"],True))
        listing = self.call("list","--date","2026-12-27","--status","all")
        self.assertEqual([c["id"] for c in listing["candidates"]],["synth"])
        self.assertEqual(self.snapshot(),before)
        self.assertFalse((self.home/"untouched-home").exists())

    def test_real_v2_import_and_old_packet_replay_no_other_writes(self):
        before=self.snapshot()
        self.call("import","--file",str(self.package))
        from test_discovery import brief,bundle_v2
        v2=self.home/"v2.json"
        v2.write_text(json.dumps(bundle_v2([brief(form="多人反应集")]),ensure_ascii=False),encoding="utf8")
        self.assertEqual(self.call("import","--file",str(v2))["imported"],1)
        self.assertTrue(self.call("import","--file",str(v2))["replay"])
        self.assertTrue(self.call("import","--file",str(self.package))["replay"])
        rows=self.call("list","--date","all","--status","all")["candidates"]
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["data"]["format"],"多人反应集")
        self.assertNotIn("panels",rows[0]["data"])
        self.assertIn("panels",rows[1]["data"])
        self.assertEqual(before,self.snapshot())

    def test_missing_and_unrelated_database_are_not_created_or_modified(self):
        missing=self.home/"absent.sqlite"
        self.call("import","--file",str(self.package),db=missing,success=False)
        self.call("list",db=missing,success=False)
        self.assertFalse(missing.exists())
        unrelated=self.home/"not-hueloom.sqlite"
        with closing(sqlite3.connect(unrelated)) as c, c:
            c.execute("create table other(id)")
        before=unrelated.read_bytes()
        self.call("import","--file",str(self.package),db=unrelated,success=False)
        self.assertEqual(unrelated.read_bytes(),before)

    def test_failure_rolls_back_and_no_action_command(self):
        initial=self.db.read_bytes()
        self.payload["candidates"][0]["source"]["url"]="http://example.org/no"
        self.package.write_text(json.dumps(self.payload),encoding="utf-8")
        self.call("import","--file",str(self.package),success=False)
        self.assertEqual(self.db.read_bytes(),initial)
        self.call("action","--id","synth",success=False)
        self.assertEqual(self.db.read_bytes(),initial)

    def test_profile_is_read_only_before_and_after_feedback(self):
        initial=self.db.read_bytes()
        self.assertEqual(self.call("profile")["total"],0)
        self.assertEqual(self.db.read_bytes(),initial)
        self.call("profile","--limit","0",success=False)
        self.assertEqual(self.db.read_bytes(),initial)
        self.call("import","--file",str(self.package))
        self.assertEqual(self.call("profile")["total"],0)
        from discovery import act
        with closing(sqlite3.connect(self.db)) as c, c:
            c.row_factory=sqlite3.Row
            act(c,{"id":"synth","action":"adopt","confirmed":True})
        initial=self.db.read_bytes()
        p=self.call("profile")
        self.assertEqual(p["counts"],{"adopted":1,"ignored":0})
        self.assertEqual(p["items"][0]["id"],"synth")
        self.assertEqual(p["items"][0]["revision"],1)
        self.assertEqual(self.db.read_bytes(),initial)

    def test_trigger_cannot_write_other_tables(self):
        self.call("list")
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("create trigger blocked after insert on discovery_candidates begin delete from art; end")
        before=self.snapshot()
        self.call("import","--file",str(self.package),success=False)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.call("list")["candidates"],[])

if __name__ == "__main__":
    unittest.main()
