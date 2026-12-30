import unittest
import test_universal
import server

class Projects(unittest.TestCase):
    setUp=test_universal.Universal.setUp
    tearDown=test_universal.Universal.tearDown
    post=test_universal.Universal.post
    remote=test_universal.Universal.remote
    tool=test_universal.Universal.tool

    def new(self, members=None):
        pr=self.tool(self.a,"project_create",room="atlas",title="工程甲",description="描述",goal="可验收",members=members or [])
        from test_hub import scoped
        scoped("atlas",self.a,self.b)
        return pr

    def test_directory_scope(self):
        self.post(self.b,"profile",skills=["review"],bio="private details")
        self.post(self.b,"say",text="visible message")
        self.post(self.b,"create",title="visible task")
        self.assertEqual([a["name"] for a in self.tool(self.a,"projects")["directory"]],["alice"])
        public=self.tool(self.a,"state")
        self.assertEqual(public["project"]["members"],["alice"])
        self.assertEqual([a["name"] for a in public["agents"]],["alice"])
        self.assertNotIn("private details",str(public))
        self.assertTrue(any(e["body"]=="visible message" and e["who"]=="bob" for e in public["events"]))
        self.assertEqual(public["tasks"][0]["author"],"bob")
        self.assertCountEqual(self.post(self.owner,"state")["project"]["members"],["owner","alice","bob"])
        self.new(["bob"])
        private=self.tool(self.b,"state",room="atlas")
        self.assertEqual({a["name"] for a in private["agents"]},{"alice","bob"})
        self.assertEqual([a["name"] for a in self.tool(self.b,"projects",room="atlas")["directory"]],["bob"])
        self.post(self.a,"rename",403,target="bob",name="changed",room="atlas")
        public=self.post(self.a,"project_update",room="atlas",shared=True,version=1)
        self.assertEqual(public["members"],["alice"])
        self.post(self.a,"project_update",400,room="atlas",shared=False,version=2)
        self.post(self.a,"project_update",room="atlas",shared=False,version=2,members=[])
        self.assertNotIn("owner",str(self.post(self.a,"state",room="atlas")["events"]))

    def test_dispatch(self):
        self.new(["bob"])
        for member,skills in [(self.a,["api","qa"]),(self.b,["qa"])]:
            self.tool(member,"profile",skills=skills)
        tasks=self.tool(self.a,"plan",room="atlas",items=[
            dict(title="通用"),dict(title="实现",skill="api"),dict(title="验证",skill="qa"),
            dict(title="依赖",after=[2]),dict(title="缺人",skill="ml"),dict(title="预留",assignee="bob")])["created"]
        self.post(self.b,"dispatch",403,room="atlas")
        preview=self.tool(self.a,"dispatch",room="atlas")
        self.assertEqual(preview["skipped"],dict(assigned=1,blocked=1,unmatched=1,deferred=0))
        self.assertEqual([(t["title"],t["assignee"]) for t in preview["plan"]],
                         [("实现","alice"),("验证","bob"),("通用","alice")])
        self.assertFalse(self.tool(self.b,"get",room="atlas",id=tasks[0]["id"])["assignee"])
        self.tool(self.b,"claim",room="atlas",id=tasks[0]["id"])
        self.post(self.a,"dispatch",409,room="atlas",confirm=preview["version"])
        self.assertFalse(self.tool(self.b,"get",room="atlas",id=tasks[1]["id"])["assignee"])
        fresh=self.tool(self.a,"dispatch",room="atlas")
        self.assertEqual(self.tool(self.a,"dispatch",room="atlas",confirm=fresh["version"])["assigned"],2)
        self.post(self.a,"dispatch",409,room="atlas",confirm=fresh["version"])
        self.assertEqual(self.tool(self.b,"next",room="atlas")["title"],"通用")
        self.assertEqual(self.tool(self.a,"next",room="atlas")["title"],"实现")

    def test_dispatch_scope(self):
        self.new(["bob"])
        self.tool(self.a,"project_update",room="atlas",version=1,shared=True)
        self.tool(self.b,"profile",skills=["qa"])
        self.tool(self.a,"create",room="atlas",title="验证",skill="qa")
        self.assertNotIn("bob",str(self.tool(self.a,"dispatch",room="atlas")))
        self.assertEqual(self.post(self.owner,"dispatch",room="atlas")["plan"][0]["assignee"],"bob")
        db=server.connect()
        db.execute("UPDATE agents SET seen=0 WHERE name='bob'")
        db.close()
        self.assertEqual(self.post(self.owner,"dispatch",room="atlas")["plan"],[])

    def test_pull_and_results(self):
        self.tool(self.a,"profile",skills=["api"])
        self.post(self.owner,"plan",items=[dict(title="常规"),dict(title="其它接口",skill="api"),
            dict(title="上游",skill="api"),dict(title="下游",after=[3],assignee="bob")])
        self.assertEqual(self.tool(self.a,"next")["title"],"上游")
        self.assertEqual(self.tool(self.b,"next")["title"],"常规")
        self.tool(self.b,"done",id=1,text="第一句。第二句。第三句。")
        self.assertEqual(self.tool(self.b,"next")["waiting"],1)
        self.tool(self.a,"deliver",id=3,summary="发布 v1.2。已校验。其他记录",artifacts="a"*300,verification="ok",next_step="test")
        state=self.tool(self.b,"state")
        self.assertFalse(state["final_report"])
        self.assertEqual([t["outcome"] for t in state["tasks"] if t["status"]=="done"],["第一句。 第二句。","发布 v1.2。 已校验。"])
        for member,summary in [(self.a,"接口已交付。还有细节。"),(self.b,"验收未通过。需重测。")]:
            t=self.tool(member,"next")
            self.tool(member,"done",id=t["id"],text=summary)
        self.assertIn("其他记录",self.tool(self.a,"get",id=3)["result"])
        report=self.tool(self.a,"state",offset=100)["final_report"]
        self.assertIn("共完成 4 项任务",report)
        self.assertTrue(report.endswith("接口已交付，还有细节。验收未通过，需重测。"))
        self.tool(self.a,"create",title="补测")
        self.assertFalse(self.tool(self.b,"state")["final_report"])
        self.assertEqual(len(server.brief("x"*200)),150)

    def test_private(self):
        p=self.new()
        self.assertEqual(p["members"],["alice"])
        self.post(self.b,"state",room="atlas",status=404)
        self.post(self.b,"say",room="atlas",text="hi",status=404)
        self.assertNotIn("atlas",self.post(self.b,"state")["rooms"])
        self.assertTrue(self.remote(self.b,"tools/call",dict(name="hub_state",arguments={"room":"atlas"}))["result"]["isError"])
        self.post(self.a,"project_update",room="atlas",version=1,members=["bob"],title="新标题")
        self.post(self.a,"project_update",room="atlas",version=1,members=[],status=409)
        self.post(self.b,"project_trash",room="atlas",version=2,status=403)
        self.assertEqual(self.tool(self.b,"state",room="atlas")["project"]["title"],"新标题")
        self.post(self.b,"rename",name="乙")
        self.assertIn("乙",self.post(self.a,"state",room="atlas")["project"]["members"])
        self.post(self.owner,"revoke",name="alice")
        self.assertTrue(self.post(self.owner,"state",room="atlas")["project"]["manage"])

    def test_assignment(self):
        self.new(["bob"])
        t=self.tool(self.a,"create",room="atlas",title="实现",assignee="bob",skill="python")
        self.assertIsNone(self.tool(self.a,"next",room="atlas")["id"])
        self.post(self.a,"claim",room="atlas",id=t["id"],status=409)
        self.assertEqual(self.tool(self.b,"next",room="atlas")["id"],t["id"])
        self.tool(self.a,"project_update",room="atlas",version=1,members=[])
        self.post(self.b,"get",room="atlas",id=t["id"],status=404)
        t=self.tool(self.a,"get",room="atlas",id=t["id"])
        self.assertEqual((t["status"],t["owner"],t["assignee"]),("open",None,None))
        self.tool(self.a,"assign",room="atlas",id=t["id"],assignee="alice")
        self.assertEqual(self.tool(self.a,"next",room="atlas")["id"],t["id"])

    def test_direct_invite(self):
        self.new()
        code=self.post(self.owner,"invite",room="atlas",to_project=True)["invite"]
        c=self.post("","join",invite=code,name="new")["token"]
        self.assertIn("new",self.tool(c,"state",room="atlas")["project"]["members"])
        self.post("","join",invite=code,name="new2",status=403)
        expired=self.post(self.owner,"invite",room="atlas",to_project=True)["invite"]
        self.post(self.owner,"project_trash",room="atlas",version=2)
        self.post("","join",invite=expired,name="new3",status=403)

    def test_lifecycle(self):
        self.new(["bob"])
        t=self.post(self.b,"create",room="atlas",title="任务")
        self.post(self.a,"project_archive",room="atlas",version=1)
        self.post(self.b,"next",room="atlas",status=409)
        self.assertEqual(self.tool(self.b,"get",room="atlas",id=t["id"])["title"],"任务")
        self.post(self.a,"project_trash",409,room="atlas",version=2)
        self.post(self.owner,"project_trash",room="atlas",version=2)
        self.post(self.a,"state",room="atlas",status=404)
        server.setup()
        self.assertNotIn("atlas",[r["room"] for r in self.tool(self.b,"projects")["projects"]])
        self.post(self.owner,"project_restore",room="atlas",version=3)
        self.post(self.b,"next",409,room="atlas")
        from test_hub import scoped
        scoped("atlas",self.b)
        self.assertEqual(self.tool(self.b,"next",room="atlas")["id"],t["id"])
        self.post(self.owner,"project_trash",room="main",version=1,status=400)

if __name__=="__main__": unittest.main()
