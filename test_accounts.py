import secrets
import unittest
import server
import test_hub

class Accounts(unittest.TestCase):
    post=test_hub.TestHub.post
    tearDown=test_hub.TestHub.tearDown

    def setUp(self):
        test_hub.TestHub.setUp(self)
        server.windows.clear()
        self.h={'X-Hub-Web':'1','Origin':'https://hub.example.org'}
        self.c=server.app.test_client()
        self.password=secrets.token_urlsafe(20)
        self.base='https://hub.example.org'


    def send(self,op,status=200,route='/auth',**fields):
        r=self.c.post(route,base_url=self.base,json=dict(op=op,**fields),headers=self.h)
        self.assertEqual(r.status_code,status,(op,r.status_code))
        d=r.get_json()
        if 'context' in d:
            cookie=self.c.get_cookie(server.COOKIE,path=server.WEB_PATH,domain='hub.example.org')
            self.assertTrue(cookie and cookie.secure and cookie.http_only and cookie.same_site=='Strict')
            self.h['X-Hub-Context']=d['context']
            self.c.set_cookie(server.COOKIE,cookie.value,domain="hub.example.org",path="/")
        return d

    def test_browser_local_agents(self):
        self.send("link_agents",401,keys=[self.b])
        self.send("key",key=self.a)
        def names():
            return {x["name"] for x in self.send("projects",200,"/api")["directory"]}
        self.assertEqual(names(),{"alice"})
        self.send("rename",403,"/api",target="bob",name="other")
        result=self.send("link_agents",keys=[self.owner,self.a,self.b,self.b,"wrong"])
        self.assertEqual(result,dict(added=1,skipped=4))
        self.assertEqual(names(),{"alice","bob"})
        public=self.send("state",200,"/api")
        self.assertEqual(public["project"]["members"],["alice","bob"])
        self.assertEqual({x["name"] for x in public["agents"]},{"alice","bob"})
        self.assertEqual(self.post(self.a,"state")["project"]["members"],["alice"])
        identity=self.post(self.b,"state")["key_id"]
        self.send("rename",409,"/api",target="bob",name="worker",key_id="stale")
        self.send("rename",200,"/api",target="bob",name="worker",key_id=identity)
        self.assertEqual(names(),{"alice","worker"})
        self.assertEqual(self.post(self.b,"state")["me"],"worker")
        self.send("revoke",403,"/api",name="worker")
        self.send("unlink_agent",name="worker",key_id=identity)
        self.assertEqual(names(),{"alice"})
        self.send("rename",403,"/api",target="worker",name="bob",key_id=identity)
        self.send("link_agents",keys=[self.b])
        self.send("logout")
        self.send("key",key=self.a)
        self.assertEqual(names(),{"alice"})
        db=server.connect()
        self.assertEqual(db.execute("SELECT count(*) FROM local_agents").fetchone()[0],0)
        db.close()

    def test_link_does_not_follow_recycled_name(self):
        self.send("key",key=self.a)
        self.send("link_agents",keys=[self.b])
        self.post(self.owner,"revoke",name="bob")
        code=self.post(self.owner,"invite")["invite"]
        self.post("","join",name="bob",invite=code)
        self.send("rename",403,"/api",target="bob",name="other")
        self.assertEqual(len(self.send("projects",200,"/api")["directory"]),1)

    def test_link_excludes_bound_accounts(self):
        self.send("key",key=self.a)
        self.send("link_agents",keys=[self.b])
        other=server.app.test_client()
        r=other.post("/auth",base_url=self.base,headers=self.h,json=dict(op="register",login="bob",password=self.password,key=self.b))
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.send("link_agents",keys=[self.b])["added"],0)
        self.assertEqual(self.send("state",200,"/api")["project"]["members"],["alice"])

    def test_key_identity(self):
        preview=self.send("identify",key=self.a)
        self.assertEqual(preview["name"],"alice")
        self.assertEqual(preview["status"],"active")
        self.assertFalse(self.send("session")["authenticated"])
        self.assertTrue(self.send("identify",key=self.owner)["admin"])
        self.send("key_directory",401)
        self.send("register",key=self.a,login="account",password=self.password)
        self.send("key_directory",403)
        self.send("identify",key=self.b)
        self.assertEqual(self.send("session")["me"],"alice")
        self.post(self.a,"rename",name="新名")
        changed=self.send("identify",key=self.a)
        self.assertEqual(changed["name"],"新名")
        self.assertEqual(changed["login"],"account")
        self.assertEqual(changed["key_id"],preview["key_id"])
        self.assertEqual(self.post(self.a,"state")["key_id"],changed["key_id"])
        self.assertNotIn(changed["key_id"],str(self.post(self.b,"projects")))
        self.assertNotIn("account",str(self.post(self.b,"projects")))
        self.send("key",key=self.owner)
        directory=self.send("key_directory")
        self.assertNotIn(server.digest(self.a),str(directory))
        self.assertNotIn(self.a,str(directory))
        person=next(a for a in directory["directory"] if a["name"]=="新名")
        self.assertEqual(person["key_id"],changed["key_id"])
        self.assertEqual(person["login"],"account")
        self.post(self.owner,"revoke",name="新名")
        self.post(self.b,"rename",name="新名")
        self.send("identify",403,key=self.a)
        self.assertNotEqual(self.send("identify",key=self.b)["key_id"],changed["key_id"])
        self.assertNotIn(changed["key_id"],str(self.send("key_directory")))

    def test_invitation_identity(self):
        app=self.send("apply",login="测试",note="note")
        self.assertEqual(self.send("identify",key=app["key"])["status"],"pending")
        self.post(self.owner,"application_review",id=app["id"],decision="approve")
        self.assertEqual(self.send("identify",key=app["key"])["status"],"approved")
        self.assertEqual(self.post(self.owner,"applications")["items"][0]["key_id"],app["key_id"])
        self.send("register",key=app["key"],login="测试",password=self.password)
        self.assertEqual(self.send("identify",key=app["key"])["key_id"],app["key_id"])
        invite=self.post(self.owner,"human_invite")
        self.assertFalse(self.send("identify",key=invite["key"])["login"])
        self.post(self.owner,"application_review",id=invite["id"],decision="deny")
        self.send("identify",403,key=invite["key"])
        self.send("identify",403,key="abc")
        self.send("identify",403,key=secrets.token_urlsafe(32))

    def test_application(self):
        app=self.send('apply',login='测试用户',note='网页协作')
        self.send('register',409,key=app['key'],login='测试用户',password=self.password)
        self.post(self.a,'application_review',403,id=app["id"],decision="approve")
        self.post(self.owner,'application_review',id=app["id"],decision="approve")
        self.send('register',403,key=app['key'],login='别人',password=self.password)
        user=self.send('register',key=app['key'],login='测试用户',password=self.password,admin=True)
        self.assertFalse(user['admin'])
        self.send('check',409,key=app["key"])
        self.send('applications',403,'/api')
        self.send('brand',403,'/api',title='x')
        self.send('say',200,'/api',text='hi',who='owner')
        self.assertEqual(self.post(self.owner,'state')['events'][-1]['who'],'测试用户')
        self.send('rename',200,'/api',name='新名字')
        self.assertEqual(self.send('session')['me'],'新名字')
        self.send('logout')
        self.send('state',401,'/api')
        self.send('login',401,login='测试用户',password="wrong")
        self.assertEqual(self.send('login',login='测试用户',password=self.password)['me'],'新名字')
        newpw=secrets.token_urlsafe(20)
        self.send('password',current=self.password,password=newpw)
        self.send('login',401,login='测试用户',password=self.password)
        self.send('login',login='测试用户',password=newpw)
        self.post(self.owner,'revoke',name='新名字')
        self.send('state',401,'/api')
        self.send('login',401,login='测试用户',password=newpw)

    def test_invitation(self):
        self.post(self.owner,"project_create",room="private",title="private",goal="test")
        code=self.post(self.owner,'human_invite',project="private")['key']
        self.post("","join",403,name="member",invite=code)
        self.send('register',400,login="member",key=code,password='short')
        d=self.send('register',login="member",key=code,password=self.password)
        self.assertEqual(d['room'],'private')
        self.assertEqual(self.send("state",200,"/api",room="private")["me"],"member")
        self.send('register',409,login='again',key=code,password=self.password)
        self.send('register',403,login='other',key='invalid',password=self.password)
        legacy=self.post(self.owner,"invite")['invite']
        self.send('register',403,login='direct',key=legacy,password=self.password)
        self.post("","join",name="machine",invite=legacy)

    def test_session_guard(self):
        who=self.send("key",key=self.owner)
        self.assertTrue(who['admin'])
        self.assertTrue(self.send('state',200,'/api')['admin'])
        self.send('password',403,current='x',password=self.password)
        self.h['Origin']="https://other.invalid"
        self.send("state",403,"/api")
        self.h.pop('Origin')
        self.h['X-Hub-Context']='invalid'
        self.send("state",401,"/api")
        self.h['X-Hub-Context']=who["context"]
        self.send('session')
        self.h.pop("X-Hub-Web")
        self.send("state",403,"/api")

    def test_existing_key(self):
        self.post(self.owner,"project_create",room="mine",title="test",goal="check",members=["alice"])
        self.post(self.a,"say",room="mine",text="before")
        self.send("check",403,key=self.owner)
        self.send("register",403,key=self.owner,login="admin",password=self.password)
        self.assertEqual(self.send("check",key=self.a)["login"],"alice")
        user=self.send("register",key=self.a,login="alice-user",password=self.password)
        self.assertEqual(user["me"],"alice")
        self.send("register",409,key=self.a,login="again",password=self.password)
        self.send("logout")
        self.send("login",login="alice-user",password=self.password)
        self.send("say",200,"/api",room="mine",text="after")
        state=self.post(self.a,"state",room="mine")
        self.assertEqual([e["who"] for e in state["events"] if e["kind"]=="message"],["alice","alice"])
        self.assertEqual(len(self.post(self.owner,"state")["agents"]),3)
        self.post(self.owner,"revoke",name="bob")
        self.send("register",403,key=self.b,login="bob",password=self.password)
        self.post(self.owner,"revoke",name="alice")
        self.send("login",401,login="alice-user",password=self.password)
        self.send("state",401,"/api")

    def test_context_switch(self):
        first=self.send("key",key=self.a)
        second=self.send("key",key=self.b)
        self.h["X-Hub-Context"]=first["context"]
        self.send("say",401,"/api",text="old tab")
        self.h["X-Hub-Context"]=second["context"]
        self.assertEqual(self.send("state",200,"/api")["me"],"bob")
        db=server.connect()
        db.execute("UPDATE web_sessions SET expires=0")
        db.close()
        self.send("state",401,"/api")

    def test_reuse_login_after_revocation(self):
        self.send("register",key=self.a,login="alice",password=self.password)
        self.post(self.owner,"revoke",name="alice")
        self.post(self.owner,"rename",target="bob",name="alice")
        self.send("state",401,"/api")
        self.send("check",403,key=self.a)
        new_password=secrets.token_urlsafe(24)
        self.send("register",login="alice",key=self.b,password=new_password)
        self.send("login",401,login="alice",password=self.password)
        self.assertEqual(self.send("login",login="alice",password=new_password)["me"],"alice")

    def test_denied(self):
        a=self.send("apply",login="a1",note="申请")
        self.post(self.owner,"application_review",decision="deny",id=a['id'])
        self.send("check",403,key=a['key'])
        code=self.post(self.owner,"human_invite")['key']
        db=server.connect()
        db.execute("UPDATE web_invites SET expires=0")
        db.close()
        self.send("register",403,login="test",key=code,password=self.password)

if __name__=='__main__':unittest.main()
