# LLM Critical Decisions, Fixes & Root-Cause Log (`DECISIONS_AND_CHANGELOG.md`)

> **MANDATORY READ FOR EVERY LLM / SUBAGENT BEFORE MODIFYING OR RUNNING `editorial-doc-studio`.**
> Every rule and script fix below exists because a **real failure happened during production**. Do NOT revert, bypass, or simplify any item here without reading **why** it exists.

---

## 1. Vendored Standalone Runtime (`vendor/`) — Zero Parent-Repo Imports
- **Change kya tha:** `core/runtime/stage.js`, `player.js`, `motion.js`, `core/render/server.mjs`, `browser.mjs` ko parent repo (`explainer-video`) se seedha `skills/editorial-doc-studio/vendor/` mein copy kiya.
- **Kya kiye:**
  - `server.mjs` mein `mounts: { "/skill/": SKILL_ROOT }` add kiya aur `/favicon.ico` missing hone par clean `204 No Content` return karwaya.
  - `doc_engine.js` → `../vendor/motion.js`; `render_parallel.mjs`, `capture_screenshots.mjs`, `qa_project.mjs` → `../vendor/server.mjs` & `../vendor/browser.mjs`.
  - `templates/index.html` & `ch00_example.js` → `/skill/vendor/...`, `/skill/scripts/doc_engine.js`, `/skill/assets/asia_geo.js`.
- **Kyun kiye (Problem kya thi):**
  - Skill bahar ke `/core/` imports par dependent tha (`stage.js` transitively `player.js` import karta hai). Repo delete ya skill kahin aur copy karne par sab break ho jaata tha, aur `favicon.ico` 404 console error throw karta tha.
  - Verified: `ZERO` stray `/core/` imports + repo ke bahar scratch folder par `qa_project.mjs` → `Errors: 0`.

---

## 2. Local PC Reusable Asset DB (`library/`) + Rule #1 (Reuse First, Auto-Save Missing)
- **Change kya tha:** Persistent local library DB (`library/bgm/`, `library/sfx/`, `library/catalog.json`, `library/CATALOG.md`, `scripts/library_db.py`).
- **Kya kiye:**
  - 5 verified `CC BY 4.0` Kevin MacLeod tracks (`40.4 MB`) aur 17 verified Mixkit Free SFX (`2.3 MB`) + 20 animation helpers + `asia_geo` map metadata catalog kiye (`what_it_is`, `when_to_use`, `gain_hint`, `max_dur_hint`, `license`).
  - `library_db.py has <id>` add kiya (`exit 0` = already in DB, `exit 1` = missing → download safe-licensed asset & `library_db.py add`).
  - `mix_real_audio.py` ko `db:<id>` & `sfx_dir: "db:sfx"` direct resolve karne layak banaya.
  - `fetch_licensed_assets.py` mein local file skip + `--existing-manifest` reuse add kiya (bina `--force` ke re-download nahi).
- **Kyun kiye (Problem kya thi):**
  - Har naye project mein same SFX/BGM dobara download karne se time/rate-limit waste hota tha aur ~40 MB BGM har project folder mein duplicate ho raha tha.

---

## 3. Commercial YouTube Copyright Safety + Wikimedia & Regex Bugs
- **Change kya tha:** Strict license gate across `fetch_licensed_assets.py`, `library_db.py`, and `generate_credits.py`.
- **Kya kiye:**
  - Pilot v2 wala `bgm_sinister.mp3` (`Infraction`, **`CC BY-NC-SA 3.0`** — NonCommercial!) completely ban/remove kiya. Verified `CC BY 4.0` mirror document kiya (`archive.org/details/abook-music-incompetech-cc-by-4.0`, kyunki `freepd.com` SSL timeout deta tha).
  - `generate_credits.py`: plain substring `"nd" in lic.lower()` hata kar **word-boundary regex** `UNSAFE_RE` lagaya.
  - `generate_credits.py`: `--scan-dir` & `--used-only` flags add kiye.
  - `fetch_licensed_assets.py`: `wikipedia_article` mode mein MediaWiki `pages` dict ko `titles[]` order mein **re-sort** kiya taaki **lead `pageimage` pehle** aaye.
