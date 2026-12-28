"""Finds event links outside Luma's city pages:
  - weekly web searches (Tavily free plan, shares the 900/month cap with people research)
  - links pulled from event newsletters in Simrat's Gmail (an Apps Script puts them in her sheet)
Each link is read with generic.read (Luma API or the page's schema.org Event data)."""
import datetime as dt, json, os, re
import requests
from .common import get, over_time
from . import generic

CACHE = "data/cache"
SKIP = re.compile(r"(linkedin\.com|twitter\.com|x\.com|facebook\.com|instagram\.com|youtube\.com|google\.com|"
                  r"unsubscribe|mailchi\.mp/.*/preferences|list-manage\.com/(un)?subscribe|/privacy|/terms)", re.I)


EVENTISH = re.compile(r"(lu\.ma/|luma\.com/(?!discover|signin|home|calendar$)|eventbrite\.com/e/|meetup\.com/[^/]+/events/\d|"
                      r"partiful\.com/e/|/events?/[^/?]{4,}|/e/[^/?]{4,})", re.I)


def resolve(url):
    """Follow a newsletter's click-tracking redirect to the real page (HEAD only, no body)."""
    try:
        r = requests.head(url, allow_redirects=True, timeout=12, headers={"User-Agent": "Mozilla/5.0"})
        return r.url
    except Exception:  # noqa: BLE001
        return url


def _usage():
    try:
        u = json.load(open(f"{CACHE}/usage.json"))
    except (FileNotFoundError, ValueError):
        u = {}
    month = dt.date.today().strftime("%Y-%m")
    return u if u.get("month") == month else {"month": month, "tavily": 0}


def search_links(cfg):
    """Once a week (Mondays, or when forced), a few searches per big city."""
    api = os.getenv("TAVILY_API_KEY")
    if not api or (dt.date.today().weekday() != 0 and not os.getenv("FORCE_SEARCH")):
        return []
    u, links = _usage(), []
    month = dt.date.today().strftime("%B %Y")
    for city in cfg.get("search_cities", []):
        for tmpl in cfg.get("search_queries", []):
            if u["tavily"] >= 880:
                print("  search: monthly free cap reached"); return links
            q = tmpl.format(city=city, month=month)
            try:
                r = requests.post("https://api.tavily.com/search", timeout=30,
                                  json={"api_key": api, "query": q, "max_results": 8, "search_depth": "basic"})
                if r.status_code in (402, 429, 432, 433):
                    print("  search: free limit reached"); return links
                r.raise_for_status()
            except Exception as e:  # noqa: BLE001
                print("  search error", str(e)[:100]); continue
            u["tavily"] += 1
            json.dump(u, open(f"{CACHE}/usage.json", "w"))
            for x in r.json().get("results", []):
                links.append((x.get("url", ""), f"search:{q}"))
    return links


def newsletter_links(cfg):
    url = os.getenv("NEWSLETTER_URL")  # private GitHub secret, never in the repo
    if not url:
        return []
    d = get(url, None, as_json=True, pause=0.2)
    return [(l["url"], f"newsletter:{l.get('from','')}") for l in (d or {}).get("links", []) if l.get("url")]


def resolve_all(links):
    """Resolve newsletter redirects in parallel; remember answers so each link is followed once."""
    from concurrent.futures import ThreadPoolExecutor
    try:
        memo = json.load(open(f"{CACHE}/resolved.json"))
    except (FileNotFoundError, ValueError):
        memo = {}
    todo = [u for u, how in links if how.startswith("newsletter:") and u not in memo]
    with ThreadPoolExecutor(8) as ex:
        for u, r in zip(todo, ex.map(resolve, todo)):
            memo[u] = r
    if len(memo) > 5000:
        memo = dict(list(memo.items())[-5000:])
    json.dump(memo, open(f"{CACHE}/resolved.json", "w"))
    out = []
    for u, how in links:
        if how.startswith("newsletter:"):
            u = memo.get(u, u)
            if not EVENTISH.search(u):
                continue
        out.append((u, how))
    return out


def feed_links(cfg):
    """Investor newsletters with a public RSS feed (Substack, Medium, WordPress): links in posts
    from the last 30 days. No signup needed. Treated like emailed newsletters: redirects are
    followed and only real event pages are kept."""
    import email.utils
    links = []
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
    for f in cfg.get("newsletter_feeds", []):
        xml = get(f["url"], pause=0.4) or ""
        n = 0
        for item in re.findall(r"<item>(.*?)</item>", xml, re.S)[:15]:
            m = re.search(r"<pubDate>(.*?)</pubDate>", item)
            try:
                if m and email.utils.parsedate_to_datetime(m.group(1)) < cutoff:
                    continue
            except Exception:  # noqa: BLE001
                pass
            body = item.replace("&amp;", "&").replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">")
            for u in re.findall(r'href="(https://[^"]+)"', body):
                links.append((u, f"newsletter:{f['name']}")); n += 1
        print(f"  feed {f['name']:<44} {n} links")
    return links


def list_page_links(cfg):
    """Public event-list pages (e.g. Cerebral Valley's events page): collect the event links on them."""
    links = []
    for p in cfg.get("event_list_pages", []):
        html = get(p["url"], pause=0.5) or ""
        found = []
        for m in re.finditer(r'https?://(?:lu\.ma|luma\.com|partiful\.com/e|(?:www\.)?meetup\.com/[^/"\s]+/events|(?:www\.)?eventbrite\.com/e)/[A-Za-z0-9_\-/]+', html):
            u = m.group(0).rstrip("/")
            if re.search(r"(lu\.ma|luma\.com)/(discover|signin|home|create|calendar|user|explore|pricing)$", u):
                continue
            if u not in found:
                found.append(u)
        print(f"  {p['name']}: {len(found)} event links")
        links += [(u, f"list:{p['name']}") for u in found[: p.get("max", 120)]]
    return links


def scrape(cfg):
    out, seen = [], set()
    links = resolve_all(newsletter_links(cfg) + feed_links(cfg)) + list_page_links(cfg) + search_links(cfg)
    print(f"  discover: {len(links)} candidate links")
    for url, how in links:
        if over_time("discover"):
            print("  discover: time budget used"); break
        url = url.split("#")[0]
        if not url.startswith("https://") or SKIP.search(url) or url in seen:
            continue
        seen.add(url)
        for r in generic.read(url, "web", how):
            out.append(r)
    print(f"  discover: {len(out)} events read from links")
    return out
