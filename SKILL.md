---
name: editorial-doc-studio
description: >-
  100% standalone, copyright-safe hybrid YouTube documentary video studio
  (Vox × Johnny Harris × Dhruv Rathee × Nitish Rajput × ColdFusion style).
  Bundles vendored Canvas/server/browser runtime (`vendor/`) + vendored
  `real-sfx` audio mixing engine (`vendor/real-sfx/`, 936 CC0 UI MP3s),
  a persistent local PC reusable audio & animation DB (`library/` — verified
  CC BY 4.0 BGM, Mixkit SFX, Openverse/Freesound auto-fetched SFX),
  DB-first auto-save rule, STT corruption guard, automatic subtitle builder
  (`make_captions.py`), per-chapter regex fact extractor, unified timeline
  compiler (`build_timeline.py`), automated pacing/gap/real-media gate
  (`check_pacing.py`), shot-level QA (`qa_project.mjs`), content-hashed
  parallel renderer (`render_parallel.mjs`), and automated YouTube credits.
---

# Editorial Doc Studio

Turn Hindi, Hinglish, or English voiceover (`60s–20+ min`) into a broadcast-grade, monetization-safe `1080p` H.264 documentary MP4 — zero parent-repo imports, zero re-downloading reusable BGM/SFX, zero sync drift.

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
1. **Local DB First + Auto-Save:** Check `library_db.py has <id>` before downloading ANY reusable BGM/SFX. Download only if missing (commercial-safe license) and register once via `library_db.py add` (Main Director only). Topic photos/screenshots stay in `projects/<slug>/assets/` (existing files auto-skipped).
2. **Per-Chapter Work, Never Full-Script Dumps:** Use `extract_facts.py` per `60–120s` window and never ask an AI to write 15 minutes of scenes in one shot. Prefer original script `.txt` over STT; flag audio-vs-screenshot conflicts as `NEEDS_CHECK`.
3. **Single Source of Truth:** Edit cuts, flashes, shakes, and SFX only in `work/chXX/timeline_chXX.json`, then compile with `build_timeline.py`.
4. **Hard Gates Before Shipping:** Do not render until `qa_project.mjs --pacing timeline_master.json --from-timeline timeline_master.json` passes (`0` JS/404/blank errors + pacing floor/ceiling from [references/visual-dna.md](references/visual-dna.md) §4). Do not publish until `generate_credits.py` prints `0` warnings.
5. **Runtime Gotchas:** Never install `hear.py` (`~3.1 GB`; use `build_index.py` or optional `listen.py` `~45 MB`). On Windows PowerShell 5.1, use `;` (never `&&`/`||`) and `@' ... '@ | python -` for inline Python. Do not re-code helpers in `doc_engine.js` or runtime in `vendor/`.

## 8-Step CLI Pipeline

### 1 · Scaffold Project
```powershell
python "skills/editorial-doc-studio/scripts/init_project.py" `
  --project "projects/<slug>" --title "<Video Title>" --audio "<voiceover.mp3>" `
  --mode body --offset 0   # --mode hook ONLY for true 0:00-1:00 opening trailer; set --offset <sec> for sliced middle clips
```

### 2 · Transcribe + STT Corruption Audit + Captions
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
- Set one continuous global music arc in `bgm_map.json` (never per-chapter BGM). For `> 3 min`, load `references/multi-agent-workflow.md`.

### 4 · Per-Chapter Facts, Media, Scenes & Pacing (`work/chXX/`, `60–120s`)
```powershell
python "skills/editorial-doc-studio/scripts/extract_facts.py" `
  --words "projects/<slug>/words.json" --chapter ch01 --start 60 --end 120 `
  --out "projects/<slug>/work/ch01/facts_ch01.json"   # optional: --script slice.txt

python "skills/editorial-doc-studio/scripts/fetch_licensed_assets.py" `
  --config "projects/<slug>/work/ch01/asset_requests_ch01.json" `
  --out-dir "projects/<slug>/assets" --existing-manifest "projects/<slug>/assets_manifest.json" `
  --manifest "projects/<slug>/work/ch01/manifest_ch01.json" `
  --preview "projects/<slug>/work/ch01/assets_preview_ch01.jpg"

node "skills/editorial-doc-studio/scripts/capture_screenshots.mjs" `
  --config "projects/<slug>/work/ch01/screenshots_ch01.json" --out-dir "projects/<slug>/assets"
