"""Re-observe source records in a fresh directory before running authored scenes."""

import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from PIL import Image, ImageChops, ImageStat

from .common import SCRIPTS, command, read, write, require
from .editorial import (
    DATA_API_HOSTS,
    INSTITUTIONAL_PD_HOSTS,
    host_matches,
    is_institutional_pd,
    manifests,
    norm,
    receipt,
    verify_data_api_quote,
)
from fetch_licensed_assets import _http_get, fetch_candidates_for_item


def _strip_utm(url):
    u = urlsplit(url)
    kept = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(kept), u.fragment))


def _compare_image_bytes(aid, local_path, raw, max_mean_delta=2.5, label="stock"):
    if hashlib.sha256(raw).hexdigest() == local_path_sha_or_none(local_path):
        return
    require(local_path is not None and local_path.is_file(), f"{aid}: {label} bytes differ")
    with Image.open(local_path) as loc, Image.open(io.BytesIO(raw)) as rem:
        require(loc.size == rem.size, f"{aid}: {label} image dimensions changed")
        delta = ImageChops.difference(loc.convert("RGB"), rem.convert("RGB"))
        require(
            max(ImageStat.Stat(delta).mean) < max_mean_delta,
            f"{aid}: downloaded image pixels differ from {label}",
        )


def local_path_sha_or_none(local_path):
    if local_path is None or not local_path.is_file():
        return None
    return hashlib.sha256(local_path.read_bytes()).hexdigest()


def _extract_stock_id(source_page, title, method):
    if method == "pixabay":
        m = re.search(r"-(\d+)/?$", urlsplit(source_page or "").path)
        if m:
            return m.group(1)
        m2 = re.search(r"Pixabay\s*#(\d+)", title or "", re.I)
        return m2.group(1) if m2 else ""
    if method == "pexels":
        m = re.search(r"-(\d+)/?$", urlsplit(source_page or "").path)
        if m:
            return m.group(1)
        m2 = re.search(r"Pexels\s*#(\d+)", title or "", re.I)
        return m2.group(1) if m2 else ""
    if method == "unsplash":
        path = urlsplit(source_page or "").path.rstrip("/")
        if "/photos/" in path:
            slug = path.rsplit("/", 1)[-1]
            # Unsplash slugs look like "description-XYZ123" or bare "XYZ123"
            return slug.rsplit("-", 1)[-1] if "-" in slug else slug
    return ""


