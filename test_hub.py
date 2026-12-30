import concurrent.futures
import os
import tempfile
import unittest
import server

def scoped(room,*keys):
    """Seed a locked grant in the disposable test database."""
    db=server.connect()
    try:
        for key in keys:
            db.execute("INSERT OR REPLACE INTO execution_scope VALUES(?,?,NULL,1)",(server.digest(key),room))
    finally:db.close()

class TestHub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        server.DB = os.path.join(self.tmp.name, "db")
        self.owner = server.bootstrap("owner")
        self.a, self.b = [self.post("", "join", name=n, invite=self.post(self.owner, "invite")["invite"])["token"]
                          for n in ("alice","bob")]
        if getattr(self,"grant_main",True):scoped("main",self.a,self.b)

    def tearDown(self):
        self.tmp.cleanup()

    def post(self,key,op,status=200,**params):
        with server.app.test_client() as client:
            r = client.post("/api",json=dict(op=op,**params),headers={"Authorization":"Bearer "+key})
            self.assertEqual(r.status_code,status,r.get_json())
            return r.get_json()

    def test_rights(self):
        self.post("", "state",401)
        self.post(self.a,"invite",403)
        code = self.post(self.owner,"invite")["invite"]
        self.post("", "join",name="alice",invite=code,status=409)
        self.post("", "join",name="carol",invite=code)
        self.post("", "join",name="dave",invite=code,status=403)
        self.post(self.a,"project_create",title="other",goal="check",room="other")
        self.post(self.a,"say",text="abc",room="other")
        self.assertFalse(any(e["body"]=="abc" for e in self.post(self.b,"state")["events"]))
        self.post(self.owner,"revoke",name="alice")
        self.post(self.a,"state",401)

    def test_race(self):
        tid=self.post(self.a,"create",title="A")["id"]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda k:self.post(k,"next")["id"],[self.a,self.b]))
        self.assertCountEqual(results,[tid,None])
        db=server.connect()
        db.execute("UPDATE tasks SET until=0")
        db.close()
        self.assertEqual(self.post(self.b,"next")["id"],tid)
        self.post(self.b,"renew",id=tid)
        self.post(self.owner,"revoke",name="bob")
        self.assertEqual(self.post(self.a,"next")["id"],tid)

    def test_plan(self):
        self.post(self.a,"plan",items=[{"title":"A"},{"title":"B","after":[2]}],status=400)
        self.assertEqual(self.post(self.b,"state")["tasks"],[])
        plan = self.post(self.a,"plan",items=[{"title":"A"},{"title":"B"},{"title":"C","after":[1,2]}])
        a,b,c = [t["id"] for t in plan["created"]]
        self.assertEqual(self.post(self.a,"get",id=c)["blocked"],2)
        self.assertEqual(self.post(self.a,"next")["id"],a)
        self.assertEqual(self.post(self.b,"next")["id"],b)

    def test_flow(self):
        a=self.post(self.a,"create",title="A",skill="api")["id"]
        b=self.post(self.a,"create",title="B",deps=[a])["id"]
        self.post(self.b,"claim",id=b,status=409)
        self.post(self.b,"create",title="C",deps=[a],room="other",status=404)
        self.assertIsNone(self.post(self.b,"next")["id"])
        self.post(self.a,"profile",skills=["api"])
        self.assertEqual(self.post(self.a,"next")["id"],a)
        self.post(self.b,"done",id=a,text="false",status=409)
        self.post(self.a,"done",id=a,text="ok")
        self.assertEqual(self.post(self.b,"next")["id"],b)
        self.post(self.b,"release",id=b)

if __name__=="__main__":
    unittest.main()
