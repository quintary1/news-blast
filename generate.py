#!/usr/bin/env python3
"""Static site generator for the daily local-news digest.

Reads digests/*.json (one file per day, named YYYY-MM-DD.json), writes:
  site/index.html                 latest digest
  site/digests/YYYY-MM-DD.html    permalink per day
  site/archive.html               every day, newest first
  site/feed.xml                   RSS 2.0
  site/style.css                  shared stylesheet

Digest JSON shape:
{
  "date": "2026-12-03",
  "heading": "Local news",                       # optional, defaults below
  "sections": [
    {"name": "Red Deer area",
     "items": [{"headline": "...", "summary": "...",
                "source": "rdnewsNOW", "url": "https://..."}]}
  ]
}
"""

import argparse
import html
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIGESTS = ROOT / "digests"
SITE = ROOT / "docs"
SITE_TITLE = "Local news — Red Deer & area"
SITE_TAGLINE = "Daily blast: Red Deer and Red Deer County, surrounding towns, Edmonton, Calgary, Alberta, Canada."

STYLE = """
:root{--bg:#0f1115;--panel:#171a21;--panel-2:#1d222b;--line:#2a3140;--ink:#e8ecf3;
--muted:#98a2b3;--accent:#7aa2f7;--accent-2:#f7c97a;--tag:#22304a}
@media (prefers-color-scheme: light){:root{--bg:#f6f7f9;--panel:#fff;--panel-2:#f2f4f8;
--line:#e2e6ee;--ink:#131720;--muted:#5b6472;--accent:#1f5fbf;--accent-2:#8a5a00;--tag:#e7eefc}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.6 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
.wrap{max-width:760px;margin:0 auto;padding:32px 20px 72px}
header.site{display:flex;align-items:baseline;justify-content:space-between;gap:16px;
flex-wrap:wrap;border-bottom:1px solid var(--line);padding-bottom:14px;margin-bottom:8px}
header.site .brand{font-weight:700;letter-spacing:-.01em}
header.site nav a{color:var(--muted);font-size:14px;margin-left:14px}
h1{font-size:clamp(1.5rem,4vw,2rem);line-height:1.2;letter-spacing:-.02em;margin:24px 0 6px}
p.tagline{color:var(--muted);margin:0 0 28px;font-size:15px}
section.tier{margin:0 0 34px}
h2.tier{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--accent-2);
margin:0 0 12px;padding-bottom:8px;border-bottom:1px solid var(--line)}
article.item{background:var(--panel);border:1px solid var(--line);border-radius:12px;
padding:16px 18px;margin:0 0 12px;transition:border-color .15s ease,transform .15s ease}
article.item:hover{border-color:var(--accent);transform:translateY(-1px)}
article.item h3{margin:0 0 8px;font-size:1.06rem;line-height:1.35;letter-spacing:-.01em}
article.item h3 a{color:var(--ink)}
article.item h3 a:hover{color:var(--accent)}
article.item p{margin:0 0 12px;color:var(--ink);opacity:.92;font-size:16.5px;line-height:1.68}
a.thumb-link{display:block;margin:0 0 14px}
img.thumb{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:10px;
background:var(--panel-2);border:1px solid var(--line)}
p.credit{margin:6px 0 0;font-size:11.5px;color:var(--muted);opacity:1;letter-spacing:.01em}
footer.src{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--muted);flex-wrap:wrap}
footer.src span.pill{background:var(--tag);color:var(--accent);border-radius:999px;
padding:2px 9px;font-weight:600;letter-spacing:.01em}
footer.src a{color:var(--muted);word-break:break-all}
ul.days{list-style:none;padding:0;margin:0}
ul.days li{background:var(--panel);border:1px solid var(--line);border-radius:10px;
padding:14px 16px;margin:0 0 10px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
ul.days li a{font-weight:600}
ul.days li small{color:var(--muted)}
footer.site{margin-top:44px;padding-top:16px;border-top:1px solid var(--line);
color:var(--muted);font-size:13px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
@media (max-width:520px){.wrap{padding:22px 14px 56px}article.item{padding:14px}}
""".strip()


def esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def load_all():
    out = []
    for path in sorted(DIGESTS.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # keep the build alive on a bad file
            print(f"warn: skipping {path.name}: {exc}")
            continue
        date = data.get("date") or path.stem
        try:
            parsed = datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            print(f"warn: bad date in {path.name}")
            continue
        data["date"] = date
        data["_dt"] = parsed
        out.append(data)
    out.sort(key=lambda d: d["_dt"], reverse=True)
    return out


def item_count(digest) -> int:
    return sum(len(s.get("items") or []) for s in digest.get("sections") or [])


def render_page(digest, all_digests, *, root_prefix: str = "", canonical: str = "") -> str:
    nice = digest["_dt"].strftime("%A, %B %-d, %Y")
    heading = digest.get("heading") or nice
    tiers = []
    for section in digest.get("sections") or []:
        items = section.get("items") or []
        if not items:
            continue
        cards = []
        for it in items:
            url = it.get("url") or "#"
            summary = (it.get("summary") or "").strip()
            src = it.get("source") or ""
            image = it.get("image") or ""
            thumb = (f'<a class="thumb-link" href="{esc(url)}"><img class="thumb" '
                     f'src="{root_prefix}{esc(image)}" alt="" loading="lazy" decoding="async"></a>'
                     if image else "")
            credit = (f'<p class="credit">Photo: {esc(it.get("image_credit") or "")}</p>'
                      if image and it.get("image_credit") else "")
            cards.append(f"""      <article class="item">
        {thumb}
        <h3><a href="{esc(url)}">{esc(it.get('headline',''))}</a></h3>
        {f'<p>{esc(summary)}</p>' if summary else ''}
        <footer class="src">{f'<span class="pill">{esc(src)}</span>' if src else ''}<a href="{esc(url)}">Read the story</a></footer>{credit}
      </article>""")
        tiers.append(f"""  <section class="tier">
    <h2 class="tier">{esc(section.get('name',''))}</h2>
{chr(10).join(cards)}
  </section>""")

    others = [d for d in all_digests if d["date"] != digest["date"]][:5]
    more = ""
    if others:
        links = "".join(
            f'\n      <li><a href="{root_prefix}digests/{d["date"]}.html">{d["_dt"].strftime("%A, %B %-d, %Y")}</a>'
            f'<small>{item_count(d)} stories</small></li>' for d in others)
        more = f"""
  <section class="tier">
    <h2 class="tier">Earlier blasts</h2>
    <ul class="days">{links}
    </ul>
  </section>"""

    canon = f'\n<link rel="canonical" href="{esc(canonical)}">' if canonical else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(heading)} — {esc(SITE_TITLE)}</title>
