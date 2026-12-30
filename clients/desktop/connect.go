package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"time"
)

func challenge(s string) string { return fmt.Sprintf("%x", sha256.Sum256([]byte(s))) }

func detect() map[string]string {
	home, _ := os.UserHomeDir()
	cfg, _ := os.UserConfigDir()
	codex := os.Getenv("CODEX_HOME")
	if codex == "" {
		codex = filepath.Join(home, ".codex")
	}
	apps := map[string]string{
		"Claude Desktop": filepath.Join(cfg, "Claude", "claude_desktop_config.json"),
		"Cursor":         filepath.Join(home, ".cursor", "mcp.json"),
		"Windsurf":       filepath.Join(home, ".codeium", "windsurf", "mcp_config.json"),
		"Codex":          filepath.Join(codex, "config.toml"),
		"VS Code":        filepath.Join(cfg, "Code", "User", "mcp.json"),
	}
	for name, path := range apps {
		if st, e := os.Stat(filepath.Dir(path)); !filepath.IsAbs(path) || e != nil || !st.IsDir() {
			delete(apps, name)
		}
	}
	return apps
}
func installHost(name string, spec obj) (obj, error) {
	path, ok := detect()[name]
	if !ok {
		return nil, errors.New("未识别宿主目录")
	}
	st, err := os.Lstat(path)
	exists := err == nil
	var prev, next []byte
	if exists {
		if !st.Mode().IsRegular() || st.Size() > 4<<20 {
			return nil, errors.New("请手动合并特殊配置")
		}
		prev, err = os.ReadFile(path)
		if err != nil {
			return nil, err
		}
	} else if !os.IsNotExist(err) {
		return nil, err
	}
	conflict := errors.New("已有同名配置或配置格式特殊，请手动合并")
	if name == "Codex" {
		if bytes.Contains(prev, []byte("agent_hub")) || bytes.Contains(prev, []byte("agent-hub")) {
			return nil, conflict
		}
		cmd, _ := json.Marshal(spec["command"])
		args, _ := json.Marshal(spec["args"])
		next = append(bytes.Clone(prev), []byte(fmt.Sprintf("\n[mcp_servers.agent_hub]\ncommand = %s\nargs = %s\n", cmd, args))...)
	} else {
		cfg := map[string]json.RawMessage{}
		if exists && (json.Unmarshal(prev, &cfg) != nil || cfg == nil) {
			return nil, conflict
		}
		key := "mcpServers"
		if name == "VS Code" {
			key = "servers"
			spec["type"] = "stdio"
		}
		entries := map[string]json.RawMessage{}
		if raw, ok := cfg[key]; ok && (json.Unmarshal(raw, &entries) != nil || entries == nil) {
			return nil, conflict
		}
		if entries["agent_hub"] != nil || entries["agent-hub"] != nil {
			return nil, conflict
		}
		entries["agent_hub"], _ = json.Marshal(spec)
		cfg[key], _ = json.Marshal(entries)
		next, err = json.MarshalIndent(cfg, "", "  ")
		if err != nil {
			return nil, err
		}
	}
	dir := filepath.Dir(path)
	write := func(pattern string, b []byte) (string, error) {
		f, e := os.CreateTemp(dir, pattern)
		if e != nil {
			return "", e
		}
		_, e = f.Write(b)
		if e == nil {
			e = f.Sync()
		}
		ce := f.Close()
		if e == nil {
			e = ce
		}
		if e != nil {
			os.Remove(f.Name())
			return "", e
		}
		return f.Name(), nil
	}
	tmp, err := write(".hub-config-*", next)
	if err != nil {
		return nil, err
	}
	defer os.Remove(tmp)
	backup := ""
	if exists {
		backup, err = write(filepath.Base(path)+".hub-backup-*", prev)
		if err != nil {
			return nil, err
		}
		changed, e := os.ReadFile(path)
		if e != nil || !bytes.Equal(changed, prev) {
			return nil, conflict
		}
		err = os.Rename(tmp, path)
	} else {
		err = os.Link(tmp, path)
	}
	if err != nil {
		return nil, err
	}
	return obj{"backup": backup}, nil
}

func (c *client) updates(download bool) (obj, error) {
	// Never run an installer or follow a redirect from a manifest.
	get := func(file string, max int64) ([]byte, error) {
		h := *c.http
		h.Timeout = 12 * time.Second
		r, e := h.Get(c.base + "clients/" + file)
		if e != nil {
			return nil, e
		}
		defer r.Body.Close()
		if r.StatusCode != http.StatusOK {
			return nil, errors.New("更新服务不可用")
		}
		b, e := io.ReadAll(io.LimitReader(r.Body, max+1))
		if int64(len(b)) > max {
			return nil, errors.New("更新包过大")
		}
		return b, e
	}
	index, e := get("SHA256SUMS.txt", 8192)
	if e != nil {
		return nil, e
	}
	out := obj{"version": version}
	for _, line := range strings.Split(string(index), "\n") {
		f := strings.Fields(line)
		if len(f) != 2 || len(f[0]) != 64 {
			continue
		}
		v := regexp.MustCompile(`[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}`).FindString(f[1])
		if v == "" {
			continue
		}
		rank := func(v string) int64 {
			var a, b, c int64
			fmt.Sscanf(v, "%d.%d.%d", &a, &b, &c)
			return a*100000000 + b*10000 + c
		}
		if rank(v) <= rank(version) {
			continue
		}
		file := map[string]string{"linux": "agent-hub-client_" + v + "_" + runtime.GOARCH + ".deb", "darwin": "AgentHub-" + v + "-macOS-universal.dmg", "windows": "AgentHub-" + v + "-Windows-x64-Setup.exe"}[runtime.GOOS]
		if file != f[1] {
			continue
		}
		out["file"] = file
		if download {
			root, e := os.UserCacheDir()
			if e != nil {
				return nil, e
			}
			dir := filepath.Join(root, "agent-hub", "updates")
			if e = os.MkdirAll(dir, 0700); e != nil {
				return nil, e
			}
			path := filepath.Join(dir, file)
			if b, e := os.ReadFile(path); e == nil && fmt.Sprintf("%x", sha256.Sum256(b)) == f[0] {
				out["path"] = path
				return out, nil
			}
			b, e := get(file, 64<<20)
			if e != nil {
				return nil, e
			}
			if fmt.Sprintf("%x", sha256.Sum256(b)) != f[0] {
				return nil, errors.New("更新文件校验不符")
			}
			tmp, e := os.CreateTemp(dir, ".download-*")
			if e != nil {
				return nil, e
			}
			defer os.Remove(tmp.Name())
			_, e = tmp.Write(b)
			ce := tmp.Close()
			if e != nil {
				return nil, e
			}
			if ce != nil {
				return nil, ce
			}
			if e = os.Rename(tmp.Name(), path); e != nil {
				return nil, e
			}
			out["path"] = path
		}
		break
	}
	return out, nil
}
