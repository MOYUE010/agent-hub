#!/usr/bin/env python3
"""Agent Hub 全站密钥清理。默认仅预览。Python 3.9+，仅依赖标准库。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time
import urllib.request

URL = "https://hub.example.org/agent-hub/revocations"
LIMIT = 8 * 1024 * 1024


def fetch_tags(expired=False):
    # No cookies, credentials, local file names or fingerprints are sent.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    with urllib.request.build_opener(NoRedirect).open(URL, timeout=15) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("unexpected response")
        data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("oversize response")
    doc = json.loads(data)
    if (not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("tags"), list)
            or not all(isinstance(t, str) and re.fullmatch("[0-9a-f]{64}", t) for t in doc["tags"])):
        raise ValueError("invalid list")
    tags = set(doc["tags"])
    if expired:
        extra = doc.get("expired")
        if not isinstance(extra, list) or not all(isinstance(t, str) and re.fullmatch("[0-9a-f]{64}", t) for t in extra):
            raise ValueError("invalid expiry list")
        tags.update(extra)
    return tags


def fingerprint(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 8192
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (hasattr(os, "getuid") and info.st_uid != os.getuid())):
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        if not os.path.samestat(info, os.fstat(f.fileno())):
            return None
        raw = f.read(8193)
    if len(raw) > 8192 or not re.fullmatch(rb"[A-Za-z0-9_-]{43}", raw.strip()):
        return None
    subject = hashlib.sha256(raw.strip()).hexdigest()
    return hashlib.sha256(("agent-hub/revoked/v1:" + subject).encode()).hexdigest()


def remove_matching(path, expected):
    # Recheck after isolating the selected entry. Never overwrite a replacement.
    stage = Path(tempfile.mkdtemp(prefix=".hub-clean-", dir=path.parent))
    moved = stage / path.name
    try:
        path.rename(moved)
        try:
            if fingerprint(moved) != expected:
                raise ValueError("key changed")
            moved.unlink()
        except Exception:
            # Restore without replacing a concurrently written file. If that fails
            # keep the original in the private staging folder for manual recovery.
            try:
                if not stat.S_ISREG(moved.lstat().st_mode):
                    raise OSError("not regular")
                os.link(moved, path)
                moved.unlink()
            except OSError:
                print("文件发生变化，已保留在", stage, file=sys.stderr)
            raise
    finally:
        try:
            stage.rmdir()
        except OSError:
            pass


def clean(tags, apply=False, downloads=False, home=None):
    home = home or Path.home()
    scopes = [(home / "Documents/credentials/agent-hub", "*.key")]
    if downloads:
        scopes.append((home / "Downloads", "agent-hub-*.key"))
    matches = errors = 0
    duplicates = {}
    if apply and not tags:
        return 0, 0
    for folder, pattern in scopes:
        if not folder.is_dir() or folder.resolve() != folder.absolute():
            continue
        for path in folder.glob(pattern):
            try:
                tag = fingerprint(path)
                if tag is None:
                    continue
                if tag not in tags:
                    if not apply:
                        duplicates.setdefault(tag, []).append(path)
                    continue
                if apply:
                    remove_matching(path, tag)
                else:
                    print("已确认失效，可清理", repr(str(path)))
                matches += 1
            except (OSError, ValueError):
                errors += 1
    for copies in duplicates.values():
        if len(copies) > 1:
            print("内容重复，保留待核对", " / ".join(repr(str(f)) for f in copies))
    return matches, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="删除已确认撤销的密钥")
    parser.add_argument("--downloads", action="store_true", help="同时检查 ~/Downloads/agent-hub-*.key")
    parser.add_argument("--expired", action="store_true", help="同时处理到期未使用的申请和邀请")
    parser.add_argument("--watch", action="store_true", help="每分钟检查一次，Ctrl+C 停止")
    args = parser.parse_args()
    while True:
        try:
            tags = fetch_tags(args.expired)
            count, errors = clean(tags, args.apply, args.downloads)
            print("已删除" if args.apply else "预览匹配", count, "项，处理异常", errors, "项", flush=True)
        except Exception as e:
            print("无法完成本次核对，稍后重试。", type(e).__name__, file=sys.stderr)
            errors = 1
        if not args.watch:
            return int(bool(errors))
        time.sleep(60)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
