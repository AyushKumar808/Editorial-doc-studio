#!/usr/bin/env python3
"""
Two-Mode Automated Pacing, Reading-Hold & Restraint Gate (`check_pacing.py`).
Enforces the Golden Middle Ground — BOTH floors (never slow/boring) AND ceilings
(never over-cut AI reel / SFX spam!):

  HOOK mode (0:00–1:00 trailer):
    avg cut 2.2–4.5s | max shot <= 7.5s | min shot >= 1.5s | screenshot >= 2.5s
    SFX 14–26/min | flashes <= 18/min | shakes <= 10/min | real media >= 10/min

  BODY mode (1:00+ documentary explanation & data):
    avg cut 4.8–8.0s | max shot <= 11.5s | min shot >= 2.8s | screenshot >= 5.0s
    SFX 7–15/min | flashes <= 4.5/min | shakes <= 3.5/min | real media >= 6/min

Exits with code 1 if ANY chapter breaks its floor or ceiling.
"""

import argparse
import json
import os

MODES = {
    "hook": {
        "min_avg_cut": 2.2,
        "max_avg_cut": 4.5,
        "max_single_shot": 7.5,
        "min_single_shot": 1.5,
        "min_screenshot_hold": 2.5,
        "min_sfx_pm": 14.0,
        "max_sfx_pm": 26.0,
        "max_flash_pm": 18.0,
        "max_shake_pm": 10.0,
        "min_media_pm": 10.0,
    },
    "body": {
        "min_avg_cut": 4.8,
        "max_avg_cut": 8.0,
        "max_single_shot": 11.5,
        "min_single_shot": 2.8,
        "min_screenshot_hold": 5.0,
        "min_sfx_pm": 7.0,
        "max_sfx_pm": 15.0,
        "max_flash_pm": 4.5,
        "max_shake_pm": 3.5,
        "min_media_pm": 6.0,
    },
}


def resolve_mode(raw_mode: str | None, start: float, override: str | None) -> tuple[str, bool]:
    if override in MODES:
        return override, False
    if raw_mode and raw_mode.lower() in MODES:
        return raw_mode.lower(), False
    # Safe default: NEVER guess 'hook' from start < 60s (sliced middle clips start at 0.0!).
    return "body", True


