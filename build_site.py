"""STEP 3 - put the events on the website.
Merges your hand-curated events (data/curated.json, which always win) with the filtered
scraped ones, drops past events, and writes site/index.html from site/template.html.
Cities without an icon on the sun yet stay in the data but don't show; add an icon to show them."""
import datetime as dt, json, re


def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())[:40]


def approved_submissions():
    """Events Simrat approved in her submissions sheet (Status = Approved). Fetched at every build,
    so an approval goes live with the next hourly publish. If the sheet can't be reached, skip."""
    import urllib.request
    try:
        cfg = json.load(open("config.json"))
        url = cfg.get("submit_url")
        if not url:
            return []
        with urllib.request.urlopen(url + "?kind=approved", timeout=30) as r:
            items = json.load(r).get("approved", [])
    except Exception as x:  # noqa: BLE001
        print("  approved submissions: couldn't fetch", str(x)[:80])
        return []
    from model import bucket
    out = []
    for a in items:
        day = str(a.get("date", ""))[:10]
        if not re.match(r"\d{4}-\d{2}-\d{2}$", day) or not str(a.get("u", "")).startswith("https://"):
            continue
        online = str(a.get("fmt", "")).lower().startswith("online")
        city = str(a.get("city", ""))
        metro = bucket({"online": online, "city": city, "address": city, "country": "US"}, cfg)
        if not metro:
            print("  approved submission skipped (city not recognised):", a.get("t"), city)
            continue
        tm = str(a.get("time", ""))
        hhmm = tm if re.match(r"^\d{2}:\d{2}$", tm) else "00:00"
        out.append({"t": str(a.get("t", ""))[:200], "s": f"{day}T{hhmm}", "e": "", "w": tm if hhmm != "00:00" else "",
                    "m": metro, "v": "Online" if online else city, "p": "", "y": str(a.get("why", ""))[:600],
                    "u": a["u"], "r": 0})
    print(f"  approved submissions: {len(out)}")
    return out


def calendar_picks():
    """Health tech events from Simrat's own Google Calendar become her picks.
    CALENDAR_URLS (private GitHub secret) = the read-only calendar script(s). Only RSVP invites
    with an event link reach us, and every one of them becomes a pick (her choice, Dec 18)."""
    import os, urllib.request
    urls = [u for u in re.split(r"[\s,]+", os.getenv("CALENDAR_URLS", "")) if u]
    if not urls:
        return []
    cfg = json.load(open("config.json"))
    rel = cfg["relevance"]
    strong = [w.lower() for w in rel["strong"]]
    medium = [w.lower() for w in rel["medium"]]
    try:
        site = json.load(open("data/model/events.json"))
    except Exception:
        site = []
    slug = lambda u: re.sub(r"[?#].*", "", u or "").rstrip("/").split("/")[-1].lower()
    by_slug = {slug(e["u"]): e for e in site if e.get("u")}
    from model import bucket, when
    out = []
    for url in urls:
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                items = json.load(r).get("events", [])
        except Exception as x:  # noqa: BLE001
            print("  calendar picks: couldn't read a calendar", str(x)[:80]); continue
        for c in items:
            known = by_slug.get(slug(c.get("url")))
            if known:
                out.append(dict(known, r=0)); continue
            # Simrat's choice (Dec 18): every event she RSVP'd to becomes a pick, health tech or not.
            loc = c.get("location", "")
            metro = bucket({"online": not loc or "zoom" in loc.lower() or "online" in loc.lower(),
                            "city": loc, "address": loc, "country": "US"}, cfg)
            if not metro:
                continue
            about = c.get("about", "")
            about = re.sub(r"^.*?(?:About the Event|United States)", "", about, count=1, flags=re.S) if re.search(r"About the Event|United States", about) else about
            about = re.sub(r"^\s*Get up-to-date information at:\s*", "", about)
            about = re.sub(r"^\s*Address:\s*\n[^\n]*\n", "", about)
            about = re.sub(r"\s+", " ", about).strip()
            out.append({"t": c["title"][:200], "s": c["start"], "e": c.get("end", ""), "w": when(c["start"], c.get("end", "")),
                        "m": metro, "v": "" if metro == "Virtual" else loc, "p": "", "y": about[:400], "u": c["url"], "r": 0})
    print(f"  calendar picks: {len(out)}")
    return out


