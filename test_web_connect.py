"""Run the downloaded quickstart in a temporary home, entirely against loopback."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from unittest.mock import patch
from zipfile import ZipFile

from werkzeug.serving import make_server
import server


def check():
    src=Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as folder,patch.object(server,"ROOT",Path(folder)),\
         patch.object(server,"DB",str(Path(folder)/"test.db")),patch.object(server,"WEB_PATH","/"),patch.dict(server.app.config,TESTING=True):
        base=Path(folder)
        for fname in ("index.html","views.js","workspace.css","desk.js","desk.css","style.css","app.js","flow.js","flow.css","connect.css","connect.js","key-manager.js","mark.svg"):
            shutil.copy(src/fname,base/fname)
        owner=server.bootstrap("owner")
        auth={"Authorization":"Bearer "+owner}
        with server.app.test_client() as c:
            code=c.post("/api",json={"op":"invite"},headers=auth).get_json()["invite"]
            token=c.post("/api",json={"op":"join","invite":code,"name":"后端甲"}).get_json()["token"]
            c.post("/api",json={"op":"project_create","title":"试验台","members":["后端甲"],"room":"test","goal":"测试"},headers=auth)
        srv=make_server("127.0.0.1",0,server.app)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        url="http://127.0.0.1:%d/"%srv.server_port
        try:
            home=base/"test home"
            cred=home/"Documents/credentials/agent-hub/codex.key"
            cred.parent.mkdir(mode=0o700,parents=True)
            cred.write_text(token)
            kit=base/"agent-kit.zip"
            with ZipFile(kit,"w") as z:
                for name in ("configure.py","install_dsh.py","agent-team/SKILL.md","worker.py","dsh-team/SKILL.md","dsh_bridge.py"):
                    z.write(src/name,name)
                bridge=(src/"hub.py").read_text(encoding="utf-8")
                assert "https://hub.example.org/agent-hub/" in bridge
                z.writestr("hub.py",bridge.replace("https://hub.example.org/agent-hub/",url))
            sha=hashlib.sha256(kit.read_bytes()).hexdigest()
            browser=subprocess.run(["node",str(src/"test_connect.cjs")],
                input=json.dumps(dict(url=url,token=owner,key=str(cred))),text=True,capture_output=True,timeout=40)
            if browser.returncode:
                raise AssertionError(browser.stderr.replace(owner,"").replace(token,"")[:1200])
            quickstart=browser.stdout.strip()
            assert owner not in quickstart and token not in quickstart and sha in quickstart
            assert quickstart.count(url+"agent-kit.zip")==1
            env=dict(HOME=str(home),CODEX_HOME=str(home/".codex"),DSH_HOME=str(home/".dsh"),
                     PATH=os.environ["PATH"],LC_ALL="C.UTF-8",NO_PROXY="127.0.0.1")
            def run(command):
                out=subprocess.run(["bash","-c",command],cwd=home,text=True,capture_output=True,env=env,timeout=20)
                assert token not in out.stdout and token not in out.stderr
                return out
            assert run(quickstart.replace(sha,"0"*64)).returncode!=0
            assert not (home/".codex/config.toml").exists()
            out=run(quickstart)
            if out.returncode:
                raise AssertionError(out.stderr[:400])
            assert "后端甲" in out.stdout
            assert (home/".codex/config.toml").is_file()
            assert (home/".agents/skills/agent-team/SKILL.md").is_file()
            assert run(quickstart).returncode==0
            (home/".dsh").mkdir()
            cred.rename(cred.with_name("dsh.key"))
            dsh=quickstart.replace("'codex'","'dsh'")+" '--device' 'test-laptop'"
            out=run(dsh)
            if out.returncode:
                raise AssertionError(out.stderr[:400])
            assert (home/".dsh/skills/dsh-team/SKILL.md").is_file()
            assert (home/".config/agent-hub/worker.json").is_file()
            print("PASS 接入中心 · 邀请、密钥核对、手机布局、校验失败、临时 Codex 与 DSH 安装、MCP 工具和 Worker 检测")
        finally:
            srv.shutdown()


if __name__=="__main__":
    check()
