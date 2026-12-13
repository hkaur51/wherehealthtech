"""Luma: uses the same public JSON that luma.com city pages load for logged-out visitors.

Endpoints (checked Dec 2026):
  api.lu.ma/url?url=<slug>                         -> slug to discover-place / calendar id
  api.lu.ma/discover/get-paginated-events          -> events for a city (optionally ?query=)
  api.lu.ma/calendar/get-items                     -> events for one community calendar
  api.lu.ma/event/get?event_api_id=                -> full description + hosts
"""
from .common import over_time, get, record, prosemirror_text, load_jsonl

API = "https://api.lu.ma"


def resolve(slug):
    d = get(f"{API}/url", {"url": slug}, as_json=True)
    if not d:
        return None, None
    data = d.get("data") or {}
    if d.get("kind") == "discover-place":
        return "place", (data.get("place") or {}).get("api_id")
    if d.get("kind") == "calendar":
        return "calendar", (data.get("calendar") or {}).get("api_id")
    return d.get("kind"), None


def _paginate(path, params, max_pages=6):
    cursor = None
    for _ in range(max_pages):
        p = dict(params, pagination_limit=50)
        if cursor:
            p["pagination_cursor"] = cursor
        d = get(f"{API}/{path}", p, as_json=True)
        if not d:
            return
        for e in d.get("entries", []):
            yield e
        cursor = d.get("next_cursor")
        if not d.get("has_more") or not cursor:
            return


def _to_record(entry, site_city, found_by):
    ev = entry.get("event") or {}
    geo = ev.get("geo_address_info") or {}
    hosts = [{"name": h.get("name") or "", "bio": h.get("bio_short") or "",
              "linkedin": h.get("linkedin_handle") or "", "website": h.get("website") or ""}
             for h in entry.get("hosts") or []]
    ti = entry.get("ticket_info") or {}
    price = "Free" if ti.get("is_free") else ((ti.get("price") or {}).get("cents") and
                                             f"${(ti['price']['cents'] or 0)/100:.0f}+") or ""
    slug = ev.get("url") or ""
    return record(
        source="luma", source_id=ev.get("api_id", ""),
        url=f"https://luma.com/{slug}" if slug and not slug.startswith("http") else slug,
        title=ev.get("name", ""), start=ev.get("start_at", ""), end=ev.get("end_at", ""),
        timezone=ev.get("timezone", ""), online=ev.get("location_type") == "online",
        venue=geo.get("address", ""), address=geo.get("full_address", ""),
        city=geo.get("city", ""), region=geo.get("region", ""), country=geo.get("country_code", ""),
        site_city=site_city, hosts=hosts,
        organizer=(entry.get("calendar") or {}).get("name", ""),
        price=price, guest_count=entry.get("guest_count"), found_by=[found_by],
    )


def add_description(rec):
    d = get(f"{API}/event/get", {"event_api_id": rec["source_id"]}, as_json=True, pause=0.8)
    if not d:
        return rec
    rec["description"] = prosemirror_text(d.get("description_mirror"))
    rec["tags"] = [c.get("name", "") for c in d.get("categories") or [] if isinstance(c, dict)]
    if d.get("hosts"):
        rec["hosts"] = [{"name": h.get("name") or "", "bio": h.get("bio_short") or "",
                         "linkedin": h.get("linkedin_handle") or "", "website": h.get("website") or ""}
                        for h in d["hosts"]]
    return rec


def scrape(cfg):
    out = {}
    for c in cfg["cities"]:
        if not c.get("luma"):
            continue
        kind, pid = resolve(c["luma"])
        if kind != "place" or not pid:
            print(f"  luma: no city page for {c['luma']}"); continue
        feeds = [(q, {"discover_place_api_id": pid, "query": q}) for q in cfg["luma_queries"]]
        if cfg.get("luma_city_feed_too"):
            feeds.append(("city feed", {"discover_place_api_id": pid}))
        for label, params in feeds:
            if over_time("luma"):
                print("  luma: time budget used, stopping early"); break
            n = 0
            for e in _paginate("discover/get-paginated-events", params):
                r = _to_record(e, c["site_city"], f"luma:{c['luma']}:{label}")
                if not r["source_id"]:
                    continue
                if r["source_id"] in out:
                    out[r["source_id"]]["found_by"] += r["found_by"]
                else:
                    out[r["source_id"]] = r; n += 1
            print(f"  luma {c['luma']:<12} {label:<15} +{n}")
    for slug in cfg.get("luma_calendars", []):          # community calendars (health groups run their own)
        if over_time("luma"):
            print("  luma: time budget used, skipping remaining calendars"); break
        if slug.startswith("cal-"):
            cid = slug
        else:
            kind, cid = resolve(slug)
            if kind != "calendar" or not cid:
                print(f"  luma: calendar {slug} not found"); continue
        n = 0
        for e in _paginate("calendar/get-items", {"calendar_api_id": cid, "period": "future"}, max_pages=4):
            r = _to_record(e, "", f"luma-calendar:{slug}")
            if not r["source_id"]:
                continue
            if r["source_id"] in out:
                out[r["source_id"]]["found_by"] += r["found_by"]
            else:
                out[r["source_id"]] = r; n += 1
        print(f"  luma calendar {slug:<22} +{n}")
    # Descriptions are slow (one request per event), so: reuse yesterday's, and only fetch
    # for events a health search surfaced (the plain city feed is mostly non-health).
    cache = {}
    try:
        for r in load_jsonl("data/raw/latest.jsonl"):
            if r.get("source") == "luma" and r.get("description"):
                cache[r["source_id"]] = r
    except FileNotFoundError:
        pass
    todo = 0
    for r in out.values():
        if r["source_id"] in cache:
            old = cache[r["source_id"]]
            r["description"], r["tags"] = old["description"], old.get("tags", [])
            r["hosts"] = old.get("hosts") or r["hosts"]
        elif any(not f.endswith(":city feed") for f in r["found_by"]) and not over_time("luma"):
            add_description(r); todo += 1
    print(f"  luma: {len(cache)} descriptions reused, {todo} fetched")
    return list(out.values())
