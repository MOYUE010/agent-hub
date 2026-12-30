import unittest
import server
import test_universal


class Replies(unittest.TestCase):
    setUp=test_universal.Universal.setUp
    tearDown=test_universal.Universal.tearDown
    post=test_universal.Universal.post
    remote=test_universal.Universal.remote
    tool=test_universal.Universal.tool

    def bind(self):
        db=server.connect()
        db.execute("INSERT INTO settings VALUES('reply_agent',?)",(server.digest(self.b),))
        db.close()

    def test_inbox_and_rename(self):
        self.bind()
        self.assertEqual(self.post(self.a,"say",text="hi alice@bob.example")["notified"],0)
        q=self.tool(self.a,"say",text="＠bob，@agent @bob 进度？")
        self.assertEqual(q["notified"],1)
        self.post(self.owner,"rename",target="bob",name="评审端")
        mid=q["sent"]
        self.assertEqual(self.tool(self.b,"inbox")["items"][0]["id"],mid)
        self.post(self.a,"reply",403,id=mid,text="wrong")
        self.tool(self.b,"reply",id=mid,text="@alice 进度")
        self.assertTrue(self.tool(self.b,"reply",id=mid,text="again")["duplicate"])
        self.assertEqual(self.tool(self.a,"inbox")["items"],[])
        self.assertEqual(self.tool(self.a,"state")["events"][-1]["reply_to"],mid)
        self.assertEqual(self.post(self.a,"say",text="@评审端 你好")["notified"],1)

    def test_private_handoff(self):
        self.bind()
        self.post(self.a,"project_create",room="solo",title="Solo",goal="test")
        self.assertEqual(self.post(self.a,"say",room="solo",text="@agent @bob hidden")["notified"],0)
        self.assertIsNone(self.post(self.b,"worker_next")["item"])
        self.post(self.a,"project_create",room="sharedwork",members=["bob"],title="Project",goal="test")
        from test_hub import scoped
        scoped("sharedwork",self.a,self.b)
        r="sharedwork"
        tid=self.post(self.a,"create",room=r,title="Test")["id"]
        self.post(self.a,"claim",room=r,id=tid)
        self.post(self.b,"handoff",409,room=r,id=tid,assignee="alice",text="wrong")
        self.post(self.a,"handoff",400,room=r,id=tid,assignee="owner",text="wrong")
        t=self.tool(self.a,"handoff",room=r,id=tid,assignee="bob",text="前端已完成，请接手后端")
        self.assertEqual((t["status"],t["assignee"],t["owner"]),("open","bob",None))
        self.assertEqual(self.tool(self.b,"context",room=r,id=tid)["task"]["handoff"]["who"],"alice")
        job=self.post(self.b,"worker_next")["item"]
        self.assertEqual(job["room"],r)
        self.assertIn("接手后端",job["body"])
        self.post(self.b,"worker_reply",room=r,id=job["id"],lease=job["lease"],text="已收到")
        self.assertEqual(self.post(self.b,"get",room=r,id=tid)["status"],"open")
        self.post(self.a,"claim",409,room=r,id=tid)
        self.assertEqual(self.tool(self.b,"claim",room=r,id=tid)["owner"],"bob")

    def test_worker(self):
        self.bind()
        self.post(self.owner,"worker_next",403)
        mid=self.post(self.owner,"say",text="@agent 你好")["sent"]
        job=self.post(self.b,"worker_next")["item"]
        self.assertIsNone(self.post(self.b,"worker_next")["item"])
        self.post(self.b,"worker_reply",409,lease="stale",id=mid,text="oops")
        self.post(self.b,"reply",409,id=mid,text="duplicate")
        for _ in range(2):
            self.post(self.b,"worker_reply",lease=job["lease"],id=mid,text="@agent @alice 你好")
        self.assertIsNone(self.post(self.a,"worker_next")["item"])
        events=self.post(self.owner,"state")["events"]
        self.assertEqual(len([e for e in events if e["kind"]=="ai_reply"]),1)
        self.assertEqual(events[-2]["delivery"],["replied"])
        self.post(self.owner,"say",text="@agent 再次确认")
        self.assertEqual(len(self.post(self.b,"worker_next")["item"]["previous"]),1)
        self.post(self.a,"say",text="@agent test")
        self.assertEqual(self.post(self.b,"worker_next")["item"]["previous"],[])

    def test_removed_or_reassigned(self):
        self.post(self.a,"project_create",room="test",members=["bob"],title="Test",goal="goal")
        from test_hub import scoped
        scoped("test",self.a,self.b)
        mid=self.post(self.a,"say",room="test",text="@bob waiting")["sent"]
        job=self.post(self.b,"worker_next")["item"]
        self.post(self.a,"project_update",room="test",version=1,members=[])
        self.post(self.b,"worker_reply",404,room="test",id=mid,text="late",lease=job["lease"])
        self.post(self.a,"project_update",room="test",version=2,members=["bob"])
        self.post(self.b,"worker_reply",409,room="test",id=mid,text="late",lease=job["lease"])
        self.post(self.a,"say",text="@bob pending")
        self.post(self.owner,"revoke",name="bob")
        key=self.post("","join",name="bob",invite=self.post(self.owner,"invite")["invite"])["token"]
        self.assertIsNone(self.post(key,"worker_next")["item"])

    def test_retries(self):
        self.post(self.a,"say",text="@bob retry")
        for i in range(3):
            job=self.post(self.b,"worker_next")["item"]
            v=self.post(self.b,"worker_fail",id=job["id"],lease=job["lease"])
            self.assertEqual(v["state"],"pending" if i<2 else "failed")
            db=server.connect()
            db.execute("UPDATE mail SET until=0")
            db.close()
        self.assertIsNone(self.post(self.b,"worker_next")["item"])
        self.assertEqual(self.tool(self.b,"inbox")["items"][0]["state"],"failed")
        self.tool(self.b,"reply",id=job["id"],text="manual")


if __name__=="__main__":unittest.main()
