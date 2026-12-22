#!/usr/bin/env python3
"""
Unified Single-Source-of-Truth Timeline & Shared-File Merger (`build_timeline.py`).
Safely merges isolated chunk worker outputs (`work/chXX/*.json`) into global master files
so ZERO child agents ever race/overwrite shared JSONs AND animation/flash/shake/SFX
NEVER drift by even 1 millisecond!

Reads inside `<project>/`:
  - bgm_map.json                     (global continuous BGM arc)
  - work/chXX/timeline_chXX.json     (per-chapter shots, cuts, shakes, SFX)
  - work/chXX/facts_chXX.json        (optional per-chapter fact sheets)
  - work/chXX/manifest_chXX.json     (optional per-chapter verified image manifests)

Writes inside `<project>/`:
  - timeline_master.json             (merged shots + chapters + boundary report)
  - timeline_master.js               (exports CUT_TIMES, HIT_TIMES, CHAPTERS for index.html)
  - audio_plan.json                  (global continuous BGM + ALL merged SFX hits)
  - audio_credits.json               (auto-emitted from local PC DB for used BGM IDs)
  - facts_master.json                (merged if any facts_chXX.json exist)
  - assets_manifest.json             (deduplicated merge if any manifest_chXX.json exist)
"""

import argparse
import glob
import json
import os
import subprocess
import sys

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    args = p.parse_args()

    proj = os.path.abspath(args.project)
    work_dir = os.path.join(proj, "work")
    tl_files = sorted(glob.glob(os.path.join(work_dir, "*", "timeline_*.json")))
    if not tl_files:
        raise SystemExit(f"No work/chXX/timeline_*.json files found inside {proj}")

    chapters = []
    all_shots = []
    cut_times = set()
    hit_times = set()
    sfx_hits = []
    boundary_warnings = []

    raw_chapters = []
    for tf in tl_files:
        d = json.load(open(tf, "r", encoding="utf-8"))
        raw_chapters.append((float(d["start"]), d))
    raw_chapters.sort(key=lambda x: x[0])

    prev_end = None
    for _, ch in raw_chapters:
        cid = ch["chapter"]
        st, en = float(ch["start"]), float(ch["end"])
        label = ch.get("label") or cid.upper()
        if prev_end is not None and abs(st - prev_end) > 0.25:
            boundary_warnings.append(f"Boundary gap/overlap before {cid}: prev_end={prev_end:.2f}s vs start={st:.2f}s")
        prev_end = en
        raw_mode = (ch.get("mode") or "").lower()
        mode = raw_mode if raw_mode in ("hook", "body") else "body"
        if not raw_mode:
            print(f"  NOTE: [{cid}] omitted 'mode' -> defaulted safely to 'body' (set 'mode': 'hook' explicitly only for true opening trailer).")
        chapters.append({
            "chapter": cid,
            "start": st,
            "end": en,
            "label": label,
            "mode": mode,
            "full_video_offset": float(ch.get("full_video_offset", 0.0)),
            "bridge_sfx": ch.get("bridge_sfx") or [],
        })

        for shot in ch.get("shots", []):
            ts = round(float(shot["t"]), 3)
            te = round(float(shot["end"]), 3)
            all_shots.append({**shot, "chapter": cid, "t": ts, "end": te})
            if shot.get("flash", False) and ts > 0.0:
                cut_times.add(round(ts, 2))
            if shot.get("shake"):
                hit_t = round(float(shot["shake_t"]) if shot.get("shake_t") is not None else ts, 2)
                hit_times.add(hit_t)
            for s in shot.get("sfx") or []:
                sfx_hits.append({
                    "t": round(float(s.get("t", ts)), 2),
                    "sfx": s["id"],
                    "gain": float(s.get("gain", 0.44)),
                    "max_dur": float(s.get("max_dur", 1.0)),
                })

        # Optional chapter-edge bridge SFX (e.g. riser before boundary / whoosh across edge)
        for s in ch.get("bridge_sfx") or []:
            sfx_hits.append({
                "t": round(float(s["t"]), 2),
                "sfx": s["id"],
                "gain": float(s.get("gain", 0.40)),
                "max_dur": float(s.get("max_dur", 1.4)),
            })

    all_shots.sort(key=lambda x: x["t"])
    sfx_hits.sort(key=lambda x: x["t"])
    cut_list = sorted(cut_times)
    hit_list = sorted(hit_times)
    total_dur = max(float(c["end"]) for c in chapters)

    # Load global continuous BGM map
    bgm_map_path = os.path.join(proj, "bgm_map.json")
    if os.path.exists(bgm_map_path):
        bgm_map = json.load(open(bgm_map_path, "r", encoding="utf-8"))
        bgm_tracks = bgm_map.get("bgm_tracks", [])
        crossfade = float(bgm_map.get("crossfade", 2.2))
        duck_db = float(bgm_map.get("duck_db", -10.5))
        total_dur = max(total_dur, float(bgm_map.get("duration", total_dur)))
    else:
        bgm_tracks = [{"file": "db:bgm_tension", "start": 0.0, "end": total_dur, "offset": 0.0, "gain": 0.35, "lowpass": 6800}]
        crossfade, duck_db = 2.2, -10.5

    # 1. timeline_master.json
    master_tl = {
        "duration": round(total_dur, 2),
        "chapters": chapters,
        "shots": all_shots,
        "cut_times": cut_list,
        "hit_times": hit_list,
        "sfx_count": len(sfx_hits),
        "boundary_warnings": boundary_warnings,
    }
    with open(os.path.join(proj, "timeline_master.json"), "w", encoding="utf-8") as f:
        json.dump(master_tl, f, indent=2, ensure_ascii=False)

    # 2. timeline_master.js (single source of truth imported by index.html!)
    ch_js = ",\n".join(f'  [{c["start"]:.2f}, {json.dumps(c["label"])}]' for c in chapters)
    js_txt = (
        "// AUTO-GENERATED by scripts/build_timeline.py — DO NOT EDIT MANUALLY!\n"
        f"export const DURATION = {total_dur:.2f};\n"
        f"export const CUT_TIMES = {json.dumps(cut_list)};\n"
        f"export const HIT_TIMES = {json.dumps(hit_list)};\n"
        f"export const CHAPTERS = [\n{ch_js}\n];\n"
    )
    with open(os.path.join(proj, "timeline_master.js"), "w", encoding="utf-8") as f:
        f.write(js_txt)

    # 3. audio_plan.json (global continuous BGM + ALL merged chapter SFX!)
    audio_plan = {
        "duration": round(total_dur, 2),
        "crossfade": crossfade,
        "duck_db": duck_db,
        "bgm_tracks": bgm_tracks,
        "sfx_dir": "db:sfx",
        "sfx_hits": sfx_hits,
    }
    with open(os.path.join(proj, "audio_plan.json"), "w", encoding="utf-8") as f:
        json.dump(audio_plan, f, indent=2, ensure_ascii=False)

    # 4. Auto-emit audio_credits.json from local DB for used BGM & SFX IDs
    bgm_ids = sorted({tr["file"].replace("db:", "").strip() for tr in bgm_tracks if tr.get("file", "").startswith("db:")})
    sfx_ids = sorted({h["sfx"].strip() for h in sfx_hits if h.get("sfx") and not h["sfx"].startswith("uisfx:")})
    lib_script = os.path.join(SKILL_ROOT, "scripts", "library_db.py")
    cmd = [sys.executable, lib_script, "emit-credits", "--out", os.path.join(proj, "audio_credits.json")]
    if bgm_ids:
        cmd += ["--bgm", ",".join(bgm_ids)]
    if sfx_ids:
        cmd += ["--sfx", ",".join(sfx_ids)]
    subprocess.run(cmd, check=True)

    # 4b. Check voiceover duration mismatch against compiled timeline (prevent silent -shortest tail clip!)
    input_dir = os.path.join(proj, "input")
    if os.path.isdir(input_dir):
        audio_files = sorted(fn for fn in os.listdir(input_dir) if fn.lower().endswith((".mp3", ".wav", ".m4a", ".flac", ".ogg")))
        if audio_files:
            ap = os.path.join(input_dir, audio_files[0])
            try:
                vo_dur = float(subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", ap],
                    text=True,
                ).strip())
                diff = abs(vo_dur - total_dur)
                if diff > 1.5:
                    boundary_warnings.append(f"Voiceover duration mismatch: {audio_files[0]}={vo_dur:.2f}s vs timeline={total_dur:.2f}s (diff={diff:.2f}s)")
            except Exception:
                pass

    # 5. Merge per-chapter facts_chXX.json (if present)
    fact_files = sorted(glob.glob(os.path.join(work_dir, "*", "facts_*.json")))
    if fact_files:
        all_facts = []
        needs_check = 0
        for ff in fact_files:
            fd = json.load(open(ff, "r", encoding="utf-8"))
            for row in fd.get("facts", []):
                all_facts.append(row)
                if row.get("status") != "verified":
                    needs_check += 1
        with open(os.path.join(proj, "facts_master.json"), "w", encoding="utf-8") as f:
            json.dump({"total": len(all_facts), "needs_check": needs_check, "facts": all_facts}, f, indent=2, ensure_ascii=False)
        print(f"FACTS MERGED: {len(all_facts)} total | NEEDS_CHECK: {needs_check}")

    # 6. Merge per-chapter manifest_chXX.json (deduplicated by asset id!)
    man_files = sorted(glob.glob(os.path.join(work_dir, "*", "manifest_*.json")))
    if man_files:
        by_id = {}
        for mf in man_files:
            md = json.load(open(mf, "r", encoding="utf-8"))
            for a in md.get("assets", []):
                by_id[a["id"]] = a
        with open(os.path.join(proj, "assets_manifest.json"), "w", encoding="utf-8") as f:
            json.dump({"assets": list(by_id.values())}, f, indent=2, ensure_ascii=False)
        print(f"MANIFEST MERGED: {len(by_id)} unique verified assets")

    print(f"COMPILED: {len(chapters)} chapters | {len(all_shots)} shots | {len(cut_list)} flashes | {len(hit_list)} shakes | {len(sfx_hits)} SFX | dur={total_dur:.2f}s")
    for w in boundary_warnings:
        print("  ! BOUNDARY WARNING:", w)


if __name__ == "__main__":
    main()
