"""Hub v4. Reuse the project's transaction, identity and room checks."""
import base64
import hashlib
import json
import re
import secrets
from urllib.parse import urlsplit
from flask import g
from server import (Error,sql,rows,task,event,number,string,ident,member_name,enqueue,
                    cancel_mail,can_receive,project_list,local_names,session_hash,key_id,project_agents)
import workflow as wf
from workflow import one

SCHEMA="""
CREATE TABLE IF NOT EXISTS coordination(room TEXT PRIMARY KEY,mode TEXT,lead TEXT,paused INTEGER, retries INTEGER,timeout INTEGER,repo TEXT,base TEXT);
CREATE TABLE IF NOT EXISTS resume_queue(task INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS deadlines(subject TEXT PRIMARY KEY,until INTEGER,sid TEXT);
CREATE TABLE IF NOT EXISTS stop_requests(device TEXT PRIMARY KEY,ticket TEXT,requested INTEGER,received INTEGER,finished INTEGER);
CREATE TABLE IF NOT EXISTS favorites(subject TEXT,room TEXT,star INTEGER,pin INTEGER,category TEXT,PRIMARY KEY(subject,room));
CREATE TABLE IF NOT EXISTS meetings(id INTEGER PRIMARY KEY,room TEXT,topic TEXT,participants TEXT,round INTEGER,cap INTEGER,source INTEGER,status TEXT,decision TEXT);
CREATE TABLE IF NOT EXISTS meeting_posts(meeting INTEGER,source INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS changes(id INTEGER PRIMARY KEY,room TEXT,task INTEGER,branch TEXT,revision TEXT,author TEXT,at INTEGER,status TEXT,notes TEXT);
CREATE TABLE IF NOT EXISTS uploads(id INTEGER PRIMARY KEY,room TEXT,subject TEXT,task INTEGER,name TEXT,size INTEGER,sha TEXT,at INTEGER,received INTEGER,ready INTEGER);
CREATE TABLE IF NOT EXISTS file_parts(file INTEGER,pos INTEGER,chunk BLOB,PRIMARY KEY(file,pos));
CREATE TABLE IF NOT EXISTS usage_log(room TEXT,subject TEXT,model TEXT,at INTEGER,calls INTEGER,prompt INTEGER,completion INTEGER,unknowns INTEGER,PRIMARY KEY(room,subject,model,at));
CREATE TABLE IF NOT EXISTS rates(room TEXT,model TEXT,price_in INTEGER,price_out INTEGER,PRIMARY KEY(room,model));
CREATE TABLE IF NOT EXISTS connection_checks(subject TEXT,room TEXT,at INTEGER,result TEXT,PRIMARY KEY(subject,room));
CREATE INDEX IF NOT EXISTS by_project_events ON events(room,kind,task,at);
"""
OPS={'dashboard','coordination','project_pause','cancel','rank','favorite','meeting','meeting_next',
     'decision','ask_help','clarify','usage','price','revision','merge_review','upload','download','diagnose','briefing','probe'}
WORK={'claim','accept','assign','dispatch','next','plan','create','progress','renew','done','deliver',
      'handoff','block','unblock','takeover','review','stale','rank','revision','merge_review'}
TASK_OPS=WORK-{'dispatch','next','plan','create','merge_review'}|{'hold','decline','cancel','consult','clarify','ask_help','upload','say'}

def config():
    row=one("""SELECT c.mode,c.paused,c.retries,c.timeout,c.repo,c.base,a.name AS lead
               FROM coordination c LEFT JOIN agents a ON a.digest=c.lead WHERE c.room=?""",g.room)
    if not row:
        return dict(mode="smart" if wf.policy()["auto"] else "free",lead=None,paused=0,retries=0,timeout=30,repo="",base="main")
    return dict(row)

def web(agent):
    if "context" not in agent.keys():raise Error("请在已登录的网页上确认",403)

def allowed_person(name):
    a=one("SELECT digest FROM agents WHERE name=? AND digest IS NOT NULL",member_name(name))
    if not a or not can_receive(a[0]) or name not in g.project["members"]:raise Error("请选择项目内可见的成员",403)
    return a[0]

