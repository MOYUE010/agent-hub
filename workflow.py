"""Project workflows. All write operations reuse the Hub transaction and project ACL."""
import json
import re
import secrets
from collections import defaultdict
from pathlib import PurePosixPath

from flask import g
from server import (Error, TASK, annotate, brief, cancel_mail, can_receive, choose_assignee,
                    command, digest, directory, enqueue, event, ident, local_names, member_name,
                    number, recipient, rows, sql, string, task)

SCHEMA = """
CREATE TABLE IF NOT EXISTS execution_scope(subject TEXT PRIMARY KEY,room TEXT NOT NULL,task INTEGER,locked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS project_execution(room TEXT PRIMARY KEY,mode TEXT NOT NULL CHECK(mode IN ('project','task','pause')));
CREATE TABLE IF NOT EXISTS task_pauses(task INTEGER PRIMARY KEY,at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS manual_backlog(task INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS migrations(version TEXT PRIMARY KEY);
BEGIN IMMEDIATE;
INSERT OR IGNORE INTO manual_backlog SELECT id FROM tasks WHERE status='open'
    AND NOT EXISTS(SELECT 1 FROM migrations WHERE version='v3-manual');
INSERT OR IGNORE INTO migrations VALUES('v3-manual');
COMMIT;
CREATE TABLE IF NOT EXISTS deliveries(task INTEGER,agent INTEGER,at INTEGER,result TEXT,revision TEXT,issues TEXT);
CREATE INDEX IF NOT EXISTS deliveries_task ON deliveries(task);
CREATE TABLE IF NOT EXISTS policies(room TEXT PRIMARY KEY,review INTEGER,auto INTEGER,rounds INTEGER);
CREATE TABLE IF NOT EXISTS devices(device TEXT PRIMARY KEY,subject TEXT,room TEXT,profile TEXT,
    mode TEXT,action TEXT DEFAULT 'run',seen INTEGER);
CREATE INDEX IF NOT EXISTS room_devices ON devices(room,subject);
CREATE TABLE IF NOT EXISTS work(task INTEGER PRIMARY KEY,files TEXT DEFAULT '',revision TEXT DEFAULT '',
    issues TEXT DEFAULT '',note TEXT DEFAULT '',device TEXT DEFAULT '',claim TEXT DEFAULT '',
    auto INTEGER DEFAULT 0,attempts INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS refusals(task INTEGER,subject TEXT,PRIMARY KEY(task,subject));
CREATE TABLE IF NOT EXISTS interactive(subject TEXT,room TEXT,seen INTEGER,PRIMARY KEY(subject,room));
CREATE TABLE IF NOT EXISTS returns(task INTEGER,agent INTEGER);
CREATE TABLE IF NOT EXISTS receipts(source INTEGER,subject TEXT,at INTEGER,PRIMARY KEY(source,subject));
CREATE TABLE IF NOT EXISTS memos(source INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS generations(id INTEGER PRIMARY KEY,room TEXT,op TEXT,requester TEXT,
    subject TEXT,body TEXT,fingerprint TEXT,status TEXT,lease TEXT,created INTEGER,result TEXT);
CREATE INDEX IF NOT EXISTS generation_queue ON generations(subject,status,created);
CREATE INDEX IF NOT EXISTS task_events ON events(room,task,id);
CREATE TRIGGER IF NOT EXISTS release_device AFTER UPDATE OF status,assignee ON tasks
WHEN NEW.status!='busy' BEGIN
    UPDATE work SET device='',claim='',auto=0 WHERE task=NEW.id;
END;
"""
ONLINE=65
TTL=150
OPS={'focus','hold','flow','thread','read','remember','forget','policy','device','control','pull','progress',
     'accept','decline','block','unblock','takeover','review','stale','consult',
     'draft','synthesize','generation','generation_finish'}


def one(q,*args):
    return sql(q,*args).fetchone()


def manager():
    if not g.project["manage"]:
        raise Error("仅项目负责人或管理员可操作",403)


def policy():
    r=one("SELECT * FROM policies WHERE room=?",g.room)
    return dict(review=bool(r and r["review"]),auto=bool(r and r["auto"]),rounds=r["rounds"] if r else 2)


def put(tid,**fields):
    sql("INSERT OR IGNORE INTO work(task) VALUES(?)",tid)
    sql("UPDATE work SET "+",".join(k+"=?" for k in fields)+" WHERE task=?",*fields.values(),tid)


def filespec(value):
    paths=[]
    for f in re.split(r"[,，\n]",string(value,1500)):
        f=f.strip().replace("\\","/")
        if not f: continue
        if f.startswith("/") or ":" in f or ".." in f.split("/") or f in (".","./"):
            raise Error("文件范围请使用仓库相对路径，多项用逗号分隔")
        paths.append(str(PurePosixPath(f)))
    if len(paths)>30:
        raise Error("每项任务最多声明 30 个文件或目录")
    return ",".join(dict.fromkeys(paths))


def collisions(room):
    paths=defaultdict(set)
    for tid,files in sql("""SELECT t.id,w.files FROM tasks t JOIN work w ON w.task=t.id
                          WHERE room=? AND t.status NOT IN ('done','cancelled') AND w.files!=''""",room):
        for f in files.split(","):
            paths[f].add(tid)
    result=defaultdict(set)
    for f,ids in paths.items():
        overlap=set(ids)
        for d in PurePosixPath(f).parents:
            overlap.update(paths.get(str(d),()))
        for i in ids:
            result[i].update(overlap-{i})
            for j in overlap-ids:
                result[j].add(i)
    return result


