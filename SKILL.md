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

# Editorial Doc Studio (`editorial-doc-studio`)

Turn any voiceover narration (Hindi, Hinglish, or English; 60s to 20+ min) into a **broadcast-grade, monetization-safe 1080p H.264 documentary video** — **zero parent-repo dependency**, **zero re-downloading reusable BGM/SFX**, **zero sync drift**, **Pilot v2 pacing from minute 1 to minute 20**.

> **READ FIRST:** [DECISIONS_AND_CHANGELOG.md](DECISIONS_AND_CHANGELOG.md) — exact log of every architectural change, real production bug caught, and DO-NOT-REVERT guardrail for future LLMs/subagents. **Whenever you modify ANY file in this skill, append a new numbered entry in that exact strict order:** `Problem kya aa rhi thi` → `Kya kiya` → `Kyun kiya` → `Verified & DO NOT`.
>
> **Golden Rules:**
> 1. **Rule #1 (Local DB First + Auto-Save):** Always check `library_db.py has <id>` / `library/CATALOG.md` before downloading ANY reusable BGM/SFX. If it exists, **DO NOT download again**. If genuinely missing, download a commercial-safe asset (`PD`/`CC0`/`CC BY 4.0`/`Mixkit Free`) and immediately register it via `library_db.py add` (Main Director ONLY writes to DB!). Existing project images are automatically skipped by `fetch_licensed_assets.py`.
> 2. **Zero Blind Full-Script Dumping:** Never ask an AI to extract 2,300 words of facts OR write 15 minutes of scenes in one shot. Use **per-chapter `facts_chXX.json` (`extract_facts.py`)** + **4-Layer Chunk-by-Chunk Production** ([references/multi-agent-workflow.md](references/multi-agent-workflow.md)).
> 3. **Single Source of Truth:** Define cuts, flashes, shakes, and SFX ONCE in `work/chXX/timeline_chXX.json`. Run `build_timeline.py` to generate `timeline_master.js` & `audio_plan.json` (**0 ms sync drift!**).
> 4. **2-Mode Golden Middle Ground QA + Pacing Gate:** Never render MP4 until `qa_project.mjs --pacing timeline_master.json` passes (`0` JS/404 errors + BOTH floor AND ceiling checks: `hook` `2.2–4.5s` avg / `14–26` SFX/m; `body` `4.8–8.0s` avg / **`≥ 2.8s` min shot** / **`≥ 5.0s` screenshot hold** / **`7–15` SFX/m** / **`≤ 4.5` flash/m** / **`≤ 3.5` shake/m**) AND `generate_credits.py` reports `0` warnings. Cut on the spoken **IDEA** with internal micro-beats, never trailer-spam body chapters!

---

## AI vs Reusable Engine / Local DB — Exact Division of Work

| Work Item | Handled By | AI Action on a New Video |
| :--- | :--- | :--- |
| Canvas Stage, Easing, HTTP Server, Chrome Launcher | **`vendor/` (local copies)** | **DO NOTHING** — zero parent repo needed. |
| Borders, Blurs, Tear Wipe, Highlighter Card, Stamps, Grain, Flashes, Subtitles, Maps, Charts | **`scripts/doc_engine.js` & `assets/asia_geo.js`** | **DO NOT RE-CODE** — import from `/skill/scripts/doc_engine.js`. |
| Reusable BGM (`CC BY 4.0`) & Foley SFX (`Mixkit Free`) | **Local PC DB (`library/`)** | **CHECK DB FIRST (`library_db.py has <id>`).** Only download if missing → save once with `library_db.py add`. |
| Folder setup, `index.html`, `bgm_map.json`, `storyboard_spine.json`, starter `work/ch00/`, `timeline_master.js` | **`scripts/init_project.py` + `templates/`** | **RUN 1 COMMAND.** |
| Transcription + corruption audit, fact regex extraction, timeline merge, pacing gate, photo fetch, screenshots, pixel measurement, `-14 LUFS` mix, parallel MP4 render, verification, credits | **Automated `scripts/` CLI tools** | **RUN CLI COMMANDS** (do not rewrite scripts). |
| Per-chapter photos/screenshots (`work/chXX/`) | **AI / Chunk Worker (`6–10` photos + `2–3` screenshots per `60s`)** | Visually inspect small `assets_preview_chXX.jpg`. |
| Per-chapter fact verification (`facts_chXX.json`) | **AI + User (flagged rows only!)** | Prefer original script `.txt` over STT; flag audio-vs-screenshot conflicts as `NEEDS_CHECK`. |
| Per-chapter visual storytelling (`chapters/chXX.js` + `timeline_chXX.json`) | **AI / Chunk Worker** | Fresh metaphors matching `storyboard_spine.json` plates + Pilot v2 pacing. |

