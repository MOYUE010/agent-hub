import json
import unittest
import tempfile
import sys
import tomllib
import io
from contextlib import redirect_stdout
from unittest.mock import patch
import yaml
from pathlib import Path
from configure import generate,TARGETS,verify,add_skills,install_config,merged_config,main

class Configs(unittest.TestCase):
    def test_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            key=root/"路径 with spaces"/"member.key"
            for target in TARGETS:
                f,sk=generate(target,"my_team","team-test",key,"atlas",root/target)
                v=f.read_text()
                if target=="codex": entry=tomllib.loads(v)["mcp_servers"]["my_team"]
                elif target=="dsh": entry=yaml.safe_load(v)[0]["insert"][0]["config"]
                elif target=="openclaw": entry=json.loads(v)["mcp"]["servers"]["my_team"]
                elif target.startswith("opencode"):
                    m=json.loads(v)["mcp"]
                    command=m.get("servers",m)["my_team"]["command"]
                    entry={"command":command[0],"args":command[1:]}
                else:
                    entry=json.loads(v)["servers" if target=="vscode" else "mcpServers"]["my_team"]
                self.assertEqual(entry["command"],sys.executable)
                self.assertEqual(entry["args"][1:],["--key",str(key),"--room","atlas","mcp"])
                self.assertEqual(yaml.safe_load(sk.read_text().split("---")[1])["name"],"team-test")
                self.assertIn("my_team",sk.read_text())
            with self.assertRaises(ValueError):
                generate("generic","a","../bad",key,"atlas",root)

    def test_merge_backup_idempotence(self):
        with tempfile.TemporaryDirectory() as tmp,patch("pathlib.Path.home",return_value=Path(tmp)),redirect_stdout(io.StringIO()):
            root=Path(tmp)
            for target in TARGETS:
                if target=="dsh":
                    continue
                key=root/"identity.key"
                conf,sk=generate(target,"team","test-skill",key,"atlas",root/target)
                host=root/("settings-"+target)
                prev=('# 保留\n[other]\nport=123\n' if target=="codex" else '{"other":{"port":123}}')
                host.write_text(prev,encoding="utf-8")
                install_config(target,"team",host,conf,sk,root/"skills")
                actual=host.read_text(encoding="utf-8")
                backup=list((root/".local/state/agent-hub/backups").glob("*/"+host.name))
                self.assertEqual(len(backup),1)
                self.assertEqual(backup[0].read_text(encoding="utf-8"),prev)
                self.assertEqual((tomllib.loads if target=="codex" else json.loads)(actual)["other"]["port"],123)
                self.assertEqual(merged_config(target,actual,conf.read_text(encoding="utf-8"),"team"),actual)
                other=conf.read_text(encoding="utf-8").replace("identity.key","another.key")
                with self.assertRaises(ValueError):
                    merged_config(target,actual,other,"team")
            self.assertTrue((root/"skills/test-skill/SKILL.md").is_file())

    def test_malformed_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            conf,sk=generate("generic","team","test-skill",root/"member.key","atlas",root/"out")
            host=root/"settings"
            for bad in ["[]",'{"mcpServers":[]}',"{garbage",'{"a":1,"a":2}']:
                host.write_text(bad)
                with self.assertRaises(ValueError):
                    install_config("generic","team",host,conf,sk)
                self.assertEqual(host.read_text(),bad)
            link=root/"link"
            link.symlink_to(host)
            with self.assertRaises(ValueError):
                install_config("generic","team",link,conf,sk)

    def test_membership_and_real_stdio(self):
        with tempfile.TemporaryDirectory() as tmp,patch("configure.hub.call") as call,redirect_stdout(io.StringIO()):
            path=Path(tmp)/"test.key"
            path.write_text("a"*43)
            call.return_value={"me":"test","key_id":"0000","room":"atlas","project":{"status":"active"},
                "admin":False,"agents":[{"name":"test","skills":"qa","bio":"existing"}]}
            state=verify(path,"atlas","test")
            call.assert_called_once_with("a"*43,"state","atlas")
            add_skills(path,state,["qa","python"])
            call.assert_called_with("a"*43,"profile","atlas",skills=["python","qa"],bio="existing")
            with self.assertRaises(ValueError):
                verify(path,"atlas","other")
            with self.assertRaises(ValueError):
                verify(path,"main")
            call.return_value["admin"]=True
            with self.assertRaises(ValueError):
                verify(path,"atlas")

    def test_no_inline_keys(self):
        fake="z"*43
        with tempfile.TemporaryDirectory() as tmp,patch.object(sys,"argv",["configure.py","generic","--output",tmp,"--key",fake]),redirect_stdout(io.StringIO()) as capture:
            with self.assertRaises(ValueError) as exc:
                main()
            self.assertNotIn(fake,str(exc.exception)+capture.getvalue())
            self.assertFalse(list(Path(tmp).iterdir()))
