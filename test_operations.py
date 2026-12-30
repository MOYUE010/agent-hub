import base64
import hashlib
import unittest
import server
import test_accounts

class Operations(unittest.TestCase):
    tearDown=test_accounts.Accounts.tearDown
    post=test_accounts.Accounts.post
    send=test_accounts.Accounts.send

    def setUp(self):
        test_accounts.Accounts.setUp(self)
        self.send("key",key=self.owner)
        self.post(self.owner,"project_create",room="demo",title="demo",goal="work",members=["alice","bob"])
        from test_hub import scoped
        scoped("demo",self.a,self.b)
        self.aid=self.post(self.a,"state")["key_id"]
    def web(self,op,status=200,**p):return self.send(op,status,"/api",room="demo",**p)
    def call(self,key,op,status=200,**p):return self.post(key,op,status,room="demo",**p)
    def create(self,**p):return self.call(self.owner,"create",title="work",**p)["id"]
    def test_modes(self):
        self.web("coordination",mode="manual")
        t=self.create()
        self.call(self.a,"claim",409,id=t)
        self.assertIsNone(self.call(self.a,"next")["id"])
        self.call(self.owner,"assign",403,id=t,assignee="bob")
        self.web("assign",id=t,assignee="bob")
        self.call(self.b,"next")
        self.web("coordination",mode="lead",lead="alice")
        k=self.create()
        self.call(self.b,"assign",403,id=k,assignee="bob")
        self.call(self.a,"assign",id=k,assignee="alice")
        self.assertEqual(self.call(self.a,"next")["id"],k)
        self.web("policy",409,auto=True)
        self.web("coordination",mode="smart")
        self.web("policy",auto=True)
        self.web("coordination",mode="free")
        self.assertFalse(self.web("state")["policy"]["auto"])
    def test_project_freeze_cancel(self):
        t,u=self.create(),self.create()
        self.call(self.a,"claim",id=t)
        self.web("hold",id=u,action="pause")
        self.web("project_pause",action="pause")
        self.call(self.a,"next",409)
        self.call(self.a,"done",409,id=t,text="late")
        self.web("hold",409,action="resume",id=u)
        self.web("project_pause",action="resume")
        self.assertTrue(self.web("get",id=u)["paused"])
        self.call(self.a,"claim",id=t)
        self.web("cancel",id=t,text="scope changed")
        self.web("takeover",409,id=t)
        self.web("project_update",version=1,title="rename",members=["bob"])
        self.assertEqual(self.web("get",id=t)["status"],"cancelled")
    def test_legacy(self):
        t=self.create()
        db=server.connect();db.execute("INSERT INTO manual_backlog VALUES(?)",(t,));db.close()
        for op in ("claim","assign","cancel","hold","takeover","rank"):
            self.web(op,409,id=t,assignee="alice",text="test",action="pause",priority=2)
        self.web("coordination",mode="smart")
        self.web("policy",auto=True)
        self.call(self.a,"device",mode="ready",device="agent")
        self.assertIsNone(self.call(self.a,"pull",device="agent")["id"])
        self.assertFalse(self.web("dispatch")["plan"])
        self.assertTrue(self.web("dashboard")["tasks"][0]["protected"])
    def test_duration(self):
        self.create()
        self.web("focus",target="alice",key_id=self.aid,mode="project",duration=1)
        self.call(self.a,"next")
        db=server.connect();db.execute("UPDATE deadlines SET until=0");db.close()
        self.assertEqual(self.call(self.a,"state")["focus"]["mode"],"pause")
        self.assertTrue(self.web("get",id=1)["paused"])
        self.web("focus",target="alice",key_id=self.aid,mode="project",duration="session")
        self.send("logout")
        self.assertEqual(self.call(self.a,"state")["focus"]["mode"],"pause")
    def test_stop(self):
        args=dict(device="x",mode="ready",tools=["text"])
        self.call(self.a,"device",**args)
        self.web("control",device="x",action="stop")
        self.assertFalse(self.web("dashboard")["agents"][0]["devices"][0]["received"])
        beat=self.call(self.a,"device",**args)
        self.call(self.a,"device",**args,halted=True,stop_ticket=beat["stop_ticket"])
        self.assertTrue(self.web("dashboard")["agents"][0]["devices"][0]["finished"])
    def test_meeting(self):
        mid=self.web("meeting",text="release",members=["alice","bob"],rounds=2)
        self.call(self.a,"reply",id=mid["source"],text="one")
        self.web("meeting_next",id=mid["id"])
        self.web("meeting_next",409,id=mid["id"])
        self.web("decision",id=mid["id"],decision="approve",text="ship")
        self.assertEqual(self.web("flow")["memory"][0]["body"].split()[-1],"ship")
        self.assertEqual(self.web("dashboard")["meetings"][0]["replies"][0]["body"],"one")
        self.web("meeting_next",409,id=mid["id"])
    def test_file_and_acl(self):
        payload=bytes(range(256))*170
        f=self.web("upload",name="demo.png",size=len(payload),sha=hashlib.sha256(payload).hexdigest())["file"]
        self.web("download",404,file=f)
        for start in (0,32768):
            self.web("upload",file=f,offset=start,chunk=base64.b64encode(payload[start:start+32768]).decode())
        self.assertEqual(b''.join(base64.b64decode(self.call(self.a,"download",file=f,offset=i)["chunk"]) for i in (0,32768)),payload)
        self.post(self.owner,"download",404,file=f)
        self.web("upload",400,name="a.key")
        self.call(self.a,"dashboard",403)
    def test_versions(self):
        t=self.create()
        self.call(self.a,"next")
        change=self.call(self.a,"revision",branch="hub/test",revision="a"*40,id=t)
        self.web("merge_review",409,id=change["id"],decision="approve")
        self.call(self.a,"done",id=t,text="ok")
        self.web("merge_review",id=change["id"],decision="approve")
        self.assertEqual(self.web("briefing")["changes"][0]["status"],"approve")
    def test_usage(self):
        self.call(self.a,"usage",model="test",prompt=100,completion=10)
        self.call(self.a,"usage",model="test",prompt=200,completion=20)
        self.web("price",model="test",price_in=1000,price_out=3000)
        self.assertEqual(self.web("dashboard")["usage"][0]["prompt"],300)
    def test_retry_and_help(self):
        self.web("coordination",mode="free",retries=1)
        t=self.create()
        self.call(self.a,"device",device="x",mode="ready",tools=["text"])
        for status in ("open","blocked"):
            j=self.call(self.a,"pull",device="x")
            r=self.call(self.a,"block",id=t,device="x",claim=j["claim"],retryable=True,text="test")
            self.assertEqual(r["status"],status)
        self.assertEqual(self.call(self.b,"flow")["inbox"][0]["kind"],"help")
    def test_handoff(self):
        t=self.create()
        self.call(self.a,"next")
        self.call(self.a,"handoff",id=t,assignee="bob",text="transfer")
        self.call(self.b,"clarify",id=t,text="why")
        db=server.connect();db.execute("UPDATE events SET at=1 WHERE kind='handoff'");db.close()
        self.web("coordination",mode="free",timeout=1)
        self.assertEqual(self.web("state")["overdue"],1)
        self.call(self.b,"accept",id=t)
        self.assertEqual(self.web("state")["overdue"],0)
