#!/usr/bin/env python3
"""
Compact Chunk-Worker Brief Generator (`pack_worker_brief.py`).
Eliminates repeated ~7,000-8,300 token static rule reading per chunk worker while
preserving 100% freehand `chapters/chXX.js` creativity and cross-chapter continuity!

Outputs ONE lean (~650-950 token) `work/<ch>/brief_<ch>.md` containing:
  - `story_anchor` (MANDATORY for multi-chapter videos: central question, hook promise,
    tone/palette, recurring motifs — fails fast if missing/placeholder!)
  - Chapter `arc_role` + exact 2 spoken lead-in lines right before `start` (narrative continuity!)
  - Spine entry + exact SSOT pacing limits (imported from `check_pacing.py`)
  - Previous chapter's closing state (layout/kind/last SFX if built, else spine closing_plate/hero_style)
  - Already-used project asset IDs (never re-download or reuse!)
  - Exact `[start..end]` transcript slice (from `--script` or `words.json`)
  - Compact DB SFX IDs (`id:dur`), widget list & essential guardrails
  - Exact `validate_chapter.py` self-check command
"""

import argparse
import glob
import json
import os
import sys

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from check_pacing import MODES, resolve_mode

CATALOG_PATH = os.path.join(SKILL_ROOT, "library", "catalog.json")


def load_json_opt(path: str):
    if not path or not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def fmt_mmss(sec: float) -> str:
    sec = max(0.0, float(sec))
    m, s = divmod(int(sec), 60)
    return f"{m:02d}:{s:02d}"


def _is_filled(val) -> bool:
    s = str(val or "").strip()
    return bool(s) and not s.upper().startswith("REPLACE")


def find_prev_chapter_state(proj: str, chapter: str, start: float, spine_chapters: list[dict]) -> str:
    tl_files = sorted(glob.glob(os.path.join(proj, "work", "*", "timeline_*.json")))
    best = None
    best_end = -1.0
    for tf in tl_files:
        d = load_json_opt(tf)
        if not d or d.get("chapter") == chapter:
            continue
        en = float(d.get("end", 0.0))
        if en <= start + 0.5 and en > best_end:
            best_end = en
            best = d
    if not best:
        # Parallel-wave fallback: pull planned closing state from storyboard_spine.json!
        sp_prev = None
        sp_end = -1.0
        for sc in spine_chapters or []:
            if sc.get("chapter") == chapter:
                continue
            en = float(sc.get("end", 0.0))
            if en <= start + 0.5 and en > sp_end:
                sp_end = en
                sp_prev = sc
        if sp_prev:
            return (
                f"prev=`{sp_prev.get('chapter')}` (planned end `{sp_end:.1f}s`, timeline pending) | "
                f"closing_plate=`{sp_prev.get('closing_plate', '?')}`, hero=`{sp_prev.get('hero_style', '?')}`"
                + (f", bridge_out=`{sp_prev.get('bridge_out')}`" if sp_prev.get("bridge_out") else "")
            )
        return "None (opening chapter `0:00`)."
    shots = sorted(best.get("shots") or [], key=lambda x: float(x.get("end", 0.0)))
    last = shots[-1] if shots else {}
    last_sfx = [
        (s.get("id") or f"pick:{(s.get('pick') or {}).get('role', '?')}")
        for s in (last.get("sfx") or [])
    ]
    used_layouts = []
    for sh in shots[-4:]:
        ly = sh.get("layout")
        if ly and ly not in used_layouts:
            used_layouts.append(ly)
    return (
        f"prev=`{best.get('chapter')}` ends `{best_end:.1f}s` | "
        f"last_kind=`{last.get('kind', '?')}`, last_layout=`{last.get('layout', '?')}`, "
        f"last_sfx=`{','.join(last_sfx) or 'none'}` | "
        f"avoid opening with: `{', '.join(used_layouts) or 'n/a'}`"
    )


def extract_lead_in_lines(proj: str, start: float, max_lines: int = 2) -> list[str]:
    if start <= 0.5:
        return []
    words_data = load_json_opt(os.path.join(proj, "words.json")) or {}
    before = []
    for seg in words_data.get("segments") or []:
        s0, s1 = float(seg.get("start", 0.0)), float(seg.get("end", 0.0))
        if s0 < start and s1 <= start + 1.0:
            txt = (seg.get("text") or "").strip()
            if txt:
                before.append(f"[{fmt_mmss(s0)}-{fmt_mmss(s1)}] {txt}")
    return before[-max_lines:]


