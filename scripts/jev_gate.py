#!/usr/bin/env python3
"""
Unified TypeSafe AI Jev 1.14 Gatekeeper (`jev_gate.py`) for `editorial-doc-studio`.

Offloads high-volume classification, 4+1 shot routing, junk/mood photo screening,
smart face/subject bounding boxes, PDF/news proof picking, fact contradiction checks,
SFX description pre-filtering, and pre-QA visual triage OUTSIDE the main LLM chat!

Official wire format verified against docs.typesafe.ai/api/system-one, /images, /primitives/box:
  - POST https://api.typesafe.ai/v1/systemone
  - Header: Authorization: Bearer <TYPESAFE_API_KEY>
  - Header (when image/box present): TypeSafe-Danger-Zone-Images: true
  - Image limits: static JPEG/PNG, EXIF-transposed, 280..1568 px per side, 78,400..2,458,624 px total

Safety guarantees:
  - NEVER prints or logs API keys.
  - Strict 3-band confidence routing:
      >= PASS_THRESH (0.70)  -> AUTO_PASS
      <= REJECT_THRESH (0.30) -> AUTO_REJECT
      middle band            -> GREY_ZONE (escalate to Main AI / human eye!)
  - Local SQLite cache (`library/jev_cache.db`): repeat checks cost $0 and <2 ms.
  - Graceful fallback: if TYPESAFE_API_KEY is missing or API fails, returns GREY_ZONE
    with `mode="fallback_no_key"` / `"fallback_error"` so the pipeline never stalls.
  - NEVER use Jev for copyright/license allowlists or exact math/number verification!
"""

import argparse
import base64
import hashlib
import io
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageOps

SKILL_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = SKILL_ROOT / ".env"
CACHE_DB = SKILL_ROOT / "library" / "jev_cache.db"

DEFAULT_URL = "https://api.typesafe.ai/v1/systemone"
DEFAULT_MODEL = "jev-1.14.0"
MIN_SIDE = 280
MAX_SIDE = 1568
MIN_PIXELS = 78400
MAX_PIXELS = 2458624

MOOD_OPTIONS = {
    "somber": "Sad, grieving, reflective, dark history, loss, or quiet solemn moment.",
    "tragedy": "Disaster, severe suffering, war devastation, massacre, or crisis casualties.",
    "famine": "Starvation, food scarcity, drought, extreme poverty, or humanitarian collapse.",
    "partition": "Forced migration, refugees, border division, displaced crowds, or upheaval.",
    "tension": "Suspense, threat, secret investigation, conflict buildup, or urgent warning.",
    "bureaucracy": "Government files, red tape, stamps, licenses, rules, paperwork, or institutions.",
    "proof": "Official document, screenshot evidence, court order, press release, or quote.",
    "economy": "Money, GDP, trade, industry, inflation, banking, markets, or wealth stats.",
    "data": "Numbers, trends, comparisons, charts, timelines, or analytical breakdown.",
    "reveal": "Big turning point, breakthrough, surprise twist, or transformation.",
    "history": "Neutral archival context, past era, historical event, or background scene.",
    "neutral": "Calm factual narration without strong emotional charge.",
}


def load_env(env_path: Path = ENV_PATH) -> dict[str, str]:
    """Load simple KEY=VALUE entries from .env without overriding existing os.environ."""
    loaded = {}
    if not env_path.is_file():
        return loaded
    for raw in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key:
            loaded[key] = val
            if key not in os.environ and val:
                os.environ[key] = val
    return loaded


def get_config() -> dict:
    load_env()
    key = os.environ.get("TYPESAFE_API_KEY", "").strip()
    url = os.environ.get("TYPESAFE_API_URL", "").strip() or DEFAULT_URL
    model = os.environ.get("JEV_MODEL", "").strip() or DEFAULT_MODEL
    try:
        pass_t = float(os.environ.get("JEV_PASS_THRESH", "0.70"))
        rej_t = float(os.environ.get("JEV_REJECT_THRESH", "0.30"))
    except ValueError:
        pass_t, rej_t = 0.70, 0.30
    return {
        "api_key": key,
        "api_url": url,
        "model": model,
        "pass_thresh": max(0.51, min(0.99, pass_t)),
        "reject_thresh": max(0.01, min(0.49, rej_t)),
    }