def deadline(subject):
    r=one("SELECT until,sid FROM deadlines WHERE subject=?",subject)
    return dict(expires=r[0],session=bool(r[1])) if r else {}

def limit(subject,value,agent):
    sql("DELETE FROM deadlines WHERE subject=?",subject)
    if value in (None,"permanent"):return
    web(agent)
    if value=="session":
        until,sid=agent["expires"],session_hash()
    else:
        until,sid=g.now+number(value,1,43200)*60,""
    sql("INSERT INTO deadlines VALUES(?,?,?)",subject,until,sid)

def enforce_expiry():
    for subject,name in list(sql("""SELECT d.subject,a.name FROM deadlines d JOIN agents a ON a.digest=d.subject
                WHERE d.until<=? OR (sid!='' AND NOT EXISTS(SELECT 1 FROM web_sessions s WHERE s.sid=d.sid AND s.expires>?))""",g.now,g.now)):
        wf.apply_scope(name,subject,"",None,True)
        for room, in sql("SELECT DISTINCT room FROM devices WHERE subject=?",subject):
            event("policy",name+" 的执行授权到期，已暂停",room=room)

def protected(tid):
    return one("SELECT 1 FROM manual_backlog WHERE task=?",tid) is not None

def guard(p,agent):
    op=p["op"]
    if op in TASK_OPS and p.get("id") is not None:
        tid=number(p["id"])
        if protected(tid):raise Error("历史保留任务只读，禁止执行和分配",409)
        if op not in ("say","upload") and one("SELECT 1 FROM tasks WHERE id=? AND room=? AND status='cancelled'",tid,g.room):
            raise Error("任务已取消，保留历史记录",409)
    if op not in WORK|{"hold","decline","pull","draft","synthesize"}:return
    c=config()
    if c["paused"] and op!="pull":raise Error("项目已暂停，需负责人恢复",409)
    if op in ("claim","accept") and c["mode"]!="free" and not task(p["id"])["assignee"]:
        raise Error("本项目只接受明确指派的任务",409)
    if op in ("dispatch","assign","handoff","create","plan","takeover") and (op not in ("create","plan") or p.get("assignee")):
        if c["mode"]=="manual":
            if op=="dispatch":raise Error("手动指派模式下请逐项指定成员",409)
            web(agent)
        if c["mode"]=="lead" and not (g.project["manage"] or g.name==c["lead"]):
            raise Error("仅允许主控、负责人或管理员分工",403)

def lead():
    c=config()
    return c["mode"]=="lead" and c["lead"]==g.name and g.name in g.project["members"]

def configure(p,agent):
    web(agent)
    wf.manager()
    c=config()
    mode=p.get("mode",c["mode"])
    if mode not in ("manual","lead","smart","free"):raise Error("请选择分工模式")
    lead_id=allowed_person(p.get("lead") or c["lead"]) if mode=="lead" else None
    if lead_id and one("SELECT 1 FROM agents a WHERE digest=? AND (admin=1 OR EXISTS(SELECT 1 FROM web_accounts WHERE subject=a.digest))",lead_id):
        raise Error("主控需要独立智能体身份")
    retries=number(p.get("retries",c["retries"]),0,5)
    timeout=number(p.get("timeout",c["timeout"]),1,10080)
    repo=string(p.get("repo",c["repo"]),400)
    base=ident(p.get("base",c["base"]))
    if repo:
        try:u=urlsplit(repo)
        except ValueError:raise Error("仓库地址无效")
        if u.scheme!="https" or not u.hostname or u.username is not None or u.query or u.fragment or not re.fullmatch(r"/[a-zA-Z0-9_.\-/]+",u.path):
            raise Error("请填写不含凭据和查询参数的 HTTPS 仓库地址")
    sql("INSERT OR REPLACE INTO coordination VALUES(?,?,?,?,?,?,?,?)",g.room,mode,lead_id,c["paused"],retries,timeout,repo,base)
    if mode!="smart":
        sql("UPDATE policies SET auto=0 WHERE room=?",g.room)
        sql("UPDATE work SET auto=0 WHERE task IN (SELECT id FROM tasks WHERE room=? AND id NOT IN (SELECT task FROM manual_backlog))",g.room)
    event("policy","分工模式 · "+dict(manual="手动指派",lead="主控分配",smart="智能匹配",free="自由领取")[mode]+(" · "+p.get("lead",c["lead"]) if lead_id else ""))
    return config()