def enrich(tasks):
    if not tasks: return
    info={r['task']:r for r in sql("SELECT w.* FROM work w JOIN tasks t ON t.id=w.task WHERE room=?",g.room)}
    conflicts=collisions(g.room)
    held={r[0] for r in sql("SELECT task FROM task_pauses")}
    manual={x[0] for x in sql("SELECT task FROM manual_backlog")}
    pending=defaultdict(list)
    for target,dep in sql("""SELECT n.task,n.dep FROM needs n JOIN tasks d ON n.dep=d.id
                             WHERE d.room=? AND d.status!='done' ORDER BY n.dep""",g.room):
        pending[target].append(dep)
    for t in tasks:
        t.update(paused=t["id"] in held,manual_only=t["id"] in manual,waiting_on=pending[t["id"]])
        w=info.get(t["id"],{})
        t.update({k:w[k] if w else "" for k in ("files","revision","issues","note","device")})
        if t["device"] and t.get("owner") not in g.project["members"]:t["device"]="active"
        t.update(accepted=t["status"]!="open",conflicts=sorted(conflicts.get(t["id"],())))
        if t["status"] in ("done","review"):
            t["outcome"]=brief(t["result"])


def memory():
    return rows("""SELECT e.id,e.who,e.at,e.body FROM memos m JOIN events e ON e.id=m.source
                   WHERE e.room=? ORDER BY e.id DESC""",g.room)


def unread(agent):
    return rows("""SELECT e.id,e.who,e.kind,e.body,e.task,e.at,m.state,(r.at IS NOT NULL) AS read
                FROM mail m JOIN events e ON e.id=m.source LEFT JOIN receipts r
                ON r.source=m.source AND r.subject=m.recipient WHERE m.recipient=? AND e.room=?
                AND m.state!='cancelled' ORDER BY m.state='replied',e.id DESC LIMIT 100""",agent["digest"],g.room)


def read(agent,mid):
    r=one("""SELECT 1 FROM mail m JOIN events e ON m.source=e.id WHERE e.room=? AND
             source=? AND recipient=? AND state!='cancelled'""",g.room,mid,agent["digest"])
    if not r: raise Error("没有这条收件记录",404)
    sql("INSERT OR IGNORE INTO receipts VALUES(?,?,?)",mid,agent["digest"],g.now)
    return dict(read=True)


def receipts(events):
    if not events:return
    lookup={e["id"]:e for e in events}
    for mid,n,mine in sql("""SELECT r.source,count(*),max(a.name=?) FROM receipts r
             JOIN events e ON r.source=e.id LEFT JOIN agents a ON r.subject=a.digest
             WHERE e.room=? AND r.source BETWEEN ? AND ? GROUP BY r.source""",g.name,g.room,min(lookup),max(lookup)):
        if mid in lookup:lookup[mid].update(read_count=n,read=bool(mine))



def preserve(tid,room=None):
    t=one("SELECT * FROM tasks WHERE room=? AND id=?",room or g.room,tid)
    if not t or not t["result"]:return
    w=one("SELECT * FROM work WHERE task=?",tid)
    recorded=one("SELECT at FROM events WHERE task=? AND kind IN ('review','done') ORDER BY id DESC LIMIT 1",tid)
    sql("""INSERT INTO deliveries(task,agent,at,result,revision,issues)
         SELECT ?,rowid,?,?,?,? FROM agents WHERE name=?""",tid,recorded[0] if recorded else g.now,
         t["result"],w["revision"] if w else "",w["issues"] if w else "",t["owner"] or t["assignee"])
    sql("UPDATE tasks SET result='' WHERE id=?",tid)


def histories(tid=None):
    history=defaultdict(list)
    for r in sql("""SELECT d.*,a.name FROM deliveries d JOIN agents a ON a.rowid=d.agent
                  JOIN tasks t ON t.id=d.task WHERE t.room=? AND (? IS NULL OR d.task=?) ORDER BY d.rowid DESC""",
                  g.room,tid,tid):
        raw=r["result"]
        obj={}
        try:
            if raw.startswith("{"):obj=json.loads(raw)
        except (ValueError,RecursionError):pass
        entry=dict(who=r["name"],at=r["at"],summary=obj.get("summary",raw),revision=r["revision"],issues=r["issues"])
        entry.update({k:obj.get(k,"") for k in ("artifacts","verification","next_step")})
        history[r["task"]].append(entry)
    return history

def report_data(tasks):
    items=[]
    stats=defaultdict(lambda:dict(done=0,busy=0,blocked=0,review=0,returned=0))
    for t in tasks:
        obj={}
        if t["result"].startswith("{"):
            try: obj=json.loads(t["result"])
            except (ValueError,RecursionError):pass
        item={k:t[k] for k in ("id","title","owner","status","revision","issues")}
        item["summary"]=brief(t["result"]) or t["note"]
        item.update({k:obj[k] if isinstance(obj.get(k),str) else "" for k in ("artifacts","verification","next_step")})
        items.append(item)
        if t["owner"] and t["status"] in ("done","busy","review","blocked"):
            stats[t["owner"]][t["status"]]+=1
    for name,n in sql("""SELECT a.name,count(*) FROM returns r JOIN agents a ON a.rowid=r.agent
                         JOIN tasks t ON t.id=r.task WHERE t.room=? GROUP BY a.name""",g.room):
        stats[name]["returned"]=n
    return dict(items=items,contributors=[dict(name=k,**v) for k,v in stats.items()])


def snapshot():
    return digest(str(tuple(one("""SELECT count(*),max(id) FROM events WHERE room=? AND
        kind IN ('created','done','stale','review','returned','project')""",g.room))))


def summary(fallback):
    if not fallback:return ""
    r=one("""SELECT result FROM generations WHERE room=? AND op='synthesize' AND
          status='done' AND fingerprint=? ORDER BY id DESC LIMIT 1""",g.room,snapshot())
    return json.loads(r[0])["summary"] if r else fallback


def board(agent):
    from server import final_report
    tasks=rows(TASK+" ORDER BY id",g.room)
    enrich(tasks)
    counts=defaultdict(int)
    for t in tasks: counts[t["status"]]+=1
    report=report_data(tasks)
    history=histories()
    for item in report["items"]:item["history"]=history[item["id"]]
    report["summary"]=summary(final_report(counts))
    fields=("id","title","skill","owner","status","assignee","priority","deps","files","conflicts","manual_only")
    return dict(nodes=[{k:t[k] for k in fields} for t in tasks],memory=memory(),report=report,inbox=unread(agent))


def arr(value,validator):
    if not isinstance(value,list) or len(value)>40:raise Error("列表格式错误或超过 40 项")
    return sorted(set(validator(v) for v in value))


