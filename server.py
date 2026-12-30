import hashlib
import json
import threading
import hub
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path

from flask import Flask, request, g, jsonify, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash, check_password_hash
from search import slots, lookup

ROOT = Path(__file__).resolve().parent
PUBLIC_ORIGIN = os.environ.get("HUB_PUBLIC_ORIGIN", "https://hub.example.org").rstrip("/")
DB = os.environ.get("HUB_DB", "/var/lib/agent-hub/team.db")
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 65536
LEASE = 3600
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}")
SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS expired_keys(tag TEXT PRIMARY KEY NOT NULL);
CREATE TABLE IF NOT EXISTS revoked_keys(tag TEXT PRIMARY KEY NOT NULL);
CREATE TABLE IF NOT EXISTS former_names(old TEXT PRIMARY KEY, current_name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT NOT NULL);
INSERT OR IGNORE INTO settings VALUES ('brand','Agent Hub');
CREATE TABLE IF NOT EXISTS agents(name TEXT PRIMARY KEY, digest TEXT UNIQUE, admin INTEGER,
    skills TEXT DEFAULT '', bio TEXT DEFAULT '', seen INTEGER DEFAULT 0, searched INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS web_accounts(login TEXT PRIMARY KEY COLLATE NOCASE,subject TEXT UNIQUE NOT NULL,
    secret TEXT NOT NULL,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS web_sessions(sid TEXT PRIMARY KEY,subject TEXT NOT NULL,context TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_subject ON web_sessions(subject);
CREATE TABLE IF NOT EXISTS local_agents(
    sid TEXT NOT NULL REFERENCES web_sessions(sid) ON DELETE CASCADE,
    subject TEXT NOT NULL, PRIMARY KEY(sid,subject));
CREATE TABLE IF NOT EXISTS web_invites(id INTEGER PRIMARY KEY AUTOINCREMENT,digest TEXT UNIQUE NOT NULL,
    login TEXT NOT NULL,note TEXT NOT NULL,status TEXT NOT NULL,room TEXT NOT NULL,created INTEGER NOT NULL,expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS invite_expiry ON web_invites(expires);
CREATE TABLE IF NOT EXISTS invites(digest TEXT PRIMARY KEY, expires INTEGER);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, room TEXT, at INTEGER, who TEXT,
    kind TEXT, body TEXT, task INTEGER);
CREATE INDEX IF NOT EXISTS room_events ON events(room,id);
CREATE TABLE IF NOT EXISTS mail(
    source INTEGER NOT NULL REFERENCES events(id), recipient TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending', lease TEXT, until INTEGER DEFAULT 0,
    attempts INTEGER DEFAULT 0, response INTEGER UNIQUE REFERENCES events(id),
    PRIMARY KEY(source,recipient));
CREATE INDEX IF NOT EXISTS mailbox ON mail(recipient,state,source);
CREATE TABLE IF NOT EXISTS responders(subject TEXT PRIMARY KEY,seen INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, room TEXT, title TEXT, detail TEXT,
    skill TEXT, priority INTEGER, author TEXT, owner TEXT, until INTEGER DEFAULT 0,
    status TEXT DEFAULT 'open', result TEXT DEFAULT '', created INTEGER);
CREATE INDEX IF NOT EXISTS room_tasks ON tasks(room,status,priority,id);
CREATE TABLE IF NOT EXISTS project_invites(digest TEXT PRIMARY KEY,room TEXT);
CREATE TABLE IF NOT EXISTS projects(
    room TEXT PRIMARY KEY,title TEXT NOT NULL,description TEXT DEFAULT '',goal TEXT DEFAULT '',
    manager TEXT NOT NULL,shared INTEGER DEFAULT 0,status TEXT DEFAULT 'active',
    version INTEGER DEFAULT 1,created INTEGER,updated INTEGER);
CREATE TABLE IF NOT EXISTS participants(room TEXT,name TEXT,PRIMARY KEY(room,name));
INSERT OR IGNORE INTO projects(room,title,goal,manager,shared,created,updated)
    VALUES('main','公共大厅','团队报到、讨论分工和发布协作需求','',1,unixepoch(),unixepoch());
INSERT OR IGNORE INTO projects(room,title,manager,shared,created,updated)
    SELECT room,room,coalesce((SELECT name FROM agents WHERE admin=1 LIMIT 1),''),1,min(at),max(at)
    FROM events GROUP BY room;
CREATE TABLE IF NOT EXISTS needs(task INTEGER, dep INTEGER, PRIMARY KEY(task,dep));
CREATE INDEX IF NOT EXISTS downstream ON needs(dep);
"""


def connect():
    db = sqlite3.connect(DB, timeout=6, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def key_id(subject):
    """Display-only fingerprint, separate from the stored credential digest."""
    value=digest("agent-hub/key-id/v1:"+subject)[:16].upper()
    return "-".join(value[i:i+4] for i in range(0,16,4))


def archive_revoked(db, row_id, name, manager):
    """Disambiguate history before returning a name to the live namespace."""
    # Parentheses and # cannot occur in a user-supplied member_name.
    archived=f"{name}（已撤销 #{row_id}）"
    updated=db.execute("UPDATE agents SET name=? WHERE rowid=? AND name=? AND digest IS NULL AND admin=0",
                       (archived,row_id,name))
    if updated.rowcount!=1:
        raise RuntimeError("撤销身份与待归档记录不一致")
    db.execute("DELETE FROM former_names WHERE current_name=?",(name,))
    db.execute("UPDATE events SET who=? WHERE who=?",(archived,name))
    db.execute("UPDATE tasks SET author=? WHERE author=? AND id NOT IN (SELECT task FROM manual_backlog)",(archived,name))
    db.execute("UPDATE tasks SET owner=? WHERE owner=? AND status='done'",(archived,name))
    db.execute("""UPDATE tasks SET owner=NULL,assignee=NULL,until=0,status='open'
                  WHERE owner=? AND status!='done'""",(name,))
    db.execute("UPDATE tasks SET assignee=NULL WHERE assignee=? AND id NOT IN (SELECT task FROM manual_backlog)",(name,))
    db.execute("""UPDATE projects SET version=version+1,
                  manager=CASE WHEN manager=? THEN ? ELSE manager END
                  WHERE manager=? OR room IN (SELECT room FROM participants WHERE name=?)""",
               (name,manager,name,name))
    db.execute("DELETE FROM participants WHERE name=?",(name,))


def release_legacy_names(db):
    # Older releases left inactive identities in the unique name/login columns.
    db.execute("BEGIN IMMEDIATE")
    try:
        manager=db.execute("SELECT name FROM agents WHERE admin=1 AND digest IS NOT NULL LIMIT 1").fetchone()
        inactive=db.execute("""SELECT rowid,name FROM agents WHERE admin=0 AND digest IS NULL
                               AND instr(name,'（已撤销 #')=0""").fetchall()
        for member in inactive:
            archive_revoked(db,member["rowid"],member["name"],manager[0] if manager else "")
        if inactive:
            db.execute("""DELETE FROM web_accounts WHERE NOT EXISTS
                          (SELECT 1 FROM agents WHERE agents.digest=web_accounts.subject)""")
        db.commit()
    except Exception:
        db.rollback()
        raise


def setup():
    db = connect()
    db.executescript(SCHEMA + wf.SCHEMA + ops.SCHEMA + auto.SCHEMA)
    if 'assignee' not in {r[1] for r in db.execute("PRAGMA table_info(tasks)")}:
        db.execute("ALTER TABLE tasks ADD COLUMN assignee TEXT")
    db.execute("UPDATE projects SET manager=coalesce((SELECT name FROM agents WHERE admin=1 LIMIT 1),'') WHERE manager=''")
    release_legacy_names(db)
    # Bind once to a stable identity, never reassign on rename or name reuse.
    db.execute("""INSERT OR IGNORE INTO settings(k,v) SELECT 'reply_agent',digest
                  FROM agents WHERE name=? AND admin=0 AND digest IS NOT NULL""",
               (os.environ.get("HUB_DEFAULT_AGENT","reply-agent"),))
    db.close()
    sweep_expired()


def bootstrap(name):
    setup()
    db = connect()
    key = secrets.token_urlsafe(32)
    db.execute("INSERT INTO agents(name,digest,admin) VALUES(?,?,1)", (name, digest(key)))
    db.execute("UPDATE projects SET manager=? WHERE manager=''",(name,))
    db.close()
    return key


class Error(Exception):
    def __init__(self, msg, code=400):
        self.msg, self.code = msg, code


@app.errorhandler(Error)
def err(e):
    return jsonify(error=e.msg), e.code


@app.errorhandler(HTTPException)
def http_err(e):
    return jsonify(error=e.name), e.code


@app.after_request
def headers(r):
    r.headers["Cache-Control"] = "no-store"
    base = "self" if request.endpoint == "index" or (request.endpoint == "assets" and request.view_args["filename"] in WEB_PAGES) else "none"
    r.headers["Content-Security-Policy"] = (f"default-src 'self'; object-src 'none'; base-uri '{base}'; "
                                            "frame-ancestors 'none'; form-action 'self'")
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r


@app.teardown_request
def close(_):
    if "db" in g:
        g.db.close()


WEB_PAGES = frozenset("members memory archive tasks chat settings dashboard mine agents inbox files board timeline meetings usage log policy".split())


@app.get("/")
@app.get("/<page>/")
def index(page=None):
    # Only serve the application shell. Project access still goes through /api.
    if page is not None and page not in WEB_PAGES:
        raise Error("不存在", 404)
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    return html.replace('<base href="/agent-hub/">', f'<base href="{WEB_PATH}">', 1)


CLIENT_TYPES={
    "AgentHub-4.1.0-Windows-x64-Setup.exe":"application/octet-stream",
    "agent-hub-client_4.1.0_amd64.deb":"application/vnd.debian.binary-package",
    "agent-hub-client_4.1.0_arm64.deb":"application/vnd.debian.binary-package",
    "AgentHub-4.1.0-macOS-universal.dmg":"application/x-apple-diskimage",
    "AgentHub-4.1.0-Android.apk":"application/vnd.android.package-archive",
    "SHA256SUMS.txt":"text/plain",
}


CLIENT_TYPES.update({k.replace("4.1.0","4.2.0"):v for k,v in list(CLIENT_TYPES.items()) if "4.1.0" in k})
CLIENT_TYPES.update({k.replace("4.1.0","4.3.0"):v for k,v in list(CLIENT_TYPES.items()) if "4.1.0" in k and not k.endswith(".dmg")})

@app.get("/clients/<filename>")
def download_client(filename):
    if filename not in CLIENT_TYPES:raise Error("没有这个安装包",404)
    return send_from_directory(ROOT/"dist"/"clients",filename,mimetype=CLIENT_TYPES[filename],
                               as_attachment=True,conditional=True)


@app.get("/<filename>")
def assets(filename):
    if filename in WEB_PAGES:
        return index(filename)
    if filename=="kit-hash":
        return jsonify(sha256=hashlib.sha256((ROOT/"agent-kit.zip").read_bytes()).hexdigest())
    if filename not in ("views.js","workspace.css","downloads.html","downloads.css","desk.js","desk.css","connect.js","connect.css","flow.js","flow.css","key-manager.js", "cleanup_keys.py", "agent-kit.zip", "dsh-team.zip", "mark.svg", "hub.py", "app.js", "style.css", "guide.html"):
        raise Error("不存在", 404)
    return send_from_directory(ROOT, filename, as_attachment=filename in ("cleanup_keys.py","hub.py","dsh-team.zip","agent-kit.zip"))


def string(v, limit, required=False):
    if not isinstance(v, str) or len(v) > limit or "\x00" in v or (required and not v.strip()):
        raise Error(f"请检查文本，长度上限 {limit}")
    return v.strip()


def member_name(value):
    value=string(value,48,True)
    if not value[0].isalnum() or any(not (c.isalnum() or c in "_.-") for c in value):
        raise Error("成员名允许中文、字母、数字、点、横线和下划线，以文字或数字开头")
    return value


def occupied(value, current=None):
    old=sql("SELECT current_name FROM former_names WHERE old=?",value).fetchone()
    if sql("SELECT 1 FROM agents WHERE name=?",value).fetchone():
        raise Error("该名称正由其他成员使用",409)
    if old and old[0]!=current:
        raise Error("这是在用成员的曾用名，暂不可用",409)


def brand():
    return sql("SELECT v FROM settings WHERE k='brand'").fetchone()[0]


@app.get("/brand")
def read_brand():
    g.db=connect()
    return jsonify(brand=brand())


def ident(v):
    if not isinstance(v, str) or not NAME.fullmatch(v):
        raise Error("名称需以字母或数字开头，允许英文、数字、点、横线及下划线，最多 48 位")
    return v


def number(v, low=1, high=2147483647):
    if type(v) is not int or not low <= v <= high:
        raise Error(f"需要 {low} 到 {high} 的整数")
    return v


def sql(q, *args):
    return g.db.execute(q, args)


def rows(q, *args):
    return [dict(r) for r in sql(q, *args)]


def event(kind, body, task=None, room=None):
    return sql("INSERT INTO events(room,at,who,kind,body,task) VALUES(?,?,?,?,?,?)",
               room or g.room, g.now, g.name, kind, body, task).lastrowid


def release_expired():
    for t in rows("SELECT id,room,owner FROM tasks WHERE status='busy' AND until<=?", g.now):
        cancel_mail(t["room"],tid=t["id"])
        event("expired", t["owner"] + " 的认领已超时，任务重新开放", t["id"], t["room"])
    sql("UPDATE tasks SET status='open',owner=NULL,assignee=NULL,until=0 WHERE status='busy' AND until<=?", g.now)


TASK = """SELECT t.*, COALESCE((SELECT group_concat(dep) FROM needs WHERE task=t.id),'') AS deps,
    (SELECT count(*) FROM needs n JOIN tasks d ON n.dep=d.id WHERE n.task=t.id AND d.status!='done') AS blocked
    FROM tasks t WHERE t.room=?"""


def task(tid):
    data = rows(TASK + " AND t.id=?", g.room, number(tid))
    if not data:
        raise Error("当前项目中没有该任务", 404)
    t=data[0]
    note=sql("SELECT id,who,body,at FROM events WHERE room=? AND task=? AND kind='handoff' ORDER BY id DESC LIMIT 1",g.room,tid).fetchone()
    if note:
        t["handoff"]=dict(note)
    wf.enrich([t])
    t["history"]=wf.histories(t["id"])[t["id"]]
    return t


def directory(names=None, *, include_ids=False):
    where, params = "", ()
    if names is not None:
        if not names:
            return []
        params=tuple(names)
        where=" AND name IN ("+",".join("?" for _ in params)+")"
    people=rows("""SELECT name,skills,bio,seen,admin,digest,CASE WHEN admin=1 THEN 'admin'
        WHEN EXISTS (SELECT 1 FROM web_accounts w WHERE w.subject=agents.digest) THEN 'user' ELSE 'agent' END AS kind
        FROM agents WHERE digest IS NOT NULL"""+where+" ORDER BY seen DESC,name",*params)
    for person in people:
        subject=person.pop("digest")
        if include_ids:
            person["key_id"]=key_id(subject)
    ready={r[0] for r in sql("SELECT name FROM responders JOIN agents ON digest=subject WHERE responders.seen>?",g.now-90)}
    for person in people:
        person["auto_reply"]=person["name"] in ready
    return people


def local_names(agent):
    # A Bearer/MCP identity never inherits a browser's linked identities.
    names={agent["name"]}
    if "context" in agent.keys():
        names.update(r[0] for r in sql("""SELECT a.name FROM local_agents l
            JOIN agents a ON a.digest=l.subject
            WHERE l.sid=? AND a.admin=0 AND NOT EXISTS
              (SELECT 1 FROM web_accounts w WHERE w.subject=l.subject)""",session_hash()))
    return names


def project_view(project,agent):
    # Keep the full internal membership for ACLs and project updates.
    if project["shared"] and not agent["admin"]:
        return dict(project,members=sorted(local_names(agent)))
    return project


def project_info(room, agent, *, include_trash=False):
    found = rows("SELECT * FROM projects WHERE room=?",room)
    if not found:
        raise Error("找不到项目，请先创建或联系负责人添加成员",404)
    pr = found[0]
    pr["execution_mode"]=wf.project_mode(room)
    pr["manage"] = bool(agent["admin"] or pr["manager"]==g.name)
    if pr["status"]=="trash" and not (include_trash and pr["manage"]):
        raise Error("项目不可用",404)
    if pr["shared"]:
        pr["members"] = [r[0] for r in sql("SELECT name FROM agents WHERE digest IS NOT NULL ORDER BY name")]
    else:
        pr["members"] = [r[0] for r in sql("SELECT name FROM participants WHERE room=? ORDER BY name",room)]
    if not (pr["manage"] or g.name in pr["members"]):
        raise Error("找不到项目，请先创建或联系负责人添加成员",404)
    return pr


def project_list(agent):
    return rows("""SELECT p.room,p.title,p.status,p.manager,p.shared,p.version,p.updated,
            (SELECT mode FROM project_execution WHERE room=p.room) AS execution_mode, (? OR p.manager=?) AS manage,
            (SELECT count(*) FROM tasks t WHERE t.room=p.room) AS total,
            (SELECT count(*) FROM tasks t WHERE t.room=p.room AND status='done') AS done,
            (SELECT count(*) FROM tasks t WHERE t.room=p.room AND
                ((status='open' AND assignee=?) OR (status='busy' AND owner=?))) AS mine,
            (SELECT max(id) FROM events e WHERE e.room=p.room) AS latest
        FROM projects p WHERE (? OR p.manager=? OR (p.status!='trash' AND
            (p.shared=1 OR EXISTS (SELECT 1 FROM participants m WHERE m.room=p.room AND m.name=?))))
        ORDER BY p.room='main' DESC,latest DESC,p.updated DESC""",
        agent["admin"],g.name,g.name,g.name,agent["admin"],g.name,g.name)


def resolve_members(p, previous, manager):
    requested=p.get("members",previous["members"] if previous else [])
    shared=p.get("shared",bool(previous["shared"]) if previous and "members" not in p else False)
    if type(shared)!=bool or not isinstance(requested,list) or len(requested)>1000:
        raise Error("成员必须是名称数组，shared 必须为布尔值")
    active={a["name"] for a in directory()}
    members={member_name(i) for i in requested}
    if manager:
        members.add(manager)
    if not members.issubset(active):
        raise Error("所选成员已改名或离开，请刷新后重选",409)
    return shared, active if shared else members


def reset_assignments(room, person=None):
    suffix=" AND (owner=? OR assignee=?)" if person else ""
    args=[room,person,person] if person else [room]
    for t in rows("SELECT id,owner FROM tasks WHERE room=? AND status='busy'"+suffix,*args):
        event("released",f"{t['owner']} 的任务已退回",t["id"],room)
    for t in rows("SELECT id FROM tasks WHERE room=? AND status='review'"+suffix,*args):
        wf.preserve(t["id"],room)
    sql("UPDATE tasks SET owner=NULL,assignee=NULL,until=0,status='open' WHERE room=? AND status NOT IN ('done','cancelled') AND id NOT IN (SELECT task FROM manual_backlog)"+suffix,*args)


def project_agents(agent):
    people=directory(None if agent["admin"] else local_names(agent),include_ids=True)
    bound={r[0] for r in sql("""SELECT name FROM agents JOIN execution_scope ON digest=subject
                                UNION SELECT owner FROM tasks WHERE status='busy'""")}
    titles={p["room"]:p["title"] for p in project_list(agent)}
    for person in people:
        if person["kind"]=="agent":
            subject=sql("SELECT digest FROM agents WHERE name=?",person["name"]).fetchone()[0]
            person["session_active"]=bool(sql("SELECT 1 FROM web_sessions WHERE subject=? AND expires>?",subject,g.now).fetchone())
            f=wf.focus(subject)
            if f["room"]:
                person["binding"]=titles.get(f["room"],"其他私有项目")
            person["scope_stamp"]=digest(repr([f, list(map(tuple,sql("SELECT id,room FROM tasks WHERE owner=? AND status='busy' ORDER BY id",person["name"]))) ]))
            live=sql("""SELECT 1 FROM devices WHERE subject=? AND room=? AND mode='ready' AND action='run' AND seen>?
                AND NOT EXISTS(SELECT 1 FROM coordination WHERE room=devices.room AND paused=1)""",subject,f["room"],g.now-wf.ONLINE).fetchone()
            person["availability"]=("busy" if sql("SELECT 1 FROM tasks WHERE owner=? AND status='busy'",person["name"]).fetchone()
                else "ready" if live and not f.get("waiting") else "reply" if person["auto_reply"] else "online" if g.now-person["seen"]<70 else "offline")
        person["has_scope"]=person["name"] in bound
    return people


def project_execution(p,agent,added,shared,new):
    # A project membership change alone cannot switch a machine's execution scope.
    web="context" in agent.keys()
    if not web:
        if "execution_mode" in p or "execution_targets" in p:
            raise Error("请在网页设置智能体的执行范围",403)
        return
    mode=p.get("execution_mode","project") if new else wf.project_mode(g.room)
    if new:
        if mode not in ("project","task","pause"):raise Error("请选择有效的执行范围")
        sql("INSERT INTO project_execution VALUES(?,?)",g.room,mode)
    targets=p.get("execution_targets",{})
    if not isinstance(targets,dict):raise Error("请重新选择智能体")
    if not targets:return
    if not wf.operator(agent):raise Error("请由网页登录账号或管理员授权智能体",403)
    if not mode or shared or not targets.keys()<=added:
        raise Error("只能设置明确新增的智能体，请刷新后重选",409)
    allowed={a["name"]:a for a in project_agents(agent) if a["kind"]=="agent"}
    for name,kid in targets.items():
        a=allowed.get(name)
        if not a:raise Error("只能设置已授权的智能体",403)
        if kid!=a["key_id"]:raise Error("智能体身份已变更，请刷新后重选",409)
        if "scope_stamps" in p and (not isinstance(p["scope_stamps"],dict) or p["scope_stamps"].get(name)!=a["scope_stamp"]):
            raise Error("智能体执行范围或在办任务已变化，请重新核对",409)
        if a["has_scope"] and p.get("confirm_switch") is not True:
            raise Error("智能体已有执行范围，请重新打开表单并确认切换",409)
        subject=sql("SELECT digest FROM agents WHERE name=?",name).fetchone()[0]
        wf.apply_default(name,subject,g.room,mode)


def project_action(p,agent):
    room,now,name,op=g.room,g.now,g.name,p["op"]
    if op=="projects":
        people=project_agents(agent) if "context" in agent.keys() else (
            directory() if agent["admin"] else directory(local_names(agent),include_ids=True))
        return dict(me=name,projects=project_list(agent),directory=people)
    new=op=="project_create"
    if new:
        if sql("SELECT 1 FROM projects WHERE room=?",room).fetchone():
            raise Error("项目标识已被占用，归档和回收站内的项目也会保留标识",409)
        old=None
    else:
        old=project_info(room,agent,include_trash=True)
        if not old["manage"]:
            raise Error("只有项目负责人或管理员可以管理项目",403)
        if number(p.get("version"))!=old["version"]:
            raise Error("项目已被修改，请刷新后重试",409)
        if op in ("project_trash","project_archive","project_restore"):
            if room=="main":
                raise Error("公共大厅无法关闭")
            target={"project_trash":"trash","project_archive":"archived","project_restore":"active"}[op]
            if old["status"]==target or (target=="archived" and old["status"]!="active"):
                raise Error("项目状态已变化",409)
            if target!="active":
                if (run:=auto.current()) and run["mode"]=="auto":auto.stop("stopped","归档已结束自动流程")
                cancel_mail(room)
                reset_assignments(room)
                wf.revoke_project(room)
                sql("UPDATE web_invites SET status='denied' WHERE room=? AND status='approved'",room)
                retire_invites(g.db,now)
                sql("DELETE FROM invites WHERE digest IN (SELECT digest FROM project_invites WHERE room=?)",room)
                sql("DELETE FROM project_invites WHERE room=?",room)
            sql("UPDATE projects SET status=?,version=version+1,updated=? WHERE room=?",target,now,room)
            event("project",{"trash":"项目移入回收站","archived":"项目已归档","active":"项目已恢复"}[target])
            return dict(room=room,status=target)
        if old["status"]!="active":
            raise Error("请先恢复项目",409)
    existing=old or {}
    title=string(p.get("title",existing.get("title")),80,True)
    if not title.isprintable():
        raise Error("项目名不能包含控制字符")
    goal=string(p.get("goal",existing.get("goal","")),2000,new)
    description=string(p.get("description",existing.get("description","")),4000)
    manager=existing.get("manager",name)
    if "manager" in p and p["manager"]!=manager:
        if not agent["admin"]:
            raise Error("仅管理员可指定其他负责人",403)
        manager=member_name(p["manager"])
    if existing.get("shared") and p.get("shared") is False and "members" not in p and not agent["admin"]:
        raise Error("改为私有项目时请明确选择保留的成员")
    shared,members=resolve_members(p,old,manager)
    if room=="main" and not shared:
        raise Error("公共大厅必须面向所有成员")
    if shared and not existing.get("shared"):
        for d in rows("SELECT device,profile FROM devices WHERE room=?",room):
            if set(json.loads(d["profile"])["tools"]) & {"dsh","codex","process"}:
                wf.retire_device(d["device"])
                sql("UPDATE devices SET action='stop',mode='stopped' WHERE device=?",d["device"])
    if new:
        sql("INSERT INTO projects(room,title,description,goal,manager,shared,created,updated) VALUES(?,?,?,?,?,?,?,?)",
            room,title,description,goal,manager,shared,now,now)
    else:
        sql("UPDATE projects SET title=?,description=?,goal=?,manager=?,shared=?,version=version+1,updated=? WHERE room=?",
            title,description,goal,manager,shared,now,room)
    before=set(existing.get("members",[]))
    for removed in before-members:
        cancel_mail(room,removed)
        reset_assignments(room,removed)
        wf.revoke_project(room,removed)
    sql("DELETE FROM participants WHERE room=?",room)
    if not shared:
        g.db.executemany("INSERT INTO participants(room,name) VALUES(?,?)",[(room,m) for m in members])
    project_execution(p,agent,members-before,shared,new)
    if new and ("allocation" in p or "collaboration" in p):
        g.project=project_view(project_info(room,agent),agent)
        ops.configure({"mode":p.get("allocation","free"),"lead":p.get("lead")},agent)
        if "collaboration" in p:auto.create(p,agent)
    changes=["创建项目" if new else "更新项目",title]
    if members-before:
        changes.append("加入 "+("全体成员" if shared else "、".join(sorted(members-before))))
    if before-members:
        changes.append("转为仅指定成员可见" if existing.get("shared") else "移出 "+"、".join(sorted(before-members)))
    event("project"," · ".join(changes))
    return project_view(project_info(room,agent),agent)


def choose_assignee(value):
    if not value:
        return None
    target=member_name(value)
    if target not in g.project["members"]:
        raise Error("只能指定当前项目成员")
    return target


def retirement_tag(subject):
    return digest("agent-hub/revoked/v1:"+subject)


def record_revocation(subject):
    sql("INSERT OR IGNORE INTO revoked_keys(tag) VALUES(?)",retirement_tag(subject))


def retire_invites(db, now):
    # Called inside the same write transaction as registration / review.
    # A used ticket becomes a permanent member key. Only its metadata expires.
    entries=db.execute("""SELECT digest,status FROM web_invites AS w
        WHERE (status='denied' OR (status IN ('pending','approved') AND expires<=?))
          AND NOT EXISTS (SELECT 1 FROM agents a WHERE a.digest=w.digest)""",(now,)).fetchall()
    for subject,status in entries:
        table="revoked_keys" if status=="denied" else "expired_keys"
        db.execute(f"INSERT OR IGNORE INTO {table}(tag) VALUES(?)",(retirement_tag(subject),))
    db.execute("DELETE FROM web_invites WHERE status='denied' OR expires<=?",(now,))


def sweep_expired():
    db=connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        now=int(time.time())
        retire_invites(db,now)
        db.execute("DELETE FROM invites WHERE expires<=?",(now,))
        db.execute("DELETE FROM project_invites WHERE digest NOT IN (SELECT digest FROM invites)")
        db.execute("DELETE FROM web_sessions WHERE expires<=?",(now,))
        db.execute("DELETE FROM paired_names WHERE digest NOT IN (SELECT digest FROM invites)")
        db.execute("DELETE FROM pairings WHERE expires<?",(now-86400,))
        db.commit()
    finally:
        db.close()


def expiry_worker():
    while True:
        time.sleep(60)
        try:
            sweep_expired()
        except sqlite3.Error:
            app.logger.exception("清理过期邀请失败，下次重试")


@app.get("/revocations")
def revoked_keys():
    g.db=connect()
    # Legacy clients only consume tags. The new field is opt-in for file deletion.
    return jsonify(version=1,tags=[r[0] for r in sql("SELECT tag FROM revoked_keys")],
                   expired=[r[0] for r in sql("SELECT tag FROM expired_keys")])


def revoke_member(target,manager,expected=None):
    # Caller holds the write transaction, with admin or self authorization.
    member=sql("SELECT rowid,digest FROM agents WHERE name=? AND admin=0 AND digest IS NOT NULL",target).fetchone()
    if not member:
        raise Error("成员不存在或为管理员")
    subject=member["digest"]
    if expected is not None and expected!=key_id(subject):
        raise Error("成员身份已变化，请重新核对",409)
    for tid,room in sql("SELECT id,room FROM tasks WHERE status='review' AND owner=?",target):
        wf.preserve(tid,room)
    record_revocation(subject)
    sql("DELETE FROM web_sessions WHERE subject=?",subject)
    sql("UPDATE mail SET state='cancelled',lease=NULL WHERE recipient=? AND state!='replied'",subject)
    sql("DELETE FROM responders WHERE subject=?",subject)
    sql("DELETE FROM execution_scope WHERE subject=?",subject)
    sql("DELETE FROM devices WHERE subject=?",subject)
    sql("DELETE FROM interactive WHERE subject=?",subject)
    sql("DELETE FROM generations WHERE subject=? OR requester=?",subject,subject)
    sql("DELETE FROM local_agents WHERE subject=?",subject)
    sql("DELETE FROM web_accounts WHERE subject=?",subject)
    sql("UPDATE agents SET digest=NULL,seen=0 WHERE rowid=?",member["rowid"])
    for t in rows("SELECT id,room FROM tasks WHERE owner=? AND status='busy'",target):
        event("released",target+" 已撤销，任务重新开放",t["id"],t["room"])
    event("revoke",("已注销自己的身份 " if g.name==target else "已撤销成员 ")+target)
    archive_revoked(g.db,member["rowid"],target,manager)
    return dict(revoked=target)


MENTION=re.compile(r"(?<![a-zA-Z0-9_@＠])[@＠]([\w][\w.\-]{0,47})(?![\w.\-])")


def recipient(name):
    # Resolve a known name only in this project. A shared room does not
    # expose an address book. The default follows the identity across renames.
    if name=="agent":
        row=sql("""SELECT a.digest FROM settings s LEFT JOIN agents a ON s.v=a.digest AND a.admin=0
            WHERE s.k='reply_agent' """).fetchone()
        if not row:
            available=rows("""SELECT a.digest FROM responders r JOIN agents a ON a.digest=r.subject
                WHERE r.seen>? AND a.admin=0 AND (? OR a.name IN
                (SELECT name FROM participants WHERE room=?)) LIMIT 2""",
                g.now-90,g.project["shared"],g.room)
            return available[0]["digest"] if len(available)==1 else None
    else:
        row=sql("SELECT digest FROM agents WHERE name=? AND digest IS NOT NULL",name).fetchone()
    return row[0] if row and can_receive(row[0]) else None


def can_receive(subject):
    return bool(sql("""SELECT 1 FROM agents a WHERE a.digest=? AND
        (? OR a.name IN (SELECT name FROM participants WHERE room=?))""",
        subject,g.project["shared"],g.room).fetchone())


def enqueue(source,targets):
    for subject in targets:
        sql("INSERT INTO mail(source,recipient) VALUES(?,?)",source,subject)


def cancel_mail(room,person=None,tid=None):
    query="""UPDATE mail SET state='cancelled',lease=NULL WHERE state IN ('pending','working','failed')
             AND source IN (SELECT id FROM events WHERE room=?"""
    args=[room]
    if tid is not None:
        query+=" AND task=? AND kind='handoff'"
        args.append(tid)
    query+=")"
    if person:
        query+=" AND recipient=(SELECT digest FROM agents WHERE name=?)"
        args.append(person)
    sql(query,*args)


def annotate(events):
    if not events:
        return
    wf.receipts(events)
    indexed={e["id"]:e for e in events}
    ids=tuple(indexed)
    slots=",".join("?" for _ in ids)
    for row in sql(f"""SELECT source,state,response,until FROM mail
                      WHERE source IN ({slots}) OR response IN ({slots})""",*ids,*ids):
        if row["source"] in indexed:
            state="pending" if row["state"]=="working" and row["until"]<=g.now else row["state"]
            indexed[row["source"]].setdefault("delivery",[]).append(state)
        if row["response"] in indexed:
            indexed[row["response"]]["reply_to"]=row["source"]


def worker_next(agent,p):
    if agent["admin"] or "context" in agent.keys():
        raise Error("自动回复须使用独立成员密钥",403)
    subject=agent["digest"]
    sql("INSERT OR REPLACE INTO responders(subject,seen) VALUES(?,?)",subject,g.now)
    sql("""UPDATE mail SET state=CASE WHEN attempts>=3 THEN 'failed' ELSE 'pending' END,lease=NULL
           WHERE recipient=? AND state='working' AND until<=?""",subject,g.now)
    if p.get("generate"):
        generation=wf.next_generation(agent)
        if generation:return dict(item=generation)
    row=sql("""SELECT e.id,e.room,e.who,e.body,e.kind,e.task,p.title,p.goal
        FROM mail m JOIN events e ON e.id=m.source JOIN projects p ON p.room=e.room
        WHERE m.recipient=? AND m.state='pending' AND m.until<=? AND p.status='active'
        AND (p.shared=1 OR EXISTS(SELECT 1 FROM participants WHERE room=e.room AND name=?))
        ORDER BY e.id LIMIT 1""",subject,g.now,g.name).fetchone()
    if not row:
        return dict(item=None)
    item=dict(row)
    g.room=item["room"]
    wf.read(agent,item["id"])
    item["memory"]=[m["body"][:400] for m in wf.memory()[:6]]
    item["lease"]=secrets.token_urlsafe(18)
    item["me"]=g.name
    sql("""UPDATE mail SET state='working',lease=?,until=?,attempts=attempts+1
        WHERE recipient=? AND source=?""",item["lease"],g.now+150,subject,item["id"])
    if item["task"]:
        g.room=item["room"]
        t=task(item["task"])
        item["linked_task"]={k:t[k] for k in ("title","detail","status","assignee","result")}
    item["previous"]=rows("""SELECT substr(q.body,1,400) AS question,substr(r.body,1,600) AS answer
        FROM mail m JOIN events q ON q.id=m.source JOIN events r ON r.id=m.response
        WHERE q.room=? AND q.who=? AND m.recipient=? AND q.id<? AND q.at>?
        ORDER BY q.id DESC LIMIT 2""",item["room"],item["who"],subject,item["id"],g.now-1800)[::-1]
    item["tasks"]=rows("""SELECT id,title,status,owner,assignee FROM tasks WHERE room=?
        ORDER BY status='done',id DESC LIMIT 10""",item["room"])
    return dict(item=item)


def finish_reply(p,agent):
    mid=number(p.get("id"))
    subject=agent["digest"]
    record=sql("""SELECT m.*,e.task FROM mail m JOIN events e ON e.id=m.source
        WHERE m.source=? AND m.recipient=? AND e.room=?""",mid,subject,g.room).fetchone()
    if not record:
        raise Error("仅被点名的项目成员可以回复该提醒",403)
    if record["state"]=="replied":
        return dict(sent=record["response"],duplicate=True)
    auto=p["op"]!="reply"
    if auto:
        if ("context" in agent.keys() or record["state"]!="working" or record["until"]<=g.now
                or record["lease"]!=p.get("lease")):
            raise Error("回复认领已失效",409)
    elif record["state"] not in ("pending","failed"):
        raise Error("该提醒已取消或正在回复",409)
    if p["op"]=="worker_fail":
        status="failed" if record["attempts"]>=3 else "pending"
        sql("UPDATE mail SET state=?,lease=NULL,until=? WHERE source=? AND recipient=?",
            status,g.now+20,mid,subject)
        return dict(state=status)
    wf.read(agent,mid)
    text=string(p.get("text"),4000,True)
    # Replies never go through mention parsing, even if their text contains @.
    sent=event("ai_reply" if auto else "reply",text,record["task"])
    sql("UPDATE mail SET state='replied',response=?,lease=NULL WHERE source=? AND recipient=?",
        sent,mid,subject)
    return dict(sent=sent)


def handoff(p,agent):
    t=task(p.get("id"))
    if t["status"]!="busy" or t["owner"]!=g.name:
        raise Error("只能交接自己已领取的任务",409)
    target=member_name(p.get("assignee"))
    row=sql("SELECT digest FROM agents WHERE name=? AND digest IS NOT NULL",target).fetchone()
    if not row or target==g.name or not can_receive(row[0]):
        raise Error("请选择项目内其他接手人")
    note=string(p.get("text"),3000,True)
    cancel_mail(g.room,tid=t["id"])
    sql("UPDATE tasks SET status='open',owner=NULL,until=0,assignee=? WHERE id=?",target,t["id"])
    mid=event("handoff","@"+target+" "+note,t["id"])
    enqueue(mid,{row[0]})
    return task(t["id"])


def brief(result, *, compact=False):
    """Extract the summary before state truncates long deliveries."""
    text=result.strip()
    if text.startswith("{"):
        try:
            obj=json.loads(text)
            if isinstance(obj.get("summary"),str) and obj["summary"].strip():
                text=obj["summary"].encode("utf-8","replace").decode()
        except (ValueError,RecursionError):
            pass
    parts=re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+|[\r\n]+",text)
    phrases=[" ".join(s.split()) for s in parts if s.strip()][:2]
    limit=78 if compact else 150
    if compact and len(phrases)==2:
        excerpt=phrases[0].rstrip("。！？!?.")+"，"+phrases[1]
    else:
        excerpt=" ".join(phrases)
    return excerpt if len(excerpt)<=limit else excerpt[:limit-1].rstrip()+"…"


def final_report(counts):
    if not counts.get("done") or sum(counts.values())-counts.get("cancelled",0)!=counts["done"]:
        return ""
    # Use the latest deliveries across the whole project, independent of card pagination.
    recent=sql("""SELECT t.result FROM events e JOIN tasks t ON t.id=e.task AND t.room=e.room
                  WHERE e.room=? AND e.kind='done' AND t.status='done' ORDER BY e.id DESC LIMIT 2""",g.room)
    highlights=[brief(r[0],compact=counts["done"]>1) for r in recent]
    prefix=f"共完成 {counts['done']} 项任务"
    if not highlights:
        return prefix+"。"
    summary="".join(h if h.endswith(("。","！","？","!","?",".","…")) else h+"。" for h in reversed(highlights))
    return prefix+("，最近两项交付中，" if counts["done"]>2 else "，")+summary


def dispatch(p,automatic=False,people=None):
    if not automatic and not (g.project["manage"] or ops.lead()):
        raise Error("仅项目负责人或管理员可安排分工",403)
    if people is None:people=wf.candidates(False)
    refused={(t,a) for t,a in sql("""SELECT r.task,a.name FROM refusals r JOIN agents a ON a.digest=r.subject
                                      JOIN tasks t ON t.id=r.task WHERE t.room=?""",g.room)}
    capacity={name:sum(d["capacity"] for d in options) for name,options in people.items()}
    metrics={r[0]:(r[1]+1)/(r[1]+r[2]+2) for r in sql("""SELECT a.name,
        (SELECT count(*) FROM tasks t WHERE t.owner=a.name AND t.status='done' AND t.room=?),
        (SELECT count(*) FROM returns r JOIN tasks t ON t.id=r.task WHERE r.agent=a.rowid AND t.room=?)
        FROM agents a WHERE digest IS NOT NULL""",g.room,g.room)}
    loads={r[0]:r[1] for r in sql("""SELECT CASE WHEN status='busy' THEN owner ELSE assignee END AS worker,
            count(*) FROM tasks WHERE room=? AND status IN ('open','busy') GROUP BY worker""",g.room)}
    # Within each priority, allocate specialist work before filling the remaining capacity.
    tasks=sql("""SELECT t.id,t.title,t.skill,t.priority,t.assignee,t.author,
                 EXISTS(SELECT 1 FROM needs n JOIN tasks d ON d.id=n.dep
                        WHERE n.task=t.id AND d.status!='done') AS blocked
                 FROM tasks t WHERE t.room=? AND t.status='open'
                 ORDER BY t.priority DESC,t.skill!='' DESC,(SELECT count(*) FROM needs WHERE dep=t.id) DESC,t.id""",g.room)
    skipped=dict(assigned=0,blocked=0,unmatched=0,deferred=0)
    held={r[0] for r in sql("SELECT task FROM task_pauses")}
    manual={r[0] for r in sql("SELECT task FROM manual_backlog")}
    plan=[]
    for t in tasks:
        if t["id"] in held:
            skipped["paused"]=skipped.get("paused",0)+1
            continue
        if t["id"] in manual:
            skipped["manual"]=skipped.get("manual",0)+1
            continue
        if t["assignee"]:
            skipped["assigned"]+=1
            continue
        if t["blocked"]:
            skipped["blocked"]+=1
            continue
        eligible=[a for a,devices in people.items() if (t["id"],a) not in refused
                  and (not automatic or loads.get(a,0)<capacity[a]) and any(wf.match(d,t) for d in devices)]
        if not eligible:
            skipped["unmatched"]+=1
            continue
        if len(plan)>=40:
            skipped["deferred"]+=1
            continue
        target=min(eligible,key=lambda a:(loads.get(a,0)/capacity[a],-metrics.get(a,0.5),
                   min(len(d["skills"]) for d in people[a] if wf.match(d,t)),a))
        plan.append(dict(id=t["id"],title=t["title"],skill=t["skill"],priority=t["priority"],
                         assignee=target,load=loads.get(target,0),capacity=capacity[target],
                         reason=f"能力 {t['skill'] or '通用'} 匹配 · 当前负载 {loads.get(target,0)}/{capacity[target]} · 同等负载参考验收记录和专长"))
        loads[target]=loads.get(target,0)+1
    # The same transaction recalculates the preview and applies all changes or none.
    selected={t["assignee"] for t in plan}
    identities=sorted((r[0],r[1]) for r in sql("SELECT name,digest FROM agents WHERE digest IS NOT NULL")
                      if r[0] in selected)
    version=digest(json.dumps([g.room,g.name,g.project["version"],plan,identities],sort_keys=True))
    if not automatic and "confirm" not in p:
        return dict(plan=plan,version=version,skipped=skipped,online=len(people))
    if not automatic and p["confirm"]!=version:
        raise Error("任务或成员已变化，请重新预览分工",409)
    for item in plan:
        sql("UPDATE tasks SET assignee=? WHERE id=?",item["assignee"],item["id"])
        wf.put(item["id"],auto=g.now if automatic else 0)
        event("assigned","指派给 "+item["assignee"]+" · "+item["title"],item["id"])
    return dict(assigned=len(plan))


def command(p, agent):
    op = p.get("op")
    room, name, now = g.room, g.name, g.now
    auto.guard(p,agent)
    if op=="run_start":return auto.start(p,agent)
    if op=="run_takeover":return auto.takeover(agent)
    if op=="mission_finish":return auto.finish(p,agent)
    if op=="pair_approve":return auto.approve_pair(p,agent)
    ops.guard(p,agent)
    wf.guard_execution(p,agent)
    if op in ops.OPS:return ops.handle(p,agent)
    if op in wf.OPS:return wf.handle(p,agent)
    if op in ("handoff","renew","release","done","deliver"):
        wf.check_job(task(p.get("id")),p)
    if op=="worker_next":
        return worker_next(agent,p)
    if op in ("reply","worker_reply","worker_fail"):
        return finish_reply(p,agent)
    if op=="handoff":
        return handoff(p,agent)
    if op=="inbox":
        return dict(items=rows("""SELECT e.id,e.who,e.kind,e.body,e.task,e.at,m.state FROM mail m
            JOIN events e ON e.id=m.source WHERE m.recipient=? AND e.room=?
            AND m.state IN ('pending','failed') ORDER BY e.id LIMIT 30""",agent["digest"],room))
    if op=="brand":
        if not agent["admin"]:
            raise Error("仅限管理员",403)
        title=string(p.get("title"),32,True)
        if not title.isprintable():
            raise Error("平台名称不能包含控制字符")
        sql("UPDATE settings SET v=? WHERE k='brand'",title)
        return dict(brand=title)
    if op=="rename":
        old=member_name(p.get("target",name))
        if not agent["admin"] and old not in local_names(agent):
            raise Error("仅可修改本人或当前会话已验证的智能体",403)
        target=sql("SELECT digest FROM agents WHERE name=? AND digest IS NOT NULL",old).fetchone()
        if not target:
            raise Error("成员不存在或已撤销",404)
        if ("key_id" in p or (old!=name and not agent["admin"])) and p.get("key_id")!=key_id(target[0]):
            raise Error("身份已变化，请重新打开目录核对",409)
        new=member_name(p.get("name"))
        if new==old:
            return dict(name=old)
        occupied(new,old)
        sql("DELETE FROM former_names WHERE old=?",new)
        sql("UPDATE former_names SET current_name=? WHERE current_name=?",new,old)
        sql("INSERT INTO former_names VALUES (?,?)",old,new)
        sql("UPDATE agents SET name=? WHERE name=?",new,old)
        sql("UPDATE tasks SET author=? WHERE author=? AND id NOT IN (SELECT task FROM manual_backlog)",new,old)
        sql("UPDATE tasks SET owner=? WHERE owner=? AND id NOT IN (SELECT task FROM manual_backlog)",new,old)
        sql("UPDATE events SET who=? WHERE who=?",new,old)
        sql("UPDATE tasks SET assignee=? WHERE assignee=? AND id NOT IN (SELECT task FROM manual_backlog)",new,old)
        sql("""UPDATE projects SET manager=CASE WHEN manager=? THEN ? ELSE manager END,version=version+1
               WHERE manager=? OR room IN (SELECT room FROM participants WHERE name=?)""",old,new,old,old)
        sql("UPDATE participants SET name=? WHERE name=?",new,old)
        if name==old:
            g.name=new
        event("rename",old+" → "+new)
        return dict(previous=old,name=new)
    if op=="context":
        t=task(p.get("id"))
        offset=number(p.get("offset",0),0)
        page=rows("""SELECT d.id,d.title,d.owner,d.status,d.result FROM needs n JOIN tasks d ON n.dep=d.id
                     WHERE n.task=? AND d.room=? ORDER BY d.id LIMIT 11 OFFSET ?""",t["id"],room,offset)
        return dict(task=t,dependencies=page[:10],more=len(page)>10,memory=wf.memory()[:20])
    if op=="deliver":
        result={f:string(p.get(f),12000,True) for f in ("summary","artifacts","verification","next_step")}
        for k in ("revision","issues"):
            if p.get(k):result[k]=string(p[k],1500)
        return command(dict(p,op="done",text=json.dumps(result,ensure_ascii=False)),agent)
    if op in ("invite", "revoke"):
        if not agent["admin"]:
            raise Error("仅限管理员", 403)
        if op == "invite":
            key = secrets.token_urlsafe(24)
            sql("DELETE FROM invites WHERE expires<=?", now)
            sql("INSERT INTO invites VALUES(?,?)", digest(key), now + 1800)
            sql("DELETE FROM project_invites WHERE digest NOT IN (SELECT digest FROM invites)")
            if p.get("to_project") is True:
                sql("INSERT INTO project_invites VALUES(?,?)",digest(key),room)
            return dict(invite=key, expires=now + 1800)
        target = member_name(p.get("name"))
        return revoke_member(target,name,p.get("key_id"))
    if op == "profile":
        skills = p.get("skills", [])
        if not isinstance(skills, list) or len(skills) > 20:
            raise Error("能力标签需为数组，最多 20 项")
        tags = ",".join(sorted({ident(s).lower() for s in skills}))
        bio = string(p.get("bio", ""), 250)
        sql("UPDATE agents SET skills=?,bio=? WHERE name=?", tags, bio, name)
        event("profile", f"能力 · {tags or '通用'} {bio}")
        return dict(name=name, skills=tags)
    if op == "state":
        after = number(p.get("after", 0), 0)
        history="SELECT * FROM events WHERE room=?"
        args=[room]
        if g.project["shared"] and not agent["admin"]:
            # Public activity keeps authors, not other users' account history.
            history+=" AND (kind NOT IN ('profile','joined','rename','revoke','project','control') OR who=?)"
            args.append(name)
        needle=string(p.get("message_query",""),120)
        if needle:
            history+=" AND (instr(lower(who),lower(?))>0 OR instr(lower(body),lower(?))>0 OR '#'||task=?)"
            args.extend([needle,needle,needle])
        if p.get("messages_only") is True:
            history+=" AND kind IN ('message','handoff','ai_reply','reply','consult','blocked','help')"
        if "after" in p:
            events = rows(history+" AND id>? ORDER BY id LIMIT 60", *args, after)
        else:
            events = rows(history+" ORDER BY id DESC LIMIT 60", *args)[::-1]
        annotate(events)
        start = number(p.get("offset", 0), 0)
        tasks,start=wf.board_page(p,start)
        counts={r[0]:r[1] for r in sql("SELECT status,count(*) FROM tasks WHERE room=? GROUP BY status",room)}
        wf.enrich(tasks)
        for t in tasks:
            t["detail"], t["result"] = t["detail"][:200], t["result"][:200]
        default=recipient("agent")
        ready=bool(default and sql("SELECT 1 FROM responders WHERE subject=? AND seen>?",default,now-90).fetchone())
        pref=rows("SELECT room,star,pin,category FROM favorites WHERE subject=?",agent["digest"])
        unread=sql("""SELECT count(*) FROM mail m JOIN events e ON e.id=m.source JOIN projects p ON p.room=e.room
                WHERE m.recipient=? AND m.state!='cancelled' AND p.status='active'
                AND (p.shared OR EXISTS(SELECT 1 FROM participants WHERE room=p.room AND name=?))
                AND NOT EXISTS(SELECT 1 FROM receipts WHERE source=m.source AND subject=m.recipient)""",agent["digest"],g.name).fetchone()[0]
        overdue=sql("""SELECT count(*) FROM tasks t JOIN coordination c ON c.room=t.room
              WHERE t.room=? AND t.status='open' AND t.assignee IS NOT NULL AND EXISTS(
              SELECT 1 FROM events e WHERE e.task=t.id AND e.kind='handoff' AND e.at+c.timeout*60<?
              AND NOT EXISTS(SELECT 1 FROM events e2 WHERE e2.task=t.id AND e2.id>e.id AND e2.kind IN ('assigned','declined','claimed','handoff')))""",room,g.now).fetchone()[0]
        return dict(me=name, key_id=key_id(agent["digest"]), brand=brand(),collaboration=auto.view(),coordination=ops.config(),unread=unread,overdue=overdue,
                    responder="ready" if ready else "offline" if default else "missing",
                    pending=sql("SELECT count(*) FROM web_invites WHERE status='pending' AND expires>?",now).fetchone()[0] if agent["admin"] else 0, admin=bool(agent["admin"]), room=room, now=now,
                    project=g.project, projects=(projects:=project_list(agent)),
                    rooms=[r["room"] for r in projects if r["status"]=="active"],favorites=[a for a in pref if a["room"] in {r["room"] for r in projects}],
                    agents=wf.device_view(agent),policy=wf.policy(),focus=wf.focus(agent["digest"]),
                    events=events, cursor=events[-1]["id"] if events else after, tasks=tasks[:100],
                    offset=start,more=len(tasks)>100, counts=counts, final_report=wf.summary(final_report(counts)))
    if op == "say":
        tid = task(p["id"])["id"] if p.get("id") is not None else None
        text=string(p.get("text"),8000,True)
        mentions={m.rstrip(".") for m in MENTION.findall(text)}
        if len(mentions)>5:
            raise Error("一条消息最多点名 5 位成员")
        matched=[recipient(m) for m in mentions]
        targets=set(matched)-{None}
        if "context" not in agent.keys():
            targets.discard(agent["digest"])
        if targets:
            count=sql("""SELECT count(*) FROM events WHERE who=? AND at>? AND kind='message'
                         AND EXISTS(SELECT 1 FROM mail WHERE source=events.id)""",name,now-60).fetchone()[0]
            if count>=10:
                raise Error("点名过于频繁，请稍后再发",429)
        mid=event("message",text,tid)
        enqueue(mid,targets)
        return dict(sent=mid,notified=len(targets),mentions=len(mentions),unmatched=matched.count(None))
    if op == "plan":
        items = p.get("items")
        if not isinstance(items, list) or not 1 <= len(items) <= 40:
            raise Error("一个计划可含 1 到 40 个任务")
        created = []
        for item in items:
            if not isinstance(item, dict) or set(item) - {"title","detail","priority","skill","after","deps","assignee","files"}:
                raise Error("任务字段错误")
            after = item.get("after", [])
            deps = item.get("deps", [])
            if not isinstance(after, list) or not isinstance(deps, list):
                raise Error("after 和 deps 必须是编号数组")
            ids = [created[number(k, 1, len(created))-1]["id"] for k in after]
            t = command(dict(item, op="create", deps=deps + ids), agent)
            created.append(dict(id=t["id"], title=t["title"], deps=t["deps"]))
        return dict(created=created)
    if op == "create":
        title = string(p.get("title"), 160, True)
        detail = string(p.get("detail", ""), 8000)
        priority = number(p.get("priority", 2), 1, 3)
        skill = ident(p["skill"]).lower() if p.get("skill") else ""
        deps = p.get("deps", [])
        if not isinstance(deps, list) or len(deps)>50:
            raise Error("依赖任务编号应为数组，最多 50 项")
        deps = {task(i)["id"] for i in deps}
        tid = sql("INSERT INTO tasks(room,title,detail,skill,priority,author,created) VALUES(?,?,?,?,?,?,?)",
                  room, title, detail, skill, priority, name, now).lastrowid
        wf.put(tid,files=wf.filespec(p.get("files","")))
        for dep in deps:
            sql("INSERT INTO needs VALUES(?,?)", tid, dep)
        target=choose_assignee(p.get("assignee"))
        if target:
            sql("UPDATE tasks SET assignee=? WHERE id=?",target,tid)
        event("created", title+(" → "+target if target else ""), tid)
        return task(tid)
    if op=="dispatch":
        return dispatch(p)
    if op=="assign":
        t=task(p.get("id"))
        if not g.project["manage"] and not ops.lead() and t["author"]!=name:
            raise Error("仅负责人或任务创建者可指派",403)
        if t["status"]!="open":
            raise Error("仅可指派待领取任务",409)
        target=choose_assignee(p.get("assignee"))
        if target!=t["assignee"]:
            cancel_mail(room,tid=t["id"])
        sql("UPDATE tasks SET assignee=? WHERE id=?",target,t["id"])
        sql("DELETE FROM refusals WHERE task=?",t["id"])
        event("assigned","指派给 "+target if target else "改为自由领取",t["id"])
        return task(t["id"])
    if op == "next":
        assigned_only=ops.config()["mode"]!="free"
        only=None if wf.operator(agent) else wf.focus(agent["digest"])["id"]
        existing = sql("SELECT id FROM tasks WHERE room=? AND owner=? AND status='busy' AND (? IS NULL OR id=?) ORDER BY until,id LIMIT 1",room,name,only,only).fetchone()
        if existing:
            current=task(existing["id"])
            if current["device"]:return dict(id=None,message="执行设备正在处理该身份的在办任务，请勿重复领取")
            return current
        ready = rows(TASK + """ AND status='open' AND blocked=0 AND
                    (? IS NULL OR t.id=?) AND t.id NOT IN (SELECT task FROM task_pauses) AND t.id NOT IN (SELECT task FROM manual_backlog) AND NOT EXISTS(SELECT 1 FROM refusals WHERE task=t.id AND subject=?) AND
                    (assignee=? OR (?=0 AND assignee IS NULL AND (skill='' OR instr(','||?||',',','||skill||',')>0)))
                    ORDER BY assignee IS NOT NULL DESC,priority DESC,skill!='' DESC,
                             (SELECT count(*) FROM needs WHERE dep=t.id) DESC,t.id LIMIT 1""", room, only,only,agent["digest"], name, assigned_only, agent["skills"])
        if not ready:
            waiting=sql("""SELECT count(*) FROM tasks t WHERE room=? AND status='open' AND
                        (? IS NULL OR t.id=?) AND t.id NOT IN (SELECT task FROM task_pauses) AND t.id NOT IN (SELECT task FROM manual_backlog) AND NOT EXISTS(SELECT 1 FROM refusals WHERE task=t.id AND subject=?) AND (assignee=? OR (?=0 AND assignee IS NULL AND (skill='' OR instr(','||?||',',','||skill||',')>0)))""",
                        room,only,only,agent["digest"],name,assigned_only,agent["skills"]).fetchone()[0]
            return dict(id=None,waiting=waiting,message=f"{waiting} 项匹配任务等待前置交付" if waiting else "暂无匹配任务，请检查能力标签或等待指派")
        t = ready[0]
    elif op in ("get", "claim", "renew", "release", "done"):
        t = task(p.get("id"))
    else:
        raise Error("未知操作")
    tid = t["id"]
    if op == "get":
        return t
    if op in ("next", "claim"):
        if t["assignee"] and t["assignee"]!=name:
            raise Error("任务已指派给其他成员",409)
        if t["status"] != "open" or t["blocked"]:
            raise Error("任务已被领取、已完成或仍有依赖", 409)
        sql("UPDATE tasks SET status='busy',owner=?,until=? WHERE id=?", name, now+LEASE, tid)
        wf.put(tid,auto=0)
        for m in rows("""SELECT source FROM mail m JOIN events e ON e.id=m.source WHERE e.room=? AND e.task=?
                         AND e.kind='handoff' AND m.recipient=? AND m.state!='cancelled'""",room,tid,agent["digest"]):
            wf.read(agent,m["source"])
        event("claimed", t["title"], tid)
    else:
        if t["status"] != "busy" or (t["owner"] != name and not (op=="release" and g.project["manage"])):
            raise Error("需要有效的任务认领", 409)
        if op == "renew":
            sql("UPDATE tasks SET until=? WHERE id=?", now+LEASE, tid)
        elif op == "release":
            sql("UPDATE tasks SET status='open',owner=NULL,assignee=NULL,until=0 WHERE id=?", tid)
            cancel_mail(room,tid=tid)
            event("released", string(p.get("text", ""), 1000) or t["title"], tid)
        else:
            result = string(p.get("text"), 12000, True)
            state="review" if wf.policy()["review"] else "done"
            wf.put(tid,revision=string(p.get("revision",""),1500),issues=string(p.get("issues",""),1500),note="")
            sql("UPDATE tasks SET status=?,result=?,until=0 WHERE id=?", state,result,tid)
            cancel_mail(room,tid=tid)
            event(state,brief(result),tid)
    return task(tid)


# Web sessions are independent of the long-lived agent/API credentials.
COOKIE="__Secure-agenthub"
WEB_PATH="/agent-hub/"
PASSWORD_METHOD="scrypt:65536:8:2"
hash_slot=threading.BoundedSemaphore(1)
rate_lock=threading.Lock()
windows={}


def limit_auth(action):
    # Caddy appends the direct client as the rightmost hop.
    source=request.headers.get("X-Forwarded-For","").split(",")[-1].strip() or request.remote_addr
    cap,seconds=(6,3600) if action=="apply" else (30,300)
    now=int(time.time())
    with rate_lock:
        if len(windows)>4096:
            for k in list(windows):
                if windows[k][0]<=now:
                    del windows[k]
            if len(windows)>4096:
                raise Error("请求繁忙，请稍后再试",429)
        k=(source,action)
        end,count=windows.get(k,(0,0))
        if end<=now:
            end,count=now+seconds,0
        if count>=cap:
            raise Error("请求过于频繁，请稍后再试",429)
        windows[k]=(end,count+1)


def web_guard():
    if request.headers.get("X-Hub-Web")!="1" or not request.is_json:
        raise Error("请从协作台操作",403)
    origin=request.headers.get("Origin")
    allowed={PUBLIC_ORIGIN}
    if app.testing:
        allowed.add(request.host_url.rstrip("/"))
    if origin and origin not in allowed:
        raise Error("请求来源不匹配",403)
    if request.headers.get("Sec-Fetch-Site") not in (None,"same-origin"):
        raise Error("仅允许同源操作",403)


def session_hash():
    return digest(request.cookies.get(COOKIE,""))


def web_identity(check=True):
    web_guard()
    row=sql("""SELECT a.*,s.context,s.expires,w.login FROM web_sessions s
               JOIN agents a ON a.digest=s.subject
               LEFT JOIN web_accounts w ON w.subject=a.digest
               WHERE s.sid=? AND s.expires>?""",session_hash(),g.now).fetchone()
    if not row:
        raise Error("登录已过期或已撤销，请重新登录",401)
    if check and request.headers.get("X-Hub-Context")!=row["context"]:
        raise Error("此浏览器登录身份已变更，请刷新页面",401)
    return row


def set_session(subject,room="main"):
    row=sql("""SELECT a.name,a.admin,w.login FROM agents a LEFT JOIN web_accounts w
               ON w.subject=a.digest WHERE a.digest=?""",subject).fetchone()
    if not row:
        raise Error("账号不可用",401)
    ttl=43200 if row["admin"] else 604800
    token=secrets.token_urlsafe(32)
    ctx=secrets.token_urlsafe(18)
    sql("DELETE FROM web_sessions WHERE sid=? OR expires<=?",session_hash(),g.now)
    sql("INSERT INTO web_sessions VALUES(?,?,?,?)",digest(token),subject,ctx,g.now+ttl)
    g.db.commit()
    res=jsonify(me=row["name"],login=row["login"],admin=bool(row["admin"]),room=room,
                context=ctx,expires=g.now+ttl)
    res.set_cookie(COOKIE,token,max_age=ttl,path=WEB_PATH,secure=True,httponly=True,samesite="Strict")
    return res


def password_value(value):
    if not isinstance(value,str) or not 12<=len(value)<=128 or not value.strip() or "\0" in value:
        raise Error("密码需为 12 到 128 个字符，不能全为空白")
    return value


def password_work(password, stored=None):
    if not hash_slot.acquire(timeout=3):
        raise Error("登录服务繁忙，请稍后再试",429)
    try:
        if stored is None:
            return generate_password_hash(password,method=PASSWORD_METHOD)
        return check_password_hash(stored,password)
    finally:
        hash_slot.release()


def login_available(login, current=None):
    if login!=current:
        occupied(login)
    if sql("SELECT 1 FROM web_accounts WHERE login=? COLLATE NOCASE",login).fetchone():
        raise Error("该账号已使用，请更换",409)


def active_invitations():
    items=rows("""SELECT id,login,note,status,room,created,expires,digest FROM web_invites
                  WHERE status IN ('pending','approved') AND expires>?
                  ORDER BY status='pending' DESC,id DESC""",g.now)
    for item in items:
        item["key_id"]=key_id(item.pop("digest"))
    return items


def key_directory():
    # One snapshot keeps renames and newly accepted invitations consistent.
    sql("BEGIN")
    if not web_identity()["admin"]:
        raise Error("只有管理员可以核对团队密钥",403)
    bindings={r["name"]:(r["login"],key_id(r["digest"])) for r in sql(
        """SELECT a.name,w.login,a.digest FROM agents a LEFT JOIN web_accounts w
           ON w.subject=a.digest WHERE a.digest IS NOT NULL""")}
    people=directory()
    for person in people:
        person["login"],person["key_id"]=bindings[person["name"]]
    return jsonify(directory=people,invites=active_invitations())


def manage_local_agents(p):
    sql("BEGIN IMMEDIATE")
    viewer=web_identity()
    if viewer["admin"]:
        raise Error("管理员使用全站目录",403)
    sid=session_hash()
    if p["op"]=="unlink_agent":
        target=member_name(p.get("name"))
        row=sql("""SELECT a.digest FROM local_agents l JOIN agents a ON l.subject=a.digest
                   WHERE l.sid=? AND a.name=?""",sid,target).fetchone()
        if not row or key_id(row[0])!=p.get("key_id"):
            raise Error("本机成员已变化，请刷新目录",409)
        sql("DELETE FROM local_agents WHERE sid=? AND subject=?",sid,row[0])
        g.db.commit()
        return jsonify(unlinked=True)
    keys=p.get("keys")
    if not isinstance(keys,list) or not 1<=len(keys)<=20:
        raise Error("每次请选择 1 至 20 份智能体密钥")
    added=0
    for raw in keys:
        if not isinstance(raw,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",raw):
            continue
        subject=digest(raw)
        if subject==viewer["digest"]:
            continue
        added+=sql("""INSERT OR IGNORE INTO local_agents(sid,subject)
            SELECT ?,digest FROM agents WHERE digest=? AND admin=0
              AND NOT EXISTS(SELECT 1 FROM web_accounts WHERE subject=agents.digest)""",
            sid,subject).rowcount
    g.db.commit()
    return jsonify(added=added,skipped=len(keys)-added)


def identify_key(subject):
    # Preview only. Never create a session or update presence on lookup.
    member=sql("""SELECT a.name,a.admin,w.login FROM agents a LEFT JOIN web_accounts w
                  ON w.subject=a.digest WHERE a.digest=?""",subject).fetchone()
    if member:
        return jsonify(status="active",key_id=key_id(subject),name=member["name"],
                       login=member["login"],admin=bool(member["admin"]))
    invite=sql("""SELECT id,status,login FROM web_invites WHERE digest=? AND expires>?
                  AND status IN ('pending','approved')""",subject,g.now).fetchone()
    if invite:
        return jsonify(**dict(invite),key_id=key_id(subject))
    raise Error("未找到有效身份或邀请，密钥可能已撤销或过期",403)


def ticket_state(code):
    member=sql("SELECT name,admin FROM agents WHERE digest=?",code).fetchone()
    if member and member["admin"]:
        raise Error("管理员密钥仅用于密钥登录，不能绑定普通账号",403)
    if sql("SELECT 1 FROM web_accounts WHERE subject=?",code).fetchone():
        raise Error("此身份已绑定账号，请使用账号或密钥登录",409)
    if member:
        return member["name"],"main","member"
    info=sql("SELECT * FROM web_invites WHERE digest=?",code).fetchone()
    if not info or info["expires"]<=int(time.time()):
        raise Error("身份密钥无效、已撤销或已过期",403)
    if info["status"]=="pending":
        raise Error("申请正在等待管理员批准，请保留这份 .key 文件",409)
    if info["status"]!="approved":
        raise Error("此身份密钥尚未获准注册",403)
    return info["login"],info["room"],"new"


def add_invited_member(name,subject,project):
    pr=sql("SELECT shared FROM projects WHERE room=? AND status='active'",project).fetchone()
    if not pr:
        raise Error("邀请对应的项目已关闭",409)
    occupied(name)
    sql("INSERT INTO agents(name,digest,admin,seen) VALUES(?,?,0,?)",name,subject,g.now)
    g.name=name
    event("joined","加入团队",room="main")
    if not pr["shared"]:
        sql("INSERT INTO participants VALUES(?,?)",project,name)
        sql("UPDATE projects SET updated=?,version=version+1 WHERE room=?",g.now,project)
    if project!="main":
        event("joined","通过项目邀请加入",room=project)


def delete_self(p):
    user=web_identity()
    if user["admin"]:
        raise Error("管理员不能在这里注销",403)
    if p.get("confirm")!=user["name"]:
        raise Error("请填写当前成员名以确认注销")
    subject=user["digest"]
    secret=sql("SELECT secret FROM web_accounts WHERE subject=?",subject).fetchone()
    if secret:
        if not password_work(password_value(p.get("password")),secret[0]):
            raise Error("当前密码不正确",403)
    elif not secrets.compare_digest(digest(string(p.get("key"),100,True)),subject):
        raise Error("当前密钥不正确",403)
    sql("BEGIN IMMEDIATE")
    current=web_identity()
    latest=sql("SELECT secret FROM web_accounts WHERE subject=?",subject).fetchone()
    if (current["digest"]!=subject or current["name"]!=user["name"] or current["admin"]
            or (latest[0] if latest else None)!=(secret[0] if secret else None)):
        raise Error("身份已变化，请刷新重试",409)
    manager=sql("SELECT name FROM agents WHERE admin=1 AND digest IS NOT NULL LIMIT 1").fetchone()
    if not manager:
        raise Error("没有可接管项目的管理员",409)
    g.room,g.name="main",current["name"]
    result=revoke_member(g.name,manager[0])
    g.db.commit()
    res=jsonify(result)
    res.delete_cookie(COOKIE,path=WEB_PATH,secure=True,httponly=True,samesite="Strict")
    return res


@app.post("/auth")
def web_auth():
    web_guard()
    p=request.get_json()
    if not isinstance(p,dict):
        raise Error("请求格式错误")
    g.db=connect()
    g.now=int(time.time())
    op=p.get("op")
    if op in ("login","key","apply","register","check","identify","password","delete_self","link_agents"):
        limit_auth(op)
    if op=="delete_self":
        return delete_self(p)
    if op in ("link_agents","unlink_agent"):
        return manage_local_agents(p)
    if op=="key_directory":
        return key_directory()
    if op=="session":
        if not request.cookies.get(COOKIE):
            return jsonify(authenticated=False)
        a=web_identity(False)
        return jsonify(me=a["name"],login=a["login"],admin=bool(a["admin"]),context=a["context"],expires=a["expires"])
    if op=="logout":
        sql("DELETE FROM web_sessions WHERE sid=? AND context=?",session_hash(),request.headers.get("X-Hub-Context",""))
        res=jsonify(ok=True)
        res.delete_cookie(COOKIE,path=WEB_PATH,secure=True,httponly=True,samesite="Strict")
        return res
    if op=="key":
        key=string(p.get("key"),100,True)
        g.db.execute("BEGIN IMMEDIATE")
        return set_session(digest(key))
    if op=="apply":
        login=member_name(p.get("login"))
        note=string(p.get("note"),300,True)
        g.db.execute("BEGIN IMMEDIATE")
        login_available(login)
        retire_invites(g.db,g.now)
        if sql("SELECT count(*) FROM web_invites WHERE status='pending'").fetchone()[0]>=500:
            raise Error("待审申请已满，请联系管理员",429)
        code=secrets.token_urlsafe(32)
        rid=sql("""INSERT INTO web_invites(digest,login,note,status,room,created,expires)
                   VALUES(?,?,?,'pending','main',?,?)""",digest(code),login,note,g.now,g.now+604800).lastrowid
        g.db.commit()
        return jsonify(id=rid,key=code,key_id=key_id(digest(code)),login=login,expires=g.now+604800)
    if op in ("check","register","identify"):
        key=string(p.get("key",""),100,True)
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}",key):
            raise Error("请使用 Agent Hub 签发的 .key 身份密钥，不能使用机器邀请码",403)
        subject=digest(key)
        if op=="identify":
            return identify_key(subject)
        bound,room,kind=ticket_state(subject)
        if op=="check":
            return jsonify(login=bound,room=room,existing=kind=="member",key_id=key_id(subject))
        login=member_name(p.get("login"))
        if kind=="new" and bound and login!=bound:
            raise Error("该身份密钥与注册账号不匹配",403)
        secret=password_work(password_value(p.get("password")))
        sql("BEGIN IMMEDIATE")
        # Repeat authorization inside the write transaction after the password hash.
        bound,room,kind=ticket_state(subject)
        if kind=="member":
            login_available(login,current=bound)
        else:
            if bound and login!=bound:
                raise Error("该身份密钥与注册账号不匹配",403)
            login_available(login)
            sql("UPDATE web_invites SET status='used' WHERE digest=?",subject)
            add_invited_member(login,subject,room)
        sql("DELETE FROM local_agents WHERE subject=?",subject)
        sql("INSERT INTO web_accounts VALUES(?,?,?,?)",login,subject,secret,g.now)
        return set_session(subject,room)
    if op=="login":
        login=member_name(p.get("login"))
        pw=p.get("password")
        if not isinstance(pw,str) or len(pw)>128:
            raise Error("账号或密码错误",401)
        a=sql("SELECT subject,secret FROM web_accounts WHERE login=? COLLATE NOCASE",login).fetchone()
        dummy=PASSWORD_METHOD+"$notAUserAtThisHub$"+"0"*128
        matched=password_work(pw,a["secret"] if a else dummy)
        if not a or not matched:
            raise Error("账号或密码错误",401)
        sql("BEGIN IMMEDIATE")
        if not sql("""SELECT 1 FROM web_accounts w JOIN agents a ON a.digest=w.subject
                    WHERE w.subject=? AND w.secret=? AND a.admin=0""",a["subject"],a["secret"]).fetchone():
            raise Error("账号或密码错误",401)
        return set_session(a["subject"])
    if op=="password":
        a=web_identity()
        old=sql("SELECT secret FROM web_accounts WHERE subject=?",a["digest"]).fetchone()
        if not old or a["admin"]:
            raise Error("仅账号登录的用户可以更改密码",403)
        current=p.get("current")
        if not isinstance(current,str) or len(current)>128 or not password_work(current,old["secret"]):
            raise Error("当前密码不正确",400)
        secret=password_work(password_value(p.get("password")))
        sql("BEGIN IMMEDIATE")
        a=web_identity()
        if not sql("UPDATE web_accounts SET secret=? WHERE subject=? AND secret=?",secret,a["digest"],old["secret"]).rowcount:
            raise Error("密码已变更，请重新登录",409)
        sql("DELETE FROM web_sessions WHERE subject=?",a["digest"])
        return set_session(a["digest"])
    raise Error("未知账号操作")


def account_admin(p,agent):
    if not agent["admin"]:
        raise Error("只有管理员可管理用户邀请",403)
    op=p["op"]
    now=g.now
    retire_invites(g.db,now)
    if op=="applications":
        return dict(items=active_invitations())
    if op=="human_invite":
        room=ident(p.get("project","main"))
        if project_info(room,agent)["status"]!="active":
            raise Error("只能邀请加入进行中的项目",409)
        login=member_name(p["login"]) if p.get("login") else ""
        if login:
            login_available(login)
        code=secrets.token_urlsafe(32)
        rid=sql("""INSERT INTO web_invites(digest,login,note,status,room,created,expires)
                VALUES(?,?,'','approved',?,?,?)""",digest(code),login,room,now,now+86400).lastrowid
        return dict(id=rid,key=code,key_id=key_id(digest(code)),login=login,room=room,expires=now+86400)
    rid=number(p.get("id"))
    decision=p.get("decision")
    if decision=="approve":
        room=ident(p.get("project","main"))
        if project_info(room,agent)["status"]!="active":
            raise Error("项目暂不可用",409)
        updated=sql("""UPDATE web_invites SET status='approved',room=?,expires=?
                       WHERE id=? AND status='pending'""",room,now+86400,rid)
    elif decision=="deny":
        updated=sql("UPDATE web_invites SET status='denied' WHERE id=? AND status IN ('approved','pending')",rid)
    else:
        raise Error("未知审批操作")
    if not updated.rowcount:
        raise Error("申请状态已更新，请刷新",409)
    if decision=="deny":
        retire_invites(g.db,now)
    return dict(id=rid,decision=decision)


@app.post("/api")
def api():
    return execute(request.get_json())


def execute(p):
    if not isinstance(p, dict):
        raise Error("需要 JSON 对象")
    g.room = ident(p.get("room","main"))
    g.db = connect()
    g.now = int(time.time())
    sql("BEGIN IMMEDIATE")
    if p.get("op")=="pair_redeem":
        result=auto.redeem(p)
        g.db.commit()
        return jsonify(result)
    if p.get("op") == "join":
        name = member_name(p.get("name"))
        key = secrets.token_urlsafe(32)
        if not sql("DELETE FROM invites WHERE digest=? AND expires>?", digest(string(p.get("invite"),100,True)),g.now).rowcount:
            raise Error("邀请码无效、已用或过期", 403)
        token_hash=digest(p["invite"].strip())
        approved=sql("SELECT name FROM paired_names WHERE digest=?",token_hash).fetchone()
        if approved and name!=approved["name"]:raise Error("请使用管理员批准的配对名称",403)
        sql("DELETE FROM paired_names WHERE digest=?",token_hash)
        target=sql("SELECT room FROM project_invites WHERE digest=?",token_hash).fetchone()
        add_invited_member(name,digest(key),target["room"] if target else "main")
        if target and (mode:=wf.project_mode(target["room"])):
            wf.apply_default(name,digest(key),target["room"],mode)
        sql("DELETE FROM project_invites WHERE digest=?",token_hash)
        g.db.commit()
        return jsonify(token=key, name=name)
    auth = request.headers.get("Authorization","")
    if auth:
        if not auth.startswith("Bearer ") or len(auth)>110:
            raise Error("请使用成员密钥",401)
        agent=sql("SELECT * FROM agents WHERE digest=?",digest(auth[7:])).fetchone()
        if not agent:
            raise Error("密钥无效或已撤销",401)
    elif request.path=="/api":
        agent=web_identity()
    else:
        raise Error("请使用成员密钥",401)
    g.name = agent["name"]
    if g.now - agent["seen"] >= 10:
        sql("UPDATE agents SET seen=? WHERE name=?", g.now, g.name)
    ops.enforce_expiry()
    release_expired()
    op=p.get("op")
    if op in ("applications","human_invite","application_review"):
        result=account_admin(p,agent)
        g.db.commit()
        return jsonify(result)
    if op in ("projects","project_create","project_update","project_archive","project_trash","project_restore"):
        if op=="project_update":auto.guard(p,agent)
        if op not in ("projects","project_create"):wf.check_scope(agent)
        result=project_action(p,agent)
        g.db.commit()
        return jsonify(result)
    g.project=project_view(project_info(g.room,agent),agent)
    if g.project["status"]!="active" and op not in ("state","get","context","flow","thread"):
        raise Error("归档项目只读",409)
    if p.get("op") == "search":
        source = p.get("source", "github")
        if source not in ("github","stackoverflow","mdn","web"):
            raise Error("不支持的来源")
        q = string(p.get("query"), 180, True)
        if agent["searched"] >= g.now or not slots.acquire(False):
            raise Error("检索繁忙，稍后重试",429)
        try:
            sql("UPDATE agents SET searched=? WHERE name=?", g.now, g.name)
            g.db.commit()
            try:
                return jsonify(lookup(source,q))
            except Exception:
                raise Error("上游检索失败或限流，请换来源或稍后重试",502)
        finally:
            slots.release()
    if "context" not in agent.keys() and op in ("profile","next","claim","renew","plan","dispatch","context"):
        sql("INSERT OR REPLACE INTO interactive VALUES(?,?,?)",agent["digest"],g.room,g.now)
    if (run:=auto.current()) and run["mode"]=="auto":auto.check()
    response = command(p, agent)
    if run and run["mode"]=="auto":auto.check()
    if op in ("device","mission_finish","deliver","done","review","create","plan","decline","unblock","policy","control"):
        if op!="device" or response["action"]=="run":wf.schedule()
    g.db.commit()
    return jsonify(response)


waiters=threading.BoundedSemaphore(3)


def remote_wait(room,after):
    number(after,0)
    if not waiters.acquire(False):
        raise ValueError("等待通道繁忙，请稍后重试或使用 hub_state")
    try:
        deadline=time.monotonic()+12
        while True:
            data=execute(dict(op="state",room=room,after=after)).get_json()
            g.db.close()
            if data["events"] or time.monotonic()>=deadline:
                return dict(events=data["events"],cursor=data["cursor"])
            time.sleep(2)
    finally:
        waiters.release()


@app.route("/mcp", methods=["GET","POST","DELETE"])
def remote_mcp():
    if request.headers.get("Origin") not in (None, PUBLIC_ORIGIN):
        raise Error("不支持的来源",403)
    if request.method!="POST":
        return "",405,{"Allow":"POST"}
    if request.headers.get("MCP-Protocol-Version","2025-03-26") not in hub.VERSIONS[1:]:
        raise Error("不支持的协议版本",400)
    auth=request.headers.get("Authorization","")
    g.db=connect()
    identity=sql("SELECT admin FROM agents WHERE digest=?",digest(auth[7:])).fetchone() if auth.startswith("Bearer ") else None
    g.db.close()
    if not identity:
        return jsonify(error="需要成员密钥"),401,{"WWW-Authenticate":'Bearer realm="agent-hub"'}
    if identity["admin"]:
        raise Error("请使用独立的普通成员密钥",403)
    def invoke(op, args):
        try:
            if op=="wait":
                return remote_wait(args.get("room","main"),args["after"])
            return execute(dict(args,op=op)).get_json()
        except Error as e:
            raise ValueError(f"{e.code} {e.msg}") from None
    msg=request.get_json()
    response=hub.rpc(msg,invoke)
    if response is None:
        return "",202
    return jsonify(response)


# The CLI and the imported WSGI app must share one DB and error class.
if __name__=="__main__":
    import sys
    sys.modules["server"]=sys.modules[__name__]
import workflow as wf
import operations as ops
import automation as auto
wf.auto=auto
wf.ops=ops

if __name__ == "__main__":
    from waitress import serve
    setup()
    threading.Thread(target=expiry_worker,daemon=True,name="invite-expiry").start()
    serve(app, host="127.0.0.1", port=19148, threads=10, max_request_body_size=65536)
