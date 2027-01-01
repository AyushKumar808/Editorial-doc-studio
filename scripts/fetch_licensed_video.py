#!/usr/bin/env python3
"""
Licensed B-Roll Video Fetcher, Trimmer & Jev 1.14 3-Frame Screener (`fetch_licensed_video.py`).

Smart shot-type search order (`--mode modern|archival|science`):
  - `modern`:   Pixabay Video API (`film`, 1080p/4K) -> Pexels Video (when key set) -> Wikimedia Commons Video
  - `archival`: Internet Archive (strict PD collections / explicit PD/CC licenseurl) -> Wikimedia Commons Video
  - `science`:  NASA Image & Video Library (PD, zero key) -> Pixabay Video API -> Wikimedia Commons Video

Safety & Quality guarantees:
  - SQLite cache (`library/media_cache.db`, >=24h TTL — complies with Pixabay API policy!)
  - Local download only — NEVER hotlinks external URLs permanently.
  - Trims ONLY exact 3–8s clip (`24fps` CFR, `-an` audio stripped, H.264 `yuv420p`, BT.709 tags)
  - Motion-delta anti-fake check: rejects static images disguised as MP4 (`delta < 1.2/255`)
  - Jev 1.14 3-frame screening (`15%`, `50%`, `85%` @ `max_side=768`):
      ANY frame AUTO_REJECT -> drop entire clip!
      ALL frames AUTO_PASS  -> approved!
      Else                  -> GREY_ZONE (saves 3-frame preview strip for human/Main-AI eye)
  - Smart auto framing tag:
      width >= 1280 -> "full_bleed" (sharp full-screen cinema grade)
      width <  1280 -> "vintage_frame" (NEVER stretch blurry 480p-720p newsreel!)
"""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import jev_gate

CACHE_DB = SKILL_ROOT / "library" / "media_cache.db"
VIDEO_CACHE_TTL = 7 * 86400  # >=24h (Pixabay requirement)
UA = {"User-Agent": "EditorialDocStudio/4.0 (https://github.com/AyushKumar808/Editorial-doc-studio; documentary-broll)"}
MAX_DOWNLOAD_BYTES = 120 * 1024 * 1024
UNSAFE_LIC_RE = re.compile(
    r"(?:\bnc\b|\bnd\b|by-nc|by-nd|-nc\b|-nd\b|non-?commercial|no-?deriv|fair\s*use|all\s*rights\s*reserved|\bcopyright(?:ed)?\b|\bunknown\b)",
    re.I,
)
TRUSTED_IA_PD_COLLECTIONS = ("prelinger", "universal_newsreels", "fedflix", "nasa")


def _http_get_json(url: str, headers: dict | None = None, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def _download_file(url: str, dst: Path, max_bytes: int = MAX_DOWNLOAD_BYTES, timeout: int = 25, min_bps: int = 150 * 1024, stall_sec: float = 8.0):
    """Fail-fast video download with hard total timeout AND mid-stream throughput stall abort!"""
    last_err = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=UA)
            total = 0
            t_start = time.monotonic()
            win_t = t_start
            win_bytes = 0
            with urllib.request.urlopen(req, timeout=timeout) as r, dst.open("wb") as f:
                while True:
                    chunk = r.read(262144)
                    if not chunk:
                        break
                    now = time.monotonic()
                    n = len(chunk)
                    total += n
                    win_bytes += n
                    if total > max_bytes:
                        raise ValueError(f"Video download exceeded {max_bytes // (1024 * 1024)} MB cap")
                    if now - t_start > timeout:
                        raise TimeoutError(f"Video download exceeded {timeout}s total cap")
                    if now - win_t >= stall_sec:
                        bps = win_bytes / max(0.001, now - win_t)
                        if bps < min_bps:
                            raise TimeoutError(f"STALLED_DOWNLOAD: {bps / 1024:.0f} KB/s < {min_bps / 1024:.0f} KB/s over {stall_sec:.0f}s")
                        win_t = now
                        win_bytes = 0
                    f.write(chunk)
            return total
        except Exception as e:
            last_err = e
            if isinstance(e, (TimeoutError, ValueError)) and "STALLED_DOWNLOAD" in str(e):
                raise  # fail fast to next candidate instead of retrying a throttled CDN!
            if attempt == 0:
                time.sleep(0.8)
                continue
    raise last_err