# Who the site is for: clinicians, tech builders, startup operators and investors (Simrat, Dec 21).
# A scraped event must be about health AND about tech, startups or investing, judged from its own
# title, organizer and description (not the AI note). Wellness, fitness, cosmetic/CME courses,
# job fairs and clinical-only talks stay off. Her picks, hand-added and approved events skip this.
HEALTH=re.compile(r"\b(health\s?care|health\s?tech|health|medic(al|ine)|clinic(al|ian|ians)?|hospital|patients?|pharma\w*|biotech\w*|medtech|life ?sciences?|biopharma|therapeutics?|drug discovery|diagnostics?|genomics?|longevity|payers?|providers?|physicians?|doctors?|nurses?|dental|digital health|bio)\b",re.I)
TECH=re.compile(r"\b(ai|artificial intelligence|machine learning|llms?|ai agents?|agentic|tech|technology|healthtech|health tech|medtech|biotech|digital|data|software|startups?|start-ups?|founders?|investors?|investing|investment|venture|vc|funding|funders|angels?|pitch(es|ing)?|innovation|innovators?|hackathon|product|engineers?|engineering|entrepreneurs?|accelerator|incubator|commerciali[sz]\w+|devices?|robotics?|automation|operators?|demo day|deeptech)\b",re.I)
NOPE=re.compile(r"\b(pilates|yoga|wellness|spa|medspa|botox|botulinum|fillers?|injectables?|cosmetic|aesthetics?|hair.loss|hormone|weight loss|sexual dysfunction|job fair|career fair|recruitment|wine|tasting|energetic|sculpt|meditation|breathwork|sound bath|reiki|grand rounds|cme|certification|training course|course|massage|skincare|fitness|dance|retreat|manifest\w*|egg freezing|support group|book club|movie|morning report)\b",re.I)
def _ok(t, desc="", org=""):
    if NOPE.search(t): return False
    blob=f"{t} {org} {desc[:1500]}"
    return bool((HEALTH.search(t) or len(HEALTH.findall(blob))>=2) and (TECH.search(t) or len(TECH.findall(blob))>=2))


_RAW = None
def fits_audience(e):
    global _RAW
    if _RAW is None:
        try:
            from scraper.common import load_jsonl
            _RAW = {r["url"].split("?")[0]: r for r in load_jsonl("data/raw/latest.jsonl")}
        except Exception:
            _RAW = {}
    r = _RAW.get((e.get("u") or "").split("?")[0])
    if not r:   # no page text: the title alone must show both
        return bool(not NOPE.search(e["t"]) and HEALTH.search(e["t"]) and TECH.search(e["t"]))
    org = (r.get("organizer") or "") + " " + " ".join(h.get("name", "") for h in (r.get("hosts") or []))
    return _ok(e["t"], r.get("description") or r.get("summary") or "", org)