- **Kyun kiye (Problem kya thi):**
  1. `NC` / `ND` / unknown assets se YouTube monetization block ya copyright strike risk tha.
  2. `"nd" in "GODL-India".lower()` ne **`"India"` ke andar `"nd"`** match karke 4 false warnings (`new_delhi_conn`, `parl_old`, `manmohan`, `parliament`) phenki thin.
  3. MediaWiki `pages` response `pageid` order mein aata tha, isliye mid-article garbage photos (Lagarde portrait, Gujarat bank shop, Lufthansa plane, yarn skeins, blank map) pick ho rahi thin.
  4. Unused photos (`indian_college`, `vietnam_factory`) galti se YouTube credits mein ja rahi thin.

---

## 4. STT Corruption Guard + Per-Chapter Deterministic Fact Extractor
- **Change kya tha:** `transcribe_words.py` mein automated corruption audit + naya `scripts/extract_facts.py`.
- **Kya kiye:**
  - `transcribe_words.py` har run ke baad `words_quality_report.json` banata hai (`--audit-only` supported) — `GAP > 4.5s`, `GARBLED_SCRIPT` (Hangul/Tamil/CJK/``), `TOKEN_LOOP`, aur `REPEAT_LINE` flags auto-detect karta hai.
  - `extract_facts.py` pure regex se sirf **ek chhote chapter (`60–120s`)** ke numbers/dates/`%`/units/`nahi/not` quotes nikalta hai (`facts_chXX.json`, `status: "NEEDS_CHECK"`). `--script` dene par **original script hamesha Whisper ko override** karti hai.
- **Kyun kiye (Problem kya thi):**
  - Full `16m` audio par Whisper `base` ne **12 corruption glitches** diye (Korean/Tamil chars, `315–338s` `"ھاں"` loop, `696–725s` `"ھaate"` loop, **`917–941s` `23.6s` missing gap**).
  - Pure 2,300-word script ek saath AI se nikalwane par hallucination/slip hota tha — real mismatches pakde gaye: `1,000` vs `10,000` engineers, `1L` vs `8L` factory jobs, `$15,380` vs exact `$15,371`, `$14,270` vs exact `$14,217`, `"12 minute"` dropped, aur audio `43.3L` vs Wikipedia table `7,012,400`.
  - Per-chapter regex + original script priority + `NEEDS_CHECK` disclosure badge ne ye sab errors zero kar diye.

---

## 5. Single Source of Truth Timeline Compiler (`build_timeline.py`)
- **Change kya tha:** `scripts/build_timeline.py` + `templates/index.html` ab `./timeline_master.js` import karta hai.
- **Kya kiye:**
  - Har chapter sirf `work/chXX/timeline_chXX.json` (plus `facts_chXX.json`, `manifest_chXX.json`) likhta hai.
  - `build_timeline.py` atomically merge karke generate karta hai: `timeline_master.json`, `timeline_master.js` (`DURATION`, `CUT_TIMES`, `HIT_TIMES`, `CHAPTERS`), `audio_plan.json` (continuous global `bgm_map.json` + ALL SFX + `bridge_sfx`), `audio_credits.json`, `facts_master.json`, aur deduplicated `assets_manifest.json`.
- **Kyun kiye (Problem kya thi):**
  - Pehle `CUT_TIMES`, `HIT_TIMES`, aur `sfx_hits` **3 alag files** mein haath se likhe gaye → cut/flash/SFX sync drift.
  - Multi-agent parallel runs mein agar workers shared JSONs edit karein to file overwrite/corruption hota hai.

---

## 6. 4-Layer Multi-Agent Architecture (`Main Director + Waves of 2–3 Chunk Workers`)
- **Change kya tha:** `references/multi-agent-workflow.md` + isolated `work/chXX/` ownership + read-only `library/` for child workers.
- **Kya kiye:**
  - Global BGM arc (`bgm_map.json`) aur `storyboard_spine.json` (plate handoffs + `hero_style`) start mein Main Director banata hai.
  - Videos `> 3 min`: max **`2–3` workers/wave** (RAM `15.4 GB` & Wikimedia `429` safe).
  - Audio mix (`mix_real_audio.py`) aur final MP4 render (`render_parallel.mjs`) **sirf Main Director ek continuous global pass** mein karta hai — music/SFX kabhi chapter boundaries par nahi kat-ta.
