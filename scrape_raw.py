"""STEP 1 - the raw scraper. Pulls every matching event from Luma and Eventbrite with its full
wording (title, description, hosts and their bios) and saves it WITHOUT judging relevance.

Output:
  data/raw/latest.jsonl         everything from this run, one event per line (for code)
  data/raw/latest.csv           same, as a spreadsheet (for you)
  data/raw/YYYY-MM-DD.jsonl     a dated copy, so you build up history to model on

Run:  python scrape_raw.py            (both sources)
      python scrape_raw.py luma       (one source)
"""
import csv, datetime as dt, json, sys
from scraper import luma, eventbrite, localist, meetup, discover
from scraper.common import dump_jsonl

SOURCES = {"luma": luma.scrape, "eventbrite": eventbrite.scrape, "localist": localist.scrape,
           "meetup": meetup.scrape, "discover": discover.scrape}


def to_csv(rows, path):
    cols = ["source", "title", "start", "end", "site_city", "city", "online", "venue", "address",
            "organizer", "hosts", "host_bios", "price", "guest_count", "tags", "summary",
            "description", "url", "found_by", "scraped_at"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(dict(r,
                hosts="; ".join(h["name"] for h in r["hosts"]),
                host_bios=" | ".join(f"{h['name']}: {h['bio']}" for h in r["hosts"] if h.get("bio")),
                tags=", ".join(r["tags"]), found_by=", ".join(sorted(set(r["found_by"])))))


def main():
    cfg = json.load(open("config.json"))
    pick = sys.argv[1:] or list(SOURCES)
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    rows = []
    from scraper.common import DEADLINE, load_jsonl
    try:
        previous = load_jsonl("data/raw/latest.jsonl")
    except FileNotFoundError:
        previous = []
    import time
    for name in pick:
        DEADLINE[name] = time.time() + 60 * cfg.get("time_budget_minutes", {}).get(name, 15)
        print(f"== {name}")
        try:
            got = SOURCES[name](cfg)
        except Exception as e:  # one broken source must not kill the run
            print(f"  !! {name} failed: {e}"); got = []
        for r in got:
            r["scraped_at"] = now
        if not got:
            # A site that blocks us for a day shouldn't wipe its events off the website:
            # keep yesterday's still-upcoming events from that source.
            got = [r for r in previous if r["source"] == name and (r.get("start") or "")[:10] >= now[:10]]
            if got:
                print(f"   {name} gave nothing today; keeping {len(got)} upcoming events from the last run")
        rows += got
        print(f"   {len(got)} events from {name}")
    if not rows:
        sys.exit("No events scraped at all - keeping yesterday's data.")
    day = now[:10]
    dump_jsonl("data/raw/latest.jsonl", rows)
    dump_jsonl(f"data/raw/{day}.jsonl", rows)
    to_csv(rows, "data/raw/latest.csv")
    print(f"saved {len(rows)} raw events")


if __name__ == "__main__":
    main()
