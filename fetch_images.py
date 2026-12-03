#!/usr/bin/env python3
"""Attach a lead photo to every story in a digest.

For each item in digests/<date>.json: fetch the article page, pull its social-preview
image (og:image → twitter:image → JSON-LD image → first sizable <img>), download it to
images/, normalise it with Pillow when available, and write the local path back into the
JSON as "image" (plus "image_credit" from the item's source).

    python3 fetch_images.py --date 2026-12-03
    python3 fetch_images.py --date 2026-12-03 --force

Idempotent: items that already point at an existing file are skipped unless --force.
Images are kept outside docs/ because generate.py rebuilds docs/ from scratch; the
generator copies images/ across on every build.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIGESTS = ROOT / "digests"
IMAGES = ROOT / "images"
VENV_PY = Path.home() / ".venvs" / "imgen" / "bin" / "python"

UA = ("Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
MAX_BYTES = 8 * 1024 * 1024
MIN_BYTES = 6 * 1024          # anything smaller is a spacer/placeholder
TARGET_W = 1000
JPEG_QUALITY = 78


def ensure_pillow() -> None:
    """Re-exec under the helper venv when Pillow is missing (resizing is optional)."""
    try:
        import PIL  # noqa: F401
    except ImportError:
        if VENV_PY.exists() and Path(sys.executable) != VENV_PY:
            os.execv(str(VENV_PY), [str(VENV_PY), __file__, *sys.argv[1:]])


def get(url: str, timeout: int = 25, referer: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,image/avif,image/webp,image/*,*/*;q=0.8",
        "Accept-Language": "en-CA,en;q=0.9",
        **({"Referer": referer} if referer else {}),
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(MAX_BYTES + 1)


def get_image(url: str, referer: str | None = None) -> bytes:
    """Fetch image bytes, falling back to the weserv proxy for blocked CDNs.

    media-cdn.socastsrm.com (rdnewsNOW's image host) is Cloudflare-fronted and times
    out from this host, so a proxy is the only way to get real photos for those stories.
    """
    try:
        raw = get(url, referer=referer)
        if len(raw) >= MIN_BYTES:
            return raw
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
        pass
    target = url.split("://", 1)[-1]
    proxy = (f"https://images.weserv.nl/?url={urllib.parse.quote(target, safe='')}"
             f"&w={TARGET_W}&output=jpg&q={JPEG_QUALITY}")
    return get(proxy, referer=referer)


def meta_content(page: str, *, prop: str | None = None, name: str | None = None) -> str | None:
    attrs = []
    if prop:
        attrs += [rf'property=["\']{re.escape(prop)}["\']', rf'name=["\']{re.escape(prop)}["\']']
    if name:
        attrs += [rf'name=["\']{re.escape(name)}["\']', rf'property=["\']{re.escape(name)}["\']']
    for attr in attrs:
        for tag in re.findall(rf"<meta[^>]*{attr}[^>]*>", page, re.I):
            m = re.search(r'content=["\']([^"\']+)["\']', tag, re.I)
            if m and m.group(1).strip():
                return m.group(1).strip()
    return None


def jsonld_image(page: str) -> str | None:
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except Exception:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            img = node.get("image")
            if isinstance(img, str) and img.startswith("http"):
                return img
            if isinstance(img, dict) and isinstance(img.get("url"), str):
                return img["url"]
            if isinstance(img, list) and img:
                first = img[0]
                if isinstance(first, str):
                    return first
                if isinstance(first, dict) and isinstance(first.get("url"), str):
                    return first["url"]
            stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
    return None


def first_img(page: str) -> str | None:
    for tag in re.findall(r"<img[^>]+>", page, re.I)[:40]:
        m = re.search(r'\ssrc=["\']([^"\']+)["\']', tag, re.I)
        if not m:
            continue
        src = m.group(1)
        if re.search(r"(logo|icon|sprite|avatar|badge|pixel|1x1|spacer|placeholder)", src, re.I):
            continue
        if src.endswith(".svg") or src.startswith("data:"):
            continue
        return src
    return None


def pick_image(page: str, article_url: str) -> str | None:
    candidates = [
        meta_content(page, prop="og:image:secure_url"),
        meta_content(page, prop="og:image"),
        meta_content(page, name="twitter:image"),
        jsonld_image(page),
        first_img(page),
    ]
    base = re.match(r"(https?://[^/]+)", article_url)
    for cand in candidates:
        if not cand:
            continue
        cand = html.unescape(cand).strip()
        if cand.startswith("//"):
            cand = "https:" + cand
        elif cand.startswith("/") and base:
            cand = base.group(1) + cand
        if not cand.startswith("http"):
            continue
        if re.search(r"(logo|icon|sprite|default[-_]?share|placeholder)", cand, re.I):
            continue
        # CBC hands out a 620px social variant; ask the same transform for a sharper one
        cand = re.sub(r"(Resize(?:%3D|=))620", r"\g<1>1240", cand)
        return cand
    return None


def normalise(raw: bytes, dest_stem: Path) -> Path | None:
    """Save as JPEG at TARGET_W wide when Pillow is around; otherwise store as-is."""
    try:
        from PIL import Image
    except ImportError:
        dest = dest_stem.with_suffix(".img")
        dest.write_bytes(raw)
        return dest
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception:
        return None
    if img.width < 200 or img.height < 120:
        return None
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    if img.width > TARGET_W:
        ratio = TARGET_W / img.width
        img = img.resize((TARGET_W, max(1, int(img.height * ratio))), Image.LANCZOS)
    dest = dest_stem.with_suffix(".jpg")
    img.save(dest, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
    return dest


def prune() -> None:
    """Delete image files no digest references (re-fetches change the content hash)."""
    referenced = set()
    for digest_path in DIGESTS.glob("*.json"):
        try:
            data = json.loads(digest_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        for section in data.get("sections") or []:
            for item in section.get("items") or []:
                if item.get("image"):
                    referenced.add(Path(item["image"]).name)
    if not IMAGES.is_dir():
        return
    removed = 0
    for f in IMAGES.iterdir():
        if f.is_file() and f.name not in referenced:
            f.unlink()
            removed += 1
    if removed:
        print(f"pruned {removed} orphaned image(s)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    path = DIGESTS / f"{args.date}.json"
    if not path.exists():
        raise SystemExit(f"no digest at {path}")
    ensure_pillow()
    IMAGES.mkdir(exist_ok=True)

    data = json.loads(path.read_text(encoding="utf-8"))
    added = skipped = failed = 0

    for section in data.get("sections") or []:
        for item in section.get("items") or []:
            existing = item.get("image")
            if existing and (ROOT / existing).exists() and not args.force:
                skipped += 1
                continue
            url = item.get("url")
            if not url:
                failed += 1
                continue
            try:
                page = get(url).decode("utf-8", "replace")
                img_url = pick_image(page, url)
                if not img_url:
                    print(f"  no image: {item.get('headline','')[:60]}")
                    failed += 1
                    continue
                raw = get_image(img_url, referer=url)
                if len(raw) < MIN_BYTES:
                    print(f"  too small ({len(raw)}B): {img_url[:90]}")
                    failed += 1
                    continue
                stem = IMAGES / hashlib.sha1(img_url.encode()).hexdigest()[:16]
                saved = normalise(raw, stem)
                if not saved:
                    print(f"  unusable image: {img_url[:90]}")
                    failed += 1
                    continue
                item["image"] = str(saved.relative_to(ROOT))
                item["image_credit"] = item.get("image_credit") or item.get("source") or ""
                added += 1
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
                print(f"  fetch failed ({type(exc).__name__}): {item.get('headline','')[:50]}")
                failed += 1

    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"images: +{added} kept {skipped} no-image {failed} -> {path.name}")
    prune()


if __name__ == "__main__":
    main()