---

## Standalone Production Pipeline

### Step 1 · 1-Command Project Scaffold
```powershell
python "skills/editorial-doc-studio/scripts/init_project.py" `
  --project "projects/<slug>" --title "<Video Title>" --audio "<voiceover.mp3>" `
  --mode body --offset 0   # use --mode hook ONLY for true 0:00-1:00 opening trailer; set --offset <sec> for sliced middle clips!
```
Creates `input/ assets/ chapters/ qa/ work/ch00/`, writes `bgm_map.json`, `storyboard_spine.json` (with explicit `mode` + `full_video_offset` — never guesses `hook` from `start == 0`!), `index.html`, and compiles starter `timeline_master.js` + `audio_plan.json` + `audio_credits.json`.

### Step 2 · Word-Level Transcription + STT Corruption Guard + Auto Captions
```powershell
python "skills/editorial-doc-studio/scripts/transcribe_words.py" `
  --audio "projects/<slug>/input/<voiceover.mp3>" --out "projects/<slug>/words.json" --model base --workers 4 --lang hi
python "skills/editorial-doc-studio/scripts/make_captions.py" `
  --words "projects/<slug>/words.json" --out "projects/<slug>/captions.js"   # add --script script.txt to override STT spelling!
```
Check `words_quality_report.json`! Any `GAP`, `GARBLED_SCRIPT`, `TOKEN_LOOP`, or `REPEAT_LINE` flags MUST be resolved using the original script `.txt` or manual listen before writing captions/facts. *(Re-audit existing JSON anytime via `--audit-only`.)*

### Step 3 · Check Local DB + Auto-Fetch Missing SFX (Openverse/Freesound) + Global Spine
- Check `library/CATALOG.md` or `library_db.py search <mood>`.
- **Auto-fetch missing SFX/Ambient/Foley/Transitions** (`CC0` / `PDM` / `CC BY` only — zero API key via Openverse `source=freesound`, or optional `FREESOUND_API_KEY`!):
```powershell
python "skills/editorial-doc-studio/scripts/fetch_openverse_sfx.py" `
  --query "deep cinematic whoosh" --kind transition --id whoosh_deep_1 --preview-only
# Drop --preview-only to download, register in library/, and refresh vendor/real-sfx index!
```
- *(Note: Pixabay Music & Mixkit have no official public audio API — drop manually downloaded tracks into `library/bgm/` or `library/sfx/` and register with `library_db.py add`.)*
- `vendor/real-sfx` ships with **936 CC0 UI MP3s** (`uisfx:<name>` or `uisfx:<pack>/<name>`).
- Set the **continuous global music arc** in `bgm_map.json` (never split BGM per chapter!).
- For videos `> 3 min`, follow **[references/multi-agent-workflow.md](references/multi-agent-workflow.md)** (1 Main Director + waves of `2–3` isolated `work/chXX/` chunk workers).

### Step 4 · Per-Chapter Facts, Media & Scenes (`work/chXX/`)
Inside each chapter window `[t0, t1]` (`60–120s`):
```powershell
# 1) Deterministic regex fact extraction (NO AI guessing!)
python "skills/editorial-doc-studio/scripts/extract_facts.py" `
  --words "projects/<slug>/words.json" --chapter ch01 --start 60 --end 120 `
  --out "projects/<slug>/work/ch01/facts_ch01.json"   # add --script slice.txt when available!

