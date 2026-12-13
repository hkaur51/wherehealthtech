"""STEP 3 - put the events on the website.
Merges your hand-curated events (data/curated.json, which always win) with the filtered
scraped ones, drops past events, and writes site/index.html from site/template.html.
Cities without an icon on the sun yet stay in the data but don't show; add an icon to show them."""
import datetime as dt, json, re


def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())[:40]


def main():
    tpl = open("site/template.html", encoding="utf-8").read()
    m = re.search(r"const LIGHT=(\{.*?\});", tpl)
    on_ring = set(json.loads(m.group(1))) | {"Virtual"} if m else None

    curated = json.load(open("data/curated.json"))
    scraped = json.load(open("data/model/events.json"))
    keep_from = (dt.date.today() - dt.timedelta(days=14)).isoformat()  # keeps "Recently happened"

    merged, seen, hidden = [], set(), {}
    for e in curated + scraped:
        if e["s"][:10] < keep_from:
            continue
        if on_ring and e["m"] not in on_ring:
            hidden[e["m"]] = hidden.get(e["m"], 0) + 1
            continue
        k = norm(e["t"]) + e["s"][:10]
        if k in seen:
            continue
        seen.add(k)
        merged.append({k2: e.get(k2, "") for k2 in ("t", "s", "e", "w", "m", "v", "p", "y", "u", "r")})
    merged.sort(key=lambda e: e["s"])

    out = tpl.replace("__EV__", json.dumps(merged, ensure_ascii=False))
    open("site/index.html", "w", encoding="utf-8").write(out)
    print(f"site/index.html: {len(merged)} events ({len(curated)} curated + scraped)")
    if hidden:
        print("  not shown (no icon on the sun yet):", hidden)


if __name__ == "__main__":
    main()
