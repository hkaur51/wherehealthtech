"""STEP 2 - decide if each event is healthtech, and write a unique "why go" for it.

Same order Simrat checks events by hand:
  1. Event name            -> obvious health words?
  2. Event description     -> health topics, speakers named in the text
  3. The people            -> hosts + speakers: their bios, then a web search for each person
                              (public LinkedIn headlines, posts, firm pages) - e.g. the AI panel
                              whose lead panelist turns out to be a medtech investor
  4. Summary               -> a small LLM reads all of it and writes why someone should go

Everything is free:
  - LLM: GitHub Models (runs on the job's own GITHUB_TOKEN, ~150 requests/day free)
  - People search: Tavily free plan (1,000 searches/month) via the TAVILY_API_KEY secret.
    Without the key, step 3 uses only the bios the event page lists.
Everything is cached in data/cache/, so each daily run only does NEW events and NEW people.
"""
import datetime as dt, difflib, hashlib, json, os, re, time
import requests
from scraper.common import load_jsonl

CACHE = "data/cache"
MODELS = ["openai/gpt-4o-mini", "openai/gpt-4.1-mini", "openai/gpt-4.1-nano"]  # fallbacks, each has its own free quota
LLM_URL = "https://models.github.ai/inference/chat/completions"
# ---- $0 guardrails: every limit sits below the free tier, and nothing here can buy more ----
MAX_LLM_CALLS = min(int(os.getenv("MAX_LLM_CALLS", "120")), 120)   # GitHub Models free tier: 150/day per model
TAVILY_MONTHLY_CAP = 900                                           # Tavily free plan: 1,000 searches/month
MAX_SEARCHES_PER_RUN = 30
calls = {"llm": 0, "search": 0}
search_off = False


def usage():
    u = load("usage.json", {})
    month = dt.date.today().strftime("%Y-%m")
    if u.get("month") != month:
        u = {"month": month, "tavily": 0}
    return u


def load(name, default):
    try:
        return json.load(open(f"{CACHE}/{name}"))
    except (FileNotFoundError, ValueError):
        return default


def save(name, obj):
    os.makedirs(CACHE, exist_ok=True)
    json.dump(obj, open(f"{CACHE}/{name}", "w"), ensure_ascii=False, indent=1)


# ---------- step 1+2: free keyword pass ----------
def hits(text, words):
    t = " " + re.sub(r"[^a-z0-9.+ -]", " ", (text or "").lower()) + " "
    return [w for w in words if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t)]


def triage(ev, rel):
    """health / maybe / no - decides how much work an event gets."""
    text = f"{ev['title']} {ev['summary']} {ev['description']} {' '.join(ev['tags'])}"
    people = " ".join(f"{h['name']} {h.get('bio','')}" for h in ev["hosts"])
    if hits(text, rel["exclude"]) and not hits(ev["title"], rel["strong"]):
        return "no"
    if hits(text, rel["strong"]) or hits(people, rel["strong"]):
        return "health"
    if hits(text, rel["adjacent"]):
        return "maybe"          # AI / startup / VC / founders night: the people decide
    return "no"


# ---------- step 3: the people ----------
def llm(messages, max_tokens=500):
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        print("  !! no GITHUB_TOKEN - the LLM step is skipped"); return None
    if calls["llm"] >= MAX_LLM_CALLS:
        return None
    for model in MODELS:
        try:
            r = requests.post(LLM_URL, timeout=60, headers={"Authorization": f"Bearer {token}",
                              "Content-Type": "application/json"},
                              json={"model": model, "messages": messages, "temperature": 0.4, "max_tokens": max_tokens})
            if r.status_code == 429:
                print("  llm quota hit on", model); continue   # this model's daily quota is used up: try the next
            if r.status_code >= 400:
                print("  llm HTTP", r.status_code, model, r.text[:200]); continue
            r.raise_for_status()
            calls["llm"] += 1
            time.sleep(4.5)                     # stay under the per-minute limit
            return r.json()["choices"][0]["message"]["content"]
        except Exception as e:  # noqa: BLE001
            print("  llm error", model, str(e)[:120])
    return None


def as_json(text):
    if not text:
        return None
    m = re.search(r"\{[\s\S]*\}", text)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return None


def speakers_in_text(ev):
    """Ask the LLM for speaker/panelist names written in the description (hosts we already have)."""
    if len(ev["description"]) < 80:
        return []
    out = as_json(llm([{"role": "system", "content": "Extract people. Reply with JSON only."},
        {"role": "user", "content": "List the speakers, panelists, judges or featured guests named in this event "
         "description, with their organization if given. JSON: {\"people\":[{\"name\":\"\",\"org\":\"\"}]}. "
         "Max 6. Empty list if none.\n\n" + ev["description"][:3500]}], 300))
    return [p for p in (out or {}).get("people", []) if p.get("name")][:6]


def research(person, cache):
    """Public web results about one person (LinkedIn headline, posts, firm bio). Cached forever."""
    key = re.sub(r"[^a-z0-9]", "", (person["name"] + (person.get("org") or "")).lower())
    if key in cache:
        return cache[key]
    global search_off
    api = os.getenv("TAVILY_API_KEY")
    u = usage()
    if not api or search_off or calls["search"] >= MAX_SEARCHES_PER_RUN or u["tavily"] >= TAVILY_MONTHLY_CAP:
        return None
    q = f'"{person["name"]}" {person.get("org") or ""} healthcare OR medtech OR biotech OR investor linkedin'
    try:
        r = requests.post("https://api.tavily.com/search", timeout=30,
                          json={"api_key": api, "query": q, "max_results": 4, "search_depth": "basic"})
        if r.status_code in (402, 429, 432, 433):     # free credits used up: stop, never pay
            print("  tavily free limit reached; people research paused until next month"); search_off = True; return None
        r.raise_for_status()
        calls["search"] += 1
        u["tavily"] += 1; save("usage.json", u)
        res = [{"title": x.get("title", ""), "url": x.get("url", ""), "text": (x.get("content") or "")[:400]}
               for x in r.json().get("results", [])]
    except Exception as e:  # noqa: BLE001
        print("  search error", str(e)[:120]); return None
    cache[key] = {"name": person["name"], "org": person.get("org", ""), "results": res,
                  "at": dt.date.today().isoformat()}
    return cache[key]


