"""Shared helpers: polite HTTP, text cleanup, one record shape for every source."""
import html, json, re, time, random
import requests

UA = "wherehealthtech-bot/1.0 (+https://wherehealthtech.com; events aggregator)"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})


BLOCKED = {}          # host -> consecutive failures; after 5 we stop asking that host this run
DEADLINE = {}         # source -> unix time to stop


def over_time(source):
    return source in DEADLINE and time.time() > DEADLINE[source]


def get(url, params=None, as_json=False, tries=2, pause=0.8):
    """GET with a polite delay, one retry, and a circuit breaker if a site starts blocking us."""
    host = url.split("/")[2]
    if BLOCKED.get(host, 0) >= 5:
        return None
    last = None
    for i in range(tries):
        try:
            time.sleep(pause + random.random() * 0.6)
            r = SESSION.get(url, params=params, timeout=30)
            if r.status_code in (403, 429):
                time.sleep(5); last = f"HTTP {r.status_code}"; continue
            r.raise_for_status()
            BLOCKED[host] = 0
            return r.json() if as_json else r.text
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2)
    BLOCKED[host] = BLOCKED.get(host, 0) + 1
    if BLOCKED[host] == 5:
        print(f"  !! {host} keeps refusing ({last}); skipping it for the rest of this run")
    print(f"  ! gave up on {url[:90]}: {last}")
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
