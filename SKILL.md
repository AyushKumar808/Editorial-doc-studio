---
name: editorial-doc-studio
description: >-
  Create and review documentary explainers from Hindi, Hinglish or English
  narration. Plan each shot, verify external facts, source licensed photos
  from Wikimedia, Openverse Images or Pexels, direct motion and mix recorded
  effects with real-sfx. Check pacing, visual evidence, credits and 1080p export.
---

# Editorial Doc Studio

Turn Hindi, Hinglish, or English voiceover (`60s–20+ min`) into a reviewed `1080p` H.264 documentary MP4 — with reusable local audio, shot review and decoded export checks.

**Production entry point** — Use [production_pipeline.py](scripts/production_pipeline.py) and the [production contract](references/production.md). Only an independently reviewed release that passes `status` may be described as final. Keep draft, blocked and approved states separate. Respect any instruction to wait for permission before rendering. No model can waive a failed check.

## Context Loader (Read ONLY At The Matching Stage!)

| Stage / Task | Load This File |
| :--- | :--- |
| Asset sourcing, BGM/SFX download, or Step 8 credits | [references/copyright-safety.md](references/copyright-safety.md) |
| Videos `> 3 min` (parallel chunk workers) | [references/multi-agent-workflow.md](references/multi-agent-workflow.md) |
| Writing JSON configs (`timeline_chXX`, `asset_requests`, `screenshots`, `bgm_map`) | [references/storyboard-schema.md](references/storyboard-schema.md) |
| Storyboarding / writing `chapters/chXX.js` | [references/visual-dna.md](references/visual-dna.md) + [references/engine-api.md](references/engine-api.md) |
| Checking reusable BGM/SFX IDs | Run `library_db.py search <kw>` (or read [library/CATALOG.md](library/CATALOG.md) only if browsing) |
| **Editing code inside `skills/editorial-doc-studio/`** | Read & append [DECISIONS_AND_CHANGELOG.md](DECISIONS_AND_CHANGELOG.md) (`Problem kya aa rhi thi` → `Kya kiya` → `Kyun kiya` → `Verified & DO NOT`) |

> **DO NOT READ during video runs:** `DECISIONS_AND_CHANGELOG.md`, `scripts/doc_engine.js`, `assets/asia_geo.js`, `library/catalog.json`, `vendor/real-sfx/*`, or full `words.json` (use `words.txt` / chapter slices via `extract_facts.py`).

## Non-Negotiable Rules
1. **Local DB first** — Check `library_db.py has <id>`. Use authorized local music only. Register missing licensed effects once with `library_db.py add`. Topic photos/screenshots stay in `projects/<slug>/assets/` (existing files auto-skipped).
2. **Per-Chapter Work, Never Full-Script Dumps:** Use `extract_facts.py` per `60–120s` window and never ask an AI to write 15 minutes of scenes in one shot. Prefer original script `.txt` over STT; flag audio-vs-screenshot conflicts as `NEEDS_CHECK`.
3. **Single Source of Truth:** Edit cuts, flashes, shakes, and SFX only in `work/chXX/timeline_chXX.json`, then resume the controller.
4. **Hard Gates Before Shipping:** Do not render until `qa_project.mjs --pacing timeline_master.json --from-timeline timeline_master.json` passes (`0` JS/404/blank errors + pacing floor/ceiling from [references/visual-dna.md](references/visual-dna.md) §4). Do not publish until `generate_credits.py` prints `0` warnings.
5. **Runtime Gotchas:** Never install `hear.py` (`~3.1 GB`; use `build_index.py` or optional `listen.py` `~45 MB`). On Windows PowerShell 5.1, use `;` (never `&&`/`||`) and `@' ... '@ | python -` for inline Python. Do not re-code helpers in `doc_engine.js` or runtime in `vendor/`.

## Direct the film before choosing effects