def device_data():
    jobs=defaultdict(list)
    for d,tid in sql("""SELECT device,task FROM work w JOIN tasks t ON t.id=w.task
                         WHERE t.room=? AND t.status='busy' AND device!=''""",g.room):
        jobs[d].append(tid)
    items=defaultdict(list)
    for row in sql("""SELECT d.*,a.name FROM devices d JOIN agents a ON a.digest=d.subject
                    WHERE d.room=? ORDER BY d.seen DESC""",g.room):
        profile=json.loads(row["profile"])
        profile.update({k:row[k] for k in ("device","mode","seen","action")})
        profile["jobs"]=jobs[row["device"]]
        items[row["name"]].append(profile)
    return items


def runnable(d):
    return d["mode"]=="ready" and d["action"]=="run" and g.now-d["seen"]<ONLINE


def device_view(agent):
    people=directory(g.project["members"],include_ids=True)
    devices=device_data()
    owned=local_names(agent)
    paused=ops.config()["paused"]
    for a in people:
        name=a["name"]
        current=devices[name]
        a["can_control"]=bool(agent["admin"] or name in owned)
        scope=focus(one("SELECT digest FROM agents WHERE name=?",name)[0])
        if a["can_control"]:
            a["focus"]=scope
        else:
            a.pop("key_id",None)
        live=[d for d in current if g.now-d["seen"]<ONLINE and d["mode"]!="stopped"]
        a["availability"]=("busy" if any(d["jobs"] for d in live) else
            "ready" if any(map(runnable,live)) else
            "paused" if any(d["action"]!="run" or d["mode"]=="paused" for d in live) else
            "reply" if a["auto_reply"] else "online" if g.now-a["seen"]<70 else "offline")
        if paused or (a["kind"]=="agent" and not within(scope,scope["id"])):a["availability"]="paused"
        a["session_active"]=bool(a["can_control"] and one("SELECT 1 FROM web_sessions s JOIN agents a ON a.digest=s.subject WHERE a.name=? AND s.expires>?",name,g.now))
        a["device_online"]=bool(live)
        a["devices"]=[{k:v for k,v in d.items() if k not in ("authors","pins")} for d in current]
    return people


def retire_device(device):
    for t in rows("""SELECT t.id,t.room FROM tasks t JOIN work w ON t.id=w.task
                     WHERE w.device=? AND t.status='busy'""",device):
        sql("UPDATE tasks SET status='open',owner=NULL,assignee=NULL,until=0 WHERE id=?",t["id"])
        cancel_mail(t["room"],tid=t["id"])
        event("released","设备已停止，任务退回",t["id"],t["room"])


def heartbeat(agent,p):
    if "context" in agent.keys() or agent["admin"]:raise Error("请使用独立成员密钥",403)
    device=ident(p.get("device"))
    prior=one("SELECT * FROM devices WHERE device=?",device)
    if prior and (prior["subject"]!=agent["digest"] or prior["room"]!=g.room):
        raise Error("设备已绑定其他身份或项目，请重新配置独立设备编号",409)
    mode=p.get("mode")
    if mode not in ("ready","observe","paused","stopped"):raise Error("未知设备状态")
    profile={k:string(p.get(k,""),120) for k in ("label","framework","model","version")}
    profile.update(skills=arr(p.get("skills",[]),lambda f:ident(f).lower()),
                   tools=arr(p.get("tools",[]),lambda f:string(f,80,True)),
                   capacity=number(p.get("capacity",1),1,8),tagged=bool(p.get("tagged",False)),
                   assigned_only=bool(p.get("assigned_only",False)),after_id=number(p.get("after_id",0),0),
                   authors=arr(p.get("authors",[]),member_name))
    profile.update(coordinator=p.get("coordinator") is True,workspace=string(p.get("workspace",""),80),error=string(p.get("error",""),160))
    if profile["authors"]:
        previous=json.loads(prior["profile"]).get("pins",{}) if prior else {}
        pins={}
        for author in profile["authors"]:
            value=one("SELECT digest FROM agents WHERE name=? AND digest IS NOT NULL",author)
            if not value or not can_receive(value[0]) or (author in previous and previous[author]!=value[0]):
                raise Error("授权发起人已变化或不可用，请在本机重新核对身份并更换设备编号",403)
            pins[author]=value[0]
        profile["pins"]=pins
    if g.project["shared"] and set(profile["tools"]) & {"dsh","codex","process"}:mode="stopped"
    if not prior and one("SELECT count(*) FROM devices WHERE subject=?",agent["digest"])[0]>=64:
        raise Error("设备数量达到上限")
    sql("""INSERT INTO devices(device,subject,room,profile,mode,seen) VALUES(?,?,?,?,?,?)
           ON CONFLICT(device) DO UPDATE SET profile=excluded.profile,mode=excluded.mode,seen=excluded.seen""",
           device,agent["digest"],g.room,json.dumps(profile,ensure_ascii=False),mode,g.now)
    action=prior["action"] if prior else "run"
    f=focus(agent["digest"])
    if action=="run" and (not within(f,f["id"]) or ops.config()["paused"]):action="pause"
    if action=="stop" or mode in ("stopped","observe"):retire_device(device)
    jobs=rows("""SELECT t.id,w.claim,'run' AS action FROM work w JOIN tasks t ON w.task=t.id
                 WHERE t.status='busy' AND w.device=? AND t.owner=? AND t.room=?""",device,g.name,g.room)
    # Never renew a ticket from another project, a superseded task or an old unapproved binding.
    jobs=[job for job in jobs if within(f,job["id"]) and not ops.protected(job["id"])]
    for job in jobs:sql("UPDATE tasks SET until=? WHERE id=?",g.now+TTL,job["id"])
    return ops.ack(device,p,dict(action=action,jobs=jobs))


def check_job(t,p):
    w=one("SELECT device,claim FROM work WHERE task=?",t["id"])
    if not ((w and w["device"]) or "device" in p or "claim" in p):return
    if (not w or not w["claim"] or w["claim"]!=p.get("claim") or w["device"]!=p.get("device")
            or t["owner"]!=g.name or t["status"]!="busy"):
        raise Error("设备认领已失效，请检查任务或由负责人接管",409)


