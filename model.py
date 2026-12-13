"""STEP 2 - the healthtech filter ("model"). Reads the raw scrape, scores every event, and writes:
  data/model/scored.csv     every event with its score and why (sort by score to tune the rules)
  data/model/events.json    the events that pass, in the website's format

Scoring mirrors how Simrat checks events by hand:
  +3 per strong healthtech term in the title, +2 in the description
  +1 per medium term (health, medical, bio...)
  +2 if a host's name/bio looks clinical or health-industry (MD, CMO, pharma, hospital...)
  -10 for consumer-wellness noise (yoga class, skincare...)
Edit the word lists and threshold in config.json -> relevance. Later you can swap this
file for a trained model; it only has to fill in `score` and `why`.
"""
import csv, datetime as dt, json, re
from scraper.common import load_jsonl


def terms_in(text, terms):
    t = " " + re.sub(r"[^a-z0-9.+ -]", " ", text.lower()) + " "
    return [w for w in terms if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t)]


def score(ev, rel):
    title, desc = ev["title"], f"{ev['summary']} {ev['description']} {' '.join(ev['tags'])}"
    people = " ".join(f"{h['name']} {h['bio']}" for h in ev["hosts"])
    st, sd = terms_in(title, rel["strong"]), terms_in(desc, rel["strong"])
    md = terms_in(f"{title} {desc}", rel["medium"])
    pp = terms_in(people, rel["people"])
    ex = terms_in(f"{title} {desc}", rel["exclude"])
    s = 3 * len(st) + 2 * len(set(sd) - set(st)) + len(md) + (2 if pp else 0) - 10 * len(ex)
    why = []
    if st: why.append("title: " + ", ".join(st))
    if sd: why.append("text: " + ", ".join(sorted(set(sd) - set(st)))[:80])
    if pp: why.append("hosts look health-industry")
    if ex: why.append("excluded: " + ", ".join(ex))
    return s, "; ".join(w for w in why if not w.endswith(": "))


def blurb(ev):
    text = (ev["summary"] or ev["description"] or "").strip().replace("\n", " ")
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return (first[:157] + "...") if len(first) > 160 else first


def when(start, end):
    def t(s):
        m = re.search(r"T(\d\d):(\d\d)", s or "")
        if not m: return ""
        h, mi = int(m[1]), m[2]
        return f"{(h % 12) or 12}:{mi} {'AM' if h < 12 else 'PM'}"
    a, b = t(start), t(end)
    return f"{a} to {b}" if a and b and a != b and start[:10] == end[:10] else a


def local_iso(s, tz):
    """Luma gives UTC; turn it into the event's local time so dates show correctly."""
    if not s or "T" not in s:
        return s
    try:
        from zoneinfo import ZoneInfo
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo and tz:
            d = d.astimezone(ZoneInfo(tz))
        return d.isoformat(timespec="minutes")
    except Exception:
        return s


def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())[:40]


# Map an event's real address to a city bucket on the sun (suburbs roll up to their metro).
METRO = {
    "New York City": ["new york", "brooklyn", "queens", "bronx", "staten island", "manhattan", "jersey city", "hoboken", "long island city"],
    "San Francisco Bay Area": ["san francisco", "oakland", "berkeley", "palo alto", "menlo park", "mountain view", "san jose", "santa clara", "sunnyvale", "redwood city", "south san francisco", "san mateo", "cupertino", "emeryville", "burlingame"],
    "Boston": ["boston", "cambridge", "somerville", "brookline", "waltham", "lexington", "newton", "quincy"],
    "Los Angeles": ["los angeles", "santa monica", "culver city", "pasadena", "west hollywood", "beverly hills", "venice", "long beach", "irvine", "el segundo", "burbank", "hollywood"],
    "San Diego": ["san diego", "la jolla", "carlsbad", "del mar"],
    "Chicago": ["chicago", "evanston", "oak brook"],
    "Austin": ["austin", "round rock"],
    "Atlanta": ["atlanta", "decatur", "alpharetta", "sandy springs"],
    "Nashville": ["nashville", "franklin", "brentwood"],
    "Las Vegas": ["las vegas", "henderson", "paradise"],
    "Washington DC": ["washington", "arlington", "bethesda", "alexandria", "rockville", "tysons"],
    "Philadelphia": ["philadelphia", "king of prussia", "conshohocken"],
    "Seattle": ["seattle", "bellevue", "redmond", "kirkland"],
    "Miami": ["miami", "miami beach", "fort lauderdale", "coral gables"],
    "Denver": ["denver", "boulder", "aurora"],
    "Houston": ["houston", "the woodlands", "sugar land"],
}


