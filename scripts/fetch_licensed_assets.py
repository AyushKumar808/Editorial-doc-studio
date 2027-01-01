#!/usr/bin/env python3
"""
Copyright-gated real archival photo fetcher (Wikimedia Commons + Wikipedia article API).
STRICTLY enforces commercial YouTube monetization-safe licenses:
  ALLOW: Public Domain, CC0, CC BY, CC BY-SA, GODL-India
  BLOCK: NC (NonCommercial), ND (NoDerivatives), Fair use, Copyrighted, Unknown, Watermarked agencies
Writes `assets_manifest.json` (author, license, URL, credit line) + numbered `assets_preview.jpg`.
"""

import argparse
import hashlib
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from PIL import Image, ImageDraw

UA = {"User-Agent": "EditorialDocStudio/1.0 (https://github.com/doorlessai/explainer-video; educational)"}

UNSAFE_RE = re.compile(
    r"(?:\bnc\b|\bnd\b|by-nc|by-nd|-nc\b|-nd\b|non-?commercial|no-?deriv|sampling\+?|fair\s*use|all\s*rights\s*reserved|\bcopyright(?:ed)?\b|\bunknown\b)",
    re.I,
)
SAFE_RE = re.compile(
    r"(?:public[\s-]*domain|\bpd(?:-[a-z0-9-]+)?\b|\bcc0\b|\bcc-zero\b|\bcc[\s-]+by(?:-sa)?\b|\bgodl-india\b)",
    re.I,
)

BAD_TITLE_TOKENS = (
    "flag_of", "coat_of_arms", "emblem", "logo", "icon", "commons-logo", "wikidata",
    "edit-", "symbol", "stamp", "getty", "shutterstock", "alamy", "istock", "reuters", "watermark",
)


def strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def is_safe_license(short_name: str, usage_terms: str = "") -> tuple[bool, str]:
    raw = f"{short_name} {usage_terms}".strip()
    low = raw.lower()
    if not short_name or low in ("unknown", "none"):
        return False, f"BLOCKED(unknown): {raw}"
    m = UNSAFE_RE.search(raw)
    if m:
        return False, f"BLOCKED({m.group(0)}): {short_name}"
    if SAFE_RE.search(raw):
        return True, short_name.strip()
    return False, f"BLOCKED(unverified): {short_name}"


def _http_get(url: str, timeout: int = 20, retries: int = 3) -> bytes:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                ra = e.headers.get("Retry-After") if e.headers else None
                wait = float(ra) if (ra and ra.isdigit()) else (2 ** attempt) * 1.5
                time.sleep(min(wait, 15.0))
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    raise last_err


def fetch_json(url: str) -> dict:
    return json.loads(_http_get(url, timeout=20).decode("utf-8"))


def fetch_candidates_for_item(item: dict) -> list[dict]:
    mode = item.get("mode", "commons_search")
    q = item["query"]
    min_w = int(item.get("min_width", 500))
    out = []

    if mode == "commons_title":
        info = fetch_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action":"query","format":"json","titles":q,"prop":"imageinfo",
            "iiprop":"url|size|mime|extmetadata","iiurlwidth":"1500",
        }))
        pages = list(info.get("query", {}).get("pages", {}).values())
    elif mode == "wikipedia_article":
        d = fetch_json("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "titles": q,
            "prop": "pageimages|images", "piprop": "thumbnail", "pithumbsize": "1500", "imlimit": "12",
        }))
        page = next(iter(d["query"]["pages"].values()))
        lead_title = f"File:{page['pageimage']}" if page.get("pageimage") else None
        titles = [im["title"] for im in page.get("images", []) if im["title"].lower().endswith((".jpg", ".jpeg", ".png"))]
        if lead_title:
            titles = [lead_title] + [t for t in titles if t != lead_title]
        if not titles:
            return []
        info = fetch_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "titles": "|".join(titles[:10]),
            "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "1500",
        }))
        raw_pages = list(info.get("query", {}).get("pages", {}).values())
        # MediaWiki returns pages keyed by pageid (arbitrary order) — re-sort to prefer lead pageimage FIRST!
        order_map = {t.replace("_", " ").lower(): idx for idx, t in enumerate(titles)}
        pages = sorted(raw_pages, key=lambda pg: order_map.get(pg.get("title", "").replace("_", " ").lower(), 999))
    else:
        info = fetch_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": "6",
            "gsrsearch": q, "gsrlimit": "10", "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "1500",
        }))
        pages = list(info.get("query", {}).get("pages", {}).values())

    for p in pages:
        title = p.get("title", "")
        if any(bt in title.lower() for bt in BAD_TITLE_TOKENS):
            continue
        ii = (p.get("imageinfo") or [{}])[0]
        if ii.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            continue
        w, h = ii.get("width", 0), ii.get("height", 0)
        if w < min_w or h < 320:
            continue
        aspect_pref = item.get("aspect")
        if aspect_pref == "landscape" and w / h < 1.15:
            continue
        if aspect_pref == "portrait" and w / h > 1.05:
            continue
        meta = ii.get("extmetadata", {})
        lic_short = strip_html(meta.get("LicenseShortName", {}).get("value", ""))
        lic_terms = strip_html(meta.get("UsageTerms", {}).get("value", ""))
        ok, lic_reason = is_safe_license(lic_short, lic_terms)
        if not ok:
            continue
        raw_artist = strip_html(meta.get("Artist", {}).get("value", ""))
        is_pd = bool(re.match(r"^(?:public[\s-]*domain(?:\s*mark)?|pd(?:-[a-z0-9-]+)?|cc0(?:\s*1\.0)?|cc-zero)$", lic_reason.strip(), re.I))
        if (not raw_artist or re.search(r"^(?:(?:unknown(?:\s+author)?|anonymous|none|n/a|unspecified)\s*)+$", raw_artist, re.I)) and is_pd:
            artist = "Archival Public Domain (photographer uncredited)"
            source_institution = "Wikimedia Commons"
        else:
            artist = raw_artist or "Wikimedia Commons contributor"
            source_institution = ""
        lic_url = strip_html(meta.get("LicenseUrl", {}).get("value", ""))
        # Prefer static upload.wikimedia.org original when <= 2560px to avoid dynamic thumb.wikimedia.org byte drift.
        dl_url = ii.get("url") if (w <= 2560 and ii.get("url")) else (ii.get("thumburl") or ii.get("url"))
        cand = {
            "title": title,
            "url": dl_url,
            "source_page": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
            "w": w, "h": h,
            "license": lic_reason,
            "license_url": lic_url,
            "artist": artist,
        }
        if source_institution:
            cand["source_institution"] = source_institution
        out.append(cand)
    return out