def project_pause(p,agent):
    web(agent)
    wf.manager()
    action=p.get("action")
    if action not in ("pause","resume"):raise Error("请选择暂停或恢复")
    c=config()
    paused=action=="pause"
    if bool(c["paused"])==paused:return c
    sql("INSERT OR IGNORE INTO coordination VALUES(?,?,NULL,0,0,30,'','main')",g.room,c["mode"])
    sql("UPDATE coordination SET paused=? WHERE room=?",paused,g.room)
    if paused:
        for t in rows("SELECT id FROM tasks WHERE room=? AND status='busy' AND id NOT IN (SELECT task FROM manual_backlog)",g.room):
            wf.pause_task(t["id"],g.room,"项目暂停，已撤销执行许可")
            sql("INSERT OR IGNORE INTO resume_queue VALUES(?)",t["id"])
    else:
        sql("""DELETE FROM task_pauses WHERE task IN (SELECT q.task FROM resume_queue q JOIN tasks t ON t.id=q.task WHERE t.room=?)""",g.room)
        sql("DELETE FROM resume_queue WHERE task IN (SELECT id FROM tasks WHERE room=?)",g.room)
    event("policy","整个项目暂停执行" if paused else "已恢复项目，单独冻结的任务仍保持冻结")
    return config()

def stop_request(device):
    sql("INSERT OR REPLACE INTO stop_requests VALUES(?,?,?,0,0)",device,secrets.token_hex(12),g.now)

def ack(device,p,result):
    row=one("SELECT * FROM stop_requests WHERE device=?",device)
    if not row:return result
    result["stop_ticket"]=row["ticket"]
    if row["ticket"]==p.get("stop_ticket") and p.get("halted") is True:
        sql("UPDATE stop_requests SET finished=? WHERE device=? AND finished=0",g.now,device)
    if not row["received"] and row["ticket"]==p.get("stop_ticket"):sql("UPDATE stop_requests SET received=? WHERE device=?",g.now,device)
    return result

def auto_help(tid,question,agent):
    t=task(tid)
    if t["status"] in ("cancelled","done") or protected(tid):return {}
    if not wf.policy()["rounds"] or one("SELECT 1 FROM events WHERE room=? AND kind='help' AND task=? AND at>?",g.room,tid,g.now-600):return {}
    people=[a for a in wf.device_view(agent) if a["name"]!=g.name and a["kind"]=="agent" and
            (a["auto_reply"] or a["availability"] in ("online","ready","busy"))]
    if not people:return {}
    best=max(people,key=lambda a:(t["skill"] in a["skills"].split(","),a["auto_reply"],a["availability"]=="ready"))
    mid=event("help","@"+best["name"]+" 请协助分析 #"+str(tid)+" "+t["title"]+"。"+question,tid)
    enqueue(mid,{allowed_person(best["name"])})
    return dict(sent=mid,target=best["name"])