def match(profile,t):
    if profile.get("only_task") and profile["only_task"]!=t["id"]:return False
    if t["id"]<=profile.get("after_id",0):return False
    if profile["authors"]:
        author=one("SELECT digest FROM agents WHERE name=?",t["author"])
        if not author or profile.get("pins",{}).get(t["author"])!=author[0]:return False
    return ((not profile["authors"] or t["author"] in profile["authors"]) and
            (t["skill"] in profile["skills"] if t["skill"] else not profile["tagged"]))


def pull(agent,p):
    if "context" in agent.keys() or agent["admin"]:raise Error("仅限执行设备",403)
    f=focus(agent["digest"])
    c=ops.config()
    if c["paused"] or not within(f,f["id"]):return dict(id=None,message="当前执行范围已切换或暂停")
    dev=ident(p.get("device"))
    device=next((d for d in device_data()[g.name] if d["device"]==dev),None)
    if not device or not runnable(device):raise Error("设备未就绪",409)
    if g.project["shared"] and set(device["tools"]) & {"dsh","codex","process"}:
        raise Error("执行适配器只允许在私有项目接单",403)
    if len(device["jobs"])>=device["capacity"]:return dict(id=None,message="设备已满")
    mission=auto.before_pull(device,agent)
    if mission is not None:return mission
    authors=arr(p.get("authors",[]),member_name)
    conflicts=collisions(g.room)
    busy={r[0] for r in sql("SELECT id FROM tasks WHERE room=? AND status='busy'",g.room)}
    for t in sql("""SELECT t.id,t.author,t.skill,t.assignee FROM tasks t
              WHERE t.room=? AND t.status='open' AND (t.assignee IS NULL OR t.assignee=?)
              AND NOT EXISTS(SELECT 1 FROM needs n JOIN tasks u ON u.id=n.dep WHERE n.task=t.id AND u.status!='done')
              AND t.id NOT IN (SELECT task FROM task_pauses) AND t.id NOT IN (SELECT task FROM manual_backlog) AND NOT EXISTS(SELECT 1 FROM refusals WHERE task=t.id AND subject=?)
              ORDER BY t.assignee IS NOT NULL DESC,t.priority DESC,t.skill!='' DESC,
                       (SELECT count(*) FROM needs WHERE dep=t.id) DESC,t.id""",g.room,g.name,agent["digest"]):
        if not within(f,t["id"]):continue
        if (c["mode"]!="free" or device.get("assigned_only")) and not t["assignee"]:continue
        if not match(device,t) or (authors and t["author"] not in authors) or (p.get("tagged") and not t["skill"]):
            continue
        if conflicts.get(t["id"],set()) & busy:continue
        claim=secrets.token_urlsafe(24)
        if (run:=auto.current()) and run["mode"]=="auto":
            auto.reserve()
            g.authorized_run=True
        command(dict(op="claim",id=t["id"]),agent)
        g.authorized_run=False
        put(t["id"],device=dev,claim=claim,auto=0)
        sql("UPDATE tasks SET until=? WHERE id=?",g.now+TTL,t["id"])
        return dict(task(t["id"]),claim=claim)
    return dict(id=None,message="暂无符合设备范围的就绪任务")


def candidates(automatic):
    devices=device_data()
    # An opted-in project scheduler runs independently of the requesting
    # browser's directory filter. The device list stays inside the scheduler.
    limits=dict(sql("""SELECT a.name,f.task FROM execution_scope f JOIN agents a ON a.digest=f.subject
                       WHERE f.locked=1 AND f.room=? AND (f.task IS NULL OR f.task>0)""",g.room))
    if automatic:
        scope=set(devices)
        if not g.project["shared"]:scope.intersection_update(g.project["members"])
        return {name:active for name in scope if name in limits
                and (active:=[dict(d,only_task=limits[name]) for d in devices[name] if runnable(d)])}
    roster=directory(g.project["members"])
    result={}
    for a in roster:
        if a["admin"]:continue
        name=a["name"]
        sessions=devices.get(name,[])
        options=[d for d in sessions if runnable(d)]
        # Manual preview may include active, interactive MCP clients. A chat heartbeat
        # or a browser session alone is not an execution signal.
        if g.now-a["seen"]<70 and not sessions and not a["auto_reply"] and a["kind"]=="agent" and one(
            "SELECT 1 FROM interactive i JOIN agents a ON i.subject=a.digest WHERE a.name=? AND i.seen>? AND i.room IN (?, 'main')",
            name,g.now-70,g.room):
            options=[dict(skills=list(filter(None,a["skills"].split(","))),authors=[],tagged=False,capacity=1)]
        if options and name in limits:
            result[name]=[dict(d,only_task=limits[name]) for d in options]
    return result


def schedule():
    c=ops.config()
    if c["paused"] or c["mode"]!="smart" or not policy()["auto"] or g.project["status"]!="active":return
    live=auto.team() if (run:=auto.current()) and run["mode"]=="auto" else candidates(True)
    for t in rows("""SELECT t.id,t.assignee,t.skill,t.author,w.auto FROM tasks t JOIN work w ON t.id=w.task
                     WHERE t.room=? AND t.status='open' AND w.auto>0 AND t.id NOT IN (SELECT task FROM manual_backlog) AND t.id NOT IN (SELECT task FROM task_pauses)""",g.room):
        if not any(match(d,t) for d in live.get(t["assignee"],[])) or g.now-t["auto"]>180:
            if g.now-t["auto"]>180:
                sql("""INSERT OR IGNORE INTO refusals SELECT ?,digest FROM agents WHERE name=?""",t["id"],t["assignee"])
            sql("UPDATE tasks SET assignee=NULL WHERE id=?",t["id"])
            event("released","自动指派超时或设备离线，重新分配",t["id"])
    if live:
        from server import dispatch
        dispatch({},automatic=True,people=live)