def _open_cache() -> sqlite3.Connection:
    CACHE_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(CACHE_DB))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS jev_cache (
            cache_key TEXT PRIMARY KEY,
            model TEXT,
            task TEXT,
            response_json TEXT,
            created_at REAL
        )
        """
    )
    return conn


def _cache_get(cache_key: str) -> dict | None:
    try:
        conn = _open_cache()
        try:
            row = conn.execute(
                "SELECT response_json FROM jev_cache WHERE cache_key = ?", (cache_key,)
            ).fetchone()
            return json.loads(row[0]) if row else None
        finally:
            conn.close()
    except Exception:
        return None


def _cache_put(cache_key: str, model: str, task: str, resp: dict):
    try:
        conn = _open_cache()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO jev_cache(cache_key, model, task, response_json, created_at) VALUES (?,?,?,?,?)",
                (cache_key, model, task, json.dumps(resp, ensure_ascii=False), time.time()),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def prepare_image_b64(image_path: str | Path, max_side: int | None = None) -> tuple[dict, dict, str]:
    """
    EXIF-orient, resize/pad strictly into TypeSafe limits (280..1568 px, 78.4k..2.45M px),
    and return (asset_dict, transform_meta_for_box_unpad, file_sha256).
    Pass `max_side=768` for low-cost screening when high-res `box` coords aren't needed.
    """
    p = Path(image_path)
    raw_bytes = p.read_bytes()
    img_sha = hashlib.sha256(raw_bytes).hexdigest()
    with Image.open(io.BytesIO(raw_bytes)) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGB")
    orig_w, orig_h = im.size

    cap_side = max(MIN_SIDE, min(MAX_SIDE, int(max_side))) if max_side else MAX_SIDE
    # Scale down if any side exceeds cap_side
    scale = min(1.0, cap_side / max(orig_w, orig_h))
    nw, nh = max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))
    # Scale up slightly if both sides are small enough and area < MIN_PIXELS
    if max(nw, nh) < MIN_SIDE:
        up = MIN_SIDE / max(nw, nh)
        nw, nh = int(round(nw * up)), int(round(nh * up))
    if (nw, nh) != (orig_w, orig_h):
        im = im.resize((nw, nh), Image.Resampling.LANCZOS)

    # Pad onto dark neutral canvas if an extreme aspect ratio leaves one side < MIN_SIDE
    pad_x = pad_y = 0
    cw, ch = nw, nh
    if cw < MIN_SIDE:
        pad_x = (MIN_SIDE - cw) // 2
        cw = MIN_SIDE
    if ch < MIN_SIDE:
        pad_y = (MIN_SIDE - ch) // 2
        ch = MIN_SIDE
    if cw * ch < MIN_PIXELS:
        target_side = max(cw, ch, MIN_SIDE)
        if cw < target_side:
            pad_x += (target_side - cw) // 2
            cw = target_side
        if ch < target_side:
            pad_y += (target_side - ch) // 2
            ch = target_side
    if cw > MAX_SIDE or ch > MAX_SIDE:
        # Clamp safely while keeping min side >= MIN_SIDE
        s2 = MAX_SIDE / max(cw, ch)
        nw, nh = max(MIN_SIDE, int(round(nw * s2))), max(MIN_SIDE, int(round(nh * s2)))
        im = im.resize((nw, nh), Image.Resampling.LANCZOS)
        cw, ch, pad_x, pad_y = nw, nh, 0, 0
    if (cw, ch) != (nw, nh):
        canvas = Image.new("RGB", (cw, ch), (18, 20, 24))
        canvas.paste(im, (pad_x, pad_y))
        im = canvas

    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    asset = {"type": "image", "format": "jpeg", "data_base64": b64}
    meta = {
        "orig_w": orig_w, "orig_h": orig_h,
        "sent_w": cw, "sent_h": ch,
        "content_w": nw, "content_h": nh,
        "pad_x": pad_x, "pad_y": pad_y,
    }
    return asset, meta, img_sha


def unpad_box_to_pixels(box: dict, meta: dict) -> dict:
    """Convert normalized Jev box (0..1 on padded/resized canvas) back to original image pixels."""
    sx = meta["sent_w"]
    sy = meta["sent_h"]
    x0 = max(0.0, float(box["left"]) * sx - meta["pad_x"])
    y0 = max(0.0, float(box["top"]) * sy - meta["pad_y"])
    x1 = min(meta["content_w"], float(box["right"]) * sx - meta["pad_x"])
    y1 = min(meta["content_h"], float(box["bottom"]) * sy - meta["pad_y"])
    rx = meta["orig_w"] / max(1, meta["content_w"])
    ry = meta["orig_h"] / max(1, meta["content_h"])
    px0, py0 = int(round(x0 * rx)), int(round(y0 * ry))
    px1, py1 = int(round(x1 * rx)), int(round(y1 * ry))
    return {
        "x": px0, "y": py0,
        "w": max(1, px1 - px0), "h": max(1, py1 - py0),
        "norm": {
            "left": round(px0 / max(1, meta["orig_w"]), 4),
            "top": round(py0 / max(1, meta["orig_h"]), 4),
            "right": round(px1 / max(1, meta["orig_w"]), 4),
            "bottom": round(py1 / max(1, meta["orig_h"]), 4),
        },
    }


def _call_systemone(
    state,
    questions: dict,
    assets: dict | None = None,
    has_images_or_box: bool = False,
    task: str = "generic",
    cache_sig: str | None = None,
    timeout: int = 25,
) -> dict:
    cfg = get_config()
    if not cfg["api_key"]:
        return {"ok": False, "mode": "fallback_no_key", "reason": "TYPESAFE_API_KEY not set in .env"}

    sig_payload = cache_sig if cache_sig is not None else json.dumps({"s": state, "q": questions}, sort_keys=True, ensure_ascii=False)
    cache_key = hashlib.sha256(f"{cfg['model']}|{task}|{sig_payload}".encode("utf-8")).hexdigest()
    cached = _cache_get(cache_key)
    if cached is not None:
        return {"ok": True, "mode": "jev_cache", "model": cached.get("model", cfg["model"]), "answers": cached["answers"], "usage": cached.get("usage", {})}

    body = {"model": cfg["model"], "state": state, "questions": questions}
    if assets:
        body["assets"] = assets
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "Content-Type": "application/json",
    }
    if has_images_or_box or assets:
        headers["TypeSafe-Danger-Zone-Images"] = "true"

    req = urllib.request.Request(
        cfg["api_url"],
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    last_err = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if "answers" not in data:
                return {"ok": False, "mode": "fallback_error", "reason": "Missing 'answers' in Jev response"}
            _cache_put(cache_key, data.get("model", cfg["model"]), task, data)
            return {
                "ok": True,
                "mode": "jev_live",
                "model": data.get("model", cfg["model"]),
                "answers": data["answers"],
                "usage": data.get("usage", {}),
            }
        except urllib.error.HTTPError as e:
            msg = ""
            try:
                msg = e.read().decode("utf-8", errors="ignore")[:220]
            except Exception:
                pass
            last_err = f"HTTP {e.code}: {msg}"
            if e.code in (429, 500, 502, 503, 504) and attempt == 0:
                time.sleep(1.2)
                continue
            break
        except Exception as e:
            last_err = str(e)
            if attempt == 0:
                time.sleep(0.8)
                continue
            break
    return {"ok": False, "mode": "fallback_error", "reason": last_err or "unknown error"}


def _band(prob: float, pass_t: float, rej_t: float) -> str:
    if prob >= pass_t:
        return "AUTO_PASS"
    if prob <= rej_t:
        return "AUTO_REJECT"
    return "GREY_ZONE"


def screen_photo(
    image_path: str | Path,
    query: str,
    narration: str = "",
    choices: dict[str, str] | None = None,
    locate_subject: str | None = None,
    max_side: int | None = None,
) -> dict:
    """
    4+1 photo screening + parallel fit/quality/box in ONE Jev call.
    Always appends a `none_or_bad` escape option to prevent forced wrong picks!
    """
    cfg = get_config()
    if not cfg["api_key"]:
        return {
            "ok": False,
            "mode": "fallback_no_key",
            "decision": "GREY_ZONE",
            "reason": "TYPESAFE_API_KEY blank in .env — using free local fallback",
        }
    effective_max_side = max_side if max_side is not None else (MAX_SIDE if locate_subject else 768)
    asset, meta, img_sha = prepare_image_b64(image_path, max_side=effective_max_side)
    # Deterministic state ref key for cache stability
    ref_token = "IMG_CANDIDATE_01"
    state = {
        ref_token: ref_token,
        "requested_subject": query,
        "narration_line": narration or query,
    }
    assets = {ref_token: asset}

    criteria = dict(choices) if choices else {
        "exact_subject": f"Clear real photograph directly depicting: {query}",
        "contextual_scene": f"Useful real historical or editorial scene closely supporting: {query}",
        "generic_background": "Clean real photograph usable only as a loose ambient backdrop.",
        "map_chart_or_collage": "Map, diagram, chart, infographic, newspaper clipping collage, or multi-panel montage.",
    }
    criteria["none_or_bad"] = (
        "Wrong person/event, funeral/corpse/grave when not asked, logo, stamp, coin, watermark, "
        "blurry/corrupted image, modern meme, or unrelated photo."
    )
    questions = {
        "match": {
            "type": "choice",
            "instructions": f"Which single category best describes the image `{ref_token}` relative to `requested_subject` and `narration_line`?",
            "criteria": criteria,
        },
        "fits_narration": {
            "type": "noul",
            "instructions": f"Is image `{ref_token}` factually and emotionally appropriate for a serious documentary showing `narration_line` (NOT a funeral/collage/wrong era/unrelated joke)?",
        },
        "visual_quality": {
            "type": "score",
            "instructions": f"Rate the editorial documentary visual quality of `{ref_token}` (sharpness, clean framing, natural photo, no clutter/watermarks).",
            "criteria": [
                "Unusable: watermarked, severely blurry, collage, logo, or broken",
                "Poor: weak framing, distracting text overlays, or low clarity",
                "Usable: acceptable archival or contextual photo with minor flaws",
                "Strong: crisp, well-framed editorial documentary photograph",
                "Hero-grade: iconic, razor-sharp, museum/magazine quality",
            ],
        },
    }
    if locate_subject:
        questions["subject_box"] = {
            "type": "box",
            "instructions": f"Locate {locate_subject} in `{ref_token}`.",
        }

    # Include query/narration/choices/locate_subject/size + image SHA in cache key (independent of UUID)
    cache_sig = json.dumps(
        {"img_sha": img_sha, "q": query, "n": narration, "c": choices or {}, "loc": locate_subject or "", "ms": effective_max_side},
        sort_keys=True, ensure_ascii=False,
    )
    res = _call_systemone(state, questions, assets=assets, has_images_or_box=True, task="screen_photo", cache_sig=cache_sig)
    if not res["ok"]:
        return {"ok": False, "mode": res["mode"], "decision": "GREY_ZONE", "reason": res["reason"]}

    ans = res["answers"]
    m = ans["match"]
    fit_p = float(ans["fits_narration"]["noul"])
    qual = float(ans["visual_quality"]["score"])
    pick = m["choice"]
    pick_conf = float(m["confidence"])

    # Combine match + fit safety into strict 3-band decision.
    # Keep vintage/archival photos out of AUTO_REJECT when Jev identifies the right subject (send low-quality matches to GREY_ZONE!).
    if (pick == "none_or_bad" and pick_conf >= cfg["pass_thresh"]) or fit_p <= cfg["reject_thresh"] or qual < 0.7:
        decision = "AUTO_REJECT"
    elif pick == "map_chart_or_collage" and pick_conf >= cfg["pass_thresh"]:
        decision = "AUTO_REJECT"
    elif pick != "none_or_bad" and fit_p >= cfg["pass_thresh"] and qual >= 2.0:
        decision = "AUTO_PASS"
    else:
        decision = "GREY_ZONE"

    out = {
        "ok": True,
        "mode": res["mode"],
        "model": res["model"],
        "decision": decision,
        "choice": pick,
        "choice_confidence": round(pick_conf, 3),
        "fits_prob": round(fit_p, 3),
        "quality_score": round(qual, 2),
        "usage": res.get("usage", {}),
    }
    if "subject_box" in ans and ans["subject_box"].get("box"):
        out["subject_box"] = unpad_box_to_pixels(ans["subject_box"]["box"], meta)
        out["subject_box_confidence"] = round(float(ans["subject_box"].get("confidence", 0.0)), 3)
    return out


def route_photos(image_paths: list[str | Path], shot_options: dict[str, str], narration_hint: str = "") -> list[dict]:
    """Batch 4+1 router: assigns each image to the right shot ID or `none_or_bad`."""
    results = []
    for ip in image_paths:
        r = screen_photo(
            ip,
            query=narration_hint or " / ".join(shot_options.keys()),
            narration=narration_hint,
            choices=shot_options,
        )
        r["file"] = str(ip)
        results.append(r)
    return results


def triage_proof(claim: str, pages: list[dict]) -> list[dict]:
    """
    Evaluate candidate news articles or PDF pages against a narration claim.
    Each item in `pages`: {"id": str, "text": str}.
    Returns stance (`SUPPORTED` | `CONTRADICTED` | `PARTIAL` | `UNRELATED`) + confidence + band.
    """
    cfg = get_config()
    out = []
    for pg in pages:
        pid = str(pg.get("id", "?"))
        text = str(pg.get("text", ""))[:12000]
        if not cfg["api_key"]:
            out.append({"id": pid, "ok": False, "mode": "fallback_no_key", "decision": "GREY_ZONE"})
            continue
        state = {"claim": claim, "source_excerpt": text}
        questions = {
            "stance": {
                "type": "choice",
                "instructions": "How does `source_excerpt` relate to the factual claim in `claim`?",
                "criteria": {
                    "SUPPORTED": "Directly verifies or confirms the key facts in `claim`.",
                    "PARTIAL": "Mentions related context or some numbers, but does not fully verify `claim`.",
                    "CONTRADICTED": "Directly disagrees with, disproves, or states opposite facts to `claim`.",
                    "UNRELATED": "Does not discuss the topic of `claim`.",
                },
            },
            "proof_strength": {
                "type": "score",
                "instructions": "How authoritative and quotable is `source_excerpt` as on-screen documentary proof for `claim`?",
                "criteria": [
                    "No proof value",
                    "Vague mention only",
                    "Useful background reference",
                    "Strong direct quote or data",
                    "Exact decisive primary evidence",
                ],
            },
        }
        res = _call_systemone(state, questions, task="triage_proof")
        if not res["ok"]:
            out.append({"id": pid, "ok": False, "mode": res["mode"], "decision": "GREY_ZONE", "reason": res["reason"]})
            continue
        st = res["answers"]["stance"]
        ps = float(res["answers"]["proof_strength"]["score"])
        conf = float(st["confidence"])
        if st["choice"] == "SUPPORTED" and conf >= cfg["pass_thresh"] and ps >= 2.2:
            dec = "AUTO_PASS"
        elif st["choice"] == "UNRELATED" and conf >= cfg["pass_thresh"]:
            dec = "AUTO_REJECT"
        else:
            dec = "GREY_ZONE"
        out.append({
            "id": pid,
            "ok": True,
            "mode": res["mode"],
            "stance": st["choice"],
            "confidence": round(conf, 3),
            "proof_strength": round(ps, 2),
            "decision": dec,
        })
    return out


def tag_mood(narration_text: str) -> dict:
    """Auto-tag a shot's emotional mood for Phase 2 `[MOOD_CLASH]` protection."""
    cfg = get_config()
    if not cfg["api_key"]:
        return {"ok": False, "mode": "fallback_no_key", "mood": "neutral", "confidence": 0.0}
    state = {"narration": narration_text}
    questions = {
        "mood": {
            "type": "choice",
            "instructions": "Which single documentary mood best fits `narration`?",
            "criteria": MOOD_OPTIONS,
        }
    }
    res = _call_systemone(state, questions, task="tag_mood")
    if not res["ok"]:
        return {"ok": False, "mode": res["mode"], "mood": "neutral", "confidence": 0.0, "reason": res["reason"]}
    ans = res["answers"]["mood"]
    return {
        "ok": True,
        "mode": res["mode"],
        "mood": ans["choice"],
        "confidence": round(float(ans["confidence"]), 3),
    }


