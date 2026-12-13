"""Meetup: read the public search page for each city, then each event's schema.org data."""
import re
from urllib.parse import quote
from .common import get, over_time
from . import generic


def scrape(cfg):
    out, seen = [], set()
    for c in cfg["cities"]:
        loc = c.get("meetup")
        if not loc:
            continue
        for q in cfg.get("meetup_queries", ["health tech"]):
            if over_time("meetup"):
                print("  meetup: time budget used"); return out
            page = get(f"https://www.meetup.com/find/?keywords={quote(q)}&location={quote(loc)}&source=EVENTS", pause=1.2)
            if not page:
                continue
            links = []
            for m in re.finditer(r'https://www\.meetup\.com/[A-Za-z0-9_-]+/events/\d+/?', page):
                u = m.group(0).rstrip("/") + "/"
                if u not in seen:
                    seen.add(u); links.append(u)
            n = 0
            for u in links[: cfg.get("meetup_max_per_query", 8)]:
                for r in generic.read(u, "meetup", f"meetup:{loc}:{q}"):
                    r["site_city"] = c["site_city"]; out.append(r); n += 1
            print(f"  meetup {c['site_city']:<16} {q:<14} +{n}")
    return out
