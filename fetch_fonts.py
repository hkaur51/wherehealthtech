"""Download the site's free fonts into site/fonts (runs in the daily GitHub job).
Mary Kate by Font Fabulous - listed on FontSpace as freeware for personal and commercial use."""
import os, requests
FONTS = {"MaryKate.woff": "https://font.download/cdn/webfont/marykate/MaryKate.woff"}
os.makedirs("site/fonts", exist_ok=True)
for name, url in FONTS.items():
    path = f"site/fonts/{name}"
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        continue
    r = requests.get(url, timeout=30, headers={"User-Agent": "wherehealthtech-build"})
    r.raise_for_status()
    open(path, "wb").write(r.content)
    print("saved", path, len(r.content))
