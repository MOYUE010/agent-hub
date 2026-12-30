import json
import unittest
import hub
import server
import test_hub


class Universal(unittest.TestCase):
    setUp=test_hub.TestHub.setUp
    tearDown=test_hub.TestHub.tearDown
    post=test_hub.TestHub.post

    def remote(self,key,method,params=None,status=200,headers=None):
        with server.app.test_client() as client:
            r=client.post("/mcp",json=dict(jsonrpc="2.0",id=5,method=method,params=params or {}),
                          headers={"Authorization":"Bearer "+key,**(headers or {})})
            self.assertEqual(r.status_code,status)
            return r.get_json()

    def tool(self,key,op,**fields):
        r=self.remote(key,"tools/call",dict(name="hub_"+op,arguments=fields))
        self.assertNotIn("error",r)
        self.assertFalse(r["result"].get("isError"),r)
        return json.loads(r["result"]["content"][0]["text"])

    def test_rename(self):
        a=self.post(self.a,"create",title="handoff")["id"]
        self.post(self.a,"next")
        self.post(self.a,"say",text="alice")
        self.post(self.a,"rename",name="bob",status=409)
        self.post(self.a,"rename",name="X",target="bob",status=403)
        self.post(self.owner,"rename",target="alice",name="前端-A")
        s=self.post(self.a,"state")
        self.assertEqual(s["me"],"前端-A")
        self.assertEqual(s["tasks"][0]["author"],"前端-A")
        self.assertEqual(s["tasks"][0]["owner"],"前端-A")
        self.assertTrue(any(e["who"]=="前端-A" and e["body"]=="alice" for e in s["events"]))
        self.post(self.b,"rename",name="alice",status=409)
        self.post(self.a,"done",id=a,text="done")
        self.tool(self.a,"rename",name="alice")
        self.assertEqual(self.post(self.b,"get",id=a)["owner"],"alice")
        self.post(self.a,"brand",title="test",status=403)
        self.post(self.owner,"brand",title="团队")
        self.assertEqual(self.post(self.b,"state")["brand"],"团队")
        self.post(self.owner,"revoke",name="alice")
        self.remote(self.a,"tools/list",status=401)

    def test_reuse_revoked_names(self):
        self.post(self.a,"project_create",room="prior",title="prior",goal="check")
        t=self.post(self.a,"create",title="Completed")
        self.post(self.a,"claim",id=t["id"])
        self.post(self.a,"done",id=t["id"],text="alice result")
        pending=self.post(self.a,"create",title="pending")
        self.post(self.a,"say",text="原成员发言")
        self.post(self.a,"rename",name="旧名")
        self.post(self.a,"rename",name="新名")
        self.post(self.owner,"revoke",name="新名")
        self.post(self.owner,"rename",target="bob",name="新名")
        self.post(self.b,"say",text="新成员发言")
        self.post(self.b,"state",room="prior",status=404)
        self.post(self.a,"state",status=401)
        self.post(self.b,"assign",id=pending["id"],assignee="新名",status=403)
        self.tool(self.b,"rename",name="旧名")
        self.post(self.b,"rename",name="alice")
        done=self.post(self.b,"get",id=t["id"])
        self.assertEqual(done["author"],done["owner"])
        self.assertIn("已撤销",done["owner"])
        self.assertEqual(done["result"],"alice result")
        by_body={e["body"]:e["who"] for e in self.post(self.b,"state")["events"]}
        self.assertEqual(by_body["原成员发言"],done["owner"])
        self.assertEqual(by_body["新成员发言"],"alice")
        self.post(self.owner,"revoke",name="alice")
        code=self.post(self.owner,"invite")["invite"]
        self.post("","join",name="alice",invite=code)
        server.setup()
        self.assertEqual(done,self.post(self.owner,"get",id=t["id"]))

    def test_legacy_name_migration(self):
        self.post(self.a,"say",text="old")
        self.post(self.a,"rename",name="oldname")
        db=server.connect()
        db.execute("UPDATE agents SET digest=NULL WHERE name='oldname'")
        db.close()
        server.setup()
        server.setup()
        self.post(self.owner,"rename",target="bob",name="oldname")
        self.post(self.b,"rename",name="alice")
        e=next(e for e in self.post(self.b,"state")["events"] if e["body"]=="old")
        self.assertTrue(e["who"].startswith("oldname（已撤销 #"))
        self.assertEqual(e["who"].count("已撤销"),1)

    def test_http(self):
        self.remote(self.owner,"tools/list",status=403)
        self.remote("","tools/list",status=401)
        self.remote(self.a,"tools/list",headers={"Origin":"https://example.org"},status=403)
        self.remote(self.a,"tools/list",headers={"MCP-Protocol-Version":"wrong"},status=400)
        self.assertEqual(self.remote(self.a,"tools/list")["result"]["tools"],hub.tools())
        r=self.remote(self.a,"tools/call",dict(name="hub_rename",arguments={"name":"x","target":"bob"}))
        self.assertIn("error",r)
        first,second=self.tool(self.a,"plan",items=[{"title":"A"},{"title":"B","after":[1]}])["created"]
        self.tool(self.b,"next")
        self.tool(self.b,"deliver",id=first["id"],summary="api",artifacts="a.py",verification="test",next_step="review")
        dep=self.tool(self.a,"context",id=second["id"])["dependencies"][0]
        self.assertEqual(json.loads(dep["result"])["next_step"],"review")
        self.assertTrue(self.tool(self.a,"wait",after=0)["events"])
        self.assertEqual(self.tool(self.a,"next")["id"],second["id"])
        with server.app.test_client() as client:
            r=client.post("/mcp",headers={"Authorization":"Bearer "+self.a},json={"jsonrpc":"2.0","method":"notifications/initialized"})
            self.assertEqual(r.status_code,202)

if __name__=="__main__": unittest.main()
