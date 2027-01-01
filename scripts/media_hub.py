#!/usr/bin/env python3
"""
Unified Clean Search, 3-Layer Junk Filter, SQLite Cache & Jev 1.14 Router (`media_hub.py`).

Multi-source Phase 3 adapters (ZERO API keys required!):
  - Photos: Wikimedia Commons -> Library of Congress -> Internet Archive (strict PD/CC) -> Openverse (graceful 401/429 skip)
  - News:   GDELT Doc 2.0 API + clean article text extraction via `trafilatura`

3-Layer Junk Filter (runs BEFORE returning candidates to Main AI):
  1. Metadata Hard-Ban: funeral, corpse, collage, logo, stamp, coin, watermark, agency tokens (opt-out: --allow-map / --allow-memorial)
  2. License & Technical Gate: commercial-safe allowlist only + institutional PD uncredited exception + min_width + aspect + URL dedupe
  3. Semantic Rerank (local cached MiniLM) + optional Jev 1.14 4+1 visual screening (`AUTO_REJECT` dropped outside Main AI!)

SQLite cache (`library/media_cache.db`): 30-day TTL for archival photos, 7-day TTL for news.
"""

import argparse
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import fetch_licensed_assets as fla
import jev_gate

CACHE_DB = SKILL_ROOT / "library" / "media_cache.db"
UA = {"User-Agent": "EditorialDocStudio/3.0 (https://github.com/AyushKumar808/Editorial-doc-studio; documentary-research)"}

PHOTO_TTL = 30 * 86400
NEWS_TTL = 7 * 86400

CORE_JUNK_RE = re.compile(
    r"(?:\bcollage\b|events[\s_-]*collage|\blogo\b|\bicon\b|flag[\s_-]*of|coat[\s_-]*of[\s_-]*arms|\bemblem\b|"
    r"\bstamp\b|\bcoin\b|\bwax\b|madame[\s_-]*tussauds|\btussauds\b|\bstatue\b|\breplica\b|\bfigurine\b|"
    r"\bsculpture\b|watermark|getty|shutterstock|alamy|istock|reuters|ap[\s_-]*photo|commons-logo|wikidata|\bsymbol\b)",
    re.I,
)
MEMORIAL_JUNK_RE = re.compile(
    r"(?:\bfuneral\b|mortal[\s_-]*remains|\bcemetery\b|\bgrave\b|\btomb\b|dead[\s_-]*body|\bcorpse\b|\bcremation\b|\bcoffin\b)",
    re.I,
)
MAP_JUNK_RE = re.compile(
    r"(?:\bmap\b|\blocator\b|\bdiagram\b|\bchart\b|\bgraph\b|campaign[\s_-]*map|vector[\s_-]*map)",
    re.I,
)

UNSAFE_LIC_RE = re.compile(
    r"(?:\bnc\b|\bnd\b|by-nc|by-nd|-nc\b|-nd\b|non-?commercial|no-?deriv|sampling\+?|fair\s*use|all\s*rights\s*reserved|\bcopyright(?:ed)?\b|\brestricted\b|\bunknown\b)",
    re.I,
)
INSTITUTIONAL_HOSTS = (
    "commons.wikimedia.org",
    "www.loc.gov", "loc.gov",
    "catalog.archives.gov", "archives.gov",
    "www.si.edu", "si.edu",
    "archive.org",
)
PD_RE = re.compile(r"^(?:public[\s-]*domain(?:\s*mark)?|pd(?:-[a-z0-9-]+)?|cc0(?:\s*1\.0)?|cc-zero)$", re.I)

_MINILM_MODEL = None
_MINILM_FAILED = False


_HOST_LAST_HIT: dict[str, float] = {}
_MIN_HOST_GAP_SEC = 0.4


def _http_get_bytes(url: str, timeout: int = 20, retries: int = 3) -> bytes:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    last_err = None
    for attempt in range(retries):
        gap = _MIN_HOST_GAP_SEC - (time.monotonic() - _HOST_LAST_HIT.get(host, 0.0))
        if gap > 0:
            time.sleep(gap)
        req = urllib.request.Request(url, headers=UA)
        try:
            _HOST_LAST_HIT[host] = time.monotonic()
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 502, 503, 504) and attempt < retries - 1:
                ra = (e.headers.get("Retry-After") if e.headers else None) or ""
                try:
                    wait = min(12.0, max(0.8, float(ra)))
                except ValueError:
                    wait = min(12.0, 1.2 * (2 ** attempt))
                time.sleep(wait)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(min(8.0, 1.0 * (2 ** attempt)))
                continue
            raise
    raise last_err


def _http_get_json(url: str, timeout: int = 20, retries: int = 3) -> dict:
    return json.loads(_http_get_bytes(url, timeout=timeout, retries=retries).decode("utf-8", errors="replace"))


