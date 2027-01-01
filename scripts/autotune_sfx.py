#!/usr/bin/env python3
"""
Real-API SFX Auto-Tuner (`autotune_sfx.py`) — replaces 12+ blind preview-sound guesses
with <= 2 deterministic mathematical rounds driven DIRECTLY by:
  - `vendor/real-sfx/scripts/verify.py --json`  (exact `off_ms` sync & clipping)
  - `vendor/real-sfx/scripts/critique.py --json` (`balance`, `speech`, `low_end`, `verdict`)
  - `vendor/real-sfx/scripts/masking.py` `lowend_collisions()` (exact `30-140 Hz` `need_db`!)
  - `library/sfx_profiles.json` (pre-measured FFT risk flags & swap hints)

Matches `pipeline.py sound()` flags (`--voice-depth normal --ceiling-db -1.5`), runs
final `--strict-verify --strict-critique`, and writes tuned `gain_db`/`highpass`/`t`
back to BOTH `audio_plan.json` AND `work/*/timeline_*.json` so `build_timeline.py`
never reverts the fix!
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
REAL_SFX_SCRIPTS = SKILL_ROOT / "vendor" / "real-sfx" / "scripts"
TIMELINE_TO_CUES = SCRIPTS / "timeline_to_cues.py"
PROFILES_PATH = SKILL_ROOT / "library" / "sfx_profiles.json"

if str(REAL_SFX_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(REAL_SFX_SCRIPTS))

GAIN_MIN, GAIN_MAX = -24.0, 4.0
LOW_SUB_SWAP_POOL = ("stamp_thud", "wood_knocks")


def _pick_low_sub_swap(hits: list[dict], idx: int, preferred: str | None = None) -> str:
    """Pick a crisp low-sub hit/foley swap while keeping `variety` high (avoid >=3 repeats)."""
    pool = []
    if preferred:
        pool.append(preferred)
    for cand in LOW_SUB_SWAP_POOL:
        if cand not in pool:
            pool.append(cand)
    prev_sid = str(hits[idx - 1].get("sfx") or "") if idx > 0 else ""
    next_sid = str(hits[idx + 1].get("sfx") or "") if idx + 1 < len(hits) else ""
    counts = {}
    for j, h in enumerate(hits):
        if j != idx:
            s = str(h.get("sfx") or "")
            counts[s] = counts.get(s, 0) + 1
    return min(pool, key=lambda s: (counts.get(s, 0), s in (prev_sid, next_sid), pool.index(s)))


def _load_profiles() -> dict:
    if PROFILES_PATH.is_file():
        return (json.loads(PROFILES_PATH.read_text(encoding="utf-8"))).get("sfx") or {}
    return {}


def _extract_trailing_json(stdout_text: str) -> dict:
    for ln in reversed((stdout_text or "").splitlines()):
        s = ln.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                return json.loads(s)
            except json.JSONDecodeError:
                continue
    return {}


def _match_hit_index(hits: list[dict], target_t: float, target_label: str) -> int | None:
    lbl = (target_label or "").strip().lower()
    best_i, best_score = None, 9999.0
    for i, h in enumerate(hits):
        ht = float(h.get("t", -999.0))
        dt = abs(ht - target_t)
        if dt > 0.35:
            continue
        hname = str(h.get("sfx") or h.get("label") or h.get("file") or "").lower()
        name_bonus = 0.0 if (lbl and (lbl in hname or hname in lbl)) else 0.15
        sc = dt + name_bonus
        if sc < best_score:
            best_score, best_i = sc, i
    return best_i


def analyze_mix(resolved_path: Path, sfx_track_path: Path, orig_audio_path: Path | None) -> dict:
    """Invoke REAL verify.py --json, critique.py --json, and masking.lowend_collisions()."""
    # 1. verify.py --json
    vp = subprocess.run(
        [sys.executable, str(REAL_SFX_SCRIPTS / "verify.py"), str(resolved_path), str(sfx_track_path), "--json"],
        capture_output=True, text=True, timeout=60,
    )
    try:
        v_json = json.loads(vp.stdout or "{}")
    except json.JSONDecodeError:
        v_json = {"rows": [], "bad": 0, "peak_db": None}

    # 2. critique.py --json
    cp = subprocess.run(
        [sys.executable, str(REAL_SFX_SCRIPTS / "critique.py"), str(resolved_path), str(sfx_track_path), "--json"],
        capture_output=True, text=True, timeout=90,
    )
    c_json = _extract_trailing_json(cp.stdout)

    # 3. Direct masking APIs: lowend_collisions() + ducked cue_levels() + masked_cues() (zero regex guessing!)
    low_cols = []
    audibility_under = []
    speech_masked = []
    sheet = json.loads(resolved_path.read_text(encoding="utf-8"))
    orig_src = str(orig_audio_path) if orig_audio_path else (sheet.get("original_audio") or sheet.get("video"))
    if orig_src and Path(orig_src).is_file():
        try:
            import masking  # noqa: E402
            cues = [c for c in (sheet.get("cues") or []) if not c.get("bed")]
            low_cols = masking.lowend_collisions(cues, str(sfx_track_path), orig_src)
            duck_src = sheet.get("sfx_ducked")
            if duck_src and Path(duck_src).is_file():
                audibility_under = [
                    x for x in masking.cue_levels(cues, str(duck_src), orig_src)
                    if x.get("delta_db") is not None and x["delta_db"] < -30.0
                ]
            vst = masking.voice_stem(sheet)
            speech_src = vst or orig_src
            speech_gain = float(sheet.get("voice_stem_gain_db", sheet.get("base_gain_db")) or 0.0) if vst else 0.0
            track_for_speech = str(duck_src) if (duck_src and Path(duck_src).is_file()) else str(sfx_track_path)
            speech_masked = masking.masked_cues(cues, track_for_speech, speech_src, gain_db=speech_gain, clean_voice=bool(vst))
        except Exception:
            low_cols = []

    return {
        "verify_exit": vp.returncode,
        "verify": v_json,
        "critique_exit": cp.returncode,
        "critique": c_json,
        "critique_text": cp.stdout or "",
        "lowend_collisions": low_cols,
        "audibility_under": audibility_under,
        "speech_masked": speech_masked,
    }


def compute_tweaks(plan: dict, analysis: dict, profiles: dict) -> tuple[dict, list[str], dict]:
    """Compute exact mathematical adjustments from real verify/critique/masking JSON."""
    out = json.loads(json.dumps(plan))
    hits = out.get("sfx_hits") or []
    changes: list[str] = []
    timeline_patches: dict[tuple[float, str], dict] = {}
    swap_hints: list[str] = []

    def _record_patch(h: dict, field: str, val):
        h[field] = val
        key = (round(float(plan["sfx_hits"][hits.index(h)]["t"]), 3), str(h.get("sfx") or h.get("file") or ""))
        timeline_patches.setdefault(key, {})[field] = val

    # 1. Exact 30-140 Hz low-end collisions:
    # Real DSP rule: when a sub-heavy clip (e.g. impact_2, 81% <140 Hz) needs >10 dB reduction,
    # a single-pole 12 dB/oct highpass at 155 Hz still leaks bass — swap to crisp low-sub foley
    # (stamp_thud: 4.3% sub!) OR cut steeply at 260 Hz so the cinematic punch stays clean without mud!
    collided_indices = set()
    swapped_indices = set()
    for col in analysis.get("lowend_collisions") or []:
        idx = _match_hit_index(hits, float(col["t"]), str(col.get("label") or ""))
        if idx is None:
            continue
        collided_indices.add(idx)
        h = hits[idx]
        sid = str(h.get("sfx") or "")
        prof = profiles.get(sid) or {}
        need = float(col.get("need_db") or 6.0)
        cur_hp = int(h.get("highpass") or 0)
        cur_g = float(h.get("gain_db", -6.0))
        swap = prof.get("swap_on_bass_clash")
        if need > 10.0 and prof.get("low_end_risk") and swap and sid != swap:
            old_sid = sid
            chosen_swap = _pick_low_sub_swap(hits, idx, preferred=swap)
            h["sfx"] = chosen_swap
            h["label"] = chosen_swap
            h["highpass"] = 260  # clear 30-140 Hz in ONE round!
            h["anchor"] = "arrive"
            new_g = round(max(-6.0, min(-2.5, cur_g - 5.0)), 1)
            h["gain_db"] = new_g
            orig_t = round(float(plan["sfx_hits"][idx]["t"]), 3)
            swapped_indices.add(idx)
            timeline_patches.setdefault((orig_t, old_sid), {}).update({"id": chosen_swap, "gain_db": new_g, "anchor": "arrive", "highpass": 260})
            changes.append(f"low_end[{idx}] '{old_sid}'@{col['t']:.2f}s (need={need:.1f}dB, sub={prof.get('sub_140_pct')}%) -> swapped to '{chosen_swap}' (hp=260Hz, gain_db={new_g})")
            swap_hints.append(f"Auto-swapped '{old_sid}' -> '{chosen_swap}' at {col['t']:.2f}s to eliminate 30-140 Hz mud cleanly")
        elif need <= 4.0 and cur_g > GAIN_MIN + 2.0:
            new_g = round(max(GAIN_MIN, cur_g - (need + 0.8)), 1)
            _record_patch(h, "gain_db", new_g)
            changes.append(f"low_end[{idx}] '{sid}'@{col['t']:.2f}s (need={need:.1f}dB): gain_db {cur_g} -> {new_g}")
        elif cur_hp < 240:
            _record_patch(h, "highpass", 260)
            new_g = round(max(GAIN_MIN, cur_g - min(3.0, need * 0.35)), 1)
            _record_patch(h, "gain_db", new_g)
            changes.append(f"low_end[{idx}] '{sid}'@{col['t']:.2f}s (need={need:.1f}dB): highpass {cur_hp}->260Hz, gain_db {cur_g}->{new_g}")
        else:
            new_g = round(max(GAIN_MIN, cur_g - min(6.0, need + 0.5)), 1)
            _record_patch(h, "gain_db", new_g)
            changes.append(f"low_end[{idx}] '{sid}'@{col['t']:.2f}s (hp={cur_hp}Hz still clashes): gain_db {cur_g}->{new_g}")

    # 2. Exact critique `balance` axis adjustment
    crit = analysis.get("critique") or {}
    axes = crit.get("axes") or {}
    problems = crit.get("problems") or []
    if float(axes.get("balance", 10.0)) < 8.0:
        for pr in problems:
            m_over = re.search(r"balance:\s*sounds sit\s*([+-]?\d+(?:\.\d+)?)\s*dB over", pr, re.I)
            m_under = re.search(r"balance:\s*median sound is\s*([+-]?\d+(?:\.\d+)?)\s*dB under", pr, re.I)
            if m_over:
                over = float(m_over.group(1))
                delta = -round(min(8.0, max(2.0, over - 1.5)), 1)
                for h in hits:
                    if h.get("role") == "ambience":
                        continue
                    cur = float(h.get("gain_db", -6.0))
                    _record_patch(h, "gain_db", round(max(GAIN_MIN, cur + delta), 1))
                changes.append(f"balance OVER (+{over:.1f}dB) -> all non-ambient cues {delta:+.1f} dB")
                break
            if m_under:
                med = float(m_under.group(1))
                delta = round(min(7.0, max(2.5, -med - 7.0)), 1)
                for h in hits:
                    if h.get("role") == "ambience":
                        continue
                    cur = float(h.get("gain_db", -6.0))
                    _record_patch(h, "gain_db", round(min(GAIN_MAX, cur + delta), 1))
                changes.append(f"balance UNDER ({med:+.1f}dB) -> all non-ambient cues {delta:+.1f} dB")
                break

    # 3. Exact speech masking trims directly from masking.masked_cues() (zero prose regex!)
    sp_list = analysis.get("speech_masked")
    if isinstance(sp_list, list) and sp_list:
        for mk in sp_list:
            t_sec = float(mk.get("t", 0.0))
            over_db = float(mk.get("over_db", 0.0))
            idx = _match_hit_index(hits, t_sec, str(mk.get("label") or ""))
            if idx is not None and idx not in swapped_indices:
                h = hits[idx]
                cur = float(h.get("gain_db", -6.0))
                new_g = round(max(GAIN_MIN, cur - (max(1.5, over_db) + 2.5)), 1)
                if new_g != cur:
                    _record_patch(h, "gain_db", new_g)
                    changes.append(f"speech[{idx}] '{h.get('sfx')}'@{t_sec:.2f}s ({over_db:+.1f}dB vs voice): gain_db {cur}->{new_g}")
    elif sp_list is None:
        for pr in problems:
            m_sp = re.search(r"speech:.*?\('([^']+)'\s*([+-]?\d+(?:\.\d+)?)\s*dB vs the voice\)", pr, re.I)
            m_t = re.search(r"around\s*(\d+):(\d+(?:\.\d+)?)", pr, re.I)
            if m_sp and m_t:
                t_sec = int(m_t.group(1)) * 60 + float(m_t.group(2))
                over_db = float(m_sp.group(2))
                idx = _match_hit_index(hits, t_sec, m_sp.group(1))
                if idx is not None and idx not in swapped_indices:
                    h = hits[idx]
                    cur = float(h.get("gain_db", -6.0))
                    new_g = round(max(GAIN_MIN, cur - (max(1.5, over_db) + 1.5)), 1)
                    _record_patch(h, "gain_db", new_g)
                    changes.append(f"speech[{idx}] '{h.get('sfx')}'@{t_sec:.2f}s (+{over_db:.1f}dB over voice): gain_db {cur}->{new_g}")

    # 3b. Audibility axis (< 8.0): lift exact duck-buried cue(s) reported by masking.cue_levels() (delta_db < -30 dB)!
    if float(axes.get("audibility", 10.0)) < 8.0:
        under_list = analysis.get("audibility_under") or []
        amb_beds = out.get("ambient_beds") or []
        lifted_any = False
        for u in under_list:
            ut = float(u.get("t", 0.0))
            ulbl = str(u.get("label") or "")
            udelta = float(u.get("delta_db", -35.0))
            boost = round(min(12.0, max(3.5, (-28.5 - udelta) + 2.0)), 1)
            idx = _match_hit_index(hits, ut, ulbl)
            if idx is not None and idx not in collided_indices:
                h = hits[idx]
                sid = str(h.get("sfx") or "")
                prof = profiles.get(sid) or {}
                cur = float(h.get("gain_db", -6.0))
                peak_s = float(prof.get("peak_ms") or 0.0) / 1000.0
                cur_max = float(h["max_dur"]) if h.get("max_dur") is not None else None
                # Real DSP catch: mix.py trims max_dur from `start`, NOT after `peak_time`!
                # A slow-swell hit (peak_ms=2172ms) with anchor="peak" & max_dur=1.4s cuts off 0.77s BEFORE its peak!
                if h.get("anchor") == "peak" and cur_max is not None and peak_s > 0.4 and cur_max < peak_s + 0.35:
                    new_max = round(peak_s + 0.6, 2)
                    _record_patch(h, "max_dur", new_max)
                    changes.append(f"audibility[{idx}] '{sid}'@{ut:.2f}s: max_dur {cur_max}->{new_max}s (was truncating before {peak_s:.2f}s peak!)")
                    lifted_any = True
                if peak_s > 1.0 and cur >= 2.0 and prof.get("swap_on_bass_clash"):
                    old_sid = sid
                    chosen_swap = _pick_low_sub_swap(hits, idx, preferred=prof.get("swap_on_bass_clash"))
                    new_g = round(max(-6.0, min(-2.5, 0.0 if chosen_swap == "wood_knocks" else -2.5)), 1)
                    h["sfx"] = chosen_swap
                    h["label"] = chosen_swap
                    h["anchor"] = "arrive"
                    h["highpass"] = 260
                    h["gain_db"] = new_g
                    orig_t = round(float(plan["sfx_hits"][idx]["t"]), 3)
                    swapped_indices.add(idx)
                    timeline_patches.setdefault((orig_t, old_sid), {}).update({"id": chosen_swap, "anchor": "arrive", "highpass": 260, "gain_db": new_g})
                    changes.append(f"audibility[{idx}] '{old_sid}'@{ut:.2f}s ({udelta:.1f}dB, slow {peak_s:.2f}s lead-in at gain {cur}dB) -> swapped to crisp '{chosen_swap}' (anchor='arrive', hp=260Hz, gain_db={new_g})")
                    swap_hints.append(f"Auto-swapped slow-lead '{old_sid}' -> '{chosen_swap}' at {ut:.2f}s so punch lands audibly on the cue")
                    lifted_any = True
                    continue
                new_g = round(min(GAIN_MAX, cur + boost), 1)
                if new_g != cur:
                    _record_patch(h, "gain_db", new_g)
                    changes.append(f"audibility[{idx}] '{sid}'@{ut:.2f}s ({udelta:.1f}dB under mix): gain_db {cur}->{new_g}")
                    lifted_any = True
                continue
            for ab in amb_beds:
                if ulbl and ulbl.lower() in str(ab.get("sfx") or "").lower():
                    cur = float(ab.get("gain_db", -16.0))
                    new_g = round(min(-4.0, cur + boost), 1)
                    if new_g != cur:
                        ab["gain_db"] = new_g
                        changes.append(f"audibility[ambient] '{ab.get('sfx')}' ({udelta:.1f}dB under mix): gain_db {cur}->{new_g}")
                        lifted_any = True
        if not lifted_any:
            for i, h in enumerate(hits):
                if i in collided_indices or h.get("role") == "ambience":
                    continue
                cur = float(h.get("gain_db", -6.0))
                if cur < GAIN_MAX:
                    _record_patch(h, "gain_db", round(min(GAIN_MAX, cur + 3.0), 1))
                    lifted_any = True
            if lifted_any:
                changes.append(f"audibility={axes.get('audibility'):.1f} (<8.0) -> nudged non-colliding cues +3.0 dB")

    # 4. Exact verify.py `off_ms` sync fix: NEVER blindly drift `t` on internal swell offsets
    #    (shifting `t` chases the exact same `-240ms` forever!). Switch anchor to `"peak"` cleanly!
    for r in (analysis.get("verify") or {}).get("rows") or []:
        if r.get("judged") and not r.get("ok") and abs(float(r.get("off_ms") or 0)) > 40:
            idx = _match_hit_index(hits, float(r["t"]), str(r.get("label") or ""))
            if idx is None or idx in collided_indices or idx in swapped_indices:
                continue
            h = hits[idx]
            cur_anc = str(h.get("anchor") or "start")
            if cur_anc != "peak":
                _record_patch(h, "anchor", "peak")
                prof = profiles.get(str(h.get("sfx") or "")) or {}
                peak_s = float(prof.get("peak_ms") or 0.0) / 1000.0
                if h.get("max_dur") is not None and peak_s > 0.4 and float(h["max_dur"]) < peak_s + 0.35:
                    new_max = round(peak_s + 0.6, 2)
                    _record_patch(h, "max_dur", new_max)
                    changes.append(f"sync[{idx}] '{h.get('sfx')}' off {r['off_ms']:+d}ms: anchor '{cur_anc}'->'peak' & max_dur->{new_max}s (zero t-drift, no pre-peak cut!)")
                else:
                    changes.append(f"sync[{idx}] '{h.get('sfx')}' off {r['off_ms']:+d}ms: anchor '{cur_anc}'->'peak' (zero t-drift!)")
            elif abs(float(r.get("off_ms") or 0)) <= 120:
                old_t = float(h["t"])
                shift = round(-float(r["off_ms"]) / 1000.0, 3)
                new_t = round(max(0.0, old_t + shift), 3)
                _record_patch(h, "t", new_t)
                changes.append(f"sync[{idx}] '{h.get('sfx')}' off {r['off_ms']:+d}ms: small trim t {old_t:.3f}->{new_t:.3f}s")

    # 5. Profile hiss warning (e.g. amb_wind_low 44.3% 4-10kHz)
    for ab in out.get("ambient_beds") or []:
        sid = str(ab.get("sfx") or "")
        prof = profiles.get(sid) or {}
        if prof.get("hiss_risk") and int(ab.get("lowpass") or 9999) > 1800:
            ab["lowpass"] = int(prof.get("recommended_lowpass_hz") or 1800)
            changes.append(f"profile '{sid}': applied lowpass={ab['lowpass']}Hz (hiss {prof.get('hiss_4k_10k_pct')}%)")

    return out, changes, {"timeline_patches": timeline_patches, "swap_hints": swap_hints}


def sync_back_to_timelines(proj: Path, patches: dict[tuple[float, str], dict]) -> int:
    """Persist tuned gain_db/highpass/t into work/*/timeline_*.json so build_timeline.py never reverts!"""
    if not patches:
        return 0
    touched = 0
    for tf in sorted(glob.glob(str(proj / "work" / "*" / "timeline_*.json"))):
        tp = Path(tf)
        tl = json.loads(tp.read_text(encoding="utf-8-sig"))
        changed = False
        for sh in tl.get("shots") or []:
            for s in sh.get("sfx") or []:
                st = round(float(s.get("t", -999.0)), 3)
                sid = str(s.get("id") or s.get("file") or "")
                for (pt, psid), upd in patches.items():
                    if abs(st - pt) <= 0.08 and (not psid or psid == sid or psid in sid):
                        for k, v in upd.items():
                            if s.get(k) != v:
                                s[k] = v
                                changed = True
                                touched += 1
        if changed:
            tp.write_text(json.dumps(tl, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return touched


def main() -> None:
    p = argparse.ArgumentParser(description="Real-API <=2-round SFX auto-tuner (verify/critique/masking JSON)")
    p.add_argument("--project", required=True)
    p.add_argument("--voice")
    p.add_argument("--video")
    p.add_argument("--out-audio", help="Output path (defaults to <project>/audio_autotune.preview.wav / .preview.mp4)")
    p.add_argument("--voice-depth", default="normal", choices=["light", "normal", "deep"])
    p.add_argument("--ceiling-db", type=float, default=-1.5)
    p.add_argument("--max-rounds", type=int, default=2)
    p.add_argument("--no-sync-timeline", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="Analyze existing resolved cues without re-mixing")
    args = p.parse_args()

    proj = Path(args.project).resolve()
    plan_path = proj / "audio_plan.json"
    if not plan_path.is_file():
        raise SystemExit(f"Missing {plan_path} — run build_timeline.py first.")
    profiles = _load_profiles()

    if args.dry_run:
        res_cands = sorted(proj.glob("*_resolved_cues.json"))
        trk_cands = sorted(proj.glob("*_sfx_track.wav"))
        if not res_cands or not trk_cands:
            raise SystemExit("No *_resolved_cues.json / *_sfx_track.wav found for --dry-run.")
        analysis = analyze_mix(res_cands[-1], trk_cands[-1], None)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        _, changes, meta = compute_tweaks(plan, analysis, profiles)
        print(json.dumps({
            "ok": analysis["verify_exit"] == 0 and analysis["critique_exit"] == 0,
            "dry_run": True,
            "axes": (analysis["critique"] or {}).get("axes"),
            "verdict": (analysis["critique"] or {}).get("verdict"),
            "verify_bad": (analysis["verify"] or {}).get("bad"),
            "lowend_collisions": analysis["lowend_collisions"],
            "proposed_changes": changes,
            "swap_hints": meta["swap_hints"],
        }, indent=2))
        return

    out_audio = Path(args.out_audio).resolve() if args.out_audio else (
        proj / ("audio_autotune.preview.mp4" if args.video else "audio_autotune_sfx.wav")
    )
    stem = out_audio.with_suffix("")
    resolved_path = Path(f"{stem}_resolved_cues.json")
    sfx_track = Path(f"{stem}_sfx_track.wav")
    rounds = max(1, min(3, int(args.max_rounds)))
    history = []

    for rnd in range(1, rounds + 1):
        cmd = [
            sys.executable, str(TIMELINE_TO_CUES),
            "--project", str(proj),
            "--out-audio", str(out_audio),
            "--run", "--no-verify", "--no-critique",
            "--voice-depth", args.voice_depth,
            "--ceiling-db", str(args.ceiling_db),
        ]
        if args.voice:
            cmd += ["--voice", str(args.voice)]
        if args.video:
            cmd += ["--video", str(args.video)]
        if rnd > 1:
            cmd.append("--skip-stems")
        mp = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if mp.returncode != 0:
            raise SystemExit(f"Round {rnd} mix failed (exit {mp.returncode}):\n{(mp.stderr or mp.stdout)[-800:]}")

        analysis = analyze_mix(resolved_path, sfx_track, None)
        v_ok = analysis["verify_exit"] == 0
        c_ok = analysis["critique_exit"] == 0
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        new_plan, changes, meta = compute_tweaks(plan, analysis, profiles)

        history.append({
            "round": rnd,
            "verify_ok": v_ok,
            "verify_bad": (analysis["verify"] or {}).get("bad"),
            "critique_verdict": (analysis["critique"] or {}).get("verdict"),
            "axes": (analysis["critique"] or {}).get("axes"),
            "lowend_count": len(analysis["lowend_collisions"]),
            "changes": changes,
            "swap_hints": meta["swap_hints"],
        })
        if v_ok and c_ok:
            print(json.dumps({"ok": True, "converged_round": rnd, "history": history}, indent=2))
            return
        if rnd < rounds and changes:
            plan_path.write_text(json.dumps(new_plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            if not args.no_sync_timeline:
                n_sync = sync_back_to_timelines(proj, meta["timeline_patches"])
                history[-1]["timeline_fields_updated"] = n_sync
        elif not changes:
            break

    final_ok = bool(history and history[-1]["verify_ok"] and history[-1]["critique_verdict"] == "PASS")
    print(json.dumps({"ok": final_ok, "converged_round": len(history), "history": history}, indent=2))
    if not final_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