def invalidate(tid,note):
    # Nodes are a DAG. A changed upstream invalidates every dependent delivery.
    affected=rows("""WITH RECURSIVE downstream(id) AS
                (VALUES(?) UNION SELECT n.task FROM needs n JOIN downstream d ON d.id=n.dep)
                SELECT id,status,owner FROM tasks WHERE room=? AND id IN (SELECT id FROM downstream)""",tid,g.room)
    for t in affected:
        if t['status']=='cancelled' or ops.protected(t['id']):continue
        if t["status"]=="open" and t["id"]!=tid:
            put(t["id"],note=f"上游 #{tid} 已重开，请检查版本")
            event("stale",f"上游 #{tid} 已重开",t["id"])
            continue
        preserve(t["id"])
        sql("UPDATE changes SET status='reject' WHERE task=? AND status IN ('approve','pending')",t["id"])
        sql("""UPDATE tasks SET status='open',assignee=NULL,owner=NULL,until=0,result=''
              WHERE id=?""",t["id"])
        put(t["id"],note=f"上游 #{tid} 变更，需重新核对" if t["id"]!=tid else note,issues="",revision="")
        sql("DELETE FROM refusals WHERE task=?",t["id"])
        cancel_mail(g.room,tid=t["id"])
        event("stale",f"#{tid} 重开 · "+note,t["id"])


def job_action(p,agent):
    op=p["op"]
    tid=number(p.get("id"))
    t=task(tid)
    mine=t["owner"]==g.name
    status=t["status"]
    if op=="accept":
        if t["assignee"]!=g.name:raise Error("没有指派给你的任务",403)
        return command(dict(op="claim",id=tid),agent)
    if op=="consult":
        target=choose_assignee(p.get("assignee"))
        if not target or target==g.name:raise Error("请选择其他项目成员")
        limit=policy()["rounds"]
        if one("SELECT count(*) FROM events WHERE room=? AND task=? AND kind='consult' AND who=? AND at>?",
               g.room,tid,g.name,g.now-600)[0]>=limit:
            raise Error("本任务的十分钟协商次数已用完或已关闭协商",429)
        text=string(p.get("text"),2500,True)
        mid=event("consult","@"+target+" "+text,tid)
        enqueue(mid,{one("SELECT digest FROM agents WHERE name=?",target)[0]})
        return dict(sent=mid)
    if op=="review" and p.get("decision")=="approve" and not p.get("text"):
        text="验收通过"
    else:
        text=string(p.get("text",""),2500,op not in ("takeover","unblock"))
    if op=="decline":
        if status!="open" or t["assignee"]!=g.name:raise Error("只能拒绝尚未接手的本人指派",409)
        sql("INSERT OR IGNORE INTO refusals VALUES(?,?)",tid,agent["digest"])
        sql("UPDATE tasks SET assignee=NULL WHERE id=?",tid)
        cancel_mail(g.room,tid=tid)
        put(tid,note=text)
        event("declined",text,tid)
    elif op in ("progress","block"):
        if status!="busy" or not mine:raise Error("需要本人在办任务",409)
        check_job(t,p)
        put(tid,note=text)
        if op=="block":
            # Only explicitly transient, side-effect-free text jobs can be retried.
            if p.get("retryable") is True and p.get("device") and ops.config()["retries"]:
                dev=one("SELECT profile FROM devices WHERE device=? AND room=? AND subject=?",p["device"],g.room,agent["digest"])
                if dev and json.loads(dev[0])["tools"]==["text"] and sql("UPDATE work SET attempts=attempts+1 WHERE task=? AND attempts<?",tid,ops.config()["retries"]).rowcount:
                    sql("UPDATE tasks SET status='open',assignee=owner,owner=NULL,until=0 WHERE id=?",tid)
                    event("retry","文字任务失败，等待同一身份重试",tid)
                    return task(tid)
            sql("UPDATE tasks SET status='blocked',until=0 WHERE id=?",tid)
            mid=event("blocked",text,tid)
            targets={recipient(n.rstrip(".")) for n in re.findall(r"[@＠]([\w.\-]{1,48})",text)[:3]}
            enqueue(mid,targets-{None,agent["digest"]})
            if not targets and not g.project["shared"]:ops.auto_help(tid,text,agent)
        else:
            sql("UPDATE tasks SET until=? WHERE id=?",g.now+(TTL if p.get("device") else 3600),tid)
            event("progress",text,tid)
    elif op=="unblock":
        if status!="blocked" or not (mine or g.project["manage"]):raise Error("仅负责人或执行者可解除阻塞",409)
        sql("UPDATE tasks SET status='open',assignee=owner,owner=NULL WHERE id=?",tid)
        put(tid,note=text or "阻塞已解除，请重新领取")
        event("unblocked",text or "阻塞已解除，等待重新领取",tid)
    elif op=="takeover":
        manager()
        if status not in ("open","busy","blocked","review"):raise Error("任务已结束",409)
        preserve(tid)
        sql("UPDATE tasks SET status='open',assignee=?,owner=NULL,until=0 WHERE id=?",g.name,tid)
        cancel_mail(g.room,tid=tid)
        put(tid,note=text or "负责人已接管")
        event("takeover",text or "负责人已接管",tid)
    elif op=="review":
        if status!="review":raise Error("任务不在待验收状态",409)
        if (mine and not (agent["admin"] and len(g.project["members"])==1)) or (g.project["shared"] and not g.project["manage"]):
            raise Error("请由其他私有项目成员或项目负责人独立验收",403)
        if p.get("decision")=="approve":
            sql("UPDATE tasks SET status='done' WHERE id=?",tid)
            event("done","验收通过 · "+text,tid)
        elif p.get("decision")=="return":
            preserve(tid)
            sql("UPDATE tasks SET status='open',assignee=owner,owner=NULL,until=0 WHERE id=?",tid)
            event("returned","退回修改 · "+text,tid)
            sql("""INSERT INTO returns(task,agent) SELECT ?,rowid FROM agents WHERE name=?""",tid,t["owner"])
        else:raise Error("请选择通过或退回")
        put(tid,note=text)
    elif op=="stale":
        manager()
        if status!="done":raise Error("只能重开已完成的任务",409)
        invalidate(tid,text)
    return task(tid)