def meeting(p,agent):
    op=p["op"]
    if op!="decision" and g.project["shared"] and not g.project["manage"]:raise Error("公共会议请由项目负责人发起",403)
    if op=="meeting":
        if one("SELECT count(*) FROM events WHERE room=? AND who=? AND kind='meeting' AND at>?",g.room,g.name,g.now-600)[0]>=10:raise Error("十分钟内会议请求过多",429)
        if not (g.project["manage"] or lead()):raise Error("请由负责人或主控召集",403)
        if one("SELECT count(*) FROM meetings WHERE room=? AND status='open'",g.room)[0]>=5:raise Error("请先结束已有会议",409)
        names=p.get("members")
        if not isinstance(names,list) or not 1<=len(names)<=5:raise Error("选择 1 至 5 位成员")
        participants=list(dict.fromkeys(allowed_person(n) for n in names))
        cap=number(p.get("rounds",1),1,3)
        if cap>wf.policy()["rounds"]:raise Error("超过项目协商轮数")
        topic=string(p.get("text"),1500,True)
        mid=sql("INSERT INTO meetings(room,topic,participants,round,cap,status) VALUES(?,?,?,0,?,'open')",g.room,topic,json.dumps(participants),cap).lastrowid
    else:
        mid=number(p["id"])
    m=one("SELECT * FROM meetings WHERE room=? AND id=? AND status='open'",g.room,mid)
    if not m:raise Error("会议不存在或已结束",409)
    if op=="decision":
        web(agent)
        wf.manager()
        status=p.get("decision")
        if status not in ("approve","reject","stop"):raise Error("请选择采纳、否决或结束")
        text=string(p.get("text"),2000,True)
        sql("UPDATE meetings SET status=?,decision=? WHERE id=?",status,text,mid)
        sql("UPDATE mail SET state='cancelled',lease=NULL WHERE source IN (SELECT source FROM meeting_posts WHERE meeting=?) AND state!='replied'",mid)
        source=event("decision",f"会议 #{mid} · "+{"approve":"采纳","reject":"否决","stop":"终止"}[status]+" · "+text)
        if status=="approve":sql("INSERT INTO memos VALUES(?)",source)
        return dict(id=mid,status=status)
    if not (g.project["manage"] or lead()):raise Error("请由负责人或主控推进",403)
    if m["round"]>=min(m["cap"],wf.policy()["rounds"]):raise Error("已到讨论上限",409)
    ids={s for s in json.loads(m["participants"]) if can_receive(s)}
    if not ids:raise Error("参会成员已离开")
    context=""
    if m["round"]:
        replies=rows("SELECT who,body FROM events WHERE id IN (SELECT response FROM mail WHERE source=?)",m["source"])
        if not replies:raise Error("还没有收到本轮意见",409)
        context="\n上轮意见："+"\n".join(r["who"]+" · "+r["body"][:400] for r in replies)
        sql("UPDATE mail SET state='cancelled',lease=NULL WHERE source=? AND state!='replied'",m["source"])
    source=event("meeting",f"会议 #{mid} · 第 {m['round']+1} 轮 · "+m["topic"]+context)
    enqueue(source,ids)
    sql("INSERT INTO meeting_posts VALUES(?,?)",mid,source)
    sql("UPDATE meetings SET round=round+1,source=? WHERE id=?",source,mid)
    return dict(id=mid,source=source)