def screen_sfx_text(query: str, title: str, tags: str = "") -> dict:
    """Filter 20% on-demand SFX candidates: realistic documentary foley vs cartoon/arcade/music."""
    cfg = get_config()
    if not cfg["api_key"]:
        return {"ok": False, "mode": "fallback_no_key", "decision": "GREY_ZONE"}
    state = {"requested_sfx": query, "candidate_title": title, "candidate_tags": tags}
    questions = {
        "is_real_foley": {
            "type": "noul",
            "instructions": "Does this sound appear to be realistic documentary foley/ambience matching `requested_sfx`, NOT cartoon/arcade/UI beep/music?",
        }
    }
    res = _call_systemone(state, questions, task="screen_sfx")
    if not res["ok"]:
        return {"ok": False, "mode": res["mode"], "decision": "GREY_ZONE", "reason": res["reason"]}
    p = float(res["answers"]["is_real_foley"]["noul"])
    return {
        "ok": True,
        "mode": res["mode"],
        "real_foley_prob": round(p, 3),
        "decision": _band(p, cfg["pass_thresh"], cfg["reject_thresh"]),
    }


def triage_qa_frame(image_path: str | Path, expected_desc: str = "") -> dict:
    """Pre-screen QA sheet frames so main Vision AI only inspects flagged/grey-zone frames."""
    cfg = get_config()
    if not cfg["api_key"]:
        return {"ok": False, "mode": "fallback_no_key", "decision": "GREY_ZONE"}
    asset, _, img_sha = prepare_image_b64(image_path)
    ref = "QA_FRAME_01"
    state = {ref: ref, "expected": expected_desc or "Clean readable 16:9 documentary frame"}
    questions = {
        "clean": {
            "type": "noul",
            "instructions": f"Is `{ref}` a clean, visually readable documentary frame matching `expected` with NO obvious cutoff text, overlapping labels, blank area, or weird broken layout?",
        },
        "issue_type": {
            "type": "choice",
            "instructions": f"If anything looks wrong in `{ref}`, pick the single clearest issue.",
            "criteria": {
                "clean_ok": "Looks clean, sharp, balanced, and broadcast-ready.",
                "text_overlap_or_cut": "Text overlaps another text/object or gets clipped at frame edges.",
                "bad_crop_or_face_cut": "Person's face or main subject is awkwardly cropped or blocked.",
                "blank_or_low_quality": "Mostly blank, broken image, stretched, severely blurry, or corrupted.",
                "wrong_visual_or_off_topic": "Photo, era, mood, or map highlight does not match `expected`.",
                "low_contrast_or_unreadable": "Text is too tiny or lacks contrast against the background (hard to read).",
                "broken_highlight_or_alignment": "Yellow highlighter misses the target line, arrow/pin points wrongly, or card is misaligned.",
                "subtitle_collision_or_broken_text": "Graphic/label crashes into bottom subtitle area or Hindi/Devanagari letters render broken.",
                "cluttered_or_watermark": "Visible watermark/logo, black shake-edge leak, or overly crowded messy layout.",
            },
        },
    }
    cache_sig = json.dumps({"img_sha": img_sha, "exp": expected_desc}, sort_keys=True)
    res = _call_systemone(state, questions, assets={ref: asset}, has_images_or_box=True, task="qa_frame", cache_sig=cache_sig)
    if not res["ok"]:
        return {"ok": False, "mode": res["mode"], "decision": "GREY_ZONE", "reason": res["reason"]}
    clean_p = float(res["answers"]["clean"]["noul"])
    iss = res["answers"]["issue_type"]
    if clean_p >= cfg["pass_thresh"] and iss["choice"] == "clean_ok":
        dec = "AUTO_PASS"
    elif clean_p <= cfg["reject_thresh"] or (iss["choice"] != "clean_ok" and float(iss["confidence"]) >= cfg["pass_thresh"]):
        dec = "AUTO_REJECT"
    else:
        dec = "GREY_ZONE"
    return {
        "ok": True,
        "mode": res["mode"],
        "decision": dec,
        "clean_prob": round(clean_p, 3),
        "issue_type": iss["choice"],
        "issue_confidence": round(float(iss["confidence"]), 3),
    }