def collect_existing_assets(proj: str, chapter: str) -> list[str]:
    ids = set()
    shared = load_json_opt(os.path.join(proj, "assets_manifest.json")) or {}
    for a in shared.get("assets") or []:
        if a.get("id"):
            ids.add(a["id"])
    for mf in glob.glob(os.path.join(proj, "work", "*", "manifest_*.json")):
        if os.path.basename(os.path.dirname(mf)) == chapter:
            continue
        md = load_json_opt(mf) or {}
        for a in md.get("assets") or []:
            if a.get("id"):
                ids.add(a["id"])
    return sorted(ids)


def extract_transcript_slice(proj: str, start: float, end: float, script_path: str | None) -> tuple[str, list[str]]:
    if script_path and os.path.exists(script_path):
        with open(script_path, "r", encoding="utf-8-sig") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        return "user_script", lines
    words_data = load_json_opt(os.path.join(proj, "words.json")) or {}
    lines = []
    for seg in words_data.get("segments") or []:
        s0, s1 = float(seg.get("start", 0.0)), float(seg.get("end", 0.0))
        if s1 < start or s0 > end:
            continue
        txt = (seg.get("text") or "").strip()
        if txt:
            lines.append(f"[{fmt_mmss(s0)}-{fmt_mmss(s1)}] {txt}")
    return "whisper_words.json", lines


def compact_sfx_line() -> tuple[str, str]:
    cat = load_json_opt(CATALOG_PATH) or {}
    regular, ambient = [], []
    for s in cat.get("sfx") or []:
        sid = s["id"]
        dur = s.get("duration_sec", 0)
        tag = f"{sid}({dur:.1f}s)"
        if sid.startswith("amb_") or "ambient" in (s.get("tags") or []):
            ambient.append(tag)
        else:
            regular.append(tag)
    return ", ".join(regular), ", ".join(ambient) or "none (fetch via fetch_openverse_sfx.py)"


