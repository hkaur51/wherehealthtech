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


def main():
    tpl = open("site/template.html", encoding="utf-8").read()
    m = re.search(r"const LIGHT=(\{.*?\});", tpl)
    on_ring = set(json.loads(m.group(1))) | {"Virtual"} if m else None

    curated = json.load(open("data/curated.json")) + approved_submissions()
    scraped = json.load(open("data/model/events.json"))
    # Only publish scraped events the AI has checked (name -> description -> people). Keyword-only
    # matches stay in the CSVs for review but never reach the public site.
    scraped = [e for e in scraped if e.get("ai")]
    cfg = json.load(open("config.json"))
    # Past events are removed. Set "show_recent_days" in config.json (e.g. 14) to bring back
    # the "Recently happened" list that people review.
    keep_from = (dt.date.today() - dt.timedelta(days=cfg.get("show_recent_days", 0))).isoformat()

    merged, seen, hidden = [], set(), {}
    for e in curated + scraped:
        if e["s"][:10] < keep_from:
            continue
        k = norm(e["t"]) + e["s"][:10]
        if k in seen:
            continue
        seen.add(k)
        merged.append({k2: e.get(k2, "") for k2 in ("t", "s", "e", "w", "m", "v", "p", "y", "u", "r")})
    merged.sort(key=lambda e: e["s"])

    out = tpl.replace("__EV__", json.dumps(merged, ensure_ascii=False))
    try:
        picks = json.load(open("data/picks.json"))
    except Exception:
        picks = {}
    out = out.replace("__PICKS__", json.dumps(picks))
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
    print(f"site/index.html: {len(merged)} events ({len(curated)} curated + scraped)")
    if hidden:
        print("  not shown (no icon on the sun yet):", hidden)


if __name__ == "__main__":
    main()
