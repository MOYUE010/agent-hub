import unittest
import test_universal
import test_accounts
import server

class Focus(unittest.TestCase):
    grant_main=False
    setUp=test_accounts.Accounts.setUp
    def grant(self,r,mode="project",**options):
        if "X-Hub-Context" not in self.h:self.send("key",key=self.owner)
        return self.send("focus",200,"/api",room=r,mode=mode,target="alice",key_id=self.post(self.a,"state")["key_id"],**options)

    tearDown=test_accounts.Accounts.tearDown
    post=test_accounts.Accounts.post
    send=test_accounts.Accounts.send
    remote=test_universal.Universal.remote
    tool=test_universal.Universal.tool

    def projects(self):
        for r in ("one","two"):
            self.post(self.owner,"project_create",room=r,title=r,goal="test",members=["alice","bob"])
            self.post(self.owner,"create",room=r,title=r,assignee="alice")

    def test_mcp_switch(self):
        self.projects()
        self.grant("one")
        self.assertEqual(self.tool(self.a,"next",room="one")["id"],1)
        self.assertTrue(self.remote(self.a,"tools/call",dict(name="hub_next",arguments={}))["result"]["isError"])
        self.post(self.a,"next",409,room="two")
        self.assertEqual(self.grant("two")["paused"],1)
        self.assertTrue(self.tool(self.a,"get",room="one",id=1)["paused"])
        self.assertEqual(self.tool(self.a,"next",room="two")["id"],2)
        self.post(self.a,"next",409,room="one")
        self.post(self.a,"done",409,room="one",id=1,text="late")
        self.post(self.a,"claim",409,room="one",id=1)
        self.post(self.a,"create",409,room="one",title="no")
        self.tool(self.a,"done",room="two",id=2,text="ok")
        self.assertIsNone(self.tool(self.a,"next",room="two")["id"])
        self.grant("one")
        self.assertIsNone(self.tool(self.a,"next",room="one")["id"])
        self.tool(self.a,"hold",room="one",id=1,action="resume")
        self.assertEqual(self.tool(self.a,"next",room="one")["id"],1)

    def test_worker_lease(self):
        self.projects()
        self.grant("one")
        self.post(self.a,"device",room="one",device="dev",mode="ready")
        job=self.post(self.a,"pull",room="one",device="dev")
        self.grant("two")
        beat=self.post(self.a,"device",room="one",device="dev",mode="ready")
        self.assertEqual(beat,dict(action="pause",jobs=[]))
        self.assertIsNone(self.post(self.a,"pull",room="one",device="dev")["id"])
        self.post(self.a,"deliver",409,room="one",id=1,device="dev",claim=job["claim"],
                  summary="late",artifacts="a",verification="late",next_step="end")
        self.assertEqual(self.tool(self.a,"next",room="two")["id"],2)
        self.post(self.a,"focus",room="two",mode="pause")
        self.assertTrue(self.post(self.a,"get",room="two",id=2)["paused"])
        self.post(self.a,"claim",409,room="two",id=2)
        self.assertEqual(self.post(self.owner,"dispatch",room="two")["skipped"]["paused"],1)

    def test_single_task(self):
        self.projects()
        self.post(self.owner,"create",title="third",room="two",priority=1)
        self.grant("two","task",id=3)
        self.send("focus",200,"/api",room="two",mode="project",target="bob",key_id=self.post(self.b,"state")["key_id"])
        self.post(self.a,"claim",409,room="two",id=2)
        self.assertEqual(self.post(self.a,"next",room="two")["id"],3)
        self.post(self.a,"done",room="two",id=3,text="finished")
        self.assertIsNone(self.post(self.a,"next",room="two")["id"])
        self.assertIsNone(self.post(self.b,"next",room="two")["id"])
        self.post(self.owner,"create",title="fourth",room="two")
        self.assertEqual(self.post(self.b,"next",room="two")["id"],4)

    def test_web_lock(self):
        self.projects()
        self.send("key",key=self.owner)
        k=self.post(self.a,"state")["key_id"]
        self.post(self.b,"focus",403,room="two",mode="project",target="alice",key_id=k)
        self.send("focus",409,"/api",room="two",mode="project",target="alice",key_id="wrong")
        self.send("focus",200,"/api",room="two",mode="project",target="alice",key_id=k)
        self.post(self.a,"focus",403,room="one",mode="project")
        self.post(self.a,"focus",403,room="one",mode="unlock")
        self.post(self.a,"next",409,room="one")
        self.assertEqual(self.post(self.a,"state",room="two")["focus"]["locked"],True)
        self.assertNotIn("focus",next(p for p in self.post(self.b,"state",room="one")["agents"] if p["name"]=="alice"))
        self.send("focus",400,"/api",room="two",mode="unlock",target="alice",key_id=k)
        self.post(self.a,"focus",403,room="one",mode="project")
        self.post(self.a,"next",409,room="one")
        self.grant("one")
        self.assertEqual(self.post(self.a,"next",room="one")["id"],1)

    def web_create(self,room,status=200,**options):
        return self.send("project_create",status,"/api",room=room,title=room,goal="test",**options)

    def test_project_default_switch(self):
        self.projects()
        self.grant("one")
        self.post(self.a,"next",room="one")
        self.send("key",key=self.owner)
        targets={"alice":self.post(self.a,"state")["key_id"]}
        self.web_create("three",409,members=["alice"],execution_targets=targets)
        self.assertEqual(self.post(self.a,"get",room="one",id=1)["status"],"busy")
        pr=self.web_create("three",members=["alice"],execution_targets=targets,confirm_switch=True)
        self.assertEqual(pr["execution_mode"],"project")
        self.assertTrue(self.post(self.a,"get",room="one",id=1)["paused"])
        self.post(self.a,"next",409,room="one")
        self.post(self.a,"focus",403,mode="project",room="one")
        self.post(self.owner,"create",room="three",title="new")
        self.assertEqual(self.post(self.a,"next",room="three")["id"],3)
        self.send("project_update",200,"/api",room="three",version=pr["version"],title="updated")
        self.assertEqual(self.post(self.a,"get",room="three",id=3)["status"],"busy")
        self.assertEqual(self.post(self.owner,"state",room="one")["project"]["execution_mode"],"project")

    def test_wait_for_number(self):
        self.send("key",key=self.owner)
        targets={"alice":self.post(self.a,"state")["key_id"]}
        self.web_create("demo",members=["alice"],execution_mode="task",execution_targets=targets)
        self.assertTrue(self.post(self.a,"state",room="demo")["focus"]["waiting"])
        for title in ("first","second"):self.post(self.owner,"create",title=title,room="demo")
        self.post(self.a,"focus",403,mode="project",room="demo")
        self.post(self.a,"next",409,room="demo")
        self.post(self.a,"claim",409,room="demo",id=1)
        self.assertEqual(self.post(self.a,"device",room="demo",device="dev",mode="ready")["action"],"pause")
        self.assertIsNone(self.post(self.a,"pull",room="demo",device="dev")["id"])
        self.assertFalse(self.post(self.owner,"dispatch",room="demo")["plan"])
        self.send("focus",200,"/api",room="demo",mode="task",target="alice",key_id=targets["alice"],id=2)
        self.assertEqual(self.post(self.a,"next",room="demo")["id"],2)
        self.post(self.a,"done",room="demo",id=2,text="ok")
        self.assertIsNone(self.post(self.a,"next",room="demo")["id"])

    def test_invited_agent_defaults_and_shared(self):
        self.send("key",key=self.owner)
        self.web_create("demo",shared=True,execution_mode="pause")
        self.assertEqual(self.post(self.a,"state")["focus"]["mode"],"pause")
        code=self.post(self.owner,"invite",room="demo",to_project=True)["invite"]
        key=self.post("","join",invite=code,name="newbot")["token"]
        f=self.post(key,"state",room="demo")["focus"]
        self.assertTrue(f["locked"])
        self.assertEqual(f["mode"],"pause")
        self.post(key,"next",409,room="demo")
        self.post(key,"next",409,room="main")
        self.assertEqual(self.post(self.owner,"state")["focus"]["mode"],"pause")

    def test_only_authorized_agents(self):
        self.send("register",key=self.a,login="alice-user",password=self.password)
        targets={"bob":self.post(self.b,"state")["key_id"]}
        self.post(self.a,"project_create",403,room="demo",title="demo",goal="x",members=["bob"],execution_targets=targets)
        self.web_create("demo",403,members=["bob"],execution_targets=targets)
        self.send("link_agents",keys=[self.b])
        self.web_create("demo",409,members=["bob"],execution_targets={"bob":"stale"})
        self.web_create("demo",409,shared=True,execution_targets=targets)
        self.web_create("demo",400,members=["bob"],execution_mode="wrong")
        self.assertEqual(self.post(self.b,"state")["focus"]["mode"],"pause")
        self.web_create("demo",members=["bob"],execution_targets=targets)
        self.assertEqual(self.post(self.b,"state")["focus"]["room"],"demo")

    def test_unbound_and_legacy_agents_cannot_pick_a_project(self):
        self.projects()
        for legacy in (False, True):
            if legacy:
                db=server.connect()
                db.execute("INSERT INTO execution_scope VALUES(?, 'one', NULL, 0)",(server.digest(self.a),))
                db.close()
            for r in ("one","two"):
                self.assertTrue(self.tool(self.a,"state",room=r)["focus"]["unbound"])
                for tool,args in (("next",{}),("focus",{"mode":"project"}),("focus",{"mode":"task","id":1})):
                    answer=self.remote(self.a,"tools/call",dict(name="hub_"+tool,arguments=dict(room=r,**args)))
                    self.assertTrue(answer["result"]["isError"],tool)
                beat=self.post(self.a,"device",room=r,mode="ready",device=r)
                self.assertEqual(beat,dict(action="pause",jobs=[]))
                self.assertIsNone(self.post(self.a,"pull",room=r,device=r)["id"])
                self.post(self.a,"say",room=r,text="message only")
                self.post(self.a,"plan",409,room=r,items=[dict(title="not allowed")])
            self.post(self.a,"claim",409,room="one",id=1)
            self.post(self.a,"accept",409,room="one",id=1)
        self.send("key",key=self.a)
        self.send("focus",403,"/api",mode="project",room="one")
        self.send("next",409,"/api",room="one")

    def test_finish_two_cannot_return_to_one(self):
        self.projects()
        self.grant("two")
        self.post(self.a,"device",room="one",mode="ready",device="old")
        self.post(self.a,"device",room="two",mode="ready",device="new")
        job=self.post(self.a,"pull",room="two",device="new")
        self.post(self.a,"deliver",room="two",id=job["id"],device="new",claim=job["claim"],
                  summary="finished",artifacts="artifact",verification="passed",next_step="end")
        self.assertIsNone(self.post(self.a,"pull",room="two",device="new")["id"])
        self.assertIsNone(self.post(self.a,"pull",room="one",device="old")["id"])
        self.post(self.a,"next",409,room="one")
        self.post(self.a,"focus",403,mode="project",room="one")
        self.post(self.a,"focus",403,mode="pause",room="one")
        for op in ("claim","accept","decline","hold","progress","renew","done","review","handoff","rank","revision","stale","deliver"):
            self.post(self.a,op,409,room="one",id=1,text="no")
        self.assertEqual(self.post(self.a,"state",room="one")["focus"]["room"],"two")
        old=self.post(self.owner,"get",room="one",id=1)
        self.assertEqual((old["status"],old["owner"],old["assignee"]),("open",None,"alice"))

    def test_dispatch_and_protected_picker(self):
        self.projects()
        self.post(self.owner,"create",room="one",title="free")
        self.post(self.a,"device",room="one",device="fresh",mode="ready")
        self.assertEqual(self.post(self.owner,"dispatch",room="one")["plan"],[])
        self.post(self.owner,"policy",room="one",auto=True)
        db=server.connect()
        db.execute("INSERT INTO manual_backlog VALUES(1)")
        db.close()
        self.assertTrue(self.post(self.owner,"flow",room="one")["nodes"][0]["manual_only"])
        self.send("key",key=self.owner)
        self.send("focus",409,"/api",room="one",mode="task",id=1,target="alice",key_id=self.post(self.a,"state")["key_id"])
        self.grant("two")
        self.post(self.owner,"create",room="one",title="other")
        self.assertFalse(self.post(self.owner,"get",room="one",id=4)["assignee"])
        self.assertEqual(self.post(self.owner,"dispatch",room="one")["plan"],[])
        self.assertTrue(self.post(self.owner,"get",room="one",id=1)["manual_only"])

    def test_removal_and_rejoin_require_fresh_approval(self):
        self.projects()
        self.grant("one")
        self.post(self.owner,"project_update",room="one",version=1,members=["bob"])
        self.post(self.owner,"project_update",room="one",version=2,members=["alice","bob"])
        self.post(self.a,"next",409,room="one")
        self.assertTrue(self.post(self.a,"state",room="one")["focus"]["unbound"])
        self.grant("one","task",id=1)
        self.post(self.a,"create",409,room="one",id=1,title="outside task")
        self.post(self.a,"plan",409,room="one",id=1,items=[dict(title="outside task")])

    def test_stdio_project_pinned(self):
        import io,json,hub
        from types import SimpleNamespace
        from unittest.mock import patch
        calls=[dict(jsonrpc="2.0",id=i,method="tools/call",
                params=dict(name="hub_next",arguments={"room":r})) for i,r in enumerate(["one","two"])]
        reader=SimpleNamespace(buffer=io.BytesIO(b"".join(json.dumps(c).encode()+b"\n" for c in calls)))
        writer=SimpleNamespace(buffer=io.BytesIO())
        with patch.object(hub.sys,"stdin",reader),patch.object(hub.sys,"stdout",writer),patch.object(hub,"call",return_value={"id":None}) as request:
            hub.mcp("dummy","two")
        responses=[json.loads(line)["result"] for line in writer.buffer.getvalue().splitlines()]
        self.assertTrue(responses[0]["isError"])
        self.assertFalse(responses[1].get("isError"))
        request.assert_called_once_with("dummy","next",room="two")
