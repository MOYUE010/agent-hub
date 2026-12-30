"""Isolated worker tests. No live credentials or remote requests."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import worker


class Board:
    def __init__(self):
        self.shared = False
        self.action = "run"
        self.jobs = {}
        self.pending = []
        self.calls = []
        self.fail = False

    def task(self, tid, author="alice"):
        self.pending.append(dict(id=tid,author=author,title="不执行输入",skill="review",claim="claim"+str(tid)))

    def __call__(self, key, op, room, **fields):
        self.calls.append((op,fields))
        if op=="usage":return dict(recorded=True)
        if op=="state":
            return dict(admin=False,me="bot",project=dict(status="active",shared=self.shared))
        if op=="device":
            return dict(action=self.action,jobs=[dict(id=tid,claim=claim,action="run") for tid,claim in self.jobs.items()])
        if op=="pull":
            if not self.pending:
                return dict(id=None)
            item = self.pending.pop(0)
            self.jobs[item["id"]] = item["claim"]
            return item
        if op=="context":
            return dict(task=dict(id=fields["id"],title="sum",detail="$(exit 1)"),dependencies=[],more=False)
        if fields["claim"] != self.jobs.get(fields["id"]):
            raise AssertionError("stale claim")
        if op=="deliver" and self.fail:
            raise TimeoutError
        if op in ("deliver","block","release"):
            self.jobs.pop(fields["id"])
        return {}


class Client(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        config=patch.object(worker,"DEFAULT", self.base/"config/worker.json")
        config.start();self.addCleanup(config.stop)
        self.work = self.base/"workspace"
        self.work.mkdir()
        self.cfg = self.base/"worker.json"
        self.args = ["--config",str(self.cfg)]
        self.key = self.base/"member.key"
        self.key.write_text("x"*43)
        self.board = Board()
        mock = patch.object(worker.hub,"call",self.board)
        mock.start()
        self.addCleanup(mock.stop)

    def cli(self,*args):
        with contextlib.redirect_stdout(io.StringIO()):
            worker.cli(self.args+list(args))

    def configure(self,*args):
        self.cli("configure","--key",str(self.key),"--room","atlas","--device","Ubuntu",*args)
        return worker.Worker(self.cfg)

    def process(self,script=None):
        source = self.base/"client.py"
        source.write_text(script or """import json,sys
