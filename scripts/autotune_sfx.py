#!/usr/bin/env python3
"""
One-Shot SFX Auto-Tuner (`autotune_sfx.py`) — replaces 10-12 blind preview-sound guesses
with <= 2 deterministic measurement-driven adjustment rounds!

Reads `<project>/audio_plan.json`, runs `timeline_to_cues.py --run` (with timeout), parses
the real `*_resolved_cues.json`, `verify.py` output, and `audio_critique.md`, then applies
bounded surgical tweaks:
  - Too loud/clipping cue  -> nudge `gain_db` down (-2.0..-3.5 dB)
  - Buried/quiet cue       -> nudge `gain_db` up (+1.5..+3.0 dB, capped safely)
  - Low-end collision      -> add/bump `highpass: 75..95` (never chokes punch at 220 Hz!)
  - Hissy ambience warning -> flag/swap suggestion (`amb_wind_low` -> `lowpass: 1800` or `amb_room_tone`)
  - Stops early as soon as mix passes cleanly or after `--max-rounds` (default 2).
"""

from __future__ import annotations

import argparse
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

GAIN_MIN, GAIN_MAX = -24.0, 4.0


def parse_mix_diagnostics(log_text: str, resolved_path: Path | None) -> dict:
    """Extract actionable cue-level findings from mix/verify/critique logs."""
    diag = {
        "lufs": None,
        "peak_dbtp": None,
        "sfx_cut_db": None,
        "too_quiet": [],
        "too_loud": [],
        "low_end_clash": [],
        "sync_misses": [],
        "swap_hints": [],
    }
    m_lufs = re.search(r"final\s+(-?\d+(?:\.\d+)?)\s*LUFS", log_text, re.I)
    if m_lufs:
        diag["lufs"] = float(m_lufs.group(1))
    m_pk = re.search(r"true peak\s+(-?\d+(?:\.\d+)?)\s*dBTP", log_text, re.I)
    if m_pk:
        diag["peak_dbtp"] = float(m_pk.group(1))
    m_cut = re.search(r"SFX under speech.*?:\s*(\d+(?:\.\d+)?)\s*dB off", log_text, re.I)
    if m_cut:
        diag["sfx_cut_db"] = float(m_cut.group(1))

    for ln in log_text.splitlines():
        low = ln.lower()
        m_cue = re.search(r"cue\s+#?(\d+)", ln, re.I)
        if ("too quiet" in low or "nearly gone" in low or "buried" in low) and m_cue:
            diag["too_quiet"].append(int(m_cue.group(1)))
        if ("too loud" in low or "overshoot" in low or "clips" in low) and m_cue:
            diag["too_loud"].append(int(m_cue.group(1)))
        if ("low-end" in low or "mud" in low or "collision" in low) and m_cue:
            diag["low_end_clash"].append(int(m_cue.group(1)))
        if "off by" in low and m_cue:
            diag["sync_misses"].append({"cue": int(m_cue.group(1)), "line": ln.strip()[:140]})

    if resolved_path and resolved_path.is_file():
        try:
            data = json.loads(resolved_path.read_text(encoding="utf-8"))
            cues = data.get("cues") if isinstance(data, dict) else data
            for c in (cues or []):
                lbl = str(c.get("label") or c.get("file") or "")
                if "amb_wind_low" in lbl:
                    diag["swap_hints"].append("amb_wind_low has 44.3% 4-10kHz hiss/cicadas — keep lowpass<=1800 or swap to amb_room_tone")
        except Exception:
            pass
    return diag


