#!/usr/bin/env python3
"""
Full-Power Bridge from `editorial-doc-studio` (`audio_plan.json`) to vendored
`vendor/real-sfx/scripts/{mix,verify,critique}.py` — ZERO extra LLM context!

Capabilities:
  - Auto-syncs `vendor/real-sfx/config.json` & `library_index.json` to current `library/sfx`.
  - Preps broadcast-cleaned `voice_stem.wav` + continuous crossfaded `bgm_stem.wav`.
  - Supports ALL `real-sfx` cue powers: exact DB ID, `pick:<role>` / `"pick": {...}` variety picker,
    `uisfx:<name>`, `ambient_beds[]` (`loop_to` + fades + lowpass), and DSP pass-through
    (`pitch`, `lowpass`, `highpass`, `pan`, `reverse`, `layers`, `fit_dur`, `fade_in`, `fade_out`,
    `fade_curve`, `mono`, `bed`, `anchor`, `role`, `keep_level`, `gain_db`).
  - Zero-context auto micro-variety: subtle deterministic pitch/gain nudge when the exact same
    non-tonal/non-ambience SFX ID repeats (disable with `--no-auto-vary`).
  - Runs `mix.py` (log saved to `_audio_mix.log`; only summary lines printed!), `verify.py`
    (1-line clip/sync check), compact `critique.py` scoreboard (full report -> `audio_critique.md`),
    AND refreshes `audio_credits.json` from `*_resolved_cues.json` so picked Openverse/Freesound
    clips always receive exact YouTube attribution.
  - Pass `--video <silent.mp4>` so `mix.py` muxes AAC 256k and runs REAL post-AAC overshoot repair!
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_SFX_DIR = os.path.join(SKILL_ROOT, "vendor", "real-sfx")
REAL_SFX_CFG = os.path.join(REAL_SFX_DIR, "config.json")
REAL_SFX_IDX = os.path.join(REAL_SFX_DIR, "library_index.json")
REAL_SFX_SCRIPTS = os.path.join(REAL_SFX_DIR, "scripts")
SFX_DIR = os.path.join(SKILL_ROOT, "library", "sfx")
CATALOG_PATH = os.path.join(SKILL_ROOT, "library", "catalog.json")
MIX_BGM_SCRIPT = os.path.join(SKILL_ROOT, "scripts", "mix_real_audio.py")
LIB_DB_SCRIPT = os.path.join(SKILL_ROOT, "scripts", "library_db.py")

VOICE_AF = (
    "highpass=f=75,equalizer=f=220:t=q:w=1.2:g=-1.5,"
    "equalizer=f=3200:t=q:w=1.0:g=2.0,acompressor=threshold=-19dB:ratio=2.5:attack=10:release=120"
)

ANCHOR_BY_HINT = (
    (("whoosh", "swoosh", "riser", "swell", "transition"), "peak", "whoosh"),
    (("impact", "hit", "boom", "slam", "stamp"), "arrive", "hit"),
    (("shutter", "camera", "click", "tick", "typewriter"), "start", "click"),
    (("paper", "marker", "foley", "train", "clock"), "start", "foley"),
    (("coin", "bell", "chime"), "start", "coin"),
    (("amb_", "ambient", "rain", "crowd", "room", "wind", "traffic", "city"), "start", "ambience"),
)

PASSTHROUGH_KEYS = (
    "fade_in", "fade_out", "fade_curve", "loop_to", "fit_dur",
    "pitch", "reverse", "lowpass", "highpass", "pan", "mono",
    "layers", "bed", "keep_level",
)

NO_VARY_ROLES = {"ambience", "coin", "chime", "data", "error", "vehicle"}
PITCH_CYCLE = (0.0, 0.8, -0.8, 0.4, -0.5, 1.2, -1.1)
GAIN_CYCLE = (0.0, -0.6, 0.5, -0.4, 0.6, -0.8, 0.3)
SUMMARY_RE = re.compile(r"(AAC overshoot|final|loudness|LUFS|dBTP|peak|wrote|mix:|placed|voice-safe|duck|warning|error|resolved)", re.I)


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
            with open(REAL_SFX_CFG, "r", encoding="utf-8") as f:
                old = json.load(f)
            libs = old.get("libraries") or []
            if len(libs) == 1 and os.path.normcase(libs[0].get("path", "")) == os.path.normcase(norm_sfx):
                need_write = False
        except Exception:
            pass
    if need_write:
        with open(REAL_SFX_CFG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    if force_index or need_write or not os.path.exists(REAL_SFX_IDX):
        subprocess.run([sys.executable, os.path.join(REAL_SFX_SCRIPTS, "build_index.py")], check=True)


def infer_role_anchor(sfx_id: str, tags: list[str]) -> tuple[str, str]:
    blob = f"{sfx_id} {' '.join(tags)}".lower()
    for keys, anchor, role in ANCHOR_BY_HINT:
        if any(k in blob for k in keys):
            return role, anchor
    return "foley", "start"


def linear_to_db(gain: float) -> float:
    return round(max(-24.0, min(6.0, 20.0 * math.log10(max(0.03, float(gain))))), 1)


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


def build_cue(hit: dict, cat_map: dict, repeat_counts: dict, auto_vary: bool, is_ambient: bool = False) -> tuple[dict | None, str | None]:
    t = round(float(hit["t"]), 3)
    sid = (hit.get("sfx") or "").strip()
    pick_spec = hit.get("pick")
    explicit_file = hit.get("file")

    if hit.get("gain_db") is not None:
        gain_db = round(float(hit["gain_db"]), 1)
    elif hit.get("gain") is not None:
        gain_db = linear_to_db(hit["gain"])
    else:
        gain_db = -14.0 if is_ambient else linear_to_db(0.44)

    cue = {"t": t, "gain_db": gain_db}
    if hit.get("max_dur") is not None and not hit.get("loop_to") and not is_ambient:
        cue["max_dur"] = float(hit["max_dur"])

    role = hit.get("role")
    anchor = hit.get("anchor")
    vary_key = None

    if isinstance(pick_spec, dict):
        spec = dict(pick_spec)
        if is_ambient:
            spec.setdefault("role", "ambience")
        cue["pick"] = spec
        cue["label"] = hit.get("label") or f"pick:{spec.get('role', 'sfx')}"
        role = role or spec.get("role", "ambience" if is_ambient else "foley")
        anchor = anchor or ("start" if is_ambient else None)
    elif sid.startswith("pick:"):
        p_role = sid[5:].strip() or ("ambience" if is_ambient else "whoosh")
        spec = {"role": p_role}
        if hit.get("max_dur") and not is_ambient:
            spec["max_dur"] = max(float(hit["max_dur"]), 1.2)
        cue["pick"] = spec
        cue["label"] = hit.get("label") or sid
        role = role or p_role
        anchor = anchor or ("start" if is_ambient else None)
    elif sid.startswith("uisfx:"):
        spec = sid[6:]
        pack, name = (spec.split("/", 1) if "/" in spec else (hit.get("pack"), spec))
        cue["uisfx"] = name
        cue["label"] = hit.get("label") or sid
        if pack:
            cue["pack"] = pack
    elif explicit_file and os.path.exists(explicit_file):
        cue["file"] = os.path.abspath(explicit_file).replace("\\", "/")
        cue["label"] = hit.get("label") or os.path.basename(explicit_file)
        role = role or ("ambience" if is_ambient else "foley")
        anchor = anchor or "start"
    elif sid:
        fp, tags = find_sfx_file(sid, cat_map)
        if not fp:
            return None, sid
        inf_role, inf_anchor = infer_role_anchor(sid, tags)
        role = role or ("ambience" if is_ambient else inf_role)
        anchor = anchor or ("start" if is_ambient else inf_anchor)
        cue["file"] = fp.replace("\\", "/")
        cue["label"] = hit.get("label") or sid
        vary_key = sid
    else:
        return None, "(empty_sfx)"

    if role:
        cue["role"] = role
    if anchor:
        cue["anchor"] = anchor
    for k in PASSTHROUGH_KEYS:
        if k in hit and hit[k] is not None:
            cue[k] = hit[k]

    if is_ambient:
        cue.setdefault("bed", True)
        cue.setdefault("role", "ambience")
        cue.setdefault("anchor", "start")
        cue.setdefault("fade_in", 0.6)
        cue.setdefault("fade_out", 0.9)
        cue.setdefault("lowpass", 4500)

    # Zero-context deterministic micro-variety for repeated exact SFX files
    if auto_vary and vary_key and not is_ambient and (cue.get("role") not in NO_VARY_ROLES):
        idx = repeat_counts.get(vary_key, 0)
        repeat_counts[vary_key] = idx + 1
        if idx >= 1 and "pitch" not in cue and not cue.get("reverse"):
            cue["pitch"] = PITCH_CYCLE[idx % len(PITCH_CYCLE)]
            cue["gain_db"] = round(max(-24.0, min(6.0, cue["gain_db"] + GAIN_CYCLE[idx % len(GAIN_CYCLE)])), 1)

    return cue, None


def refresh_credits_from_resolved(proj: str, plan: dict, resolved_path: str, cat: dict):
    if not os.path.exists(resolved_path):
        return
    with open(resolved_path, "r", encoding="utf-8") as f:
        res = json.load(f)
    file_to_id = {}
    for s in cat.get("sfx", []):
        fp = os.path.normcase(os.path.abspath(os.path.join(SKILL_ROOT, s["file"])))
        file_to_id[fp] = s["id"]
    used_sfx = set()
    for c in res.get("cues") or []:
        cf = c.get("file")
        if cf:
            norm = os.path.normcase(os.path.abspath(cf))
            if norm in file_to_id:
                used_sfx.add(file_to_id[norm])
    bgm_ids = sorted({
        tr["file"].replace("db:", "").strip()
        for tr in (plan.get("bgm_tracks") or [])
        if tr.get("file", "").startswith("db:")
    })
    cmd = [sys.executable, LIB_DB_SCRIPT, "emit-credits", "--out", os.path.join(proj, "audio_credits.json")]
    if bgm_ids:
        cmd += ["--bgm", ",".join(bgm_ids)]
    if used_sfx:
        cmd += ["--sfx", ",".join(sorted(used_sfx))]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    if any(c.get("source") == "uisfx" for c in res.get("cues", [])):
        credits = os.path.join(proj, "audio_credits.json")
        with open(credits, encoding="utf8") as f:
            manifest = json.load(f)
        manifest.setdefault("sfx", []).append({
            "pack": "UISFX by Yuki Capital", "license": "CC0 1.0",
            "source_url": "https://github.com/romainsimon/uisfx/blob/main/LICENSE-AUDIO"})
        with open(credits, "w", encoding="utf8") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
    print(f"CREDITS SYNCED: {len(bgm_ids)} BGM + {len(used_sfx)} resolved DB SFX -> audio_credits.json")


def run_verify(resolved_path: str, sfx_track: str, strict: bool):
    if not (os.path.exists(resolved_path) and os.path.exists(sfx_track)):
        raise SystemExit("Missing rendered stems or resolved cues")
    proc = subprocess.run(
        [sys.executable, os.path.join(REAL_SFX_SCRIPTS, "verify.py"), resolved_path, sfx_track, "--json"],
        capture_output=True, text=True,
    )
    try:
        data = json.loads(proc.stdout)
        rows = data["rows"]
        with open(resolved_path, encoding="utf8") as f:
            expected = sum(not c.get("bed") for c in json.load(f)["cues"])
        if len(rows) != expected:
            raise SystemExit(f"Incomplete cue verification: {len(rows)} of {expected}")
        missing = sum(1 for r in rows if r.get("present") is False)
        bad = data["bad"]
        count = len(bad) if isinstance(bad, list) else int(bad)
        if proc.returncode not in (0, 1) or (proc.returncode and not count and not missing):
            raise SystemExit(f"Verifier failed: exit {proc.returncode}, peak={data.get('peak_db')}")
        report = os.path.join(os.path.dirname(resolved_path), "audio_verify.json")
        with open(report, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        peak_db = float(data.get("peak_db", -99.0))
        mono = data.get("mono") or {}
        loss_db = mono.get("loss_db")
        mono_txt = f" | mono={loss_db:.1f}dB" if loss_db is not None else ""
        clip = peak_db >= -0.05
        status = "FAIL" if (clip or missing or (strict and (count or mono.get("bad")))) else ("WARN" if bad else "OK")
        print(f"VERIFY: {status} | cues={len(rows)} missing={missing} off={count} | sfx_peak={peak_db:.1f}dB{mono_txt}")
        if status == "FAIL":
            raise SystemExit(1)
    except json.JSONDecodeError:
        print(f"VERIFY: exit={proc.returncode} (non-JSON output)")
        raise SystemExit(1)


def run_critique_compact(proj: str, resolved_path: str, sfx_track: str, strict: bool,
                         moments=None, review_round=1, enforce_mix=False):
    if not (os.path.exists(resolved_path) and os.path.exists(sfx_track)):
        raise SystemExit("Missing rendered stems or resolved cues")
    out_md = os.path.join(proj, "audio_critique.md")
    flags = ["--rounds", str(review_round), "--listen-out", os.path.join(proj, "audio_review.wav")]
    if review_round > 1:
        flags.append("--append")
    if moments:
        dest = os.path.join(proj, "picture_moments.json")
        with open(dest, "w", encoding="utf8") as f:
            json.dump({"moments": moments}, f, indent=2)
        flags += ["--moments", dest]
    proc = subprocess.run(
        [
            sys.executable, os.path.join(REAL_SFX_SCRIPTS, "critique.py"),
            resolved_path, sfx_track, "--voice", "--out", out_md, "--json", *flags,
        ],
        capture_output=True, text=True,
    )
    last_json = None
    for ln in reversed(proc.stdout.splitlines()):
        s = ln.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                last_json = json.loads(s)
                break
            except json.JSONDecodeError:
                pass
    if last_json:
        with open(os.path.join(proj, f"audio_round_{review_round}.json"), "w", encoding="utf8") as f:
            json.dump(last_json, f, indent=2)
        axes = last_json.get("axes") or {}
        ax_str = " ".join(f"{k}={v:.0f}" for k, v in sorted(axes.items()) if isinstance(v, (int, float)))
        verdict = last_json.get("verdict", "?")
        print(f"CRITIQUE: {verdict} | {ax_str} | full={os.path.basename(out_md)}")
        for i, pr in enumerate((last_json.get("problems") or [])[:3], 1):
            print(f"  {i}. {str(pr)[:160]}")
        if enforce_mix:
            # The film's explicit holds and bed choices have their own pacing check.
            weak = [k for k, v in axes.items() if k != "pacing" and isinstance(v, (float, int)) and v < 8]
            if moments and not isinstance(axes.get("coverage"), (int, float)):
                weak.append("missing coverage")
            if weak or not axes or proc.returncode not in (0, 1):
                raise SystemExit(f"Fix mix before delivery: {weak}. Inspect {out_md}")
        if strict and verdict != "PASS":
            raise SystemExit(1)
    else:
        print(f"CRITIQUE: exit={proc.returncode} (report={os.path.basename(out_md)})")
        if strict or enforce_mix:
            raise SystemExit("Critique unavailable")


def main():
    p = argparse.ArgumentParser(description="Full-power real-sfx bridge (compact LLM-safe output)")
    p.add_argument("--project", required=True, help="Project directory containing audio_plan.json")
    p.add_argument("--voice", help="Voiceover file (defaults to first audio in <project>/input/)")
    p.add_argument("--video", help="Silent rendered MP4 to mux (enables real AAC 256k overshoot repair!)")
    p.add_argument("--out", help="Output cues JSON path (default: <project>/real_sfx_cues.json)")
    p.add_argument("--out-audio", help="Output target when --run (default: draft_real_sfx.mp4 / audio_real_sfx.wav)")
    p.add_argument("--skip-stems", action="store_true", help="Reuse existing voice_stem.wav / bgm_stem.wav")
    p.add_argument("--force-index", action="store_true", help="Force real-sfx library_index.json rebuild")
    p.add_argument("--run", action="store_true", help="Run real-sfx mix.py (+ verify, compact critique, credits sync)")
    p.add_argument("--plan", action="store_true", help="Dry-run mix.py --plan (resolve picks without rendering)")
    p.add_argument("--dialogue", choices=["standard", "controlled"], default="standard",
                   help="Controlled: gentle second stage peak compression before voice-keyed ducking")
    p.add_argument("--voice-depth", default="normal", choices=["light", "normal", "deep"])
    p.add_argument("--no-voice-safe", action="store_true")
    p.add_argument("--no-duck-music", action="store_true")
    p.add_argument("--no-auto-vary", action="store_true", help="Disable subtle pitch/gain variation on repeated SFX")
    p.add_argument("--no-tonal-fit", action="store_true")
    p.add_argument("--snap-beats", action="store_true")
    p.add_argument("--stems", action="store_true")
    p.add_argument("--masking", action="store_true")
    p.add_argument("--sfx-trim-db", type=float, default=0.0)
    p.add_argument("--lead-ms", type=float, default=0.0)
    p.add_argument("--ceiling-db", type=float, default=-1.0)
    p.add_argument("--target-lufs", type=float, default=-14.0)
    p.add_argument("--no-verify", action="store_true")
    p.add_argument("--no-critique", action="store_true")
    p.add_argument("--strict-verify", action="store_true")
    p.add_argument("--strict-critique", action="store_true")
    p.add_argument("--review-round", type=int, default=1, help="Current mix revision, increment after a change")
    args = p.parse_args()

    if args.review_round < 1 or args.strict_verify and (args.no_verify or args.no_critique):
        p.error("Use a positive review round and keep verification and critique enabled in strict mode")
    proj = os.path.abspath(args.project)
    if args.out_audio and os.path.normcase(os.path.abspath(args.out_audio)).startswith(os.path.normcase(os.path.join(proj,"final",""))):
        p.error("Reserved for reviewed releases")
    plan_path = os.path.join(proj, "audio_plan.json")
    if not os.path.exists(plan_path):
        raise SystemExit(f"Missing {plan_path} — run scripts/build_timeline.py first.")
    with open(plan_path, "r", encoding="utf-8") as f:
        plan = json.load(f)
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

    # 1. Prep voice_stem.wav (named with 'voice' so real-sfx strictly keys ducking on speech!)
    voice_stem = os.path.join(proj, "voice_stem.wav")
    voice_filter = VOICE_AF
    if args.dialogue == "controlled":
        voice_filter += ",acompressor=threshold=-13dB:ratio=3:attack=3:release=95:makeup=1.2:detection=peak"
    if not (args.skip_stems and os.path.exists(voice_stem)):
        subprocess.run(
            ["ffmpeg", "-y", "-i", voice_in, "-af", voice_filter, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le", voice_stem],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    # 2. Prep continuous crossfaded bgm_stem.wav
    bgm_stem = os.path.join(proj, "bgm_stem.wav")
    if plan.get("bgm_tracks") and not (args.skip_stems and os.path.exists(bgm_stem)):
        subprocess.run(
            [sys.executable, MIX_BGM_SCRIPT, "--plan", plan_path, "--voice", voice_stem, "--out", bgm_stem, "--bgm-only"],
            check=True, stdout=subprocess.DEVNULL,
        )

    # 3. Map SFX hits + ambient beds -> full real-sfx cue sheet
    cat = {}
    if os.path.exists(CATALOG_PATH):
        with open(CATALOG_PATH, "r", encoding="utf-8") as f:
            cat = json.load(f)
    cat_map = {s["id"]: s for s in cat.get("sfx", [])}
    cues = []
    missing = []
    repeat_counts = {}
    auto_vary = not args.no_auto_vary

    for hit in plan.get("sfx_hits") or []:
        c, miss = build_cue(hit, cat_map, repeat_counts, auto_vary=auto_vary, is_ambient=False)
        if miss:
            missing.append(miss)
        elif c:
            cues.append(c)

    for ab in plan.get("ambient_beds") or []:
        c, miss = build_cue(ab, cat_map, repeat_counts, auto_vary=False, is_ambient=True)
        if miss:
            missing.append(miss)
        elif c:
            cues.append(c)

    if missing:
        uniq = sorted(set(missing))
        raise SystemExit(f"Missing SFX in DB: {', '.join(uniq)}")

    base_audio = [{"file": voice_stem.replace("\\", "/"), "keep_level": True}]
    if plan.get('bgm_tracks') and os.path.exists(bgm_stem):
        base_audio.append({"file": bgm_stem.replace("\\", "/"), "keep_level": True})

    sheet = {
        "duration": round(dur, 2),
        "keep_audio": "yes",
        "duck_music": not args.no_duck_music,
        "base_audio": base_audio,
        "cues": cues,
    }
    if args.video:
        sheet["video"] = os.path.abspath(args.video).replace("\\", "/")

    out_cues = args.out or os.path.join(proj, "real_sfx_cues.json")
    with open(out_cues, "w", encoding="utf-8") as f:
        json.dump(sheet, f, indent=2, ensure_ascii=False)
    n_amb = len(plan.get("ambient_beds") or [])
    n_vary = sum(1 for c in cues if "pitch" in c and c.get("role") != "ambience")
    print(f"SHEET: {os.path.basename(out_cues)} ({len(cues)} cues, {n_amb} amb, {n_vary} pitched, missing={len(missing)})")

    if not (args.run or args.plan):
        return

    out_target = args.out_audio or (
        os.path.join(proj, "draft_real_sfx.mp4") if args.video else os.path.join(proj, "audio_real_sfx.wav")
    )
    cmd = [
        sys.executable, os.path.join(REAL_SFX_SCRIPTS, "mix.py"),
        out_cues, "--out", out_target,
        "--voice-depth", args.voice_depth,
        "--target-lufs", str(args.target_lufs),
        "--ceiling-db", str(args.ceiling_db),
    ]
    if not args.no_voice_safe:
        cmd.append("--voice-safe")
    if not args.no_duck_music:
        cmd.append("--duck-music")
    if args.snap_beats:
        cmd.append("--snap-beats")
    if args.stems:
        cmd.append("--stems")
    if args.masking:
        cmd.append("--masking")
    if args.no_tonal_fit:
        cmd.append("--no-tonal-fit")
    if args.sfx_trim_db:
        cmd += ["--sfx-trim-db", str(args.sfx_trim_db)]
    if args.lead_ms:
        cmd += ["--lead-ms", str(args.lead_ms)]
    if args.plan:
        cmd.append("--plan")
        subprocess.run(cmd, check=True)
        return

    log_path = os.path.join(proj, "_audio_mix.log")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(combined)
    if proc.returncode != 0:
        tail = "\n".join(combined.splitlines()[-30:])
        print(f"REAL-SFX MIX FAILED (exit {proc.returncode}, log={log_path}):\n{tail}", file=sys.stderr)
        raise SystemExit(proc.returncode)

    key_lines = [ln.strip() for ln in combined.splitlines() if ln.strip() and SUMMARY_RE.search(ln)]
    for ln in key_lines[-4:]:
        print(f"MIX: {ln}")

    stem = os.path.splitext(out_target)[0]
    resolved_path = f"{stem}_resolved_cues.json"
    sfx_track = f"{stem}_sfx_track.wav"
    actual_out = out_target if args.video else f"{stem}_mix.wav"
    print(f"Draft mixed: {os.path.basename(actual_out)}. Review pending.")

    refresh_credits_from_resolved(proj, plan, resolved_path, cat)
    if not args.no_verify:
        run_verify(resolved_path, sfx_track, strict=args.strict_verify)
    if not args.no_critique:
        run_critique_compact(proj, resolved_path, sfx_track, strict=args.strict_critique,
                             moments=plan.get("picture_moments"), review_round=args.review_round,
                             enforce_mix=args.strict_verify)
    if args.strict_verify:
        print("Draft audio checks passed. Export and independent approval pending.")


if __name__ == "__main__":
    main()
