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


def main():
    cfg = json.load(open("config.json"))
    rel = cfg["relevance"]
    rows = load_jsonl("data/raw/latest.jsonl")
    today = dt.date.today().isoformat()
    horizon = (dt.date.today() + dt.timedelta(days=cfg["days_ahead"])).isoformat()

    scored = []
    for ev in rows:
        s, why = score(ev, rel)
        ev["score"], ev["why"] = s, why
        scored.append(ev)
    scored.sort(key=lambda e: -e["score"])

    with open("data/model/scored.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["score", "keep", "why", "source", "title", "start", "site_city", "organizer", "hosts", "url"])
        for e in scored:
            w.writerow([e["score"], e["score"] >= rel["threshold"], e["why"], e["source"], e["title"],
                        e["start"], e["site_city"], e["organizer"], "; ".join(h["name"] for h in e["hosts"]), e["url"]])

    site, seen = [], set()
    for e in scored:
        if e["score"] < rel["threshold"]:
            continue
        start = local_iso(e["start"], e["timezone"])
        if not (today <= start[:10] <= horizon):
            continue
        city = "Virtual" if e["online"] else e["site_city"]
        if not city:
            continue
        key = norm(e["title"]) + start[:10]
        if key in seen:
            continue
        seen.add(key)
        site.append({"t": e["title"], "s": start, "e": local_iso(e["end"], e["timezone"]),
                     "w": when(start, local_iso(e["end"], e["timezone"])), "m": city,
                     "v": "" if e["online"] else (e["address"] or e["venue"] or "Venue on event page"),
                     "p": e.get("price") or "", "y": blurb(e) or e["why"], "u": e["url"], "r": 0,
                     "src": e["source"], "score": e["score"]})
    json.dump(site, open("data/model/events.json", "w"), ensure_ascii=False, indent=1)
    print(f"scored {len(scored)}; {len(site)} pass the healthtech filter for the site")


if __name__ == "__main__":
    main()
