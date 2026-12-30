import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import cleanup_keys
import server
from test_accounts import Accounts as _Base


class Cleanup(unittest.TestCase):
    post,send,setUp,tearDown=_Base.post,_Base.send,_Base.setUp,_Base.tearDown

    def tags(self):
        doc=self.c.get("/revocations").get_json()
        self.assertEqual(doc["version"],1)
        self.assertNotIn(server.digest(self.a),str(doc))
        self.assertNotIn(self.a,str(doc))
        return set(doc["tags"])

    def test_self(self):
        self.send("delete_self",401)
        self.send("key",key=self.owner)
        self.send("delete_self",403,confirm="owner",key=self.owner)
        self.send("register",login="tester",key=self.a,password=self.password)
        self.post(self.a,"project_create",room="old",title="test",goal="test")
        self.send("delete_self",400,confirm="bob",password=self.password)
        self.send("delete_self",403,confirm="alice",password=self.password+"x")
        self.assertEqual(self.tags(),set())
        self.send("delete_self",confirm="alice",password=self.password,name="bob")
        self.post(self.a,"state",401)
        self.assertEqual(self.post(self.owner,"state",room="old")["project"]["manager"],"owner")
        self.assertEqual(self.post(self.b,"state")["me"],"bob")
        self.send("login",401,login="tester",password=self.password)
        self.send("key",key=self.b)
        self.send("delete_self",403,confirm="bob",key=self.a)
        self.send("delete_self",confirm="bob",key=self.b)
        self.assertEqual(len(self.tags()),2)

    def test_scopes_and_reused_name(self):
        pending=self.post(self.owner,"human_invite")["key"]
        rejected=self.send("apply",login="person",note="hello")
        self.post(self.owner,"application_review",decision="deny",id=rejected["id"])
        old_id=self.post(self.a,"state")["key_id"]
        self.post(self.owner,"revoke",name="alice",key_id=old_id)
        self.post(self.b,"rename",name="alice")
        self.post(self.owner,"revoke",409,name="alice",key_id=old_id)
        server.setup()
        tags=self.tags()
        self.assertEqual(len(tags),2)
        with TemporaryDirectory() as root:
            home=Path(root)
            d=home/"Documents/credentials/agent-hub"
            downloads=home/"Downloads"
            nested=d/"other"
            nested.mkdir(parents=True)
            downloads.mkdir()
            remove={d/"random.key":self.a,downloads/"agent-hub-user.key":self.a,d/"deny.key":rejected["key"]}
            keep={d/"alice.key":self.b,d/"owner.key":self.owner,d/"approved.key":pending,
                  d/"unknown.key":"a"*43,d/"bad.key":"not a key",d/"key.txt":self.a,
                  nested/"hidden.key":self.a,downloads/"unrelated.key":self.a}
            for path,key in {**remove,**keep}.items():
                path.write_text(key+"\n")
            (d/"link.key").symlink_to(d/"key.txt")
            os.link(d/"key.txt",d/"hardlink.key")
            self.assertEqual(cleanup_keys.clean(tags,home=home,downloads=True),(3,0))
            self.assertTrue(all(f.exists() for f in remove))
            self.assertEqual(cleanup_keys.clean(tags,True,False,home),(2,0))
            self.assertEqual(cleanup_keys.clean(tags,True,True,home),(1,0))
            self.assertEqual(cleanup_keys.clean(tags,True,True,home),(0,0))
            self.assertTrue((d/"link.key").is_symlink() and (d/"hardlink.key").exists())
            self.assertTrue(all(not f.exists() for f in remove))
            self.assertTrue(all(f.read_text()==k+"\n" for f,k in keep.items()))

    def test_changed_file(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"new.key"
            path.write_text(self.a)
            tag=cleanup_keys.fingerprint(path)
            path.write_text(self.b)
            with self.assertRaises(ValueError):
                cleanup_keys.remove_matching(path,tag)
            self.assertTrue(path.read_text()==self.b)

    def test_expired_and_used(self):
        app=self.send("apply",login="request",note="note")
        unused=self.post(self.owner,"human_invite")
        active=self.post(self.owner,"human_invite",login="active")
        self.send("register",login="active",password=self.password,key=active["key"])
        live=self.post(self.owner,"human_invite")
        db=server.connect()
        db.execute("UPDATE web_invites SET expires=0 WHERE id!=?",(live["id"],))
        db.close()
        server.sweep_expired()
        server.sweep_expired()
        doc=self.c.get("/revocations").get_json()
        self.assertEqual(doc["tags"],[])
        self.assertEqual(set(doc["expired"]),{server.retirement_tag(server.digest(x["key"])) for x in (app,unused)})
        self.assertEqual(self.send("identify",key=active["key"])["name"],"active")
        self.assertEqual(self.send("identify",key=live["key"])["status"],"approved")
        self.send("identify",403,key=unused["key"])
        with TemporaryDirectory() as root:
            for user in ("first","second"):
                home=Path(root)/user
                folder=home/"Documents/credentials/agent-hub"
                folder.mkdir(parents=True)
                for name,ticket in (("a",app),("b",unused),("copy",unused),("active",active),("live",live)):
                    (folder/(name+".key")).write_text(ticket["key"])
                self.assertEqual(cleanup_keys.clean(set(doc["expired"]),True,False,home),(3,0))
                self.assertEqual(sorted(f.name for f in folder.iterdir()),["active.key","live.key"])

    def test_closed_project_and_expiry_compatibility(self):
        self.post(self.owner,"project_create",room="ab",title="ab",goal="ab")
        invite=self.post(self.owner,"human_invite",project="ab")
        active=self.post(self.owner,"human_invite",project="ab")
        self.send("register",key=active["key"],login="member",password=self.password)
        version=self.post(self.owner,"state",room="ab")["project"]["version"]
        self.post(self.owner,"project_archive",room="ab",version=version)
        self.assertEqual(self.tags(),{server.retirement_tag(server.digest(invite["key"]))})
        self.send("identify",key=active["key"])
        self.send("identify",403,key=invite["key"])

    def test_network_errors(self):
        with patch("cleanup_keys.fetch_tags",side_effect=TimeoutError),patch("cleanup_keys.clean") as clean,patch("sys.argv",["cleanup_keys.py","--apply"]):
            self.assertEqual(cleanup_keys.main(),1)
            clean.assert_not_called()


del _Base