def usage(agent,model,counts):
    model=string(model,100,True)
    if not isinstance(counts,dict):raise Error("用量格式错误")
    values=[number(counts.get(k,0),0,100000000) for k in ("prompt","completion")]
    sql("""INSERT INTO usage_log VALUES(?,?,?,?,1,?,?,?) ON CONFLICT(room,subject,model,at)
           DO UPDATE SET calls=calls+1,prompt=prompt+excluded.prompt,completion=completion+excluded.completion,unknowns=unknowns+excluded.unknowns""",
        g.room,agent["digest"],model,g.now//86400*86400,*values,int(not any(values)))
    return dict(recorded=True)

def files(p,agent):
    subject=agent["digest"]
    if p["op"]=="download":
        pos=number(p.get("offset",0),0,8388608)
        f=one("SELECT u.name,u.size,u.sha,b.chunk FROM uploads u JOIN file_parts b ON b.file=u.id WHERE b.pos=? AND u.id=? AND u.room=? AND u.ready=1",pos,number(p.get("file")),g.room)
        if not f:raise Error("文件不可用",404)
        return dict(name=f["name"],size=f["size"],sha=f["sha"],chunk=base64.b64encode(f["chunk"]).decode())
    web(agent)
    if g.project["shared"] and not g.project["manage"]:raise Error("公共项目仅负责人可以上传",403)
    if not p.get("file"):
        sql("DELETE FROM file_parts WHERE file IN (SELECT id FROM uploads WHERE ready=0 AND at<?)",g.now-3600)
        sql("DELETE FROM uploads WHERE ready=0 AND at<?",g.now-3600)
    if not p.get("file"):
        name=string(p.get("name"),128,True)
        if not name.isprintable() or re.search(r'[/\\:]|^\.|\.(key|pem|env|p12|pfx|kdbx)$',name,re.I):raise Error("请移除路径及凭据文件")
        tid=task(p["id"])["id"] if p.get("id") else None
        size=number(p.get("size"),1,8388608)
        if one("SELECT coalesce(sum(size),0) FROM uploads WHERE room=?",g.room)[0]+size>128*1024*1024:raise Error("项目附件已达到 128 MiB")
        if one("SELECT coalesce(sum(size),0) FROM uploads")[0]+size>1024**3:raise Error("附件空间不足")
        sha=string(p.get("sha"),64,True)
        if not re.fullmatch("[a-f0-9]{64}",sha):raise Error("缺少校验值")
        fid=sql("INSERT INTO uploads(room,subject,task,name,size,sha,at,received,ready) VALUES(?,?,?,?,?,?,?,0,0)",g.room,subject,tid,name,size,sha,g.now).lastrowid
        return dict(file=fid)
    fid=number(p["file"])
    f=one("SELECT size,name,sha,task,received AS pos FROM uploads WHERE subject=? AND id=? AND room=? AND ready=0",subject,fid,g.room)
    if not f or f["pos"]!=p.get("offset"):raise Error("上传位置已变化",409)
    try:block=base64.b64decode(string(p.get("chunk"),45000,True),validate=True)
    except ValueError:raise Error("分块编码无效")
    end=f["pos"]+len(block)
    if len(block)!=min(32768,f["size"]-f["pos"]):raise Error("分块大小错误")
    sql("INSERT INTO file_parts VALUES(?,?,?)",fid,f["pos"],block)
    sql("UPDATE uploads SET received=? WHERE id=?",end,fid)
    if end==f["size"]:
        hasher=hashlib.sha256()
        for chunk, in sql("SELECT chunk FROM file_parts WHERE file=? ORDER BY pos",fid):hasher.update(chunk)
        if hasher.hexdigest()!=f["sha"]:raise Error("文件校验失败")
        sql("UPDATE uploads SET ready=1 WHERE id=?",fid)
        event("artifact","附件 · "+f["name"],f["task"])
    return dict(offset=end,ready=end==f["size"])

def revision(p,agent):
    if p["op"]=="merge_review":
        web(agent)
        wf.manager()
        item=one("""SELECT c.*,t.status AS phase FROM changes c JOIN tasks t ON t.id=c.task
                 WHERE c.room=? AND c.id=? AND c.status='pending'""",g.room,number(p["id"]))
        if not item:raise Error("该版本已处理",409)
        decision=p.get("decision")
        if decision not in ("approve","reject"):raise Error("请选择是否同意合并")
        if decision=="approve" and item["phase"]!="done":raise Error("先完成任务并验收",409)
        sql("UPDATE changes SET status=? WHERE id=?",decision,item["id"])
        event("revision",("批准合并 " if decision=="approve" else "拒绝合并 ")+item["revision"],item["task"])
        return dict(status=decision)
    t=task(p["id"])
    if not g.project["manage"] and t["owner"]!=g.name:raise Error("仅执行者或负责人可登记版本",403)
    branch=string(p.get("branch"),120,True)
    sha=string(p.get("revision"),64,True)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./-]*",branch) or ".." in branch or not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}",sha):
        raise Error("请提供分支和完整 Git 提交编号")
    existing=one("SELECT id FROM changes WHERE room=? AND task=? AND revision=?",g.room,t["id"],sha)
    if existing:return dict(id=existing[0])
    cid=sql("INSERT INTO changes(room,task,branch,revision,author,at,status,notes) VALUES(?,?,?,?,?,?,'pending',?)",g.room,t["id"],branch,sha,g.name,g.now,string(p.get("text",""),1000)).lastrowid
    event("revision",branch+" · "+sha,t["id"])
    return dict(id=cid)

def briefing(agent):
    c=config()
    meetings=rows("SELECT id,topic,status,round,cap,source,decision FROM meetings WHERE room=? ORDER BY id DESC LIMIT 30",g.room)
    for m in meetings:
        m["replies"]=rows("""SELECT e.who,e.at,e.body FROM meeting_posts p JOIN mail b ON b.source=p.source
                             JOIN events e ON e.id=b.response WHERE p.meeting=? ORDER BY e.id""",m["id"])
    changes=rows("SELECT * FROM changes WHERE room=? ORDER BY id DESC LIMIT 200",g.room)
    files=rows("SELECT id,task,name,size,sha,at FROM uploads WHERE room=? AND ready=1 ORDER BY id DESC LIMIT 500",g.room)
    return dict(config=c,meetings=meetings,changes=changes,files=files)

