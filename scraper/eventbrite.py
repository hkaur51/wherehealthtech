"""Eventbrite: its public search API was shut down in 2019, so this reads the data blob
(window.__SERVER_DATA__) that eventbrite.com/d/<place>/<topic>/ pages embed for every visitor."""
import json
from .common import over_time, get, record, strip_html

BASE = "https://www.eventbrite.com/d"


def _server_data(page_html):
    if not page_html:
        return None
    key = "window.__SERVER_DATA__ = "
    i = page_html.find(key)
    if i < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(page_html[i + len(key):])
        return obj
    except ValueError:
        return None


def _text(v):
    if isinstance(v, dict):
        return strip_html(v.get("html") or v.get("text") or "")
    return strip_html(v or "")


def _to_record(r, site_city, found_by):
    v = r.get("primary_venue") or {}
    a = v.get("address") or {}
    date = lambda d, t: f"{d}T{t}" if d and t else (d or "")
    return record(
        source="eventbrite", source_id=str(r.get("eventbrite_event_id") or r.get("id") or ""),
        url=r.get("url", ""), title=r.get("name", ""),
        start=date(r.get("start_date"), r.get("start_time")), end=date(r.get("end_date"), r.get("end_time")),
        timezone=r.get("timezone", ""), online=bool(r.get("is_online_event")),
        venue=v.get("name", ""), address=a.get("localized_address_display", ""),
        city=a.get("city", ""), region=a.get("region", ""), country=a.get("country", ""),
        site_city=site_city, summary=r.get("summary", "") or "",
        description=_text(r.get("full_description")),
        organizer=str((r.get("primary_organizer") or {}).get("name", "")),
        tags=[t.get("display_name", "") for t in r.get("tags") or [] if isinstance(t, dict)],
        found_by=[found_by],
    )


def scrape(cfg):
    out = {}
    for c in cfg["cities"]:
        loc = c.get("eventbrite")
        if not loc:
            continue
        for q in cfg["eventbrite_queries"]:
            if over_time("eventbrite"):
                break
            n = 0
            for page in range(1, cfg.get("eventbrite_max_pages", 3) + 1):
                url = f"{BASE}/{loc}/{q}/" + (f"?page={page}" if page > 1 else "")
                sd = _server_data(get(url))
                ev = ((sd or {}).get("search_data") or {}).get("events") or {}
                for r in ev.get("results") or []:
                    rec = _to_record(r, c["site_city"], f"eventbrite:{loc}:{q}")
                    if not rec["source_id"] or r.get("is_cancelled"):
                        continue
                    if rec["source_id"] in out:
                        out[rec["source_id"]]["found_by"] += rec["found_by"]
                    else:
                        out[rec["source_id"]] = rec; n += 1
                pg = ev.get("pagination") or {}
                if page >= (pg.get("page_count") or 1):
                    break
            print(f"  eventbrite {loc:<18} {q:<15} +{n}")
    return list(out.values())