- **Kyun kiye (Problem kya thi):**
  - Ek hi session mein `15 min` (6 chapters) ek saath likhne se severe **fatigue/quality drift** hua:
    - First clip (`ch00`): `3.0s/cut`, `19.9 flash/m`, `26.9 SFX/m`
    - Old `full-v2` end (`ch08–09`): **`17.0s/cut` (`5.7×` slower!)**, **`0.6 flash/m`**, **`3.8 SFX/m` (`7×` drop!)**, aur `~7×` kam real media density.

---

## 7. Two-Mode Golden Middle Ground Pacing Gate (`check_pacing.py`) — Floors AND Ceilings!
- **Change kya tha:** Single trailer rule (`avg ≤ 4.5s`, `SFX ≥ 15/m`, no ceiling!) ko replace karke **2-mode floor + ceiling gate** banaya + `build_timeline.py` mein default `"flash": false` kiya.
- **Kya kiye:**
  - **`hook` (`0:00–1:00` true opening trailer only):** avg `2.2–4.5s`, max `≤ 7.5s`, min `≥ 1.5s`, screenshot `≥ 2.5s`, SFX `14–26/m`, flash `≤ 18/m`, shake `≤ 10/m`, media `≥ 10/m`.
  - **`body` (story/data chapters):** avg **`4.8–8.0s`**, max `≤ 11.5s`, **min shot `≥ 2.8s`**, **screenshot `≥ 5.0s` hold**, SFX **`7–15/m`**, flash **`≤ 4.5/m`**, shake **`≤ 3.5/m`**, media `≥ 6/m`, no 3+ identical consecutive layouts.
  - Idea-synced editing: `1` spoken thought = `1` main frame, alive via internal micro-beats (`2.5–3.5s`) instead of full-screen cuts!
