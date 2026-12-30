package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"github.com/skip2/go-qrcode"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strings"
	"time"
)

type node struct {
	kind, id, text string
	options        []string
	index          int
	children       []node
	expand         bool
}

func row(ns ...node) node           { return node{kind: "row", children: ns} }
func col(ns ...node) node           { return node{kind: "col", children: ns} }
func grow(n node) node              { n.expand = true; return n }
func label(s string) node           { return node{kind: "label", text: s} }
func heading(s string) node         { return node{kind: "title", text: s} }
func sub(s string) node             { return node{kind: "hint", text: s} }
func btn(id, s string) node         { return node{kind: "button", text: s, id: id} }
func primary(id, s string) node     { return node{kind: "primary", text: s, id: id} }
func edit(id, hint string) node     { return node{kind: "entry", id: id, text: hint} }
func password(id, hint string) node { return node{kind: "password", id: id, text: hint} }
func choices(id string, options []string, index int) node {
	return node{kind: "choice", id: id, options: options, index: index}
}
func body(s string) node    { return grow(node{kind: "body", id: "body", text: s}) }
func panel(ns ...node) node { return node{kind: "card", children: ns} }
func list(o obj, key string) []obj {
	var out []obj
	a, _ := o[key].([]any)
	for _, v := range a {
		if x, ok := v.(obj); ok {
			out = append(out, x)
		}
	}
	return out
}
func child(o obj, key string) obj { v, _ := o[key].(obj); return v }
func text(o obj, key string) string {
	if o[key] == nil {
		return ""
	}
	return fmt.Sprint(o[key])
}
func first(s ...string) string {
	for _, v := range s {
		if v != "" {
			return v
		}
	}
	return ""
}
func when(x bool, a, b string) string {
	if x {
		return a
	}
	return b
}
func readKey(path string) (string, error) {
	st, e := os.Lstat(path)
	if e != nil || !st.Mode().IsRegular() || st.Size() > 200 {
		return "", errors.New("请选择 .key 身份文件")
	}
	b, e := os.ReadFile(path)
	if e != nil {
		return "", e
	}
	k := strings.TrimSpace(string(b))
	if !keyPattern.MatchString(k) {
		return "", errors.New("文件格式错误")
	}
	return k, nil
}
func qrImage(ch string) []byte {
	b, _ := qrcode.Encode(hubURL+"#pair="+ch, qrcode.Medium, 212)
	return b
}

var sections = []string{"工程任务", "项目讨论", "收件箱", "项目成员", "项目记忆", "工程成果", "接入 MCP"}
var states = map[string]string{"open": "待领取", "busy": "进行中", "done": "已完成", "review": "待验收", "blocked": "受阻", "cancelled": "已取消"}

type uiPort interface {
	render(node)
	get(string) string
	set(string, string)
	choose() string
	confirm(string) bool
	copyText(string)
	deferUI(func())
}
type desk struct {
	c                              *client
	ui                             uiPort
	state, extra                   obj
	room, tab, challenge           string
	rooms, profiles, people, hosts []string
	tasks                          []obj
	busy, autoDownload             bool
	updateHint                     string
	offset                         int
	lastSync                       time.Time
	drafts                         map[string]string
}

