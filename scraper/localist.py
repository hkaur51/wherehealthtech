"""University / hospital calendars that run on Localist (a public JSON API: /api/2/events).
Pulls the next ~60 days and lets the health filter decide what's relevant."""
import re
from .common import get, record, strip_html, over_time

# University calendars are mostly art, history and sports. Keep only events that mention health,
# so they don't use up the free AI budget (Dec 2026: 2,700 events in, a few dozen relevant).
HEALTH = re.compile(r"\b(health|healthcare|medic\w*|clinic\w*|hospital|patient\w*|biotech\w*|pharma\w*|"
                    r"digital health|medtech|life sciences?|nurs\w+|public health|epidemiolog\w*|"
                    r"genomic\w*|drug|therap\w+|biomedical|neuro\w*|cardi\w+|oncolog\w*|radiolog\w*|imaging|grand rounds|morning report|physician|surg\w+|dental|mental health)\b", re.I)
# ...and only the ones about tech, innovation or building (not internal grand rounds, art or CME).
TECH = re.compile(r"\b(AI|artificial intelligence|machine learning|digital|tech\w*|innovat\w+|startup\w*|"
                  r"entrepreneur\w*|venture|founder\w*|data science|software|device\w*|robot\w*|"
                  r"hackathon|pitch|commerciali[sz]\w+|accelerator|industry)\b")


def scrape(cfg):
    out = []
    for feed in cfg.get("localist", []):
        if over_time("localist"):
            print("  localist: time budget used"); break
        host, n = feed["host"], 0
        for page in range(1, 6):
            d = get(f"https://{host}/api/2/events", {"days": 60, "pp": 100, "page": page}, as_json=True, pause=0.6)
            if not d:
                break
            for w in d.get("events", []):
                e = w.get("event") or {}
                inst = ((e.get("event_instances") or [{}])[0] or {}).get("event_instance") or {}
                start = inst.get("start") or ""
                if not e.get("title") or not start:
                    continue
                online = bool(e.get("experience") == "virtual" or (e.get("location_name") or "").lower() in ("online", "virtual", "zoom"))
                tags = [t for t in (e.get("keywords") or []) + (e.get("tags") or []) if isinstance(t, str)]
                fil = e.get("filters") or {}
                for k in ("event_types", "event_topic", "event_audience", "departments"):
                    tags += [x.get("name", "") for x in fil.get(k, []) if isinstance(x, dict)]
                desc = strip_html(e.get("description") or e.get("description_text") or "")
                blob = e["title"] + " " + desc[:1500] + " " + " ".join(tags)
                if not (HEALTH.search(blob) and TECH.search(blob)):
                    continue
                out.append(record(
                    source="localist", source_id=f"{host}:{e.get('id')}:{start[:10]}",
                    url=e.get("localist_url") or e.get("url") or "", title=strip_html(e["title"]),
                    start=start, end=inst.get("end") or "", online=online,
                    venue=e.get("location_name") or "", address=e.get("address") or e.get("location") or "",
                    city=e.get("city") or feed.get("town", ""), region=feed.get("region", ""), country="US",
                    site_city=feed.get("site_city", ""),
                    description=strip_html(e.get("description") or e.get("description_text") or "")[:5000],
                    organizer=feed.get("name", host) + ((" · " + e["departments"][0]["name"]) if e.get("departments") else ""),
                    tags=tags[:15], price="Free" if e.get("free") else (e.get("ticket_cost") or ""),
                    found_by=[f"localist:{host}"]))
                n += 1
            if (d.get("page") or {}).get("current", page) >= (d.get("page") or {}).get("total", page):
                break
        print(f"  localist {host:<28} +{n}")
    return out