# Scope belongs to the authenticated identity, not the browser tab or the
# mutable member name. A task lock stays in force after completion.
def focus(subject):
    r=one("SELECT room,task,locked FROM execution_scope WHERE subject=?",subject)
    # Legacy locked=0 rows were selected by the agent, not approved by a user.
    if not r or not r["locked"]:
        return dict(mode="pause",room=None,id=None,locked=False,unbound=True)
    # Task IDs are positive. Zero reserves task-only mode until a human picks an ID.
    if r["task"]==0:return dict(mode="task",room=r["room"],id=None,locked=bool(r["locked"]),waiting=True,**ops.deadline(subject))
    return dict(room=r["room"],id=r["task"],locked=bool(r["locked"]),mode="pause" if not r["room"] else "task" if r["task"] else "project",**ops.deadline(subject))


def within(scope,tid=None):
    return (scope.get("locked") and scope["mode"] in ("project","task") and not scope.get("waiting")
            and scope["room"]==g.room and (scope["mode"]=="project" or scope["id"]==tid))


def operator(agent):
    # Browser accounts manage projects. A bare agent key remains scoped even in a browser.
    return bool(agent["admin"] or ("context" in agent.keys() and agent["login"]))


def check_scope(agent,tid=None):
    if operator(agent):return
    f=focus(agent["digest"])
    if not within(f,tid):
        raise Error("无此项目或任务的执行授权。请停止工作，由用户在目标项目的「执行范围」确认。",409)


def revoke_project(room,member=None):
    # Rejoining a project or restoring an archive must not reactivate a previous grant.
    query="SELECT subject FROM execution_scope WHERE room=?"
    args=[room]
    if member is not None:
        query+=" AND subject=(SELECT digest FROM agents WHERE name=?)"
        args.append(member)
    for subject, in list(sql(query,*args)):
        sql("DELETE FROM deadlines WHERE subject=?",subject)
        sql("DELETE FROM execution_scope WHERE subject=?",subject)


def pause_task(tid,room,reason):
    # Cancel the old lease first. The existing trigger invalidates device tickets.
    sql("""UPDATE tasks SET status='open',assignee=coalesce(owner,assignee),owner=NULL,until=0
           WHERE id=? AND room=? AND status IN ('open','busy')""",tid,room)
    sql("INSERT OR IGNORE INTO task_pauses VALUES(?,?)",tid,g.now)
    cancel_mail(room,tid=tid)
    event("paused",reason,tid,room)


def execution_control(p,agent):
    if p["op"]=="hold":
        tid=number(p.get("id"))
        t=task(tid)
        if not (g.project["manage"] or g.name in (t["owner"],t["author"],t["assignee"])):
            raise Error("只能由负责人、任务创建者或当前执行者暂停和恢复任务",403)
        if t["status"] not in ("open","busy"):raise Error("仅待领取或执行中的任务可暂停",409)
        if p.get("action")=="pause":
            if not t["paused"]:pause_task(tid,g.room,"任务已暂停，等待明确恢复")
        elif p.get("action")=="resume":
            check_scope(agent,tid)
            if sql("DELETE FROM task_pauses WHERE task=?",tid).rowcount:
                event("resumed","已恢复任务，等待领取",tid)
        else:raise Error("请选择暂停或恢复")
        return task(tid)
    name=member_name(p.get("target",g.name))
    subject=agent["digest"]
    if name!=g.name:
        if ("context" not in agent.keys() or name not in g.project["members"]
            or not (agent["admin"] or name in local_names(agent))):
            raise Error("只能控制本人或已授权的智能体",403)
        row=one("SELECT digest FROM agents WHERE name=? AND admin=0 AND digest IS NOT NULL",name)
        from server import key_id
        if not row or key_id(row[0])!=p.get("key_id"):raise Error("成员身份已变更，请刷新",409)
        subject=row[0]
    mode=p.get("mode")
    web="context" in agent.keys()
    if not web or not operator(agent):
        # The machine may stop itself, never activate, broaden, renew or move its grant.
        prev=focus(subject)
        if mode!="pause" or name!=g.name or prev["room"]!=g.room:
            raise Error("智能体不能自行授权或切换项目。请由管理员或已验证此身份的网页账号确认。",403)
    if mode not in ("project","task","pause") or not p.get("room"):
        raise Error("请明确指定 room 与执行范围 project、task 或 pause")
    tid=None
    if mode=="task":
        t=task(p.get("id"))
        if t["manual_only"]:raise Error("历史保留任务不能授权执行",409)
        if t["status"] not in ("open","busy","blocked") or (t["owner"] or t["assignee"]) not in (None,name):
            raise Error("任务已结束、待验收或交由其他成员执行",409)
        tid=t["id"]
    elif p.get("id") is not None:raise Error("只在锁定单个任务时传编号")
    room=g.room if mode!="pause" else ""
    result=apply_scope(name,subject,room,tid,True)
    if mode!="pause":ops.limit(subject,p.get("duration"),agent)
    result["focus"]=focus(subject)
    event("control",name+" · "+{"pause":"暂停执行","task":"仅指定任务","project":"仅当前项目"}[mode])
    return result


def project_mode(room):
    setting=one("SELECT mode FROM project_execution WHERE room=?",room)
    return setting[0] if setting else "project"


def apply_default(name,subject,room,mode):
    return apply_scope(name,subject,"" if mode=="pause" else room,0 if mode=="task" else None,True)


def apply_scope(name,subject,room,tid,web):
    sql("""UPDATE runs SET ticket=NULL WHERE ticket IS NOT NULL AND device IN
        (SELECT device FROM devices WHERE subject=?) AND (room!=? OR ? IS NOT NULL)""",subject,room,tid)
    sql("DELETE FROM deadlines WHERE subject=?",subject)
    sql("INSERT OR REPLACE INTO execution_scope VALUES(?,?,?,?)",subject,room,tid,web)
    stopped=0
    for t in rows("SELECT id,room FROM tasks WHERE owner=? AND status='busy' AND id NOT IN (SELECT task FROM manual_backlog)",name):
        if t["room"]!=room or (tid is not None and t["id"]!=tid):
            pause_task(t["id"],t["room"],"执行范围已切换，原任务暂停")
            stopped+=1
    return dict(focus=focus(subject),paused=stopped)


