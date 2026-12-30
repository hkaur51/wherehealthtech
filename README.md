# wherehealthtech.com: daily events pipeline

Every morning, GitHub runs three steps for free, whether or not your laptop is on:

1. `scrape_raw.py` pulls every health-related event from **Luma** (16 US city pages) and **Eventbrite** (city search pages plus online). It keeps the full wording: title, description, hosts and their bios, venue, price and guest count. Nothing is filtered out at this step.
2. `model.py` scores each event for healthtech relevance and explains why.
3. `build_site.py` merges your hand-picked events (`data/curated.json`, which always take priority) with the ones that passed, then rebuilds `site/index.html`.

## What you get to look at

| File | What it is |
|---|---|
| `data/raw/latest.csv` | Every scraped event with its full text. Open it in Excel or Google Sheets. |
| `data/raw/2026-12-13.jsonl` ... | One dated copy per day. This history is what you'd train your own model on. |
| `data/model/scored.csv` | Every event with a score, keep true/false, and the reason. Sort by score to tune the filter. |
| `site/index.html` | The live site. |

## One-time setup (about 10 minutes)

1. Create a new **private** GitHub repo, e.g. `wherehealthtech`, and upload everything in this folder. Keep the `.github` folder, which is hidden on Mac (press Cmd+Shift+. to see it).
2. In the repo, go to **Settings > Pages > Source** and choose **GitHub Actions**.
3. Go to **Actions > daily events refresh > Run workflow** to run it once now. After that it runs daily at 6:17 AM New York time.
4. For your domain, go to **Settings > Pages > Custom domain** and enter `wherehealthtech.com`. Then add the DNS records GitHub shows you at your domain registrar.

## Tuning without code

Everything lives in `config.json`:
- `cities`: add a city by giving its Luma slug (from luma.com/<slug>) and its Eventbrite slug (from eventbrite.com/d/<slug>/).
- `luma_queries`, `eventbrite_queries`: the search words used on each site.
- `luma_calendars`: slugs of healthtech community calendars to follow, e.g. `"sosv-events"`.
- `relevance`: the word lists and the `threshold` score an event needs to appear on the site.

## Swapping in your own model

`model.py` only has to give each event a `score` and a `why`. Replace the `score()` function with anything you like, such as a classifier trained on `data/raw/*.jsonl` labelled with your own keep/skip decisions, or an LLM call. The rest of the pipeline stays the same.

## Rule book

- Never rewrite a "why go" that's already written. When the writing instructions change, only events read for the first time get the new style; every event already judged keeps its text.
- Newsletters page: list only newsletters that are still active (a new issue in the last 6 months, or a yearly report whose latest edition is from this year). If one goes quiet, drop the newsletter link; keep the firm only if its people are worth following.
- Spend stays at $0: free tiers only, with caps set below every free limit.
- Never scrape LinkedIn directly.
- Keys and private links (like the newsletter script address) live in GitHub secrets, never in the repo.

## Things to know

- Neither site offers a free public search API, so this reads the same public data their pages show logged-out visitors. It's slow and polite (about one request a second). Their terms may not allow this, and their page structure can change. If a source breaks, the run still finishes using the other source.
- Cities with no icon on the sun yet (DC, Philadelphia, Seattle, Miami, Denver, Houston) are scraped and saved in the CSVs but not shown on the site until they get an icon.
- "I'm going", reviews and picks use Claude's built-in storage, so on the GitHub-hosted site they'll need a small login and database (for example Supabase) before they work.

## Staying at $0

Every service runs on a free tier, and the code stops before any limit instead of paying:

| Service | Free allowance | Our cap |
|---|---|---|
| GitHub Actions | free for public repos (2,000 min/month if private) | one ~25-min run/day, hard stop at 40 min |
| Google Gemini Flash-Lite (the "why go" writer) | ~500 requests/day per model, no card | 300/day, falls back to other free models, never paid |
| Tavily (speaker research) | 1,000 searches/month, no card | 30/run and 900/month; pauses on "limit reached" |
| Luma / Eventbrite pages | public pages | polite pace, time-boxed |

To make sure nothing can ever bill you:
- Don't add a payment method to Tavily (the free plan can't charge without one).
- GitHub: Settings > Billing and licensing > Budgets: keep the Actions budget at $0 with "stop usage" on. In Google AI Studio, never attach a billing account to the Gemini key's project, so it can only ever use the free tier.