def screen_video_frames(
    frame_paths: list[str | Path],
    query: str,
    narration: str = "",
    max_side: int = 768,
) -> dict:
    """
    Screen 3 extracted video keyframes (15%, 50%, 85%) via Jev 1.14 at lightweight `max_side=768`.
    Strict clip-level rule:
      - ANY frame AUTO_REJECT -> whole clip AUTO_REJECT (catches mid-clip watermark/wrong scene/cartoon)
      - ALL frames AUTO_PASS  -> whole clip AUTO_PASS
      - Otherwise             -> GREY_ZONE (review 3-frame contact strip!)
    """
    cfg = get_config()
    if not cfg["api_key"]:
        return {"ok": False, "mode": "fallback_no_key", "decision": "GREY_ZONE", "frames": []}
    if not frame_paths:
        return {"ok": False, "mode": "no_frames", "decision": "GREY_ZONE", "frames": []}
    frame_results = []
    for fp in frame_paths:
        r = screen_photo(
            fp,
            query=query,
            narration=narration or query,
            max_side=max_side,
        )
        r["frame"] = Path(fp).name
        frame_results.append(r)
    decs = [r.get("decision", "GREY_ZONE") for r in frame_results]
    if any(d == "AUTO_REJECT" for d in decs):
        final_dec = "AUTO_REJECT"
    elif all(d == "AUTO_PASS" for d in decs):
        final_dec = "AUTO_PASS"
    else:
        final_dec = "GREY_ZONE"
    scores = [float(r["quality_score"]) for r in frame_results if "quality_score" in r]
    fits = [float(r["fits_prob"]) for r in frame_results if "fits_prob" in r]
    return {
        "ok": all(r.get("ok") for r in frame_results),
        "mode": frame_results[0].get("mode", "jev_live"),
        "decision": final_dec,
        "min_fit_prob": round(min(fits), 3) if fits else 0.0,
        "avg_quality": round(sum(scores) / len(scores), 2) if scores else 0.0,
        "frames": frame_results,
    }


