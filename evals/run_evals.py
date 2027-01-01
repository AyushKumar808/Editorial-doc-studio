#!/usr/bin/env python3
"""
Skill-Level Benchmark & Anti-Lazy Trap Evaluator (`evals/run_evals.py`).

Run after ANY edit to SKILL.md, scripts/doc_engine.js, scripts/jev_gate.py,
pipeline.py, or production_rules.json! Produces a 0-100 JSON Scorecard covering:
  1. Contract & Anti-Lazy Trap Integrity (40 pts) — 4 adversarial traps MUST FAIL cleanly!
  2. Visual Craft & Zero-Box Standards (30 pts)   — safe margins, defaults, junk filter
  3. Anti-Hang & Efficiency Guards (15 pts)       — 1080p-first, stall abort, cache-first, 4-up Jev
  4. Audio Mastering & Pacing Craft (15 pts)      — adaptive EQ/de-ess, BGM norm, mid-word blocker
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
for p in (str(SKILL_ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import fetch_licensed_video  # noqa: E402
import jev_gate  # noqa: E402
import media_hub  # noqa: E402
import mix_real_audio  # noqa: E402
import pace_voice  # noqa: E402
from studio import editorial  # noqa: E402


def _check(name: str, pts: int, fn) -> dict:
    try:
        detail = fn()
        return {"name": name, "passed": True, "score": pts, "max": pts, "detail": str(detail or "ok")}
    except Exception as exc:
        return {"name": name, "passed": False, "score": 0, "max": pts, "detail": str(exc)}


def trap_wiki_spam_blocked():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "editorial.json").write_text(json.dumps({"requirements": {"proof": True}}), encoding="utf-8")
        (p / "storyboard_spine.json").write_text(json.dumps({"genre": "documentary"}), encoding="utf-8")
        (p / "work" / "ch00").mkdir(parents=True)
        shots = [
            {"t": 0.0, "end": 10.0, "chapter": "ch00", "kind": "screenshot", "media_ids": ["s1"]},
            {"t": 10.0, "end": 20.0, "chapter": "ch00", "kind": "screenshot", "media_ids": ["s2"]},
            {"t": 20.0, "end": 40.0, "chapter": "ch00", "kind": "photo", "media_ids": ["p1"]},
        ]
        (p / "work" / "ch00" / "timeline_ch00.json").write_text(json.dumps({"chapter": "ch00", "mode": "body", "start": 0.0, "end": 40.0, "shots": shots}), encoding="utf-8")
        media = {"s1": {"kind": "screenshot"}, "s2": {"kind": "screenshot"}, "p1": {"kind": "photo"}}
        try:
            editorial.coverage(p, shots, media, {})
        except Exception as e:
            if "Proof screenshot spam" in str(e):
                return "50% wiki spam hard-blocked"
            raise
        raise AssertionError("50% Wikipedia spam was NOT blocked!")


def trap_bypassed_jev_and_vietnam_port_blocked():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "assets").mkdir()
        (p / "work" / "ch00").mkdir(parents=True)
        data = b"x"
        sha = hashlib.sha256(data).hexdigest()
        (p / "assets" / "vid_china_port.mp4").write_bytes(data)
        (p / "assets" / "vid_china_port.receipt.json").write_text(json.dumps({
            "id": "vid_china_port", "kind": "video", "method": "pixabay_video", "file": "vid_china_port.mp4",
            "source_page": "https://pixabay.com/videos/id-1/", "title": "Vietnam Da-Nang port",
            "artist": "User (via Pixabay)", "license": "Pixabay Content License", "sha256": sha,
            "jev": {"decision": "BYPASSED_NO_JEV"},
        }), encoding="utf-8")
        (p / "work" / "ch00" / "manifest_ch00.json").write_text(json.dumps({"assets": [{
            "id": "vid_china_port", "kind": "video", "file": "vid_china_port.mp4",
            "source_page": "https://pixabay.com/videos/id-1/", "sha256": sha,
            "title": "Vietnam Da-Nang port", "artist": "User (via Pixabay)", "license": "Pixabay Content License",
        }]}), encoding="utf-8")
        (p / "work" / "ch00" / "timeline_ch00.json").write_text(json.dumps({"chapter": "ch00", "mode": "body", "start": 0.0, "end": 6.0, "shots": [{"t": 0.0, "end": 6.0, "kind": "video", "media_ids": ["vid_china_port"], "layout": "a"}]}), encoding="utf-8")
        with patch.object(editorial, "verify_asset"):
            try:
                editorial.assets_gate(p, {})
            except Exception as e:
                if "BYPASSED_NO_JEV" in str(e):
                    return "BYPASSED_NO_JEV hard-blocked"
                raise
            raise AssertionError("BYPASSED_NO_JEV was NOT blocked!")


def trap_host_spoof_blocked():
    if editorial.host_matches("evilpixabay.com", "pixabay.com"):
        raise AssertionError("evilpixabay.com spoof passed host_matches!")
    if not editorial.host_matches("cdn.pixabay.com", "pixabay.com"):
        raise AssertionError("cdn.pixabay.com legitimately rejected!")
    return "evilpixabay.com blocked, cdn.pixabay.com allowed"


def trap_country_mismatch_zero_cost():
    c = jev_gate.check_metadata_conflict("China factory port", "", "Vietnam Da-Nang Tien-Sa-Port", "vietnam")
    if not c or c["code"] != "COUNTRY_MISMATCH":
        raise AssertionError(f"Expected COUNTRY_MISMATCH, got {c}")
    return "$0 COUNTRY_MISMATCH caught"


def check_visual_safe_margin_and_zero_box():
    de = (SKILL_ROOT / "scripts" / "doc_engine.js").read_text(encoding="utf-8")
    if "ctx.fillRect(96, 56, 52, 4)" in de or "162, 58," in de:
        raise AssertionError("drawEditorialProof kicker still above safe.top (y=56/58)!")
    for sym in ("drawSplitDossier", "drawBareTitle", "drawEditorialProof", "drawFlatBarChart", "drawCornerCitation", "drawMinimalLowerThird"):
        if f"export function {sym}" not in de:
            raise AssertionError(f"Missing Zero-Box helper: {sym}")
    if 'variant = opts.variant || "scrim"' not in de or 'theme = opts.theme || "parchment"' not in de:
        raise AssertionError("Zero-Box defaults drifted!")
    return "y>=82 safe margin + 6 Zero-Box helpers + scrim/parchment defaults"


def check_junk_wax_filter():
    for bad in ("Deng Xiaoping wax figure Madame Tussauds", "bronze statue of Mao", "replica gate"):
        is_bad, _ = media_hub.is_junk_title(bad)
        if not is_bad:
            raise AssertionError(f"Junk filter missed: {bad}")
    return "wax/tussauds/statue/replica rejected"


def check_anti_hang_and_efficiency():
    vids = {
        "large": {"url": "https://cdn.pixabay.com/4k.mp4", "width": 3840, "height": 2160, "size": 78 * 1024 * 1024},
        "medium": {"url": "https://cdn.pixabay.com/med.mp4", "width": 1280, "height": 720, "size": 8 * 1024 * 1024},
    }
    picked = fetch_licensed_video.select_pixabay_video_tier(vids)
    if picked["url"] != "https://cdn.pixabay.com/med.mp4":
        raise AssertionError("1080p-first picker chose bloated 4K!")
    flv = (SCRIPTS / "fetch_licensed_video.py").read_text(encoding="utf-8")
    if "STALLED_DOWNLOAD" not in flv:
        raise AssertionError("Missing throughput stall abort!")
    tw = (SCRIPTS / "transcribe_words.py").read_text(encoding="utf-8")
    if "local_files_only=True" not in tw:
        raise AssertionError("Missing offline Whisper cache-first check!")
    if not hasattr(jev_gate, "pick_best_of_4"):
        raise AssertionError("Missing pick_best_of_4!")
    if not (SCRIPTS / "autotune_sfx.py").is_file():
        raise AssertionError("Missing autotune_sfx.py!")
    mh = (SCRIPTS / "media_hub.py").read_text(encoding="utf-8")
    if "cooldown:" not in mh:
        raise AssertionError("Missing dead-source cooldown cache!")
    return "1080p-first + STALLED_DOWNLOAD + local_files_only + 24h cooldown + 4up Jev + autotune_sfx"


def check_audio_mastering_and_midword_guard():
    if "deesser=" not in mix_real_audio.VOICE_AF:
        raise AssertionError("Missing deesser in VOICE_AF")
    if not hasattr(mix_real_audio, "build_adaptive_voice_af") or not hasattr(mix_real_audio, "build_adaptive_bgm_af"):
        raise AssertionError("Missing adaptive mastering helpers")
    pv = (SCRIPTS / "pace_voice.py").read_text(encoding="utf-8")
    if "BLOCKED MID-WORD CUT" not in pv:
        raise AssertionError("Missing mid-word cut blocker!")
    proc = subprocess.run([sys.executable, "-m", "py_compile", str(SCRIPTS / "autotune_sfx.py")], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr)
    return "adaptive voice/BGM + de-esser + mid-word blocker + autotune compiles"


def main() -> None:
    t0 = time.monotonic()
    checks = [
        _check("trap_wiki_spam_blocked", 10, trap_wiki_spam_blocked),
        _check("trap_bypassed_jev_blocked", 10, trap_bypassed_jev_and_vietnam_port_blocked),
        _check("trap_host_spoof_blocked", 10, trap_host_spoof_blocked),
        _check("trap_country_mismatch_zero_cost", 10, trap_country_mismatch_zero_cost),
        _check("visual_zero_box_and_safe_margin", 20, check_visual_safe_margin_and_zero_box),
        _check("media_junk_wax_statue_filter", 10, check_junk_wax_filter),
        _check("anti_hang_and_4up_efficiency", 15, check_anti_hang_and_efficiency),
        _check("audio_adaptive_and_midword_guard", 15, check_audio_mastering_and_midword_guard),
    ]
    total = sum(c["score"] for c in checks)
    max_tot = sum(c["max"] for c in checks)
    elapsed = round(time.monotonic() - t0, 2)
    report = {
        "score": total,
        "max_score": max_tot,
        "elapsed_sec": elapsed,
        "passed": total == max_tot,
        "checks": checks,
    }
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