# 2) License-gated photos (skips already-downloaded files automatically!)
python "skills/editorial-doc-studio/scripts/fetch_licensed_assets.py" `
  --config "projects/<slug>/work/ch01/asset_requests_ch01.json" `
  --out-dir "projects/<slug>/assets" `
  --existing-manifest "projects/<slug>/assets_manifest.json" `
  --manifest "projects/<slug>/work/ch01/manifest_ch01.json" `
  --preview "projects/<slug>/work/ch01/assets_preview_ch01.jpg"

# 3) Live proof screenshots + exact pixel measurements
node "skills/editorial-doc-studio/scripts/capture_screenshots.mjs" `
  --config "projects/<slug>/work/ch01/screenshots_ch01.json" --out-dir "projects/<slug>/assets"
python "skills/editorial-doc-studio/scripts/measure_highlights.py" `
  --image "projects/<slug>/assets/ss_example.png" --mode lines --x0 360 --x1 1320

# 4) Local pacing gate (MUST exit 0 before reporting done!)
python "skills/editorial-doc-studio/scripts/check_pacing.py" `
  --timeline "projects/<slug>/work/ch01/timeline_ch01.json"
```

### Step 5 · Merge Single Source of Truth (`build_timeline.py`)
```powershell
python "skills/editorial-doc-studio/scripts/build_timeline.py" --project "projects/<slug>"
```
Generates `timeline_master.json`, `timeline_master.js` (`CUT_TIMES`, `HIT_TIMES`, `CHAPTERS`), `audio_plan.json`, `audio_credits.json`, `facts_master.json`, and deduplicated `assets_manifest.json`.

### Step 6 · Mandatory Shot-Level Visual QA + Pacing Gate
```powershell
node "skills/editorial-doc-studio/scripts/qa_project.mjs" "projects/<slug>/index.html" `
  --out-dir "projects/<slug>/qa" --pacing "projects/<slug>/timeline_master.json" `
  --from-timeline "projects/<slug>/timeline_master.json"
```
Inspect every `qa_sheet_*.jpg` visually before rendering! Blank/flat frames & HTTP 404s auto-fail QA.

### Step 7 · Continuous `-14 LUFS` Audio Master (`real-sfx` OR 2-pass `mix_real_audio.py`) + Parallel `1080p` Render + Verify
```powershell
# Recommended: real-sfx engine (auto-fades, true-peak alimiter, mono-cancel fix, voice-safe ducking, AAC overshoot check!)
python "skills/editorial-doc-studio/scripts/timeline_to_cues.py" --project "projects/<slug>" --run

# Alternative standalone 2-pass mixer (zero external step, also builds smooth BGM loops + 55ms SFX fade-out):
# python "skills/editorial-doc-studio/scripts/mix_real_audio.py" --plan "projects/<slug>/audio_plan.json" --voice "projects/<slug>/input/<voiceover.mp3>" --out "projects/<slug>/audio_master_14lufs.wav"

node "skills/editorial-doc-studio/scripts/render_parallel.mjs" "projects/<slug>/index.html" `
  --out "projects/<slug>/final_1080p.mp4" --audio "projects/<slug>/audio_real_sfx_mix.wav" `
  --chunks-dir "projects/<slug>/_chunks" --fps 24 --chunk 60 --workers 4 --format png --crf 19 --preset fast

python "skills/editorial-doc-studio/scripts/verify_mp4.py" `
  --mp4 "projects/<slug>/final_1080p.mp4" --sheet "projects/<slug>/verify_sheet.jpg"
```
*(Fast preview renders can pass `--format jpeg --quality 94`. Chunks use SHA-256 content hashes so code/asset edits auto-invalidate stale chunks, and ANY `pageerror`/404 immediately aborts render.)*
Inspect `verify_sheet.jpg`, verify full-duration `~-14 LUFS` + true peak, then delete `_chunks/` and raw `.wav`.

### Step 8 · YouTube Attribution Audit (`0` warnings required)
```powershell
python "skills/editorial-doc-studio/scripts/generate_credits.py" `
  --assets "projects/<slug>/assets_manifest.json" --audio "projects/<slug>/audio_credits.json" `
  --scan-dir "projects/<slug>" --used-only `
  --out-md "projects/<slug>/CREDITS.md" --out-yt "projects/<slug>/YOUTUBE_DESCRIPTION_CREDITS.txt"
```
Paste `YOUTUBE_DESCRIPTION_CREDITS.txt` directly into the YouTube description.
