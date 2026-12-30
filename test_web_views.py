"""Browser tests under the real URL prefix with disposable members and projects."""
import json,subprocess,tempfile,threading
from pathlib import Path
from unittest.mock import patch
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.exceptions import NotFound
from werkzeug.serving import make_server
import server

def check():
    with tempfile.TemporaryDirectory() as tmp,patch.object(server,"DB",tmp+"/views.db"),patch.dict(server.app.config,TESTING=True):
        owner=server.bootstrap("owner")
        with server.app.test_client() as c:
            def req(op,key=owner,**fields):
                r=c.post("/api",json=dict(op=op,**fields),headers={"Authorization":"Bearer "+key})
                assert r.status_code==200,(op,r.get_json().get("error"))
                return r.get_json()
            def member(name):return req("join",name=name,invite=req("invite")["invite"])["token"]
            a=member("设计组")
            b=member("开发组")
            other=member("观察员")
            req("project_create",room="demo",title="移动端体验优化",goal="让新成员从安装到发出第一条消息更方便。",members=["设计组","开发组"])
            req("project_create",room="docs",title="产品使用手册",goal="整理快速入门说明。")
            for i,(task,skill) in enumerate([("梳理首次登录流程，补充密钥位置说明","product"),("实现移动端导航与项目切换","frontend"),("核对不同分辨率下的交互与布局","qa"),("更新桌面和移动端的接入指南","docs")]):
                req("create",room="demo",title=task,skill=skill,priority=i%3+1,assignee="开发组" if i==1 else "")
            db=server.connect()
            db.execute("INSERT INTO manual_backlog VALUES(1)")
            db.close()
            req("say",room="demo",text="这轮先把手机上的项目切换做好。设计和开发分别同步一下进度吧。")
            req("say",a,room="demo",text="已整理好新版导航，请大家留意以下几处变化。\n1. 手机侧栏从左上角展开。\n2. 项目目标放在标题下方。\n3. 任务与讨论可以单独打开。\n4. 长消息支持折叠和展开。\n5. 账号和项目相关的选项统一移到设置页。")
            req("say",b,room="demo",text="导航已经接好，我会继续检查小屏幕上的任务列表。")
            for page in server.WEB_PAGES:
                for slash in ("","/"):
                    doc=c.get("/"+page+slash)
                    assert doc.status_code==200 and b'<base href="/agent-hub/">' in doc.data
            assert c.get("/not-a-page/").status_code==404
        app=DispatcherMiddleware(NotFound(),{"/agent-hub":server.app})
        srv=make_server("127.0.0.1",0,app)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        Path(".audit/redesign").mkdir(parents=True,exist_ok=True)
        try:
            subprocess.run(["node","test_views.cjs",f"http://127.0.0.1:{srv.server_port}/agent-hub/"],input=json.dumps([owner,other]),check=True,text=True)
            subprocess.run(["node","test_wizard.cjs",f"http://127.0.0.1:{srv.server_port}/agent-hub/"],input=json.dumps([owner]),check=True,text=True)
        finally:srv.shutdown()

if __name__=="__main__":check()
