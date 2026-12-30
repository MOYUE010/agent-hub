// Agent Hub desktop client. No external runtime or listening LAN port.
package main

import (
	"bufio"
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"net/http/cookiejar"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

const version = "4.3.0"
const hubURL = "https://hub.example.org/agent-hub/"

var idPattern = regexp.MustCompile(`^[A-F0-9]{4}(-[A-F0-9]{4}){3}$`)
var keyPattern = regexp.MustCompile(`^[a-zA-Z0-9_-]{43}$`)
var roomPattern = regexp.MustCompile(`^[A-Za-z0-9][a-zA-Z0-9_.-]{0,47}$`)

type obj = map[string]any
type client struct {
	base, folder string
	http         *http.Client
	mu           sync.Mutex
	selected     string
	proof        string
	pairUntil    time.Time
	context      string
}

func newClient(folder string) *client {
	return &client{base: hubURL, folder: folder, http: &http.Client{Timeout: 30 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
}
func (c *client) post(route, key string, payload any) (obj, error) {
	raw, err := json.Marshal(payload)
	if err != nil {
		return nil, err
	}
	req, err := http.NewRequest("POST", c.base+route, bytes.NewReader(raw))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json")
	if route == "auth" || (key == "" && c.context != "") {
		req.Header.Set("X-Hub-Web", "1")
		req.Header.Set("X-Hub-Context", c.context)
	}
	if key != "" {
		req.Header.Set("Authorization", "Bearer "+key)
	}
	res, err := c.http.Do(req)
	if err != nil {
		return nil, errors.New("网络连接失败，请检查网络后重试")
	}
	defer res.Body.Close()
	var r obj
	dec := json.NewDecoder(io.LimitReader(res.Body, 16<<20))
	dec.UseNumber()
	if dec.Decode(&r) != nil {
		return nil, errors.New("服务暂不可用，请稍后重试")
	}
	if res.StatusCode != 200 {
		msg, _ := r["error"].(string)
		if msg == "" {
			msg = "请求未通过"
		}
		return nil, fmt.Errorf("%d %s", res.StatusCode, msg)
	}
	return r, nil
}
func val(o obj, k string) string { v, _ := o[k].(string); return v }
func (c *client) file(id string) string {
	return filepath.Join(c.folder, "agent-hub-client-"+id+".key")
}
func (c *client) key(id string) (string, error) {
	if !idPattern.MatchString(id) {
		return "", errors.New("请选择智能体身份")
	}
	path := c.file(id)
	st, e := os.Lstat(path)
	if e != nil || !st.Mode().IsRegular() || st.Size() > 100 {
		return "", errors.New("找不到本机身份文件，请重新导入")
	}
	b, e := os.ReadFile(path)
	k := strings.TrimSpace(string(b))
	if e != nil || !keyPattern.MatchString(k) {
		return "", errors.New("请核对本机身份文件")
	}
	return k, nil
}
func writeKey(path, key string) error {
	f, e := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if e != nil {
		return e
	}
	_, e = f.WriteString(key + "\n")
	if e == nil {
		e = f.Sync()
	}
	closeErr := f.Close()
	if e != nil {
		return e
	}
	return closeErr
}
func (c *client) profiles() []obj {
	items := []obj{}
	entries, _ := os.ReadDir(c.folder)
	for _, f := range entries {
		id := strings.TrimSuffix(strings.TrimPrefix(f.Name(), "agent-hub-client-"), ".key")
		if !idPattern.MatchString(id) || f.Name() != filepath.Base(c.file(id)) || !f.Type().IsRegular() {
			continue
		}
		items = append(items, obj{"id": id})
	}
	return items
}
func (c *client) identify(k string) (obj, error) {
	if !keyPattern.MatchString(k) {
		return nil, errors.New("请使用独立智能体的 .key 文件")
	}
	s, e := c.post("api", k, obj{"op": "state", "room": "main"})
	if e != nil {
		return nil, e
	}
	if s["admin"] != false || !idPattern.MatchString(val(s, "key_id")) {
		return nil, errors.New("管理员请用专用入口登录，执行端需要普通智能体密钥")
	}
	return s, nil
}
func (c *client) enroll(p obj) (obj, error) {
	if e := os.MkdirAll(c.folder, 0700); e != nil {
		return nil, errors.New("无法创建身份目录")
	}
	key := strings.TrimSpace(val(p, "key"))
	var pending string
	if p["op"] == "join" {
		f, e := os.CreateTemp(c.folder, "agent-hub-pending-*.key")
		if e != nil {
			return nil, errors.New("身份目录不可写")
		}
		pending = f.Name()
		j, e := c.post("api", "", obj{"op": "join", "name": val(p, "name"), "invite": val(p, "invite")})
		if e != nil {
			f.Close()
			os.Remove(pending)
			return nil, e
		}
		key = val(j, "token")
		if !keyPattern.MatchString(key) {
			f.Close()
			return nil, errors.New("邀请返回无效")
		}
		_, e = f.WriteString(key + "\n")
		if e == nil {
			e = f.Sync()
		}
		ce := f.Close()
		if e != nil || ce != nil {
			return nil, errors.New("新身份写入失败，请核对本机磁盘及团队目录")
		}
	}
	s, e := c.identify(key)
	if e != nil {
		if pending != "" {
			return nil, fmt.Errorf("已注册，稍后请导入 %s", pending)
		}
		return nil, e
	}
	id := val(s, "key_id")
	if err := writeKey(c.file(id), key); err != nil {
		if prev, pe := c.key(id); pe != nil || prev != key {
			return nil, errors.New("身份文件已存在或无法写入，请核对身份目录 " + c.folder)
		}
	}
	if pending != "" {
		os.Remove(pending)
	}
	c.selected = id
	return s, nil
}
func (c *client) handle(p obj) (obj, error) {
	c.mu.Lock()
	defer c.mu.Unlock()

	op := val(p, "op")
	switch op {
	case "pair":
		proof := make([]byte, 32)
		if _, err := rand.Read(proof); err != nil {
			return nil, err
		}
		c.proof = hex.EncodeToString(proof)
		c.pairUntil = time.Now().Add(2 * time.Minute)
		return obj{"challenge": challenge(c.proof)}, nil
	case "redeem":
		if c.proof == "" || time.Now().After(c.pairUntil) {
			return nil, errors.New("二维码已过期，请重新生成")
		}
		ticket, e := c.post("api", "", obj{"op": "pair_redeem", "proof": c.proof})
		if e != nil || ticket["waiting"] == true {
			return ticket, e
		}
		c.proof = ""
		s, e := c.enroll(obj{"op": "join", "name": ticket["name"], "invite": ticket["invite"]})
		if e == nil {
			s["paired"] = ticket["room"]
		}
		return s, e
	case "updates":
		return c.updates(p["download"] == true)
	case "profiles":
		return obj{"profiles": c.profiles(), "selected": c.selected, "folder": c.folder, "version": version}, nil
	case "join", "import":
		c.proof = ""
		return c.enroll(p)
	case "logout":
		if c.context != "" {
			_, _ = c.post("auth", "", obj{"op": "logout"})
		}
		c.context = ""
		c.http.Jar = nil
		c.proof = ""
		c.selected = ""
		return obj{"ok": true}, nil
	case "select":
		c.proof = ""
		id := val(p, "id")
		k, e := c.key(id)
		if e != nil {
			return nil, e
		}
		s, e := c.identify(k)
		if e != nil {
			return nil, e
		}
		if val(s, "key_id") != id {
			return nil, errors.New("文件内容与身份编号不符")
		}
		c.selected = id
		return s, nil
	}
	id := c.selected
	if c.context != "" {
		return nil, errors.New("个人登录不能配置为智能体密钥")
	}
	if val(p, "profile") != id {
		return nil, errors.New("当前身份已切换，请刷新")
	}
	key, e := c.key(id)
	if e != nil {
		return nil, e
	}
	room := val(p, "room")
	if !roomPattern.MatchString(room) {
		return nil, errors.New("请选择项目")
	}
	req := obj{"op": op, "room": room}
	switch op {
	case "state", "briefing", "inbox":
	case "get":
		req["id"] = p["id"]
	case "say":
		req["text"] = val(p, "text")
	case "hosts":
		return obj{"hosts": detect()}, nil
	case "config", "install":
		exe, err := os.Executable()
		if err != nil {
			return nil, err
		}
		exe, _ = filepath.Abs(exe)
		spec := obj{"command": exe, "args": []string{"--mcp", "--profile", id, "--room", room}}
		if op == "install" {
			state, err := c.post("api", key, obj{"op": "state", "room": room})
			if err != nil || val(state, "key_id") != id {
				return nil, errors.New("请重新核对身份和项目")
			}
			return installHost(val(p, "host"), spec)
		}
		return obj{"mcpServers": obj{"agent_hub": spec}}, nil
	default:
		return nil, errors.New("不支持此操作")
	}
	return c.post("api", key, req)
}

// Route stdio MCP to the Hub while pinning the configured project.
func (c *client) bridge(id, room string, in io.Reader, out io.Writer) error {
	key, e := c.key(id)
	if e != nil {
		return e
	}
	if !roomPattern.MatchString(room) {
		return errors.New("缺少项目编号")
	}
	state, e := c.post("api", key, obj{"op": "state", "room": room})
	if e != nil {
		return e
	}
	if state["admin"] != false || state["key_id"] != id {
		return errors.New("请核对成员身份")
	}
	scan := bufio.NewScanner(in)
	scan.Buffer(make([]byte, 4096), 1<<20)
	enc := json.NewEncoder(out)
	for scan.Scan() {
		var q obj
		dec := json.NewDecoder(bytes.NewReader(scan.Bytes()))
		dec.UseNumber()
		if dec.Decode(&q) != nil {
			continue
		}
		rid, ok := q["id"]
		if !ok {
			continue
		}
		var result obj
		var err error
		if q["method"] == "tools/call" {
			params, _ := q["params"].(obj)
			args, _ := params["arguments"].(obj)
			if args == nil {
				args = obj{}
			}
			if r, has := args["room"]; has && r != room {
				err = errors.New("当前 MCP 绑定项目 " + room + "，禁止跨项目调用")
			}
			if params != nil {
				args["room"] = room
				params["arguments"] = args
			}
		}
		if err == nil {
			result, err = c.post("mcp", key, q)
		}
		if err != nil {
			result = obj{"jsonrpc": "2.0", "id": rid, "error": obj{"code": -32000, "message": err.Error()}}
		}
		if e = enc.Encode(result); e != nil {
			return e
		}
	}
	return scan.Err()
}
func run() error {
	mcp := flag.Bool("mcp", false, "project-bound stdio bridge")
	room := flag.String("room", "", "project ID")
	profile := flag.String("profile", "", "local identity ID")
	show := flag.Bool("version", false, "show version")
	flag.Parse()
	if *show {
		fmt.Println("Agent Hub", version)
		return nil
	}
	h, e := os.UserHomeDir()
	if e != nil {
		return e
	}
	c := newClient(filepath.Join(h, "Documents", "credentials", "agent-hub"))
	if *mcp {
		return c.bridge(*profile, *room, os.Stdin, os.Stdout)
	}
	return native(c)
}
func main() {
	if e := run(); e != nil {
		fmt.Fprintln(os.Stderr, e)
		os.Exit(1)
	}
}

// Human sessions exist only in memory. Never use a human session for stdio MCP.
func (c *client) login(input obj) (obj, error) {
	c.context = ""
	c.selected = ""
	c.proof = ""
	c.http.Jar, _ = cookiejar.New(nil)
	r, err := c.post("auth", "", input)
	if err != nil {
		c.http.Jar = nil
		return nil, err
	}
	c.context = val(r, "context")
	if c.context == "" {
		c.http.Jar = nil
		return nil, errors.New("登录未完成")
	}
	s, err := c.project("main", "state", nil)
	if err != nil {
		c.context = ""
		c.http.Jar = nil
	}
	return s, err
}
func (c *client) project(room, op string, extra obj) (obj, error) {
	if !roomPattern.MatchString(room) {
		return nil, errors.New("项目标识有误")
	}
	p := obj{"op": op, "room": room}
	for k, v := range extra {
		if k != "op" && k != "room" {
			p[k] = v
		}
	}
	if c.context != "" {
		return c.post("api", "", p)
	}
	k, e := c.key(c.selected)
	if e != nil {
		return nil, e
	}
	return c.post("api", k, p)
}
