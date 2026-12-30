"""Project-local collaboration policy. All transitions use the caller's write transaction."""
import json
import re
import secrets

from flask import g
import workflow as wf
import operations as ops
from workflow import one
from server import Error, command, digest, event, member_name, number, occupied, rows, sql, string

SCHEMA="""
CREATE TABLE IF NOT EXISTS runs(
 room TEXT PRIMARY KEY, mode TEXT NOT NULL, lead TEXT, minutes INTEGER, max_tasks INTEGER,
 max_calls INTEGER, used INTEGER DEFAULT 0, phase TEXT DEFAULT 'armed', until INTEGER DEFAULT 0,
 ticket TEXT, device TEXT, issued INTEGER, item INTEGER, note TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS paired_names(digest TEXT PRIMARY KEY,name TEXT);
CREATE TABLE IF NOT EXISTS pairings(
 challenge TEXT PRIMARY KEY, room TEXT, name TEXT, expires INTEGER, version INTEGER, issuer TEXT);
"""

def current():
    return one("SELECT * FROM runs WHERE room=?",g.room)

def view():
    r=current()
    if not r:return None
    info={k:r[k] for k in ("mode","minutes","max_tasks","max_calls","used","phase","until","note")}
    lead=one("SELECT name FROM agents WHERE digest=?",r["lead"])
    info["lead"]=lead[0] if lead else None
    return info

def create(p,agent):
    ops.web(agent)
    mode=p.get("collaboration")
    if mode not in ("manual","semi","auto"):raise Error("未知协作方式")
    lead=None
    minutes=tasks=calls=0
    if mode=="auto":
        if not (wf.operator(agent) and p.get("auto_consent") is True and
                p.get("execution_mode")=="project" and not g.project["shared"] and
                ops.config()["mode"]=="smart"):
            raise Error("全自动限明确授权的私有项目，需选择仅当前项目和智能匹配")
        targets=p.get("execution_targets",{})
        if len(targets)<2 or p.get("leader") not in targets:raise Error("请指定主控并至少选择两名智能体，交付须独立复核")
        lead=ops.allowed_person(p["leader"])
        minutes=number(p.get("minutes"),1,1440)
        tasks=number(p.get("max_tasks"),1,20)
        calls=number(p.get("max_calls"),1+2*tasks,200)
        sql("INSERT OR REPLACE INTO policies VALUES(?,1,0,2)",g.room)
    elif mode=="manual" and ops.config()["mode"]!="manual":
        raise Error("手动模式需使用手动指派")
    sql("INSERT INTO runs(room,mode,lead,minutes,max_tasks,max_calls,phase) VALUES(?,?,?,?,?,?,?)",
        g.room,mode,lead,minutes,tasks,calls,"armed" if mode=="auto" else "idle")

def capable(d):
    return d.get("coordinator") and d["tools"]==["text"] and wf.runnable(d)

def team():
    lead=view()["lead"]
    result={}
    for name,devices in wf.candidates(True).items():
        eligible=[d for d in devices if capable(d) and not d.get("only_task") and
                  (not d["authors"] or lead in d["authors"])]
        if eligible:result[name]=eligible
    return result

def start(p,agent):
    ops.web(agent)
    wf.manager()
    if not wf.operator(agent) or p.get("confirm") is not True:raise Error("请明确确认启动",403)
    r=current()
    if not r or r["mode"]!="auto" or r["phase"]!="armed":raise Error("项目未准备启动",409)
    if (g.project["shared"] or ops.config()["paused"] or
        one("SELECT 1 FROM tasks WHERE room=?",g.room)):
        raise Error("只允许启动未暂停的空白私有项目",409)
    devices=team()
    leader=view()["lead"]
    if (not any(set(d["skills"]) & {"planner","planning"} for d in devices.get(leader,[])) or
        len([n for n,ds in devices.items() if any("review" in d["skills"] for d in ds)])<2):
        raise Error("主控需有 planner，至少两个身份需有 review。请在本项目启动已授权的文字执行端",409)
    sql("UPDATE runs SET phase='plan',until=? WHERE room=?",g.now+r["minutes"]*60,g.room)
    sql("UPDATE policies SET auto=1,review=1 WHERE room=?",g.room)
    event("policy","启动全自动文字协作 · 主控 "+leader)
    return view()

