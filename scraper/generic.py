"""Read one event from any web page: Luma links via Luma's API, everything else via the
schema.org Event data (JSON-LD) that most event sites publish for Google."""
import json, re
from .common import get, record, strip_html
from . import luma

_LD = re.compile(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)


def _events_in(obj):
    if isinstance(obj, list):
        for x in obj:
            yield from _events_in(x)
    elif isinstance(obj, dict):
        t = obj.get("@type")
        t = t if isinstance(t, list) else [t]
        if any(isinstance(x, str) and x.endswith("Event") for x in t):
            yield obj
        for k in ("@graph", "itemListElement", "item", "event", "events"):
            if k in obj:
                yield from _events_in(obj[k])


def _place(loc):
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    if not isinstance(loc, dict):
        return {"online": False, "venue": str(loc or ""), "address": "", "city": "", "region": "", "country": ""}
    online = "Virtual" in str(loc.get("@type", "")) or bool(loc.get("url") and not loc.get("address"))
    a = loc.get("address") or {}
    if isinstance(a, str):
        return {"online": online, "venue": loc.get("name", ""), "address": a, "city": "", "region": "", "country": ""}
    parts = [a.get("streetAddress", ""), a.get("addressLocality", ""), a.get("addressRegion", ""), a.get("postalCode", "")]
    return {"online": online, "venue": loc.get("name", ""), "address": ", ".join(p for p in parts if p),
            "city": a.get("addressLocality", ""), "region": a.get("addressRegion", ""),
            "country": (a.get("addressCountry", {}) or {}).get("name", "") if isinstance(a.get("addressCountry"), dict) else a.get("addressCountry", "")}


def from_ld(ev, url, source, found_by):
    p = _place(ev.get("location"))
    mode = str(ev.get("eventAttendanceMode", ""))
    org = ev.get("organizer") or {}
    if isinstance(org, list):
        org = org[0] if org else {}
    perf = ev.get("performer") or []
    perf = perf if isinstance(perf, list) else [perf]
    return record(
        source=source, source_id=(ev.get("@id") or ev.get("url") or url)[:200], url=ev.get("url") or url,
        title=strip_html(ev.get("name", "")), start=ev.get("startDate", ""), end=ev.get("endDate", ""),
        online=p["online"] or "Online" in mode, venue=p["venue"], address=p["address"], city=p["city"],
        region=p["region"], country=p["country"] or "US",
        description=strip_html(ev.get("description", ""))[:6000],
        organizer=org.get("name", "") if isinstance(org, dict) else str(org),
        hosts=[{"name": x.get("name", ""), "bio": "", "linkedin": "", "website": x.get("url", "")}
               for x in perf if isinstance(x, dict) and x.get("name")][:6],
        found_by=[found_by])


def read(url, source, found_by):
    """Return a list of event records found at url (usually 0 or 1)."""
    m = re.search(r"(?:lu\.ma|luma\.com)/([A-Za-z0-9_-]+)", url)
    if m:
        d = get(f"{luma.API}/url", {"url": m.group(1)}, as_json=True)
        ev = ((d or {}).get("data") or {}).get("event")
        if not ev:
            return []
        r = luma._to_record({"event": ev, "hosts": (d.get("data") or {}).get("hosts") or []}, "", found_by)
        return [luma.add_description(r)] if r["source_id"] else []
    html = get(url, pause=1.0)
    if not html:
        return []
    out = []
    for blob in _LD.findall(html):
        try:
            data = json.loads(blob.strip())
        except ValueError:
            continue
        for ev in _events_in(data):
            if ev.get("name") and ev.get("startDate"):
                out.append(from_ld(ev, url, source, found_by))
    return out[:3]
