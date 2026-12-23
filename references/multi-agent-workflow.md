# 4-Layer Multi-Agent Workflow (`> 3 min` Videos)

- **`≤ 3 min`:** Single main agent builds `ch00` (+ `ch01`) directly (lower token cost).
- **`> 3 min` (`8–25 min`):** 1 Main Director + waves of **`2–3` isolated chunk workers** (safe for 15–16 GB RAM & Wikimedia `429` limits).

## Layer 1 · Global Spine (Main Director, once)
1. Keep uncut voiceover (`0 → end`), run `transcribe_words.py`, inspect `words_quality_report.json` (prefer user's original script `.txt`).
2. Check `library/` DB (Rule #1); only Main Director calls `library_db.py add`.
3. Write continuous global `bgm_map.json` (4–5 crossfaded mood segments — never per chapter).
4. Write `storyboard_spine.json` with **mandatory `story_anchor`** (`central_question`, `hook_promise`, `tone_palette`, `recurring_motifs`) + per-chapter **`arc_role`** (`pack_worker_brief.py` hard-blocks blind multi-chapter briefs!), `mode`, `start`, `end`, `full_video_offset`, `opening_plate`, `closing_plate`, `hero_style`, `avoid_repeat_of_prev`.

## Layer 2 · Isolated Chunk Workers (`work/chXX/`, `2–3`/wave)
Main Director generates a compact self-contained `~700–900`-token brief per worker (avoids re-reading `~7,000+` static tokens per worker while keeping **100% freehand `chapters/chXX.js` creativity**!):
```powershell
python "skills/editorial-doc-studio/scripts/pack_worker_brief.py" --project "projects/<slug>" --chapter ch01
```
Give each worker **ONLY** `work/chXX/brief_chXX.md` (contains its slice, spine entry + explicit `mode`/`full_video_offset`, prev chapter's closing layout/SFX, already-used media IDs, pacing limits, SFX/widget cheat-line, and guardrails — point to `references/engine-api.md` *only* if it needs full function opts).

**Strict Isolation:**
- Worker owns **only** `projects/<slug>/work/chXX/` (+ its `chapters/chXX.js`).
- Never edit `assets_manifest.json`, `facts_master.json`, `timeline_master.*`, `audio_plan.json`, `index.html`, or `library/catalog.json`.
- Missing reusable BGM/SFX? Report to Main Director (never call `library_db.py add`).
- Author public source configs and let the director run `pipeline.py collect` once across chapters.

**Required Worker Outputs:**
- `facts_chXX.json` (via `extract_facts.py`; audio-vs-screenshot conflicts → `NEEDS_CHECK`)
- `manifest_chXX.json` + `assets_preview_chXX.jpg`
- `timeline_chXX.json` (`shots`, `flash`, `shake`, `sfx`, `bridge_sfx`, optional `ambient`)
- `chapters/chXX.js` (100% custom editorial scenes matching spine `opening_plate` / `closing_plate`)
- Must exit `0` from 1-command check: `validate_chapter.py --project projects/<slug> --chapter chXX --strict-facts`.

## Layer 3 · Main director

Resolve conflicting evidence, inspect licences and source images, then use `python pipeline.py check --project projects/film`. Follow [production.md](production.md). Correct every failure before building.

## Layer 4 · Build and independent release

Run `python pipeline.py run --project projects/film` for full QA, fresh render, real-sfx, credits and playback. Review the latest evidence. Hand off a passing candidate under [release.md](release.md).
