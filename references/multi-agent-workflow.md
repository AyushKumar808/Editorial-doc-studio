# 4-Layer Production Architecture: Main Director + Chunk Workers

Use this workflow to keep **minute 16 identical in pacing, real-media density, and factual accuracy to minute 1** — without file collisions, RAM spikes, or broken audio flow.

## When To Use Which Mode
- **Short videos (`≤ 3 min`):** Single Main Agent builds `ch00` (+ `ch01`) directly — faster and lower token cost.
- **Long videos (`8–25 min`):** **1 Main Director + Waves of `2–3` Chunk Workers** (never launch 8–10 Playwright/Wikimedia workers at once on a 15–16 GB RAM PC!).

---

## The 4 Seamless Layers (Zero Broken Music / Zero Drift)

1. **Layer 1 — Global Spine (Main Director, ONCE at start):**
   - Original uncut voiceover (`0 → end`)
   - `transcribe_words.py` + **automated STT quality report** (flag any Urdu/Korean/loop/gap glitches; prefer user's original script `.txt` whenever available!)
   - `library/` DB check (**Rule #1:** reuse existing; if missing, Main Director downloads safe-licensed track/SFX and calls `library_db.py add` ONCE)
   - `bgm_map.json` (4–5 continuous crossfaded mood segments across the ENTIRE film — music NEVER belongs to an individual chapter!)
   - `storyboard_spine.json` (1 line per chapter: `id`, `start–end`, `opening_plate`, `closing_plate`, `hero_style`, `avoid_repeat_of_prev` — prevents repetitive layouts & jarring boundary cuts!)

2. **Layer 2 — Isolated Chunk Workers (`work/chXX/`, max `2–3` workers/wave):**
   Each worker owns **ONLY `projects/<slug>/work/chXX/`** and receives:
   - Its `60–120s` transcript slice (~150–250 words — tiny context = zero fatigue/hallucination!)
   - Its single `storyboard_spine.json` entry (`opening_plate` / `closing_plate` / `hero_style`)
   - Read-only `library/CATALOG.md` & `scripts/doc_engine.js`

   **STRICT Worker Isolation Rules:**
   - NEVER edit `assets_manifest.json`, `facts_master.json`, `timeline_master.*`, `audio_plan.json`, `index.html`, or `library/catalog.json`!
   - If a reusable SFX/BGM is missing in `library/`, report the need back to the Main Director — **only the Main Director calls `library_db.py add`.**
   - Pass `--existing-manifest projects/<slug>/assets_manifest.json` to `fetch_licensed_assets.py` so already-downloaded shared photos are **reused, never re-downloaded**.

   **Per-`60s` Chunk Target — Explicit `mode` (NEVER Guess `hook` From `start == 0`!):**
   - Main Director **MUST explicitly pass** `mode` (`"body"` or `"hook"`) AND `full_video_offset` (e.g., `700.40s` when editing Beat 6 standalone at local `0.00s`!) to every chunk worker!
   - **Safe default is ALWAYS `"body"`** — even if a chapter is named `ch00` and starts at `t = 0.0`! Set `"mode": "hook"` **ONLY** when it is genuinely the full video's `0:00–1:00` opening trailer (never for a middle/climax/ending clip cut standalone!).
   - **`hook` (`0:00–1:00` true opening trailer only):** avg cut **`2.2–4.5s`**, SFX **`14–26/min`**, flash **`≤ 18/min`**, shake **`≤ 10/min`**, media **`≥ 10/min`**.
   - **`body` (all story/data/standalone middle clips):** avg cut **`4.8–8.0s`** (`min 2.8s`, `max 11.5s`), **proof screenshot `≥ 5.0s` hold**, SFX **`7–15/min`**, flash **`≤ 4.5/min`**, shake **`≤ 3.5/min`**, media **`≥ 6/min`**.
   - **Cut on the IDEA, not the stopwatch:** 1 spoken sentence/thought = 1 main frame, animated with internal micro-beats every `2.5–3.5s` (highlight sweeps, bar grows, photo slide-ins). Default `flash: false` on normal shots!
   - **Anti-monotony:** NO 3+ consecutive identical `layout`s.

   **Required Worker Outputs inside `work/chXX/`:**
   - `facts_chXX.json` (generated via `extract_facts.py` first — mark any audio-vs-screenshot mismatch as `NEEDS_CHECK`!)
   - `manifest_chXX.json` + `assets_preview_chXX.jpg`
   - `timeline_chXX.json` (shots, `flash`, `shake`, `sfx`, `bridge_sfx`)
   - `chapters/chXX.js` (matches `opening_plate` & `closing_plate` from spine!)
   - Must pass `check_pacing.py --timeline work/chXX/timeline_chXX.json` (`exit 0`)!

3. **Layer 3 — Sole Merger & Continuous Audio Master (Main Director):**
   - Visually inspect every worker's `assets_preview_chXX.jpg` and resolve any `NEEDS_CHECK` rows in `facts_chXX.json` (asking the user ONLY about genuine conflicts!).
   - Run `build_timeline.py --project projects/<slug>` → atomically merges ALL chapters into:
     - `timeline_master.json` & `timeline_master.js` (`CUT_TIMES`, `HIT_TIMES`, `CHAPTERS`)
     - `audio_plan.json` (global continuous `bgm_map` + ALL merged chapter SFX + `bridge_sfx`!)
     - `audio_credits.json` (auto-emitted from local DB)
     - `facts_master.json` & deduplicated `assets_manifest.json`
   - Run `qa_project.mjs --pacing timeline_master.json` (`0` errors & pacing PASS!).
   - Mix ONE continuous `0 → end` `-14 LUFS` audio master via `mix_real_audio.py`.

4. **Layer 4 — Single Global Render & Attribution Audit:**
   - Render `0 → end` in parallel chunks with `render_parallel.mjs`, mux against the single continuous `audio_master_14lufs.wav`, verify specs/`-14 LUFS`/`verify_sheet.jpg`, then run `generate_credits.py --scan-dir --used-only` (`0` warnings!).
