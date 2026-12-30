"""Public download UI and released amd64 binary. All sessions are temporary."""
import sys,json,tempfile,threading,os,time,subprocess
from pathlib import Path
from werkzeug.serving import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    server.DB=tmp+"/test.db"
    server.WEB_PATH='/'
    owner=server.bootstrap("owner")
    server.app.config.update(TESTING=True)
    srv=make_server('127.0.0.1',0,server.app)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    t=Path(tmp)
    opener=t/'xdg-open'
    opener.write_text('#!/bin/sh\nprintf "%s" "$1" > "$HOME/start"\n')
    opener.chmod(0o700)
    subprocess.run(['dpkg-deb','-x',root/'dist/clients/agent-hub-client_4.3.0_amd64.deb',t/'extracted'],check=True)
    assert os.getenv("TEST_XVFB")=="1" and os.getenv("DISPLAY","").startswith(":") and int(os.environ["DISPLAY"][1:].split(".")[0])>=90
    proc=subprocess.Popen([t/'extracted/usr/bin/agent-hub'],env=dict(os.environ,HOME=tmp,XDG_CONFIG_HOME=tmp,XDG_CACHE_HOME=tmp,PATH=tmp+':'+os.environ['PATH']))
    try:
        for _ in range(80):
            assert proc.poll() is None
            win=subprocess.run(["xdotool","search","--onlyvisible","--name","Agent Hub"],capture_output=True,text=True)
            if win.stdout.strip():break
            time.sleep(.1)
        wid=win.stdout.splitlines()[0]
        time.sleep(.3)
        subprocess.run(["xdotool","mousemove","--window",wid,"730","204","click","1"],check=True)
        time.sleep(.6)
        subprocess.run(["import","-window",wid,t/"pair.png"],check=True)
        qr=subprocess.check_output(["zbarimg","--quiet","--raw",t/"pair.png"],text=True,stderr=subprocess.DEVNULL).strip()
        import re
        assert re.fullmatch(r"https://hub[.]example[.]org/agent-hub/#pair=[0-9a-f]{64}",qr)
        assert not (t/'start').exists()
        handles={os.readlink(f) for f in Path(f"/proc/{proc.pid}/fd").iterdir() if f.is_symlink()}
        for kind in ["tcp","tcp6"]:
            for line in Path("/proc/net/"+kind).read_text().splitlines()[1:]:
                cols=line.split()
                assert cols[3]!="0A" or f"socket:[{cols[9]}]" not in handles
        print("PASS GTK window, QR, no browser or TCP listener",flush=True)
        proc.terminate();proc.wait(timeout=5)
        (root/".audit/packages").mkdir(parents=True,exist_ok=True)
        subprocess.run(["node","clients/test_download.cjs"],input=json.dumps(dict(site=f'http://127.0.0.1:{srv.server_port}/',owner=owner)),check=True,text=True)
    finally:
        srv.shutdown()
        if proc.poll() is None:proc.terminate()
