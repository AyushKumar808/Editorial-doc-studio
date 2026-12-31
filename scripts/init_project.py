#!/usr/bin/env python3
"""
1-Command Project Scaffolder (`init_project.py`) for `editorial-doc-studio`.
Automates ALL repeatable boilerplate so the AI goes straight to research & storyboarding:
  - Creates folders: input/, assets/, chapters/, qa/
  - Probes exact voiceover duration via ffprobe (if --audio passed)
  - Copies templates/index.html + templates/ch00_example.js -> chapters/ch00_intro.js
  - Writes starter captions.js, asset_requests.json, screenshots.json
  - Writes audio_plan.json pointing straight to local PC DB (`db:bgm_*` & `sfx_dir: "db:sfx"`)
  - Auto-generates audio_credits.json via library_db.py
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(SKILL_ROOT, "templates")


def probe_dur(audio_path: str) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", audio_path]
    ).decode("utf-8")
    return round(float(json.loads(out)["format"]["duration"]), 2)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True, help="Target project directory, e.g. projects/my-video")
    p.add_argument("--title", required=True, help="Video title")
    p.add_argument("--audio", help="Optional voiceover MP3/WAV (duration auto-detected)")
    p.add_argument("--duration", type=float, default=60.0, help="Fallback duration if no --audio")
    p.add_argument("--mode", default="body", choices=["body", "hook"], help="Chapter pacing mode (default: 'body'; use 'hook' ONLY for a true 0:00–1:00 opening trailer)")
    p.add_argument("--offset", type=float, default=0.0, help="Offset in seconds inside the full video (e.g. 700.40 if slicing a middle beat standalone)")
    args = p.parse_args()

    proj = os.path.abspath(args.project)
    slug = os.path.basename(proj)
    dur = args.duration
    if args.audio and os.path.exists(args.audio):
        dur = probe_dur(args.audio)
    for sub in ("input", "assets", "chapters", "qa", os.path.join("work", "ch00")):
        os.makedirs(os.path.join(proj, sub), exist_ok=True)
    if args.audio and os.path.exists(args.audio):
        dst_audio = os.path.join(proj, "input", os.path.basename(args.audio))
        if os.path.abspath(args.audio) != os.path.abspath(dst_audio):
            shutil.copy2(args.audio, dst_audio)

    # index.html from standalone template
    tpl = open(os.path.join(TEMPLATES, "index.html"), "r", encoding="utf-8").read()
    tpl = tpl.replace("__TITLE__", args.title).replace("__DURATION__", f"{dur:.2f}").replace("__SLUG__", slug)
    with open(os.path.join(proj, "index.html"), "w", encoding="utf-8") as f:
        f.write(tpl)

    # Starter chapter + captions + configs (do not overwrite existing files)
    def write_if_missing(rel, content):
        fp = os.path.join(proj, rel)
        if not os.path.exists(fp):
            with open(fp, "w", encoding="utf-8") as f:
                f.write(content)

    ch00_dst = os.path.join(proj, "chapters", "ch00_intro.js")
    if not os.path.exists(ch00_dst):
        shutil.copy2(os.path.join(TEMPLATES, "ch00_example.js"), ch00_dst)
    write_if_missing("captions.js", f'export const CAPTIONS = [\n  {{ start: 0.0, end: {min(4.0, dur):.1f}, text: "Replace with proofread narration captions." }},\n];\n')
    write_if_missing("asset_requests.json", json.dumps({"items": []}, indent=2) + "\n")
    write_if_missing("screenshots.json", json.dumps({"viewport": {"width": 1280, "height": 800, "scale": 1.5}, "pages": []}, indent=2) + "\n")

    # Global continuous BGM arc (NOT per-chapter — prevents music jumps!)
    write_if_missing("bgm_map.json", json.dumps({
        "duration": dur,
        "crossfade": 2.2,
        "duck_db": -10.5,
        "bgm_tracks": [
            {"file": "db:bgm_tension", "start": 0.0, "end": dur, "offset": 0.0, "gain": 0.35, "lowpass": 6800}
        ],
    }, indent=2) + "\n")

    # Global storyboard spine (keeps plates, modes & layouts explicit across chunk workers!)
    write_if_missing("storyboard_spine.json", json.dumps({
        "title": args.title,
        "duration": dur,
        "full_video_offset": args.offset,
        "story_anchor": {
            "central_question": "REPLACE: 1-line core question/thesis the whole video answers",
            "hook_promise": "REPLACE: What the opening plants and which chapter pays it off",
            "tone_palette": "REPLACE: Hero accent A/B colors + mood",
            "recurring_motifs": "REPLACE: Recurring visual symbols/stamps/charts",
        },
        "chapters": [
            {
                "chapter": "ch00",
                "mode": args.mode,
                "start": 0.0,
                "end": dur,
                "full_video_offset": args.offset,
                "label": "CH 00 · OPENING HOOK" if args.mode == "hook" else "CH 00 · BODY SEGMENT",
                "arc_role": "REPLACE: Role of this chapter in the full story arc",
                "turn": "", "payoff": "", "handoff": "", "from_previous": None,
                "opening_plate": "charcoal",
                "closing_plate": "charcoal",
                "hero_style": "hook_montage" if args.mode == "hook" else "editorial_data_story",
            }
        ],
    }, indent=2) + "\n")

    write_if_missing("work/ch00/manifest_ch00.json", '{"assets":[]}\n')
    # Starter work/ch00/timeline_ch00.json + compile timeline_master.js & audio_plan.json immediately!
    write_if_missing(os.path.join("work", "ch00", "timeline_ch00.json"), json.dumps({
        "chapter": "ch00",
        "mode": args.mode,
        "start": 0.0,
        "end": dur,
        "full_video_offset": args.offset,
        "label": "CH 00 · OPENING HOOK" if args.mode == "hook" else "CH 00 · BODY SEGMENT",
        "shots": [
            {"t": 0.0, "end": min(dur, 5.5), "kind": "map", "layout": "slate_map",
             "direction": {"line": "", "takeaway": "", "visual": "", "motion": "", "movement": "",
                           "emotion": "", "hierarchy": "", "focus": "", "connection": "", "claims": [],
                           "evidence": {"role": "", "why": ""}, "reading": {"ready": 0, "hold": 0, "words": 0},
                           "sound": {"mode": "", "why": "", "sync": []},
                           "hero": True, "alternatives": [], "choice": ""},
             "proof": [], "media_ids": [], "flash": False, "shake": False, "sfx": [{"id": "whoosh_1", "gain": 0.36, "max_dur": 0.8}]}
        ],
        "bridge_sfx": [],
    }, indent=2) + "\n")

    build_tl = os.path.join(SKILL_ROOT, "scripts", "build_timeline.py")
    if not os.path.exists(os.path.join(proj, "timeline_master.json")):
        subprocess.run([sys.executable, build_tl, "--project", proj, "--scaffold"], check=True)
    print(f"SCAFFOLD READY: {proj} (dur={dur:.2f}s) — uses local DB (`db:bgm_*`, `db:sfx`), timeline_master.js & vendored `/skill/vendor/`!")


if __name__ == "__main__":
    main()
