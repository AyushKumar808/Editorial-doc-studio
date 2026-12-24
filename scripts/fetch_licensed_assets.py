#!/usr/bin/env python3
"""
Copyright-gated real archival photo fetcher (Wikipedia, Wikimedia Commons, Openverse Images and Pexels).
STRICTLY enforces commercial YouTube monetization-safe licenses:
  ALLOW: Public Domain, CC0, CC BY, CC BY-SA, GODL-India
  BLOCK: NC (NonCommercial), ND (NoDerivatives), Fair use, Copyrighted, Unknown, Watermarked agencies
Writes `assets_manifest.json` (author, license, URL, credit line) + numbered `assets_preview.jpg`.
"""

import argparse
import io
from pathlib import Path
from media_review import fingerprint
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


def _http_get(url: str, timeout: int = 20, retries: int = 3, *, api_key=None) -> bytes:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            if api_key:
                req.add_unredirected_header("Authorization", api_key)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                blob = r.read(32 * 1024**2 + 1)
                if len(blob) > 32 * 1024**2:
                    raise ValueError("Image or API response larger than 32 MiB")
                return blob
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


def _photo_api(mode: str, item: dict) -> list[dict]:
    """Never send an API key to a result, CDN, redirect or log."""
    q = item["query"]
    if mode == "pexels":
        key = os.environ.get("PEXELS_API_KEY", "").strip()
        if not key:
            raise ValueError("Set PEXELS_API_KEY for Pexels, or use openverse_images/commons_search")
        params = {"query": q, "per_page": 15}
        if item.get("aspect") in ("landscape", "portrait"):
            params["orientation"] = item["aspect"]
        url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(params)
        data = json.loads(_http_get(url, api_key=key))
        rows = data.get("photos", [])
    else:
        params = {"q": q, "page_size": 15, "license": "cc0,pdm,by,by-sa",
                  "license_type": "commercial,modification"}
        if item.get("source"):
            params["source"] = item["source"]
        rows = fetch_json("https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(params)).get("results", [])

    out = []
    for row in rows:
        uid = str(row.get("id") or "")
        if not uid or item.get("provider_id") and str(item["provider_id"]) != uid:
            continue
        w, h = int(row.get("width") or 0), int(row.get("height") or 0)
        if w and h and not fits(item, w, h):
            continue
        if mode == "pexels":
            src = row.get("src") or {}
            image = src.get("original") or src.get("large2x") or ""
            page = row.get("url") or ""
            if (urllib.parse.urlsplit(image).hostname != "images.pexels.com" or
                    urllib.parse.urlsplit(page).hostname not in ("www.pexels.com", "pexels.com")):
                continue
            title, artist = row.get("alt") or f"Pexels photo {uid}", row.get("photographer")
            license_name, license_url = "Pexels License", "https://www.pexels.com/license/"
        else:
            lic = (row.get("license") or "").lower()
            if lic not in ("cc0", "pdm", "by", "by-sa") or any(row.get(k) for k in
                    ("watermarked", "sensitive", "sensitive_image", "removed_from_source", "mature")):
                continue
            license_url = row.get("license_url") or ""
            slug = {"cc0":"publicdomain/zero", "pdm":"publicdomain/mark"}.get(lic, "licenses/" + lic)
            if not re.match(r"^https?://(?:www\.)?creativecommons\.org/" + slug + r"/\d", license_url):
                continue
            version = row.get("license_version") or ""
            license_name = ({"cc0":"CC0", "pdm":"Public Domain"}.get(lic, "CC " + lic.upper()) + " " + version).strip()
            title, artist = row.get("title") or "", row.get("creator")
            page, image = row.get("foreign_landing_url") or "", row.get("url") or ""
        if not all(u.startswith("https://") and urllib.parse.urlsplit(u).hostname for u in (page, image)):
            continue
        if not artist or not title or any(t in title.lower() for t in BAD_TITLE_TOKENS):
            continue
        out.append(dict(title=strip_html(title), artist=strip_html(artist), url=image, source_page=page,
                        provider=mode, provider_id=uid, license=license_name, license_url=license_url, w=w, h=h))
    return out


def fits(item, w, h):
    if w < int(item.get("min_width", 500)) or h < 320:
        return False
    return not (item.get("aspect") == "landscape" and w/h < 1.15 or
                item.get("aspect") == "portrait" and w/h > 1.05)


def fetch_candidates_for_item(item: dict) -> list[dict]:
    mode = item.get("mode", "commons_search")
    if mode in ("openverse_images", "pexels"):
        return _photo_api(mode, item)
    if mode not in ("wikipedia_article", "commons_search"):
        raise ValueError(f"Unknown image provider: {mode}")
    q = item["query"]
    min_w = int(item.get("min_width", 500))
    out = []

    if mode == "wikipedia_article":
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
        artist = strip_html(meta.get("Artist", {}).get("value", "")) or "Wikimedia Commons contributor"
        lic_url = strip_html(meta.get("LicenseUrl", {}).get("value", ""))
        out.append({
            "provider": mode, "provider_id": str(p.get("pageid", "")),
            "title": title,
            "url": ii.get("thumburl") or ii.get("url"),
            "source_page": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
            "w": w, "h": h,
            "license": lic_reason,
            "license_url": lic_url,
            "artist": artist,
        })
    return [c for c in out if not item.get("provider_id") or str(item["provider_id"]) == c["provider_id"]]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--preview-only", action="store_true", help="List matching sources without downloading a photo")
    p.add_argument("--out-dir")
    p.add_argument("--manifest")
    p.add_argument("--preview")
    p.add_argument("--existing-manifest", help="Optional read-only shared manifest to reuse already-fetched metadata without re-downloading")
    p.add_argument("--force", action="store_true", help="Re-download even if asset file already exists locally")
    args = p.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
    if args.preview_only:
        for item in cfg["items"]:
            try:
                print(json.dumps({"id":item["id"], "candidates":fetch_candidates_for_item(item)}, ensure_ascii=False))
            except (OSError, ValueError) as exc:
                raise SystemExit(f"{item['id']}: {exc}")
        return
    if not all((args.out_dir, args.manifest, args.preview)):
        p.error("--out-dir, --manifest and --preview are required for import")
    os.makedirs(args.out_dir, exist_ok=True)
    prev_by_id = {}
    for mp in [args.existing_manifest, args.manifest]:
        if mp and os.path.exists(mp):
            for a in json.loads(Path(mp).read_text(encoding="utf-8-sig")).get("assets", []):
                prev_by_id[a["id"]] = a
    manifest = {"assets": [], "skipped": [], "reused": []}
    preview_items = []

    for item in cfg.get("items", []):
        aid = item["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", aid):
            raise SystemExit("Expected simple image id")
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
                    if ((entry.get("provider") and entry["provider"] != item.get("mode", "commons_search")) or
                            item.get("provider_id") and str(item["provider_id"]) != entry.get("provider_id")):
                        raise SystemExit(f"{aid}: different provider or pinned ID. Select a fresh asset ID.")
                    if entry.get("file") != os.path.basename(existing_file) or entry.get("sha256") != fingerprint(Path(existing_file)):
                        raise SystemExit(f"{aid}: stale or unbound metadata. Check source and run media_review.py before reuse.")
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
            for pick in cands:
                try:
                    blob = _http_get(pick["url"], timeout=25)
                    with Image.open(io.BytesIO(blob)) as im:
                        ext = {"JPEG":".jpg", "PNG":".png", "WEBP":".webp"}.get(im.format)
                        iw, ih = im.size
                        if not ext or not fits(item, iw, ih):
                            continue
                        im.load()
                    break
                except (ValueError, OSError, Image.DecompressionBombError):
                    continue
            else:
                raise ValueError("No usable image matched the requested dimensions and format")
            dst = os.path.join(args.out_dir, f"{aid}{ext}")
            sz = Path(dst).write_bytes(blob)
            entry = {
                "id": aid, "provider": pick["provider"], "provider_id": pick["provider_id"],
                "file": os.path.basename(dst),
                "w": iw, "h": ih, "kb": round(sz / 1024, 1),
                "title": pick["title"], "download_url": pick["url"], "sha256": fingerprint(Path(dst)),
                "artist": pick["artist"],
                "license": pick["license"],
                "license_url": pick["license_url"],
                "source_page": pick["source_page"],
            }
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
        Path(args.preview).parent.mkdir(parents=True, exist_ok=True)
        sheet.save(args.preview, quality=88)
        print(f"Preview saved: {args.preview} ({len(preview_items)} safe assets)")

    if manifest["skipped"]:
        raise SystemExit("Some requests need replacement or review. See manifest.skipped.")


if __name__ == "__main__":
    main()