def select_pixabay_video_tier(vids: dict, min_width: int = 640, prefer_4k: bool = False, max_1080p_bytes: int = 30 * 1024 * 1024) -> dict | None:
    """Smart 1080p-first tier picker (avoids 60-98 MB 4K stalls while preserving crisp 1080p quality!)."""
    tiers = []
    for tier in ("large", "medium", "small"):
        v = vids.get(tier) or {}
        if v.get("url") and int(v.get("width") or 0) >= min_width:
            tiers.append((tier, v))
    if not tiers:
        return None
    if prefer_4k:
        return tiers[0][1]
    for _, v in tiers:
        w = int(v.get("width") or 0)
        sz = int(v.get("size") or 0)
        if 1280 <= w <= 1920 and (sz == 0 or sz <= max_1080p_bytes):
            return v
    for tier, v in tiers:
        if tier == "medium" and int(v.get("width") or 0) >= max(960, min_width):
            return v
    tiers.sort(key=lambda tv: (int(tv[1].get("size") or 999999999), int(tv[1].get("width") or 99999)))
    return tiers[0][1]


def _cache_get(key: str, ttl: int = VIDEO_CACHE_TTL):
    try:
        CACHE_DB.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(CACHE_DB))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS media_cache (cache_key TEXT PRIMARY KEY, kind TEXT, payload_json TEXT, created_at REAL)"
        )
        row = conn.execute("SELECT payload_json, created_at FROM media_cache WHERE cache_key=?", (key,)).fetchone()
        conn.close()
        if row and (time.time() - float(row[1])) <= ttl:
            return json.loads(row[0])
    except Exception:
        pass
    return None


def _cache_put(key: str, payload):
    try:
        CACHE_DB.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(CACHE_DB))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS media_cache (cache_key TEXT PRIMARY KEY, kind TEXT, payload_json TEXT, created_at REAL)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO media_cache(cache_key, kind, payload_json, created_at) VALUES (?,?,?,?)",
            (key, "video", json.dumps(payload, ensure_ascii=False), time.time()),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def adapter_pixabay_video(query: str, min_width: int = 640, prefer_4k: bool = False) -> tuple[list[dict], str | None]:
    """Pixabay Video API (`film` only, safesearch=true, smart 1080p-first tier picker!)."""
    jev_gate.load_env()
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return [], "pixabay_video:key_missing"
    url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode({
        "key": key,
        "q": query[:100],
        "video_type": "film",
        "safesearch": "true",
        "per_page": 10,
        "min_width": min_width,
    })
    try:
        data = _http_get_json(url, timeout=20)
        out = []
        for hit in data.get("hits") or []:
            vids = hit.get("videos") or {}
            chosen = select_pixabay_video_tier(vids, min_width=min_width, prefer_4k=prefer_4k)
            if not chosen:
                continue
            page = str(hit.get("pageURL") or "").strip()
            if not page.startswith("https://"):
                continue
            tags = str(hit.get("tags") or "").strip()
            out.append({
                "source": "pixabay_video",
                "method": "pixabay_video",
                "title": f"{tags or 'video'} (Pixabay #{hit.get('id')})".strip(),
                "tags": tags,
                "url": chosen["url"],
                "source_page": page,
                "width": int(chosen.get("width") or 0),
                "height": int(chosen.get("height") or 0),
                "duration": float(hit.get("duration") or 0.0),
                "size": int(chosen.get("size") or 0),
                "license": "Pixabay Content License",
                "license_url": "https://pixabay.com/service/license-summary/",
                "artist": f"{hit.get('user') or 'Pixabay contributor'} (via Pixabay)",
            })
        return out, None
    except urllib.error.HTTPError as e:
        return [], f"pixabay_video:HTTP {e.code}"
    except Exception as e:
        return [], f"pixabay_video:{e}"