VISUAL_TYPE_OPTIONS = {
    "moving_video": "Action, movement, atmosphere, industry, traffic, crowd, city energy, rocket launch, or real-time mood B-roll.",
    "archival_photo": "Specific historical person/leader, exact past year/event (e.g. 1947/1949/1979), portrait, or authentic vintage moment.",
    "proof_screenshot": "Law, rule, government policy, official approval count, report quote, court order, or factual claim needing on-screen document proof.",
    "data_chart": "Numbers, currency figures, percentages, ratios (e.g. 5.3x gap), multi-year growth/decline, GDP, inflation, debt, or quantitative comparison.",
    "animated_map": "Geography, countries, borders, trade routes, migration paths, spatial distances, or regional spread.",
}

SOURCE_HINT_OPTIONS = {
    "pixabay_video": "Modern generic moving B-roll (city, traffic, office, money, factory, crowd, sky).",
    "archive_newsreel": "Vintage black-and-white historical reel (1920s-1980s war, industry, politics, newsreel).",
    "nasa_video": "Space, Earth from orbit, rockets, satellites, or scientific visualization video.",
    "commons_photo": "Named historic leader, real past event, landmark, museum/archival photograph.",
    "pixabay_photo": "Modern generic editorial still photograph (office, laptop, road, finance).",
    "api_data_chart": "World Bank / Our World in Data / IMF time-series dataset for charts or counters.",
    "pdf_or_portal": "Official PDF, Supreme Court, PIB, PRS, RBI, IMF report, Wayback, or Wikipedia proof page.",
    "map_engine": "Bundled Natural Earth + official DataMeet India animated vector map.",
}


