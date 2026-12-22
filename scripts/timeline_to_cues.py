#!/usr/bin/env python3
"""
Bridge from `editorial-doc-studio` (`audio_plan.json` / `timeline_master.json`)
to vendored `vendor/real-sfx/scripts/mix.py` (exact frame placement, smooth fades,
true-peak limiter, mono-cancellation fix, voice-safe sidechain, -14 LUFS + critique!).

Features:
  - Auto-syncs `vendor/real-sfx/config.json` to current absolute `library/sfx` path
    (and rebuilds `library_index.json` if missing or path changed) -> 100% portable!
  - Preps broadcast-cleaned `voice_stem.wav` (named with 'voice' so real-sfx auto-keys
    ducking strictly on speech!) + continuous crossfaded `bgm_stem.wav` via `mix_real_audio.py --bgm-only`.
  - Maps `db:sfx` IDs to exact local files and `uisfx:<name>` (or `uisfx:<pack>/<name>`) to bundled CC0 UI cues.
  - Optional `--run` executes `vendor/real-sfx/scripts/mix.py` (+ `critique.py` if video attached!).
"""

import argparse
import json
import math
import os
import subprocess
import sys

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_SFX_DIR = os.path.join(SKILL_ROOT, "vendor", "real-sfx")
REAL_SFX_CFG = os.path.join(REAL_SFX_DIR, "config.json")
REAL_SFX_IDX = os.path.join(REAL_SFX_DIR, "library_index.json")
SFX_DIR = os.path.join(SKILL_ROOT, "library", "sfx")
CATALOG_PATH = os.path.join(SKILL_ROOT, "library", "catalog.json")
MIX_BGM_SCRIPT = os.path.join(SKILL_ROOT, "scripts", "mix_real_audio.py")

VOICE_AF = "highpass=f=75,equalizer=f=220:t=q:w=1.2:g=-1.5,equalizer=f=3200:t=q:w=1.0:g=2.0,acompressor=threshold=-19dB:ratio=2.5:attack=10:release=120"

ANCHOR_BY_HINT = (
    (("whoosh", "swoosh", "riser", "swell", "transition"), "peak", "whoosh"),
    (("impact", "hit", "boom", "slam", "stamp"), "arrive", "hit"),
    (("shutter", "camera", "click", "tick", "typewriter"), "start", "click"),
    (("paper", "marker", "foley", "train", "clock"), "start", "foley"),
    (("coin", "bell", "chime"), "start", "coin"),
    (("ambient", "rain", "crowd", "room", "wind", "traffic"), "start", "ambience"),
)