# ---------- step 4: verdict + "why go" ----------
SYSTEM = """You curate wherehealthtech.com, a calendar of events for people in healthcare, health tech,
tech-for-health and life sciences (biotech, pharma, medtech). An event counts if its topic is any of those,
OR if a host/speaker/judge works in, builds for, researches, or invests in those fields - even when the
event itself is about general AI, startups or venture. Use ONLY the evidence given; never invent people,
roles or facts. Web results can be about a different person with the same name - only use one if the
organization or context matches.

Reply with JSON only:
{"relevant": true/false,
 "category": "health" | "healthtech" | "tech x health" | "life sciences" | "none",
 "confidence": 0.0-1.0,
 "why_go": "2 short sentences for an attendee. Name the specific people, roles, companies or sessions that
            make it worth going, and who it suits (clinicians, founders, investors, researchers...).
            Plain, warm, specific. No hype words (amazing, unmissable, don't miss). Don't start with 'Join'.",
 "evidence": ["short facts you relied on, e.g. 'Panelist Jane Doe: partner at X, medtech investor'"]}"""


def verdict(ev, people_notes, avoid):
    body = {"name": ev["title"], "when": ev["start"], "city": ev["site_city"], "online": ev["online"],
            "organizer": ev["organizer"], "description": ev["description"][:3000] or ev["summary"],
            "hosts": [{"name": h["name"], "bio": h.get("bio", ""), "linkedin": h.get("linkedin", "")} for h in ev["hosts"]][:6],
            "people_research": people_notes}
    msg = json.dumps(body, ensure_ascii=False)
    if avoid:
        msg += "\n\nYour why_go must read differently from these other listings: " + " | ".join(avoid[:3])
    return as_json(llm([{"role": "system", "content": SYSTEM}, {"role": "user", "content": msg}], 450))


def fingerprint(ev):
    return hashlib.sha1(f"{ev['title']}|{ev['description'][:2000]}|{[h['name'] for h in ev['hosts']]}".encode()).hexdigest()[:12]


def main():
    cfg = json.load(open("config.json"))
    rel = cfg["relevance"]
    rows = load_jsonl("data/raw/latest.jsonl")
    verdicts, people = load("verdicts.json", {}), load("people.json", {})
    today = dt.date.today().isoformat()
    horizon = (dt.date.today() + dt.timedelta(days=cfg["days_ahead"])).isoformat()

    todo, counts = [], {"health": 0, "maybe": 0, "no": 0, "cached": 0}
    for ev in rows:
        if not (today <= (ev["start"] or "")[:10] <= horizon):
            continue
        key = f"{ev['source']}:{ev['source_id']}"
        if key in verdicts and verdicts[key].get("fp") == fingerprint(ev):
            counts["cached"] += 1; continue
        t = triage(ev, rel); counts[t] += 1
        if t == "no":
            verdicts[key] = {"fp": fingerprint(ev), "relevant": False, "category": "none", "why_go": "",
                             "evidence": ["no health or adjacent signal"], "triage": "no"}
        else:
            todo.append((ev["start"], key, t, ev))
    todo.sort()                                   # soonest events first, so quotas go where they matter
    print("triage:", counts, "-> LLM queue", len(todo))
    print("tavily key:", "yes" if os.getenv("TAVILY_API_KEY") else "no (people research uses event-page bios only)")

    written = [v["why_go"] for v in verdicts.values() if v.get("why_go")]
    for _, key, t, ev in todo:
        if calls["llm"] >= MAX_LLM_CALLS:
            print("  daily LLM budget reached; the rest wait for tomorrow"); break
        notes = []
        if ev["source"] == "luma" and not ev["description"]:
            from scraper.luma import add_description
            add_description(ev)                   # city-feed events: read the page before judging
        if t == "maybe":                          # step 3 only where the people decide it
            cands = [{"name": h["name"], "org": ""} for h in ev["hosts"] if h["name"]][:3] + speakers_in_text(ev)
            for p in cands[:5]:
                r = research(p, people)
                if r and r["results"]:
                    notes.append({"person": p["name"], "org": p.get("org", ""), "web": r["results"][:3]})
        v = verdict(ev, notes, [])
        if v and v.get("why_go"):
            near = [w for w in written if difflib.SequenceMatcher(None, w.lower(), v["why_go"].lower()).ratio() > 0.8]
            if near:                              # keep every description unique
                v2 = verdict(ev, notes, near)
                v = v2 or v
        if not v:
            continue                              # no LLM answer today: retry tomorrow
        v.update(fp=fingerprint(ev), triage=t, researched=[n["person"] for n in notes])
        verdicts[key] = v
        if v.get("why_go"):
            written.append(v["why_go"])
        print(f"  {'KEEP' if v.get('relevant') else 'skip'} [{t}] {ev['title'][:60]}")
    save("verdicts.json", verdicts); save("people.json", people)
    print(f"llm calls {calls['llm']} (free cap {MAX_LLM_CALLS}/day), searches {calls['search']} "
          f"(this month {usage()['tavily']}/{TAVILY_MONTHLY_CAP}, free plan 1,000)")


if __name__ == "__main__":
    main()