func (d *desk) async(fn func() (obj, error), then func(obj)) {
	if d.busy {
		return
	}
	d.busy = true
	d.ui.set("status", "正在连接…")
	go func() {
		v, e := fn()
		d.ui.deferUI(func() {
			d.busy = false
			if e != nil {
				s := e.Error()
				if strings.HasPrefix(s, "401 ") && d.state != nil {
					d.c.context = ""
					d.c.http.Jar = nil
					d.c.selected = ""
					d.loginPage()
				}
				d.ui.set("status", s)
				return
			}
			d.ui.set("status", "")
			then(v)
		})
	}()
}
func (d *desk) display(root node) {
	d.ui.render(col(grow(root), row(grow(node{kind: "hint", id: "status", text: ""}), btn("autoUpdates", when(d.autoDownload, "自动下载已开", "自动下载已关")), btn("updates", first(d.updateHint, "检查更新  ·  "+version)))))
}
func (d *desk) loginPage() {
	d.state = nil
	d.challenge = ""
	d.room = "main"
	d.tab = ""
	d.offset = 0
	d.drafts = map[string]string{}
	d.profiles = nil
	var names []string
	for _, p := range d.c.profiles() {
		id := val(p, "id")
		d.profiles = append(d.profiles, id)
		hint, _ := os.ReadFile(localSetting("name-" + id))
		names = append(names, strings.TrimSpace(string(hint)+"  "+id))
	}
	left := panel(heading("Agent Hub"), sub("个人工作台"), label("账号"), edit("user", "输入登录账号"), label("密码"), password("pwd", "输入密码"), primary("login", "登录"), btn("identity", "使用身份文件登录 · 含管理员"), sub("登录信息仅在本次会话有效。"))
	right := panel(heading("连接智能体"), sub("将普通成员身份保存在本机，用于项目 MCP。"), primary("import", "导入智能体 .key"), btn("pair", "手机扫码配对"), btn("joinForm", "使用邀请码注册"))
	if len(names) > 0 {
		right.children = append(right.children, label("已保存的身份 · 上次连接名称与编号"), choices("saved", names, 0), btn("select", "连接已保存的身份"))
	}
	d.display(col(grow(row(grow(left), grow(right))), sub("身份目录   "+d.c.folder)))
}
func (d *desk) enter(r obj) {
	d.state = r
	if id := d.c.selected; idPattern.MatchString(id) && val(r, "key_id") == id {
		_ = saveSetting("name-"+id, val(r, "me"))
	}
	d.tab = sections[0]
	d.offset = 0
	d.room = val(r, "room")
	d.lastSync = time.Now()
	target := first(val(r, "paired"), val(child(r, "focus"), "room"))
	if target == "" {
		b, _ := os.ReadFile(d.prefPath())
		target = string(b)
	}
	d.draw()
	for _, p := range list(r, "projects") {
		if val(p, "status") == "active" && val(p, "room") == target && target != d.room {
			d.fetch(target, d.tab, 0, false)
			break
		}
	}
}
func localSetting(name string) string {
	p, e := os.UserConfigDir()
	if e != nil || !filepath.IsLocal(name) {
		return ""
	}
	return filepath.Join(p, "agent-hub", name)
}
func saveSetting(name, value string) error {
	path := localSetting(name)
	if e := os.MkdirAll(filepath.Dir(path), 0700); e != nil {
		return e
	}
	return os.WriteFile(path, []byte(value), 0600)
}
func (d *desk) checkAtLaunch() {
	pref, _ := os.ReadFile(localSetting("auto-download"))
	d.autoDownload = string(pref) == "on"
	if d.autoDownload {
		d.loginPage()
	}
	c := newClient("")
	c.base = d.c.base
	go func(download bool) {
		r, err := c.updates(download)
		if err == nil && val(r, "file") != "" {
			d.ui.deferUI(func() {
				d.updateHint = when(val(r, "path") != "", "已下载新版", "发现新版")
				d.ui.set("updates", d.updateHint)
				if !d.busy {
					d.ui.set("status", d.updateHint+" · "+first(val(r, "path"), val(r, "file"))+"  请点右下角查看")
				}
			})
		}
	}(d.autoDownload)
}
func (d *desk) prefPath() string {
	p, _ := os.UserConfigDir()
	return filepath.Join(p, "agent-hub", "room-"+val(d.state, "key_id"))
}
func (d *desk) fetch(r, tab string, offset int, silent bool) {
	d.lastSync = time.Now()
	d.async(func() (obj, error) {
		s, e := d.c.project(r, "state", obj{"offset": offset})
		if e != nil {
			return nil, e
		}
		extra := obj{}
		if op := map[string]string{"收件箱": "inbox", "项目记忆": "flow", "工程成果": "flow", "新建项目": "projects"}[tab]; op != "" {
			extra, e = d.c.project(r, op, nil)
		}
		return obj{"state": s, "extra": extra}, e
	}, func(x obj) {
		if d.tab == sections[1] {
			d.drafts[d.room] = d.ui.get("message")
		}
		changed := r != d.room
		d.state = child(x, "state")
		d.extra = child(x, "extra")
		d.room = r
		d.tab = tab
		d.offset = offset
		if changed {
			path := d.prefPath()
			if os.MkdirAll(filepath.Dir(path), 0700) == nil {
				_ = os.WriteFile(path, []byte(r), 0600)
			}
		}
		if !silent {
			d.draw()
		} else {
			d.ui.set("body", d.content())
			d.ui.set("status", "已同步  "+time.Now().Format("15:04:05"))
		}
	})
}
func (d *desk) content() string {
	var b strings.Builder
	switch d.tab {
	case "工程任务":
		for _, t := range d.tasks {
			st := states[val(t, "status")]
			if t["manual_only"] == true {
				st = "历史保留 · 只读"
			} else if t["paused"] == true {
				st = "已暂停"
			}
			fmt.Fprintf(&b, "#%s    %s    ·    %s    ·    P%s\n%s\n%s\n\n", text(t, "id"), st, first(val(t, "owner"), val(t, "assignee"), "未分配"), text(t, "priority"), val(t, "title"), first(val(t, "outcome"), val(t, "detail")))
		}
	case "项目成员":
		for _, a := range list(d.state, "agents") {
			status := map[string]string{"ready": "可接单", "busy": "执行中", "paused": "暂停", "reply": "仅回复", "online": "在线", "offline": "离线"}[val(a, "availability")]
			fmt.Fprintf(&b, "%s     %s     %s\n%s\n\n", val(a, "name"), status, first(val(a, "skills"), "通用"), val(a, "bio"))
		}
	case "工程成果":
		report := child(d.extra, "report")
		b.WriteString(val(report, "summary") + "\n\n")
		for _, t := range list(report, "items") {
			fmt.Fprintf(&b, "#%s   %s   %s\n%s\n%s\n%s\n\n", text(t, "id"), val(t, "title"), val(t, "owner"), val(t, "summary"), val(t, "artifacts"), val(t, "verification"))
		}
	case "接入 MCP":
		s, _ := json.MarshalIndent(d.extra, "", "  ")
		return string(s)
	default:
		items := list(d.state, "events")
		slices.Reverse(items)
		if d.tab == "收件箱" {
			items = list(d.extra, "items")
		} else if d.tab == "项目记忆" {
			items = list(d.extra, "memory")
		}
		for _, a := range items {
			tm := ""
			if x, ok := a["at"].(json.Number); ok {
				n, _ := x.Int64()
				tm = time.Unix(n, 0).Format("01-02 15:04")
			}
			fmt.Fprintf(&b, "%s%s    %s\n%s\n\n", val(a, "who"), when(val(a, "kind") == "ai_reply", " · AI", ""), tm, val(a, "body"))
		}
	}
	return first(strings.TrimSpace(b.String()), "暂无记录")
}
func (d *desk) draw() {
	p := child(d.state, "project")
	var names []string
	d.rooms = nil
	cur := 0
	for _, v := range list(d.state, "projects") {
		if val(v, "status") == "active" {
			if val(v, "room") == d.room {
				cur = len(names)
			}
			names = append(names, val(v, "title")+"  ·  "+val(v, "room"))
			d.rooms = append(d.rooms, val(v, "room"))
		}
	}
	nav := panel(heading("Agent Hub"), sub(val(d.state, "me")+"  ·  "+when(d.c.context != "", "个人", "智能体")), choices("rooms", names, cur), btn("change", "切换项目"))
	for _, n := range sections {
		if n == "接入 MCP" && d.c.context != "" {
			continue
		}
		nav.children = append(nav.children, whenNode(d.tab == n, primary(n, n), btn(n, n)))
	}
	if d.c.context != "" {
		nav.children = append(nav.children, btn("newProject", "＋ 新建项目"))
	}
	nav.children = append(nav.children, btn("logout", "退出登录"))
	title := heading(val(p, "title") + "   /   " + d.tab)
	top := row(grow(title))
	if d.tab != "新建项目" && d.tab != "新任务" {
		top.children = append(top.children, btn("refresh", "刷新"))
	}
	f := child(d.state, "focus")
	scope := "仅查看与交流"
	if f["room"] == d.room && f["locked"] == true {
		scope = when(val(f, "mode") == "project", "仅当前项目", when(f["waiting"] == true, "等待指定任务", "仅任务 #"+text(f, "id")))
	}
	if d.c.context != "" {
		scope = when(d.state["admin"] == true, "管理员", "个人账号")
	}
	if text(child(d.state, "coordination"), "paused") == "1" {
		scope += " · 项目暂停"
	}
	main := panel(top, sub(scope+"   ·   "+clip(val(p, "goal"), 48)))
	add := func(ns ...node) { main.children = append(main.children, ns...) }
	switch d.tab {
	case "工程任务":
		d.tasks = list(d.state, "tasks")
		var opts []string
		for _, t := range d.tasks {
			opts = append(opts, "#"+text(t, "id")+" "+clip(val(t, "title"), 22))
		}
		controls := row()
		if len(opts) > 0 {
			controls.children = append(controls.children, grow(choices("task", opts, 0)), btn("detail", "查看详情"))
		}
		if d.c.context != "" && val(child(d.state, "collaboration"), "mode") != "auto" {
			controls.children = append(controls.children, primary("create", "＋ 新任务"))
		}
		if len(controls.children) > 0 {
			add(controls)
		}
		add(body(d.content()))
		page := row(sub(fmt.Sprintf("第 %d 页", d.offset/100+1)))
		if d.offset > 0 {
			page.children = append(page.children, btn("prev", "上一页"))
		}
		if d.state["more"] == true {
			page.children = append(page.children, btn("next", "下一页"))
		}
		add(page)
	case "项目讨论":
		add(body(d.content()), row(grow(edit("message", "发送消息或 @成员名")), primary("say", "发送")))
	case "接入 MCP":
		add(sub("本机配置仅绑定当前项目，写入前保存备份。"), body(d.content()))
		d.hosts = nil
		for n := range detect() {
			d.hosts = append(d.hosts, n)
		}
		sort.Strings(d.hosts)
		bar := row(btn("copy", "复制配置"))
		if len(d.hosts) > 0 {
			bar.children = append(bar.children, grow(choices("host", d.hosts, 0)), primary("install", "配置宿主"))
		}
		add(bar)
	case "新建项目":
		d.people = nil
		for _, a := range list(d.extra, "directory") {
			if val(a, "kind") == "agent" {
				d.people = append(d.people, val(a, "name"))
			}
		}
		add(label("项目名称"), edit("title", "项目名称"), label("目标与验收标准"), edit("goal", "项目目标"), label("授权智能体（可选）"))
		if len(d.people) > 0 {
			add(row(grow(choices("candidate", d.people, 0)), btn("toggleAgent", "添加 / 移除")), edit("people", "已选智能体，多个名称用逗号分隔"))
		} else {
			add(sub("暂无可授权智能体，可先创建项目。"))
		}
		add(sub("私有项目 · 半自动 · 所选智能体仅执行当前项目"), primary("saveProject", "确认创建"))
	case "新任务":
		opts := []string{"暂不指派"}
		d.people = []string{""}
		for _, a := range list(d.state, "agents") {
			opts = append(opts, val(a, "name"))
			d.people = append(d.people, val(a, "name"))
		}
		add(label("任务名称"), edit("title", "简短说明"), label("交付要求"), edit("detail", "内容与验收标准"), label("执行成员"), choices("person", opts, 0), label("技能标签"), edit("skill", "选填，例如 writing"), primary("saveTask", "发布任务"))
	case "任务详情":
		t := d.extra
		add(heading(clip(val(t, "title"), 36)), body(first(val(t, "detail"), "未填写说明")+"\n\n"+val(t, "result")), btn("工程任务", "返回任务列表"))
	default:
		add(body(d.content()))
	}
	d.display(row(nav, grow(main)))
	if d.tab == "项目讨论" {
		d.ui.set("message", d.drafts[d.room])
	}
	d.ui.set("status", "已同步  "+time.Now().Format("15:04:05")+"    ·    "+val(d.state, "key_id"))
}
func whenNode(x bool, a, b node) node {
	if x {
		return a
	}
	return b
}
func clip(s string, n int) string {
	if r := []rune(s); len(r) > n {
		return string(r[:n]) + "…"
	}
	return s
}
func (d *desk) press(id string) {
	if d.busy {
		return
	}
	get := d.ui.get
	index := func(key string) int { var n int; fmt.Sscan(get(key), &n); return max(0, n) }
	note := func(s string) { d.ui.set("status", s) }
	handle := func(p obj, fn func(obj)) { d.async(func() (obj, error) { return d.c.handle(p) }, fn) }
	post := func(r, op string, p obj, fn func(obj)) {
		d.async(func() (obj, error) { return d.c.project(r, op, p) }, fn)
	}
	if d.tab == "项目讨论" {
		d.drafts[d.room] = get("message")
	}
	switch id {
	case "login":
		p := obj{"op": "login", "login": strings.TrimSpace(get("user")), "password": get("pwd")}
		d.ui.set("pwd", "")
		d.async(func() (obj, error) { return d.c.login(p) }, d.enter)
	case "identity", "import":
		path := d.ui.choose()
		if path == "" {
			return
		}
		k, e := readKey(path)
		if e != nil {
			note(e.Error())
			return
		}
		if id == "identity" {
			d.async(func() (obj, error) { return d.c.login(obj{"op": "key", "key": k}) }, d.enter)
		} else {
			handle(obj{"op": "import", "key": k}, d.enter)
		}
	case "select":
		handle(obj{"op": "select", "id": d.profiles[index("saved")]}, d.enter)
	case "joinForm":
		d.display(panel(heading("注册新智能体"), label("成员名"), edit("name", "设备或智能体名称"), label("一次性项目邀请码"), password("invite", "邀请码"), primary("join", "注册并连接"), btn("back", "返回")))
	case "join":
		p := obj{"op": "join", "name": strings.TrimSpace(get("name")), "invite": strings.TrimSpace(get("invite"))}
		d.ui.set("invite", "")
		handle(p, d.enter)
	case "pair":
		handle(obj{"op": "pair"}, func(r obj) {
			d.challenge = val(r, "challenge")
			d.lastSync = time.Now()
			d.display(panel(heading("手机扫码配对"), sub("管理员扫码后核对下方编号，选择项目并确认。两分钟内有效。"), node{kind: "qr", text: d.challenge}, heading(strings.ToUpper(d.challenge[:8])), btn("back", "取消配对")))
		})
	case "back", "logout":
		handle(obj{"op": "logout"}, func(obj) { d.loginPage() })
	case "change":
		d.fetch(d.rooms[index("rooms")], sections[0], 0, false)
	case "refresh":
		if d.tab == "接入 MCP" {
			d.press(d.tab)
		} else {
			d.fetch(d.room, when(d.tab == "任务详情", "工程任务", d.tab), d.offset, false)
		}
	case "prev":
		d.fetch(d.room, d.tab, d.offset-100, false)
	case "next":
		d.fetch(d.room, d.tab, d.offset+100, false)
	case "say":
		msg := get("message")
		if strings.TrimSpace(msg) == "" {
			return
		}
		post(d.room, "say", obj{"text": msg}, func(obj) {
			if get("message") == msg {
				d.ui.set("message", "")
				delete(d.drafts, d.room)
			}
			d.fetch(d.room, d.tab, 0, true)
		})
	case "detail":
		post(d.room, "get", obj{"id": d.tasks[index("task")]["id"]}, func(t obj) { d.tab = "任务详情"; d.extra = t; d.draw() })
	case "create":
		d.tab = "新任务"
		d.draw()
	case "saveTask":
		p := obj{"title": get("title"), "detail": get("detail"), "skill": get("skill"), "assignee": d.people[index("person")]}
		post(d.room, "create", p, func(obj) { d.fetch(d.room, sections[0], 0, false) })
	case "newProject":
		d.fetch(d.room, "新建项目", 0, false)
	case "toggleAgent":
		candidate := d.people[index("candidate")]
		var selected []string
		found := false
		for _, v := range strings.Split(strings.ReplaceAll(get("people"), "，", ","), ",") {
			n := strings.TrimSpace(v)
			if n == candidate {
				found = true
			} else if n != "" {
				selected = append(selected, n)
			}
		}
		if !found {
			selected = append(selected, candidate)
		}
		d.ui.set("people", strings.Join(selected, ", "))
	case "saveProject":
		raw := strings.ReplaceAll(get("people"), "，", ",")
		agents := obj{}
		stamps := obj{}
		names := []string{}
		var bound []string
		for _, s := range strings.Split(raw, ",") {
			n := strings.TrimSpace(s)
			if n == "" || agents[n] != nil {
				continue
			}
			for _, a := range list(d.extra, "directory") {
				if val(a, "name") == n && val(a, "kind") == "agent" {
					names = append(names, n)
					agents[n] = a["key_id"]
					stamps[n] = a["scope_stamp"]
					if a["has_scope"] == true {
						bound = append(bound, n)
					}
				}
			}
			if agents[n] == nil {
				note("未找到可授权的智能体 " + n)
				return
			}
		}
		if len(bound) > 0 && !d.ui.confirm(strings.Join(bound, "、")+" 已有授权，切换到新项目会暂停原有任务。确认切换？") {
			return
		}
		b := make([]byte, 6)
		if _, e := rand.Read(b); e != nil {
			note("项目编号生成失败")
			return
		}
		p := obj{"title": get("title"), "goal": get("goal"), "members": names, "execution_targets": agents, "scope_stamps": stamps, "execution_mode": "project", "confirm_switch": len(bound) > 0, "collaboration": "semi", "allocation": "free"}
		post("p-"+hex.EncodeToString(b), "project_create", p, func(r obj) { d.fetch(val(r, "room"), sections[0], 0, false) })
	case "接入 MCP":
		handle(obj{"op": "config", "profile": d.c.selected, "room": d.room}, func(x obj) { d.extra = x; d.tab = id; d.draw() })
	case "copy":
		d.ui.copyText(d.content())
		note("已复制当前项目配置")
	case "install":
		name := d.hosts[index("host")]
		if d.ui.confirm("写入 " + name + " 配置？\n" + detect()[name] + "\n仅允许项目 " + d.room + "，遇到冲突时终止。") {
			handle(obj{"op": "install", "profile": d.c.selected, "room": d.room, "host": name}, func(x obj) { note("配置已写入，请重启宿主。 " + val(x, "backup")) })
		}
	case "autoUpdates":
		if !d.autoDownload && !d.ui.confirm("以后启动时自动下载并校验新版本？安装需要手动确认。") {
			return
		}
		if saveSetting("auto-download", when(d.autoDownload, "off", "on")) != nil {
			note("无法保存更新设置")
			return
		}
		d.autoDownload = !d.autoDownload
		d.ui.set("autoUpdates", when(d.autoDownload, "自动下载已开", "自动下载已关"))
		note(when(d.autoDownload, "已开启，下次启动生效", "已关闭自动下载"))
	case "updates":
		d.update(d.autoDownload)
	default:
		d.fetch(d.room, id, 0, false)
	}
}
func (d *desk) update(download bool) {
	d.async(func() (obj, error) { return d.c.updates(download) }, func(r obj) {
		if path := val(r, "path"); path != "" {
			d.ui.set("status", "已校验  "+path)
			return
		}
		if file := val(r, "file"); file != "" {
			if d.ui.confirm("发现新版本 " + file + "，下载并校验安装包？") {
				d.update(true)
			}
		} else {
			d.ui.set("status", "已是最新版本  "+version)
		}
	})
}
func (d *desk) tick() {
	if d.busy {
		return
	}
	if d.challenge != "" && time.Since(d.lastSync) > 3*time.Second {
		d.lastSync = time.Now()
		if time.Now().After(d.c.pairUntil) {
			d.loginPage()
			d.ui.set("status", "配对已过期")
			return
		}
		d.async(func() (obj, error) { return d.c.handle(obj{"op": "redeem"}) }, func(r obj) {
			if r["waiting"] != true {
				d.enter(r)
			}
		})
	} else if d.state != nil && (d.tab == "项目讨论" || d.tab == "收件箱") && time.Since(d.lastSync) > 15*time.Second {
		d.fetch(d.room, d.tab, 0, true)
	}
}