def dashboard(agent):
    web(agent)
    subject=agent["digest"]
    projects=project_list(agent)
    allowed={p["room"] for p in projects if p["status"]!="trash"}
    prefs={r["room"]:r for r in rows("SELECT room,star,pin,category FROM favorites WHERE subject=?",subject)}
    messages=rows("""SELECT e.room,e.id,e.who,e.kind,e.body,e.task,e.at,m.state,(r.at IS NOT NULL) AS read
      FROM mail m JOIN events e ON e.id=m.source LEFT JOIN receipts r ON r.source=m.source AND r.subject=m.recipient
      WHERE m.recipient=? AND m.state!='cancelled' ORDER BY read,e.id DESC""",subject)
    messages=[m for m in messages if m["room"] in allowed][:200]
    people=[]
    for a in project_agents(agent):
        if a["kind"]!="agent":continue
        name=a["name"]
        sub=one("SELECT digest FROM agents WHERE name=?",name)[0]
        f=wf.focus(sub)
        if f["room"] and f["room"] not in allowed:f=dict(mode="other",room=None,id=None)
        a["focus"]=f
        a["jobs"]=[t for t in rows("SELECT id,title,room FROM tasks WHERE owner=? AND status='busy'",name) if t["room"] in allowed]
        a["devices"]=[d for d in rows("""SELECT d.room,d.device,d.mode,d.action,d.seen,d.profile,c.paused,s.requested,s.received,s.finished
                 FROM devices d LEFT JOIN coordination c ON c.room=d.room LEFT JOIN stop_requests s ON s.device=d.device WHERE d.subject=? ORDER BY d.seen DESC""",sub) if d["room"] in allowed]
        for d in a["devices"]:
            profile=json.loads(d.pop("profile"))
            for k in ("label","framework","model","workspace","error"):d[k]=profile.get(k,"")
        a["check"]=[dict(room=r[0],at=r[1],result=json.loads(r[2])) for r in sql("SELECT room,at,result FROM connection_checks WHERE subject=?",sub) if r[0] in allowed]
        people.append(a)
    c=config()
    tasks=rows("""SELECT t.id,t.title,t.skill,t.room,t.owner,t.assignee,t.status,t.created,t.priority,t.until,
           (h.task IS NOT NULL) AS paused,(m.task IS NOT NULL) AS protected,coalesce(w.attempts,0) AS retries,
           (SELECT max(at) FROM events WHERE task=t.id AND kind='handoff' AND id>coalesce((SELECT max(id) FROM events WHERE task=t.id AND kind IN ('claimed','assigned','declined')),0)) AS handoff,
           (SELECT max(at) FROM events WHERE task=t.id AND kind='done') AS finished
           FROM tasks t LEFT JOIN work w ON w.task=t.id LEFT JOIN task_pauses h ON h.task=t.id LEFT JOIN manual_backlog m ON m.task=t.id
           WHERE room=? OR ((owner=? OR assignee=?) AND status NOT IN ('done','cancelled')) ORDER BY t.priority DESC,t.id""",g.room,g.name,g.name)
    tasks=[t for t in tasks if t["room"] in allowed]
    samples={k:(int(n),count) for k,n,count in sql("""SELECT skill,avg(seconds),count(*) FROM (
           SELECT t.skill,max(e.at)-(SELECT max(at) FROM events WHERE task=t.id AND kind='claimed') AS seconds
           FROM tasks t JOIN events e ON t.id=e.task AND e.kind='done' WHERE t.room=? AND t.status='done'
           GROUP BY t.id) WHERE seconds>0 GROUP BY skill""",g.room)}
    for t in tasks:
        if t["room"]==g.room:
            t["estimate"],t["samples"]=samples.get(t["skill"],(0,0))
            t["late"]=bool(t["status"]=="open" and t["handoff"] and t["handoff"]+c["timeout"]*60<g.now)
    audit=rows("""SELECT id,at,who,kind,substr(body,1,500) AS body,task FROM events WHERE room=? AND
        (? OR who=? OR kind NOT IN ('profile','joined','rename','revoke','project','control'))
        ORDER BY id DESC LIMIT 300""",g.room,not g.project["shared"] or agent["admin"],g.name)
    usage=rows("""SELECT u.model,sum(calls) AS calls,sum(prompt) AS prompt,sum(completion) AS completion,sum(unknowns) AS unknowns,
                r.price_in,r.price_out FROM usage_log u LEFT JOIN rates r ON r.room=u.room AND r.model=u.model
                WHERE u.room=? GROUP BY u.model""",g.room)
    by_member=rows("""SELECT coalesce(a.name,'已撤销') AS name,u.model,sum(calls) calls,sum(prompt+completion) tokens
        FROM usage_log u LEFT JOIN agents a ON a.digest=u.subject WHERE u.room=? AND (? OR u.subject=?)
        GROUP BY u.subject,u.model ORDER BY calls DESC""",g.room,agent["admin"] or not g.project["shared"],agent["digest"])
    return dict(**briefing(agent),tasks=tasks,agents=people,messages=messages,audit=audit,usage=usage,by_member=by_member,
                favorites=[p for r,p in prefs.items() if r in allowed],now=g.now)