def _recheck_stock_photo(a, local_path, rec):
    import jev_gate

    jev_gate.load_env()
    method = rec.get("method")
    aid = a["id"]
    src_host = (urlsplit(a["source_page"]).hostname or "").lower()
    dl_host = (urlsplit(a["download_url"]).hostname or "").lower()

    if method == "pixabay":
        require(host_matches(src_host, "pixabay.com") and host_matches(dl_host, "pixabay.com"), f"{aid}: invalid Pixabay host")
        key = os.environ.get("PIXABAY_API_KEY", "").strip()
        require(bool(key), f"{aid}: PIXABAY_API_KEY required to re-verify Pixabay photo")
        pid = _extract_stock_id(a["source_page"], a.get("title", ""), "pixabay")
        require(bool(pid), f"{aid}: cannot extract Pixabay photo id from source_page/title")
        api_url = "https://pixabay.com/api/?" + urllib.parse.urlencode({"key": key, "id": pid})
        data = json.loads(_http_get(api_url, timeout=20).decode("utf-8", errors="replace"))
        hits = data.get("hits") or []
        require(bool(hits), f"{aid}: Pixabay photo #{pid} no longer available")
        hit = hits[0]
        require(
            _strip_utm(str(hit.get("pageURL") or "")) == _strip_utm(a["source_page"]),
            f"{aid}: Pixabay source_page mismatch",
        )
        expected_user = str(hit.get("user") or "").strip().lower()
        if expected_user:
            require(expected_user in (a.get("artist") or "").lower(), f"{aid}: Pixabay artist mismatch")
        fresh_url = hit.get("fullHDURL") or hit.get("largeImageURL") or hit.get("webformatURL")
        if a["download_url"] in (hit.get("fullHDURL"), hit.get("largeImageURL"), hit.get("webformatURL")):
            fresh_url = a["download_url"]
        require(bool(fresh_url), f"{aid}: Pixabay missing fresh download URL")
        raw = _http_get(fresh_url, timeout=25)
        if hashlib.sha256(raw).hexdigest() != a["sha256"]:
            _compare_image_bytes(aid, local_path, raw, max_mean_delta=2.5, label="Pixabay")
        return

    if method == "pexels":
        require(host_matches(src_host, "pexels.com") and host_matches(dl_host, "pexels.com"), f"{aid}: invalid Pexels host")
        key = os.environ.get("PEXELS_API_KEY", "").strip()
        require(bool(key), f"{aid}: PEXELS_API_KEY required to re-verify Pexels photo")
        pid = _extract_stock_id(a["source_page"], a.get("title", ""), "pexels")
        require(bool(pid), f"{aid}: cannot extract Pexels photo id")
        req = urllib.request.Request(
            f"https://api.pexels.com/v1/photos/{urllib.parse.quote(pid)}",
            headers={"Authorization": key, "User-Agent": "EditorialDocStudio/4.0"},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            ph = json.loads(r.read().decode("utf-8", errors="replace"))
        require(_strip_utm(str(ph.get("url") or "")) == _strip_utm(a["source_page"]), f"{aid}: Pexels source_page mismatch")
        expected_user = str(ph.get("photographer") or "").strip().lower()
        if expected_user:
            require(expected_user in (a.get("artist") or "").lower(), f"{aid}: Pexels photographer mismatch")
        raw = _http_get(a["download_url"], timeout=25)
        if hashlib.sha256(raw).hexdigest() != a["sha256"]:
            _compare_image_bytes(aid, local_path, raw, max_mean_delta=2.5, label="Pexels")
        return

    if method == "unsplash":
        require(host_matches(src_host, "unsplash.com") and host_matches(dl_host, "unsplash.com"), f"{aid}: invalid Unsplash host")
        key = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
        require(bool(key), f"{aid}: UNSPLASH_ACCESS_KEY required to re-verify Unsplash photo")
        pid = _extract_stock_id(a["source_page"], a.get("title", ""), "unsplash")
        require(bool(pid), f"{aid}: cannot extract Unsplash photo id")
        req = urllib.request.Request(
            f"https://api.unsplash.com/photos/{urllib.parse.quote(pid)}",
            headers={"Authorization": f"Client-ID {key}", "User-Agent": "EditorialDocStudio/4.0"},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            it = json.loads(r.read().decode("utf-8", errors="replace"))
        html_link = str((it.get("links") or {}).get("html") or "")
        require(_strip_utm(html_link) == _strip_utm(a["source_page"]), f"{aid}: Unsplash source_page mismatch")
        expected_user = str((it.get("user") or {}).get("name") or "").strip().lower()
        if expected_user:
            require(expected_user in (a.get("artist") or "").lower(), f"{aid}: Unsplash artist mismatch")
        raw = _http_get(a["download_url"], timeout=25)
        if hashlib.sha256(raw).hexdigest() != a["sha256"]:
            _compare_image_bytes(aid, local_path, raw, max_mean_delta=2.5, label="Unsplash")
        return

    raise ValueError(f"{aid}: unsupported stock photo method '{method}'")


def recheck_data_api(rec, local_data_doc, linked_evidence, key):
    import fetch_data as fd

    dl_url = rec.get("download_url") or ""
    dl_host = (urlsplit(dl_url).hostname or "").lower()
    require(any(host_matches(dl_host, d) for d in DATA_API_HOSTS), f"{key}: unverified data_api host")
    local_series = local_data_doc.get("series") or {}
    require(bool(local_series), f"{key}: empty local data_api series")
    countries = sorted(local_series.keys())
    all_years = [int(pt[0]) for pts in local_series.values() for pt in pts if isinstance(pt, list) and len(pt) == 2]
    require(bool(all_years), f"{key}: no year points in local data_api series")
    start_y, end_y = min(all_years), max(all_years)
    src = rec.get("source")
    ind = rec.get("indicator")
    if src == "worldbank":
        fresh = fd.fetch_worldbank(ind, countries, start_y, end_y)
    elif src == "owid":
        fresh = fd.fetch_owid(ind, countries, start_y, end_y)
    elif src == "imf":
        fresh = fd.fetch_imf(ind, countries, start_y, end_y)
    else:
        raise ValueError(f"{key}: unsupported data_api source '{src}'")
    fresh_series = fresh.get("series") or {}
    for code, pts in local_series.items():
        require(code in fresh_series, f"{key}: country '{code}' missing in live {src} API")
        f_map = {int(y): float(v) for y, v in fresh_series[code]}
        for y, v in pts:
            yi, vf = int(y), float(v)
            require(yi in f_map, f"{key}: {code} {yi} missing in live {src} API")
            tol = max(1e-3, abs(vf) * 1e-4)
            require(abs(f_map[yi] - vf) <= tol, f"{key}: {code} {yi} value drifted (local={vf}, live={f_map[yi]})")
    for r in linked_evidence:
        require(verify_data_api_quote(rec, fresh, r["quote"]), f"{r['id']}: quote no longer matches live {src} API")


def recheck_photo(a, local_path=None, rec=None):
    if rec and rec.get("method") in ("loc", "archive_pd"):
        src_host = (urlsplit(a["source_page"]).hostname or "").lower()
        require(
            any(host_matches(src_host, d) for d in INSTITUTIONAL_PD_HOSTS) and is_institutional_pd(a),
            f"{a['id']}: invalid institutional PD photo",
        )
        raw = _http_get(a["download_url"])
        require(hashlib.sha256(raw).hexdigest() == a["sha256"], f"{a['id']}: institutional PD bytes differ")
        return
    if rec and rec.get("method") in ("pixabay", "pexels", "unsplash"):
        _recheck_stock_photo(a, local_path, rec)
        return
    choices = fetch_candidates_for_item(dict(mode="commons_title", query=a["title"], min_width=1))
    matches = [
        r
        for r in choices
        if all(r[k] == a[k] for k in ("title", "artist", "license", "license_url", "source_page"))
        and _strip_utm(r["url"]) == _strip_utm(a["download_url"])
    ]
    require(matches, f"{a['id']}: Commons metadata changed or unavailable")
    raw = _http_get(matches[0]["url"])
    if hashlib.sha256(raw).hexdigest() == a["sha256"]:
        return
    # Dynamic thumb.wikimedia.org POPs can re-encode identical JPEG frames with slightly different headers.
    # For static upload.wikimedia.org URLs (or missing local file), keep strict raw SHA-256 enforcement.
    if (
        urlsplit(a["download_url"]).hostname == "thumb.wikimedia.org"
        and local_path is not None
        and local_path.is_file()
    ):
        with Image.open(local_path) as loc, Image.open(io.BytesIO(raw)) as rem:
            require(loc.size == rem.size, f"{a['id']}: Commons thumbnail dimensions changed")
            delta = ImageChops.difference(loc.convert("RGB"), rem.convert("RGB"))
            require(
                max(ImageStat.Stat(delta).mean) < 1.5,
                f"{a['id']}: downloaded image pixels differ from Commons",
            )
        return
    raise ValueError(f"{a['id']}: downloaded bytes differ from Commons")


def compare_capture(first, second, quotes_verified=False, key="", metrics=None):
    with Image.open(first) as a, Image.open(second) as b:
        require(a.size == b.size, "Screenshot viewport changed")
        delta = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
        mean_diff = max(ImageStat.Stat(delta).mean)
        if mean_diff < 6:
            return
        # Allow minor live layout/banner drift (6..18) ONLY when ALL linked fact quotes remain verbatim present.
        if mean_diff < 18 and quotes_verified:
            if metrics is not None:
                metrics.setdefault("capture_drift_warnings", []).append(
                    {"source": key or first.name, "mean_delta": round(mean_diff, 2)}
                )
            return
        require(False, f"{first.name}: screenshot differs from fresh capture (mean_delta={mean_diff:.2f})")


def live(p, out, report, metrics):
    used = report["gates"]["assets"]["metrics"]["media"]
    evidence = report["gates"]["research"]["metrics"]["evidence"]
    sources = {r["source_id"] for r in evidence}
    records = manifests(p)
    photos = 0
    for key in used:
        a = records[key]
        if a["kind"] == "photo":
            recheck_photo(a, local_path=p / "assets" / a["file"], rec=receipt(p, key))
            photos += 1
        elif a["kind"] == "video":
            from fetch_licensed_video import extract_keyframes, measure_motion_delta

            rec_v = receipt(p, key)
            require(
                rec_v.get("method") in ("pixabay_video", "pexels_video", "archive_pd", "commons_video", "nasa_pd"),
                f"{key}: unverified video method",
            )
            # Re-measure actual MP4 pixels on disk (do NOT trust local receipt.motion_delta blindly!)
            vid_path = p / "assets" / a["file"]
            with tempfile.TemporaryDirectory() as td:
                kfs = extract_keyframes(vid_path, Path(td))
                measured_delta = measure_motion_delta(kfs)
            require(measured_delta >= 1.2, f"{key}: measured video motion_delta {measured_delta} < 1.2 (static/fake video)")
            metrics.setdefault("verified_video_motion", {})[key] = measured_delta
        elif a["kind"] == "screenshot":
            require(key in sources, f"{key}: on-screen proof needs a fact linked by source_id")
            sources.add(key)
    groups = {}
    for key in sorted(sources):
        rec = receipt(p, key)
        u = urlsplit(rec["source_page"])
        require(
            u.port in (None, 443)
            and not u.password
            and all(
                ipaddress.ip_address(addr[4][0]).is_global
                for addr in socket.getaddrinfo(u.hostname, 443)
            ),
            f"{key}: source must be a public HTTPS page",
        )
        if rec.get("method") == "data_api":
            linked = [r for r in evidence if r["source_id"] == key]
            recheck_data_api(rec, read(p / "assets" / rec["file"]), linked, key)
            metrics.setdefault("verified_data_apis", []).append(key)
            continue
        if rec.get("method") == "pdf_proof":
            from capture_pdf_proof import download_pdf, render_pdf_page
            pdf_bytes = download_pdf(rec["source_page"])
            fresh_rec = render_pdf_page(
                pdf_bytes=pdf_bytes,
                pdf_path=None,
                source_url=rec["source_page"],
                asset_id=key,
                out_dir=out / "recapture",
                page_num_1idx=int(rec.get("page") or 1),
                title=rec.get("title", ""),
                artist=rec.get("artist", "Official Public Record"),
                license_name=rec.get("license", "Public domain"),
                license_url=rec.get("license_url", ""),
            )
            linked = [r for r in evidence if r["source_id"] == key]
            for r in linked:
                require(
                    norm(r["quote"]) in norm(fresh_rec["text"]),
                    f"{r['id']}: quote missing from live PDF page",
                )
            if key in used:
                compare_capture(
                    p / "assets" / f"{key}.png",
                    out / "recapture" / f"{key}.png",
                    quotes_verified=bool(linked),
                    key=key,
                    metrics=metrics,
                )
            continue
        vp = rec.get("viewport", {})
        group = (vp.get("width", 1280), vp.get("height", 800), vp.get("scale", 1.5))
        opts = rec.get("options", {})
        groups.setdefault(group, []).append(
            dict(
                id=key,
                url=rec["source_page"],
                scroll_y=opts.get("scroll_y", 0),
                wait_ms=opts.get("wait_ms", 1200),
                clean_wikipedia=opts.get("clean_wikipedia", True),
            )
        )
    for i, ((w, h, dpr), pages) in enumerate(groups.items()):
        cfg = out / f"capture-{i}.json"
        write(cfg, dict(viewport=dict(width=w, height=h, scale=dpr), pages=pages))
        command(
            "node",
            SCRIPTS / "capture_screenshots.mjs",
            "--config",
            cfg,
            "--out-dir",
            out / "recapture",
            "--no-targets",
            log=out / f"capture-{i}.log",
        )
    for key in sorted(sources):
        if receipt(p, key).get("method") in ("pdf_proof", "data_api"):
            continue
        fresh = read(out / "recapture" / f"{key}.receipt.json")
        require(fresh["final_url"] == receipt(p, key)["final_url"], f"{key}: destination changed")
        linked = [r for r in evidence if r["source_id"] == key]
        for r in linked:
            require(
                norm(r["quote"]) in norm(fresh["text"]), f"{r['id']}: quote missing from live page"
            )
        if key in used:
            compare_capture(
                p / "assets" / f"{key}.png",
                out / "recapture" / f"{key}.png",
                quotes_verified=bool(linked),
                key=key,
                metrics=metrics,
            )
    metrics.update(pages=len(sources), photos=photos)


def collect(p):
    """Acquire from existing project or per-chapter configs without overwriting authored manifests."""
    import sys
    from .common import safe_id

    for c in read(p / "storyboard_spine.json")["chapters"]:
        cid = safe_id(c["chapter"])
        folder = p / "work" / cid
        cfg = folder / f"asset_requests_{cid}.json"
        pages = folder / f"screenshots_{cid}.json"
        if cid == "ch00":
            if not cfg.exists():
                cfg = p / "asset_requests.json"
            if not pages.exists():
                pages = p / "screenshots.json"
        mf = folder / f"manifest_{cid}.json"
        photos = read(cfg)["items"] if cfg.exists() else []
        requests = read(pages)["pages"] if pages.exists() else []
        if not photos and not requests:
            continue
        current = read(mf) if mf.exists() else {"assets": []}
        assets = {a["id"]: a for a in current["assets"]}
        if (
            cid == "ch00"
            and not mf.exists()
            and (p / "assets_manifest.json").exists()
            and not any((p / "work").glob("*/manifest_*.json"))
        ):
            assets.update({a["id"]: a for a in read(p / "assets_manifest.json")["assets"]})
        ids = [safe_id(x["id"]) for x in photos + requests]
        require(len(ids) == len(set(ids)), f"{cid}: duplicate requested id")
        if photos:
            result = folder / "downloads.json"
            print(
                command(
                    sys.executable,
                    SCRIPTS / "fetch_licensed_assets.py",
                    "--config",
                    cfg,
                    "--out-dir",
                    p / "assets",
                    "--manifest",
                    result,
                    "--existing-manifest",
                    mf,
                    "--preview",
                    folder / "assets_preview.jpg",
                )
            )
            downloaded = read(result)
            require(not downloaded.get("skipped"), f"{cid}: failed downloads. Inspect {result}")
            assets.update({a["id"]: a for a in downloaded["assets"]})
        if requests:
            print(
                command(
                    "node",
                    SCRIPTS / "capture_screenshots.mjs",
                    "--config",
                    pages,
                    "--out-dir",
                    p / "assets",
                )
            )
            for pg in requests:
                if pg.get("license"):
                    assets[pg["id"]] = read(p / "assets" / (pg["id"] + ".asset.json"))
        write(mf, dict(assets=list(assets.values())))
        print("Updated", mf)
