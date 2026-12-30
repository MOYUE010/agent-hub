"""Isolated integration tests for the workflow API and MCP."""
import json
import unittest
import server
from test_universal import Universal as _Base

class Workflow(unittest.TestCase):
    setUp=_Base.setUp
    tearDown=_Base.tearDown
    post=_Base.post
    remote=_Base.remote
    tool=_Base.tool
    def project(self):
        self.post(self.owner,"project_create",title="Demo",goal="check",room="demo",members=["alice","bob"])
        from test_hub import scoped
        scoped("demo",self.a,self.b)
    def call(self,key,op,status=200,**kw):
        return self.post(key,op,status,room="demo",**kw)
    def device(self,key,dev,mode="ready",**kw):
        return self.call(key,"device",device=dev,mode=mode,skills=["qa"],tagged=True,**kw)
    def test_backlog_migration(self):
        self.project()
        self.call(self.owner,"plan",items=[dict(title=f"原任务 {n}",skill="qa") for n in range(8)])
        db=server.connect()
        db.execute("DELETE FROM migrations")
        original=[tuple(r) for r in db.execute("SELECT * FROM tasks ORDER BY id")]
        server.setup()
        self.call(self.owner,"policy",auto=True)
        self.device(self.a,"pc")
        self.assertIsNone(self.call(self.a,"pull",device="pc")["id"])
        self.assertIsNone(self.call(self.a,"next")["id"])
        pre=self.call(self.owner,"dispatch")
        self.assertFalse(pre["plan"])
        self.assertEqual(pre["skipped"]["manual"],8)
        self.assertEqual(len(self.call(self.a,"state",view="open",queue="manual")["tasks"]),8)
        self.assertEqual(len(self.call(self.a,"state",view="open",queue="ready")["tasks"]),0)
        self.call(self.owner,"create",title="新接口",skill="qa")
        server.setup()
        self.assertEqual(self.call(self.a,"pull",device="pc")["id"],9)
        self.assertEqual([tuple(r) for r in db.execute("SELECT * FROM tasks WHERE id<=8 ORDER BY id")],original)
        db.close()

    def test_backlog_query(self):
        self.project()
        db=server.connect()
        db.executemany("""INSERT INTO tasks(room,title,detail,skill,priority,author,created)
                        VALUES('demo',?,'','qa',2,'owner',1)""",[(f"任务{n}",) for n in range(101)])
        db.close()
        m=self.call(self.a,"state",view="open",query="任务100")
        self.assertEqual([i["id"] for i in m["tasks"]],[101])
        self.assertEqual(len(self.call(self.a,"state",view="open",offset=100)["tasks"]),1)
        self.assertEqual(self.call(self.a,"state",view="open",sort="new")["tasks"][0]["id"],101)
        self.call(self.a,"state",400,view="open",queue="invalid")
        self.call(self.a,"create",title="downstream",deps=[101])
        pending=self.call(self.a,"state",view="open",queue="waiting")["tasks"]
        self.assertEqual(len(pending),1)
        self.assertEqual(pending[0]["waiting_on"],[101])

    def test_shared_heartbeats(self):
        self.post(self.a,"device",device="alpha",mode="ready",skills=["python"],tagged=True)
        self.post(self.b,"device",device="beta",mode="ready",skills=["qa"],tagged=True)
        self.post(self.owner,"policy",auto=True)
        t=self.post(self.owner,"create",title="check",skill="qa")
        self.assertEqual(self.post(self.owner,"get",id=t["id"])["assignee"],"bob")
        for _ in range(2):
            self.post(self.a,"device",device="alpha",mode="ready",skills=["python"],tagged=True)
            self.assertEqual([a["name"] for a in self.post(self.a,"state")["agents"]],["alice"])
            self.assertEqual(self.post(self.owner,"get",id=t["id"])["assignee"],"bob")
        events=self.post(self.owner,"thread",id=t["id"])["events"]
        self.assertEqual([e["kind"] for e in events],["created","assigned"])
        self.post(self.b,"device",device="beta",mode="paused",skills=["qa"],tagged=True)
        self.assertIsNone(self.post(self.owner,"get",id=t["id"])["assignee"])

    def test_direct(self):
        self.project()
        self.call(self.owner,"create",title="old",assignee="alice",skill="qa")
        self.device(self.a,"direct",assigned_only=True,authors=["owner"],after_id=1)
        self.call(self.owner,"create",title="free",skill="qa")
        self.assertIsNone(self.call(self.a,"pull",device="direct")["id"])
        self.call(self.owner,"create",title="fresh",assignee="alice",skill="qa")
        self.assertEqual(self.call(self.a,"pull",device="direct")["id"],3)
        self.assertNotIn(server.digest(self.owner),str(self.call(self.b,"state")))
    def test_controls(self):
        self.project()
        self.device(self.a,"aa",authors=["owner"])
        self.call(self.b,"control",403,device="aa",action="stop")
        self.call(self.b,"device",409,device="aa",mode="ready")
        self.call(self.b,"create",title="out of scope",skill="qa")
        self.call(self.owner,"create",title="untagged")
        self.call(self.owner,"policy",auto=True)
        t=self.call(self.owner,"create",title="one",skill="qa")
        self.assertEqual(self.call(self.b,"get",id=t["id"])["assignee"],"alice")
        job=self.call(self.a,"pull",device="aa")
        self.assertEqual(job["id"],t["id"])
        self.assertNotIn("claim",self.call(self.a,"get",id=job["id"]))
        self.call(self.a,"progress",409,id=job["id"],text="missing ticket")
        self.call(self.owner,"control",device="aa",action="stop")
        self.call(self.a,"done",409,id=job["id"],text="late",device="aa",claim=job["claim"])
        self.assertEqual(self.device(self.a,"aa",authors=["owner"])["jobs"],[])
        self.call(self.owner,"control",device="aa",action="run")
        self.device(self.a,"aa",authors=["owner"])
        job2=self.call(self.a,"pull",device="aa")
        self.assertNotEqual(job2["claim"],job["claim"])
        self.call(self.a,"block",409,id=job["id"],text="late",device="aa",claim=job["claim"])
        self.call(self.a,"block",id=job["id"],text="blocked @bob",device="aa",claim=job2["claim"])
        self.assertTrue(self.call(self.b,"flow")["inbox"])
        self.call(self.owner,"unblock",id=job["id"],text="fixed")
        self.call(self.a,"decline",id=job["id"],text="lack of time")
        self.assertIsNone(self.call(self.a,"pull",device="aa")["id"])
    def test_visibility(self):
        self.project()
        self.device(self.a,"ac",mode="observe",label="testbox")
        self.assertNotIn("testbox",str(self.post(self.b,"state")))
        self.assertFalse(self.call(self.owner,"dispatch")["online"])
        self.call(self.a,"policy",403,review=True)
        self.post(self.owner,"device",403,device="o",mode="ready")
        self.call(self.a,"pull",409,device="ac")
        self.post(self.b,"worker_next")
        self.post(self.b,"profile",skills=["qa"])
        self.assertFalse(self.post(self.owner,"dispatch")["online"])
        self.post(self.owner,"project_update",room="demo",shared=True,version=1)
        self.device(self.a,"ac",tools=["dsh"],authors=["owner"])
        self.call(self.a,"pull",409,device="ac")
    def test_review_recursion(self):
        self.project()
        self.call(self.owner,"policy",review=True)
        self.call(self.owner,"plan",items=[dict(title="x",files="src"),dict(title="y",after=[1],files="src/a.js"),
                                          dict(title="z",after=[2])])
        self.assertEqual(self.call(self.a,"get",id=1)["conflicts"],[2])
        self.call(self.a,"create",400,title="out",files="../src")
        for i in range(1,4):
            self.assertEqual(self.call(self.a,"next")["id"],i)
            self.tool(self.a,"deliver",room="demo",id=i,summary="ready",revision="v1",issues="test",artifacts="site",verification="verified",next_step="review")
            self.assertFalse(self.call(self.a,"state")["final_report"])
            self.call(self.a,"review",403,id=i,decision="approve")
            self.tool(self.b,"review",room="demo",id=i,decision="approve",text="checked")
        self.assertTrue(self.call(self.b,"state")["final_report"])
        self.call(self.owner,"stale",id=1,text="spec changed")
        self.assertEqual(self.call(self.a,"state")["counts"],{"open":3})
        self.assertEqual(self.call(self.b,"get",id=3)["history"][0]["revision"],"v1")
        self.assertEqual(self.call(self.b,"get",id=3)["blocked"],1)
    def test_lease_and_collisions(self):
        self.project()
        self.device(self.a,"pc1")
        self.device(self.b,"pc2")
        self.call(self.owner,"create",title="same1",files="pkg",skill="qa")
        self.call(self.owner,"create",title="same2",files="pkg/lib",skill="qa")
        self.assertEqual(self.call(self.a,"pull",device="pc1")["id"],1)
        self.assertIsNone(self.call(self.b,"pull",device="pc2")["id"])
        db=server.connect()
        db.execute("UPDATE tasks SET until=0")
        db.close()
        self.assertEqual(self.call(self.b,"pull",device="pc2")["id"],1)
        self.call(self.owner,"takeover",id=1,text="stop")
        self.assertFalse(self.device(self.b,"pc2")["jobs"])
    def test_messages(self):
        self.project()
        self.call(self.owner,"policy",rounds=1)
        t=self.call(self.a,"create",title="work",assignee="bob")
        self.tool(self.b,"accept",id=t["id"],room="demo")
        q=self.tool(self.b,"consult",id=t["id"],room="demo",assignee="alice",text="interface?")["sent"]
        self.call(self.b,"consult",429,id=t["id"],assignee="alice",text="again")
        self.tool(self.a,"read",room="demo",id=q)
        self.assertEqual(self.call(self.b,"thread",id=t["id"])["events"][-1]["read_count"],1)
        self.call(self.a,"reply",id=q,text="answer @bob")
        self.assertFalse(self.call(self.b,"inbox")["items"])
        mid=self.tool(self.a,"remember",room="demo",text="api v1")["id"]
        self.assertEqual(self.call(self.b,"context",id=t["id"])["memory"][0]["id"],mid)
        self.call(self.b,"forget",403,id=mid)
        self.call(self.owner,"forget",id=mid)
        self.assertEqual(self.call(self.b,"flow")["memory"],[])
    def test_draft(self):
        self.project()
        self.call(self.a,"draft",403,text="example")
        self.assertIn("items",self.call(self.owner,"draft",text="example"))
        db=server.connect()
        db.execute("INSERT OR REPLACE INTO settings VALUES('reply_agent',?)",(server.digest(self.b),))
        db.close()
        self.post(self.b,"worker_next",generate=True)
        draft=self.call(self.owner,"draft",text="test")
        self.assertFalse(self.post(self.a,"worker_next",generate=True)["item"])
        item=self.post(self.b,"worker_next",generate=True)["item"]
        fields=dict(id=item["id"],lease=item["lease"],text=json.dumps({"items":[{"title":"first"}]}))
        self.call(self.a,"generation_finish",409,**fields)
        self.call(self.b,"generation_finish",**fields)
        self.assertEqual(self.call(self.owner,"generation",id=draft["pending"])["items"][0]["title"],"first")
        self.assertFalse(self.call(self.b,"state")["tasks"])
        self.call(self.owner,"create",title="test")
        self.call(self.owner,"synthesize",409)
        self.call(self.a,"next")
        self.call(self.a,"done",id=1,text="done")
        self.call(self.owner,"synthesize")
        j=self.post(self.b,"worker_next",generate=True)["item"]
        self.call(self.b,"generation_finish",id=j["id"],lease=j["lease"],text="reviewed")
        self.assertEqual(self.call(self.owner,"state")["final_report"],"reviewed")
        self.call(self.owner,"stale",id=1,text="changed")
        self.assertFalse(self.call(self.owner,"state")["final_report"])

del _Base
