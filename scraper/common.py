"""Shared helpers: polite HTTP, text cleanup, one record shape for every source."""
import html, json, re, time, random
import requests

UA = "wherehealthtech-bot/1.0 (+https://wherehealthtech.com; events aggregator)"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})


def get(url, params=None, as_json=False, tries=3, pause=1.2):
    """GET with retries and a polite delay between requests."""
    last = None
    for i in range(tries):
        try:
            time.sleep(pause + random.random() * 0.6)
            r = SESSION.get(url, params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(15 * (i + 1)); continue
            r.raise_for_status()
            return r.json() if as_json else r.text
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    print(f"  ! gave up on {url}: {last}")
    return None


def strip_html(s):
    if not s:
        return ""
    s = re.sub(r"<(br|/p|/div|/li|/h\d)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def prosemirror_text(node):
    """Luma descriptions are ProseMirror JSON; flatten to plain text."""
    if not node:
        return ""
    if isinstance(node, str):
        return node
    out = []
    def walk(n):
        if isinstance(n, dict):
            if n.get("type") == "text":
                out.append(n.get("text", ""))
            for c in n.get("content", []) or []:
                walk(c)
            if n.get("type") in ("paragraph", "heading", "list_item", "hard_break"):
                out.append("\n")
        elif isinstance(n, list):
            for c in n:
                walk(c)
    walk(node)
    return re.sub(r"\n\s*\n+", "\n", "".join(out)).strip()


def record(**kw):
    """The raw record every source produces. Everything is kept so you can model it later."""
    base = {
        "source": "", "source_id": "", "url": "", "title": "",
        "start": "", "end": "", "timezone": "",
        "online": False, "venue": "", "address": "", "city": "", "region": "", "country": "",
        "site_city": "",            # which city bucket on the website
        "summary": "", "description": "",
        "hosts": [],                # [{name, bio, linkedin, website}]
        "organizer": "", "tags": [], "price": "", "guest_count": None,
        "found_by": [],             # which search queries / feeds surfaced it
        "scraped_at": "",
    }
    base.update(kw)
    return base


def dump_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]