def _open_cache() -> sqlite3.Connection:
    CACHE_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(CACHE_DB))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS media_cache (
            cache_key TEXT PRIMARY KEY,
            kind TEXT,
            payload_json TEXT,
            created_at REAL
        )
        """
    )
    return conn


def _is_source_cooled(source_name: str, ttl: int = 86400) -> bool:
    return bool(_cache_get(f"cooldown:{source_name}", ttl))


def _cool_source(source_name: str, reason: str = "HTTP 403"):
    _cache_put(f"cooldown:{source_name}", "cooldown", {"reason": reason, "ts": time.time()})


def _cache_get(key: str, ttl: int):
    try:
        conn = _open_cache()
        try:
            row = conn.execute("SELECT payload_json, created_at FROM media_cache WHERE cache_key=?", (key,)).fetchone()
            if row and (time.time() - float(row[1])) <= ttl:
                return json.loads(row[0])
            return None
        finally:
            conn.close()
    except Exception:
        return None


def _cache_put(key: str, kind: str, payload):
    try:
        conn = _open_cache()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO media_cache(cache_key, kind, payload_json, created_at) VALUES (?,?,?,?)",
                (key, kind, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def is_junk_title(title: str, allow_map: bool = False, allow_memorial: bool = False) -> tuple[bool, str]:
    # Normalize underscores/hyphens/dots because Wikimedia filenames use `_` (which defeats `\b`).
    blob = re.sub(r"[_\-.]+", " ", title or "")
    m = CORE_JUNK_RE.search(blob)
    if m:
        return True, f"core_junk:{m.group(0)}"
    if not allow_memorial:
        m = MEMORIAL_JUNK_RE.search(blob)
        if m:
            return True, f"memorial_junk:{m.group(0)}"
    if not allow_map:
        m = MAP_JUNK_RE.search(blob)
        if m:
            return True, f"map_junk:{m.group(0)}"
    return False, ""


def _normalize_artist(artist: str, license_name: str, source_page: str) -> str:
    clean = (artist or "").strip()
    host = (urllib.parse.urlsplit(source_page or "").hostname or "").lower()
    is_pd = bool(PD_RE.search((license_name or "").strip()))
    is_missing = (not clean) or bool(re.search(r"^(?:unknown(?:\s+author)?|anonymous|none|n/a|unspecified)$", clean, re.I))
    if is_missing and is_pd and host in INSTITUTIONAL_HOSTS:
        return "Archival Public Domain (photographer uncredited)"
    return clean


def _norm_url_key(url: str) -> str:
    u = urllib.parse.urlsplit(url or "")
    return f"{u.netloc.lower()}{u.path}"


def adapter_commons(query: str, min_width: int = 500, aspect: str | None = None) -> tuple[list[dict], str | None]:
    try:
        items = fla.fetch_candidates_for_item({"mode": "commons_search", "query": query, "min_width": min_width, "aspect": aspect})
        out = []
        for it in items:
            out.append({
                "source": "commons",
                "title": it["title"],
                "url": it["url"],
                "source_page": it["source_page"],
                "w": it.get("w", 0),
                "h": it.get("h", 0),
                "license": it["license"],
                "license_url": it.get("license_url", ""),
                "artist": _normalize_artist(it.get("artist", ""), it["license"], it["source_page"]),
            })
        return out, None
    except Exception as e:
        return [], f"commons:{e}"


def adapter_loc(query: str, min_width: int = 500) -> tuple[list[dict], str | None]:
    """Library of Congress JSON API — accepts ONLY explicit 'No known restrictions' / PD / CC0 / CC BY."""
    url = "https://www.loc.gov/photos/?" + urllib.parse.urlencode({"fo": "json", "q": query, "c": 12})
    try:
        data = _http_get_json(url, timeout=20)
        out = []
        for res in data.get("results") or []:
            title = str(res.get("title") or "").strip()
            page = str(res.get("id") or res.get("url") or "").strip()
            if not title or not page.startswith("https://"):
                continue
            rights_blob = " ".join(str(x) for x in (res.get("rights") or res.get("rights_advisory") or []))
            if not isinstance(res.get("rights"), list):
                rights_blob += " " + str(res.get("rights_advisory") or "")
            low = rights_blob.lower()
            if UNSAFE_LIC_RE.search(low) and "no known restrictions" not in low:
                continue
            if "no known restrictions" in low or "public domain" in low:
                lic = "Public domain"
            elif "cc0" in low:
                lic = "CC0 1.0"
            else:
                continue
            imgs = res.get("image_url") or []
            if not imgs:
                continue
            img_url = imgs[-1] if isinstance(imgs, list) else str(imgs)
            if not img_url.startswith("https://"):
                continue
            contrib = res.get("contributor") or []
            artist = contrib[0] if isinstance(contrib, list) and contrib else (contrib if isinstance(contrib, str) else "")
            out.append({
                "source": "loc",
                "title": title,
                "url": img_url,
                "source_page": page,
                "w": min_width,
                "h": 0,
                "license": lic,
                "license_url": "",
                "artist": _normalize_artist(str(artist), lic, page),
            })
        return out, None
    except Exception as e:
        return [], f"loc:{e}"


def adapter_archive(query: str) -> tuple[list[dict], str | None]:
    """Internet Archive image search — strictly requires safe PD/CC0/CC-BY licenseurl."""
    q = f'({query}) AND mediatype:image AND (licenseurl:*publicdomain* OR licenseurl:*zero* OR licenseurl:*/licenses/by/*)'
    url = "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode({
        "q": q, "fl[]": ["identifier", "title", "creator", "licenseurl"], "rows": 12, "page": 1, "output": "json",
    }, doseq=True)
    try:
        data = _http_get_json(url, timeout=20)
        out = []
        for doc in (data.get("response") or {}).get("docs") or []:
            ident = str(doc.get("identifier") or "").strip()
            lic_url = str(doc.get("licenseurl") or "").strip()
            if not ident or not lic_url or UNSAFE_LIC_RE.search(lic_url):
                continue
            low = lic_url.lower()
            if "publicdomain/mark" in low:
                lic = "Public domain mark"
            elif "publicdomain/zero" in low:
                lic = "CC0 1.0"
            elif "/licenses/by/" in low:
                m_ver = re.search(r"/licenses/by/([234]\.0)", low)
                if not m_ver:
                    continue
                lic = f"CC BY {m_ver.group(1)}"
            else:
                continue
            page = f"https://archive.org/details/{ident}"
            artist_raw = doc.get("creator")
            if isinstance(artist_raw, list):
                artist_raw = ", ".join(str(x) for x in artist_raw)
            out.append({
                "source": "archive",
                "title": str(doc.get("title") or ident).strip(),
                "url": f"https://archive.org/services/img/{ident}",
                "source_page": page,
                "w": 0, "h": 0,
                "license": lic,
                "license_url": lic_url,
                "artist": _normalize_artist(str(artist_raw or ""), lic, page),
            })
        return out, None
    except Exception as e:
        return [], f"archive:{e}"


def adapter_openverse(query: str) -> tuple[list[dict], str | None]:
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode({
        "q": query, "license_type": "commercial", "page_size": 10,
    })
    try:
        data = _http_get_json(url, timeout=15)
        out = []
        for it in data.get("results") or []:
            lic = str(it.get("license") or "").upper().strip()
            ver = str(it.get("license_version") or "").strip()
            if lic in ("CC0", "PDM"):
                norm_lic = "CC0 1.0" if lic == "CC0" else "Public domain mark"
            elif lic in ("BY", "BY-SA") and ver in ("2.0", "3.0", "4.0"):
                norm_lic = f"CC {lic} {ver}"
            else:
                continue
            page = str(it.get("foreign_landing_url") or "")
            img_url = str(it.get("url") or "")
            if not (page.startswith("https://") and img_url.startswith("https://")):
                continue
            out.append({
                "source": f"openverse:{it.get('source', 'web')}",
                "title": str(it.get("title") or "").strip(),
                "url": img_url,
                "source_page": page,
                "w": int(it.get("width") or 0),
                "h": int(it.get("height") or 0),
                "license": norm_lic,
                "license_url": str(it.get("license_url") or ""),
                "artist": _normalize_artist(str(it.get("creator") or ""), norm_lic, page),
            })
        return out, None
    except urllib.error.HTTPError as e:
        return [], f"openverse:HTTP {e.code}"
    except Exception as e:
        return [], f"openverse:{e}"


def adapter_pixabay_photo(query: str, min_width: int = 500, aspect: str | None = None) -> tuple[list[dict], str | None]:
    """Pixabay Photo API — photo-only, safesearch=true, >=24h cached by media_hub SQLite."""
    jev_gate.load_env()
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return [], "pixabay:key_missing"
    params = {
        "key": key,
        "q": query[:100],
        "image_type": "photo",
        "safesearch": "true",
        "per_page": 12,
        "min_width": min_width,
    }
    if aspect == "landscape":
        params["orientation"] = "horizontal"
    elif aspect == "portrait":
        params["orientation"] = "vertical"
    url = "https://pixabay.com/api/?" + urllib.parse.urlencode(params)
    try:
        data = _http_get_json(url, timeout=20)
        out = []
        for hit in data.get("hits") or []:
            img_url = hit.get("fullHDURL") or hit.get("largeImageURL") or hit.get("webformatURL")
            page = str(hit.get("pageURL") or "").strip()
            if not img_url or not page.startswith("https://"):
                continue
            tags = str(hit.get("tags") or "").strip()
            user = str(hit.get("user") or "").strip() or "Pixabay contributor"
            out.append({
                "source": "pixabay",
                "title": f"{tags} (Pixabay #{hit.get('id')})".strip(),
                "tags": tags,
                "url": img_url,
                "source_page": page,
                "w": int(hit.get("imageWidth") or hit.get("webformatWidth") or 0),
                "h": int(hit.get("imageHeight") or hit.get("webformatHeight") or 0),
                "license": "Pixabay Content License",
                "license_url": "https://pixabay.com/service/license-summary/",
                "artist": f"{user} (via Pixabay)",
            })
        return out, None
    except urllib.error.HTTPError as e:
        return [], f"pixabay:HTTP {e.code}"
    except Exception as e:
        return [], f"pixabay:{e}"


def adapter_pexels_photo(query: str, min_width: int = 500, aspect: str | None = None) -> tuple[list[dict], str | None]:
    """Plug-and-play Pexels Photo API slot (auto-activates when PEXELS_API_KEY is set in .env)."""
    jev_gate.load_env()
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return [], "pexels:key_missing"
    params = {"query": query, "per_page": 10}
    if aspect == "landscape":
        params["orientation"] = "landscape"
    elif aspect == "portrait":
        params["orientation"] = "portrait"
    url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(params)
    try:
        req = urllib.request.Request(url, headers={**UA, "Authorization": key})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
        out = []
        for ph in data.get("photos") or []:
            w, h = int(ph.get("width") or 0), int(ph.get("height") or 0)
            if w < min_width:
                continue
            src = ph.get("src") or {}
            img_url = src.get("large2x") or src.get("original") or src.get("large")
            page = str(ph.get("url") or "").strip()
            if not img_url or not page.startswith("https://"):
                continue
            out.append({
                "source": "pexels",
                "title": str(ph.get("alt") or f"Pexels #{ph.get('id')}").strip(),
                "url": img_url,
                "source_page": page,
                "w": w, "h": h,
                "license": "Pexels License",
                "license_url": "https://www.pexels.com/license/",
                "artist": f"{ph.get('photographer') or 'Pexels contributor'} (via Pexels)",
            })
        return out, None
    except urllib.error.HTTPError as e:
        return [], f"pexels:HTTP {e.code}"
    except Exception as e:
        return [], f"pexels:{e}"


def adapter_unsplash_photo(query: str, min_width: int = 500, aspect: str | None = None) -> tuple[list[dict], str | None]:
    """Plug-and-play Unsplash API slot (auto-activates when UNSPLASH_ACCESS_KEY is set in .env)."""
    jev_gate.load_env()
    key = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    if not key:
        return [], "unsplash:key_missing"
    params = {"query": query, "per_page": 10}
    if aspect == "landscape":
        params["orientation"] = "landscape"
    elif aspect == "portrait":
        params["orientation"] = "portrait"
    url = "https://api.unsplash.com/search/photos?" + urllib.parse.urlencode(params)
    try:
        req = urllib.request.Request(url, headers={**UA, "Authorization": f"Client-ID {key}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
        out = []
        for it in data.get("results") or []:
            w, h = int(it.get("width") or 0), int(it.get("height") or 0)
            if w < min_width:
                continue
            img_url = (it.get("urls") or {}).get("regular") or (it.get("urls") or {}).get("full")
            page = str((it.get("links") or {}).get("html") or "").strip()
            user = (it.get("user") or {}).get("name") or "Unsplash contributor"
            if not img_url or not page.startswith("https://"):
                continue
            out.append({
                "source": "unsplash",
                "title": str(it.get("alt_description") or it.get("description") or f"Unsplash #{it.get('id')}").strip(),
                "url": img_url,
                "source_page": page,
                "w": w, "h": h,
                "license": "Unsplash License",
                "license_url": "https://unsplash.com/license",
                "artist": f"{user} (via Unsplash)",
            })
        return out, None
    except urllib.error.HTTPError as e:
        return [], f"unsplash:HTTP {e.code}"
    except Exception as e:
        return [], f"unsplash:{e}"


def adapter_gdelt(query: str, max_records: int = 10, extract_text: bool = False) -> tuple[list[dict], str | None]:
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode({
        "query": query, "mode": "artlist", "maxrecords": max_records, "format": "json", "sort": "HybridRel",
    })
    try:
        data = _http_get_json(url, timeout=20)
        articles = []
        trafilatura_mod = None
        if extract_text:
            try:
                import trafilatura as _traf
                trafilatura_mod = _traf
            except Exception:
                trafilatura_mod = None
        for a in data.get("articles") or []:
            u = str(a.get("url") or "").strip()
            if not u.startswith(("https://", "http://")):
                continue
            row = {
                "source": "gdelt",
                "title": str(a.get("title") or "").strip(),
                "url": u,
                "domain": str(a.get("domain") or "").strip(),
                "seendate": str(a.get("seendate") or "").strip(),
                "language": str(a.get("language") or "").strip(),
            }
            if trafilatura_mod:
                try:
                    downloaded = trafilatura_mod.fetch_url(u)
                    if downloaded:
                        row["excerpt"] = (trafilatura_mod.extract(downloaded) or "")[:1800]
                except Exception:
                    pass
            articles.append(row)
        return articles, None
    except Exception as e:
        return [], f"gdelt:{e}"


def _lexical_score(query: str, text: str) -> float:
    q_toks = {t for t in re.findall(r"[a-z0-9]{2,}", query.lower())}
    t_toks = {t for t in re.findall(r"[a-z0-9]{2,}", text.lower())}
    if not q_toks:
        return 0.0
    return len(q_toks & t_toks) / len(q_toks)


def _semantic_rerank(query: str, items: list[dict]) -> list[dict]:
    """Use cached local SentenceTransformer (`all-MiniLM-L6-v2`) offline; fallback to token overlap."""
    global _MINILM_MODEL, _MINILM_FAILED
    if not items:
        return items
    texts = [f"{it.get('title', '')} {it.get('source', '')}".strip() for it in items]
    if not _MINILM_FAILED and _MINILM_MODEL is None:
        try:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            from sentence_transformers import SentenceTransformer
            _MINILM_MODEL = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
        except Exception:
            _MINILM_FAILED = True
    if _MINILM_MODEL is not None:
        try:
            import numpy as np
            embs = _MINILM_MODEL.encode([query] + texts, normalize_embeddings=True)
            qv = embs[0]
            for i, it in enumerate(items):
                it["semantic_score"] = round(float(np.dot(qv, embs[i + 1])), 3)
            return sorted(items, key=lambda x: x.get("semantic_score", 0.0), reverse=True)
        except Exception:
            pass
    for it in items:
        it["semantic_score"] = round(_lexical_score(query, f"{it.get('title', '')}"), 3)
    return sorted(items, key=lambda x: x.get("semantic_score", 0.0), reverse=True)


def search_photos(
    query: str,
    sources: list[str] | None = None,
    min_width: int = 500,
    aspect: str | None = None,
    limit: int = 6,
    allow_map: bool = False,
    allow_memorial: bool = False,
    use_jev: bool | None = None,
    narration: str = "",
    locate_subject: str | None = None,
    preview_path: str | None = None,
    no_cache: bool = False,
) -> dict:
    src_list = sources or ["commons", "loc", "archive", "openverse"]
    ck = hashlib.sha256(
        json.dumps({"q": query, "s": src_list, "mw": min_width, "asp": aspect, "am": allow_map, "amem": allow_memorial}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    raw_cands = None if no_cache else _cache_get(ck, PHOTO_TTL)
    errors = []
    cache_hit = raw_cands is not None

    if raw_cands is None:
        raw_cands = []
        commons_got_zero = False
        for s in src_list:
            if s == "loc" and _is_source_cooled("loc", 86400):
                errors.append("loc:cooldown_24h")
                continue
            if s == "commons":
                c, err = adapter_commons(query, min_width=min_width, aspect=aspect)
                if not c:
                    commons_got_zero = True
            elif s == "pixabay":
                c, err = adapter_pixabay_photo(query, min_width=min_width, aspect=aspect)
            elif s == "pexels":
                c, err = adapter_pexels_photo(query, min_width=min_width, aspect=aspect)
            elif s == "unsplash":
                c, err = adapter_unsplash_photo(query, min_width=min_width, aspect=aspect)
            elif s == "loc":
                c, err = adapter_loc(query, min_width=min_width)
                if err and "403" in str(err):
                    _cool_source("loc", str(err))
            elif s == "archive":
                c, err = adapter_archive(query)
            elif s == "openverse":
                c, err = adapter_openverse(query)
            else:
                c, err = [], f"unknown_source:{s}"
            raw_cands.extend(c)
            if err and not err.endswith(":key_missing"):
                errors.append(err)
        # Auto-fallback to Pixabay photos whenever Commons returns 0 and PIXABAY_API_KEY is available!
        if commons_got_zero and "pixabay" not in src_list:
            c_fb, e_fb = adapter_pixabay_photo(query, min_width=min_width, aspect=aspect)
            raw_cands.extend(c_fb)
            if e_fb and not e_fb.endswith(":key_missing"):
                errors.append(e_fb)
        if raw_cands:
            _cache_put(ck, "photo", raw_cands)

    # Layer 1 & 2: Junk filter + dedupe
    dropped_junk = []
    seen = set()
    kept = []
    for c in raw_cands:
        bad, why = is_junk_title(c.get("title", ""), allow_map=allow_map, allow_memorial=allow_memorial)
        if bad:
            dropped_junk.append({"title": c.get("title", "")[:60], "reason": why})
            continue
        k = _norm_url_key(c.get("url", ""))
        if k in seen:
            continue
        seen.add(k)
        kept.append(c)

    # Layer 3a: Local semantic rerank (MiniLM or lexical fallback)
    ranked = _semantic_rerank(query, kept)

    # Layer 3b: Optional Jev 1.14 visual screening (auto-ON if TYPESAFE_API_KEY configured)
    jev_cfg = jev_gate.get_config()
    want_jev = bool(jev_cfg["api_key"]) if use_jev is None else (use_jev and bool(jev_cfg["api_key"]))
    jev_rejected = 0
    approved = []
    preview_blobs = []

    if want_jev and ranked:
        from concurrent.futures import ThreadPoolExecutor
        # Filter deterministic $0 country conflicts before downloading anything!
        safe_ranked = []
        for c in ranked:
            if jev_gate.check_metadata_conflict(query, narration or query, c.get("title", ""), c.get("tags", "")):
                jev_rejected += 1
                continue
            safe_ranked.append(c)

        with tempfile.TemporaryDirectory() as td:
            # Fast parallel Best-of-4 2x2 comparative Jev pick (1 Jev call for 4 candidates -> 4x faster & cheaper!)
            top_batch = safe_ranked[: min(4, len(safe_ranked))]
            def _dl_one(pair):
                i_cand, cand_obj = pair
                try:
                    raw = fla._http_get(cand_obj["url"], timeout=10)
                    tp_i = Path(td) / f"cand4_{i_cand}.jpg"
                    tp_i.write_bytes(raw)
                    return i_cand, cand_obj, tp_i, raw, None
                except Exception as exc:
                    return i_cand, cand_obj, None, None, str(exc)[:80]

            dl_ok = []
            if len(top_batch) >= 2 and not locate_subject:
                with ThreadPoolExecutor(max_workers=4) as ex:
                    for i_cand, cand_obj, tp_i, raw, dl_err in ex.map(_dl_one, list(enumerate(top_batch))):
                        if dl_err:
                            errors.append(f"cand_dl:{cand_obj.get('source', '?')}:{dl_err}")
                        else:
                            dl_ok.append((cand_obj, tp_i, raw))
                if len(dl_ok) >= 2:
                    p4 = jev_gate.pick_best_of_4(
                        [x[1] for x in dl_ok],
                        query=query,
                        narration=narration or query,
                        candidates_meta=[{"title": x[0].get("title", ""), "tags": x[0].get("tags", "")} for x in dl_ok],
                    )
                    if p4.get("decision") == "AUTO_REJECT":
                        jev_rejected += len(dl_ok)
                        safe_ranked = safe_ranked[len(top_batch):]
                    elif p4.get("picked_index") is not None:
                        win_i = int(p4["picked_index"])
                        win_cand, _, win_raw = dl_ok[win_i]
                        win_cand["jev"] = {
                            "decision": p4.get("decision", "GREY_ZONE"),
                            "mode": p4.get("mode", "jev_live"),
                            "choice": p4.get("choice", ""),
                            "quality_score": p4.get("winner_quality"),
                            "confidence": p4.get("confidence"),
                        }
                        approved.append(win_cand)
                        if preview_path:
                            preview_blobs.append((win_cand.get("source", "?"), win_cand.get("title", "")[:24], f"BEST:{p4.get('decision')}", win_raw))
                        for j, (other_c, _, other_raw) in enumerate(dl_ok):
                            if j != win_i and len(approved) < limit:
                                other_c["jev"] = {"decision": "RUNNER_UP_UNSCREENED", "mode": "4up_runner_up", "choice": f"runner_up_{j + 1}"}
                                approved.append(other_c)
                                if preview_path and len(preview_blobs) < limit:
                                    preview_blobs.append((other_c.get("source", "?"), other_c.get("title", "")[:24], "RUNNER_UP", other_raw))
                        safe_ranked = []  # Best-of-4 satisfied cleanly!

            # Sequential fallback (for locate_subject box calls or when Best-of-4 batch was rejected/small)
            if len(approved) < limit and safe_ranked:
                for idx, c in enumerate(safe_ranked[: max(limit * 2, 8)]):
                    try:
                        raw = fla._http_get(c["url"], timeout=12)
                        tmp_p = Path(td) / f"cand_{idx}.jpg"
                        tmp_p.write_bytes(raw)
                        jv = jev_gate.screen_photo(
                            tmp_p, query=query, narration=narration or query, locate_subject=locate_subject,
                            source_title=c.get("title", ""), source_tags=c.get("tags", ""),
                        )
                        c["jev"] = jv
                        if jv.get("decision") == "AUTO_REJECT":
                            jev_rejected += 1
                            continue
                        approved.append(c)
                        if preview_path and len(preview_blobs) < limit:
                            preview_blobs.append((c.get("source", "?"), c.get("title", "")[:24], jv.get("decision", "?"), raw))
                        if len(approved) >= limit:
                            break
                    except Exception as e:
                        errors.append(f"cand_dl:{c.get('source', '?')}:{str(e)[:80]}")
                        continue
        final_items = approved[:limit]
    else:
        final_items = ranked[:limit]
        if preview_path:
            for c in final_items:
                try:
                    raw = fla._http_get(c["url"], timeout=15)
                    preview_blobs.append((c.get("source", "?"), c.get("title", "")[:24], "NO_JEV", raw))
                except Exception:
                    pass

    if preview_path and preview_blobs:
        cols, tw, th = 3, 480, 270
        rows = (len(preview_blobs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, rows * th), (14, 16, 20))
        dr = ImageDraw.Draw(sheet)
        for i, (src, ttl, tag, blob) in enumerate(preview_blobs):
            try:
                with Image.open(io.BytesIO(blob)) as im:
                    rgb = im.convert("RGB")
                rgb.thumbnail((tw, th), Image.Resampling.LANCZOS)
                gx, gy = (i % cols) * tw, (i // cols) * th
                sheet.paste(rgb, (gx + (tw - rgb.width) // 2, gy + (th - rgb.height) // 2))
                dr.rectangle([gx, gy, gx + 420, gy + 24], fill=(0, 0, 0))
                dr.text((gx + 6, gy + 5), f"{i+1}. [{src}] {tag} | {ttl}", fill=(255, 225, 80))
            except Exception:
                pass
        Path(preview_path).parent.mkdir(parents=True, exist_ok=True)
        sheet.save(preview_path, quality=88)

    return {
        "query": query,
        "cache_hit": cache_hit,
        "jev_active": want_jev,
        "total_fetched": len(raw_cands),
        "dropped_junk": len(dropped_junk),
        "jev_rejected": jev_rejected,
        "source_errors": errors,
        "results": final_items,
        **({"preview": preview_path} if (preview_path and preview_blobs) else {}),
    }


def search_news(query: str, max_records: int = 10, extract_text: bool = False, claim: str = "", no_cache: bool = False) -> dict:
    ck = hashlib.sha256(json.dumps({"news": query, "n": max_records, "ex": extract_text}, sort_keys=True).encode("utf-8")).hexdigest()
    items = None if no_cache else _cache_get(ck, NEWS_TTL)
    err = None
    cache_hit = items is not None
    if items is None:
        items, err = adapter_gdelt(query, max_records=max_records, extract_text=extract_text)
        if items:
            _cache_put(ck, "news", items)
    if claim and items and jev_gate.get_config()["api_key"]:
        pages = [{"id": str(i), "text": f"{it.get('title','')}\n{it.get('excerpt','')}"} for i, it in enumerate(items)]
        tri = jev_gate.triage_proof(claim, pages)
        for it, tr in zip(items, tri):
            it["jev_proof"] = tr
    return {
        "query": query,
        "cache_hit": cache_hit,
        "error": err,
        "results": items or [],
    }


def _source_to_method(src: str) -> str:
    s = (src or "").lower().strip()
    if s == "archive":
        return "archive_pd"
    if s in ("commons", "loc", "pixabay", "pexels", "unsplash"):
        return s
    return s.split(":", 1)[0] or "unknown"


def download_photo_with_receipt(
    candidates: list[dict],
    asset_id: str,
    out_dir: Path,
    min_width: int = 500,
    aspect: str | None = None,
    pick_index: int = 0,
    use_jev: bool | None = None,
) -> dict:
    """Download the chosen candidate into <out_dir>/<id>.<ext> and emit verified .receipt.json + .asset.json."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", asset_id):
        raise ValueError(f"Unsafe asset id: {asset_id!r}")
    out_dir.mkdir(parents=True, exist_ok=True)
    ordered = candidates[pick_index:] + candidates[:pick_index] if (0 <= pick_index < len(candidates)) else candidates
    errors = []
    for cand in ordered:
        method = _source_to_method(cand.get("source", ""))
        if method not in ("commons", "loc", "archive_pd", "pixabay", "pexels", "unsplash"):
            errors.append(f"unsupported_method:{method}")
            continue
        url = str(cand.get("url") or "").strip()
        if not url.startswith("https://"):
            errors.append(f"non_https:{cand.get('source')}")
            continue
        try:
            raw = _http_get_bytes(url, timeout=25)
            with Image.open(io.BytesIO(raw)) as im:
                iw, ih = im.size
                fmt = (im.format or "JPEG").upper()
            if iw < min_width or ih < 240:
                errors.append(f"too_small:{cand.get('source')}:{iw}x{ih}")
                continue
            if aspect == "landscape" and iw / max(1, ih) < 1.15:
                errors.append(f"aspect_not_landscape:{iw}x{ih}")
                continue
            if aspect == "portrait" and iw / max(1, ih) > 1.05:
                errors.append(f"aspect_not_portrait:{iw}x{ih}")
                continue
            ext = ".png" if fmt == "PNG" else (".webp" if fmt == "WEBP" else ".jpg")
            dst = out_dir / f"{asset_id}{ext}"
            dst.write_bytes(raw)
            sha = hashlib.sha256(raw).hexdigest()
            entry = {
                "id": asset_id,
                "file": dst.name,
                "kind": "photo",
                "w": iw,
                "h": ih,
                "kb": round(len(raw) / 1024, 1),
                "title": cand.get("title") or asset_id,
                "artist": cand.get("artist") or "",
                "license": cand.get("license") or "",
                "license_url": cand.get("license_url") or "",
                "source_page": cand.get("source_page") or "",
                "download_url": url,
                "sha256": sha,
            }
            if cand.get("jev"):
                jv = cand["jev"]
                if jv.get("subject_box"):
                    entry["subject_box"] = jv["subject_box"]
                rec_jev = {
                    "decision": jv.get("decision", "GREY_ZONE"),
                    "mode": jv.get("mode", ""),
                    "choice": jv.get("choice", ""),
                    "fits_prob": jv.get("fits_prob"),
                    "metadata_conflict_prob": jv.get("metadata_conflict_prob"),
                    "visual_scale_fit_prob": jv.get("visual_scale_fit_prob"),
                    "quality_score": jv.get("quality_score"),
                }
            else:
                rec_jev = {"decision": "BYPASSED_NO_JEV" if use_jev is False else "GREY_ZONE", "mode": "bypassed" if use_jev is False else "no_jev_data"}
            rec = {"method": method, **entry, "jev": rec_jev}
            (out_dir / f"{asset_id}.receipt.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            (out_dir / f"{asset_id}.asset.json").write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return {"ok": True, "asset": entry, "method": method, "rejected_during_download": errors}
        except Exception as e:
            errors.append(f"{cand.get('source')}:{str(e)[:90]}")
    return {"ok": False, "error": "No downloadable verified candidate", "rejected_during_download": errors}


def main():
    p = argparse.ArgumentParser(description="Unified multi-source media & news hub with junk filter, cache, and optional Jev 1.14")
    sp = p.add_subparsers(dest="cmd", required=True)

    ph = sp.add_parser("photo")
    ph.add_argument("--query", required=True)
    ph.add_argument("--mode", choices=["auto", "historical", "modern"], default="auto")
    ph.add_argument("--sources", default="", help="Override comma-separated sources (default depends on --mode)")
    ph.add_argument("--min-width", type=int, default=500)
    ph.add_argument("--aspect", choices=["landscape", "portrait"])
    ph.add_argument("--limit", type=int, default=6)
    ph.add_argument("--allow-map", action="store_true")
    ph.add_argument("--allow-memorial", action="store_true")
    ph.add_argument("--narration", default="")
    ph.add_argument("--locate", help="Optional subject to locate with Jev 1.14 box primitive")
    ph.add_argument("--no-jev", action="store_true")
    ph.add_argument("--use-jev", action="store_true")
    ph.add_argument("--preview", help="Optional path to save preview_strip.jpg")
    ph.add_argument("--no-cache", action="store_true")
    ph.add_argument("--id", help="Optional asset ID to download top verified candidate + write .receipt.json/.asset.json")
    ph.add_argument("--out-dir", help="Project assets/ dir (required with --id)")
    ph.add_argument("--pick", type=int, default=0, help="0-indexed result to prefer when using --id")

    nw = sp.add_parser("news")
    nw.add_argument("--query", required=True)
    nw.add_argument("--max", type=int, default=10)
    nw.add_argument("--extract", action="store_true", help="Extract clean article excerpts via trafilatura")
    nw.add_argument("--claim", default="", help="Optional claim for Jev proof/contradiction triage")
    nw.add_argument("--no-cache", action="store_true")

    args = p.parse_args()
    if args.cmd == "photo":
        use_jev = False if args.no_jev else (True if args.use_jev else None)
        if args.sources.strip():
            src_list = [s.strip() for s in args.sources.split(",") if s.strip()]
        elif args.mode == "modern":
            src_list = ["pixabay", "pexels", "unsplash", "commons"]
        elif args.mode == "historical":
            src_list = ["commons", "loc", "archive", "openverse"]
        else:
            src_list = ["commons", "pixabay", "pexels", "unsplash", "loc", "archive", "openverse"]
        res = search_photos(
            query=args.query,
            sources=src_list,
            min_width=args.min_width,
            aspect=args.aspect,
            limit=args.limit,
            allow_map=args.allow_map,
            allow_memorial=args.allow_memorial,
            use_jev=use_jev,
            narration=args.narration,
            locate_subject=args.locate,
            preview_path=args.preview,
            no_cache=args.no_cache,
        )
        if args.id:
            if not args.out_dir:
                raise SystemExit("--out-dir is required when --id is specified")
            dl = download_photo_with_receipt(
                res["results"],
                asset_id=args.id,
                out_dir=Path(args.out_dir).resolve(),
                min_width=args.min_width,
                aspect=args.aspect,
                pick_index=args.pick,
                use_jev=use_jev,
            )
            res["download"] = dl
            if not dl["ok"]:
                print(json.dumps(res, indent=2, ensure_ascii=False))
                raise SystemExit(1)
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif args.cmd == "news":
        res = search_news(args.query, max_records=args.max, extract_text=args.extract, claim=args.claim, no_cache=args.no_cache)
        print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