def main():
    tpl = open("site/template.html", encoding="utf-8").read()
    m = re.search(r"const LIGHT=(\{.*?\});", tpl)
    on_ring = set(json.loads(m.group(1))) | {"Virtual"} if m else None

    try:
        cal = calendar_picks()
    except Exception as x:  # never let the calendar stop the site from publishing
        print("  calendar picks: skipped", str(x)[:100]); cal = []
    try:
        approved = approved_submissions()
    except Exception as x:  # noqa: BLE001
        print("  approved submissions: skipped", str(x)[:100]); approved = []
    curated = json.load(open("data/curated.json")) + approved + cal
    scraped = json.load(open("data/model/events.json"))
    # Only publish scraped events the AI has checked (name -> description -> people). Keyword-only
    # matches stay in the CSVs for review but never reach the public site.
    scraped = [e for e in scraped if e.get("ai")]
    scraped = [e for e in scraped if fits_audience(e)]
    cfg = json.load(open("config.json"))
    # Past events are removed. Set "show_recent_days" in config.json (e.g. 14) to bring back
    # the "Recently happened" list that people review.
    keep_from = (dt.date.today() - dt.timedelta(days=cfg.get("show_recent_days", 0))).isoformat()

    # Picks are known before merging, so a pick stays on the calendar after its day has passed
    # (the picks page shows this month and last month; past days are drawn light red).
    eid = lambda e: re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", e["t"].lower())[:40] + "-" + e["s"][:10])
    try:
        picks = json.load(open("data/picks.json"))
    except Exception:
        picks = {}
    for e in cal:   # events from her calendar are her picks
        picks.setdefault(eid(e), {"at": dt.date.today().isoformat(), "from": "calendar"})
    t = dt.date.today()
    month_start = (t.replace(day=1) - dt.timedelta(days=1)).replace(day=1).isoformat()   # first day of last month
    try:
        archive = json.load(open("data/picks_events.json"))
    except Exception:
        archive = {}
    row = lambda e: {k2: e.get(k2, "") for k2 in ("t", "s", "e", "w", "m", "v", "p", "y", "u", "r")}
    for e in curated + scraped:
        if eid(e) in picks:
            archive[eid(e)] = row(e)
    archive = {k: v for k, v in archive.items() if v["s"][:10] >= month_start and k in picks}
    json.dump(archive, open("data/picks_events.json", "w"), indent=1, ensure_ascii=False)

    merged, seen, hidden = [], set(), {}
    for e in curated + scraped + list(archive.values()):
        if e["s"][:10] < keep_from and not (eid(e) in picks and e["s"][:10] >= month_start):
            continue
        k = norm(e["t"]) + e["s"][:10]
        if k in seen:
            continue
        seen.add(k)
        merged.append(row(e))
    merged.sort(key=lambda e: e["s"])

    out = tpl.replace("__EV__", json.dumps(merged, ensure_ascii=False))
    out = out.replace("__PICKS__", json.dumps(picks))
    try:   # health tech investors directory (from Simrat's "Health tech VC newsletters" sheet + leaders)
        news = json.load(open("data/investors.json"))
    except Exception:
        news = []
    try:
        gen = json.load(open("data/general_newsletters.json"))
    except Exception:
        gen = []
    out = out.replace("__NEWS__", json.dumps(news, ensure_ascii=False)).replace("__GEN__", json.dumps(gen, ensure_ascii=False))
    try:
        submit_url = json.load(open("config.json")).get("submit_url", "")
    except Exception:
        submit_url = ""
    out = out.replace("__SUBMIT_URL__", json.dumps(submit_url))
    # Embed fonts so the page is one self-contained file (no external font host needed).
    import base64, os
    face = ""
    FAMILIES = {"MaryKate": "Mary Kate", "Lagistha": "Lagistha", "Burkhan": "Burkhan",
                "WortelOrange": "Wortel Orange", "Sispectly": "Sispectly"}
    for fn, fam in FAMILIES.items():
        for ext in ("woff2", "woff"):
            p = f"site/fonts/{fn}.{ext}"
            if os.path.exists(p):
                b = base64.b64encode(open(p, "rb").read()).decode()
                face += f'@font-face{{font-family:"{fam}";src:url(data:font/{ext};base64,{b}) format("{ext}");font-display:swap}}'
                break
    out = out.replace("/*__FONTS__*/", face)
    open("site/index.html", "w", encoding="utf-8").write(out)
    write_week(merged)
    write_newsletter_page(merged, submit_url)
    print(f"site/index.html: {len(merged)} events ({len(curated)} curated + scraped)")
    if hidden:
        print("  not shown (no icon on the sun yet):", hidden)


def write_week(merged):
    """site/week.json: the next 8 days of events per city, for the Monday email (Apps Script reads it)."""
    import re as _re
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    now = _dt.now(_tz.utc)
    until = now + _td(days=8)
    def evid(e):
        x = _re.sub(r"[^a-z0-9]+", "-", e["t"].lower())[:40] + "-" + e["s"][:10]
        return _re.sub(r"-+", "-", x)
    def first_sentence(t, n=220):
        t = (t or "").strip()
        # end at the first real sentence end: skip "Dr.", "St.", "e.g." etc. and need a capital letter next
        m = _re.match(r"(.+?(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bSt)(?<!\bvs)(?<!\be\.g)(?<!\bi\.e)(?<!\bInc)(?<!\bProf)[.!?])(\s+[A-Z\"“]|\s*$)", t)
        t = m.group(1) if m else t
        return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"
    week = {}
    for e in merged:
        try:
            st = _dt.fromisoformat(e["s"])
        except Exception:
            continue
        if st.tzinfo is None:
            st = st.replace(tzinfo=_tz.utc)
        if not (now <= st < until):
            continue
        week.setdefault(e.get("m") or "Other", []).append({
            "id": evid(e), "t": e["t"], "day": st.strftime("%a, %b ") + str(st.day), "w": e.get("w", ""),
            "v": e.get("v", ""), "p": e.get("p", ""), "y": first_sentence(e.get("y", "")), "u": e.get("u", ""),
            "pick": bool(e.get("r"))})
    json.dump({"built": now.isoformat(timespec="minutes"), "cities": week, "news": week_news(now), "read": newsletter_pick(now), "post": substack_post(now)},
              open("site/week.json", "w"), ensure_ascii=False)