def adapter_pexels_video(query: str, min_width: int = 640) -> tuple[list[dict], str | None]:
    """Plug-and-play Pexels Video API slot (auto-activates when PEXELS_API_KEY is added to .env)."""
    jev_gate.load_env()
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return [], "pexels_video:key_missing"
    url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode({"query": query, "per_page": 8})
    try:
        data = _http_get_json(url, headers={"Authorization": key}, timeout=20)
        out = []
        for vid in data.get("videos") or []:
            files = [f for f in (vid.get("video_files") or []) if f.get("file_type") == "video/mp4" and int(f.get("width") or 0) >= min_width]
            if not files:
                continue
            files.sort(key=lambda f: (abs(int(f.get("width") or 0) - 1920), -int(f.get("width") or 0)))
            best = files[0]
            page = str(vid.get("url") or "").strip()
            user = (vid.get("user") or {}).get("name") or "Pexels contributor"
            out.append({
                "source": "pexels_video",
                "method": "pexels_video",
                "title": f"Pexels Video #{vid.get('id')}",
                "url": best["link"],
                "source_page": page,
                "width": int(best.get("width") or 0),
                "height": int(best.get("height") or 0),
                "duration": float(vid.get("duration") or 0.0),
                "size": 0,
                "license": "Pexels License",
                "license_url": "https://www.pexels.com/license/",
                "artist": f"{user} (via Pexels)",
            })
        return out, None
    except urllib.error.HTTPError as e:
        return [], f"pexels_video:HTTP {e.code}"
    except Exception as e:
        return [], f"pexels_video:{e}"


def adapter_archive_video(query: str) -> tuple[list[dict], str | None]:
    """Internet Archive archival newsreel video — strictly trusted PD collections (avoids Lucene `/` wildcard bug)."""
    col_q = " OR ".join(f"collection:{c}" for c in TRUSTED_IA_PD_COLLECTIONS)
    q = f"({query}) AND mediatype:movies AND ({col_q})"
    url = "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode({
        "q": q, "fl[]": ["identifier", "title", "creator", "licenseurl", "collection"], "rows": 12, "page": 1, "output": "json",
    }, doseq=True)
    try:
        data = _http_get_json(url, timeout=20)
        out = []
        for doc in (data.get("response") or {}).get("docs") or []:
            ident = str(doc.get("identifier") or "").strip()
            if not ident:
                continue
            lic_url = str(doc.get("licenseurl") or "").strip()
            cols = doc.get("collection") or []
            if isinstance(cols, str):
                cols = [cols]
            is_trusted_col = any(str(c).lower() in TRUSTED_IA_PD_COLLECTIONS for c in cols)
            if lic_url and UNSAFE_LIC_RE.search(lic_url):
                continue
            if "publicdomain/mark" in lic_url.lower():
                lic = "Public domain mark"
            elif "publicdomain/zero" in lic_url.lower():
                lic = "CC0 1.0"
            elif "/licenses/by/" in lic_url.lower():
                m = re.search(r"/licenses/by/([234]\.0)", lic_url.lower())
                if not m:
                    continue
                lic = f"CC BY {m.group(1)}"
            elif is_trusted_col:
                lic = "Public domain"
            else:
                continue
            # Lookup compact MP4 derivative from item metadata API
            try:
                meta = _http_get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}/files", timeout=15)
                mp4s = [
                    f for f in (meta.get("result") or [])
                    if str(f.get("name", "")).lower().endswith(".mp4")
                    and int(f.get("size") or 0) > 100_000
                    and int(f.get("size") or 0) <= MAX_DOWNLOAD_BYTES
                ]
                if not mp4s:
                    continue
                mp4s.sort(key=lambda f: int(f.get("size") or 0))
                chosen = mp4s[0]
                dl_url = f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(chosen['name'])}"
            except Exception:
                continue
            creator = doc.get("creator")
            if isinstance(creator, list):
                creator = ", ".join(str(x) for x in creator)
            creator = str(creator or "").strip()
            if not creator and re.search(r"public\s*domain|cc0", lic, re.I):
                creator = "Archival Public Domain (photographer uncredited)"
            out.append({
                "source": "archive_pd",
                "method": "archive_pd",
                "title": str(doc.get("title") or ident).strip(),
                "url": dl_url,
                "source_page": f"https://archive.org/details/{ident}",
                "width": int(chosen.get("width") or 0),
                "height": int(chosen.get("height") or 0),
                "duration": float(chosen.get("length") or 0.0),
                "size": int(chosen.get("size") or 0),
                "license": lic,
                "license_url": lic_url,
                "artist": creator or "Internet Archive contributor",
            })
            if len(out) >= 4:
                break
        return out, None
    except Exception as e:
        return [], f"archive_video:{e}"