def stop(phase,note):
    sql("UPDATE runs SET phase=?,ticket=NULL,note=? WHERE room=?",phase,note,g.room)
    sql("UPDATE policies SET auto=0 WHERE room=?",g.room)
    sql("UPDATE coordination SET paused=1 WHERE room=?",g.room)
    for t in rows("SELECT id FROM tasks WHERE room=? AND status='busy' AND id NOT IN (SELECT task FROM manual_backlog)",g.room):
        wf.pause_task(t["id"],g.room,note)
    event("policy",note)

def check():
    r=current()
    if not r or r["mode"]!="auto" or r["phase"] not in ("plan","work"):return
    if not wf.within(wf.focus(r["lead"])):
        stop("stopped","主控授权已变更，已停止全自动协作")
    elif r["phase"]=="work" and not one("SELECT 1 FROM tasks WHERE room=? AND status!='done'",g.room):
        stop("finished","全部通过独立复核，已休眠。总结见工程成果。")
    elif r["until"]<=g.now:
        stop("stopped","已达到项目时限，停止自动执行")
    elif r["ticket"] and r["issued"]+300<=g.now:
        stop("stopped","规划或复核超时，请人工接管")
    elif r["used"]>=r["max_calls"] and not r["ticket"] and not one(
            "SELECT 1 FROM tasks WHERE room=? AND status='busy'",g.room):
        stop("stopped","已用完模型调用额度，停止自动执行")

def guard(p,agent):
    r=current()
    if not r or getattr(g,"authorized_run",False):return
    op=p["op"]
    if r["mode"]!="auto":
        if op in ("plan","create","assign","dispatch","policy","coordination","project_pause") and not wf.operator(agent):
            raise Error("本项目需由用户确认发布和分工",403)
        if r["mode"]=="manual" and (op=="draft" or (op=="coordination" and p.get("mode")!="manual")):
            raise Error("手动模式由用户创建和指派任务",409)
        return
    if op=="project_pause":
        if r["phase"] in ("finished","stopped"):raise Error("自动流程已结束，可转为半自动",409)
        if not wf.operator(agent):raise Error("请由负责人操作",403)
        if p.get("action")=="pause":sql("UPDATE runs SET ticket=NULL WHERE room=?",g.room)
    if op in {"plan","create","assign","dispatch","next","claim","takeover","accept","review","handoff",
              "policy","coordination","draft","synthesize","stale","cancel","decline","project_update"}:
        raise Error("自动流程中不能改变任务或分工，请先转为半自动",409)

def takeover(agent):
    ops.web(agent)
    wf.manager()
    r=current()
    if not wf.operator(agent) or not r or r["mode"]!="auto":raise Error("无可接管的流程",409)
    if not ops.config()["paused"]:ops.project_pause({"action":"pause"},agent)
    sql("UPDATE runs SET mode='semi',phase='idle',ticket=NULL,lead=NULL,note='' WHERE room=?",g.room)
    sql("UPDATE policies SET auto=0 WHERE room=?",g.room)
    event("policy","已切换至半自动，核对任务后再恢复")
    return view()

def reserve():
    if not sql("UPDATE runs SET used=used+1 WHERE room=? AND used<max_calls AND until>?",g.room,g.now).rowcount:
        raise Error("项目额度已用完",409)

def before_pull(d,agent):
    r=current()
    if not r or r["mode"]!="auto":return
    wait=dict(id=None,message="等待本项目的授权、额度或独立复核")
    if r["phase"] not in ("plan","work") or r["used"]>=r["max_calls"] or not capable(d):return wait
    devices=team()
    if not any(x["device"]==d["device"] for x in devices.get(g.name,[])):return wait
    if d["jobs"] or r["ticket"] and r["device"]==d["device"]:return wait
    payload=dict(goal=g.project["goal"],description=g.project["description"][:1600])
    tid=0
    if r["phase"]=="plan":
        if r["ticket"] or r["lead"]!=agent["digest"] or not set(d["skills"]) & {"planner","planning"}:return wait
        payload.update(skills=sorted({s for ds in devices.values() for x in ds for s in x["skills"]}),
                       max_tasks=r["max_tasks"])
    else:
        t=one("""SELECT id,title,detail,result FROM tasks WHERE room=? AND status='review' AND owner!=?
                 AND id NOT IN (SELECT task FROM manual_backlog) ORDER BY id LIMIT 1""",g.room,g.name)
        if r["ticket"] or not t or "review" not in d["skills"]:return None
        tid=t["id"]
        payload.update(task=dict(t))
    ticket=secrets.token_urlsafe(24)
    reserve()
    sql("UPDATE runs SET ticket=?,device=?,issued=?,item=? WHERE room=?",digest(ticket),d["device"],g.now,tid,g.room)
    return dict(id=None,mission="review" if tid else "plan",ticket=ticket,payload=payload)

