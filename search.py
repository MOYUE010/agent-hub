"""Fixed public search endpoints. Never follow or fetch a result URL."""
import html
import json
import re
import threading
import xml.etree.ElementTree as ET
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

slots = threading.BoundedSemaphore(4)


def lookup(source, query):
    endpoints = {
        "github": ("https://api.github.com/search/repositories", dict(q=query, per_page=6)),
        "stackoverflow": ("https://api.stackexchange.com/2.3/search/advanced",
                          dict(q=query, site="stackoverflow", pagesize=6, sort="relevance")),
        "mdn": ("https://developer.mozilla.org/api/v1/search", dict(q=query)),
        "web": ("https://www.bing.com/search", dict(q=query, format="rss")),
    }
    base, args = endpoints[source]
    req = Request(base + "?" + urlencode(args), headers={"User-Agent": "AgentHub/1.0 public resource search"})
    with urlopen(req, timeout=9) as resp:
        raw = resp.read(1500000)
    out = []

    def add(title, url, summary):
        if urlsplit(url).scheme in ("https", "http") and len(url) < 1600:
            clean = lambda s: html.unescape(re.sub(r"<[^>]*>", "", s or "")).strip()
            out.append(dict(title=clean(title)[:180], url=url, summary=clean(summary)[:350]))

    if source == "web":
        for node in ET.fromstring(raw).findall("./channel/item")[:6]:
            add(*(node.findtext(f, "") for f in ("title", "link", "description")))
    elif source == "mdn":
        for doc in json.loads(raw)["documents"][:6]:
            add(doc["title"], "https://developer.mozilla.org" + doc["mdn_url"], doc.get("summary"))
    else:
        for item in json.loads(raw)["items"][:6]:
            if source == "github":
                add(item["full_name"], item["html_url"], f"★ {item['stargazers_count']} · {item.get('description') or ''}")
            else:
                add(item["title"], item["link"], ", ".join(item.get("tags", [])))
    return dict(source=source, results=out)