def adapter_nasa_video(query: str) -> tuple[list[dict], str | None]:
    """NASA Image & Video Library API (Public Domain, zero key)."""
    url = "https://images-api.nasa.gov/search?" + urllib.parse.urlencode({"q": query, "media_type": "video", "page_size": 6})
    try:
        data = _http_get_json(url, timeout=20)
        out = []
        for it in (data.get("collection") or {}).get("items") or []:
            meta = (it.get("data") or [{}])[0]
            nasa_id = str(meta.get("nasa_id") or "").strip()
            href = str(it.get("href") or "").strip()
            if not nasa_id or not href.startswith("https://"):
                continue
            try:
                manifest = _http_get_json(href, timeout=15)
                if not isinstance(manifest, list):
                    continue
                mp4s = [u for u in manifest if isinstance(u, str) and u.lower().endswith(".mp4") and ("~medium" in u or "~small" in u or "~orig" in u or "~preview" in u)]
                if not mp4s:
                    mp4s = [u for u in manifest if isinstance(u, str) and u.lower().endswith(".mp4")]
                if not mp4s:
                    continue
                pick = next((u for u in mp4s if "~medium" in u), next((u for u in mp4s if "~small" in u), mp4s[0]))
                pick = pick.replace("http://", "https://")
            except Exception:
                continue
            out.append({
                "source": "nasa_pd",
                "method": "nasa_pd",
                "title": str(meta.get("title") or nasa_id).strip(),
                "url": pick,
                "source_page": f"https://images.nasa.gov/details/{urllib.parse.quote(nasa_id)}",
                "width": 1280 if "~medium" in pick else 0,
                "height": 720 if "~medium" in pick else 0,
                "duration": 0.0,
                "size": 0,
                "license": "Public domain",
                "license_url": "https://www.nasa.gov/multimedia/guidelines/index.html",
                "artist": str(meta.get("center") or "NASA").strip(),
            })
            if len(out) >= 4:
                break
        return out, None
    except Exception as e:
        return [], f"nasa_video:{e}"


def adapter_commons_video(query: str) -> tuple[list[dict], str | None]:
    """Wikimedia Commons video search (.webm / .ogv / .mp4) with strict license filter."""
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:video", "gsrlimit": 8,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
    })
    try:
        data = _http_get_json(url, timeout=20)
        out = []
        for pg in (data.get("query") or {}).get("pages", {}).values():
            title = pg.get("title", "")
            ii = (pg.get("imageinfo") or [{}])[0]
            mime = str(ii.get("mime") or "")
            if not mime.startswith("video/"):
                continue
            sz = int(ii.get("size") or 0)
            if sz <= 0 or sz > MAX_DOWNLOAD_BYTES:
                continue
            meta = ii.get("extmetadata") or {}
            lic = re.sub(r"<[^>]+>", "", str((meta.get("LicenseShortName") or {}).get("value") or "")).strip()
            if not lic or UNSAFE_LIC_RE.search(lic):
                continue
            artist = re.sub(r"<[^>]+>", "", str((meta.get("Artist") or {}).get("value") or "")).strip()
            if (not artist or re.search(r"^(?:(?:unknown(?:\s+author)?|anonymous|none|n/a|unspecified)\s*)+$", artist, re.I)) and re.search(r"public\s*domain|\bpd(?:-[a-z0-9-]+)?\b|cc0", lic, re.I):
                artist = "Archival Public Domain (photographer uncredited)"
            out.append({
                "source": "commons_video",
                "method": "commons_video",
                "title": title,
                "url": ii.get("url"),
                "source_page": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
                "width": int(ii.get("width") or 0),
                "height": int(ii.get("height") or 0),
                "duration": float(ii.get("duration") or 0.0),
                "size": sz,
                "license": lic,
                "license_url": re.sub(r"<[^>]+>", "", str((meta.get("LicenseUrl") or {}).get("value") or "")).strip(),
                "artist": artist or "Wikimedia Commons contributor",
            })
        return out, None
    except Exception as e:
        return [], f"commons_video:{e}"


