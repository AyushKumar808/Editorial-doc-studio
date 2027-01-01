"""Re-observe source records in a fresh directory before running authored scenes."""

import hashlib
import io
import ipaddress
import socket
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from PIL import Image, ImageChops, ImageStat

from .common import SCRIPTS, command, read, write, require
from .editorial import receipt, manifests, norm, INSTITUTIONAL_PD_HOSTS, is_institutional_pd
from fetch_licensed_assets import _http_get, fetch_candidates_for_item


def _strip_utm(url):
    u = urlsplit(url)
    kept = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(kept), u.fragment))


def recheck_photo(a, local_path=None, rec=None):
    if rec and rec.get("method") in ("loc", "archive_pd"):
        src_host = (urlsplit(a["source_page"]).hostname or "").lower()
        require(src_host in INSTITUTIONAL_PD_HOSTS and is_institutional_pd(a), f"{a['id']}: invalid institutional PD photo")
        raw = _http_get(a["download_url"])
        require(hashlib.sha256(raw).hexdigest() == a["sha256"], f"{a['id']}: institutional PD bytes differ")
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
            rec_v = receipt(p, key)
            require(rec_v.get("method") in ("pixabay_video", "pexels_video", "archive_pd", "commons_video", "nasa_pd"), f"{key}: unverified video method")
            require(float(rec_v.get("motion_delta") or 0) >= 1.2, f"{key}: video motion_delta below threshold")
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
        if receipt(p, key).get("method") == "pdf_proof":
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