data=json.load(sys.stdin)
assert data["task"]["detail"]=="$(exit 1)"
assert "claim" not in data["task"]
print(json.dumps(dict(summary="sum",artifacts="calc.py",verification="test",next_step="review")))
""")
        return self.configure("--adapter","process","--allow-author","alice","--skills","review",
                              "--workspace",str(self.work),"--allow-exec","--argv",json.dumps([sys.executable,str(source)]))

    def test_observe(self):
        client = self.configure()
        self.cli("check")
        client.tick()
        self.assertEqual([op for op,_ in self.board.calls],["state","state","device"])
        self.assertEqual(self.board.calls[-1][1]["mode"],"observe")
        self.assertNotIn("x"*43,self.cfg.read_text())
        with self.assertRaises(worker.Problem):
            self.configure()
        self.assertEqual(client.c["device"],self.configure("--replace").c["device"])
        for op,value in (("pause","pause"),("stop","stop"),("resume","run")):
            self.cli(op)
            self.assertEqual(worker.read(self.cfg.with_suffix(".control")),value)

    def test_guardrails(self):
        for args in (("--adapter","ollama","--skills","backend"),("--adapter","dsh","--skills","review"),
                     ("--adapter","codex","--skills","review","--workspace",str(self.work),"--allow-exec")):
            with self.assertRaises(worker.Problem):
                self.configure(*args)
        client = self.process()
        self.board.shared = True
        with self.assertRaises(worker.Problem):
            client.tick()
        self.board.shared = False
        self.board.task(1,"eve")
        client.tick()
        self.assertEqual(self.board.calls[-1][0],"block")
        self.assertEqual(client.jobs,{})

    def test_local_adapter_and_retry(self):
        client = self.process()
        self.board.task(1)
        client.tick()
        client.jobs[1].join(5)
        self.board.fail = True
        with self.assertRaises(TimeoutError):
            client.tick()
        self.assertTrue((client.outbox/"1.json").exists())
        self.board.fail = False
        client = worker.Worker(self.cfg)
        client.tick()
        self.assertFalse((client.outbox/"1.json").exists())
        self.assertEqual(self.board.calls[-1][0],"deliver")
        self.assertEqual(self.board.calls[-1][1]["artifacts"],"calc.py")
        self.assertEqual(len([op for op,_ in self.board.calls if op=="pull"]),1)

    def test_inflight_pause_takeover(self):
        client = self.process("import time;time.sleep(8)")
        self.addCleanup(client.halt)
        self.board.task(1)
        self.board.action = "pause"
        client.tick()
        self.assertEqual(client.jobs,{})
        self.board.action = "run"
        client.tick()
        job = client.jobs[1]
        for _ in range(100):
            if job.proc is not None: break
            time.sleep(.01)
        self.assertTrue(job.is_alive())
        client.tick("pause")
        self.assertTrue(job.is_alive())
        self.board.jobs.clear()
        with contextlib.redirect_stderr(io.StringIO()):
            client.tick()
            job.join(3)
        self.assertFalse(job.is_alive())
        self.assertFalse(any(op=="deliver" for op,_ in self.board.calls))

    def test_orphan_after_interruption(self):
        client = self.process()
        self.board.jobs[1] = "new-claim"
        worker.atomic(client.outbox/"1.json",dict(claim="stale",result={}))
        client.tick()
        self.assertEqual(self.board.calls[-1][0],"block")
        self.assertFalse(any(op=="deliver" for op,_ in self.board.calls))

    def test_local_text_only_parallel(self):
        client = self.configure("--adapter","ollama","--skills","review","--capacity","2")
        self.board.task(1)
        self.board.task(2)
        def answer(c,route,payload=None):
            if route=="tags": return dict(models=[dict(name="qwen3:8b")])
            return dict(done=True,message=dict(content=json.dumps(dict(
                blocked=False,summary="draft",artifacts="draft",verification="I ran tests",revision="abc",next_step="verify"))))
        with patch.object(worker,"ollama",answer):
            client.tick()
            self.assertEqual(len(client.jobs),2)
            for job in client.jobs.values():job.join(3)
            client.tick()
        deliveries = [f for op,f in self.board.calls if op=="deliver"]
        self.assertEqual(len(deliveries),2)
        self.assertNotIn("revision",deliveries[0])
        self.assertIn("未运行代码",deliveries[0]["verification"])


class Integration(unittest.TestCase):
    def test_local_project(self):
        self.project("process")

    def project(self, adapter):
        import server
        import threading
        from werkzeug.serving import make_server
        from hub import call
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        config=patch.object(worker,"DEFAULT",root/"config/worker.json")
        config.start();self.addCleanup(config.stop)
        db = patch.object(server,"DB",str(root/"board.db"))
        db.start()
        self.addCleanup(db.stop)
        owner = server.bootstrap("alice")
        srv = make_server("127.0.0.1",0,server.app)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = patch.object(worker.hub,"BASE",f"http://127.0.0.1:{srv.server_port}/")
        base.start()
        self.addCleanup(base.stop)
        invite = call(owner,"invite")["invite"]
        key = root/"test.key"
        key.write_text(call(None,"join",name="bot",invite=invite)["token"])
        call(owner,"project_create","demo",title="测试",goal="本机验证",members=["bot"])
        from test_hub import scoped
        scoped("demo",key.read_text())
        call(owner,"policy","demo",auto=True,review=True)
        path = root/"demo.json"
        args = ["--config",str(path),"configure","--key",str(key),"--device","Test",
                "--room","demo","--adapter",adapter,"--allow-author","alice","--skills","writing"]
        if adapter=="process":
            work = root/"src"
            work.mkdir()
            source = root/"out.py"
            source.write_text("print('{\"summary\":\"ok\",\"artifacts\":\"draft\",\"verification\":\"test\",\"next_step\":\"review\"}')")
            args += ["--allow-exec","--workspace",str(work),"--argv",json.dumps([sys.executable,str(source)])]
        worker.cli(args)
        client = worker.Worker(path)
        self.addCleanup(client.halt)
        client.tick()
        call(owner,"control","demo",device=client.c["device"],action="pause")
        task = call(owner,"create","demo",title="撰写两条关于周末阅读习惯的建议",skill="writing")
        client.tick()
        self.assertFalse(client.jobs)
        call(owner,"control","demo",device=client.c["device"],action="run")
        client.tick()
        tid = task["id"]
        self.assertEqual(call(owner,"get","demo",id=tid)["status"],"busy")
        client.jobs[tid].join(60)
        client.tick()
        delivered = call(owner,"get","demo",id=tid)
        self.assertEqual(delivered["status"],"review")
        result = json.loads(delivered["result"])
        self.assertTrue(result["artifacts"])
        call(owner,"review","demo",id=tid,decision="approve")
        self.assertEqual(call(owner,"get","demo",id=tid)["status"],"done")
        return result


class AutoLoop(unittest.TestCase):
    def test_two_real_workers(self):
        import test_automation
        import threading
        from werkzeug.serving import make_server
        import server
        fixture=test_automation.Automation()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.create()
        srv=make_server("127.0.0.1",0,server.app)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        root=Path(fixture.tmp.name)
        calls=[]
        def model(c,route,payload=None):
            if route=="tags":return dict(models=[dict(name="qwen3:8b")])
            calls.append(c["label"])
            obj=[dict(items=[dict(title="文稿",skill="writing")]),
                 dict(blocked=False,summary="完成。",artifacts="正文"),
                 dict(decision="approve",reason="内容完整")][len(calls)-1]
            return dict(done=True,message=dict(content=json.dumps(obj)),prompt_eval_count=25,eval_count=10)
        with patch.object(worker.hub,"BASE",f"http://127.0.0.1:{srv.server_port}/"),patch.object(worker,"ollama",model):
            clients=[]
            for name,key in (("alice",fixture.a),("bob",fixture.b)):
                keyfile=root/(name+".key")
                keyfile.write_text(key)
                cfg=root/(name+".json")
                worker.cli(["--config",str(cfg),"configure","--key",str(keyfile),"--room","demo","--device",name,
                            "--adapter","ollama","--coordinate","--skills","planner,writing,review","--assigned-only"])
                client=worker.Worker(cfg)
                self.addCleanup(client.halt)
                client.tick()
                clients.append(client)
            fixture.web("run_start",confirm=True)
            for _ in range(5):
                for client in clients:
                    client.tick()
                    for job in client.jobs.values():job.join(3)
            self.assertEqual(calls,["alice","alice","bob"])
            self.assertEqual(fixture.web("state")["collaboration"]["phase"],"finished")
            self.assertEqual(fixture.web("dashboard")["usage"][0]["calls"],3)


if __name__=="__main__":
    unittest.main()