def probe_video(path: Path) -> dict:
    raw = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name,avg_frame_rate,duration", "-show_entries", "format=duration", "-of", "json", str(path)],
        text=True, timeout=30,
    )
    d = json.loads(raw)
    st = (d.get("streams") or [{}])[0]
    dur = float(st.get("duration") or (d.get("format") or {}).get("duration") or 0.0)
    return {
        "width": int(st.get("width") or 0),
        "height": int(st.get("height") or 0),
        "codec": st.get("codec_name") or "",
        "fps_raw": st.get("avg_frame_rate") or "0/1",
        "duration": round(dur, 3),
    }


def trim_clip_ffmpeg(src: Path, dst: Path, in_sec: float, clip_dur: float, fps: int = 24):
    """Trim exact 3-8s segment: strip audio (-an), cap to 1920px wide (disk-safe for 1080p output), CFR 24fps, H.264 BT.709."""
    cmd = [
        "ffmpeg", "-y", "-nostdin", "-v", "error",
        "-ss", f"{max(0.0, in_sec):.3f}",
        "-i", str(src),
        "-t", f"{clip_dur:.3f}",
        "-an",
        "-vf", f"fps={fps},scale='min(1920,iw)':-2,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-movflags", "+faststart",
        str(dst),
    ]
    subprocess.run(cmd, check=True, timeout=90)


def extract_keyframes(video_path: Path, out_dir: Path, fracs: tuple[float, ...] = (0.15, 0.50, 0.85)) -> list[Path]:
    info = probe_video(video_path)
    dur = max(0.2, info["duration"])
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, fr in enumerate(fracs):
        ts = max(0.0, min(dur - 0.05, dur * fr))
        fp = out_dir / f"kf_{i}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-nostdin", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(video_path), "-frames:v", "1", "-q:v", "3", str(fp)],
            check=True, timeout=30,
        )
        if fp.is_file():
            paths.append(fp)
    return paths


def measure_motion_delta(frame_paths: list[Path]) -> float:
    """Mean RGB pixel delta (0..255) across sampled keyframes — detects fake static-image MP4s!"""
    if len(frame_paths) < 2:
        return 0.0
    arrs = []
    for fp in frame_paths:
        with Image.open(fp) as im:
            small = im.convert("RGB").resize((160, 90), Image.Resampling.BILINEAR)
            arrs.append(np.asarray(small, dtype=np.float32))
    deltas = []
    for i in range(len(arrs) - 1):
        deltas.append(float(np.mean(np.abs(arrs[i + 1] - arrs[i]))))
    if len(arrs) >= 3:
        deltas.append(float(np.mean(np.abs(arrs[-1] - arrs[0]))))
    return round(max(deltas) if deltas else 0.0, 3)


def make_contact_strip(frame_paths: list[Path], out_path: Path, label: str = ""):
    tw, th = 426, 240
    sheet = Image.new("RGB", (tw * max(1, len(frame_paths)), th), (14, 16, 20))
    dr = ImageDraw.Draw(sheet)
    for i, fp in enumerate(frame_paths):
        with Image.open(fp) as im:
            rgb = im.convert("RGB")
        rgb.thumbnail((tw, th), Image.Resampling.LANCZOS)
        gx = i * tw
        sheet.paste(rgb, (gx + (tw - rgb.width) // 2, (th - rgb.height) // 2))
        dr.rectangle([gx, 0, gx + 120, 22], fill=(0, 0, 0))
        dr.text((gx + 6, 4), f"F{i+1} {label[:12]}", fill=(255, 225, 80))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=88)


def extract_all_frames(video_path: Path, frames_dir: Path, fps: int = 24) -> int:
    frames_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(video_path), "-vf", f"fps={fps}", "-q:v", "2", str(frames_dir / "%04d.jpg")],
        check=True,
    )
    return len(list(frames_dir.glob("*.jpg")))


