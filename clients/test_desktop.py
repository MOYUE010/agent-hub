"""Disposable TLS Hub + independent graphical display. Never connects to the public site."""
import os,sys,subprocess,tempfile,threading,time,secrets,json
from pathlib import Path
from werkzeug.serving import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
root=Path(__file__).resolve().parents[1]
src=root/"clients/desktop"
audit=root/".audit/native"
audit.mkdir(exist_ok=True,parents=True)
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp)
    server.DB=tmp+"/test.db";server.WEB_PATH="/";owner=server.bootstrap("owner")
    password=secrets.token_hex(12)
    with server.app.test_client() as c:
        def call(op,**args):
            return c.post("/api",json={"op":op,**args},headers={"Authorization":"Bearer "+owner}).get_json()
        key=call("join",invite=call("invite")["invite"],name="laptop-dev")["token"]
        auth=c.post('/auth',json=dict(op="register",key=call("human_invite",login="reader")["key"],login="reader",password=password),headers={"X-Hub-Web":"1"},base_url="https://hub.example.org")
        assert auth.status_code==200
        call("project_create",room="demo",title="跨平台交付",goal="验证安装、通信和项目隔离。",members=["laptop-dev","reader"])
        call("create",room="demo",title="客户端安装验收",detail="核对软件包版本及本机运行状态。",assignee="laptop-dev")
        call("create",room="demo",title="整理项目接入文档")
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',t/'fixture.key','-out',t/'fixture.crt','-days','1','-subj','/CN=localhost','-addext','subjectAltName=IP:127.0.0.1'],stderr=subprocess.DEVNULL,check=True)
    srv=make_server('127.0.0.1',0,server.app,ssl_context=(str(t/'fixture.crt'),str(t/'fixture.key')))
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    try:
        base="https://127.0.0.1:%d/"%srv.server_port
        env=dict(os.environ,SSL_CERT_FILE=str(t/"fixture.crt"),CGO_ENABLED="0")
        subprocess.run(["go","test","-count=1","-v"],cwd=src,check=True,env=dict(env,TEST_HUB=base,TEST_MEMBER=key,TEST_OWNER=owner,TEST_PASS=password))
        if os.getenv("TEST_XVFB")!="1":sys.exit()
        assert os.getenv("DISPLAY","").startswith(":") and int(os.environ["DISPLAY"][1:].split(".")[0])>=90
        (t/'main.go').write_text((src/'main.go').read_text().replace("https://hub.example.org/agent-hub/",base))
        (t/'overlay.json').write_text(json.dumps({'Replace':{str(src/'main.go'):str(t/'main.go')}}))
        subprocess.run(["go","build","-overlay",t/"overlay.json","-o",t/"demo","."],cwd=src,check=True,env=env)
        app=subprocess.Popen([t/"demo"],env=dict(env,HOME=tmp,XDG_CONFIG_HOME=tmp,XDG_CACHE_HOME=tmp))
        def x(*cmd):
            return subprocess.check_output(['xdotool',*map(str,cmd)],text=True).strip()
        def click(a,b):
            x("mousemove","--window",wid,a,b,"click",1);time.sleep(.36)
        def shot(name):
            assert app.poll() is None
            subprocess.run(['import','-window',wid,audit/(name+'.png')],check=True)
        try:
            time.sleep(.7);wid=x("search","--onlyvisible","--name","Agent Hub").splitlines()[0]
            x("windowfocus",wid);shot("login")
            click(190,175);x("type","reader");x("key","Tab");x("type",password)
            click(215,308);time.sleep(.8);shot("home")
            click(187,145);x("key","End","Return");click(120,194);shot("project");click(122,291);shot("chat")
            click(490,597);x("type","desktop-check");click(952,602);time.sleep(.4);shot("sent")
            with server.app.test_client() as c:
                assert any(e["body"]=="desktop-check" and e["who"]=="reader" for e in call("state",room="demo")["events"])
                assert not any(e["body"]=="desktop-check" for e in call("state",room="main")["events"])
            print("PASS desktop login, project change and chat isolation")
        finally:app.terminate();app.wait(timeout=5)
    finally:srv.shutdown()