def week_news(now, n=4):
    """Top health tech stories of the last 7 days, from Simrat's news desk (repo hkaur51/healthnewsboard)."""
    import re as _re, urllib.request
    from datetime import datetime as _dt, timedelta as _td
    try:
        raw = urllib.request.urlopen("https://raw.githubusercontent.com/hkaur51/healthnewsboard/main/data/items.json", timeout=30).read()
        items = json.loads(raw)["items"]
    except Exception as x:  # never let the news stop the site from publishing
        print("  week news: skipped", str(x)[:100]); return []
    def words(t):
        return {w for w in _re.findall(r"[a-z0-9$]+", t.lower()) if len(w) > 3}
    recent = []
    for i in items:
        try:
            if _dt.fromisoformat(i["published"]) >= now - _td(days=7) and i.get("title") and i.get("url", "").startswith("https://"):
                recent.append(i)
        except Exception:
            continue
    recent.sort(key=lambda i: (-i.get("heat", 0), -i.get("coverage", 0)))
    picked = []
    for i in recent:
        w = words(i["title"])
        if any(len(w & p["_w"]) / max(1, len(w | p["_w"])) > 0.3 for p in picked):
            continue   # same story from another outlet
        picked.append({"t": i["title"], "u": i["url"], "src": i.get("source", ""), "_w": w})
        if len(picked) == n:
            break
    return [{k: v for k, v in p.items() if k != "_w"} for p in picked]


def substack_post(now):
    """Simrat's newest Substack post from the last 8 days (set her Substack address in data/newsletter_config.json)."""
    import re as _re, urllib.request, html as _html
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    from datetime import timedelta as _td
    try:
        url = json.load(open("data/newsletter_config.json")).get("substack", "").strip().rstrip("/")
    except Exception:
        url = ""
    if not url:
        return None
    if not url.startswith("http"):
        url = "https://" + url
    try:
        xml = urllib.request.urlopen(urllib.request.Request(url + "/feed", headers={"User-Agent": "wherehealthtech"}), timeout=30).read()
        item = ET.fromstring(xml).find("channel/item")
        if item is None:
            return None
        when = parsedate_to_datetime(item.findtext("pubDate"))
        if when < now - _td(days=8):
            return None
        body = item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or item.findtext("description") or ""
        paras = [_html.unescape(_re.sub(r"<[^>]+>", "", p)).strip() for p in _re.findall(r"<p[^>]*>(.*?)</p>", body, _re.S)]
        paras = [p for p in paras if len(p) > 40]
        return {"t": item.findtext("title", "").strip(), "u": item.findtext("link", "").strip(),
                "sub": (item.findtext("description") or "").strip()[:200], "x": " ".join(paras[:2])[:600]}
    except Exception as x:
        print("  substack: skipped", str(x)[:100]); return None


def newsletter_pick(now):
    """One newsletter worth reading, a different one each week, from the site's Newsletters lists."""
    pool = []
    try:
        for g in json.load(open("data/general_newsletters.json")):
            if g.get("url") and g.get("why"):
                pool.append({"t": g["title"], "by": g.get("by", ""), "why": g["why"], "u": g["url"]})
    except Exception:
        pass
    try:
        for f in json.load(open("data/investors.json")):
            if f.get("group") in ("read", "report") and f.get("why"):
                for r in f.get("reads", [])[:1]:
                    if r.get("url"):
                        pool.append({"t": r["title"], "by": f["firm"], "why": f["why"], "u": r["url"]})
    except Exception:
        pass
    if not pool:
        return None
    pool.sort(key=lambda r: r["t"].lower())
    return pool[now.isocalendar()[1] % len(pool)]


def write_newsletter_page(merged, submit_url):
    """site/newsletter/index.html: the sign-up page for the Monday email (wherehealthtech.com/newsletter)."""
    import html as _html, collections, os
    try:
        tpl = open("site/newsletter_template.html", encoding="utf-8").read()
    except Exception:
        return
    names = {"San Francisco Bay Area": "SF Bay Area", "Virtual": "Online only"}
    count = collections.Counter(e.get("m") for e in merged if e.get("m") and e.get("m") not in ("Other", "Virtual"))
    cities = sorted(count, key=lambda c: c.lower())
    opts = '<option value="">Pick your city</option>' + "".join(
        f'<option value="{_html.escape(c)}">{_html.escape(names.get(c, c))}</option>' for c in cities) + \
        '<option value="Virtual">Online events only</option>'
    os.makedirs("site/newsletter", exist_ok=True)
    out = tpl.replace("__CITY_OPTIONS__", opts).replace("__SUBMIT_URL__", json.dumps(submit_url))
    open("site/newsletter/index.html", "w", encoding="utf-8").write(out)


if __name__ == "__main__":
    main()
