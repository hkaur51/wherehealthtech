"""STEP 2 - decide if each event is healthtech, and write a unique "why go" for it.

Same order Simrat checks events by hand:
  1. Event name            -> obvious health words?
  2. Event description     -> health topics, speakers named in the text
  3. The people            -> hosts + speakers: their bios, then a web search for each person
                              (public LinkedIn headlines, posts, firm pages) - e.g. the AI panel
                              whose lead panelist turns out to be a medtech investor
  4. Summary               -> a small LLM reads all of it and writes why someone should go

Everything is free:
  - LLM: Google Gemini Flash-Lite free tier via the GEMINI_API_KEY secret (~500 requests/day)
  - People search: Tavily free plan (1,000 searches/month) via the TAVILY_API_KEY secret.
    Without the key, step 3 uses only the bios the event page lists.
Everything is cached in data/cache/, so each daily run only does NEW events and NEW people.
"""
import datetime as dt, difflib, hashlib, json, os, re, time
import requests
from scraper.common import load_jsonl

CACHE = "data/cache"
# Google Gemini free tier (key from aistudio.google.com, no card). GitHub Models was retired on July 30, 2026.
MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-3-27b-it"]  # each has its own free daily quota
LLM_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# ---- $0 guardrails: every limit sits below the free tier, and nothing here can buy more ----
MAX_LLM_CALLS = min(int(os.getenv("MAX_LLM_CALLS", "220")), 450)   # Gemini Flash-Lite free tier: ~500/day per model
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
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        print("  !! no GEMINI_API_KEY secret - the 'why go' step is skipped"); return None
    if calls["llm"] >= MAX_LLM_CALLS or calls.get("llm_off"):
        return None
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    user = "\n\n".join(m["content"] for m in messages if m["role"] != "system")
    for model in MODELS:
        body = {"contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"temperature": 0.4, "maxOutputTokens": max_tokens}}
        if model.startswith("gemma"):          # Gemma has no system slot: put the rules first
            body["contents"][0]["parts"][0]["text"] = system + "\n\n" + user
        else:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        try:
            r = requests.post(LLM_URL.format(model=model), params={"key": key}, timeout=60, json=body)
            if r.status_code == 429:
                print("  llm quota hit on", model); continue   # this model's free quota is used: try the next
            if r.status_code in (402, 403) and "billing" in r.text.lower():
                print("  !! Gemini mentions billing - stopping, we only ever use the free tier"); calls["llm_off"] = True; return None
            if r.status_code >= 400:
                print("  llm HTTP", r.status_code, model, r.text[:200]); continue
            data = r.json()
            text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
            calls["llm"] += 1
            time.sleep(4.5)                     # stay under the free per-minute limit
            return text
        except Exception as e:  # noqa: BLE001
            print("  llm error", model, str(e)[:160])
    # Every free model refused (daily free quota used up): stop asking for the rest of this run.
    # The key has no billing account, so Google can never charge for extra calls; we just wait for tomorrow.
    calls["llm_off"] = True
    print("  free Gemini quota used up for today; remaining events wait for tomorrow's run")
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


def research_org(org, cache):
    """What does this company / fund / lab do? One cached web search per organization, shared free caps."""
    global search_off
    key = org.strip().lower()
    if not key or len(key) < 3:
        return None
    if key in cache:
        return cache[key]
    api = os.getenv("TAVILY_API_KEY")
    u = usage()
    if not api or search_off or calls["search"] >= MAX_SEARCHES_PER_RUN or u["tavily"] >= TAVILY_MONTHLY_CAP:
        return None
    try:
        r = requests.post("https://api.tavily.com/search", timeout=30,
                          json={"api_key": api, "query": f'"{org}" what does it do company OR fund OR startup',
                                "max_results": 3, "search_depth": "basic"})
        if r.status_code in (402, 429, 432, 433):
            print("  tavily free limit reached; research paused until next month"); search_off = True; return None
        r.raise_for_status()
        calls["search"] += 1
        u["tavily"] += 1; save("usage.json", u)
        res = [{"title": x.get("title", ""), "url": x.get("url", ""), "text": (x.get("content") or "")[:350]}
               for x in r.json().get("results", [])]
    except Exception as e:  # noqa: BLE001
        print("  search error", str(e)[:120]); return None
    cache[key] = {"org": org, "results": res, "at": dt.date.today().isoformat()}
    return cache[key]


# ---------- step 4: verdict + "why go" ----------
# RULE (Simrat, Dec 2026): never rewrite a "why go" that's already written. New writing
# instructions apply only to events read for the first time. An event already in
# verdicts.json is never sent to the AI again (the fingerprint is kept only as a record).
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
 "why_go": "2-3 short sentences for an attendee who has never heard of anyone involved. Every time you name a
            company, startup, lab or fund, say in a few words what it does (e.g. 'Pharia Health, which builds
            AI tools for brain health'). Every time you name a person, give their role AND what their
            organization does or invests in (e.g. 'Jane Doe, partner at X, a fund backing early medtech').
            Take these explanations only from the evidence (description, bios, people_research,
            org_research); if the evidence doesn't say what an organization does, don't name it - describe
            the person by role instead. End with who it suits and why it's relevant for them (clinicians,
            founders, investors, researchers, students...). Plain, warm, specific. No hype words
            (amazing, unmissable, don't miss). Don't start with 'Join'.",
 "evidence": ["short facts you relied on, e.g. 'Panelist Jane Doe: partner at X, medtech investor'"]}"""


def verdict(ev, people_notes, avoid, org_notes=None):
    body = {"org_research": org_notes or [], "name": ev["title"], "when": ev["start"], "city": ev["site_city"], "online": ev["online"],
            "organizer": ev["organizer"], "description": ev["description"][:3000] or ev["summary"],
            "hosts": [{"name": h["name"], "bio": h.get("bio", ""), "linkedin": h.get("linkedin", "")} for h in ev["hosts"]][:6],
            "people_research": people_notes}
    msg = json.dumps(body, ensure_ascii=False)
    if avoid:
        msg += "\n\nYour why_go must read differently from these other listings: " + " | ".join(avoid[:3])
    return as_json(llm([{"role": "system", "content": SYSTEM}, {"role": "user", "content": msg}], 650))


def fingerprint(ev):
    return hashlib.sha1(f"{ev['title']}|{ev['description'][:2000]}|{[h['name'] for h in ev['hosts']]}".encode()).hexdigest()[:12]


def main():
    cfg = json.load(open("config.json"))
    rel = cfg["relevance"]
    rows = load_jsonl("data/raw/latest.jsonl")
    verdicts, people, orgs = load("verdicts.json", {}), load("people.json", {}), load("orgs.json", {})
    today = dt.date.today().isoformat()
    horizon = (dt.date.today() + dt.timedelta(days=cfg["days_ahead"])).isoformat()

    todo, counts = [], {"health": 0, "maybe": 0, "no": 0, "cached": 0}
    for ev in rows:
        if not (today <= (ev["start"] or "")[:10] <= horizon):
            continue
        key = f"{ev['source']}:{ev['source_id']}"
        if key in verdicts:                       # rule book: once judged/written, never redo it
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
        spk = speakers_in_text(ev)
        if t == "maybe":                          # step 3 only where the people decide it
            cands = [{"name": h["name"], "org": ""} for h in ev["hosts"] if h["name"]][:3] + spk
            for p in cands[:5]:
                r = research(p, people)
                if r and r["results"]:
                    notes.append({"person": p["name"], "org": p.get("org", ""), "web": r["results"][:3]})
        # what do the named companies / funds do? (so the why-go can explain them)
        onames = []
        for o in [ev.get("organizer") or ""] + [p.get("org", "") for p in spk]:
            o = (o or "").strip()
            if o and o.lower() not in [x.lower() for x in onames] and len(o) < 80:
                onames.append(o)
        org_notes = []
        for o in onames[:3]:
            r = research_org(o, orgs)
            if r and r["results"]:
                org_notes.append({"org": o, "web": r["results"][:2]})
        v = verdict(ev, notes, [], org_notes)
        if v and v.get("why_go"):
            near = [w for w in written if difflib.SequenceMatcher(None, w.lower(), v["why_go"].lower()).ratio() > 0.8]
            if near:                              # keep every description unique
                v2 = verdict(ev, notes, near, org_notes)
                v = v2 or v
        if not v:
            continue                              # no LLM answer today: retry tomorrow
        v.update(fp=fingerprint(ev), triage=t, researched=[n["person"] for n in notes])
        verdicts[key] = v
        if v.get("why_go"):
            written.append(v["why_go"])
        if len(written) % 10 == 0:              # save as we go, so a timeout never loses the day's work
            save("verdicts.json", verdicts); save("people.json", people); save("orgs.json", orgs)
        print(f"  {'KEEP' if v.get('relevant') else 'skip'} [{t}] {ev['title'][:60]}")
    save("verdicts.json", verdicts); save("people.json", people); save("orgs.json", orgs)
    print(f"llm calls {calls['llm']} (free cap {MAX_LLM_CALLS}/day), searches {calls['search']} "
          f"(this month {usage()['tavily']}/{TAVILY_MONTHLY_CAP}, free plan 1,000)")


if __name__ == "__main__":
    main()