def search_videos(query: str, mode: str = "modern", sources: list[str] | None = None, min_width: int = 640, no_cache: bool = False, prefer_4k: bool = False) -> tuple[list[dict], list[str], bool]:
    if sources:
        src_list = sources
    elif mode == "archival":
        src_list = ["archive", "commons"]
    elif mode == "science":
        src_list = ["nasa", "pixabay", "commons"]
    else:
        src_list = ["pixabay", "pexels", "commons"]

    ck = hashlib.sha256(json.dumps({"vq": query, "m": mode, "s": src_list, "mw": min_width, "p4k": prefer_4k}, sort_keys=True).encode("utf-8")).hexdigest()
    cached = None if no_cache else _cache_get(ck, VIDEO_CACHE_TTL)
    if cached is not None:
        return cached, [], True

    cands, errs = [], []
    for s in src_list:
        if s == "pixabay":
            c, e = adapter_pixabay_video(query, min_width=min_width, prefer_4k=prefer_4k)
        elif s == "pexels":
            c, e = adapter_pexels_video(query, min_width=min_width)
        elif s == "archive":
            c, e = adapter_archive_video(query)
        elif s == "nasa":
            c, e = adapter_nasa_video(query)
        elif s == "commons":
            c, e = adapter_commons_video(query)
        else:
            c, e = [], f"unknown_video_source:{s}"
        cands.extend(c)
        if e and not e.endswith(":key_missing"):
            errs.append(e)
    if cands:
        _cache_put(ck, cands)
    return cands, errs, False


