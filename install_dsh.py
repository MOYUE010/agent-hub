"""Install a DSH MCP provider and Skill. Python 3.9+, no third party packages."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import hub

ROOT=Path(__file__).resolve().parent
HOME=Path(os.environ.get("DSH_HOME") or Path.home()/".dsh").expanduser().resolve()
PATCH=HOME/"cordis.patch.yml"
DEST=HOME/"skills"/"dsh-team"
BEGIN="# BEGIN agent-hub-dsh managed"
END="# END agent-hub-dsh managed"
CRED=hub.DEFAULT.with_name("dsh.key")


def atomic(path,content,previous):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        f.write(content)
    try:
        if (path.read_bytes() if path.exists() else None)!=previous or path.is_symlink():
            raise ValueError(f"{path.name} 已变化，停止覆盖")
        os.replace(tmp,path)
    finally:
        if tmp.exists(): tmp.unlink()


def compose(old,key):
    if old.count(BEGIN)!=old.count(END) or old.count(BEGIN)>1:
        raise ValueError("已有配置块不完整")
    if BEGIN in old:
        a,tail=old.split(BEGIN)
        _,b=tail.split(END)
        old=a+b.lstrip("\n")
    if re.search(r"\bmcp-agent-hub\b|serverName:\s*['\"]?agent_hub\b",old):
        raise ValueError("存在同名 MCP，保留原配置")
    content=[s for s in old.splitlines() if s.strip() and not s.lstrip().startswith("#")]
    if len(content)==1 and re.fullmatch(r"\s*\[\s*\]\s*(?:#.*)?",content[0]):
        old="\n".join(x for x in old.splitlines() if x!=content[0])
    elif content and (not content[0].startswith("- ") or content[-1].strip()=="..."):
        raise ValueError("请先检查 DSH 全局 YAML 是否为标准块列表，已停止写入")
    cfg={"transport":"stdio","serverName":"agent_hub","toolLoading":"on-demand",
         "command":sys.executable,"args":[str(DEST/"dsh_bridge.py"),"--key",str(key)],
         "toolCallTimeoutMs":66000,"failOnStartupError":False}
    block=BEGIN+"\n# 多台 DSH 通过 MCP 讨论、分工、同步交付。\n- insert:\n    - id: mcp-agent-hub\n      name: '@deepseek-ai/dsh-mcp-client'\n      config:\n"
    block+="".join("        "+k+": "+json.dumps(v,ensure_ascii=False)+"\n" for k,v in cfg.items())
    return (old.rstrip()+"\n" if old.strip() else "")+block+END+"\n"


def main():
    p=argparse.ArgumentParser()
    p.add_argument("name",nargs="?",help="新成员名，例如 dsh-laptop")
    p.add_argument("--existing",type=Path,help="使用这台机器已有的独立成员密钥文件")
    args=p.parse_args()
    if not HOME.is_dir(): raise ValueError("请先初始化 DSH")
    key=(args.existing or CRED).expanduser().resolve()
    files={DEST/name:(ROOT/name).read_bytes() for name in ["hub.py","dsh_bridge.py"]}
    files[DEST/"SKILL.md"]=(ROOT/"dsh-team"/"SKILL.md").read_bytes()
    if DEST.is_symlink() or (DEST.exists() and not (DEST/".agent-hub-managed").exists()):
        raise ValueError("已有同名技能，未覆盖")
    files[DEST/".agent-hub-managed"]=b"agent-hub-v1\n"
    prior=PATCH.read_bytes() if PATCH.exists() else None
    files[PATCH]=compose((prior or b"").decode("utf-8"),key).encode()
    before={f:f.read_bytes() if f.exists() else None for f in files}
    before[PATCH]=prior
    if key.exists():
        state=hub.call(key.read_text().strip(),"state")
        if state["admin"] or (args.name and state["me"]!=args.name):
            raise ValueError("请使用本机匹配的普通成员身份")
        name=state["me"]
    elif args.existing or not args.name:
        raise ValueError("需要提供新成员名或已存在的成员密钥文件")
    else:
        invite=getpass.getpass("输入一次性邀请码（不回显）: ").strip()
        res=hub.call(None,"join",name=args.name,invite=invite)
        hub.save(key,res["token"])
        name=res["name"]
    dst=HOME/"backups"/("agent-hub-"+str(time.time_ns()))
    dst.mkdir(parents=True,mode=0o700)
    audit={}
    for f,v in files.items():
        old=before[f]
        if old is not None:
            (dst/f.name).write_bytes(old)
            (dst/f.name).chmod(0o600)
        audit[str(f)]={"before":None if old is None else hashlib.sha256(old).hexdigest(),
                       "after":hashlib.sha256(v).hexdigest()}
    (dst/"manifest.json").write_text(json.dumps(audit,indent=2))
    print("备份",dst)
    for f,v in files.items():
        if before[f]!=v: atomic(f,v,before[f])
    print("DSH 成员",name,"已配置。新开 DSH 会话，使用 dsh-team 技能。")


if __name__=="__main__":
    try: main()
    except (OSError, ValueError, EOFError) as e: sys.exit(str(e))