def download_image(url: str, dst: str):
    data = _http_get(url, timeout=25)
    with open(dst, "wb") as f:
        f.write(data)
    return len(data)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--preview", required=True)
    p.add_argument("--existing-manifest", help="Optional read-only shared manifest to reuse already-fetched metadata without re-downloading")
    p.add_argument("--force", action="store_true", help="Re-download even if asset file already exists locally")
    args = p.parse_args()

    cfg = json.load(open(args.config, "r", encoding="utf-8"))
    os.makedirs(args.out_dir, exist_ok=True)
    prev_by_id = {}
    for mp in [args.manifest, args.existing_manifest]:
        if mp and os.path.exists(mp):
            try:
                for a in json.load(open(mp, "r", encoding="utf-8")).get("assets", []):
                    prev_by_id[a["id"]] = a
            except Exception:
                pass
    manifest = {"assets": [], "skipped": [], "reused": []}
    preview_items = []

    for item in cfg.get("items", []):
        aid = item["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", aid):
            raise ValueError("Unsafe asset id")
        # Rule #1: NEVER re-download if asset already exists locally (unless --force)
        if not args.force:
            existing_file = None
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                cand_f = os.path.join(args.out_dir, f"{aid}{ext}")
                if os.path.exists(cand_f) and os.path.getsize(cand_f) > 512:
                    existing_file = cand_f
                    break
            if existing_file:
                entry = prev_by_id.get(aid)
                if entry:
                    manifest["assets"].append(entry)
                    manifest["reused"].append(aid)
                    preview_items.append((aid, existing_file, entry.get("license", "REUSED")))
                    print(f"[REUSE] {aid} -> {os.path.basename(existing_file)} (already downloaded, skipped fetch)", flush=True)
                    continue
                print(f"[KEEP] {aid} -> {os.path.basename(existing_file)} exists without manifest metadata (skipped overwrite; pass --force to refresh)", flush=True)
                manifest["skipped"].append({"id": aid, "query": item["query"], "reason": "exists_without_manifest"})
                continue
        try:
            cands = fetch_candidates_for_item(item)
            if not cands:
                print(f"[SKIP] {aid} — no license-safe match for '{item['query']}'", flush=True)
                manifest["skipped"].append({"id": aid, "query": item["query"], "reason": "no license-safe match"})
                continue
            pick = cands[0]
            ext = ".png" if ".png" in pick["url"].lower().split("?")[0] else ".jpg"
            dst = os.path.join(args.out_dir, f"{aid}{ext}")
            sz = download_image(pick["url"], dst)
            with open(dst, "rb") as downloaded:
                sha = hashlib.sha256(downloaded.read()).hexdigest()
            with Image.open(dst) as im:
                iw, ih = im.size
            entry = {
                "id": aid,
                "file": os.path.basename(dst),
                "w": iw, "h": ih, "kb": round(sz / 1024, 1),
                "title": pick["title"],
                "artist": pick["artist"],
                "license": pick["license"],
                "license_url": pick["license_url"],
                "source_page": pick["source_page"],
                "download_url": pick["url"], "kind": "photo", "sha256": sha,
            }
            with open(os.path.join(args.out_dir, aid + ".receipt.json"), "w", encoding="utf-8") as rec:
                json.dump({"method": "commons", **entry}, rec, ensure_ascii=False, indent=2)
            manifest["assets"].append(entry)
            preview_items.append((aid, dst, pick["license"]))
            print(f"[OK] {aid} ({iw}x{ih}, {pick['license']}) -> {entry['file']}", flush=True)
            time.sleep(0.35)
        except Exception as e:
            print(f"[ERR] {aid}: {e}", flush=True)
            manifest["skipped"].append({"id": aid, "query": item["query"], "reason": str(e)})

    os.makedirs(os.path.dirname(os.path.abspath(args.manifest)), exist_ok=True)
    with open(args.manifest, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    if preview_items:
        cols, tw, th = 4, 480, 270
        rows = (len(preview_items) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, rows * th), (14, 16, 20))
        dr = ImageDraw.Draw(sheet)
        for i, (aid, dst, lic) in enumerate(preview_items):
            with Image.open(dst) as raw_im:
                im = raw_im.convert("RGB")
            im.thumbnail((tw, th), Image.Resampling.LANCZOS)
            gx, gy = (i % cols) * tw, (i // cols) * th
            sheet.paste(im, (gx + (tw - im.width) // 2, gy + (th - im.height) // 2))
            dr.rectangle([gx, gy, gx + 320, gy + 24], fill=(0, 0, 0))
            dr.text((gx + 6, gy + 5), f"{i+1}. {aid} [{lic[:16]}]", fill=(255, 225, 80))
        sheet.save(args.preview, quality=88)
        print(f"Preview saved: {args.preview} ({len(preview_items)} safe assets)")


if __name__ == "__main__":
    main()
