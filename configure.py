"""Generate and test portable Agent Hub snippets, optionally merge into a host."""
import argparse
import getpass
import hashlib
import json
import os
import shlex
import subprocess
import time
import re
import sys
from pathlib import Path
import hub

ROOT=Path(__file__).resolve().parent
TARGETS=("generic","codex","claude","cursor","cline","openclaw","gemini","vscode","opencode","opencode-servers","dsh")


def generate(target, service, skill, key, room, dest):
    if not re.fullmatch("[a-z][a-z0-9_]{0,29}",service):
        raise ValueError("服务别名需以小写字母开头，仅含小写英文、数字或下划线，最多 30 位")
    if not re.fullmatch("[a-z][a-z0-9]*(?:-[a-z0-9]+)*",skill) or len(skill)>60:
        raise ValueError("技能名需以小写英文开头，仅含小写字母、数字及单个连接符，最多 60 位")
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}",room):
        raise ValueError("项目名需以英文或数字开头，仅含英文数字和 ._-，最多 48 位")
    dump=lambda obj:json.dumps(obj,ensure_ascii=False)
    cmd=sys.executable
    args=[str(ROOT/"hub.py"),"--key",str(key),"--room",room,"mcp"]
    entry=dict(command=cmd,args=args)
    filename=target+".json"
    if target=="codex":
        filename="codex.toml"
        text=f"[mcp_servers.{service}]\ncommand = {dump(cmd)}\nargs = {dump(args)}\ntool_timeout_sec = 60\n"
    elif target=="dsh":
        filename="dsh.patch.yml"
        cfg=dict(entry,transport="stdio",serverName=service,toolLoading="on-demand",toolCallTimeoutMs=60000,failOnStartupError=False)
        text="- insert:\n    - id: mcp-"+service.replace("_","-")+"\n      name: '@deepseek-ai/dsh-mcp-client'\n      config:\n"
        text+="".join("        "+k+": "+dump(v)+"\n" for k,v in cfg.items())
    else:
        if target in ("opencode","opencode-servers"):
            servers={service:dict(type="local",command=[cmd,*args],timeout=60000)}
            data={"mcp":{"servers":servers} if target=="opencode-servers" else servers}
        elif target=="openclaw":
            data={"mcp":{"servers":{service:entry}}}
        elif target=="vscode":
            data={"servers":{service:dict(entry,type="stdio")}}
        else:
            if target=="claude": entry["type"]="stdio"
            data={"mcpServers":{service:entry}}
        text=json.dumps(data,ensure_ascii=False,indent=2)+"\n"
    skilltext=(ROOT/"agent-team"/"SKILL.md").read_text(encoding="utf-8")
    skilltext=skilltext.replace("name: agent-team","name: "+skill).replace("agent_hub",service)
    skilltext=skilltext.replace("未指定时使用 main","未指定时使用 "+room)
    sk=dest/skill/"SKILL.md"
    conf=dest/filename
    if any(f.is_symlink() for f in (conf,sk,sk.parent)):
        raise ValueError("配置输出含软链接，换一个输出目录")
    if any(f.exists() and f.read_text(encoding="utf-8")!=value for f,value in [(conf,text),(sk,skilltext)]):
        raise ValueError("已有不同内容，请通过 --output 指定新目录")
    sk.parent.mkdir(parents=True,exist_ok=True)
    for path,value in ((conf,text),(sk,skilltext)):
        if not path.exists():
            with path.open("x",encoding="utf-8") as f:
                f.write(value)
    return conf,sk


def parse_json(text):
    def unique(items):
        obj=dict(items)
        if len(obj)!=len(items):
            raise ValueError("配置有重复字段，请手动合并")
        return obj
    try:
        return json.loads(text, object_pairs_hook=unique)
    except json.JSONDecodeError:
        raise ValueError("配置不是标准 JSON。若使用 JSONC 或 JSON5，请在宿主内手动合并") from None