def main():
    p = argparse.ArgumentParser(description="Build a ~700-token self-contained worker brief for one chapter")
    p.add_argument("--project", required=True, help="Project folder, e.g. projects/<slug>")
    p.add_argument("--chapter", required=True, help="Chapter ID, e.g. ch01")
    p.add_argument("--start", type=float, help="Override start seconds (if not in storyboard_spine.json)")
    p.add_argument("--end", type=float, help="Override end seconds")
    p.add_argument("--mode", choices=["hook", "body"], help="Override pacing mode")
    p.add_argument("--script", help="Optional original script text slice for this chapter")
    p.add_argument("--out", help="Output path (default: <project>/work/<ch>/brief_<ch>.md)")
    p.add_argument("--allow-no-anchor", action="store_true", help="Emergency bypass if story_anchor/arc_role not filled yet")
    p.add_argument("--print", dest="do_print", action="store_true", help="Print brief to stdout too")
    args = p.parse_args()

    proj = os.path.abspath(args.project)
    ch_id = args.chapter.strip()
    spine = load_json_opt(os.path.join(proj, "storyboard_spine.json")) or {}
    spine_chapters = spine.get("chapters") or []
    entry = next((c for c in spine_chapters if c.get("chapter") == ch_id), None)

    if entry:
        start = args.start if args.start is not None else float(entry["start"])
        end = args.end if args.end is not None else float(entry["end"])
        mode, _ = resolve_mode(entry.get("mode"), start, args.mode)
        offset = float(entry.get("full_video_offset", spine.get("full_video_offset", 0.0)))
    else:
        if args.start is None or args.end is None:
            raise SystemExit(f"Chapter '{ch_id}' not found in storyboard_spine.json — pass --start and --end.")
        start, end = float(args.start), float(args.end)
        mode, _ = resolve_mode(None, start, args.mode)
        offset = float(spine.get("full_video_offset", 0.0))
        entry = {}

    # Hard guard: multi-chapter workers MUST receive the whole film's Story Anchor + chapter arc_role!
    anchor = spine.get("story_anchor") or {}
    is_multi = len(spine_chapters) > 1 or start > 0.5
    missing_anchor = [k for k in ("central_question", "hook_promise", "tone_palette") if not _is_filled(anchor.get(k))]
    missing_role = not _is_filled(entry.get("arc_role"))
    if is_multi and not args.allow_no_anchor:
        problems = []
        if missing_anchor:
            problems.append(f"story_anchor missing/placeholder: {', '.join(missing_anchor)}")
        if missing_role:
            problems.append(f"chapter '{ch_id}' missing/placeholder 'arc_role'")
        if problems:
            raise SystemExit(
                f"BLOCKED [{ch_id}]: Refusing to generate blind worker brief! Fill storyboard_spine.json first:\n  - "
                + "\n  - ".join(problems)
                + "\n  (or pass --allow-no-anchor only for throwaway tests)"
            )

    dur = max(0.1, end - start)
    lim = MODES[mode]
    prev_state = find_prev_chapter_state(proj, ch_id, start, spine_chapters)
    lead_in = extract_lead_in_lines(proj, start, max_lines=2)
    existing_ids = collect_existing_assets(proj, ch_id)
    src_mode, tx_lines = extract_transcript_slice(proj, start, end, args.script)
    sfx_str, amb_str = compact_sfx_line()
    facts_data = load_json_opt(os.path.join(proj, "work", ch_id, f"facts_{ch_id}.json")) or {}
    fact_lines = []
    for row in (facts_data.get("facts") or [])[:20]:
        fid = row.get("id") or "?"
        disp = row.get("display") or row.get("display_value") or ""
        lbl = f" ({row['label']})" if row.get("label") else ""
        if disp:
            fact_lines.append(f"`FACTS.{fid}` = `{disp}`{lbl} [{row.get('status', 'NEEDS_CHECK')}]")
        elif row.get("raw_quote"):
            fact_lines.append(f"`{fid}`: {row['raw_quote'][:80]}")

    # Preserve visual memory across chapter boundaries without locking templates.
    from pathlib import Path
    recent = []
    for path in sorted((Path(proj)/"work").glob("*/timeline_ch*.json")):
        prev = load_json_opt(str(path)) or {}
        recent.extend(s for s in prev.get("shots", []) if s.get("end", end) <= start)
    recent.sort(key=lambda s: s["end"])
    lines = [
        f"# Worker Brief · `{ch_id}` (`{mode}` · `{start:.1f}–{end:.1f}s` / `{dur:.1f}s`, offset `{offset:.1f}s`)",
        f"- **Title:** {spine.get('title', os.path.basename(proj))} | **Label:** `{entry.get('label', ch_id.upper())}`",
    ]
    if any(_is_filled(anchor.get(k)) for k in ("central_question", "hook_promise", "tone_palette", "recurring_motifs")) or _is_filled(entry.get("arc_role")):
        lines += ["", "## Story Anchor (Whole Film Context — DO NOT break continuity!)"]
        if _is_filled(anchor.get("central_question")):
            lines.append(f"- **Core Question:** {anchor['central_question']}")
        if _is_filled(anchor.get("hook_promise")):
            lines.append(f"- **Opening Hook / Promise:** {anchor['hook_promise']}")
        if _is_filled(anchor.get("tone_palette")):
            lines.append(f"- **Tone & Hero Palette:** {anchor['tone_palette']}")
        if _is_filled(anchor.get("recurring_motifs")):
            lines.append(f"- **Recurring Motifs:** {anchor['recurring_motifs']}")
        if _is_filled(entry.get("arc_role")):
            lines.append(f"- **This Chapter's Role / Callback:** {entry['arc_role']}")
        lines.append("")
    lines += [
        f"- **Plates:** open=`{entry.get('opening_plate', 'charcoal')}` → close=`{entry.get('closing_plate', 'charcoal')}` | **Hero:** {entry.get('hero_style', 'custom editorial')}",
    ]
    for field in ("turn","payoff","handoff"):
        if entry.get(field):
            lines.append(f"- **{field}** {entry[field]}")
    if entry.get("bridge_in"):
        lines.append(f"- **Bridge in:** {entry['bridge_in']}")
    if entry.get("bridge_out"):
        lines.append(f"- **Bridge out:** {entry['bridge_out']}")
    if entry.get("avoid_repeat_of_prev"):
        lines.append(f"- **Avoid repeat:** {entry['avoid_repeat_of_prev']}")
    lines += [
        f"- **Prev chapter:** {prev_state}",
        "## Director handoff",
        *[f"- {s['t']}s {s.get('layout')} / {s.get('media_ids')} / FX {[fx.get('id') for fx in s.get('sfx', [])]}" for s in recent[-5:]],
        "Choose a visual action that explains each new claim. Return to an image only with a changed meaning.",
        "Check subjects and location against each file. Record media_use. Hold the completed reveal through the spoken value.",
        "Before drawing, run director_check.py --project <project> --chapter " + ch_id + ". Read references/direction.md.",
        "Each shot needs seven decisions plus line, emotion, hierarchy, focus, movement and claims. Compare alternatives for a hero beat.",
        "Plan >=60% externally checked facts and >=60% sampled screen time with prominent sourced media or attributed data.",
        "Score visible beats with recorded effects. Use scene ambience, intentional pauses and at most one third UI accents.",
        f"- **Existing media IDs (reuse via `--existing-manifest`, don't duplicate):** {', '.join(existing_ids[:30]) or 'none'}"
        + (f" (+{len(existing_ids) - 30} more)" if len(existing_ids) > 30 else ""),
        "",
        f"## Pacing Limits (`{mode}` — SSOT)",
        f"avg cut `{lim['min_avg_cut']}–{lim['max_avg_cut']}s` | shot `{lim['min_single_shot']}–{lim['max_single_shot']}s` | "
        f"screenshot `≥{lim['min_screenshot_hold']}s` | SFX `{lim['min_sfx_pm']}–{lim['max_sfx_pm']}/m` | "
        f"flash `≤{lim['max_flash_pm']}/m` | shake `≤{lim['max_shake_pm']}/m` | media `≥{lim['min_media_pm']}/m` | no 3+ same consecutive layout",
        "",
        f"## Transcript Slice ({src_mode})",
        *([f"_(Lead-in context only — DO NOT animate these prior lines:)_", *[f"> {ln}" for ln in lead_in], ""] if lead_in else []),
        *(tx_lines if tx_lines else ["_(no segments overlapping this window — check words.json or pass --script)_"]),
        "",
        *([
            "## Locked Facts (use `FACTS.<id>` from `../facts_registry.js` — NEVER round numbers!)",
            *[f"- {fl}" for fl in fact_lines],
            "",
        ] if fact_lines else []),
        "## Rules & Creative Freedom",
        f"- **Own ONLY:** `work/{ch_id}/` + `chapters/{ch_id}.js` (NEVER edit `timeline_master.*`, `assets_manifest.json`, `index.html`, `library/catalog.json`).",
        "- **100% custom `chapters/{ch}.js`:** No cookie-cutter templates! Rotate plates, lead with visual proof, 1 spoken thought = 1 evolving frame (micro-beats). Default `flash: false`.".replace("{ch}", ch_id),
        "- **Guardrails:** `y: 930..1080` reserved for subtitles; cached blur only (`getBlurredImage`); `zoom >= 1.04` on shake shots; `PAL.goldBright` NEVER on rubber-stamp `backing: true`; `drawScreenshotSpotlight` is borderless soft-yellow by default (`dimOthers: 0.22` optional); deterministic `f(t)` only (NO `Math.random()`/`Date.now()`).",
        "- **Copyright:** Use reviewed Wikimedia, Openverse Images, Pexels and open portals (`PD`/`CC0`/`CC BY`/`CC BY-SA`/`GODL-India`, Pexels License; NO `NC`/`ND`/Getty/Reuters/AP/Shutterstock). Prefer script over STT; mark conflicts `NEEDS_CHECK`.",
        "",
        "## Quick Asset & Engine Cheat-Line *(read `references/engine-api.md` ONLY if you need full opts)*",
        f"- **SFX (`library/`):** {sfx_str}",
        f"- **Ambient (`ambient[]`):** {amb_str} | Auto-variety: `\"id\": \"pick:whoosh\"` | CC0 UI: `\"uisfx:<name>\"` | DSP: `pitch`, `lowpass`, `pan`, `layers`, `reverse`",
        "- **Widgets (`/skill/scripts/doc_engine.js`):** `drawPlate`, `drawCover`, `drawPhotoPrint`, `drawPaperTearWipe`, `drawScreenshotSpotlight`, `drawArchivalTag`, `drawMarkerStrip`, `drawRubberStamp`, `drawHeader`, `drawChapterCard`, `drawWorldMap`/`drawGeoArc`/`drawCityPin`, `drawIsoBar`, `drawLineChart`, `drawCounter`, `drawTimelineRail`, `drawCalloutCircle`/`drawCalloutArrow`, `drawLowerThird`, `drawCutoutParallax`, `evalCameraPath`/`kenBurns`/`withCamera`, `applyColorGrade`, `drawCinemaOverlay`",
        "",
        "## Required Outputs & 1-Command Self-Check",
        f"- `work/{ch_id}/facts_{ch_id}.json`, `work/{ch_id}/manifest_{ch_id}.json` + `assets_preview_{ch_id}.jpg`, `work/{ch_id}/timeline_{ch_id}.json`, `chapters/{ch_id}.js`",
        f'- Run: `python "skills/editorial-doc-studio/scripts/validate_chapter.py" --project "{os.path.relpath(proj)}" --chapter {ch_id} --strict-facts`',
    ]

    content = "\n".join(lines) + "\n"
    out_path = args.out or os.path.join(proj, "work", ch_id, f"brief_{ch_id}.md")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(content)

    est_tok = round(len(content.encode("utf-8")) / 4)
    print(f"BRIEF WRITTEN: {out_path} (~{est_tok} tok, {len(tx_lines)} lines, prev={'yes' if 'prev=`' in prev_state else 'no'})")
    if args.do_print:
        print("\n" + content)


if __name__ == "__main__":
    main()