- **Kyun kiye (Problem kya thi):**
  - Sirf floor rakhne se Beat 6 ke 3 workers ne metric chase kiya (**Goodhart's Law!**): **`63` cuts** in `36` spoken lines (**`3.1s/cut`**), **`27` shots `< 3s`**, **`125` SFX (`38.1/m` = 1 SFX every `1.58s`!)**, aur **`50` optical flashes (`15.2/m`)** → video "fast AI reel" ban gaya aur viewer padh nahi pa raha tha!
  - Naye gate ne test mein Beat 6 (`--mode body`) par exact **`18` issues** pakde aur slow `15s` slide par **`4` issues**, jabki golden `body` template & `hook` test dono `PASS` hue.

---

## 8. Removed `start < 60.0 -> "hook"` Auto-Guess (`mode` Explicit, Default `"body"`)
- **Change kya tha:** `check_pacing.py`, `build_timeline.py`, `init_project.py`, `storyboard_spine.json`, `multi-agent-workflow.md`.
- **Kya kiye:**
  - `return "hook" if start < 60.0 else "body"` completely hata diya.
  - Missing `mode` par **safe default `"body"`** + printed `NOTE:` warning.
  - `init_project.py` mein **`--mode {body,hook}` (default `body`)** aur **`--offset <sec>`** add kiye (`full_video_offset` spine & timeline dono mein store hota hai).
- **Kyun kiye (Problem kya thi):**
  - Jab koi beech ka clip (jaise Beat 6, originally `700.40s`) alag se slice hota hai, uska local clock `start = 0.0` (`ch00`) se shuru hota hai → auto-guess usse **galti se `hook` trailer** samajh leta tha aur calm analytical clip mein fast cuts/booms/flashes daal deta tha!

---

## 9. `init_project.py` `SameFileError` Fix
- **Change kya tha:** `init_project.py` mein audio copy se pehle `os.path.abspath(args.audio) != os.path.abspath(dst_audio)` check lagaya.
- **Kyun kiye (Problem kya thi):** Jab `--audio` file pehle se `projects/<slug>/input/` ke andar thi, `shutil.copy2` `SameFileError` se crash ho jaata tha.

---

## 10. Visual / Media / Cartography Lessons (Hard Guardrails — Never Repeat!)
- **Screenshot crops & aspect ratio:** `drawScreenshotSpotlight` assumes ~`2.04` crop ratio (non-`2.04` crops stretch!); use aspect-safe helper when cropping narrow tables/maps (`ss_gdp_pc`, `ss_china_pov`). **NEVER guess highlighter coordinates** — always run `measure_highlights.py` + visually inspect on QA contact sheets!
- **Rubber stamp contrast:** `drawRubberStamp(..., { backing: true })` uses a light cream plaque — NEVER pass `PAL.goldBright` (yellow text on cream = unreadable!). Use dark/crimson ink (`PAL.china` / `PAL.ink` / `PAL.emerald`).
- **Portrait photos:** NEVER stretch portraits (`mao`, `nehru`, `deng`, `manmohan`, `uk_london`, `gold_bars`, `hcmc_sky`) full-bleed `16:9` — always frame inside `drawPhotoPrint` over a blurred backdrop.
- **Verified asset traps spotted in `projects/`:** `parl_old.jpg` actually depicts India's **new** Parliament building (label accurately!); `india_expressway.jpg` has dashcam wipers at edges (zoom `≥ 1.30`); `shenzhen_night.jpg` has balcony railing at bottom (zoom `≥ 1.34`).
- **Official Geography:** Always render `DataMeet India` composite silhouette (`asia_geo.js`) **ON TOP** of neighboring polygons.
- **Subtitle Safe Zone:** Keep `y: 930..1080` clear for `drawDocSubtitle` (`?nocap=1` supported).
- **PowerShell 5.1 on Windows:** Never use `&&`/`||` or messy nested quotes in `python -c` — use `;` and single-quoted here-strings `@' ... '@ | python -`.

---

## 11. Vendored `real-sfx` Audio Engine (`vendor/real-sfx/`) + Clutter Cleanup
- **Change kya tha:** Imported Clipwing Skills repo (`skills/`) ko clean karke sirf `real-sfx` (`6.74 MB`, MIT scripts + `936` bundled CC0 `uisfx` MP3s) ko `vendor/real-sfx/` mein shift kiya.
- **Kya kiye:**
  - `skills/skills/real-sfx` → `vendor/real-sfx/`.
  - `vendor/real-sfx/SKILL.md` → **`ENGINE_GUIDE.md`** rename kiya (nested duplicate `SKILL.md` se AI skill-scanner confusion rokne ke liye!).
  - Extra unrelated folders remove kiye: `packages/` (duplicate `.skill` zips, `4.64 MB`), `site/` (`1.26 MB`), `.github/`, `scripts/build_site.py`, aur `hyperframes-to-after-effects/` (`0.13 MB`).
  - `vendor/real-sfx/config.json` ko `library/sfx/` (`tier: "main"`) par point karke `build_index.py` run kiya (`17` SFX indexed cleanly!).
  - `scripts/timeline_to_cues.py` bridge banaya: `audio_plan.json` → `real_sfx_cues.json`, auto-syncs `vendor/real-sfx/config.json` absolute path (100% portable!), `voice_stem.wav` ko `"voice"` naam se render karta hai taaki `real-sfx` `--duck-music` / `--voice-safe` strict speech par trigger ho, `bgm_stem.wav` ko `mix_real_audio.py --bgm-only` se banata hai, aur `uisfx:<name>` support karta hai.
- **DO NOT:**
  - `real-sfx` scripts ko `editorial-doc-studio/scripts/` mein flatten/merge mat karna (internal imports & updates toot jayenge).
  - `hear.py` (~`3.1 GB` model) default workflow mein install mat karna — sirf `build_index.py` (`0 MB`) aur optional `listen.py` (~`45 MB`) kaafi hai.
  - `vendor/real-sfx/ENGINE_GUIDE.md` ko wapas `SKILL.md` rename mat karna.

---

## 12. Online SFX Policy + `fetch_openverse_sfx.py` (`CC0`/`PDM`/`CC BY` Only)
- **Change kya tha:** Naya `scripts/fetch_openverse_sfx.py` + `library_db.py emit-credits --sfx` per-SFX license tracking.
- **Kya kiye:**
  - **Openverse Audio API (`source=freesound`, zero API key)** se `SFX`, `Ambient`, `Foley`, aur extra `Transitions` search + download + `ffprobe` validation + `429`/5xx backoff retry + `library_db.py add` + auto `build_index.py` refresh!
  - Optional direct **Freesound API v2** (`--freesound-key` / `FREESOUND_API_KEY`).
  - Strict license gate: sirf **`CC0`, `PDM`, `CC BY`** (optional `--allow-sa` for `CC BY-SA`). **`CC BY-NC` / `ND` / `Sampling+` / unknown** hard-blocked! (Live research verified Openverse Freesound collection includes `CC BY-NC` tracks.)
  - `library_db.py emit-credits` & `build_timeline.py`: hardcoded `"Mixkit Free Sound Effects"` hata kar **actually used SFX ke real licenses/attributions** emit karwaye (`Mixkit` grouped, `Openverse/Freesound` individually credited!).
- **Known Platform Reality (DO NOT scrape / bypass):**
  - **Pixabay Music** & **Mixkit** ke official public audio APIs nahi hain — unse manually browser download karke `library/bgm/` ya `library/sfx/` mein drop karo aur `library_db.py add` se register karo.

---

## 13. Phase 1 Production Bug Fixes & Hardening
- **`scripts/doc_engine.js` (`drawScreenshotSpotlight`):** Fixed `1580×820` (~`2.04:1`) stretching hata kar **aspect-safe crop fitting** lagaya, aur `urlLabel` + `badge` ko **rotated `ctx.save()/rotate()` block ke andar** move kiya (pehle `tilt != 0` par titlebar se alag tairte the!). Narrow crops ke liye `urlBarW` auto-clamp kiya.
- **`templates/index.html` (`chapterBug`):** Fixed `224px` pill hata kar `measureText(label)` **dynamic width** lagaya (long chapter titles ab bahar nahi nikalte!).
- **`scripts/init_project.py`:** `chapters/ch00_intro.js` copy par `if not os.path.exists(...)` guard lagaya — re-run karne par edited intro ab overwrite nahi hoga.
- **`scripts/make_captions.py` (NEW):** `words.json` (ya `--script <plain.txt>`) → clean 1–2 line, overlap-free `captions.js` auto-generator.
- **`scripts/mix_real_audio.py`:** Added `--bgm-only` stem builder, **`float32` low-RAM buffers**, **lazy SFX loading** (sirf used SFX RAM mein!), **`3.0s` cosine/sine BGM loop crossfade** (hard `np.tile` jump khatam!), **`55ms` SFX fade-out** on `max_dur` cuts (click/pop khatam!), **percentile-adaptive voice ducking threshold**, **`alimiter`**, aur **2-pass linear `loudnorm` (`-14 LUFS`, `-1.5 dBTP`)**.
- **`scripts/render_parallel.mjs`:**
  - `pageerror`, `requestfailed`, aur local HTTP `≥ 400` par **fail-fast abort** (silent blank frames khatam!).
  - SHA-256 **chunk content hash** (`chunk_XXX.mp4.hash`) so code/asset edits auto-invalidate stale chunks.
  - `--format png` (lossless crisp text/highlighters) + default `--format jpeg --quality 94` (upgraded from `86`).
  - Pre-concat **audio vs video duration mismatch guard** (`> 1.5s` throws unless `--allow-duration-mismatch`).
- **`scripts/qa_project.mjs`:** Added `--from-timeline <timeline_master.json>` **shot-midpoint sampling**, HTTP `404` detection, **blank/flat frame auto-detection**, and replaced fragile inline Windows string interpolation with JSON metadata file via `sys.argv[1]`.
- **`scripts/check_pacing.py`:** Added **internal shot gap/overlap checks** (`> 0.35s`) + chapter start/tail coverage checks (`> 0.5s`).
- **`scripts/build_timeline.py`:** `sys.executable` fix + voiceover vs timeline duration mismatch warning (`> 1.5s`).
- **`scripts/capture_screenshots.mjs`:** Nonzero exit on failure, HTTP `≥ 400` & blank-page text check (`< 25 chars`), common cookie-banner auto-hide CSS.
- **`scripts/verify_mp4.py`:** Removed `-t 120` limit → **full-duration `ebur128=peak=true`** loudness & true-peak check!