def check_chapter(cid: str, start: float, end: float, shots: list[dict], bridge_sfx: list[dict], mode: str) -> list[str]:
    cfg = MODES[mode]
    dur = max(0.1, end - start)
    mins = dur / 60.0
    errs = []
    if not shots:
        return [f"[{cid} ({mode})] ZERO shots defined!"]

    shot_durs = [float(s["end"]) - float(s["t"]) for s in shots]
    avg_cut = dur / len(shots)
    max_shot = max(shot_durs)
    min_shot = min(shot_durs)

    sfx_count = sum(len(s.get("sfx") or []) for s in shots) + len(bridge_sfx or [])
    sfx_pm = sfx_count / mins
    flash_count = sum(1 for s in shots if s.get("flash", False) and float(s["t"]) > 0.0)
    flash_pm = flash_count / mins
    shake_count = sum(1 for s in shots if s.get("shake", False))
    shake_pm = shake_count / mins

    media_placements = 0
    for s in shots:
        # Planning estimate only. V2 production re-counts visible, sourced images.
        media_placements += len(set(s.get("media_ids") or []))
    media_pm = media_placements / mins

    # Avg cut floor + ceiling
    if avg_cut < cfg["min_avg_cut"]:
        errs.append(f"[{cid} ({mode})] Avg cut {avg_cut:.1f}s < {cfg['min_avg_cut']:.1f}s (over-cut / too fast!)")
    if avg_cut > cfg["max_avg_cut"]:
        errs.append(f"[{cid} ({mode})] Avg cut {avg_cut:.1f}s > {cfg['max_avg_cut']:.1f}s (too slow!)")

    # Single-shot floor + ceiling
    if max_shot > cfg["max_single_shot"]:
        errs.append(f"[{cid} ({mode})] Longest shot {max_shot:.1f}s > {cfg['max_single_shot']:.1f}s (split or add internal beats!)")
    short_shots = [(s["t"], d) for s, d in zip(shots, shot_durs) if d < cfg["min_single_shot"]]
    if short_shots:
        ex = ", ".join(f"t={t:.1f}s({d:.1f}s)" for t, d in short_shots[:4])
        errs.append(f"[{cid} ({mode})] {len(short_shots)} shot(s) shorter than {cfg['min_single_shot']:.1f}s reading floor: {ex}")

    # Screenshot reading-time rule
    short_ss = [
        (s["t"], d) for s, d in zip(shots, shot_durs)
        if (s.get("kind") or "").lower() == "screenshot" and d < cfg["min_screenshot_hold"]
    ]
    if short_ss:
        ex = ", ".join(f"t={t:.1f}s({d:.1f}s)" for t, d in short_ss[:4])
        errs.append(f"[{cid} ({mode})] {len(short_ss)} proof screenshot(s) shorter than {cfg['min_screenshot_hold']:.1f}s hold: {ex}")

    # SFX floor + ceiling
    if sfx_pm < cfg["min_sfx_pm"]:
        errs.append(f"[{cid} ({mode})] SFX {sfx_pm:.1f}/min < {cfg['min_sfx_pm']:.1f}/min (too dry!)")
    if sfx_pm > cfg["max_sfx_pm"]:
        errs.append(f"[{cid} ({mode})] SFX {sfx_pm:.1f}/min > {cfg['max_sfx_pm']:.1f}/min (SFX spam — hurts voiceover clarity!)")

    # Flash & shake restraint ceilings
    if flash_pm > cfg["max_flash_pm"]:
        errs.append(f"[{cid} ({mode})] Optical flashes {flash_pm:.1f}/min > {cfg['max_flash_pm']:.1f}/min (flash fatigue!)")
    if shake_pm > cfg["max_shake_pm"]:
        errs.append(f"[{cid} ({mode})] Camera shakes {shake_pm:.1f}/min > {cfg['max_shake_pm']:.1f}/min (too shaky!)")

    # Real media floor
    if media_pm < cfg["min_media_pm"]:
        errs.append(f"[{cid} ({mode})] Declared media {media_pm:.1f}/min < {cfg['min_media_pm']:.1f}/min (needs more proof/photos!)")

    # Anti-monotony: no 3+ identical consecutive layouts
    streak = 1
    prev_layout = None
    for s in shots:
        ly = s.get("layout")
        if ly and ly == prev_layout:
            streak += 1
            if streak >= 3:
                errs.append(f"[{cid} ({mode})] 3+ consecutive identical layouts ('{ly}') near t={s['t']:.1f}s")
        else:
            streak = 1
        prev_layout = ly

    # Anti-repetition: no identical media_id back-to-back unless marked "continuation": true
    ordered = sorted(shots, key=lambda x: float(x["t"]))
    for i in range(len(ordered) - 1):
        cur_s, nxt_s = ordered[i], ordered[i + 1]
        if nxt_s.get("continuation") or cur_s.get("continuation"):
            continue
        overlap_ids = sorted(set(cur_s.get("media_ids") or []) & set(nxt_s.get("media_ids") or []))
        if overlap_ids:
            errs.append(
                f"[{cid} ({mode})] Consecutive repeat of media_id(s) {overlap_ids} between t={float(cur_s['t']):.1f}s and t={float(nxt_s['t']):.1f}s "
                f"(pick a distinct source or mark continuation: true)"
            )

    # Shot continuity: detect internal gaps or overlaps inside chapter
    for i in range(len(ordered) - 1):
        cur_end = float(ordered[i]["end"])
        nxt_start = float(ordered[i + 1]["t"])
        if nxt_start - cur_end > 0.35:
            errs.append(f"[{cid} ({mode})] Timeline gap of {nxt_start - cur_end:.2f}s between {cur_end:.2f}s and {nxt_start:.2f}s")
        elif cur_end - nxt_start > 0.35:
            errs.append(f"[{cid} ({mode})] Timeline overlap of {cur_end - nxt_start:.2f}s between {nxt_start:.2f}s and {cur_end:.2f}s")
    if float(ordered[0]["t"]) - start > 0.5:
        errs.append(f"[{cid} ({mode})] Chapter start gap: first shot begins at {float(ordered[0]['t']):.2f}s (chapter start {start:.2f}s)")
    if end - float(ordered[-1]["end"]) > 0.5:
        errs.append(f"[{cid} ({mode})] Chapter tail gap: last shot ends at {float(ordered[-1]['end']):.2f}s (chapter end {end:.2f}s)")

    # Soft visual-variety advisories (WARN only — never wrongly blocks history/data-heavy topics)
    warns = []
    kind_streak = 1
    prev_kind = None
    kind_counts: dict[str, int] = {}
    for s in ordered:
        kd = (s.get("kind") or "").lower().strip()
        if not kd:
            kind_streak = 1
            prev_kind = None
            continue
        kind_counts[kd] = kind_counts.get(kd, 0) + 1
        if kd == prev_kind:
            kind_streak += 1
            if kind_streak == 3:
                warns.append(f"[{cid} ({mode})] 3+ consecutive '{kd}' shots near t={float(s['t']):.1f}s (mix in proof/map/chart/video for retention)")
        else:
            kind_streak = 1
        prev_kind = kd
    if len(ordered) >= 6:
        top_kind, top_n = max(kind_counts.items(), key=lambda kv: kv[1], default=("", 0))
        if top_kind and (top_n / len(ordered)) > 0.75:
            warns.append(f"[{cid} ({mode})] {top_n}/{len(ordered)} shots ({100*top_n/len(ordered):.0f}%) are '{top_kind}' — consider mixing another visual bucket")
        vid_dur = sum(float(s["end"]) - float(s["t"]) for s in ordered if (s.get("kind") or "").lower().strip() == "video")
        vid_pct = vid_dur / dur if dur > 0 else 0.0
        if vid_pct > 0.45:
            warns.append(f"[{cid} ({mode})] Moving video is {100*vid_pct:.0f}% of duration (>45% soft cap — risk of generic stock-reel feel)")
        elif vid_dur == 0.0:
            warns.append(f"[{cid} ({mode})] 0% moving video — consider adding 10-35% real B-roll/newsreel when suitable clips exist")

    status = "FAIL" if errs else "PASS"
    print(
        f"{status:4s} | {cid:10s} [{mode:4s}] | {dur:5.1f}s | {len(shots):2d} cuts (avg {avg_cut:4.1f}s, {min_shot:3.1f}..{max_shot:4.1f}s) "
        f"| SFX {sfx_pm:4.1f}/m | Flash {flash_pm:4.1f}/m | Shake {shake_pm:3.1f}/m | Media {media_pm:4.1f}/m"
    )
    for w in warns:
        print(f"  WARN | {w}")
    return errs


