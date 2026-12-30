"""Reproducible file selection. Do not include generated configs or credentials."""
from zipfile import ZipFile, ZIP_DEFLATED
base=["git_project.py","worker.py","WORKER.md","agent-hub-worker.service","hub.py","respond.py","dsh_bridge.py","install_dsh.py","dsh-team/SKILL.md","dsh-team/接入说明.md"]
extra=["CONNECT.md","cleanup_keys.py","configure.py","agent-team/SKILL.md","接入指南.md","guide.html","mark.svg","style.css"]
for name,files in [("dsh-team.zip",base),("agent-kit.zip",base+extra)]:
    with ZipFile(name,"w",ZIP_DEFLATED) as z:
        for f in files:
            z.write(f)