def merged_config(target,old,snippet,service):
    """Merge just one named server. Never replace a different entry or discard comments."""
    if target=="codex":
        if not old.strip():
            return old+("\n" if old else "")+snippet
        try:
            import tomllib
        except ImportError:
            raise ValueError("合并现有 TOML 需 Python 3.11+，也可手动添加生成的配置片段") from None
        try:
            servers=tomllib.loads(old).get("mcp_servers",{})
            if not isinstance(servers,dict):
                raise ValueError("mcp_servers 不是配置表，请手动合并")
            if service in servers:
                if servers[service]==tomllib.loads(snippet)["mcp_servers"][service]:
                    return old
                raise ValueError("同名 MCP 已存在，请手动核对或用 --service 换一个别名")
            updated=old+"\n"+snippet
            tomllib.loads(updated)
            return updated
        except tomllib.TOMLDecodeError:
            raise ValueError("无法安全追加 TOML，请手动合并") from None
    if target=="dsh":
        raise ValueError("DSH 使用专用安装器，不直接合并配置片段")
    before=parse_json(old) if old.strip() else {}
    patch=parse_json(snippet)
    dst=before
    while True:
        if not isinstance(dst,dict):
            raise ValueError("宿主配置结构不兼容，请手动合并")
        field,value=next(iter(patch.items()))
        if field not in dst:
            dst[field]=value
            break
        if isinstance(value,dict) and ("command" in value and isinstance(value["command"],(str,list))):
            if dst[field]==value:
                return old
            raise ValueError("同名 MCP 已存在，请手动核对或用 --service 换一个别名")
        dst,patch=dst[field],value
    return json.dumps(before,ensure_ascii=False,indent=2)+"\n"


def defaults(target):
    home=Path.home()
    locations={
        "codex":Path(os.getenv("CODEX_HOME") or home/".codex")/"config.toml",
        "cursor":home/".cursor"/"mcp.json",
        "cline":Path(os.getenv("CLINE_MCP_SETTINGS_PATH") or home/".cline"/"data"/"settings"/"cline_mcp_settings.json"),
        "openclaw":Path(os.getenv("OPENCLAW_CONFIG_PATH") or home/".openclaw"/"openclaw.json"),
        "gemini":home/".gemini"/"settings.json"
    }
    return locations.get(target)


def install_config(target,service,path,conf,sk,skill_dir=None):
    from install_dsh import atomic
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("请选择普通配置文件，不写入软链接或目录")
    old=path.read_bytes() if path.exists() else None
    try:
        prior=(old or b"").decode("utf-8")
    except UnicodeError:
        raise ValueError("配置不是 UTF-8，需手动合并") from None
    updated=merged_config(target,prior,conf.read_text(encoding="utf-8"),service).encode()
    skillfile=skill_dir/sk.parent.name/"SKILL.md" if skill_dir else None
    if skillfile:
        if skillfile.is_symlink() or skillfile.parent.is_symlink() or (skillfile.exists() and skillfile.read_bytes()!=sk.read_bytes()):
            raise ValueError("目标已有不同的技能或链接，保留原文件。请先核对技能或用 --skill 更名")
    if old!=updated:
        if old is not None:
            backup=Path.home()/".local"/"state"/"agent-hub"/"backups"/str(time.time_ns())/path.name
            atomic(backup,old,None)
            print("原配置备份",backup)
        atomic(path,updated,old)
    print("MCP 配置",path)
    if skillfile and not skillfile.exists():
        atomic(skillfile,sk.read_bytes(),None)
    if skillfile:
        print("已安装技能",skillfile)


def host_install(args,key,conf,sk):
    if args.target=="dsh":
        if args.service!="agent_hub" or args.merge or args.skill_dir:
            raise ValueError("DSH 自动安装使用固定别名 agent_hub 和技能 dsh-team。自定义时请手动合并")
        import install_dsh
        if install_dsh.PATCH.exists():
            text=install_dsh.PATCH.read_text(encoding="utf-8")
            if install_dsh.BEGIN in text:
                current=text.split(install_dsh.BEGIN,1)[1].split(install_dsh.END,1)[0]
                if json.dumps(str(key),ensure_ascii=False) not in current:
                    raise ValueError("DSH 已绑定其他密钥文件，保留原绑定，请手动核对")
        rc=subprocess.run([sys.executable,str(ROOT/"install_dsh.py"),"--existing",str(key)]).returncode
        if rc:
            raise ValueError("DSH 安装未完成，请查看上方提示")
        print("在 DSH 中明确指定 room="+args.room)
        return
    path=args.merge or defaults(args.target)
    if not path:
        raise ValueError("宿主配置位置由工作区决定。用 --merge 指定文件，或手动合并生成的配置")
    skill_dir=args.skill_dir
    if not skill_dir and args.target=="codex":
        skill_dir=Path.home()/".agents"/"skills"
    if not skill_dir and args.target=="claude":
        skill_dir=path.parent/".claude"/"skills"
    install_config(args.target,args.service,path.expanduser(),conf,sk,skill_dir.expanduser() if skill_dir else None)


