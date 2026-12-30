"""Local explicit Git actions for a private Agent Hub project. Uses the existing clone."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import hub


def git(*args):
    return subprocess.run(["git",*args],check=True,stdout=subprocess.PIPE,text=True,timeout=150).stdout.strip()


def execute(a):
    key=a.key.expanduser().read_text().strip()
    def api(op,**fields):return hub.call(key,op,a.room,**fields)
    state=api("state")
    if state["project"]["shared"] or state["project"]["status"]!="active":raise ValueError("仅支持进行中的私有项目")
    cfg=state["coordination"]
    if cfg["paused"]:raise ValueError("项目已暂停")
    if not cfg["repo"] or git("remote","get-url","origin")!=cfg["repo"] or git("remote","get-url","--push","origin")!=cfg["repo"]:
        raise ValueError("请核对本地 origin 的拉取、推送地址和项目绑定的仓库")
    if git("status","--porcelain"):raise ValueError("请先处理本机未提交的修改")
    head=git("rev-parse","HEAD")
    base=cfg["base"]
    current=git("branch","--show-current")
    if a.action in ("start","submit"):
        t=api("get",id=a.id)
        f=state["focus"]
        if (t["status"]!="busy" or t["owner"]!=state["me"] or t["device"] or t["manual_only"] or
            f.get("waiting") or not f.get("locked") or f["mode"] not in ("project","task") or f.get("room")!=a.room or f.get("id") not in (None,a.id)):
            raise ValueError("需要本人已领取且在授权范围内的交互任务")
        branch=f"hub/{a.room}/{t['id']}-{state['key_id'][:8]}"
        if a.action=="start":
            if current!=base:raise ValueError("请在已同步的主分支开始")
            git("switch","-c",branch)
            print("新分支",branch)
            return
        if current!=branch or not git("log","-1","--format=%H",base+"..HEAD"):raise ValueError("请先在本任务独立分支进行提交")
        if a.push:git("push","origin","HEAD:refs/heads/"+branch)
        result=api("revision",id=a.id,branch=branch,revision=head,text=a.note)
        print("已登记版本",result["id"],head)
        return
    if not state["project"]["manage"] or current!=base:raise ValueError("请由负责人在主分支操作")
    if a.action=="merge":
        change=next((v for v in api("briefing")["changes"] if v["id"]==a.id and v["status"]=="approve"),None)
        if not change or api("get",id=change["task"])["status"]!="done":raise ValueError("需先验收任务并批准此版本")
        git("fetch","--no-tags","origin","refs/heads/"+change["branch"])
        sha=git("rev-parse","FETCH_HEAD")
        if sha!=change["revision"]:raise ValueError("远端分支已变化，需重新审核")
        git("merge","--no-ff","--no-edit",sha)
    else:
        if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}",a.sha or ""):raise ValueError("请传完整的合并提交编号 --sha")
        if a.sha not in git("log","--first-parent","--merges","--format=%H").splitlines():raise ValueError("只能回退当前主线已有的合并提交")
        git("revert","--no-edit","-m","1",a.sha)
    print("已在本地生成新提交，请测试通过后自行推送",git("rev-parse","HEAD"))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key",type=Path,required=True)
    parser.add_argument("--room",required=True)
    parser.add_argument("action",choices=("start","submit","merge","revert"))
    parser.add_argument("--id",type=int,help="start/submit 使用任务号，merge 使用审批版本号")
    parser.add_argument("--push",action="store_true",help="submit 时把当前任务分支推送到已核对的 origin")
    parser.add_argument("--sha")
    parser.add_argument("--note",default="")
    a=parser.parse_args()
    if a.action!="revert" and not a.id:parser.error("缺少 --id")
    try:execute(a)
    except (ValueError,OSError,subprocess.SubprocessError) as e:sys.exit(str(e))