def audit_shot_plan(plan: dict) -> dict:
    """
    BLIND Independent Critic for `shot_plan.json` (Director -> Jev -> Disputed-Only Loop):
    Hides Main AI's `chosen_type` / `source_hint` / `mood` from Jev so there is ZERO anchoring bias!
    Compares Jev's blind vote vs Main AI's choice in Python:
      - AUTO_LOCKED: AI == Jev AND confidence >= pass_thresh
      - DISPUTED:    AI != Jev OR confidence < pass_thresh (escalate ONLY these to Main AI!)
    """
    cfg = get_config()
    shots = plan.get("shots") or []
    locked = []
    disputed = []
    mode_used = "fallback_no_key" if not cfg["api_key"] else "jev_live"

    for idx, sh in enumerate(shots):
        sid = str(sh.get("id") or f"s{idx + 1:02d}")
        narration = str(sh.get("narration") or "").strip()
        gloss = str(sh.get("english_gloss") or "").strip()
        era = str(sh.get("era") or "").strip()
        ai_type = str(sh.get("chosen_type") or "").strip()
        ai_source = str(sh.get("source_hint") or "").strip()
        ai_mood = str(sh.get("mood") or "").strip()

        if not cfg["api_key"]:
            disputed.append({
                "id": sid, "t": sh.get("t"), "end": sh.get("end"), "narration": narration,
                "ai_choice": ai_type, "ai_source": ai_source,
                "status": "GREY_ZONE", "reason": "TYPESAFE_API_KEY blank — manual/fallback review",
            })
            continue

        # STRICTLY BLIND: do NOT include chosen_type / source_hint / mood / reason inside state!
        state = {"narration_line": narration}
        if gloss:
            state["english_gloss"] = gloss
        if era:
            state["era_hint"] = era
        line_ref = "`english_gloss` (translating `narration_line`)" if gloss else "`narration_line`"
        questions = {
            "best_visual": {
                "type": "choice",
                "instructions": f"Which single visual format communicates {line_ref} most clearly and authoritatively in a serious documentary?",
                "criteria": VISUAL_TYPE_OPTIONS,
            },
            "best_source": {
                "type": "choice",
                "instructions": f"Which source category best supplies the asset for {line_ref}?",
                "criteria": SOURCE_HINT_OPTIONS,
            },
            "mood": {
                "type": "choice",
                "instructions": f"Which single documentary mood best fits {line_ref}?",
                "criteria": MOOD_OPTIONS,
            },
        }
        res = _call_systemone(state, questions, task="audit_plan")
        if not res["ok"]:
            mode_used = res["mode"]
            disputed.append({
                "id": sid, "t": sh.get("t"), "end": sh.get("end"), "narration": narration,
                "ai_choice": ai_type, "ai_source": ai_source,
                "status": "GREY_ZONE", "reason": res.get("reason", "jev_error"),
            })
            continue

        mode_used = res["mode"]
        bv = res["answers"]["best_visual"]
        bs = res["answers"]["best_source"]
        md = res["answers"]["mood"]
        jev_type = bv["choice"]
        jev_conf = float(bv["confidence"])
        jev_source = bs["choice"]
        jev_mood = md["choice"]

        if ai_type == jev_type and jev_conf >= cfg["pass_thresh"]:
            locked.append({
                "id": sid, "t": sh.get("t"), "end": sh.get("end"),
                "chosen_type": ai_type,
                "source_hint": ai_source or jev_source,
                "mood": ai_mood or jev_mood,
                "jev_mood": jev_mood,
                "jev_conf": round(jev_conf, 3),
                "status": "AUTO_LOCKED",
            })
        else:
            why = "type_mismatch" if ai_type != jev_type else f"low_confidence({jev_conf:.2f})"
            disputed.append({
                "id": sid, "t": sh.get("t"), "end": sh.get("end"),
                "narration": narration,
                "ai_choice": ai_type,
                "ai_source": ai_source,
                "jev_choice": jev_type,
                "jev_conf": round(jev_conf, 3),
                "jev_source": jev_source,
                "jev_mood": jev_mood,
                "status": "DISPUTED",
                "reason": why,
            })

    return {
        "mode": mode_used,
        "total_shots": len(shots),
        "auto_locked_count": len(locked),
        "disputed_count": len(disputed),
        "locked": locked,
        "disputed": disputed,
    }


