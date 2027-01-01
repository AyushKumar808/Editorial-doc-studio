#!/usr/bin/env python3
"""
Commercial-Safe Online SFX / Ambient / Foley / Transition Fetcher (`fetch_openverse_sfx.py`).

Sources (zero scraping / zero anti-bot bypass):
  1. Openverse Audio API (default, ZERO API key needed) — queries Freesound & open CC libraries.
  2. Optional Freesound API v2 (`--freesound-key` or env `FREESOUND_API_KEY`) for MP3/OGG previews.

Strict YouTube Monetization License Gate:
  ALLOW: CC0, PDM (Public Domain Mark), CC BY (optional `--allow-sa` for CC BY-SA)
  BLOCK: NC (NonCommercial), ND (NoDerivatives), Sampling+, Unknown, All Rights Reserved

Auto-saves into `library/sfx/<id>.<ext>`, registers in `library/catalog.json` + `CATALOG.md`
via `library_db.py`, and rebuilds `vendor/real-sfx/library_index.json`.

Note: Pixabay Music & Mixkit have no public official audio API — drop manually downloaded
tracks directly into `library/bgm/` or `library/sfx/` and register with `library_db.py add`.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
LIB_DB = os.path.join(SKILL_ROOT, "scripts", "library_db.py")
REAL_SFX_INDEX = os.path.join(SKILL_ROOT, "vendor", "real-sfx", "scripts", "build_index.py")
UA = {"User-Agent": "EditorialDocStudio/1.0 (https://github.com/doorlessai/explainer-video; commercial-safe)"}

UNSAFE_RE = re.compile(
    r"(?:\bnc\b|\bnd\b|by-nc|by-nd|-nc\b|-nd\b|non-?commercial|no-?deriv|sampling\+?|fair\s*use|all\s*rights\s*reserved|\bunknown\b)",
    re.I,
)

KIND_DEFAULTS = {
    "sfx":        {"min_dur": 0.15, "max_dur": 6.0,   "max_dur_hint": 1.6, "gain_hint": 0.44},
    "transition": {"min_dur": 0.25, "max_dur": 4.0,   "max_dur_hint": 1.4, "gain_hint": 0.42},
    "foley":      {"min_dur": 0.15, "max_dur": 12.0,  "max_dur_hint": 2.0, "gain_hint": 0.40},
    "ambient":    {"min_dur": 8.0,  "max_dur": 300.0, "max_dur_hint": 30.0, "gain_hint": 0.22},
}


def slug_id(raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (raw or "").lower()).strip("_")
    return s[:40] or "sfx_item"


def is_allowed_license(lic: str, allow_sa: bool = False) -> bool:
    s = (lic or "").strip().lower()
    if not s or UNSAFE_RE.search(s):
        return False
    if "copyright" in s or "owned by" in s or "rights" in s:
        return False
    has_sa = bool(re.search(r"(?:\bby-sa\b|-sa\b|\bsa\b)", s))
    if has_sa and not allow_sa:
        return False
    if re.search(r"(?:\bcc0\b|\bcc-zero\b|\bpdm\b|public[\s-]*domain)", s):
        return True
    if re.search(r"\bcc[\s-]+by(?:-sa)?\b", s):
        return True
    return bool(re.fullmatch(r"by(?:-sa)?(?:\s+\d+(?:\.\d+)?)?", s))


def http_get_bytes(url: str, headers: dict = None, timeout: int = 25, retries: int = 3) -> bytes:
    hdrs = dict(UA)
    if headers:
        hdrs.update(headers)
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                wait = (2 ** attempt) * 1.5
                print(f"  [retry] HTTP {e.code} -> waiting {wait:.1f}s", file=sys.stderr)
                time.sleep(wait)
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    raise last_err


def search_openverse(query: str, source: str, min_dur: float, max_dur: float, limit: int, allow_sa: bool) -> list[dict]:
    lic_param = "cc0,pdm,by,by-sa" if allow_sa else "cc0,pdm,by"
    params = {
        "q": query,
        "license": lic_param,
        "license_type": "commercial,modification",
        "page_size": str(max(10, min(50, limit * 4))),
    }
    if source and source != "all":
        params["source"] = source
    url = "https://api.openverse.org/v1/audio/?" + urllib.parse.urlencode(params)
    data = json.loads(http_get_bytes(url, timeout=25).decode("utf-8"))
    out = []
    for r in data.get("results") or []:
        lic = (r.get("license") or "").lower()
        ver = r.get("license_version") or ""
        lic_label = f"CC {lic.upper()} {ver}".strip() if lic not in ("cc0", "pdm") else f"{lic.upper()} {ver}".strip()
        if not is_allowed_license(lic_label, allow_sa=allow_sa):
            continue
        dur_ms = r.get("duration")
        dur = (float(dur_ms) / 1000.0) if dur_ms is not None else 0.0
        if dur and (dur < min_dur or dur > max_dur):
            continue
        audio_url = r.get("url") or ""
        if not audio_url or not audio_url.startswith(("http://", "https://")):
            continue
        ext = os.path.splitext(urllib.parse.urlparse(audio_url).path)[1].lower()
        if ext not in (".mp3", ".wav", ".ogg", ".flac", ".m4a"):
            ft = (r.get("filetype") or "").lower()
            ext = f".{ft}" if ft in ("mp3", "wav", "ogg", "flac", "m4a") else ".mp3"
        out.append({
            "provider": f"openverse:{r.get('source', 'unknown')}",
            "title": (r.get("title") or query).strip(),
            "creator": (r.get("creator") or "Unknown creator").strip(),
            "license": lic_label,
            "license_url": r.get("license_url") or "",
            "source_url": r.get("foreign_landing_url") or "",
            "download_url": audio_url,
            "ext": ext,
            "duration_sec": round(dur, 2),
            "tags": [t["name"] for t in (r.get("tags") or []) if isinstance(t, dict) and t.get("name")][:8],
        })
        if len(out) >= limit:
            break
    return out


def search_freesound(query: str, api_key: str, min_dur: float, max_dur: float, limit: int, allow_sa: bool) -> list[dict]:
    filt = f'duration:[{min_dur:.1f} TO {max_dur:.1f}]'
    params = {
        "query": query,
        "filter": filt,
        "fields": "id,name,username,license,duration,url,previews,tags",
        "page_size": str(max(10, min(50, limit * 4))),
        "sort": "rating_desc",
        "token": api_key,
    }
    url = "https://freesound.org/apiv2/search/text/?" + urllib.parse.urlencode(params)
    data = json.loads(http_get_bytes(url, timeout=25).decode("utf-8"))
    out = []
    for r in data.get("results") or []:
        lic_url = r.get("license") or ""
        if "zero" in lic_url or "publicdomain" in lic_url:
            lic_label = "CC0 1.0"
        elif "by-nc" in lic_url or "by-nd" in lic_url or "sampling" in lic_url:
            continue
        elif "/by/" in lic_url:
            lic_label = "CC BY 4.0" if "/4.0" in lic_url else "CC BY 3.0"
        elif "/by-sa/" in lic_url and allow_sa:
            lic_label = "CC BY-SA 4.0" if "/4.0" in lic_url else "CC BY-SA 3.0"
        else:
            continue
        if not is_allowed_license(lic_label, allow_sa=allow_sa):
            continue
        prev = r.get("previews") or {}
        dl = prev.get("preview-hq-mp3") or prev.get("preview-hq-ogg") or prev.get("preview-lq-mp3")
        if not dl:
            continue
        ext = ".ogg" if dl.endswith(".ogg") else ".mp3"
        out.append({
            "provider": "freesound_api",
            "title": (r.get("name") or query).strip(),
            "creator": (r.get("username") or "Freesound contributor").strip(),
            "license": lic_label,
            "license_url": lic_url,
            "source_url": r.get("url") or "",
            "download_url": dl,
            "ext": ext,
            "duration_sec": round(float(r.get("duration") or 0.0), 2),
            "tags": (r.get("tags") or [])[:8],
        })
        if len(out) >= limit:
            break
    return out


def validate_audio_file(path: str) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=codec_type:format=duration",
            "-of", "json", path,
        ],
        text=True, timeout=30,
    )
    info = json.loads(out)
    if not info.get("streams"):
        raise ValueError("Downloaded file has no valid audio stream")
    dur = float((info.get("format") or {}).get("duration") or 0.0)
    if dur <= 0.05:
        raise ValueError(f"Audio duration too short ({dur:.3f}s)")
    return round(dur, 2)


def db_has(asset_id: str) -> bool:
    res = subprocess.run([sys.executable, LIB_DB, "has", asset_id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    return res.returncode == 0


def register_asset(asset_id: str, tmp_file: str, cand: dict, kind: str, query: str, gain: float, max_dur_hint: float):
    tags = sorted(set([kind, *cand.get("tags", []), *slug_id(query).split("_")]))
    tags = [t for t in tags if len(t) >= 2][:10]
    what = f"{cand['title']} ({cand['provider']}, by {cand['creator']})"
    when = f"Auto-fetched {kind} for '{query}'"
    cmd = [
        sys.executable, LIB_DB, "add",
        "--type", "sfx",
        "--id", asset_id,
        "--file", tmp_file,
        "--title", cand["title"],
        "--artist", cand["creator"],
        "--what", what,
        "--when", when,
        "--license", cand["license"],
        "--license-url", cand.get("license_url", ""),
        "--source-url", cand.get("source_url", ""),
        "--tags", ",".join(tags),
        "--gain", str(gain),
        "--max-dur", str(max_dur_hint),
        "--attribution", f"{cand['title']} by {cand['creator']} ({cand['license']}) via {cand['provider']}",
    ]
    subprocess.run(cmd, check=True, timeout=60)


def process_item(item: dict, args) -> bool:
    query = item["query"].strip()
    kind = (item.get("kind") or args.kind or "sfx").lower()
    kd = KIND_DEFAULTS.get(kind, KIND_DEFAULTS["sfx"])
    aid = item.get("id") or slug_id(f"{kind}_{query}")
    min_dur = float(item.get("min_dur", args.min_dur if args.min_dur is not None else kd["min_dur"]))
    max_dur = float(item.get("max_dur", args.max_dur if args.max_dur is not None else kd["max_dur"]))
    limit = int(item.get("limit", args.limit))
    source = item.get("source", args.source)

    if not args.force and not args.preview_only and db_has(aid):
        print(f"[SKIP] {aid} already in local DB (use --force to replace).")
        return True

    fs_key = args.freesound_key or os.environ.get("FREESOUND_API_KEY")
    cands = []
    if fs_key:
        try:
            cands = search_freesound(query, fs_key, min_dur, max_dur, limit, args.allow_sa)
        except Exception as e:
            print(f"[WARN] Freesound API failed for '{query}': {e} -> falling back to Openverse", file=sys.stderr)
    if not cands:
        cands = search_openverse(query, source, min_dur, max_dur, limit, args.allow_sa)

    if not cands:
        print(f"[MISS] No commercial-safe ({'CC0/PDM/BY/BY-SA' if args.allow_sa else 'CC0/PDM/BY'}) match for '{query}' ({min_dur}..{max_dur}s)")
        return False

    if args.preview_only:
        print(f"\n=== Candidates for '{query}' [{kind}] ({len(cands)}) ===")
        for i, c in enumerate(cands, 1):
            print(f"  {i}. [{c['license']}] {c['duration_sec']:5.2f}s | {c['title']} — {c['creator']} ({c['provider']})")
            print(f"     {c['source_url']}")
        return True

    pick_idx = max(0, min(len(cands) - 1, int(item.get("pick", args.pick)) - 1))
    last_err = None
    for cand in [cands[pick_idx]] + [c for j, c in enumerate(cands) if j != pick_idx]:
        with tempfile.NamedTemporaryFile(suffix=cand["ext"], delete=False) as tf:
            tmp_path = tf.name
        try:
            blob = http_get_bytes(cand["download_url"], timeout=35)
            with open(tmp_path, "wb") as f:
                f.write(blob)
            real_dur = validate_audio_file(tmp_path)
            cand["duration_sec"] = real_dur
            gain = float(item.get("gain", kd["gain_hint"]))
            mdh = float(item.get("max_dur_hint", min(real_dur, kd["max_dur_hint"])))
            register_asset(aid, tmp_path, cand, kind, query, gain, mdh)
            print(f"[SAVED] {aid} | {real_dur:.2f}s | {cand['license']} | {cand['title']} ({cand['provider']})")
            return True
        except Exception as e:
            last_err = e
            print(f"  [WARN] Candidate failed ({cand['title']}): {e}", file=sys.stderr)
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
    print(f"[ERR] All candidates failed for '{query}': {last_err}")
    return False


def main():
    p = argparse.ArgumentParser(description="Commercial-safe Openverse/Freesound SFX auto-downloader")
    p.add_argument("--query", help="Search query, e.g. 'deep cinematic whoosh'")
    p.add_argument("--id", help="Target DB id (auto-slugged from query if omitted)")
    p.add_argument("--kind", default="sfx", choices=["sfx", "transition", "foley", "ambient"])
    p.add_argument("--source", default="freesound", help="Openverse source filter: freesound | all | jamendo | wikimedia_audio")
    p.add_argument("--min-dur", type=float)
    p.add_argument("--max-dur", type=float)
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--pick", type=int, default=1, help="1-based candidate index to download")
    p.add_argument("--batch", help="JSON file containing [{'id':..., 'query':..., 'kind':...}, ...]")
    p.add_argument("--preview-only", action="store_true", help="List safe candidates without downloading")
    p.add_argument("--freesound-key", help="Optional Freesound API v2 key (or set FREESOUND_API_KEY)")
    p.add_argument("--allow-sa", action="store_true", help="Allow CC BY-SA in addition to CC0/PDM/CC BY")
    p.add_argument("--force", action="store_true", help="Re-download even if ID exists in local DB")
    p.add_argument("--no-reindex", action="store_true", help="Skip real-sfx build_index.py refresh")
    args = p.parse_args()

    if not args.query and not args.batch:
        p.error("Provide --query '...' or --batch requests.json")

    items = []
    if args.batch:
        raw = json.load(open(args.batch, "r", encoding="utf-8"))
        items = raw.get("items", raw) if isinstance(raw, dict) else raw
    else:
        items = [{"query": args.query, "id": args.id, "kind": args.kind}]

    ok = 0
    for it in items:
        if process_item(it, args):
            ok += 1

    if not args.preview_only and ok > 0 and not args.no_reindex and os.path.exists(REAL_SFX_INDEX):
        print("Refreshing real-sfx audio index...")
        from timeline_to_cues import sync_real_sfx_config
        sync_real_sfx_config(force_index=True)

    print(f"DONE: {ok}/{len(items)} succeeded")
    if ok < len(items):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