<meta name="description" content="{esc(SITE_TAGLINE)}">
<link rel="stylesheet" href="{root_prefix}style.css">{canon}
</head>
<body>
<div class="wrap">
  <header class="site">
    <span class="brand">Red Deer &amp; area news</span>
    <nav><a href="{root_prefix}index.html">Today</a><a href="{root_prefix}archive.html">Archive</a><a href="{root_prefix}feed.xml">RSS</a></nav>
  </header>
  <h1>{esc(heading)}</h1>
  <p class="tagline">{esc(SITE_TAGLINE)}</p>
{chr(10).join(tiers)}{more}
  <footer class="site">
    <span>{item_count(digest)} stories · compiled {esc(nice)}</span>
    <span>Built from public reporting. Links go to the original outlets.</span>
  </footer>
</div>
</body>
</html>
"""


def render_archive(all_digests) -> str:
    rows = "\n".join(
        f'      <li><a href="digests/{d["date"]}.html">{d["_dt"].strftime("%A, %B %-d, %Y")}</a>'
        f'<small>{item_count(d)} stories</small></li>' for d in all_digests)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Archive — {esc(SITE_TITLE)}</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<div class="wrap">
  <header class="site">
    <span class="brand">Red Deer &amp; area news</span>
    <nav><a href="index.html">Today</a><a href="archive.html">Archive</a><a href="feed.xml">RSS</a></nav>
  </header>
  <h1>Archive</h1>
  <p class="tagline">{esc(SITE_TAGLINE)}</p>
  <section class="tier">
    <ul class="days">
{rows}
    </ul>
  </section>
  <footer class="site"><span>{len(all_digests)} day(s) published</span></footer>
</div>
</body>
</html>
"""


def rfc822(dt: datetime) -> str:
    return dt.replace(tzinfo=timezone.utc, hour=11).strftime("%a, %d %b %Y %H:%M:%S +0000")


def render_feed(all_digests, base_url: str) -> str:
    base = base_url.rstrip("/")
    items = []
    for d in all_digests[:20]:
        link = f"{base}/digests/{d['date']}.html"
        desc_items = []
        for section in d.get("sections") or []:
            for it in section.get("items") or []:
                desc_items.append(f"{it.get('headline','')} — {it.get('summary','')}")
        desc = html.escape(" ".join(desc_items))
        items.append(f"""    <item>
      <title>{esc((d.get('heading') or d['_dt'].strftime('%A, %B %-d, %Y')))}</title>
      <link>{esc(link)}</link>
      <guid isPermaLink="true">{esc(link)}</guid>
      <pubDate>{rfc822(d['_dt'])}</pubDate>
      <description>{desc}</description>
    </item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>{esc(SITE_TITLE)}</title>
    <link>{esc(base)}/</link>
    <description>{esc(SITE_TAGLINE)}</description>
    <language>en-ca</language>
{chr(10).join(items)}
  </channel>
</rss>
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=None,
                    help="public URL of the site (used for RSS/canonical links)")
    ap.add_argument("--out", default=None, help="output directory (default: docs/)")
    args = ap.parse_args()
    out_dir = Path(args.out).resolve() if args.out else SITE
    if not args.base_url:
        cfg_path = ROOT / "config.json"
        args.base_url = (json.loads(cfg_path.read_text(encoding="utf-8")).get("base_url")
                         if cfg_path.exists() else "https://example.github.io/news-blast")

    digests = load_all()
    if not digests:
        raise SystemExit(f"no digests found in {DIGESTS}")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "digests").mkdir(parents=True)
    (out_dir / "style.css").write_text(STYLE + "\n", encoding="utf-8")
    # images/ lives outside the build dir (sqlite-free, committed once per story)
    src_images = ROOT / "images"
    if src_images.is_dir():
        shutil.copytree(src_images, out_dir / "images")

    for d in digests:
        page = render_page(d, digests, root_prefix="../",
                           canonical=f"{args.base_url.rstrip('/')}/digests/{d['date']}.html")
        (out_dir / "digests" / f"{d['date']}.html").write_text(page, encoding="utf-8")

    latest = digests[0]
    (out_dir / "index.html").write_text(
        render_page(latest, digests, root_prefix="", canonical=f"{args.base_url.rstrip('/')}/"),
        encoding="utf-8")
    (out_dir / "archive.html").write_text(render_archive(digests), encoding="utf-8")
    (out_dir / "feed.xml").write_text(render_feed(digests, args.base_url), encoding="utf-8")
    # GitHub Pages: don't run Jekyll over the output
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    print(f"built {len(digests)} digest(s), latest {latest['date']} "
          f"({item_count(latest)} stories) -> {out_dir}")


if __name__ == "__main__":
    main()