def bucket(e, cfg):
    if e["online"]:
        return "Virtual"
    if (e.get("country") or "US").upper() not in ("US", "USA", "UNITED STATES", ""):
        return None
    hay = f" {e.get('city','')} | {e.get('address','')} ".lower()
    for metro, towns in METRO.items():
        if any(f" {t}" in hay or f"{t}," in hay or hay.strip().startswith(t) for t in towns):
            return metro
    return None  # in-person with no recognizable US metro: kept in raw data, not shown


def clean_title(t):
    t = re.sub(r"^[^\w(\[\"']+", "", t or "").strip()   # leading emojis / bullets
    t = re.sub(r"\s+", " ", t)
    if t.isupper() and len(t) > 12:                       # SHOUTY TITLES -> Title Case
        t = t.title()
    return t


def tidy(s):
    return re.sub(r"\s+", " ", s or "").strip(" ,")


def main():
    cfg = json.load(open("config.json"))
    rel = cfg["relevance"]
    rows = load_jsonl("data/raw/latest.jsonl")
    today = dt.date.today().isoformat()
    horizon = (dt.date.today() + dt.timedelta(days=cfg["days_ahead"])).isoformat()

    try:
        verdicts = json.load(open("data/cache/verdicts.json"))
    except (FileNotFoundError, ValueError):
        verdicts = {}
    scored = []
    for ev in rows:
        s, why = score(ev, rel)
        v = verdicts.get(f"{ev['source']}:{ev['source_id']}")
        if v is not None and "relevant" in v:
            # the LLM verdict (name -> description -> people research) wins over keywords
            ev["llm"] = v
            s = max(s, rel["threshold"]) if v.get("relevant") else min(s, rel["threshold"] - 1)
            why = "; ".join(v.get("evidence") or []) or why
        ev["score"], ev["why"] = s, why
        scored.append(ev)
    scored.sort(key=lambda e: -e["score"])

    with open("data/model/scored.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["score", "keep", "why", "source", "title", "start", "site_city", "organizer", "hosts", "url"])
        for e in scored:
            w.writerow([e["score"], e["score"] >= rel["threshold"], e["why"], e["source"], e["title"],
                        e["start"], e["site_city"], e["organizer"], "; ".join(h["name"] for h in e["hosts"]), e["url"]])

    site, best, dropped = [], {}, {"not healthtech": 0, "past": 0, "too far out": 0, "no US city match": 0, "duplicate": 0}
    for e in scored:
        if e["score"] < rel["threshold"]:
            dropped["not healthtech"] += 1; continue
        start = local_iso(e["start"], e["timezone"])
        if start[:10] < today:
            dropped["past"] += 1; continue
        if start[:10] > horizon:
            dropped["too far out"] += 1; continue
        city = bucket(e, cfg)
        if not city:
            dropped["no US city match"] += 1; continue
        key = norm(e["title"]) + start[:10]
        row = {"t": clean_title(e["title"]), "s": start, "e": local_iso(e["end"], e["timezone"]),
               "w": when(start, local_iso(e["end"], e["timezone"])), "m": city,
               "v": "" if city == "Virtual" else tidy(e["address"] or e["venue"] or "Venue on event page"),
               "p": e.get("price") or "", "y": ((e.get("llm") or {}).get("why_go") or blurb(e) or e["why"]), "u": e["url"], "r": 0,
               "src": e["source"], "score": e["score"], "why": e["why"],
               "cat": (e.get("llm") or {}).get("category", ""), "ai": bool((e.get("llm") or {}).get("why_go")),
               "_desc_len": len(e["description"] or "")}
        if key in best:  # same event on Luma and Eventbrite: keep the richer listing
            dropped["duplicate"] += 1
            if row["_desc_len"] > best[key]["_desc_len"]:
                best[key] = row
            continue
        best[key] = row
    site = sorted(best.values(), key=lambda r: (r["m"] != "Virtual", r["m"], r["s"]))
    for r in site:
        r.pop("_desc_len", None)

    # Clean CSV laid out the way the site shows events: grouped by city, soonest first.
    with open("data/model/clean_events.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["city", "date", "time", "title", "venue", "price", "why_go", "category", "evidence", "written_by_llm", "score", "source", "url"])
        for r in sorted(site, key=lambda r: (r["m"] == "Virtual", r["m"], r["s"])):
            w.writerow([r["m"], r["s"][:10], r["w"], r["t"], r["v"], r["p"], r["y"], r["cat"], r["why"], r["ai"], r["score"], r["src"], r["u"]])
    print("dropped:", dropped)
    json.dump(site, open("data/model/events.json", "w"), ensure_ascii=False, indent=1)
    print(f"scored {len(scored)}; {len(site)} pass the healthtech filter for the site")


if __name__ == "__main__":
    main()