def sync_real_sfx_config(force_index: bool = False):
    norm_sfx = SFX_DIR.replace("\\", "/")
    cfg = {
        "libraries": [{"name": "doc_sfx", "path": norm_sfx, "tier": "main"}],
        "uisfx": {"path": "vendor/node_modules/uisfx", "default_pack": "studio"},
        "skip_dir_names": ["_mister horse previews"],
        "index_path": "library_index.json",
    }
    need_write = True
    if os.path.exists(REAL_SFX_CFG):
        try:
            old = json.load(open(REAL_SFX_CFG, "r", encoding="utf-8"))
            libs = old.get("libraries") or []
            if len(libs) == 1 and libs[0].get("path", "").replace("\\", "/") == norm_sfx:
                need_write = False
        except Exception:
            pass
    if need_write:
        with open(REAL_SFX_CFG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    if force_index or need_write or not os.path.exists(REAL_SFX_IDX):
        subprocess.run([sys.executable, os.path.join(REAL_SFX_DIR, "scripts", "build_index.py")], check=True)


def infer_role_anchor(sfx_id: str, tags: list[str]) -> tuple[str, str]:
    blob = f"{sfx_id} {' '.join(tags)}".lower()
    for keys, anchor, role in ANCHOR_BY_HINT:
        if any(k in blob for k in keys):
            return role, anchor
    return "foley", "start"


def linear_to_db(gain: float) -> float:
    return round(max(-18.0, min(6.0, 20.0 * math.log10(max(0.05, float(gain))))), 1)


def find_sfx_file(sfx_id: str, cat_map: dict) -> tuple[str | None, list[str]]:
    if sfx_id in cat_map:
        ent = cat_map[sfx_id]
        fp = os.path.join(SKILL_ROOT, ent["file"])
        if os.path.exists(fp):
            return fp, ent.get("tags") or []
    for ext in (".mp3", ".wav", ".ogg", ".flac", ".m4a"):
        fp = os.path.join(SFX_DIR, f"{sfx_id}{ext}")
        if os.path.exists(fp):
            return fp, []
    return None, []


def main():
    p = argparse.ArgumentParser(description="Compile audio_plan.json into real-sfx cues.json")
    p.add_argument("--project", required=True, help="Project directory containing audio_plan.json")
    p.add_argument("--voice", help="Voiceover file (defaults to first audio in <project>/input/)")
    p.add_argument("--video", help="Optional rendered silent MP4 to mux directly via real-sfx")
    p.add_argument("--out", help="Output cues JSON path (default: <project>/real_sfx_cues.json)")
    p.add_argument("--out-audio", help="Output prefix/file when running --run (default: <project>/audio_real_sfx)")
    p.add_argument("--skip-stems", action="store_true", help="Reuse existing voice_stem.wav / bgm_stem.wav if present")
    p.add_argument("--force-index", action="store_true", help="Force real-sfx library_index.json rebuild")
    p.add_argument("--run", action="store_true", help="Immediately execute vendor/real-sfx/scripts/mix.py")
    p.add_argument("--voice-depth", default="normal", choices=["light", "normal", "deep"])
    p.add_argument("--target-lufs", type=float, default=-14.0)
    args = p.parse_args()

    proj = os.path.abspath(args.project)
    plan_path = os.path.join(proj, "audio_plan.json")
    if not os.path.exists(plan_path):
        raise SystemExit(f"Missing {plan_path} — run scripts/build_timeline.py first.")
    plan = json.load(open(plan_path, "r", encoding="utf-8"))
    dur = float(plan.get("duration") or 0.0)

    sync_real_sfx_config(force_index=args.force_index)

    # Locate voiceover
    voice_in = args.voice
    if not voice_in:
        idir = os.path.join(proj, "input")
        if os.path.isdir(idir):
            cands = sorted(fn for fn in os.listdir(idir) if fn.lower().endswith((".mp3", ".wav", ".m4a", ".flac", ".ogg")))
            if cands:
                voice_in = os.path.join(idir, cands[0])
    if not voice_in or not os.path.exists(voice_in):
        raise SystemExit("Voiceover file not found (pass --voice or place audio in <project>/input/).")

    # 1. Prep voice_stem.wav (named with 'voice' so real-sfx auto-keys ducking on speech!)
    voice_stem = os.path.join(proj, "voice_stem.wav")
    if not (args.skip_stems and os.path.exists(voice_stem)):
        subprocess.run(
            ["ffmpeg", "-y", "-i", voice_in, "-af", VOICE_AF, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le", voice_stem],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        print(f"VOICE STEM: {voice_stem}")

    # 2. Prep continuous crossfaded bgm_stem.wav via mix_real_audio.py --bgm-only
    bgm_stem = os.path.join(proj, "bgm_stem.wav")
    if plan.get("bgm_tracks") and not (args.skip_stems and os.path.exists(bgm_stem)):
        subprocess.run(
            [sys.executable, MIX_BGM_SCRIPT, "--plan", plan_path, "--voice", voice_stem, "--out", bgm_stem, "--bgm-only"],
            check=True,
        )

    # 3. Map SFX hits -> real-sfx cues
    cat = json.load(open(CATALOG_PATH, "r", encoding="utf-8")) if os.path.exists(CATALOG_PATH) else {}
    cat_map = {s["id"]: s for s in cat.get("sfx", [])}
    cues = []
    missing = []
    for hit in plan.get("sfx_hits") or []:
        sid = hit["sfx"].strip()
        t = round(float(hit["t"]), 3)
        gain_db = linear_to_db(hit.get("gain", 0.44))
        max_dur = float(hit.get("max_dur", 1.2))
        if sid.startswith("uisfx:"):
            spec = sid[6:]
            pack, name = (spec.split("/", 1) if "/" in spec else (None, spec))
            cue = {"t": t, "label": sid, "uisfx": name, "gain_db": gain_db, "max_dur": max_dur}
            if pack:
                cue["pack"] = pack
            cues.append(cue)
        else:
            fp, tags = find_sfx_file(sid, cat_map)
            if not fp:
                missing.append(sid)
                continue
            role, anchor = infer_role_anchor(sid, tags)
            cues.append({
                "t": t,
                "label": sid,
                "file": fp.replace("\\", "/"),
                "role": role,
                "anchor": anchor,
                "gain_db": gain_db,
                "max_dur": max_dur,
            })

    if missing:
        uniq = sorted(set(missing))
        print(f"WARN: Missing SFX in local DB (fetch via fetch_openverse_sfx.py): {', '.join(uniq)}", file=sys.stderr)

    base_audio = [{"file": voice_stem.replace("\\", "/"), "keep_level": True}]
    if os.path.exists(bgm_stem):
        base_audio.append({"file": bgm_stem.replace("\\", "/"), "keep_level": True})

    sheet = {
        "duration": round(dur, 2),
        "keep_audio": "yes",
        "duck_music": True,
        "base_audio": base_audio,
        "cues": cues,
    }
    if args.video:
        sheet["video"] = os.path.abspath(args.video).replace("\\", "/")

    out_cues = args.out or os.path.join(proj, "real_sfx_cues.json")
    with open(out_cues, "w", encoding="utf-8") as f:
        json.dump(sheet, f, indent=2, ensure_ascii=False)
    print(f"REAL-SFX SHEET READY: {out_cues} ({len(cues)} cues | base={len(base_audio)} stems | missing={len(missing)})")

    if args.run:
        out_target = args.out_audio or (
            os.path.join(proj, "final_real_sfx.mp4") if args.video else os.path.join(proj, "audio_real_sfx.wav")
        )
        cmd = [
            sys.executable, os.path.join(REAL_SFX_DIR, "scripts", "mix.py"),
            out_cues, "--out", out_target,
            "--voice-safe", "--voice-depth", args.voice_depth,
            "--duck-music", "--target-lufs", str(args.target_lufs),
        ]
        subprocess.run(cmd, check=True)
        actual_out = out_target if args.video else f"{os.path.splitext(out_target)[0]}_mix.wav"
        print(f"REAL-SFX MIX COMPLETE: {actual_out}")


if __name__ == "__main__":
    main()