def main():
    p = argparse.ArgumentParser(description="TypeSafe AI Jev 1.14 external decision gatekeeper")
    sp = p.add_subparsers(dest="cmd", required=True)

    sp.add_parser("status", help="Show whether TYPESAFE_API_KEY is configured (never prints secret)")

    sc = sp.add_parser("screen-photo", help="4+1 photo relevance/mood/quality/box screening")
    sc.add_argument("--image", required=True)
    sc.add_argument("--query", required=True)
    sc.add_argument("--narration", default="")
    sc.add_argument("--choices-json", help="Optional JSON dict {option_id: description}")
    sc.add_argument("--locate", help="Optional subject to locate with Jev 1.14 box primitive")

    rt = sp.add_parser("route-photos", help="Batch 4+1 router across multiple images")
    rt.add_argument("--images", nargs="+", required=True)
    rt.add_argument("--options-json", required=True, help="JSON dict {shot_id: description}")
    rt.add_argument("--narration", default="")

    tp = sp.add_parser("triage-proof", help="Check claim vs candidate pages/excerpts JSON")
    tp.add_argument("--claim", required=True)
    tp.add_argument("--pages-json", required=True, help="Path to JSON list [{id, text}]")

    md = sp.add_parser("tag-mood", help="Auto-tag narration line mood")
    md.add_argument("--text", required=True)

    qa = sp.add_parser("qa-frame", help="Pre-triage a single rendered QA frame")
    qa.add_argument("--image", required=True)
    qa.add_argument("--expected", default="")

    ap = sp.add_parser("audit-plan", help="Blind Jev critic over shot_plan.json -> returns AUTO_LOCKED + DISPUTED only")
    ap.add_argument("--plan", required=True, help="Path to shot_plan.json")
    ap.add_argument("--out", help="Optional output JSON report path")

    args = p.parse_args()
    if args.cmd == "status":
        cfg = get_config()
        cached_n = 0
        if CACHE_DB.is_file():
            try:
                c = _open_cache()
                cached_n = int(c.execute("SELECT COUNT(*) FROM jev_cache").fetchone()[0])
                c.close()
            except Exception:
                pass
        print(json.dumps({
            "configured": bool(cfg["api_key"]),
            "provider": "typesafe_api",
            "api_url": cfg["api_url"],
            "model": cfg["model"],
            "pass_thresh": cfg["pass_thresh"],
            "reject_thresh": cfg["reject_thresh"],
            "env_file": str(ENV_PATH),
            "cache_entries": cached_n,
        }, indent=2))
    elif args.cmd == "screen-photo":
        choices = json.loads(args.choices_json) if args.choices_json else None
        print(json.dumps(screen_photo(args.image, args.query, args.narration, choices, args.locate), indent=2, ensure_ascii=False))
    elif args.cmd == "route-photos":
        opts = json.loads(args.options_json)
        print(json.dumps(route_photos(args.images, opts, args.narration), indent=2, ensure_ascii=False))
    elif args.cmd == "triage-proof":
        pages = json.loads(Path(args.pages_json).read_text(encoding="utf-8-sig"))
        print(json.dumps(triage_proof(args.claim, pages), indent=2, ensure_ascii=False))
    elif args.cmd == "tag-mood":
        print(json.dumps(tag_mood(args.text), indent=2, ensure_ascii=False))
    elif args.cmd == "qa-frame":
        print(json.dumps(triage_qa_frame(args.image, args.expected), indent=2, ensure_ascii=False))
    elif args.cmd == "audit-plan":
        plan_data = json.loads(Path(args.plan).read_text(encoding="utf-8-sig"))
        rep = audit_shot_plan(plan_data)
        if args.out:
            out_p = Path(args.out).resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(rep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({
            "mode": rep["mode"],
            "total_shots": rep["total_shots"],
            "auto_locked_count": rep["auto_locked_count"],
            "disputed_count": rep["disputed_count"],
            "disputed": rep["disputed"],
        }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