def propose_plan_tweaks(plan: dict, diag: dict) -> tuple[dict, list[str]]:
    """Apply bounded deterministic tweaks to a copy of audio_plan.json."""
    out = json.loads(json.dumps(plan))
    hits = out.get("sfx_hits") or []
    changes: list[str] = []

    if diag.get("sfx_cut_db") is not None and diag["sfx_cut_db"] > 6.5:
        for h in hits:
            if h.get("role") == "ambience":
                continue
            cur = float(h.get("gain_db", -4.0))
            nxt = round(min(GAIN_MAX, cur + 1.8), 1)
            if nxt != cur:
                h["gain_db"] = nxt
        changes.append(f"sfx_cut_db={diag['sfx_cut_db']:.1f}dB (>6.5dB) -> nudged non-ambient SFX +1.8 dB")

    for idx in sorted(set(diag.get("too_loud") or [])):
        if 0 <= idx < len(hits):
            cur = float(hits[idx].get("gain_db", -4.0))
            hits[idx]["gain_db"] = round(max(GAIN_MIN, cur - 2.5), 1)
            changes.append(f"hit[{idx}] ({hits[idx].get('sfx', 'local')}) gain_db {cur} -> {hits[idx]['gain_db']}")

    for idx in sorted(set(diag.get("too_quiet") or [])):
        if 0 <= idx < len(hits):
            cur = float(hits[idx].get("gain_db", -4.0))
            hits[idx]["gain_db"] = round(min(GAIN_MAX, cur + 2.0), 1)
            changes.append(f"hit[{idx}] ({hits[idx].get('sfx', 'local')}) gain_db {cur} -> {hits[idx]['gain_db']}")

    for idx in sorted(set(diag.get("low_end_clash") or [])):
        if 0 <= idx < len(hits):
            cur_hp = int(hits[idx].get("highpass", 65))
            if cur_hp < 95:
                hits[idx]["highpass"] = min(95, cur_hp + 20)
                changes.append(f"hit[{idx}] ({hits[idx].get('sfx', 'local')}) highpass {cur_hp} -> {hits[idx]['highpass']} Hz")

    if diag.get("peak_dbtp") is not None and diag["peak_dbtp"] > -1.0:
        for h in hits:
            if h.get("role") in ("hit", "whoosh"):
                cur = float(h.get("gain_db", -4.0))
                h["gain_db"] = round(max(GAIN_MIN, cur - 1.5), 1)
        changes.append(f"true_peak={diag['peak_dbtp']:.1f} dBTP (>-1.0) -> trimmed hit/whoosh -1.5 dB")

    return out, changes


def main() -> None:
    p = argparse.ArgumentParser(description="Bounded <=2-round SFX auto-tuner using real mix/verify/critique output")
    p.add_argument("--project", required=True, help="Project folder containing audio_plan.json")
    p.add_argument("--voice", help="Optional voiceover override")
    p.add_argument("--video", help="Optional silent MP4 to mux")
    p.add_argument("--max-rounds", type=int, default=2)
    p.add_argument("--dry-run", action="store_true", help="Analyze existing _audio_mix.log without re-running mix")
    args = p.parse_args()

    proj = Path(args.project).resolve()
    plan_path = proj / "audio_plan.json"
    if not plan_path.is_file():
        raise SystemExit(f"Missing {plan_path} — run build_timeline.py first.")

    if args.dry_run:
        log_p = proj / "_audio_mix.log"
        log_txt = log_p.read_text(encoding="utf-8", errors="replace") if log_p.is_file() else ""
        res_cands = sorted(proj.glob("*_resolved_cues.json"))
        diag = parse_mix_diagnostics(log_txt, res_cands[0] if res_cands else None)
        _, changes = propose_plan_tweaks(json.loads(plan_path.read_text(encoding="utf-8")), diag)
        print(json.dumps({"ok": True, "dry_run": True, "diag": diag, "proposed_changes": changes}, indent=2))
        return

    rounds = max(1, min(2, int(args.max_rounds)))
    history = []
    for rnd in range(1, rounds + 1):
        cmd = [sys.executable, str(TIMELINE_TO_CUES), "--project", str(proj), "--run", "--voice-depth", "light"]
        if args.voice:
            cmd += ["--voice", str(args.voice)]
        if args.video:
            cmd += ["--video", str(args.video)]
        if rnd > 1:
            cmd.append("--skip-stems")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        log_p = proj / "_audio_mix.log"
        log_txt = (log_p.read_text(encoding="utf-8", errors="replace") if log_p.is_file() else "") + "\n" + (proc.stdout or "") + "\n" + (proc.stderr or "")
        res_cands = sorted(proj.glob("*_resolved_cues.json"))
        diag = parse_mix_diagnostics(log_txt, res_cands[-1] if res_cands else None)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        new_plan, changes = propose_plan_tweaks(plan, diag)
        history.append({"round": rnd, "exit": proc.returncode, "lufs": diag["lufs"], "peak_dbtp": diag["peak_dbtp"], "changes": changes, "swap_hints": diag["swap_hints"]})
        if proc.returncode == 0 and not changes:
            print(json.dumps({"ok": True, "converged_round": rnd, "history": history}, indent=2))
            return
        if rnd < rounds and changes:
            plan_path.write_text(json.dumps(new_plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(json.dumps({"ok": history[-1]["exit"] == 0, "converged_round": rounds, "history": history}, indent=2))
    if history[-1]["exit"] != 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
