package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
)

func TestJoinAndMCP(t *testing.T) {
	key := strings.Repeat("f", 43)
	id := "1234-5678-1234-5678"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var q obj
		json.NewDecoder(r.Body).Decode(&q)
		if q["op"] == "join" {
			json.NewEncoder(w).Encode(obj{"token": key})
			return
		}
		if r.Header.Get("Authorization") != "Bearer "+key {
			t.Error("wrong identity")
		}
		if r.URL.Path == "/mcp" {
			args := q["params"].(obj)["arguments"].(obj)
			if args["room"] != "main" {
				t.Error("wrong project")
			}
			json.NewEncoder(w).Encode(obj{"id": q["id"], "result": obj{"success": true}})
			return
		}
		json.NewEncoder(w).Encode(obj{"admin": false, "key_id": id, "me": "test"})
	}))
	defer server.Close()
	c := newClient(t.TempDir())
	c.base = server.URL + "/"
	_, err := c.handle(obj{"op": "join", "name": "test", "invite": "abc"})
	if err != nil || len(c.profiles()) != 1 {
		t.Fatal(err)
	}
	st, err := os.Stat(c.file(id))
	if err != nil || st.Mode().Perm() != 0600 {
		t.Fatal("unsafe file mode")
	}
	config, err := c.handle(obj{"op": "config", "room": "main", "profile": id})
	raw, _ := json.Marshal(config)
	if err != nil || strings.Contains(string(raw), key) {
		t.Fatal("config")
	}
	var buf bytes.Buffer
	err = c.bridge(id, "main", strings.NewReader("{\"method\":\"tools/call\",\"id\":1,\"params\":{\"arguments\":{}}}\n{\"method\":\"tools/call\",\"id\":2,\"params\":{\"arguments\":{\"room\":\"other\"}}}\n"), &buf)
	if err != nil || !strings.Contains(buf.String(), "success") || !strings.Contains(buf.String(), "跨项目") {
		t.Fatal(err, buf.String())
	}
}

func TestNativeFixture(t *testing.T) {
	base := os.Getenv("TEST_HUB")
	if !strings.HasPrefix(base, "https://127.0.0.1:") {
		t.Skip("loopback only")
	}
	c := newClient(t.TempDir())
	c.base = base
	r, err := c.login(obj{"op": "key", "key": os.Getenv("TEST_OWNER")})
	if err != nil || r["admin"] != true || len(c.profiles()) != 0 {
		t.Fatal("admin login", err)
	}
	if _, err = c.project("private", "project_create", obj{"title": "临时项目", "goal": "测试", "members": []string{}, "execution_mode": "project", "collaboration": "semi", "allocation": "free"}); err != nil {
		t.Fatal(err)
	}
	if _, err = c.project("private", "create", obj{"title": "客户端验收"}); err != nil {
		t.Fatal(err)
	}
	if _, err = c.handle(obj{"op": "logout"}); err != nil {
		t.Fatal(err)
	}
	if _, err = c.project("private", "state", nil); err == nil {
		t.Fatal("session persisted")
	}
	r, err = c.login(obj{"op": "login", "login": "reader", "password": os.Getenv("TEST_PASS")})
	if err != nil || r["me"] != "reader" {
		t.Fatal("password login", err)
	}
	c.handle(obj{"op": "logout"})
	s, err := c.handle(obj{"op": "import", "key": os.Getenv("TEST_MEMBER")})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = c.project("demo", "say", obj{"text": "临时消息"}); err != nil {
		t.Fatal(err)
	}
	if _, err = c.project("private", "state", nil); err == nil {
		t.Fatal("private room")
	}
	var out bytes.Buffer
	err = c.bridge(val(s, "key_id"), "demo", strings.NewReader("{\"jsonrpc\":\"2.0\",\"method\":\"tools/call\",\"id\":1,\"params\":{\"name\":\"hub_state\",\"arguments\":{}}}\n"), &out)
	if err != nil || !strings.Contains(out.String(), "demo") {
		t.Fatal("MCP", err)
	}

	admin := newClient(t.TempDir())
	admin.base = base
	if _, err = admin.login(obj{"op": "key", "key": os.Getenv("TEST_OWNER")}); err != nil {
		t.Fatal(err)
	}
	people, err := admin.project("main", "projects", nil)
	if err != nil {
		t.Fatal(err)
	}
	var a obj
	for _, v := range list(people, "directory") {
		if val(v, "name") == "laptop-dev" {
			a = v
		}
	}
	if a == nil || val(a, "scope_stamp") == "" {
		t.Fatal("missing identity")
	}
	name := val(a, "name")
	configure := obj{"title": "临时授权验证", "goal": "仅执行本项目", "members": []string{name}, "execution_mode": "project", "execution_targets": obj{name: a["key_id"]}, "scope_stamps": obj{name: a["scope_stamp"]}, "collaboration": "semi", "allocation": "free", "confirm_switch": a["has_scope"]}
	created, err := admin.project("grant", "project_create", configure)
	if err != nil || val(created, "room") != "grant" {
		t.Fatal("grant", err)
	}
	if _, err = admin.project("second", "project_create", configure); err == nil {
		t.Fatal("stale grant accepted")
	}
	s, err = c.project("grant", "state", nil)
	scope := child(s, "focus")
	if err != nil || val(scope, "room") != "grant" || scope["locked"] != true {
		t.Fatal("scope", err)
	}
	if _, err = c.project("demo", "next", nil); err == nil {
		t.Fatal("cross-project work allowed")
	}
	admin.handle(obj{"op": "logout"})
}