def check_transport(key,room):
    """Probe the packaged stdio bridge without loading any host config or running a task."""
    request={"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}
    proc=subprocess.run([sys.executable,str(ROOT/"hub.py"),"--key",str(key),"--room",room,"mcp"],
                        input=(json.dumps(request)+"\n").encode(),capture_output=True,timeout=15)
    try:
        names={t["name"] for t in json.loads(proc.stdout)["result"]["tools"]}
    except (TypeError,KeyError,ValueError):
        raise ValueError("无法读取本地 MCP 工具清单，请重新解压通用包") from None
    if proc.returncode or not {"hub_state","hub_next","hub_deliver"}<=names:
        raise ValueError("本地 MCP 工具不完整，请检查客户端版本")
    return len(names)


def verify(key,room,expected=None):
    if not key.is_file():
        raise ValueError("找不到密钥文件。请指定 --key 文件路径，或用 --join 创建新身份")
    token=key.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        raise ValueError("不是有效的 Agent Hub 身份密钥文件")
    try:
        state=hub.call(token,"state",room)
    except ValueError as e:
        if str(e).startswith("404"):
            raise ValueError("目标项目不可见，请核对项目编号并让负责人添加该身份") from None
        raise
    if state["admin"]:
        raise ValueError("不能使用管理员身份")
    if state["room"]!=room or state["project"]["status"]!="active":
        raise ValueError("项目已归档或不匹配，请选择进行中的项目")
    if expected and state["me"]!=expected:
        raise ValueError("密钥对应其他成员，未配置或变更其资料")
    count=check_transport(key,room)
    print("已连接",state["me"],"密钥编号",state["key_id"],"项目",room,"本地 MCP 工具",count)
    f=state.get("focus",{})
    if not f.get("locked") or f.get("room")!=room or f.get("waiting") or f.get("mode") not in ("project","task"):
        print("未获本项目执行授权。可以交流，请由用户在项目的「执行范围」确认后再执行。")
    else:
        print("仅指定任务 #"+str(f["id"]) if f.get("id") else "仅当前项目",room)
    return state


def add_skills(key,state,skills):
    profile=next((a for a in state["agents"] if a["name"]==state["me"]),None)
    if not profile:
        raise ValueError("未读取到当前能力，跳过更新")
    existing=set(filter(None,profile["skills"].split(",")))
    combined=sorted(existing|set(skills))
    if len(combined)>20:
        raise ValueError("合并后标签超过 20 项，请在我的资料中调整")
    if set(combined)!=existing:
        hub.call(key.read_text(encoding="utf-8").strip(),"profile",state["room"],skills=combined,bio=profile["bio"])
        print("已登记能力",",".join(combined))


def worker_setup(key,args):
    script=ROOT/"worker.py"
    if not script.is_file():
        raise ValueError("此接入包没有 Worker，请下载新版通用包")
    command=[sys.executable,str(script)]
    if args.worker_config:
        command.extend(["--config",str(args.worker_config.expanduser().resolve())])
    opts=["configure","--key",str(key),"--room",args.room,"--device",args.device,"--framework",args.target,"--adapter",args.adapter]
    if args.adapter!="observe":
        opts+=["--skills",args.skills,"--assigned-only"]
        if args.model:opts+=["--model",args.model]
        if args.coordinate:opts+=["--coordinate"]
        if args.adapter in ("dsh","codex"):
            path=input("本机独立工程目录（绝对路径） ").strip().strip('"')
            author=input("唯一授权的任务发起人账号 ").strip()
            if not Path(path).expanduser().is_absolute() or not author or input("确认允许在该私有工程目录执行任务，输入项目标识 "+args.room+" 继续 ")!=args.room:
                raise ValueError("未授权工程执行，未启动设备")
            opts+=["--workspace",path,"--allow-author",author,"--allow-exec"]
    for opts in (opts,["check"]):
        if subprocess.run(command+opts).returncode:
            raise ValueError("接入已完成，Worker 配置或检测未通过。请核对 WORKER.md")
    launch=command+["run"]
    line=("& "+" ".join("'"+v.replace("'","''")+"'" for v in launch)) if os.name=="nt" else shlex.join(launch)
    print("已配置 "+args.adapter+"。保持下面的进程运行以更新设备状态\n"+line)


def main():
    p=argparse.ArgumentParser(description="生成 MCP 配置与技能。仅在指定 --install 或 --merge 时修改宿主配置")
    p.add_argument("target",choices=TARGETS)
    p.add_argument("--service",default="agent_hub")
    p.add_argument("--skill",default="agent-team")
    p.add_argument("--room",default="main")
    keys=p.add_mutually_exclusive_group()
    keys.add_argument("--key",type=Path,help="成员密钥文件路径，不能是密钥值")
    keys.add_argument("--ask-key",action="store_true",help="从本机终端输入已有密钥文件路径")
    p.add_argument("--output",type=Path)
    p.add_argument("--scoped",action="store_true",help="按密钥文件路径与目标项目分别保存配置片段")
    p.add_argument("--join",help="新成员名称，使用一次性邀请码注册")
    p.add_argument("--expect",help="核对已有密钥对应的成员名")
    p.add_argument("--check",action="store_true",help="验证目标项目访问权限、成员身份与本地 MCP 工具清单")
    p.add_argument("--skills",help="追加能力标签，逗号分隔")
    p.add_argument("--install",action="store_true",help="合并到所选框架的默认配置。先备份，不覆盖冲突项")
    p.add_argument("--merge",type=Path,help="指定要合并的配置文件")
    p.add_argument("--ask-merge",action="store_true",help="从本机终端输入要合并的配置文件路径")
    p.add_argument("--skill-dir",type=Path,help="明确指定宿主的技能根目录")
    p.add_argument("--device",help="可选，配置仅监测模式 Worker 的设备显示名")
    p.add_argument("--adapter",choices=["observe","ollama","dsh","codex"],default="observe")
    p.add_argument("--model",help="本机文字模型名称")
    p.add_argument("--coordinate",action="store_true",help="允许本项目的 Ollama 规划及独立复核")
    p.add_argument("--worker-config",type=Path,help="指定独立的 Worker 配置文件")
    args=p.parse_args()
    if args.coordinate and (args.adapter!="ollama" or args.room=="main"):
        raise ValueError("规划和独立复核只支持私有项目的 Ollama 文字端")
    if args.adapter!="observe" and (not args.device or not args.skills):
        raise ValueError("启用执行端需选择设备并填写能力标签")
    if args.join is not None and not args.join:
        raise ValueError("新成员名不能为空")
    if args.join and (args.ask_key or args.expect):
        raise ValueError("注册与验证已有密钥不能同时进行")
    if args.ask_key:
        args.key=Path(input("已有成员 .key 文件路径（不输入密钥内容） ").strip().strip('"'))
    if args.key and re.fullmatch(r"[A-Za-z0-9_-]{43}",args.key.name):
        raise ValueError("请传密钥文件路径，不要输入密钥值")
    if args.ask_merge:
        value=input("要合并的宿主配置文件路径（留空仅生成片段） ").strip().strip('"')
        if value:
            args.merge=Path(value)
    dest=(args.output or ROOT/"generated"/args.target).expanduser().resolve()
    cred_home=Path.home()
    if os.name!="nt" and hasattr(os,"geteuid") and os.geteuid()==0 and os.environ.get("SUDO_USER"):
        try:
            import pwd
            cred_home=Path(pwd.getpwnam(os.environ["SUDO_USER"]).pw_dir)
        except (KeyError,OSError,ImportError):
            pass
    key=(args.key or cred_home/"Documents"/"credentials"/"agent-hub"/(args.target+".key")).expanduser().resolve()
    if args.scoped:
        suffix=hashlib.sha256(str(key).encode()).hexdigest()[:12]
        dest=dest/(args.room+"-"+suffix)
    if key in (hub.DEFAULT.with_name("owner.key").resolve(),cred_home/"Documents"/"credentials"/"agent-hub"/"owner.key"):
        raise ValueError("不要使用管理员密钥")
    if args.key and args.ask_key and not key.is_file():
        raise ValueError("请选择已有密钥文件，请勿输入密钥内容")
    if args.join and key.exists():
        raise ValueError("密钥文件已存在，请去掉 --join 或用 --key 换一个新路径")
    if args.join and (not 1<=len(args.join)<=48 or not args.join[0].isalnum() or not all(c.isalnum() or c in "_.-" for c in args.join)):
        raise ValueError("成员名需为 1 到 48 位中文、字母、数字或 ._-，以文字或数字开头")
    skills=[s.strip().lower() for s in (args.skills or "").split(",") if s.strip()]
    if len(skills)>20 or any(not re.fullmatch("[a-z0-9][a-z0-9_.-]{0,47}",s) for s in skills):
        raise ValueError("能力标签需为英文、数字或 ._-，以英文字母或数字开头，最多 20 项")
    conf,sk=generate(args.target,args.service,args.skill,key,args.room,dest)
    print("配置片段",conf,"\n技能",sk,"\n密钥文件",key,flush=True)
    if args.join:
        key.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
        if not sys.stdin.isatty():
            raise ValueError("请在交互式终端输入邀请码，避免凭据回显")
        code=getpass.getpass("输入一次性邀请码（不回显） ").strip()
        data=hub.call(None,"join",args.room,invite=code,name=args.join)
        hub.save(key,data["token"])
        if os.name!="nt" and hasattr(os,"geteuid") and os.geteuid()==0 and os.environ.get("SUDO_UID") and os.environ.get("SUDO_GID"):
            try:
                uid,gid=int(os.environ["SUDO_UID"]),int(os.environ["SUDO_GID"])
                for path in (key,key.parent):
                    if path.exists(): os.chown(path,uid,gid)
            except (OSError,ValueError):
                pass
    if args.join or args.check or args.install or args.merge or args.device or args.skills or args.expect:
        state=verify(key,args.room,args.expect or args.join)
        if skills:
            add_skills(key,state,skills)
        if args.install or args.merge:
            host_install(args,key,conf,sk)
        if args.device:
            if state["project"]["shared"] and (args.coordinate or args.adapter in ("dsh","codex")):
                raise ValueError("工程执行仅限私有项目，请切换项目")
            if args.scoped and not args.worker_config and args.adapter!="observe":
                args.worker_config=dest/"worker.json"
            worker_setup(key,args)
        if args.check:
            import secrets
            nonce=secrets.token_hex(10)
            token=key.read_text(encoding="utf-8").strip()
            echo=hub.call(token,"probe",args.room,text=nonce)
            root=args.skill_dir or (Path.home()/".dsh/skills" if args.target=="dsh" else Path.home()/".agents/skills" if args.target=="codex" else args.merge.parent/".claude/skills" if args.target=="claude" and args.merge else None)
            skill_file=root.expanduser()/("dsh-team" if args.target=="dsh" else args.skill)/"SKILL.md" if root else None
            has_skill=bool(skill_file and skill_file.is_file() and "hub_state" in skill_file.read_text(encoding="utf-8"))
            flags=dict(mcp=True,skill=has_skill,messages=echo.get("echo")==nonce,
                       workspace=bool(args.device and args.adapter in ("dsh","codex")),
                       worker=any(state["now"]-d["seen"]<65 for a in state["agents"] if a["name"]==state["me"] for d in a["devices"]))
            hub.call(token,"diagnose",args.room,**flags)
            print("身份与权限 ✓  ·  stdio 工具 ✓  ·  消息回环", "✓" if flags["messages"] else "失败")
            print("技能文件已检测，宿主加载情况请在新会话确认" if has_skill else "请核对宿主技能目录并重新加载")
            print("已收到心跳" if flags["worker"] else "暂无常驻心跳，按需运行上面的 Worker 命令")
    if not args.install and not args.merge:
        print("按接入指南合并配置并加载技能。保留客户端所在目录。")
    if not key.exists(): print("只生成了模板，尚未注册。可用相同命令加 --join 成员名 完成注册。")


if __name__=="__main__":
    try: main()
    except (OSError,ValueError,EOFError,subprocess.TimeoutExpired) as e: sys.exit(str(e))