# Reads pixel-exact <id>.targets.json (DOM lines + SVG bars); use measure_highlights.py only for <canvas>/iframe charts:
# python "skills/editorial-doc-studio/scripts/measure_highlights.py" --image "projects/<slug>/assets/ss_example.png" --mode lines --x0 360 --x1 1320

python "skills/editorial-doc-studio/scripts/validate_chapter.py" `
  --project "projects/<slug>" --chapter ch01   # pacing + manifest/SFX IDs + JS syntax/determinism in 1 pass
```
*(For multi-agent runs, generate worker input via `pack_worker_brief.py --project "projects/<slug>" --chapter ch01`.)* Inspect small `assets_preview_ch01.jpg` visually.

### 5 · Merge Timeline
```powershell
python "skills/editorial-doc-studio/scripts/build_timeline.py" --project "projects/<slug>"
```
Writes `timeline_master.json`, `timeline_master.js`, `chapters_registry.js`, used-only `assets_registry.js`, `audio_plan.json`, `audio_credits.json`, `facts_master.json`, and deduplicated `assets_manifest.json`.

### 6 · Shot-Level Visual QA + Creative `readcheck` + Pacing Gate
```powershell
node "skills/editorial-doc-studio/scripts/qa_project.mjs" "projects/<slug>/index.html" `
  --out-dir "projects/<slug>/qa" --pacing "projects/<slug>/timeline_master.json" `
  --from-timeline "projects/<slug>/timeline_master.json"
```
Hard-fails only JS/404/`requestfailed`/blank/cutoff/subtitle-zone (`y>928`); overlaps & creative bleed roles (`stamp`, `parallax_*`) save as `WARN` + red/amber-boxed `qa_flagged_*.jpg`. Inspect `qa_flagged_*.jpg` + overview `qa_sheet_*.jpg` (also verify chart label↔number swaps & bar heights vs `facts_master.json`) before rendering.

### 7 · Parallel `1080p` Render → `real-sfx` `-14 LUFS` Mux & AAC Repair + Verify
```powershell
node "skills/editorial-doc-studio/scripts/render_parallel.mjs" "projects/<slug>/index.html" `
  --out "projects/<slug>/final_silent.mp4" --chunks-dir "projects/<slug>/_chunks" `
  --fps 24 --chunk 60 --workers 4 --format png --crf 19 --preset fast

# Muxes via real-sfx (voice-safe, ducking, auto-variety, AAC 256k overshoot repair, verify, compact critique, credits sync):
python "skills/editorial-doc-studio/scripts/timeline_to_cues.py" --project "projects/<slug>" `
  --video "projects/<slug>/final_silent.mp4" --out-audio "projects/<slug>/final_1080p.mp4" --run
# Standalone fallback (no real-sfx): mix_real_audio.py -> pass --audio to render_parallel.mjs

python "skills/editorial-doc-studio/scripts/verify_mp4.py" `
  --mp4 "projects/<slug>/final_1080p.mp4" --sheet "projects/<slug>/verify_sheet.jpg"
```
*(Fast preview: `--format jpeg --quality 94`. Chunks cache via hash; `pageerror`/404 aborts render.)* Inspect `verify_sheet.jpg`, verify `~-14 LUFS` + true peak, then delete `_chunks/`, `final_silent.mp4`, and raw `.wav` stems.

### 8 · YouTube Credits Audit (`0` warnings required)
```powershell
python "skills/editorial-doc-studio/scripts/generate_credits.py" `
  --assets "projects/<slug>/assets_manifest.json" --audio "projects/<slug>/audio_credits.json" `
  --scan-dir "projects/<slug>" --used-only `
  --out-md "projects/<slug>/CREDITS.md" --out-yt "projects/<slug>/YOUTUBE_DESCRIPTION_CREDITS.txt"
```
Paste `YOUTUBE_DESCRIPTION_CREDITS.txt` into the YouTube description.
