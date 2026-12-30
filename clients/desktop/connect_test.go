package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func TestInstallPreserves(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("HOME", dir)
	t.Setenv("CODEX_HOME", dir)
	if err := os.Mkdir(filepath.Join(dir, ".cursor"), 0700); err != nil {
		t.Fatal(err)
	}
	orig := []byte("{\"mcpServers\":{\"other\":{}},\"enabled\":true}")
	for _, host := range []string{"Cursor", "Codex"} {
		dest := detect()[host]
		if host == "Codex" {
			orig = []byte("model = \"test\"")
		}
		if err := os.WriteFile(dest, orig, 0600); err != nil {
			t.Fatal(err)
		}
		spec := obj{"command": "bin", "args": []string{"--room", "sample"}}
		r, e := installHost(host, spec)
		if e != nil {
			t.Fatal(e)
		}
		b, _ := os.ReadFile(val(r, "backup"))
		if string(b) != string(orig) {
			t.Fatal("backup")
		}
		content, _ := os.ReadFile(dest)
		if !strings.Contains(string(content), "agent_hub") || !strings.Contains(string(content), "sample") {
			t.Fatal("missing entry")
		}
		if _, e := installHost(host, spec); e == nil {
			t.Fatal("overwrite")
		}
	}
}
func TestPairAndUpdate(t *testing.T) {
	t.Setenv("XDG_CACHE_HOME", t.TempDir())
	name := "agent-hub-client_5.0.0_" + runtime.GOARCH + ".deb"
	body := "fixture"
	proof := ""
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/clients/SHA256SUMS.txt" {
			fmt.Fprintf(w, "%s  %s\n", challenge("fixture"), name)
			return
		}
		if r.URL.Path == "/clients/"+name {
			fmt.Fprint(w, body)
			return
		}
		var v obj
		json.NewDecoder(r.Body).Decode(&v)
		switch v["op"] {
		case "pair_redeem":
			if challenge(val(v, "proof")) != proof {
				t.Error("pair")
			}
			json.NewEncoder(w).Encode(obj{"invite": "sample", "name": "user", "room": "project"})
		case "join":
			json.NewEncoder(w).Encode(obj{"token": strings.Repeat("x", 43)})
		case "state":
			json.NewEncoder(w).Encode(obj{"admin": false, "key_id": "1234-5678-1234-5678"})
		}
	}))
	defer s.Close()
	c := newClient(t.TempDir())
	c.base = s.URL + "/"
	p, _ := c.handle(obj{"op": "pair"})
	proof = val(p, "challenge")
	result, e := c.handle(obj{"op": "redeem"})
	if e != nil || result["paired"] != "project" || len(c.profiles()) != 1 {
		t.Fatal("pairing failed", e)
	}
	if _, e = c.handle(obj{"op": "redeem"}); e == nil {
		t.Fatal("reused")
	}
	if runtime.GOOS != "linux" {
		return
	}
	x, e := c.updates(true)
	if e != nil || x["file"] != name {
		t.Fatal("no update", e)
	}
	if err := os.Remove(val(x, "path")); err != nil {
		t.Fatal(err)
	}
	body = "wrong"
	if _, e := c.updates(true); e == nil {
		t.Fatal("wrong checksum")
	}
}
