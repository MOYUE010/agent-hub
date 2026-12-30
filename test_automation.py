import json
import secrets
import unittest
import server
import test_accounts

class Automation(unittest.TestCase):
    grant_main=False
    tearDown=test_accounts.Accounts.tearDown
    post=test_accounts.Accounts.post
    send=test_accounts.Accounts.send

    def setUp(self):
        test_accounts.Accounts.setUp(self)
        self.send("key",key=self.owner)
        self.targets={n:self.post(k,"state")["key_id"] for n,k in (("alice",self.a),("bob",self.b))}

    def web(self,op,status=200,**kw):
        return self.send(op,status,"/api",room="demo",**kw)

    def create(self,status=200,**kw):
        params=dict(title="文字报告",goal="给摘要",members=["alice","bob"],execution_targets=self.targets,
                    execution_mode="project",collaboration="auto",allocation="smart",auto_consent=True,
                    max_tasks=1,max_calls=3,minutes=10,leader="alice")
        self.web("project_create",status,**dict(params,**kw))

    def device(self,key,name,**kw):
        return self.post(key,"device",room="demo",device=name,mode="ready",model="local",
                         skills=["planner","review","writing"],tools=["text"],coordinator=True,**kw)

    def fetch(self,k,device):
        return self.post(k,"pull",room="demo",device=device)

    def boot(self):
        self.create()
        self.device(self.a,"dev-a")
        self.web("run_start",409,confirm=True)
        self.device(self.b,"dev-b")
        self.web("run_start",confirm=True)
        self.assertIsNone(self.fetch(self.b,"dev-b").get("mission"))
        return self.fetch(self.a,"dev-a")["ticket"]

    def plan(self):
        ticket=self.boot()
        params=dict(room="demo",device="dev-a",ticket=ticket,text=json.dumps([dict(title="正文",skill="writing")]))
        self.post(self.b,"mission_finish",409,**params)
        self.assertEqual(self.post(self.a,"mission_finish",**params)["phase"],"work")
        self.post(self.a,"mission_finish",409,**params)
        self.post(self.a,"next",409,room="demo")
        t=self.fetch(self.a,"dev-a")
        self.assertEqual(t["title"],"正文")
        return t

    def deliver(self):
        t=self.plan()
        self.post(self.a,"deliver",room="demo",id=t["id"],device="dev-a",claim=t["claim"],
            summary="完成文字。",artifacts="文字",verification="自检",next_step="复核")
        self.assertIsNone(self.fetch(self.a,"dev-a").get("mission"))
        return self.fetch(self.b,"dev-b")["ticket"]

    def test_complete(self):
        ticket=self.deliver()
        self.post(self.b,"review",409,room="demo",id=1,decision="approve",text="不能绕过额度")
        r=self.post(self.b,"mission_finish",room="demo",device="dev-b",ticket=ticket,
                    text=json.dumps(dict(decision="approve",reason="符合文字要求")))
        self.assertEqual((r["phase"],r["used"]),("finished",3))
        state=self.web("state")
        self.assertTrue(state["coordination"]["paused"])
        self.assertTrue(state["final_report"])
        self.assertEqual(self.device(self.a,"dev-a")["action"],"pause")

    def test_return_out_of_calls(self):
        r=self.post(self.b,"mission_finish",room="demo",device="dev-b",ticket=self.deliver(),
                    text=json.dumps(dict(decision="return",reason="文字不完整")))
        self.assertEqual(r["phase"],"stopped")
        self.assertFalse(self.fetch(self.a,"dev-a")["id"])
        self.assertEqual(self.web("run_takeover")["mode"],"semi")
        self.assertTrue(self.web("state")["coordination"]["paused"])

    def test_expiry(self):
        self.plan()
        with server.connect() as db:db.execute("UPDATE runs SET until=1")
        self.assertEqual(self.device(self.a,"dev-a")["jobs"],[])
        self.assertEqual(self.web("state")["collaboration"]["phase"],"stopped")

    def test_limits(self):
        self.create(400,auto_consent=False)
        self.create(400,max_calls=2)
        self.create(400,minutes=0)
        self.create(400,max_tasks=0)
        ticket=self.boot()
        r=self.post(self.a,"mission_finish",room="demo",device="dev-a",ticket=ticket,
                    text=json.dumps([dict(title="文稿",skill="writing")]*2))
        self.assertEqual(r["phase"],"stopped")
        self.assertFalse(self.web("state")["tasks"])

    def test_pause(self):
        ticket=self.boot()
        self.web("project_pause",action="pause")
        self.web("project_pause",action="resume")
        self.post(self.a,"mission_finish",409,room="demo",device="dev-a",ticket=ticket,text="[]")
        self.assertNotEqual(self.fetch(self.a,"dev-a")["ticket"],ticket)

    def test_pair(self):
        self.create(collaboration="semi")
        proof=secrets.token_hex(32)
        challenge=server.digest(proof)
        self.web("pair_approve",name="new",challenge=challenge)
        self.assertTrue(self.post("","pair_redeem",proof=challenge)["waiting"])
        r=self.post("","pair_redeem",proof=proof)
        self.assertTrue(self.post("","pair_redeem",proof=proof)["waiting"])
        self.post("","join",403,invite=r["invite"],name="different")
        k=self.post("","join",invite=r["invite"],name=r["name"])["token"]
        self.assertEqual(self.post(k,"state")["focus"]["room"],"demo")
        self.post(k,"create",403,room="demo",title="不得自己发布")

    def test_manual_and_cross(self):
        self.create(collaboration="manual",allocation="manual")
        self.post(self.a,"create",403,room="demo",title="不得自己发布")
        self.post(self.a,"next",409,room="main")
        self.web("draft",409,text="不自动规划")
        self.web("create",title="人工任务",assignee="alice")
        self.assertEqual(self.post(self.a,"next",room="demo")["title"],"人工任务")