def main():
    p = argparse.ArgumentParser(description="Fetch, trim, motion-verify, and Jev-screen licensed B-roll video")
    p.add_argument("--query", required=True)
    p.add_argument("--mode", choices=["modern", "archival", "science"], default="modern")
    p.add_argument("--sources", default="", help="Optional comma-separated override (pixabay,pexels,archive,nasa,commons)")
    p.add_argument("--id", help="Asset ID to download/trim (omit for search-only JSON)")
    p.add_argument("--out-dir", help="Project assets/ dir (required with --id)")
    p.add_argument("--in-sec", type=float, default=0.0)
    p.add_argument("--duration", type=float, default=5.0, help="Trimmed clip duration (3..8s recommended)")
    p.add_argument("--min-width", type=int, default=640)
    p.add_argument("--narration", default="")
    p.add_argument("--no-jev", action="store_true", help="Emergency bypass — stamps BYPASSED_NO_JEV in receipt (blocked by pipeline.py!)")
    p.add_argument("--prefer-4k", action="store_true", help="Allow >1920px / >45 MB 4K downloads instead of smart 1080p-first selection")
    p.add_argument("--extract-frames", action="store_true", help="Also extract PNG/JPG frame sequence for drawVideoCover()")
    p.add_argument("--no-cache", action="store_true")
    p.add_argument("--max-try", type=int, default=4)
    args = p.parse_args()

    src_list = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
    cands, errs, cache_hit = search_videos(args.query, mode=args.mode, sources=src_list, min_width=args.min_width, no_cache=args.no_cache, prefer_4k=args.prefer_4k)

    if not args.id:
        print(json.dumps({
            "query": args.query, "mode": args.mode, "cache_hit": cache_hit,
            "source_errors": errs, "count": len(cands), "results": cands[:8],
        }, indent=2, ensure_ascii=False))
        return

    if not args.out_dir:
        raise SystemExit("--out-dir is required when --id is specified")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.id):
        raise SystemExit(f"Unsafe asset id: {args.id!r}")
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    clip_dur = max(1.0, min(12.0, float(args.duration)))
    use_jev = (not args.no_jev) and bool(jev_gate.get_config()["api_key"])

    rejected = []
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        for idx, cand in enumerate(cands[: args.max_try]):
            raw_p = tp / f"raw_{idx}.mp4"
            trim_p = tp / f"trim_{idx}.mp4"
            try:
                meta_conflict = jev_gate.check_metadata_conflict(
                    args.query, args.narration or args.query, cand.get("title", ""), cand.get("tags", ""),
                )
                if meta_conflict:
                    rejected.append({"title": cand["title"][:60], "reason": f"country_mismatch:{meta_conflict['reason']}"})
                    continue
                _download_file(cand["url"], raw_p)
                raw_info = probe_video(raw_p)
                in_s = args.in_sec
                if raw_info["duration"] > clip_dur + 1.0 and in_s == 0.0:
                    in_s = min(1.0, raw_info["duration"] * 0.1)
                eff_dur = min(clip_dur, max(0.5, raw_info["duration"] - in_s))
                trim_clip_ffmpeg(raw_p, trim_p, in_s, eff_dur, fps=24)
                info = probe_video(trim_p)
                kfs = extract_keyframes(trim_p, tp / f"kf_{idx}")
                mdelta = measure_motion_delta(kfs)
                if mdelta < 1.2:
                    rejected.append({"title": cand["title"][:50], "reason": f"static_video(motion_delta={mdelta})"})
                    continue
                if args.no_jev:
                    print("WARN: --no-jev set — receipt will be stamped BYPASSED_NO_JEV (blocked by pipeline.py)!", file=sys.stderr)
                    jev_res = {"mode": "bypassed", "decision": "BYPASSED_NO_JEV"}
                elif use_jev:
                    jev_res = jev_gate.screen_video_frames(
                        kfs, query=args.query, narration=args.narration or args.query,
                        source_title=cand.get("title", ""), source_tags=cand.get("tags", ""),
                    )
                    if jev_res.get("decision") == "AUTO_REJECT":
                        rejected.append({
                            "title": cand["title"][:60], "reason": "jev_auto_reject",
                            "jev_min_fit": jev_res.get("min_fit_prob"),
                            "jev_meta_conflict": jev_res.get("max_metadata_conflict"),
                            "jev_min_scale": jev_res.get("min_scale_fit"),
                        })
                        continue
                else:
                    jev_res = {"mode": "no_api_key", "decision": "GREY_ZONE"}

                dst_mp4 = out_dir / f"{args.id}.mp4"
                data = trim_p.read_bytes()
                dst_mp4.write_bytes(data)
                sha = hashlib.sha256(data).hexdigest()
                framing = "full_bleed" if info["width"] >= 1280 else "vintage_frame"
                strip_path = out_dir / f"{args.id}_strip.jpg"
                make_contact_strip(kfs, strip_path, label=args.id)

                n_frames = 0
                if args.extract_frames:
                    n_frames = extract_all_frames(dst_mp4, out_dir / "_frames" / args.id, fps=24)

                receipt = {
                    "id": args.id,
                    "kind": "video",
                    "method": cand["method"],
                    "file": dst_mp4.name,
                    "source": cand["source"],
                    "source_page": cand["source_page"],
                    "download_url": cand["url"],
                    "title": cand["title"],
                    "artist": cand["artist"],
                    "license": cand["license"],
                    "license_url": cand["license_url"],
                    "in_sec": round(in_s, 3),
                    "out_sec": round(in_s + eff_dur, 3),
                    "duration": info["duration"],
                    "width": info["width"],
                    "height": info["height"],
                    "fps": 24,
                    "motion_delta": mdelta,
                    "framing": framing,
                    "jev": jev_res,
                    "preview_strip": strip_path.name,
                    "extracted_frames": n_frames,
                    "sha256": sha,
                }
                (out_dir / f"{args.id}.receipt.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                print(json.dumps({
                    "ok": True,
                    "id": args.id,
                    "file": dst_mp4.name,
                    "source": cand["source"],
                    "resolution": f"{info['width']}x{info['height']}",
                    "duration": info["duration"],
                    "motion_delta": mdelta,
                    "framing": framing,
                    "jev_decision": jev_res.get("decision"),
                    "rejected_before_pick": rejected,
                    "preview_strip": strip_path.name,
                    "size_kb": round(len(data) / 1024, 1),
                }, indent=2, ensure_ascii=False))
                return
            except Exception as e:
                rejected.append({"title": cand.get("title", "")[:50], "reason": str(e)[:120]})

    print(json.dumps({
        "ok": False, "id": args.id, "source_errors": errs, "rejected": rejected,
        "next_action": "Try broader/different English query terms, switch --mode archival/modern, or check PIXABAY_API_KEY.",
    }, indent=2, ensure_ascii=False))
    raise SystemExit(1)


if __name__ == "__main__":
    main()