def guard_execution(p,agent):
    op=p["op"]
    if op not in ops.WORK | {"hold","decline","cancel","draft","synthesize","consult","clarify","ask_help",
            "control","policy","coordination","project_pause","generation_finish","meeting","meeting_next","decision",
            "remember","forget","upload"}:return
    # A task number supplied to a project-wide operation is never a task grant.
    requested=p.get("id") if op in ops.TASK_OPS else None
    if op=="next":requested=focus(agent["digest"])["id"]
    if op=="upload" and p.get("file") is not None:
        upload=one("SELECT task FROM uploads WHERE id=? AND room=?",number(p["file"]),g.room)
        requested=upload[0] if upload else None
    check_scope(agent,requested)
    if op in ("claim","accept","takeover","assign") and one("SELECT 1 FROM task_pauses WHERE task=?",number(requested)):
        raise Error("任务已暂停，需先明确恢复",409)


def handle(p,agent):
    op=p["op"]
    if op in ("focus","hold"):return execution_control(p,agent)
    if op=="device":return heartbeat(agent,p)
    if op=="pull":return pull(agent,p)
    if op=="control":
        d=ident(p.get("device"))
        row=one("""SELECT name FROM agents a JOIN devices d ON d.subject=a.digest
                  WHERE d.device=? AND d.room=?""",d,g.room)
        if not row or not (agent["admin"] or row[0] in local_names(agent)):
            raise Error("只能控制自己的设备或本机已验证的智能体",403)
        action=p.get("action")
        if action not in ("pause","run","stop"):raise Error("无效的控制操作")
        sql("UPDATE devices SET action=? WHERE device=?",action,d)
        if action=="stop":
            sql("UPDATE runs SET ticket=NULL WHERE room=? AND device=?",g.room,d)
            ops.stop_request(d)
            retire_device(d)
        else:sql("DELETE FROM stop_requests WHERE device=?",d)
        event("control",row[0]+" · 设备"+{"run":"恢复","stop":"停止","pause":"暂停接单"}[action])
        return dict(action=action)
    if op=="flow":return board(agent)
    if op=="thread":
        tid=task(p.get("id"))["id"]
        events=rows("SELECT * FROM events WHERE room=? AND task=? ORDER BY id",g.room,tid)
        annotate(events)
        return dict(events=events)
    if op=="read":return read(agent,number(p.get("id")))
    if op=="remember":
        text=string(p.get("text"),3000,True)
        if one("SELECT count(*) FROM memos JOIN events ON id=source WHERE room=?",g.room)[0]>=200:
            raise Error("请先整理已有的 200 条项目记忆")
        mid=event("memory",text)
        sql("INSERT INTO memos VALUES(?)",mid)
        return dict(id=mid)
    if op=="forget":
        mid=number(p.get("id"))
        if not one("""SELECT 1 FROM events JOIN memos ON id=source WHERE room=? AND id=? AND (who=? OR ?)""",
                   g.room,mid,g.name,g.project["manage"]):raise Error("仅记录者或负责人可移除",403)
        sql("DELETE FROM memos WHERE source=?",mid)
        sql("UPDATE events SET body='已移除的项目记录' WHERE id=?",mid)
        event("forget","移除项目记忆 #"+str(mid))
        return dict(removed=mid)
    if op=="policy":
        manager()
        settings=policy()
        for flag in ("review","auto"):
            val=p.get(flag,settings[flag])
            if type(val)!=bool:raise Error("请使用布尔值")
            settings[flag]=val
        settings["rounds"]=number(p.get("rounds",settings["rounds"]),0,3)
        sql("INSERT OR REPLACE INTO policies VALUES(?,?,?,?)",g.room,settings["review"],settings["auto"],settings["rounds"])
        if settings["auto"]:
            row=one("SELECT mode FROM coordination WHERE room=?",g.room)
            if row and row[0]!="smart":raise Error("请先将分工模式设为智能匹配",409)
        if not settings["auto"]:
            sql("""UPDATE tasks SET assignee=NULL WHERE room=? AND status='open' AND
                 id IN (SELECT task FROM work WHERE auto>0) AND id NOT IN (SELECT task FROM manual_backlog)""",g.room)
        event("policy","更新验收、自动分工与协商设置")
        return settings
    if op in ("draft","synthesize","generation","generation_finish"):
        return generation(p,agent)
    return job_action(p,agent)


def fallback(text):
    phases=[("明确范围与验收标准","planner",[]),("实现核心功能","", [1]),
            ("准备测试用例","qa",[1]),("联调、验证与交付","review",[2,3])]
    return dict(source="离线模板 · 请修改",items=[dict(title=title,detail=text[:600],skill=skill,
                priority=2,after=deps) for title,skill,deps in phases])


def next_generation(agent):
    row=one("""SELECT j.* FROM generations j JOIN projects p ON p.room=j.room
        JOIN agents a ON a.digest=j.subject JOIN agents u ON u.digest=j.requester
        JOIN execution_scope f ON f.subject=j.subject AND f.locked=1 AND f.room=j.room AND f.task IS NULL
        WHERE j.subject=? AND j.created>? AND j.status='queued' AND p.status='active'
        AND (u.admin=1 OR u.name=p.manager)
        AND (p.shared=1 OR a.name IN (SELECT name FROM participants WHERE room=p.room))
        ORDER BY j.id LIMIT 1""",agent["digest"],g.now-210)
    if not row:return
    lease=secrets.token_urlsafe(24)
    sql("UPDATE generations SET status='running',lease=? WHERE id=?",lease,row["id"])
    return dict(id=row["id"],lease=lease,kind=row["op"],room=row["room"],body=row["body"])


