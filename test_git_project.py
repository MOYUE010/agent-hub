"""Verify the operator workflow with a local bare repository. No external remotes."""
import argparse
import contextlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import git_project as gp
import server
import test_hub


@contextlib.contextmanager
def inside(root):
    current=Path.cwd()
    try:
        os.chdir(root)
        yield
    finally:os.chdir(current)


class GitTest(unittest.TestCase):
    setUp=test_hub.TestHub.setUp
    tearDown=test_hub.TestHub.tearDown
    post=test_hub.TestHub.post

    def test_lifecycle(self):
        root=Path(self.tmp.name)
        origin=str(root/"origin.git")
        self.post(self.owner,"project_create",room="app",title="Demo",goal="test",members=["alice"])
        from test_hub import scoped
        scoped("app",self.a)
        self.post(self.owner,"create",room="app",title="work")
        self.post(self.a,"next",room="app")
        db=server.connect()
        db.execute("INSERT INTO coordination VALUES('app','free',NULL,0,0,30,?,'main')",(origin,))
        db.close()
        def call(key,op,room,**fields):return self.post(key,op,room=room,**fields)
        key=root/"test.key";key.write_text(self.a)
        args=argparse.Namespace(key=key,room="app",id=1,action="start",push=True,note="test")
        work=root/"work"
        work.mkdir()
        with inside(work),patch.object(gp.hub,"call",call),patch.dict(os.environ,{"GIT_CONFIG_GLOBAL":os.devnull,"GIT_CONFIG_NOSYSTEM":"1","GIT_ALLOW_PROTOCOL":"file"}):
            gp.git("init","--bare",origin)
            gp.git("init","-b","main")
            gp.git("remote","add","origin",origin)
            gp.git("config","user.email","test@localhost")
            gp.git("config","user.name","Test")
            gp.git("commit","-m","base","--allow-empty")
            gp.execute(args)
            Path("demo").write_text("demo")
            gp.git("add","demo")
            gp.git("commit","-m","work")
            args.action="submit"
            gp.execute(args)
            self.post(self.a,"done",room="app",id=1,text="verified")
            gp.git("switch","main")
            key.write_text(self.owner)
            args.action="merge"
            with self.assertRaises(ValueError):gp.execute(args)
            db=server.connect()
            db.execute("UPDATE changes SET status='approve' WHERE id=1")
            db.close()
            gp.execute(args)
            self.assertTrue(Path("demo").exists())
            args.action="revert"
            args.sha=gp.git("rev-parse","HEAD")
            gp.execute(args)
            self.assertFalse(Path("demo").exists())
