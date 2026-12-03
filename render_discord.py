#!/usr/bin/env python3
"""Render the compact Discord post for the newest digest.

The full stories live on the website; the chat post is a scannable list plus one
link. Deterministic length (<= 1800 chars) so the platform never splits it.

    python3 render_discord.py            # newest digest
    python3 render_discord.py --date 2026-12-03
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIGESTS = ROOT / "digests"
LIMIT = 1800


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def site_url(date: str) -> str | None:
    cfg = ROOT / "config.json"
    if not cfg.exists():
        return None
    base = (json.loads(cfg.read_text(encoding="utf-8")).get("base_url") or "").rstrip("/")
    if not base or "OWNER" in base:
        return None
    return f"{base}/digests/{date}.html"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    args = ap.parse_args()

    if args.date:
        path = DIGESTS / f"{args.date}.json"
    else:
        days = sorted(DIGESTS.glob("*.json"))
        if not days:
            raise SystemExit("no digests yet")
        path = days[-1]
    d = load(path)

    from datetime import datetime
    nice = datetime.strptime(d["date"], "%Y-%m-%d").strftime("%a, %b %-d, %Y")
    lines = [f"**Local news — {nice}**", ""]
    for section in d.get("sections") or []:
        items = section.get("items") or []
        if not items:
            continue
        lines.append(f"**{section.get('name','')}**")
        for it in items:
            src = it.get("source") or ""
            lines.append(f"• {it.get('headline','')}" + (f" — {src}" if src else ""))
        lines.append("")

    url = site_url(d["date"])
    footer = f"Full summaries: {url}" if url else ""
    out = "\n".join(lines).strip()

    if footer:
        if len(out) + len(footer) + 2 <= LIMIT:
            out = f"{out}\n\n{footer}"
        else:
            # too long: drop whole items from the lowest tier until the footer fits
            tiers = [[f"• {i.get('headline','')} — {i.get('source','')}".rstrip(" —")
                      for i in (s.get('items') or [])] for s in d.get("sections") or []]
            tiers = [t for t in tiers if t]
            header = f"**Local news — {nice}**"
            while tiers:
                body = []
                for idx, t in enumerate(tiers):
                    name = [s for s in d["sections"] if s.get("items")][idx].get("name", "")
                    body.append("**" + name + "**")
                    body.extend(t)
                    body.append("")
                candidate = "\n".join([header, ""] + body).strip() + "\n\n" + footer
                if len(candidate) <= LIMIT:
                    out = candidate
                    break
                # drop last item of the last tier
                if len(tiers[-1]) > 1:
                    tiers[-1].pop()
                else:
                    tiers.pop()
            else:
                out = header + "\n\n" + footer

    print(out)
    print(f"\n[chars: {len(out)}]", end="", file=__import__("sys").stderr)


if __name__ == "__main__":
    main()