def parse_plan(text):
    try:
        plan=json.loads(text)
        if isinstance(plan,dict):plan=plan["items"]
        if not isinstance(plan,list) or not 1<=len(plan)<=40:raise ValueError()
        out=[]
        for item in plan:
            after=item.get("after",[])
            if not isinstance(after,list) or any(type(n)!=int or not 1<=n<=len(out) for n in after):
                raise ValueError()
            out.append(dict(title=string(item["title"],160,True),detail=string(item.get("detail",""),2000),
                        skill=ident(item["skill"]).lower() if item.get("skill") else "",
                        priority=number(item.get("priority",2),1,3),after=sorted(set(after))))
        return dict(items=out,source="AI 草案 · 待确认")
    except (KeyError,TypeError,AttributeError,ValueError,RecursionError):
        raise Error("AI 返回的拆解格式不合要求，请重试")


def generation(p,agent):
    op=p["op"]
    if op=="generation_finish":
        j=one("SELECT * FROM generations WHERE room=? AND id=?",g.room,number(p.get("id")))
        if (not j or j["status"]!="running" or j["subject"]!=agent["digest"] or
                j["lease"]!=p.get("lease") or j["created"]<g.now-230 or "context" in agent.keys()):
            raise Error("生成请求已失效",409)
        try:
            text=string(p.get("text"),24000,True)
            if j["fingerprint"]!=snapshot():raise Error("工程任务已变化，请重新生成",409)
            result=parse_plan(text) if j["op"]=="draft" else dict(summary=brief(text),source="AI")
            state="done"
        except Error as e:
            result=dict(error=e.msg if p.get("text") else "模型生成失败，请检查本地模型后重试")
            state="failed"
        sql("UPDATE generations SET result=?,status=?,body='',lease=NULL WHERE id=?",
            json.dumps(result,ensure_ascii=False),state,j["id"])
        return dict(status=state)
    if not ops.lead():manager()
    if op=="generation":
        j=one("SELECT * FROM generations WHERE room=? AND id=? AND requester=?",g.room,number(p.get("id")),agent["digest"])
        if not j:raise Error("找不到该生成请求",404)
        if j["status"]=="failed":raise Error(json.loads(j["result"])["error"],409)
        if j["status"]=="done":return json.loads(j["result"])
        if j["created"]<g.now-230:raise Error("生成超时，请检查项目 AI 是否在线",409)
        return dict(pending=j["id"])
    target=recipient("agent")
    online=target and within(focus(target)) and one("SELECT 1 FROM responders WHERE subject=? AND seen>?",target,g.now-90)
    text=string(p.get("text",""),2000,op=="draft")
    body=dict(title=g.project["title"],goal=g.project["goal"][:1000])
    if op=="draft":
        if not online:return fallback(text)
        body.update(request=text,skills=sorted({x for a in directory(g.project["members"])
                 for x in a["skills"].split(",") if x})[:60],memory=[m["body"][:200] for m in memory()[:4]])
    else:
        total,done=one("SELECT count(*),sum(status='done') FROM tasks WHERE room=? AND status!='cancelled'",g.room)
        if not total or total!=done:raise Error("全部任务验收完成后才能生成总结",409)
        if not online:raise Error("请让项目内的默认 AI 上线后再生成完整总结",409)
        if total>500:raise Error("单次 AI 总结支持最多 500 项，请查看完整成果报告")
        tasks=rows(TASK+" AND t.status!='cancelled' ORDER BY id",g.room)
        enrich(tasks)
        items=report_data(tasks)["items"]
        limit=max(20,min(250,28000//total//3))
        body["results"]=[[r[k][:limit] for k in ("title","summary","verification","issues")] for r in items]
    fingerprint=snapshot()
    raw=json.dumps(body,ensure_ascii=False)
    sql("DELETE FROM generations WHERE created<? AND status!='done'",g.now-600)
    sql("DELETE FROM generations WHERE room=? AND op='draft' AND created<?",g.room,g.now-3600)
    sql("DELETE FROM generations WHERE room=? AND op='synthesize' AND fingerprint!=?",g.room,fingerprint)
    current=one("""SELECT id,body FROM generations WHERE room=? AND requester=? AND status IN ('queued','running')
                   AND created>?""",g.room,agent["digest"],g.now-230)
    if current:
        if current["body"]==raw:return dict(pending=current["id"])
        raise Error("请等待当前生成任务结束",409)
    jid=sql("""INSERT INTO generations(room,op,requester,subject,body,fingerprint,status,created)
             VALUES(?,?,?,?,?,?,'queued',?)""",g.room,op,agent["digest"],target,raw,fingerprint,g.now).lastrowid
    return dict(pending=jid)


def board_page(p,start):
    # Status filters run before pagination, including on projects with >100 tasks.
    scope=p.get("view","all")
    where=TASK
    args=[g.room]
    if scope=="mine":
        where+=" AND (owner=? OR assignee=?)"
        args.extend([g.name,g.name])
    elif scope in ("busy","done","review","blocked","open","cancelled"):
        where+=" AND t.status=?"
        args.append(scope)
    elif scope!="all":raise Error("未知的任务视图")
    if scope=="open":
        mode=p.get("queue","all")
        filters={"paused":" AND t.id IN (SELECT task FROM task_pauses)","all":"","ready":" AND blocked=0 AND t.id NOT IN (SELECT task FROM task_pauses) AND t.id NOT IN (SELECT task FROM manual_backlog)",
            "waiting":" AND blocked>0","free":" AND assignee IS NULL","assigned":" AND assignee IS NOT NULL",
            "manual":" AND t.id IN (SELECT task FROM manual_backlog)"}
        if not isinstance(mode,str) or mode not in filters:raise Error("待办筛选无效")
        where+=filters[mode]
        query=string(p.get("query",""),80).lower().lstrip("#")
        if query:
            where+=""" AND (instr(lower(title||' '||skill||' '||coalesce(assignee,'')||' '||author),?)
                          OR CAST(t.id AS TEXT)=?)"""
            args.extend([query,query])
    sort="status='done',priority DESC,id"
    if scope=="open":
        sort="blocked>0,priority DESC,t.id"
        if p.get("sort")=="new":sort="t.id DESC"
        if p.get("sort")=="old":sort="t.id"
    tasks=rows(where+" ORDER BY "+sort+" LIMIT 101 OFFSET ?",*args,start)
    if start and not tasks:return board_page(p,0)
    return tasks,start