def main():
    p = argparse.ArgumentParser(description="Two-mode (hook vs body) pacing & restraint gate")
    p.add_argument("--timeline", required=True, help="Either timeline_chXX.json or merged timeline_master.json")
    p.add_argument("--mode", choices=["hook", "body"], help="Force mode override (default: per-chapter explicit 'mode', else safe default 'body' — never guesses 'hook' from start < 60s)")
    args = p.parse_args()

    data = json.load(open(args.timeline, "r", encoding="utf-8"))
    all_errs = []

    if "chapters" in data and "shots" in data:
        for ch in data["chapters"]:
            cid = ch["chapter"]
            st, en = float(ch["start"]), float(ch["end"])
            mode, defaulted = resolve_mode(ch.get("mode"), st, args.mode)
            if defaulted:
                print(f"  NOTE: [{cid}] omitted 'mode' -> safely defaulted to 'body' (declare 'mode': 'hook' ONLY for a true video opening trailer).")
            ch_shots = [s for s in data["shots"] if s.get("chapter") == cid]
            all_errs.extend(check_chapter(cid, st, en, ch_shots, ch.get("bridge_sfx") or [], mode))
    else:
        st, en = float(data["start"]), float(data["end"])
        mode, defaulted = resolve_mode(data.get("mode"), st, args.mode)
        if defaulted:
            print(f"  NOTE: [{data.get('chapter', os.path.basename(args.timeline))}] omitted 'mode' -> safely defaulted to 'body' (declare 'mode': 'hook' ONLY for a true video opening trailer).")
        all_errs.extend(
            check_chapter(
                data.get("chapter", os.path.basename(args.timeline)),
                st, en, data.get("shots", []), data.get("bridge_sfx", []), mode,
            )
        )

    if all_errs:
        print(f"\nPACING GATE FAILED ({len(all_errs)} issues):")
        for e in all_errs:
            print("  ✕", e)
        raise SystemExit(1)
    print("\nPACING GATE PASSED!")


if __name__ == "__main__":
    main()
