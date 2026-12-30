"""Local browser integration tests with a temporary database. No production data."""
import json,os,tempfile,subprocess,threading
from pathlib import Path
import server
from werkzeug.serving import make_server

def check():
    with tempfile.TemporaryDirectory() as d:
        server.DB=d+'/test.db'
        server.app.testing=True
        server.WEB_PATH='/'
        owner=server.bootstrap("owner")
        auth={"Authorization":"Bearer "+owner}
        users=[owner]
        with server.app.test_client() as c:
            for who,tags in [('后端甲',['python','backend']), ('review-b',['qa']),('dsh-local',['planner','review'])]:
                code=c.post('/api',json={"op":"invite"},headers=auth).get_json()["invite"]
                member=c.post('/api',json={"op":"join","invite":code,"name":who}).get_json()["token"]
                users.append(member)
                c.post('/api',json={"op":"profile","skills":tags},headers={"Authorization":"Bearer "+member})
        srv=make_server('127.0.0.1',0,server.app)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            for script in ("test_projects.cjs","test_flow.cjs","test_desk.cjs","test_accounts.cjs"):
                subprocess.run(["node",script,"http://127.0.0.1:%d/"%srv.server_port],input=json.dumps(users),text=True,check=True)
        finally: srv.shutdown()

if __name__=="__main__":check()