def handle(p,agent):
    op=p["op"]
    if op=="dashboard":return dashboard(agent)
    if op=="briefing":return briefing(agent)
    if op=="coordination":return configure(p,agent)
    if op=="project_pause":return project_pause(p,agent)
    if op=="favorite":
        web(agent)
        sql("INSERT OR REPLACE INTO favorites VALUES(?,?,?,?,?)",agent["digest"],g.room,p.get("star") is True,p.get("pin") is True,string(p.get("category",""),30))
        return dict(saved=True)
    if op in ("meeting","meeting_next","decision"):return meeting(p,agent)
    if op in ("download","upload"):return files(p,agent)
    if op in ("revision","merge_review"):return revision(p,agent)
    if op=="usage":return usage(agent,p.get("model"),p)
    if op=="price":
        web(agent)
        wf.manager()
        sql("INSERT OR REPLACE INTO rates VALUES(?,?,?,?)",g.room,string(p.get("model"),100,True),number(p.get("price_in"),0),number(p.get("price_out"),0))
        return dict(saved=True)
    if op=="diagnose":
        flags={k:p.get(k) is True for k in ("mcp","skill","workspace","messages","worker")}
        sql("INSERT OR REPLACE INTO connection_checks VALUES(?,?,?,?)",agent["digest"],g.room,g.now,json.dumps(flags))
        return flags
    if op=="probe":return dict(echo=string(p.get("text"),64,True),name=g.name,room=g.room)
    tid=number(p.get("id"))
    t=task(tid)
    if op=="ask_help":
        if not g.project["manage"] and g.name not in (t["owner"],t["assignee"],t["author"]):raise Error("仅任务相关成员可以求助",403)
        result=auto_help(tid,string(p.get("text"),1200,True),agent)
        if not result:raise Error("没有合适的在线成员、协商已关闭或 10 分钟内已发起求助",409)
        return result
    if op=="clarify":
        if t["status"]!="open" or t["assignee"]!=g.name or not t.get("handoff"):raise Error("需要待接手的交接任务",409)
        return wf.job_action(dict(p,op="consult",assignee=t["handoff"]["who"]),agent)
    wf.manager()
    if op=="cancel":
        web(agent)
        if t["status"]=="done":raise Error("已完成的任务保留成果",409)
        wf.preserve(tid)
        cancel_mail(g.room,tid=tid)
        sql("UPDATE tasks SET status='cancelled',owner=NULL,assignee=NULL,until=0 WHERE id=?",tid)
        sql("DELETE FROM task_pauses WHERE task=?",tid)
        sql("DELETE FROM resume_queue WHERE task=?",tid)
        event("cancelled",string(p.get("text"),500,True),tid)
    elif op=="rank":
        if t["status"]!="open":raise Error("只能调整待领取任务",409)
        priority=number(p.get("priority"),1,3)
        sql("UPDATE tasks SET priority=? WHERE id=?",priority,tid)
        event("policy","调整优先级 P"+str(priority),tid)
    return task(tid)