Read [references/direction.md](references/direction.md) before designing shots. **Every shot requires seven decisions before coding** about the takeaway, visual explanation, evidence, reading time, purposeful motion, sound or silence, and connection. Write the decisions in shot.direction. Follow the [shot requirements](references/production.md#editing-contract), including the emotion, focus, reading hold and chapter hero comparison. Check direction before drawing.

**Both 60% floors must pass across the film.** At least 60% of distinct displayed facts need a checked external source visible with the claim. At least 60% of sampled screen time needs prominent reviewed external visuals or a visible externally checked value with its source. Register every displayed claim as timed proof. Never treat stock imagery as support for a number.

Choose a question, reveal, evidence and intended feeling for each passage. Carry one visual idea across scenes and change its meaning. Check the previous five compositions and sound picks. A new layout name alone does not make a new shot. Use the approved source clip when motion matters. Draw a diagram when no relevant photograph exists.

## 8-Step CLI Pipeline

### 1 · Scaffold Project
```powershell
python "skills/editorial-doc-studio/scripts/init_project.py" `
  --project "projects/<slug>" --title "<Video Title>" --audio "<voiceover.mp3>" `
  --mode body --offset 0   # --mode hook ONLY for true 0:00-1:00 opening trailer; set --offset <sec> for sliced middle clips
```

### 2 · Use the approved narration and captions

Keep the user's original text in `input/script.txt` and verbatim slices in `work/chXX/script_chXX.txt`. Use the supplied, proofread `captions.js` with the original subtitle renderer. When transcription is deferred, skip the optional commands below and leave existing captions intact. Resolve any missing narration inputs before production.

Optional only when the user requests local transcription
```powershell
python "skills/editorial-doc-studio/scripts/transcribe_words.py" `
  --audio "projects/<slug>/input/<voiceover.mp3>" --out "projects/<slug>/words.json" --model base --workers 4 --lang hi
python "skills/editorial-doc-studio/scripts/make_captions.py" `
  --words "projects/<slug>/words.json" --out "projects/<slug>/captions.js"   # optional: --script script.txt
```
Inspect `words_quality_report.json` (`--audit-only` to re-run); resolve any `GAP`, `GARBLED_SCRIPT`, `TOKEN_LOOP`, or `REPEAT_LINE` flags before captions/facts.

### 3 · Check DB + Fetch Missing SFX + Global Spine
- `vendor/real-sfx` includes **936 CC0 UI MP3s** (`uisfx:<name>` or `uisfx:<pack>/<name>`).
- Auto-fetch missing SFX/ambient/foley/transitions (Openverse `source=freesound`, zero API key, or `FREESOUND_API_KEY`; see `copyright-safety.md` for license/no-scrape rules):
```powershell
python "skills/editorial-doc-studio/scripts/fetch_openverse_sfx.py" `
  --query "deep cinematic whoosh" --kind transition --id whoosh_deep_1 --preview-only
# Drop --preview-only to download, register in library/, and refresh vendor/real-sfx index.
```
- Plan ambience separately from accents. Aim for 18–22 body accents per active minute, favour real location sounds and foley, and mark intentional pauses. See [sound direction](references/direction.md#sound-direction).
- Set one continuous global music arc using authorized local material in `bgm_map.json` or document `no_music_reason` with an empty track list. For `> 3 min`, load `references/multi-agent-workflow.md`.

### 4 · Per-Chapter Facts, Media, Scenes & Pacing (`work/chXX/`, `60–120s`)
```powershell
python "skills/editorial-doc-studio/scripts/extract_facts.py" `
  --words "projects/<slug>/words.json" --chapter ch01 --start 60 --end 120 `
  --out "projects/<slug>/work/ch01/facts_ch01.json"   # optional: --script slice.txt

# Inspect external sources. Record citations and verify each quoted excerpt.
python "skills/editorial-doc-studio/scripts/fact_sources.py" --facts "projects/<slug>/work/ch01/facts_ch01.json"
# Inspect candidates, then pin the chosen provider_id. Pexels reads PEXELS_API_KEY from the environment.
python "skills/editorial-doc-studio/scripts/fetch_licensed_assets.py" --config "projects/<slug>/work/ch01/asset_requests_ch01.json" --preview-only
python "skills/editorial-doc-studio/scripts/fetch_licensed_assets.py" `
  --config "projects/<slug>/work/ch01/asset_requests_ch01.json" `
  --out-dir "projects/<slug>/assets" --existing-manifest "projects/<slug>/assets_manifest.json" `
  --manifest "projects/<slug>/work/ch01/manifest_ch01.json" `
  --preview "projects/<slug>/work/ch01/assets_preview_ch01.jpg"

node "skills/editorial-doc-studio/scripts/capture_screenshots.mjs" `
  --config "projects/<slug>/work/ch01/screenshots_ch01.json" --out-dir "projects/<slug>/assets"
# Reads pixel-exact <id>.targets.json (DOM lines + SVG bars); use measure_highlights.py only for <canvas>/iframe charts:
# python "skills/editorial-doc-studio/scripts/measure_highlights.py" --image "projects/<slug>/assets/ss_example.png" --mode lines --x0 360 --x1 1320

# First compare the downloaded media with source pages and create the review notes.
python "skills/editorial-doc-studio/scripts/media_review.py" --assets "projects/<slug>/assets" `
  --manifest "projects/<slug>/work/ch01/manifest_ch01.json" --reviews "projects/<slug>/work/ch01/reviews.json"

# Plan all seven choices, then check the timeline BEFORE drawing the chapter.
python "skills/editorial-doc-studio/scripts/director_check.py" --project "projects/<slug>" --chapter ch01
# After drawing, validate again with actual chapter code.
python "skills/editorial-doc-studio/scripts/validate_chapter.py" `
  --project "projects/<slug>" --chapter ch01 --strict-facts   # pacing + manifest/SFX IDs + JS syntax/determinism in 1 pass
```
*(For multi-agent runs, generate worker input via `pack_worker_brief.py --project "projects/<slug>" --chapter ch01`.)* Inspect small `assets_preview_ch01.jpg` visually.

### 5 · Check the complete plan

Run from the parent workspace. For a standalone installation set `$pipeline` to the absolute script path and `$project` to the project directory.

```powershell
$pipeline = "skills/editorial-doc-studio/scripts/production_pipeline.py"
$project = "projects/<slug>"
python $pipeline plan --project $project
```

Use the matching `.production/<revision>/chXX.md` to resume one chapter. Never load all chapter reports into context. A failed command stops this sequence. Read `.production/repair.json`, fix the authored inputs and rerun that command.

### 6 · Check compositions without encoding video

```powershell
python $pipeline prepare --project $project
```

The controller compiles and validates chapters, probes the composed Canvas, checks hold timing, evidence, OCR crops, motion and pacing. Inspect the overview and flagged frames. Resolve warnings in the edit or record a specific reason for the reviewer. Stop here when waiting for render permission.

### 7 · Render and inspect a draft only after permission

```powershell
python $pipeline draft --project $project
```

This runs any missing prerequisites, renders resumable chunks, mixes with real-sfx, verifies the decoded master and writes credits. Inspect `drafts/<revision-prefix>/review.json`, the 360 px contact sheet, the listening excerpts and the actual encoded movie. Review each chapter at speed. If anything needs work, correct the source and rerun. Never rename a draft as final.

### 8 · Release and recheck

After [independent review](references/production.md#independent-review), require both commands to pass.

```powershell
python $pipeline run --project $project
if ($LASTEXITCODE -eq 0) { python $pipeline status --project $project }
```

Deliver only the verified path printed by `status` and its adjacent credits and production report. A missing key, missing review, altered output or failed gate means the release is blocked. Report exactly what remains.