def finish(p,agent):
    r=current()
    if (not r or not r["ticket"] or r["ticket"]!=digest(string(p.get("ticket"),80,True)) or
            r["device"]!=p.get("device") or "context" in agent.keys() or ops.config()["paused"]):
        raise Error("自动操作已失效",409)
    wf.check_scope(agent)
    devices=team()
    d=next((x for x in devices.get(g.name,[]) if x["device"]==r["device"]),None)
    if not d:raise Error("执行端授权已变化",409)
    sql("UPDATE runs SET ticket=NULL WHERE room=?",g.room)
    ops.usage(agent,d["model"],p.get("counts",{}))
    sql("SAVEPOINT answer")
    g.authorized_run=True
    try:
        raw=string(p.get("text"),24000,True)
        if not r["item"]:
            items=wf.parse_plan(raw)["items"]
            if len(items)>r["max_tasks"] or any(not i["skill"] or not any(i["skill"] in x["skills"]
                    for ds in devices.values() for x in ds) for i in items):
                raise Error("超出任务数量或可用技能")
            command(dict(op="plan",items=items),agent)
            sql("UPDATE runs SET phase='work' WHERE room=?",g.room)
        else:
            result=json.loads(raw)
            if not isinstance(result,dict) or result.get("decision") not in ("approve","return"):raise Error("复核格式错误")
            command(dict(op="review",id=r["item"],decision=result["decision"],
                         text=string(result.get("reason"),1000,True)),agent)
    except (Error,ValueError,RecursionError):
        sql("ROLLBACK TO answer")
        stop("stopped","模型未提交有效且可执行的结果，已停止，请人工检查")
    finally:
        g.authorized_run=False
        sql("RELEASE answer")
    check()
    return view()

def approve_pair(p,agent):
    ops.web(agent)
    if not agent["admin"]:raise Error("仅管理员可签发设备身份",403)
    challenge=string(p.get("challenge"),64,True)
    if not re.fullmatch("[a-f0-9]{64}",challenge):raise Error("配对码有误")
    name=member_name(p.get("name"))
    occupied(name)
    if not sql("INSERT OR IGNORE INTO pairings VALUES(?,?,?,?,?,?)",challenge,g.room,name,g.now+120,
               g.project["version"],agent["digest"]).rowcount:raise Error("二维码已使用，请在电脑重新生成",409)
    event("project","批准新设备配对 · "+name)
    return dict(approved=True)

def redeem(p):
    proof=string(p.get("proof"),64,True)
    if not re.fullmatch("[a-f0-9]{64}",proof):raise Error("配对凭据有误")
    row=one("""SELECT b.* FROM pairings b JOIN projects p ON b.room=p.room AND p.version=b.version
        JOIN agents a ON a.digest=b.issuer AND a.admin=1
        WHERE b.challenge=? AND b.expires>? AND p.status='active'""",digest(proof),g.now)
    if not row:return dict(waiting=True)
    sql("UPDATE pairings SET expires=0 WHERE challenge=?",digest(proof))
    invite=secrets.token_urlsafe(24)
    sql("INSERT INTO invites VALUES(?,?)",digest(invite),g.now+30)
    sql("INSERT INTO project_invites VALUES(?,?)",digest(invite),row["room"])
    sql("INSERT INTO paired_names VALUES(?,?)",digest(invite),row["name"])
    return dict(invite=invite,name=row["name"],room=row["room"])
