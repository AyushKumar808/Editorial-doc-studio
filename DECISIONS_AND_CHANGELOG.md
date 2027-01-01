# LLM Critical Decisions, Fixes & Root-Cause Log (`DECISIONS_AND_CHANGELOG.md`)

> **AUDIENCE: SKILL-MAINTENANCE ONLY (DO NOT READ DURING NORMAL VIDEO RUNS).**
> - **Making a video?** Skip this file completely (`0` tokens!). Active visual rules live in [references/visual-dna.md](references/visual-dna.md) (§6), licensing/API rules in [references/copyright-safety.md](references/copyright-safety.md), and runtime gotchas in [SKILL.md](SKILL.md).
> - **Modifying ANY file inside `skills/editorial-doc-studio/`?** Read this log first so you don't revert past fixes, then append a new numbered entry in strict order:
> 1. **`Problem kya aa rhi thi:`** Exact real defect, failure, gap, ya risk (no vague text).
> 2. **`Kya kiya:`** Exact files, functions, flags, ya cleanup changes.
> 3. **`Kyun kiya:`** Seedha reason aur is change ka exact benefit/trade-off.
> 4. **`Verified & DO NOT:`** Kaise verify hua (test/QA result) + regression guardrails jo kabhi revert nahi karne.
>
> *(Koi bhi section adhura ya alag order mein mat likho — koi bhi script/template/engine/config edit karne ke turant baad yahan update karna mandatory hai.)*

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

## 10. Visual / Media / Cartography Lessons (Historical Reference — Active Rules Moved!)
> Active guardrails moved to [references/visual-dna.md](references/visual-dna.md) (§6) so video runs stay lean. Keep only historical examples below:
- **Verified historical project traps (India–China example — future per-video notes go in `projects/<slug>/NOTES.md`):** `parl_old.jpg` actually depicts India's **new** Parliament building (label accurately); `india_expressway.jpg` has dashcam wipers at edges (zoom `≥ 1.30`); `shenzhen_night.jpg` has balcony railing at bottom (zoom `≥ 1.34`); narrow crops like `ss_gdp_pc` / `ss_china_pov` exposed the pre-fix `2.04:1` spotlight stretch bug.
- **Active rules (single source of truth, do NOT duplicate here):** See `references/visual-dna.md` (§3, §5, §6) for portrait framing, `measure_highlights.py`, `drawRubberStamp` cream-backing contrast, `getBlurredImage()`, `zoom ≥ 1.04` shake margin, `DataMeet India` layering, and subtitle safe zone; see `SKILL.md` for PowerShell 5.1 syntax.

---

## 11. Vendored `real-sfx` Audio Engine (`vendor/real-sfx/`) + Clutter Cleanup
- **Problem kya aa rhi thi:**
  - `mix_real_audio.py` mein pro sound-design features missing the: hard-cut SFX clicks/pops, short BGM loop jump, single loud boom par poori video ka volume dip, fixed `rms > 0.015` ducking, mono phone-speaker cancellation risk, heavy `float64` RAM usage, aur AAC overshoot true-peak check.
  - Imported Clipwing Skills repo `skills/skills/real-sfx/` double-nested tha, usmein duplicate `SKILL.md` tha (jo AI skill scanner ko confuse kar sakta tha), aur ~`6 MB` unrelated clutter (`packages/`, `site/`, `.github/`, `hyperframes-to-after-effects/`) pada tha.
- **Kya kiya:**
  - `skills/skills/real-sfx` (`6.74 MB`, MIT scripts + **`936` CC0 `uisfx` MP3s**) → `vendor/real-sfx/` shift kiya.
  - `vendor/real-sfx/SKILL.md` → **`ENGINE_GUIDE.md`** rename kiya; extra clutter folders delete kiye.
  - `vendor/real-sfx/config.json` ko `library/sfx/` (`tier: "main"`) par point karke `build_index.py` run kiya (`17` SFX indexed).
  - Naya bridge `scripts/timeline_to_cues.py` banaya: `audio_plan.json` → `real_sfx_cues.json`, `config.json` absolute path auto-sync (100% portable), `voice_stem.wav` (naam mein `"voice"` taaki `--duck-music`/`--voice-safe` sirf speech par trigger ho), `bgm_stem.wav` via `mix_real_audio.py --bgm-only`, aur `uisfx:<name>` support.
- **Kyun kiya:**
  - Pro-grade audio mixing engine dobara scratch se likhne ki zaroorat nahi padi (`mix.py` mein fade, `alimiter`, mono fix, peak anchor placement, `--voice-safe`, `-14 LUFS`, AAC overshoot repair already built-in hai).
  - `vendor/real-sfx/` mein alag rakhne se `editorial-doc-studio` **100% standalone** rehta hai aur kal upstream update aaye to seedha replace ho sakta hai.
- **DO NOT:**
  - `real-sfx` scripts ko `editorial-doc-studio/scripts/` mein flatten/merge mat karna (internal imports & updates toot jayenge).
  - `hear.py` (~`3.1 GB` model) default workflow mein install mat karna — sirf `build_index.py` (`0 MB`) aur optional `listen.py` (~`45 MB`) kaafi hai.
  - `vendor/real-sfx/ENGINE_GUIDE.md` ko wapas `SKILL.md` rename mat karna.

---

## 12. Online SFX Policy + `fetch_openverse_sfx.py` (`CC0`/`PDM`/`CC BY` Only)
- **Problem kya aa rhi thi:**
  - Local DB mein sirf `5` BGM aur `17` Mixkit SFX the — 2–3 videos ke baad saare videos same sound karne lagte.
  - `real-sfx` sirf local folders padhta hai, uske paas online SFX downloader nahi tha.
  - Live research se verify hua ki Openverse ke Freesound collection mein `CC0`/`CC BY` ke saath **`CC BY-NC`** (NonCommercial!) tracks bhi aate hain — blind download se YouTube monetization block ho sakta tha.
  - `library_db.py emit-credits` har SFX ko hardcoded `"Mixkit Free Sound Effects"` bolta tha, chahe wo Openverse/Freesound se aaya ho.
- **Kya kiya:**
  - Naya `scripts/fetch_openverse_sfx.py` banaya: Openverse Audio API (`source=freesound`, **zero API key**) + optional Freesound API v2 (`--freesound-key` / `FREESOUND_API_KEY`) se `sfx`, `transition`, `foley`, `ambient` search & download + `ffprobe` check + `429`/5xx backoff retry + `library_db.py add` + auto `build_index.py` refresh.
  - Strict license filter: sirf **`CC0`, `PDM`, `CC BY`** allow (`--allow-sa` optional); **`NC` / `ND` / `Sampling+` / unknown** hard-blocked.
  - `library_db.py emit-credits --sfx` + `build_timeline.py`: ab **sirf actually used SFX** ke real license/attribution emit hote hain (`Mixkit` grouped, `Openverse/Freesound` individually credited).
- **Kyun kiya:**
  - Script ke hisaab se fresh commercial-safe SFX/ambient/foley bina manual browsing ke local DB mein jama hon aur ek baar save hokar future videos mein reuse hon (Rule #1), bina copyright strike risk ke.
- **Known Platform Reality (DO NOT scrape / bypass):**
  - **Pixabay Music** & **Mixkit** ke official public audio APIs nahi hain — unse manually browser download karke `library/bgm/` ya `library/sfx/` mein drop karo aur `library_db.py add` se register karo.

---

## 13. Phase 1 Production Bug Fixes & Hardening
- **Problem kya aa rhi thi (real video defects):**
  1. `drawScreenshotSpotlight` fixed `1580×820` (`~2.04:1`) box tha — narrow/tall crops stretch hote the, aur `urlLabel` + `badge` rotate restore ke baad draw hone se tilt par browser bar se **alag tairte** dikhte the.
  2. `templates/index.html` `chapterBug` fixed `224px` box tha — lambe chapter labels bahar cut ho jate the.
  3. `init_project.py` re-run karne par edited `chapters/ch00_intro.js` bina pooche overwrite ho jata tha.
  4. `words.json` se `captions.js` banane ka koi script nahi tha (dummy placeholder rehta tha).
  5. `mix_real_audio.py` mein `max_dur` hard-cut clicks, `np.tile` BGM loop jump, 1-pass `loudnorm`, global peak dip, hardcoded `rms > 0.015` ducking, aur heavy `float64` RAM footprint tha.
  6. `render_parallel.mjs` `pageerror`/404 par rukta nahi tha (blank/broken frames MP4 mein ja sakte the), stale cached chunks detect nahi karta tha, `jpeg q86` double-compression se text/highlighters par artifacts aate the, aur `-shortest` audio/video mismatch par chupchaap ending kaat deta tha.
  7. `qa_project.mjs` 16-min video par sirf 12–24 random frames dekhta tha (~85–90% shots unchecked), inline Windows string interpolation fragile tha, aur blank/404 frames auto-flag nahi hote the.
  8. `check_pacing.py` shot ke beech ke gaps/overlaps nahi pakadta tha; `capture_screenshots.mjs` error par bhi exit `0` karta tha aur cookie banners/blank pages ignore karta tha; `verify_mp4.py` sirf pehle `120s` ka LUFS check karta tha.
- **Kya kiya & Kyun kiya:**
  - **`scripts/doc_engine.js` (`drawScreenshotSpotlight`):** Aspect-safe crop fitting + `urlLabel`/`badge` ko rotated transform ke andar shift + `urlBarW` clamp → **tilt par zero detach, zero stretching.**
  - **`templates/index.html` (`chapterBug`):** `measureText(label)` dynamic width → **lamba title kabhi overflow nahi karta.**
  - **`scripts/init_project.py`:** `if not os.path.exists(...)` guard on `ch00_intro.js` → **re-run safe.**
  - **`scripts/make_captions.py` (NEW):** `words.json` (ya `--script <plain.txt>`) → overlap-free 1–2 line `captions.js` → **manual subtitle kaam & placeholder bug khatam.**
  - **`scripts/mix_real_audio.py`:** `--bgm-only`, `float32` buffers, lazy SFX loading, `3.0s` cosine/sine loop crossfade, `55ms` SFX fade-out, percentile-adaptive ducking, `alimiter` + 2-pass linear `-14 LUFS` → **`real-sfx` ke liye clean BGM stem + safe standalone fallback.**
  - **`scripts/render_parallel.mjs`:** Fail-fast on `pageerror`/`requestfailed`/HTTP `≥ 400`, SHA-256 chunk cache hash, `--format png` (default `jpeg q94`), pre-concat audio/video duration mismatch guard (`> 1.5s`) → **broken frames, stale chunks, aur clipped endings khatam.**
  - **`scripts/qa_project.mjs`:** `--from-timeline` shot-midpoint sampling, HTTP `404` + blank/flat frame detection, safe JSON metadata file via `sys.argv[1]` → **har shot inspect hota hai bina blind spots ya Windows quote crashes ke.**
  - **`scripts/check_pacing.py`:** Internal shot gap/overlap (`> 0.35s`) + chapter start/tail gap (`> 0.5s`) checks → **hidden black gaps timeline level par hi pakde jate hain.**
  - **`scripts/build_timeline.py`:** `sys.executable` + voiceover duration mismatch warning (`> 1.5s`).
  - **`scripts/capture_screenshots.mjs`:** Nonzero exit on fail, HTTP `≥ 400`/blank-page check (`< 25 chars`), cookie-banner auto-hide CSS → **failed/empty proof captures chupchaap pass nahi hote.**
  - **`scripts/verify_mp4.py`:** `-t 120` hata kar full-duration `ebur128=peak=true` check → **poori video ki loudness & true peak verify hoti hai.**
- **Verified:** End-to-end scratch smoke test (`init_project.py` overwrite guard, `make_captions.py`, `timeline_to_cues.py --run` → `final -14.0 LUFS / -5.8 dBTP`, `qa_project.mjs --from-timeline` → `Errors: 0`, `generate_credits.py` → `Warnings: 0`).

---

## 14. Visual Direction Upgrade: 4 Mood Color Grades + Off-White Polish + `Camera2D` Rig v2 (`doc_engine.js`)
- **Problem kya aa rhi thi:**
  - Alag-alag Wikimedia scans, bright modern photos aur blinding `#FFFFFF` screenshots mein koi common cinema tone nahi tha → video alag-alag sources ka collage lagta tha.
  - Har frame par live `ctx.filter = "blur(...)"` CPU headless Chromium ko bohot slow kar deta tha, aur film dust sirf `12` basic white dots the.
  - Camera logic har helper mein bikhra hua tha: kisi city/face par exact zoom (`target`) karne ke liye manual `x/y` math karna padta tha, pan/tilt par khali kinare (black edges) dikhne ka risk tha, koi `kenBurns` preset ya slow-mo `timeRamp` helper nahi tha, aur `impactShake` camera ke bahar alag se laga hua tha.
- **Kya kiya:**
  - **4 Mood Color Grades (`COLOR_GRADES`, `gradeFilter()`, `applyColorGrade()`):** `archival_history` (warm sepia + faded blacks), `crisis_tension` (teal shadows + amber highlights), `modern_india_data` (crisp warm editorial paper), `editorial_night` (deep charcoal + rich contrast).
  - **Cached Film Grain (`drawFilmGrain()`):** Ek baar `256×256` deterministic grain tile build karke 16fps par shift (`createPattern`) — organic 35mm texture, zero per-frame noise loop.
  - **Off-White Screenshot Polish (`drawScreenshotSpotlight`):** `#FFFFFF` ki jagah warm `#F6F2E8` card + subtle multiply paper wash (`paperTint: true`) + **cached half-res blur backdrop** (`bgBlur` via `getBlurredImage`).
  - **Cached Blur & Rack Focus (`getBlurredImage()`, `drawRackFocus()`):** `WeakMap`-cached half-res offscreen blur canvases → smooth sharp↔blur focus pulls (`0..1`).
  - **Unified `Camera2D` Rig v2 (`evalCameraPath()`, `clampCameraToFrame()`, `kenBurns()`, `timeRamp()`, `withCamera()`, `camLayer()`):** Keyframed `{ t, x, y, target: [tx, ty], zoom, tilt, focus, ease }` paths, rotation-safe edge clamping (`clamp: true`), 1-line `kenBurns()` presets, deterministic `timeRamp()` slow-mo/speed-ramp curve, breathing (`breath`, zoom hamesha `≥` keyframe zoom — v1 QA mein `z=0.99` pakda & fix kiya!), integrated `hitTimes`/`shakeAmp` shake inside `withCamera()`, safe `try/finally` transform, aur multi-layer parallax (`depth`).
- **Kyun kiya:**
  - Sab photos/screenshots ek hi documentary camera se shoot hue lagein, fast CPU rendering bani rahe, aur complex camera moves (Delhi → Shanghai pan, rack focus, parallax, Ken Burns) 2–3 lines mein bina black-edge bugs ke likhe ja sakein.
- **Verified & DO NOT:**
  - Visual QA contact sheets pass (`Errors: 0`), including neon-magenta `#FF00FF` leak test (`0` exposed edge pixels across `target` + `tilt: 0.06` + `breath: 1.2` + `clamp: true`).
  - **DO NOT** revert to per-frame `ctx.filter = "blur(...)"` — CPU FPS collapse ho jata hai; hamesha `getBlurredImage()` / `drawRackFocus()` use karo.
  - Heavy `hitTimes` shake (`±14px`) wale full-bleed shots par `zoom ≥ 1.04` rakho taaki shake ke dauran kinare na dikhein.

---

## 15. Context-Budget Separation: Skill-Maintenance Log vs Active Production Rules
- **Problem kya aa rhi thi:**
  - `SKILL.md` har video run aur har subagent worker ke liye `DECISIONS_AND_CHANGELOG.md` (`~22.8 KB` / `~5,700` tokens, 14 sections) ko `READ FIRST` mandatory banata tha, jabki usmein ~93% content sirf purani bug-history aur maintainer notes the — aur sirf ~6–7% active production rules the.
  - Append-only changelog hone ki wajah se context tax har change ke saath permanently badh raha tha, aur lambi history mein asli 10 active guardrails dab rahe the (signal-to-noise dilution).
  - Project-specific asset traps (`parl_old.jpg`, `india_expressway.jpg`, `shenzhen_night.jpg`) global skill guidance mein mix ho rahe the.
- **Kya kiya:**
  - `SKILL.md`: `READ FIRST` ko role-based **Context Guard** se replace kiya — video runs par `DECISIONS_AND_CHANGELOG.md`, `vendor/real-sfx/*`, `assets/asia_geo.js`, `library/catalog.json`, aur full `words.json` read karne par explicit `DO NOT READ` lagaya, aur sirf 3 compact runtime gotchas (`hear.py`, PowerShell 5.1, no-scrape pointer) rakhe.
  - `references/visual-dna.md`: Naya `§6 Hard Technical Guardrails` add kiya (rubber-stamp contrast, cached blur only, shake zoom margin, highlight measurement, `DataMeet India` layering, per-project `NOTES.md` convention).
  - `references/copyright-safety.md`: Openverse/Freesound `CC0`/`PDM`/`CC BY` (`NC` blocked) aur no-scraping rule (Pixabay/Mixkit) move kiya.
  - `DECISIONS_AND_CHANGELOG.md`: Top header ko `SKILL-MAINTENANCE ONLY` mark kiya aur Section 10 se duplicated active rules hata kar `references/visual-dna.md` (§6) ko single source of truth link kiya (saari historical entries & India–China examples safely preserved).
- **Kyun kiya:**
  - Single Responsibility + Single Source of Truth: Video Producer AI ko `~5,700` tokens ki history padhni hi na pade (`~95%` reduction on this file), active rules crisp aur high-attention jagah pe milen, aur Skill Developer AI ke paas poori `DO NOT REVERT` history 100% preserved rahe.
- **Verified & DO NOT:**
  - Verified: `DECISIONS_AND_CHANGELOG.md` ke sirf `SKILL.md` mein references the (no subagent prompt breaks), saare active rules `SKILL.md` / `visual-dna.md` / `copyright-safety.md` mein migrated hain, aur koi history entry delete nahi hui.
  - **DO NOT** wapas `DECISIONS_AND_CHANGELOG.md` ko video runs / chunk workers ke liye mandatory `READ FIRST` mat banana, aur active rules is file mein duplicate mat karna (owner reference file mein update karo).

---

## 16. Progressive-Disclosure Context Refactor (Zero Feature Change)
- **Problem kya aa rhi thi:**
  - Rules, pacing tables, animation helper lists, CLI steps, aur copyright lists `SKILL.md`, `references/*.md`, aur `library/CATALOG.md` mein 3–4 jagah duplicated the.
  - Alag `references/engine-api.md` na hone se AI ko function signatures dekhne ke liye poori 922-line `scripts/doc_engine.js` (`~11,373` tokens) read karni padti thi.
  - `references/storyboard-schema.md` mein legacy `audio_real/` paths & missing `bgm_map.json`/`timeline_chXX.json` schema the; `references/multi-agent-workflow.md` Step 3 mein purana `mix_real_audio.py` pointer tha.
  - `scripts/verify_mp4.py` `ebur128=peak=true:framelog=verbose` chala raha tha, jo 15-min MP4 par ~`9,000` per-frame `I: ... LUFS` lines stdout mein dump karke context kha jaata tha.
- **Kya kiya:**
  - `SKILL.md`: Lean stage-based **Context Loader** router + `DO NOT READ` guard + 5 compact non-negotiable rules + full 8-step CLI pipeline (zero duplicated pacing/copyright/engine fluff).
  - `references/engine-api.md` (NEW): Complete exact cheatsheet for all 40 exports of `scripts/doc_engine.js` + common `vendor/motion.js` helpers.
  - `references/visual-dna.md`: Single Source of Truth for palette, fonts, framing, pacing table (§4), safe area (§5), and hard technical guardrails (§6) — tightened prose with zero lost rules.
  - `references/copyright-safety.md`: Single Source of Truth for allowed/blocked licenses, screenshot rules, 3 BGM tiers, Openverse/Freesound/Mixkit/no-scrape policy, maps, and pre-publish checklist.
  - `references/multi-agent-workflow.md`: Removed duplicated pacing table (linked `visual-dna.md` §4), aligned Step 3 audio pointer to `timeline_to_cues.py --run` (+ `mix_real_audio.py` fallback).
  - `references/storyboard-schema.md`: Updated to match current `db:bgm_*`, `db:sfx`, `bgm_map.json`, `work/chXX/timeline_chXX.json`, and `chapters/chXX.js` contracts.
  - `scripts/library_db.py` (`rebuild_md`) + rebuilt `library/CATALOG.md`: Removed duplicated Rule #1 banner and duplicated 24 animation rows (replaced with link to `references/engine-api.md`); kept full BGM/SFX/map lookup tables.
  - `scripts/verify_mp4.py`: Switched `framelog=verbose` → `framelog=quiet` and parsed only the final `Summary:` block (exact same full-duration `I:` LUFS & `Peak:` dBFS check, 2 output lines instead of thousands).
- **Kyun kiya:**
  - Har file ka 1 clear job aur har rule ka 1 owner (SSOT + Progressive Disclosure) hone se LLM sirf current stage ke liye required file load karta hai — same features & same output quality par drastically kam tokens lagte hain.
- **Verified & DO NOT:**
  - Verified: `library_db.py rebuild-md` clean, `py_compile` pass on `library_db.py` & `verify_mp4.py`, `verify_mp4.py` summary check tested on 1s synthesized MP4 (exact 2 `LOUDNESS:` lines), all 40 `doc_engine.js` exports accounted for in `references/engine-api.md`, and zero `scripts/` logic/features removed or added.
  - **DO NOT** re-duplicate pacing/copyright/animation tables across multiple files, and **DO NOT** switch `verify_mp4.py` back to `framelog=verbose`.

---

## 17. Zero-Quality-Risk Bug Fixes (Camera Noise, Licenses, Credits, Retry, QA, Render & Path Guards)
- **Problem kya aa rhi thi:**
  1. `doc_engine.js` `evalCameraPath()` ne `noise2D()` (`[-1, 1]`) ko `[0, 1]` maan kar `* 2 - 1` lagaya (`[-3, +1]` left/up/CCW bias) aur breathing zoom `1 + noise2D(...)` `< 1.0` shrink ho sakta tha.
  2. `library_db.py cmd_add` SFX branch `title`, `artist`, `license_url`, `attribution` drop karta tha (Openverse/Freesound `CC BY` attribution lost → YouTube credit mein sirf slug ID).
  3. `generate_credits.py`: SFX licenses par `UNSAFE_RE` check missing tha; `file == ""` par `"" in code_blob` hamesha `True` hota tha; commented-out IDs "used" count hote the; `title=None` par `AttributeError` crash tha.
  4. `fetch_openverse_sfx.py`: `is_allowed_license` mein raw `"by" in s` substring bypass (`"copyrighted by sony"` / `"lobby"` allow ho sakta tha).
  5. `fetch_licensed_assets.py`: raw substring `"-nc"`/`"-nd"`/`"copyrighted free use?"` filter, HTTP `429`/5xx retry missing, missing-manifest local files silent overwrite, aur `Image.open` without `with` context manager.
  6. `render_parallel.mjs`: missing `--audio` path par chupchaap silent MP4 `SUCCESS`; cache hash `vendor/` + `assets/asia_geo.js` ignore karta tha aur code files ke liye content hash nahi tha; `ff.stdin` error listener missing tha.
  7. `qa_project.mjs`: hardcoded `"python"` aur `catch` block har Python/PIL error ko `"BLANK/FLAT FRAME DETECTED"` bol kar swallow karta tha.
  8. `vendor/server.mjs` & `vendor/browser.mjs`: `startsWith(absDir)` prefix check sibling folder (`/foo_secret`) bypass allow karta tha.
- **Kya kiya:**
  - `scripts/doc_engine.js`: `evalCameraPath()` mein symmetric `noise2D` (`[-1, 1]`) + zoom breathing ko `0.5 + 0.5 * noise2D(...)` map kiya (`≥ 1.0` guaranteed).
  - `scripts/library_db.py`: SFX entry mein `title`, `artist`, `license_url`, `attribution` persist kiye.
  - `scripts/generate_credits.py`: URL-safe comment stripping, SFX `UNSAFE_RE` check, non-empty `file` guard, aur `title or aid` fallback.
  - `scripts/fetch_openverse_sfx.py` & `scripts/fetch_licensed_assets.py`: strict word-boundary license regex, `429`/5xx backoff retry (`Retry-After` aware), local-file reuse guard (`exists_without_manifest`), aur `with Image.open(...)`.
  - `scripts/render_parallel.mjs`: missing `--audio` hard-fail, real SHA-256 content hash for code/config + `vendor/` + `asia_geo.js` included, aur `ff.stdin.on("error", ...)`.
  - `scripts/qa_project.mjs`: `resolvePythonBin({ imaging: true })` + `e.status === 2` blank-frame vs Python error separation.
  - `vendor/server.mjs` & `vendor/browser.mjs`: `path.relative`-based `isInsideDir()` containment check.
- **Kyun kiya:**
  - Sirf indisputable correctness, copyright, security, aur reliability bugs fix kiye — **zero creative template lock-in** (LLMs still write 100% custom `chapters/chXX.js`, quality strictly UP).
- **Verified & DO NOT:**
  - Verified: `py_compile`, `node --check`, license edge-case unit checks, `evalCameraPath` 1,000-sample breathing test (`zoom >= 1.0`, zero bias), `library_db` SFX attribution round-trip, `generate_credits` edge cases, `browser.mjs` sibling-prefix test, aur `render_parallel.mjs` missing-`--audio` fail-fast.
  - **DO NOT** revert to `* 2 - 1` on `noise2D`, raw `"by" in s`, `startsWith(absDir)`, silent missing `--audio`, ya hardcoded `"python"` in `qa_project.mjs`.

---

## 18. Topic-Neutral Aliases & World Map Default Fix (Non-Breaking)
- **Problem kya aa rhi thi:**
  - Pilot v2 (India–China) extraction ke baad `doc_engine.js` mein `PAL.china*`/`PAL.india*`, `COLOR_GRADES.modern_india_data`, `templates/ch00_example.js` (Asia-centered red/saffron), aur `drawWorldMap` ke default `chinaAlpha = 0.9` / `indiaAlpha = 0.9` reh gaye the.
  - Non-India–China documentaries mein LLM agar `chinaAlpha: 0, indiaAlpha: 0` pass karna bhool jaata, toh map par China red aur India saffron galti se highlight ho jaate. (Sirf alpha `0` kar dene se map par hole ban jaata kyunki main loop `IND`/`CHN` skip karta hai.)
- **Kya kiya:**
  - `scripts/doc_engine.js`: `PAL` mein topic-neutral aliases (`accentA`, `accentADark`, `accentAGlow`, `accentB`, `accentBDark`, `accentTeal`) add kiye (legacy `china*`/`india*` intact); `COLOR_GRADES.editorial_clean = COLOR_GRADES.modern_india_data` add kiya aur `applyColorGrade` / `drawScreenshotSpotlight` default ko `editorial_clean` kiya; `drawWorldMap` ko neutral-by-default banaya (`CHN`/`IND` neutral `landFill` mein draw hote hain jab tak `highlight.{CHN,IND}` ya legacy `chinaFill/chinaAlpha/indiaFill/indiaAlpha` pass na ho; `0` explicit hone par hide hota hai; official `DataMeet India` composite silhouette hamesha ON TOP).
  - `references/engine-api.md`, `references/visual-dna.md`, `templates/ch00_example.js`: neutral names & world view update kiye.
- **Kyun kiya:**
  - Har genre/region ki documentaries bina red/saffron priming ya unwanted map highlights ke ban sakein, aur purane projects 100% backward-compatible rahein.
- **Verified & DO NOT:**
  - Verified: `node --check` clean + mock-canvas Node test across all 4 `drawWorldMap` modes (default neutral with NO hole & India ON TOP, `highlight.{IND,CHN}`, legacy `chinaFill/indiaAlpha`, explicit `chinaAlpha: 0`) + alias equality check (`PAL.accentA === PAL.china`, `COLOR_GRADES.editorial_clean === COLOR_GRADES.modern_india_data`).
  - **DO NOT** `drawWorldMap` mein `chinaAlpha = 0` ko fallback `landFill` ke bina mat lagana (hole ban jaata hai), aur official `DataMeet India` silhouette hamesha neighbors ke upar hi draw karo.


---

## 19. Bundled OFL Variable Fonts + 6 Kinetic Documentary Widgets (`scripts/doc_engine.js`)
- **Problem kya aa rhi thi:**
  - `vendor/fonts/` mein 4 OFL variable fonts (`Oswald`, `Inter`, `JetBrains Mono`, `Noto Sans Devanagari` — `1.8 MB`) bundled the, par poore skill mein unka `0` reference tha; `doc_engine.js` Windows-only fonts (`Bahnschrift`, `Impact`, `Segoe UI`, `Nirmala UI`, `Consolas`) use karta tha.
  - Classic documentary widgets (rolling number counter, horizontal timeline rail, hand-drawn Vox circle/underline/arrow, lower-third ID card, word-highlight subtitles, aur 2.5D cutout parallax) built-in nahi the — LLM ko har shot ke liye custom Canvas math likhna padta tha.
  - `drawDocSubtitle` sirf plain static pill tha aur 2 lines se zyada lamba text horizontally squish ho jaata tha.
- **Kya kiya:**
  - **`scripts/doc_engine.js` (`loadEditorialFonts()`, `FONT`):** `import.meta.url`-relative `FontFace` loader (`Oswald 200..700`, `Inter 100..900`, `JetBrains Mono 100..800`, `Noto Sans Devanagari 100..900`) — `loadImages()` & `templates/index.html` mein auto-awaited; `_hasDevanagari()` guard to avoid breaking Devanagari matras with `letterSpacing`.
  - **`drawDocSubtitle` upgrade:** Backward-compatible `{ start, end, text }` + exact `cue.words[]` word-highlight (auto length-weighted fallback, `wordHighlight: false` to disable, optional `highlightBg`), clean balanced 2–3 line wrap inside `y: 930..1080`.
  - **New exports (`40 -> 47`):** `loadEditorialFonts`, `drawCounter` (incl. `en-IN` / `en-US` locale + WCAG-safe dark/light default `deltaColor`), `drawTimelineRail`, `drawCalloutCircle` (`circle`/`underline`), `drawCalloutArrow`, `drawLowerThird` (safe above `y=930`), `drawCutoutParallax` (3-layer blurred bg → headline behind → cutout PNG in front).
  - **`templates/index.html`, `references/engine-api.md`, `references/visual-dna.md`:** Updated font loading & API docs.
- **Kyun kiya:**
  - Cross-platform broadcast-grade English + Hindi/Devanagari typography (`Impact` meme look khatam) aur 1-line reusable Vox/Johnny Harris motion primitives → **higher video quality + drastically less per-shot boilerplate**.
- **Verified & DO NOT:**
  - Verified: `node --check scripts/doc_engine.js` clean (`1719` lines, `47` exports) + real headless Chromium 6-scene QA render (`4/4` fonts `status: "loaded"`, `0` pageerror/console/HTTP errors, visually inspected `qa_point3_sheet.jpg` + full-res `s_1`/`s_3`/`s_4` incl. Hindi Devanagari conjuncts & `फ़ैसलों` word highlight).
  - **DO NOT** hardcode Windows-only fonts back as primary in `FONT`, **DO NOT** apply `letterSpacing > 0` to Devanagari strings, and **DO NOT** declare `Oswald` weight descriptor beyond `200 700` (matches TTF `fvar` axis).


---

## 20. Full-Power `real-sfx` Integration Without LLM Context Bloat (`build_timeline.py`, `timeline_to_cues.py`, `SKILL.md`)
- **Problem kya aa rhi thi:**
  - `vendor/real-sfx/` ke 38 scripts (`mix.py`, `picker.py`, `verify.py`, `critique.py`...) mein variety `pick`, `loop_to` ambience, DSP (`pitch`/`lowpass`/`highpass`/`pan`/`reverse`/`layers`), post-AAC overshoot true-peak repair, aur 11-axis critique pehle se the — par `timeline_to_cues.py` sirf ~20% wire kar raha tha.
  - `SKILL.md` Step 7 pehle audio-only WAV banata tha (bina `--video`), isliye `mix.py` line `1252` par `if mix_mp4 is None: break` karke AAC overshoot repair loop skip kar deta tha.
  - `library/sfx/` mein `ambience: 0` tha (`17` clips total), aur `timeline_to_cues.py` ke docstring mein likha `critique.py` kabhi call hi nahi hota tha.
- **Kya kiya:**
  - **`scripts/build_timeline.py`:** `_compile_sfx_hit()` adds non-breaking pass-through for `REAL_SFX_EXTRAS` (`pick`, `role`, `anchor`, `gain_db`, `pack`, `fade_in`, `fade_out`, `fade_curve`, `loop_to`, `fit_dur`, `pitch`, `reverse`, `lowpass`, `highpass`, `pan`, `mono`, `layers`, `bed`, `keep_level`, `label`) + chapter `ambient[]` → `audio_plan.json["ambient_beds"]` (auto `loop_to`, fades, `lowpass: 4500`, `role: "ambience"`). Skips `pick:`/`uisfx:` in initial `emit-credits`.
  - **`scripts/timeline_to_cues.py`:** Full cue + `ambient_beds` + `pick:<role>` / `"pick": {...}` + DSP pass-through; **zero-context auto micro-variety** (`--auto-vary` default ON: deterministic subtle `pitch`/`gain_db` nudge when exact same non-tonal/non-ambience SFX repeats); full `mix.py` flags (`--snap-beats`, `--stems`, `--masking`, `--plan`, `--sfx-trim-db`, `--lead-ms`, `--ceiling-db`, `--no-tonal-fit`, `--no-voice-safe`, `--no-duck-music`); verbose `mix.py` output redirected to `_audio_mix.log` (only ≤4 summary lines printed); auto `verify.py` (1 line), auto compact `critique.py` (full report → `audio_critique.md`, compact axes + top 3 issues printed), and post-mix `refresh_credits_from_resolved()` so picked Openverse/Freesound clips get exact YouTube credits.
  - **`SKILL.md` Step 7, `references/storyboard-schema.md`, `references/multi-agent-workflow.md`:** Flipped Step 7 to **silent MP4 → `timeline_to_cues.py --video final_silent.mp4 --out-audio final_1080p.mp4 --run`** (zero line/token growth in `SKILL.md`!).
  - **`library/sfx/amb_city_distant.mp3`:** First verified `CC0 1.0` Freesound ambience clip fetched via `fetch_openverse_sfx.py` (`167.59s`, `NightCity-1.wav` by Dr. Macak) and indexed (`17 → 18` sounds, `ambience=1`). *(Note: subsequent anonymous Openverse requests hit `HTTP 429` rate limit — add more ambience later or with `FREESOUND_API_KEY`.)*
- **Kyun kiya:**
  - Poora `real-sfx` engine (`pick`, ambience, DSP, AAC `256k` overshoot repair, `verify.py`, `critique.py`, accurate resolved credits) bina `vendor/real-sfx/` touch kiye aur bina LLM context badhaye activate ho gaya.
- **Verified & DO NOT:**
  - Verified: `py_compile` clean + real end-to-end 12s synthetic video-mux smoke test (`build_timeline.py` → `timeline_to_cues.py --video final_silent.mp4 --out-audio final_1080p.mp4 --run`): `pick:whoosh` auto-resolved to `swoosh_1` (distinct from `whoosh_1`!), repeated `whoosh_1` auto-pitched `+0.8`, `impact_3` DSP applied (`pitch -2, lowpass 5000, pan -0.25`), `amb_city_distant` looped `12.0s`, `VERIFY: OK | cues=6 missing=0 off=0 | sfx_peak=-11.2dB | mono=1.7dB`, `CRITIQUE` compact 4-line summary + `audio_critique.md`, `CREDITS SYNCED: 1 BGM + 4 resolved DB SFX`, `final -15.3 LUFS / -1.7 dBTP`, exit `0`.
  - **DO NOT** revert Step 7 back to running `timeline_to_cues.py` without `--video` (silently disables `mix.py`'s AAC overshoot repair!), and **DO NOT** dump raw `mix.py` or `critique.py` stdout into LLM context (keep `_audio_mix.log` & `audio_critique.md` on disk).


---

## 21. Creative-Friendly `readcheck` Pre-Render QA (`scripts/qa_project.mjs`)
- **Problem kya aa rhi thi:**
  - `qa_project.mjs` sirf 1 midpoint frame/shot sample karta tha (late stamp slams / end overlaps / transitions miss ho jaate the) aur `vendor/stage.js` mein pehle se bane `window.__EXPLAINER_READCHECK__()` ko kabhi call hi nahi karta tha.
  - Missing `--from-timeline` file par silently 12 uniform frames par fallback kar jaata tha; `page.on("requestfailed")` listener missing tha.
  - `stage.js` `safe.bottom = 988` hai jabki `visual-dna.md` §5 subtitle bar `y: 930..1080` mein rehta hai — naive `safe.bottom` check subtitle collision miss kar deta.
  - 15-min video par ~15–17 chhoti `480×270` contact sheets Vision LLM mein bhejni padti thin.
- **Kya kiya:**
  - **`scripts/qa_project.mjs`:**
    - Multi-point sampling (`--sample-mode tri` default: `start+0.35s`, `mid`, `end-0.35s`, deduplicated `<0.15s`; `--sample-mode mid` optional).
    - Wired `window.__EXPLAINER_READCHECK__(t)` with **creativity-preserving split**:
      - **HARD FAIL (exit `1`):** `pageerror`, `console` error, HTTP `≥ 400`, `requestfailed`, missing/empty `--from-timeline`, `BLANK`/flat frame (ignoring cut-flash windows `±0.16s`), non-creative `FRAME_CUTOFF` (`<12px` edge), and `SUBTITLE_COLLISION` (`y1 > 928` on `16:9`, unless `--no-subtitles`).
      - **WARN + Annotated `qa_flagged_*.jpg` (`960×540` red/amber bounding boxes, never auto-fails!):** text `OVERLAP` (`≥ 15%` of smaller box, ignoring shadow dupes & fade `< 0.40`), `SAFE_MARGIN` drift, and edge bleeds for `CREATIVE_BLEED_ROLES` (`stamp`, `parallax_headline`, `parallax_sub`). Opt-in `--strict-readcheck`.
    - Compact `4×4` overview `qa_sheet_*.jpg` (1 `mid` frame/shot) + `qa_report.json` + compact `<12`-line stdout.
    - `framesDir` cleanup moved to `finally`; supports `--aspect 9:16` & `--no-overview`.
  - **`SKILL.md` Step 6 & `references/multi-agent-workflow.md`:** Updated to document `qa_flagged_*.jpg` + overview sheets (zero line growth!).
- **Kyun kiya:**
  - Zero template lock-in + creative freedom preserved (bold stamps/parallax stay `WARN` for Art-Director judgement!), real bugs caught even outside shot midpoints, and sharply fewer Vision tokens needed.
- **Verified & DO NOT:**
  - Verified: `node --check scripts/qa_project.mjs` clean + 3 real headless Chromium tests:
    - Case A (`DIRTY`, bug only at `t=7.65s` end): `hard=1, warn=1` → caught `SUBTITLE_COLLISION (y1=961 > 928)` + `OVERLAP (62%)` → `EXIT 1` + generated red/amber-boxed `qa_flagged_1.jpg`.
    - Case B (missing `--from-timeline`): hard-failed `EXIT 1` (no silent fallback).
    - Case C (`CREATIVE` stamp overlap + big `1991` parallax, zero hard bugs): `hard=0, warn=1` → `EXIT 0` + generated `qa_flagged_1.jpg`.
  - **DO NOT** turn `OVERLAP` or `CREATIVE_BLEED_ROLES` (`stamp`, `parallax_*`) into default hard fails (causes timid boring layouts), **DO NOT** replace `y1 > 928` with `stage.safe.bottom` (`988`), and **DO NOT** drop overview `qa_sheet_*.jpg` completely (non-text bugs still need eyes!).


---

## 22. Clean Borderless Soft-Yellow Screenshot Highlighter (`drawScreenshotSpotlight`)
- **Problem kya aa rhi thi:**
  - `drawScreenshotSpotlight` mein `hl.border: true` hardcoded heavy **`5px` red border (`PAL.china` `#C8322D`)** draw karta tha, aur default yellow fill (`rgba(255, 224, 51, 0.88)`) harsh square corners ke saath kaafi heavy/neon lagta tha — Nitish Rajput / Vox style clean, halka yellowish focus feel nahi aata tha.
- **Kya kiya:**
  - **`scripts/doc_engine.js` (`drawScreenshotSpotlight`):** Default yellow `multiply` sweep ko soften karke `rgba(255, 226, 82, 0.62)` + subtle rounded ends (`roundRect` radius `3`) banaya; default **100% borderless** (thin `2.5px` stroke sirf tab jab explicit CSS color string `border: "#..."` pass ho — `border: true` par koi forced red box nahi); aur optional **`dimOthers`** (`0..0.72`, default `0`) spotlight dim (`evenodd` cutout) add kiya.
  - **`references/engine-api.md` & `references/visual-dna.md`:** Documented borderless soft-yellow default & `dimOthers`.
- **Kyun kiya:**
  - Proof screenshots par sharp distracting red boxes hata kar crisp, readable, Nitish Rajput / Johnny Harris editorial marker look milta hai.
- **Verified & DO NOT:**
  - Verified: `node --check scripts/doc_engine.js` clean + real headless Chromium render comparing default borderless soft-yellow sweep vs optional `dimOthers: 0.24` vs old `border: true` (zero red box!).
  - **DO NOT** restore hardcoded `PAL.china` `5px` red border on `hl.border: true` inside `drawScreenshotSpotlight`.


---

## 23. Zero-Template Context Optimization (`pack_worker_brief.py` + `validate_chapter.py`)
- **Problem kya aa rhi thi:**
  - `> 3 min` multi-agent videos mein har chunk worker `SKILL.md` + `engine-api.md` + `visual-dna.md` + `copyright-safety.md` + `storyboard-schema.md` (+ `CATALOG.md`) baar-baar read karta tha (`~7,060–8,362` tok/worker → `~70k–83k` repeated input tokens on a 10-chapter video!).
  - Worker output verify karne ke liye alag-alag commands (`check_pacing`, syntax check, manual media/SFX ID check) chalani padti thin → extra retry turns.
  - JSON `scene_player.js` shortcut avoid kiya kyunki bade videos par LLM lazy hokar generic templates ship kar sakta hai.
- **Kya kiya:**
  - **`scripts/pack_worker_brief.py` (NEW):** Generates ONE self-contained `work/<ch>/brief_<ch>.md` (~`650–950` tokens) with spine entry, SSOT pacing limits (imported from `check_pacing.py`), previous chapter's closing `kind`/`layout`/`sfx`, already-used media IDs, exact `[start..end]` transcript slice, compact `library/catalog.json` SFX/ambient cheat-line, widget list, essential guardrails, and `validate_chapter.py` command.
  - **`scripts/validate_chapter.py` (NEW):** Single-pass validator replacing multiple worker turns — runs `check_pacing.check_chapter()`, spine mode/range alignment, shot `media_ids[]` vs `manifest_<ch>.json`/`assets_manifest.json`, `sfx[]`/`bridge_sfx[]`/`ambient[]` vs `library/catalog.json` (allowing `pick:*` & `uisfx:*`), `facts_<ch>.json` `NEEDS_CHECK` count, and `chapters/<ch>.js` checks (`node --check`, exported function, no `Math.random()`/`Date.now()`, no `/core/` import, live `ctx.filter blur()` warning).
  - **`SKILL.md` Step 4 & `references/multi-agent-workflow.md` Layer 2:** Wired both scripts cleanly while keeping 100% freehand `chapters/chXX.js` creativity.
- **Kyun kiya:**
  - ~8× smaller per-worker startup context + single-command validation + stronger cross-chapter continuity — **with 0% template/laziness risk**.
- **Verified & DO NOT:**
  - Verified: `py_compile` clean on both scripts + real multi-chapter scratch test (`ch00` valid prev chapter + `ch01` brief token measure + `validate_chapter.py` passing valid `ch01` and failing dirty `ch02` with missing media, unknown SFX, JS `Math.random()`, `/core/` import, spine mode mismatch, and pacing violations).
  - **DO NOT** introduce mandatory JSON scene templates that discourage bespoke `chapters/chXX.js` storytelling, and **DO NOT** duplicate pacing thresholds inside `pack_worker_brief.py` (keep importing `MODES` from `check_pacing.py`).


---

## 24. Stamp Spacing, `render_parallel.mjs` Cache/BT.709/Browser Reuse, & `qa_project.mjs` All-Frame Blank Probe
- **Problem kya aa rhi thi:**
  1. `doc_engine.js` `drawRubberStamp()` `ctx.measureText(text)` bina `ctx.letterSpacing = "2px"` ke chalta tha, jabki `stage.drawText` `letterSpacing: 2` ke saath draw karta tha → lambe stamps border ke bahar clip ho sakte the.
  2. `render_parallel.mjs`: global hash mein non-visual files (`work/*`, `facts_master.json`, `audio_plan.json`, `audio_credits.json`, `timeline_master.json`, etc.) + image `mtimeMs` shaamil the (1 fact typo = saare 20-min chunks re-render!); `--only` missing chunks par concat crash kar deta tha & stale mixed hashes warn nahi hote the; H.264 stream mein `bt709` color matrix + VUI tags missing the (YouTube/QuickTime gamma shift); aur har chunk par naya Chromium launch hota tha.
  3. `qa_project.mjs`: non-overview `start`/`end` samples par agar frame blank + zero-text ho (`hasFlags === false`), to screenshot hi nahi liya jaata tha aur blank detection skip ho jaata tha (aur `--no-overview` par poora blank check off ho jaata tha!).
- **Kya kiya:**
  - **`scripts/doc_engine.js` (`drawRubberStamp`):** `_hasDevanagari(text) ? 0 : 2` ko `ctx.letterSpacing` aur `stage.drawText` dono mein match kiya.
  - **`scripts/render_parallel.mjs`:** `NON_VISUAL_DIRS`/`NON_VISUAL_FILES` excluded + pure SHA-256 content bytes for all hashed files; `scale=out_color_matrix=bt709:out_range=tv,setparams=...` + `-x264-params colorprim=bt709:transfer=bt709:colormatrix=bt709:fullrange=off` + `-color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709`; pre-concat missing/stale-hash check (`--only` safely skips concat with warning when other chunks missing); per-worker browser reuse (`MAX_CHUNKS_PER_BROWSER = 4`, fresh `newContext()` per chunk for `15.4 GB` RAM safety).
  - **`scripts/qa_project.mjs`:** Fast `<1ms` in-browser `64×36` luminance/std blank probe on **every** `start`/`mid`/`end` sample (including zero-text non-overview frames & `--no-overview`), skipping cut-flash windows (`±0.16s`); triggers full screenshot + red-boxed `qa_flagged_*.jpg` + hard FAIL only when blank is actually detected.
- **Kyun kiya:**
  - Clean stamp borders (English + Hindi), exact Chrome→YouTube/QuickTime BT.709 colors, zero wasted 20-min re-renders on metadata edits, safer `--only` renders, faster multi-chunk rendering, aur zero black-frame blind spots at shot edges (`0` extra Vision tokens).
- **Verified & DO NOT:**
  - Verified: `node --check` on all 3 files + live tests (`--only 0` safe concat skip, non-visual JSON mutation kept `0/2` chunks re-rendered, `ffprobe` verifying ALL 4 BT.709 tags, `qa_project.mjs --no-overview` catching pure black `t=3.65s` end frame `EXIT 1` + `qa_flagged_1.jpg`, visual check of 23-char English + Hindi rubber stamps).
  - **DO NOT** remove `setparams` + `-x264-params` BT.709 flags (FFmpeg leaves `color_primaries`/`color_transfer` `unknown` without them!), **DO NOT** re-include `work/` or non-visual JSONs in `computeProjectHash()`, and **DO NOT** drop the `64×36` blank probe on non-overview frames.


---

## 25. Playwright DOM Exact Highlight Boxes (`capture_screenshots.mjs → targets.json`)
- **Problem kya aa rhi thi:**
  - `measure_highlights.py` sirf **blue RGB bars** aur **light-background dark text** detect karta tha — dark-mode pages, red/green/orange charts, ya subtle text par LLM ko highlight coordinates guess karne padte the (= misaligned yellow sweeps + extra retry turns).
  - `capture_screenshots.mjs` mein URL scheme validation (`http:`/`https:`) missing thi.
- **Kya kiya:**
  - **`scripts/capture_screenshots.mjs`:** Screenshot capture ke turant baad live Playwright DOM se `window.devicePixelRatio`-scaled pixel-exact boxes extract karke `<out-dir>/<id>.targets.json` + merged `<out-dir>/targets.json` write karta hai (`--no-targets` / `--no-combined` opt-out):
    - **`lines[]`:** `Range.getClientRects()` merged by Y-band (gap `<= 64px` so table columns stay separate!), inline `<b>`/`<a>` fragments merged into 1 crisp line rect, optional `target_queries` priority sorting, capped at `40` lines (compact — no DOM dump!).
    - **`bars[]`:** non-background visible `svg rect` (color- & dark-mode-agnostic, excludes background rects `> 55%` of SVG area), capped at `30` bars.
    - **`selectors[]`:** optional explicit CSS selectors from `screenshots.json`.
    - Added `assertHttpUrl()` (`http:`/`https:` only).
  - **`SKILL.md` Step 4 & `references/storyboard-schema.md`:** Documented `<id>.targets.json` (`measure_highlights.py` retained as fallback for `<canvas>`/iframe charts).
- **Kyun kiya:**
  - Pixel-exact highlighter coordinates on ANY website (dark mode, red/orange/green bars, Hindi/English) with zero guessing/retry loops and tiny LLM footprint.
- **Verified & DO NOT:**
  - Verified: `node --check scripts/capture_screenshots.mjs` clean + real dark-mode HTTP test (wrapped multi-line HTML w/ inline `<b>`, Hindi Devanagari line, 4 red/amber/emerald/orange SVG bars, `#chart-card` selector) → visually verified yellow line boxes & emerald bar boxes landing pixel-accurately on `ss_dark_overlay.jpg`.
  - **DO NOT** replace `Range.getClientRects()` with `el.getBoundingClientRect()` for paragraphs (merges multi-line text into one tall box), and **DO NOT** dump raw HTML/full DOM into `targets.json`.


---

## 26. Auto-Generated `chapters_registry.js` & Used-Only `assets_registry.js` (`build_timeline.py`, `templates/index.html`)
- **Problem kya aa rhi thi:**
  - `templates/index.html` mein sirf `ch00_intro.js` hardcoded tha aur `ASSET_FILES = {}` khali tha → har naye chapter ya photo par manual `index.html` editing (= import typos, duplicate `draw` export collisions, forgotten asset entries, ya stale unused assets wasting Chromium RAM).
- **Kya kiya:**
  - **`scripts/build_timeline.py` (`write_registries()`):**
    - Auto-generates **`chapters_registry.js`** with strict `export function draw*` / `export const draw*` / `export default` detection and **aliased imports** (`_ch_00_ch00`, `_ch_01_ch01`, ...) → zero name collisions even if every chapter exports `draw`.
    - Auto-generates **used-only `assets_registry.js`** (scans comment-stripped `chapters/*.js` + `timeline_master.json` `media_ids` + `IMG.foo`/`IMG["foo"]`) → leaner Chromium RAM; warns clearly if `IMG.<id>` is referenced without a manifest entry.
  - **`templates/index.html`:** Imports `CHAPTERS_REGISTRY` & `ASSET_FILES` (zero manual edits for new chapters/assets!); keeps exact global `t` contract `(st, t, IMG, DURATION, chStart, chEnd)`, ensures final frame `t === DURATION` hits the last chapter cleanly, and preserves optional `window.CUSTOM_OVERLAY(st, t, IMG, DURATION)` hook for cross-boundary transitions.
  - **`SKILL.md` Step 5 & `references/storyboard-schema.md` §7:** Updated contract docs (old projects remain 100% untouched & compatible!).
- **Kyun kiya:**
  - Pure switchboard wiring automation — **0% template/creative lock-in**, kills manual `index.html` bugs, prevents RAM waste from unused assets, and works from day 1 via `init_project.py`.
- **Verified & DO NOT:**
  - Verified: `py_compile` clean + Test 1 (`init_project.py` → `qa_project.mjs` `Errors: 0`) + Test 2 (3 chapters: 2× `export function draw` + 1× `export default`, `used_card` included, `unused_card` excluded, `ghost_missing` warning printed, `qa_project.mjs` at `t=1.0, 3.0, 6.0` exact final frame → `hard=0 | warn=0 | Errors: 0`).
  - **DO NOT** remove import aliasing in `chapters_registry.js`, **DO NOT** revert last-chapter `t <= c.end` (drops final frame!), and **DO NOT** load full unused `assets_manifest.json` eagerly.


---

## 27. Mandatory Whole-Film `story_anchor` + Lead-In Context Guard (`pack_worker_brief.py`)
- **Problem kya aa rhi thi:**
  - Isolated chunk workers ko sirf apna `60–120s` slice milta tha — agar `story_anchor` optional hota ya Main Director placeholder chhod deta, to middle chapters (`ch04`, `ch07`, `ch09`) hook promise, central question, 2-color identity, recurring motifs, aur exact pichhle sentences se blind ho jaate.
  - Parallel wave mein `ch01` aur `ch02` saath launch hone par `work/ch01/timeline_ch01.json` abhi bana nahi hota, so `prev_state` khaali reh jaata tha.
- **Kya kiya:**
  - **`scripts/pack_worker_brief.py`:**
    - Hard-blocks (`EXIT 1`) blind multi-chapter briefs agar `story_anchor.{central_question,hook_promise,tone_palette}` ya chapter `arc_role` missing/empty/`REPLACE...` placeholder ho (`--allow-no-anchor` explicit emergency flag only).
    - Auto-injects **exact last 2 spoken lead-in lines** before `start` from `words.json` (`Lead-in context only — DO NOT animate these prior lines`).
    - Parallel-wave fallback: agar previous chapter ka `timeline_*.json` abhi pending ho, to `storyboard_spine.json` se previous `closing_plate`, `hero_style`, aur `bridge_out` pull karta hai.
  - **`templates/storyboard_spine.json`, `scripts/init_project.py`, `references/multi-agent-workflow.md`:** Added `story_anchor` & `arc_role` skeleton placeholders (forces real fill-in before workers spawn).
- **Kyun kiya:**
  - Har fresh isolated worker poori film ke hook/arc/palette/motifs aur pichhle sentences ke saath connected rehta hai (**`~900–1,000` tok/worker vs `~10,500` tok full rules+script** — `>10×` leaner!).
- **Verified & DO NOT:**
  - Verified: `py_compile` clean + Case A (placeholder `story_anchor` + missing `arc_role` → hard-blocked `EXIT 1`) + Case B (filled `story_anchor` + `arc_role` + pending `ch00` timeline → `EXIT 0`, verified `Core Question`, `Callback`, `closing_plate=slate`, aur `Doosra lead-in sentence` injected).
  - **DO NOT** make `story_anchor` / `arc_role` optional on multi-chapter videos or let `REPLACE...` placeholders pass silently.


---

## 28. 3-Layer Fact-Lock & Number Auditor (`facts_registry.js` + `validate_chapter.py` + `pack_worker_brief.py`)
- **Problem kya aa rhi thi:**
  - Medium/smaller LLMs script ke exact numbers (`$245`, `$222`) ko `chapters/chXX.js` mein haath se likhte waqt round (`$250`) ya copy-paste duplicate (`$250` & `$250`) kar dete the, aur `facts_chXX.json` JS mein directly import nahi hota tha.
- **Kya kiya:**
  - **`scripts/build_timeline.py` (`write_facts_registry()`):** Auto-generates read-only **`facts_registry.js`** (`export const FACTS = { id: { value, display, label, status, quote } }`) from `facts_chXX.json` so graph bar heights aur top labels hamesha **ek hi verified source** se aayein.
  - **`scripts/validate_chapter.py` (`audit_facts_and_numbers()`):**
    - **`[FACT_JSON_MISMATCH]`:** Har `facts_chXX.json` row ka `value`/`display` uski apni verbatim `raw_quote` se match karta hai (`derived: true` skips) → medium model JSON ke andar bhi `$245 → $250` round nahi kar sakta!
    - **`[UNKNOWN_FACT]`:** `chapters/chXX.js` mein har `FACTS.<id>` / `FACTS["<id>"]` check karta hai.
    - **`[NUMBER_MISMATCH]`:** Formatted stat strings (`$250`, `₹43.3L`, `245%`, `15,371`, `5.4×`) aur `drawCounter` literal numbers ko strictly **iss chapter ke `facts_chXX.json` + transcript slice** se verify karta hai (closest known values print karke; layout coords, `xTicks`/`yTicks`, aur `// ok-math:` lines skipped!).
    - **`[DUP_FACT]` warning:** Consecutive `drawIsoBar`/`drawCounter` calls par same `FACTS.<id>` reuse detect karta hai.
  - **`scripts/pack_worker_brief.py`:** `brief_chXX.md` mein compact `## Locked Facts` block auto-inject karta hai.
  - **`SKILL.md` Step 6:** Vision QA note added to check **semantic label↔number swaps (`INDIA ↔ CHINA`) & bar height proportionality** against `facts_master.json`.
- **Kyun kiya:**
  - Code exact digits & duplicates deterministic `0`-token gate mein pakadta hai, aur Vision LLM semantic swaps pakadta hai — medium models par bhi factual rounding zero, **0% creative/template lock-in**.
- **Verified & DO NOT:**
  - Verified: `py_compile` clean + Case A (JSON `$245 → $250`, JS `"$250"`, `drawCounter(250)`, dup `FACTS.ch01_a`, `FACTS.nonexistent_stat` → `EXIT 1`, saare exact flags + `closest: 245, 222` printed) + Case B (clean `FACTS` + `// ok-math: 245-222` `"$23 GAP"` → `facts_registry.js` emitted, `brief_ch01.md` Locked Facts injected, `EXIT 0`).
  - **DO NOT** widen `allowed_nums` with unrelated chapters' raw numbers from `facts_master.json` (only add IDs to `known_fact_ids` for callbacks!), and **DO NOT** bypass `[FACT_JSON_MISMATCH]` by overwriting `raw_quote`.


---

## 29. Cloud-Portable Dependency Manifests, `sys.executable`, Preflight `doctor.py` & Machine-Path Cleanup
- **Problem kya aa rhi thi:**
  1. Skill folder ke andar `package.json` / `requirements.txt` / preflight checker missing tha — `vendor/browser.mjs` parent repo ke `node_modules/` se `playwright-core` utha raha tha, to folder akele fresh cloud VM pe `ERR_MODULE_NOT_FOUND` deta.
  2. `scripts/init_project.py` line 124 hardcoded `"python"` call karta tha (Linux cloud images mein aksar sirf `python3` hota hai → `FileNotFoundError`).
  3. `vendor/real-sfx/config.json` aur `library_index.json` git mein hardcoded `c:/Users/pande/...` Windows paths ke saath committed the, aur fresh clone pe `fetch_openverse_sfx.py` bina existing `config.json` ke `build_index.py` run karke fail ho sakta tha.
- **Kya kiya:**
  - **`package.json` (NEW)** & **`requirements.txt` (NEW):** Minimal manifests declaring `playwright-core` (`^1.50.0`) and `numpy`, `Pillow`, `openai-whisper`, `torch` (zero `node_modules/` or `venv/` bundled!).
  - **`scripts/init_project.py`:** Added `import sys` and switched `"python"` → `sys.executable`.
  - **`scripts/fetch_openverse_sfx.py`:** Switched raw `build_index.py` call → `timeline_to_cues.sync_real_sfx_config(force_index=True)` so fresh clones auto-create `config.json` before indexing.
  - **`.gitignore` + `git rm --cached`:** Added `/node_modules/` (leading slash preserves `vendor/real-sfx/vendor/node_modules/uisfx/`!), `/venv/`, `/.venv/`, `vendor/real-sfx/config.json`, `vendor/real-sfx/library_index.json` (local files preserved on disk).
  - **`scripts/doctor.py` (NEW):** Stdlib-only preflight checker (`--fix`, `--check-network`) verifying Python deps, `node`/`ffmpeg`/`ffprobe` features, `playwright-core`, Chrome/Chromium, bundled BGM/SFX/`uisfx`/fonts, `config.json` path sync (via `os.path.normcase`), RAM/disk advisories.
  - **`SKILL.md` / `references/*` / `doc_engine.js` / `templates/*`:** Untouched (`0` extra runtime context tokens, `0` creativity/quality change).
- **Kyun kiya:**
  - Folder ko `~55 MB` lean aur truly cloud-portable banaya bina OS-specific `node_modules`/`venv` bloat ya runtime LLM context badhaye.
- **Verified & DO NOT:**
  - Verified: `py_compile` clean (`init_project.py`, `fetch_openverse_sfx.py`, `doctor.py`), `doctor.py` → `0 fail | 0 warn`, `git check-ignore` confirmed `uisfx` NOT ignored while `/node_modules/` and `vendor/real-sfx/config.json` ARE ignored.
  - **DO NOT** replace `/node_modules/` with bare `node_modules/` in `.gitignore` (would drop tracked `vendor/real-sfx/vendor/node_modules/uisfx/` MP3s!), **DO NOT** commit `vendor/real-sfx/config.json` or `library_index.json` with machine paths, and **DO NOT** revert `sys.executable` back to `"python"`.

## 30. V2 production controller and independent release

- **Problem kya aa rhi thi** — A draft could pass pacing by declaring a photo or padding media_ids. Unreviewed fact rows, a fallback mix, silent QA omissions and stale exports could look finished.
- **Kya kiya** — Added pipeline.py, production_rules.json, studio/, data-bound source receipts, fresh remote rechecks, Canvas image suppression samples, audio critique and stream assertions, per-run audit records, a separate publish.py and regression tests. Legacy standalone renders use the .preview.mp4 suffix. All production paths use fresh run directories.
- **Kyun kiya** — Static manifests, declarations and screenshots alone are insufficient. Multiple independent observations narrow the gap. A trusted reviewer must still check context, rights, the full video and exceptions. External key custody and protected publishing permissions matter.
- **Verified & DO NOT** — Regression tests cover missing inputs, unverified facts, tampered media, hidden images, blocked render shortcuts and withheld or altered signatures. Tested real Commons re-fetch, an Archives page, live six-second 1080p output with a synthetic test tone and a separate short Whisper run. The legacy India–China project was blocked before render. Do not distribute private signing material or generated config/index files. Never present a review candidate as a signed release.


---

## 31. Phase 1 Upgrades — Parallel Chunking, `preview-sound`, Static Commons URLs, Pluggable ASR (`faster-whisper` + `tinyasr`), Consecutive-Repeat Gate & Anchor Docs

- **Problem kya aa rhi thi:**
  1. `pipeline.py` did not pass `--chunk`, so `render_parallel.mjs` defaulted to `chunkSec = 60` (`totalChunks = 1` on 60s videos — `--workers 4` stayed single-threaded at `0.9 fps` / `~28 min`).
  2. Minor SFX edits forced a full `~28 min` video re-render just to test `verify.py` / `critique.py`.
  3. `fetch_licensed_assets.py` requested dynamic `thumb.wikimedia.org` URLs even for `<= 2560px` images; `india_parliament` flipped 52 JPEG header bytes across CDN POPs and failed `sources`.
  4. `transcribe_words.py` used slow `openai-whisper` without VAD, emitted a zero-duration EOF segment (`59.96-59.96`), hallucinated trailing Hinglish, and lacked script context biasing / word-level beat export / pluggable `tinyasr` readiness.
  5. `check_pacing.py` allowed consecutive identical `media_id`s back-to-back (e.g. Mao 1949 & Red Fort 1947 in Shot 11 -> Shot 12).
  6. `references/engine-api.md` did not mark `[TOP-LEFT]` vs `[CENTER]` anchors (causing `drawPhotoPrint` Polaroid shifts).
- **Kya kiya:**
  - `pipeline.py`: dynamic `chunk_sec = max(8, min(20, ceil(dur / workers)))` when `workers > 1`; added draft-only `preview-sound` action (remixes latest `silent.mp4` -> `qa/sound_preview.preview.mp4` without touching `.studio/latest.json` or `audit.json`); passes `--script` + `--emit-beats beats.json` to `transcribe_words.py`.
  - `scripts/fetch_licensed_assets.py`: prefers static `upload.wikimedia.org` original URL when `w <= 2560` (falls back to `thumburl` for larger files).
  - `studio/sources.py`: keeps strict raw SHA-256 on `upload.wikimedia.org`; adds decoded RGB pixel-delta check (`mean < 1.5`, same size) strictly for dynamic `thumb.wikimedia.org` POP re-encoding.
  - `scripts/transcribe_words.py`: pluggable `--engine {auto,faster-whisper,openai-whisper,tinyasr}` (`auto` prefers `faster-whisper` int8 CPU + `vad_filter=True`), `--script` context prompt extraction, `sanitize_segments()` dropping zero-duration/empty EOF segments transparently, ready `ctypes` adapter for `dkaraush/tinyasr` v10+ (`tinyasr_file_set_context` + word timestamps), and `--emit-beats`.
  - `scripts/check_pacing.py`: blocks consecutive identical `media_ids` unless `"continuation": true` is explicitly set.
  - `references/engine-api.md`: added `[TOP-LEFT]`, `[CENTER]`, `[LEFT-CENTER]` anchor labels.
- **Kyun kiya:**
  - ~4× faster lossless PNG rendering on multi-core CPUs, ~15s audio-only iteration, zero CDN byte-flake false failures, cleaner/faster Hinglish transcription with ready `tinyasr` evaluation slot, stricter visual anti-repetition, and zero coordinate confusion.
- **Verified & DO NOT:**
  - Verified: `py_compile` clean on all 5 files, `doctor.py` -> `0 fail | 0 warn`, `unittest discover -s tests` -> `21/22` pass (only `test_protected_publication` failed with `FileNotFoundError` because `openssl` is not installed on Windows `PATH`), 5 focused Phase 1 unit checks passed, `faster-whisper base` (`beam_size=5, vad_filter=True`) ran in `15.6s` with `STT flags=0` (`small` in `93.4s` vs `222s` on `openai-whisper`), and `pipeline.py preview-sound` produced `qa/sound_preview.preview.mp4` (`VERIFY: OK`, `CRITIQUE: PASS`, `latest.json` untouched).
  - Do not allow `preview-sound` to write `.studio/latest.json`, `audit.json`, or `review.json`.
  - Do not apply the `thumb.wikimedia.org` pixel-delta fallback to static `upload.wikimedia.org` URLs (must stay strict SHA-256).
  - Do not use `beam_size=1` or auto-inject Roman script keywords as Whisper `initial_prompt` on `lang=hi` (collapsed `faster-whisper small` to 3 garbled segments; keep `beam_size=5` and `--use-script-prompt` opt-in).


---

## 32. Native Skia Canvas2D Renderer (`scripts/render_native.mjs`) — 20.9× Faster, `< 1/255` Parity vs Chrome

- **Problem kya aa rhi thi:**
  - Headless Chrome PNG screenshot capture (`render_parallel.mjs`) spent ~80–90% of render time inside browser IPC + PNG encode/decode (`1,672.0s` / `27.9 min` for 60s @ 1080p 24fps, `0.9 fps`).
- **Kya kiya:**
  - Added `@napi-rs/canvas` (`package.json` + `package-lock.json`; prebuilt Windows/Linux/macOS Skia binary, 0 compiler needed).
  - Created `scripts/render_native.mjs`: resolves `/skill/*` directly via Node 24 `module.registerHooks`, registers all 4 bundled OFL variable fonts (`Oswald`, `Inter`, `JetBrains Mono`, `Noto Sans Devanagari`) via `GlobalFonts.registerFromPath`, provides an exact `ExplainerStage` shim (`drawText`, `drawParagraph`, `drawChip`, `W`, `H`, `ctx`), pipes raw uncompressed `RGBA` directly into FFmpeg BT.709 `libx264` (`crf=19`, `yuv420p`, `colorprim/transfer/colormatrix=bt709`), supports parallel subprocess chunk workers (`--workers N --chunk S`) with SHA-256 content caching, and enforces the exact same production-render guard as `render_parallel.mjs`.
  - Updated `pipeline.py`: added `--renderer {auto,native,chrome}` (`auto` selects `native` when `@napi-rs/canvas` is installed, else falls back seamlessly to `chrome`).
  - Updated `scripts/doctor.py`: reports `@napi-rs/canvas` availability.
  - Updated `plan.md`: added structured **Change 9** + Phase 1.5 entry.
- **Kyun kiya:**
  - Eliminates Chrome screenshot IPC + PNG roundtrip **without rewriting a single line of `chapters/chXX.js`**, cuts RAM per worker, preserves exact visual fidelity (including HarfBuzz Devanagari conjunct shaping), and keeps Chrome `render_parallel.mjs` intact as seamless fallback.
- **Verified & DO NOT:**
  - Verified on full 60s `projects/india-china-hook` (`1440` frames, `4 × 15s` chunks, `crf=19`, `bt709`):
    - Wall time: **`79.9s` (`18.0 fps` aggregate)** vs **`1,672.0s` (`0.9 fps`)** in Chrome = **`20.9× faster`**, `34.6 MB` vs `34.7 MB`!
    - Quantitative parity across ALL `1440` frames: **`mean = 0.43/255`, `p95 = 0.78/255`, `max = 0.95/255`!**
    - vs Chrome QA evidence (`gate < 14`): `mean = 5.74`, `max = 7.23` (matching Chrome's own `7.16`!).
    - Verified Devanagari shaping (`फ़ैसलों विश्वविद्यालय हिन्दी अर्थव्यवस्था`), shadows, blur, `multiply` highlights, `letterSpacing`, `roundRect`, `bt709` tags, and side-by-side worst-frame visual inspection.
  - **DO NOT** remove `render_parallel.mjs` (stays as Chrome fallback for any DOM/WebGL/CSS3 scene), and **DO NOT** weaken `render_native.mjs`'s `.studio/<run>/silent.mp4` production guard.
  - Full 13-gate `pipeline.py run --workers 4 --renderer native` (`00b30a9ddb23495e92fe43332eb7ac77`) passed all 13/13 gates in **`3m 37s`** (`render`: **`71.9s`**, `23.3×` faster than Chrome's `1,672.0s`!), final with-audio parity vs Chrome `candidate.mp4` (`df9ffe14`): `mean=0.43/255, p95=0.78/255, max=0.95/255`, `-14.0 LUFS / -1.7 dBTP`, `36.42 MB`.
  - Also fixed `studio/sources.py` (`_strip_utm`) so Wikimedia analytics query param differences (`utm_content=thumbnail_unscaled` vs `original`) do not falsely fail `recheck_photo()` on existing manifests while preserving exact scheme/host/path/non-UTM checks.


---

## 33. Phase 2 Upgrades — 80/20 Universal SFX Vault, Hard `uisfx` Ban, Mood Gate, BGM Dropouts, Bass Ducking & Audition WAV

- **Problem kya aa rhi thi:**
  1. `library/sfx/` contained topic-specific `train_1.mp3` (not universal across documentaries) and lacked core universal foley (`stamp_thud`, `folder_drop`, `pencil_scribble`, `wood_knocks`, `mechanism`, `amb_room_tone`, `amb_wind_low`).
  2. `timeline_to_cues.py` and `validate_chapter.py` allowed synthetic `uisfx:*` sounds in documentaries (`uisfx:studio/forward` and `uisfx:rubber/drop` passed `critique.py` at `9.2–10.0`).
  3. `library/catalog.json` had no `family`, `mood[]`, or `avoid_moods[]` metadata to catch emotional clashes (e.g., `coin_1` on famine/tragedy shots).
  4. `bgm_map.json` / `mix_real_audio.py` lacked intentional BGM silence (`dropouts`) and surgical `<150 Hz` bass ducking under impacts (previously forced `220–360 Hz` highpass on `impact_2`).
  5. No single-track human-ear audition WAV existed to inspect the vault quickly on headphones.
- **Kya kiya:**
  - **80/20 Vault Cleanup (`library/sfx/`, `library/catalog.json`, `library/CATALOG.md`):** Deleted topic-specific `train_1.mp3` and removed `train_1` from `library/catalog.json` (0 matches in tracked repo). Kept 17 universal original sounds + added 3 verified CC0 Freesound foley clips from `origin/work-a1cfc3c` (`pencil_scribble`, `wood_knocks`, `mechanism`; excluded topic-specific `chain_lock`/`gate_latch`) + fetched 4 verified CC0 Freesound clips via Openverse (`stamp_thud`, `folder_drop`, `amb_room_tone`, `amb_wind_low`) → **24 universal core sounds**. *(Note: `whoosh_dark` and `boom_soft` missed on first query and Openverse returned `HTTP 401: Unauthorized` on retry — left unadded; no fake fallback.)* Left 20% topic-specific SFX to on-demand per-project fetch.
  - **Mood Metadata (`library/catalog.json`, `scripts/library_db.py`):** Added `family`, `mood[]`, `avoid_moods[]` to all 24 SFX entries; added `--family`/`--mood`/`--avoid-moods` to `library_db.py add` and updated `CATALOG.md` table.
  - **Hard `uisfx:*` Ban & Mood-Clash Check (`scripts/build_timeline.py`, `scripts/timeline_to_cues.py`, `scripts/validate_chapter.py`, `scripts/pack_worker_brief.py`, `references/storyboard-schema.md`):** Propagated `genre` (default `"documentary"`) from `storyboard_spine.json` into `audio_plan.json`; hard-blocked `uisfx:*` unless `"genre": "ui_tutorial"`; added `[MOOD_CLASH]` warning (and `--strict-mood` hard fail) in `validate_chapter.py`.
  - **Emotional Silence & Smart Bass Ducking (`scripts/build_timeline.py`, `scripts/mix_real_audio.py`):** Added `dropouts: [{t0, t1, fade_out, fade_in}]` raised-cosine BGM silence envelope AND constant-RAM linear-phase Hann overlap-add FFT bass ducker (`-7.0 dB` below `150 Hz`, `10ms` attack / `140ms` hold / `380ms` release) under impact/stamp/thud/folder_drop cues — active in both `--bgm-only` (picked up automatically by `real-sfx`) and standalone mix.
  - **Human Audition Tool (`scripts/audition_sfx.py`, `.gitignore`):** Built comfort-normalized numbered audition WAV + timestamped legend generator (`qa/sfx_audition.wav` + `qa/sfx_audition.txt`; added `/qa/` to `.gitignore`).
- **Kyun kiya:**
  - Keeps the permanent vault lean (~80% universal documentary needs) while leaving ~20% topic-specific sounds per project, prevents cheesy UI synths and emotional clashes, gives Nitish/Dhruv-style silence before shock beats, and keeps impact bass warm without muddying BGM.
- **Verified & DO NOT:**
  - Verified: `py_compile` clean (7 scripts), `doctor.py --fix` -> `0 fail | 0 warn`, `unittest discover -s tests` -> `21/22` pass (only pre-existing `test_protected_publication` missing `openssl`), `git grep -n "train_1"` -> 0 hits in tracked repo, and 5 focused Phase 2 tests PASS (`uisfx` blocked/allowed, `[UISFX_BANNED]` + `[MOOD_CLASH]` warn/`--strict-mood`, BGM dropout `pre=0.0737 | gap=0.000000 | post=0.0502`, bass ducking `recon_err=2.98e-08 | 80Hz=-7.00dB | 1kHz=0.00dB`, audition WAV `44.87s` `24/24` clips).
  - Direct audio listen caught 3 honest audition notes to review on headphones: `#24 amb_wind_low` has prominent cicadas/crickets (not pure wind), `#20 mechanism` sounds like a sharp metallic slam/latch, and `#02 impact_2` preview slices `0..1.4s` before peak at `2.17s`.
  - **DO NOT** re-enable `uisfx:*` in `genre="documentary"`, **DO NOT** bulk-stuff topic-specific sounds (like trains/chains) into `library/sfx/`, and **DO NOT** commit `vendor/real-sfx/{config.json,library_index.json}` or `/qa/`.


---

## 34. Phase 3 Upgrades — `jev_gate.py` (TypeSafe AI Jev 1.14), `media_hub.py`, `fetch_data.py`, `capture_pdf_proof.py`, Portal Presets & Institutional PD Uncredited Rule

- **Problem kya aa rhi thi:**
  1. Single-chat runs suffered context bloat when Main AI had to inspect dozens of noisy photo/news/PDF candidates directly (funeral/collage/map slips in India–China baseline).
  2. Only Wikimedia Commons was searchable (no unified multi-source router, no SQLite cache, no local semantic reranker).
  3. No zero-key structured data API connector existed (`World Bank` / `OWID` / `IMF`) for multi-decade `1960–2027` trend charts.
  4. Iconic Public Domain historical photos (`Unknown author`) were rejected by global `plain()`.
  5. No public PDF proof-page renderer or official portal presets (`PIB`, `PRS`, `RBI`, `OWID`, `World Bank`, `Wayback`) existed.
- **Kya kiya:**
  - **`.env` (gitignored!) + `scripts/jev_gate.py` (NEW):** Direct TypeSafe AI `jev-1.14.0` external gatekeeper implementing verified live wire format (`POST https://api.typesafe.ai/v1/systemone`, `Authorization: Bearer`, `TypeSafe-Danger-Zone-Images: true`, EXIF-oriented `280..1568 px` preprocessing + unpadded pixel `box` coords). Supports **4+1 `choice` routing** (always appending `none_or_bad` escape hatch!), parallel `noul`/`score`/`box`, proof stance triage (`SUPPORTED`/`CONTRADICTED`/`PARTIAL`/`UNRELATED`), auto mood tagging for Phase 2 `[MOOD_CLASH]`, SFX text pre-filtering, QA-frame pre-triage, SQLite cache (`library/jev_cache.db`), strict 3-band thresholds (`>=0.70 AUTO_PASS`, `<=0.30 AUTO_REJECT`, middle `GREY_ZONE`), and seamless zero-key fallback. *(Note: OpenRouter live `/api/v1/models` currently exposes `typesafe/jev-router`, not `typesafe/jev-1.14`, so direct TypeSafe API is primary.)*
  - **`scripts/media_hub.py` (NEW):** Unified zero-key multi-source search (`commons`, `loc`, `archive`, `openverse`, `gdelt` + `trafilatura`) with 3-layer junk filter (underscore-normalized metadata hard-ban for funeral/collage/map/logo/watermark, strict license + institutional PD gate, offline cached `all-MiniLM-L6-v2` semantic rerank + optional Jev 1.14 screening), SQLite cache (`library/media_cache.db`, 30d photo / 7d news TTL), and compact top-N JSON + optional `preview_strip.jpg`.
  - **`scripts/fetch_data.py` (NEW):** Pure stdlib connectors for `worldbank` (`CC BY 4.0`), `owid` (`CC BY 4.0`), and `imf` (DataMapper JSON, filtered client-side by `--countries`), writing `assets/data_<id>.json`, `data_<id>.receipt.json` (`method: "data_api"`), and optional `data_registry.js`.
  - **`scripts/capture_pdf_proof.py` (NEW):** Uses `pymupdf` (`fitz` fallback) to render crisp 2400px PNGs from public HTTPS PDFs (`<= 25 MB` cap), auto-picks strongest page via keyword overlap + optional Jev proof triage, writes exact query `targets.json` + `receipt.json` (`method: "pdf_proof"`).
  - **`scripts/capture_screenshots.mjs`:** Added auto-detected clutter-stripping `preset` support for `wikipedia`, `pib`, `prs`, `rbi`, `owid`, `worldbank`, and `wayback`.
  - **`studio/editorial.py`, `studio/sources.py`, `scripts/fetch_licensed_assets.py`:** Scoped institutional PD uncredited exception (`is_institutional_pd()` + `_valid_artist()`) ONLY for verified `Public domain`/`PD*`/`CC0` photos on trusted institutional archive hosts (`commons.wikimedia.org`, `loc.gov`, `archives.gov`, `si.edu`, `archive.org`); `CC BY`/`CC BY-SA` and non-institutional hosts remain 100% strict! Enabled `pdf_proof` receipts in `research_gate()` / `sources.py` `live()` and `loc`/`archive_pd` photo receipts.
  - **`scripts/doctor.py` & `references/storyboard-schema.md`:** Added informational Phase 3 & `.env` key readiness readout (never prints secrets!) and portal/PDF docs.
- **Kyun kiya:**
  - Keeps Main AI context lean and focused on storytelling/direction while offloading repetitive photo/proof/mood/QA decisions to fast, cheap calibrated `Jev 1.14` (with zero-key fallback), grounds charts in official APIs, unlocks priceless uncredited archival PD photos without loosening CC-BY safety, and enables real government PDF/portal proof shots.
- **Verified & DO NOT:**
  - Verified: `py_compile` (8 files) + `node --check` clean, `git check-ignore -v .env` confirmed `.env` gitignored, `doctor.py` -> `0 fail | 0 warn`, `jev_gate.py` unit checks PASS (prep/pad/unpad, no-key fallback, 4+1 `AUTO_REJECT`/`AUTO_PASS` + `box`), `media_hub.py` underscore junk filter PASS (fixed `\b` bug on `_`), institutional PD rule PASS (fixed `uncredited` bypass on `CC BY` caught by unit test!), `capture_pdf_proof.py` PASS (`page=2, 1836x2376, bbox_lines=1`), live World Bank (`IND=10, CHN=10, CC BY 4.0`), live OWID (`IND=10, CHN=10, CC BY 4.0`), live IMF (`IND=12, CHN=12` after client-side filter fix), live `media_hub.py` (`fetched=10, top=4, cache_hit_2=True`, offline `MiniLM` scores `0.856/0.853/0.852`; note `loc.gov` returned `HTTP 403` and was skipped gracefully).
  - **DO NOT** commit `.env`, `library/*_cache.db`, or `vendor/real-sfx/{config.json,library_index.json}`. **DO NOT** use Jev for license allowlists or exact numeric verification. **DO NOT** loosen `_valid_artist()` for `CC BY`/`CC BY-SA` or non-institutional hosts.
  - **Live `jev-1.14.0` Verification (after key added to `.env`):** Fixed image asset `"format": "image/jpeg"` -> `"jpeg"` (required by live `api.typesafe.ai/v1/systemone`) and tuned `AUTO_REJECT` quality floor from `1.2` -> `0.7` so valid vintage B&W archival photos (`india_parliament.jpg`, `choice=india_parliament_hall @ 0.86`, `quality=1.12`) route to `GREY_ZONE` instead of being falsely rejected. Expanded `triage_qa_frame` `issue_type` to 9 crisp non-overlapping labels (`clean_ok`, `text_overlap_or_cut`, `bad_crop_or_face_cut`, `blank_or_low_quality`, `wrong_visual_or_off_topic`, `low_contrast_or_unreadable`, `broken_highlight_or_alignment`, `subtitle_collision_or_broken_text`, `cluttered_or_watermark`). Live accuracy: Hinglish mood (`famine=0.97`, `economy=0.81`, `bureaucracy=1.00`), proof stance (`SUPPORTED 2.88/4`, `CONTRADICTED 0.96`, `UNRELATED 1.00 AUTO_REJECT`), SFX filter (`rubber stamp=0.89 PASS`, `8-bit laser=0.03 REJECT`), image screening (`reform_deng.jpg -> exact_subject 0.90, fits 0.89, box conf 0.78 AUTO_PASS`; wrong smartphone query -> `none_or_bad 1.00, fits 0.02 AUTO_REJECT`), 4+1 router (`deng_1978_reform 0.96`, `india_parliament_hall 0.86`), SQLite cache hit (`196ms`, `$0`). Real token usage at `1568px`: `10k–23.7k` input tokens/photo (~`$0.0004–$0.0010` per image).


---

## 35. Phase 4 Upgrades — Real B-Roll Video Layer (Pixabay 4K/1080p, Archive PD, NASA, Commons), Jev 3-Frame Screening, Vintage Matte Frame, Hybrid Compositor & Motion-Delta Gate

- **Problem kya aa rhi thi:**
  1. Pipeline supported only still images (`photo`, `screenshot`, `ai`, `original`) — zero real moving B-roll footage or vintage archival newsreels.
  2. Modern topics (cities, offices, factories, finance) lacked stock photo/video APIs (`media_hub.py` had Wikimedia/Archive/Openverse only).
  3. Upscaling vintage 480p–720p newsreels to 1080p looks blurry, and live `<video>` seeking inside headless Chrome causes flicker/non-determinism.
  4. Without a motion-delta gate, a static photo encoded as MP4 could pass as "video".
- **Kya kiya:**
  - **`scripts/fetch_licensed_video.py` (NEW):** Smart shot-mode video router (`modern`: Pixabay Video `film` -> Pexels slot -> Commons Video; `archival`: Internet Archive trusted PD collections `prelinger`/`universal_newsreels`/`fedflix`/`nasa` -> Commons Video; `science`: NASA PD Video -> Pixabay -> Commons Video). Trims ONLY `3–8s` (`24fps` CFR, `-an`, capped to `min(1920, iw)` for disk safety, BT.709 `yuv420p`), caches ≥24h in `library/media_cache.db` (Pixabay policy), enforces **motion-delta `>= 1.2/255`**, runs **Jev 1.14 3-frame screening (`15%/50%/85%` @ `max_side=768`)** dropping the entire clip if any frame hits `AUTO_REJECT`, saves `_strip.jpg` + `.receipt.json` (`framing: "full_bleed" | "vintage_frame"`), and supports `--extract-frames` for Polaroid/split-screen clips.
  - **`scripts/jev_gate.py`:** Added `max_side` param (`768px` cuts token usage ~3× vs `1568px`!) and `screen_video_frames()`.
  - **`scripts/media_hub.py`:** Added active **`adapter_pixabay_photo`** (`image_type=photo`, `safesearch=true`) + plug-and-play `adapter_pexels_photo` and `adapter_unsplash_photo` slots + `--mode {auto,historical,modern}`.
  - **`scripts/compose_hybrid.py` (NEW):** Premiere-style FFmpeg compositor rendering `full_bleed` (`w >= 1280`: aspect-safe `1920×1080` + editorial grade + fine grain + crisp transparent PNG overlay ON TOP) and `vintage_frame` (`w < 1280`: dark blurred `1920×1080` backdrop + unstretched cream/charcoal matte frame + archive stamp badge — zero blurry stretch!).
  - **`scripts/doc_engine.js`:** Added deterministic `drawVideoCover(ctx, frames, t, shotStart, x, y, w, h, opts)` export for pre-extracted frame sequences.
  - **`studio/editorial.py` & `studio/sources.py`:** Added `kind == "video"` support (`ffprobe` decode check, strict host-locked `Pixabay Content License`/`Pexels License`/`Unsplash License`, **anti-fake `motion_delta >= 1.2` enforcement**, `coverage()` counts verified video in real screen time).
  - **`scripts/doctor.py`:** Shows `PIXABAY_API_KEY` / `PEXELS_API_KEY` / `UNSPLASH_ACCESS_KEY` status safely (never prints secrets!).
- **Kyun kiya:**
  - Upgrades documentaries from static slideshow to true moving cinema without headless Chrome `<video>` flicker, protects vintage 480p newsreels from blurry upscaling, enforces Pixabay API caching/download/credit rules, cuts Jev video screening cost ~3× via `768px` keyframes, and blocks fake static MP4s.
- **Verified & DO NOT:**
  - Verified: `py_compile` (7 files) + `node --check doc_engine.js`, `doctor.py` -> `0 fail | 0 warn`, `unittest discover -s tests` -> `21/22` pass (only pre-existing `test_protected_publication` missing `openssl`).
  - Live verified: Pixabay 4K clip (`3840x2160`, `4.0s`, `motion_delta=1.894`, `full_bleed`, **3× Jev `1.14` frames @ `4,288` tok each -> `fits 0.90/0.85/0.92` `AUTO_PASS`**, `city_night_strip.jpg` visually clean), NASA PD video (`4` results), Internet Archive PD newsreels (`4` results incl. `Crime of Korea, The` after fixing Lucene `/` wildcard bug in `licenseurl`), Pixabay Photo + offline `MiniLM` + live Jev (`12` fetched, `1` junk dropped, `2 AUTO_PASS` + `1 GREY_ZONE`).
  - V2 gates verified: real Pixabay video PASS, spoofed `pixabay.com` host BLOCKED, static MP4 (`motion_delta=0.0`) BLOCKED.
  - `compose_hybrid.py` rendered & visually inspected both `proof_full_bleed.jpg` and `proof_vintage_frame.jpg` (`1920x1080` BT.709).
  - **DO NOT** allow `Pixabay`/`Pexels`/`Unsplash` license strings without matching `source_page` hostnames, **DO NOT** upscale `<1280px` archival reels full-bleed, and **DO NOT** hotlink Pixabay URLs permanently.


---

## 36. Phase 5 Upgrades — Director → Blind `Jev` Critic → Disputed-Only Loop, Cinema Motion Polish, Auto `subjectBox` Framing & Full `SKILL.md` Wiring

- **Problem kya aa rhi thi:**
  1. Main AI chose shot types (`moving_video` / `archival_photo` / `proof_screenshot` / `data_chart` / `animated_map`) with no independent critic — risking lazy mismatches (e.g. stock traffic video on a GDP stat).
  2. `doc_engine.js` lacked deterministic entry shutter blur, whip-pan/zoom-through transitions, continuous multi-stop map flight, declassified desk-folder proof card, and automatic `subjectBox` portrait framing from `jev_gate.py`.
  3. `SKILL.md`, `references/engine-api.md`, and `scripts/pack_worker_brief.py` still pointed to the legacy single-source Commons flow instead of the complete Phase 1–4 toolkit.
- **Kya kiya:**
  - **`references/visual-decision-rules.md` (NEW):** Compact 5-bucket Director rulebook (`moving_video`, `archival_photo`, `proof_screenshot`, `data_chart`, `animated_map`), anti-laziness mix guard, fallback ladder, and `shot_plan.json` schema.
  - **`scripts/jev_gate.py` (`audit-plan`):** Blind independent critic — **strips Main AI's `chosen_type`/`source_hint`/`mood`** before calling `Jev 1.14` (zero anchoring bias!), asks `best_visual` (5 options), `best_source` (8 options), and `mood` (12 options) in one parallel call, compares in Python: **`AUTO_LOCKED`** (`AI == Jev` and `conf >= 0.70`) vs **`DISPUTED`** (returns ONLY disputed shots to Main AI!).
  - **`scripts/doc_engine.js`:** Added `subjectBox` auto face-safe crop inside `drawCover` & `drawPhotoPrint` (`headBias = -0.04`), **`withMotionBlur`** (5-tap shutter blur ONLY inside `[start, end]`; zero cost when settled!), **`drawWhipTransition`**, **`drawZoomThrough`**, **`drawContinuousMapShot`** (`scale` in pixels/degree, default `22`, `DataMeet India` always ON TOP), and **`drawDeclassifiedDoc`** (aged folder backing, masking tape, soft-yellow multiply sweep, peeling `redactionBars[]`, stamp).
  - **`SKILL.md`, `references/engine-api.md`, `scripts/pack_worker_brief.py`:** Wired the entire Phase 1–5 toolkit end-to-end (`audit-plan`, `media_hub.py`, `fetch_licensed_video.py`, `fetch_data.py`, `capture_pdf_proof.py`, `compose_hybrid.py`, `--renderer auto`, Phase 5 engine helpers, `shot.mood`).
- **Kyun kiya:**
  - Combines Main AI whole-story context with fast unbiased Jev discipline (`< $0.005` per 10-min plan!), delivers After-Effects-grade motion blur/transitions/desk-card polish with zero heavy render overhead, keeps leaders' heads safe in crops, and unifies all 5 phases into one cohesive production workflow.
- **Verified & DO NOT:**
  - Verified: `py_compile` + `node --check doc_engine.js` clean, `doctor.py` -> `0 fail` (`1` honest advisory warning: `Free disk 2.3 GB < 5 GB`), `unittest discover -s tests` -> `21/22` pass (only pre-existing `test_protected_publication` missing `openssl`).
  - **Live `jev-1.14.0` `audit-plan` (5-shot India–China plan with 2 deliberately bad AI picks):** **`3 AUTO_LOCKED`** (`1979 Deng`, `Delhi→Shenzhen map`, `Shenzhen night traffic`) + **`2 DISPUTED`** caught cleanly (`s01` `$21.55T vs $4.06T`: `moving_video` -> **`data_chart` @ `1.00`, `api_data_chart`, `economy`**; `s02` `80 approvals`: `archival_photo` -> **`proof_screenshot` @ `0.95`, `bureaucracy`**!).
  - **Visual proof `phase5_proof.jpg` (native `@napi-rs/canvas`):** Visually verified all 4 panels (`subjectBox` + 5-tap `withMotionBlur` stamp slam, `drawWhipTransition` mid-pan smear, `drawContinuousMapShot` India→China flight with official India ON TOP after fixing degree-scale default `1100 -> 22`, and `drawDeclassifiedDoc` folder + tape + yellow highlight + peeling redaction bar!).
  - **DO NOT** reveal Main AI's `chosen_type` inside `audit_shot_plan`'s Jev state (breaks blind independence!), and **DO NOT** pass pixel-degree `scale` > 100 to `makeGeoProj` / `drawContinuousMapShot`.


---

## 37. P0 Hardening Sprint — End-to-End Moving `.mp4` Video Pipeline, Silent-Bug Guards, `whoosh_2` Mono Fix & Commons/Proof Fixes

- **Problem kya aa rhi thi:**
  1. Moving B-roll `.mp4` clips (`kind: "video"`) passed `editorial.py`, but could **not** enter `candidate.mp4` through `pipeline.py run`: `build_timeline.py` put `.mp4` inside `ASSET_FILES` (breaking Chrome `loadImages()`), `doc_engine.js` `drawVideoCover()` only accepted an array of frames, `qa_project.mjs`/`screen_probe.mjs` only tracked `HTMLImageElement`, `studio/quality.py` omitted `"video"` from `sampled_real`, and `render_native.mjs` only called Skia `loadImage()` (ignoring `.mp4` in both rendering and `computeProjectHash()`).
  2. `drawDeclassifiedDoc()` omitted `globalThis.__studioTrace?.("proof", img)` inside the active highlight loop, causing honest proof shots to fail `visual`.
  3. `fetch_licensed_assets.py` only matched single `"Unknown author"`, blocking valid Commons PD photos with Wikimedia's doubled `"Unknown author Unknown author"` template.
  4. `build_timeline.py` silently ignored unknown SFX keys (such as `"at"` instead of `"t"`), landing cues on `shot.t` with zero error.
  5. `timeline_to_cues.py` swallowed `verify.py` diagnostic rows (and treated integer `data["bad"]` as a list).
  6. `library/sfx/whoosh_2.mp3` had decorrelated/opposite-phase stereo spikes (`corr=0.0089`), flagged by `verify.py` as silent in mono sum; `impact_1/2/3.mp3` carried 79–87% sub-bass (`<140 Hz`) with no catalog warning.
- **Kya kiya:**
  - **`scripts/build_timeline.py`:** Separated `.mp4`/`kind == "video"` entries into `export const VIDEO_ASSETS = {...}` in `assets_registry.js`; added `ALLOWED_SFX_KEYS` hard check throwing clear error on unknown keys (explicit hint for `"at"` -> `"t"`).
  - **`scripts/doc_engine.js`:** Upgraded `drawVideoCover()` to accept a video ID string (`globalThis.__STUDIO_VIDEO_FRAMES__[id]`), single frame image/canvas, or frame array (backwards compatible); placed honest `globalThis.__studioTrace?.("proof", img)` inside `drawDeclassifiedDoc()` highlight loop.
  - **`scripts/qa_project.mjs` & `scripts/screen_probe.mjs`:** Extracted exact frame-accurate JPEG data URLs via `ffmpeg` for active `VIDEO_ASSETS` at each QA sample `probeTime`, loaded them into `window.__STUDIO_VIDEO_FRAMES__`, and merged `videoUrls` into `screen_probe.mjs`'s `lookup` map so anti-cheat pixel suppression (`>= 6%`) works identically on moving video!
  - **`scripts/render_native.mjs`:** Added `.mp4` to `computeProjectHash()`, implemented zero-disk streaming FFmpeg rawvideo RGBA pipe (`syncVideoFramesForTime`) into a single reusable offscreen Skia canvas per active video shot (frame-accurate cross-chunk `-ss` seek + `-stream_loop -1` + guaranteed cleanup).
  - **`studio/quality.py` & `studio/editorial.py`:** Counted `"video"` in `sampled_real` (`("photo", "screenshot", "video")`), required video pixel evidence on `kind == "video"` shots, and required verified video provenance in `coverage()`.
  - **`scripts/fetch_licensed_assets.py`:** Fixed doubled `"Unknown author Unknown author"` regex strictly when `is_pd` is `True`.
  - **`scripts/timeline_to_cues.py`:** Printed exact `[VERIFY FAIL]` rows, `[MONO FAIL]` entries, and stderr; fixed integer `data["bad"]` handling.
  - **`library/sfx/whoosh_2.mp3` & `library/catalog.json`:** Converted `whoosh_2.mp3` to mono-safe L-channel (`corr=1.0000`, zero phone-speaker cancellation) and added `notes` documenting `<140 Hz` sub-bass ratio (`79–87%`) on `impact_1/2/3.mp3` plus `whoosh_2` mono fix.
- **Kyun kiya:**
  - Closes every P0 bypass so real 1080p moving B-roll `.mp4` footage runs natively inside `pipeline.py run` (`--renderer native` + Chrome QA probe) with zero temp disk bloat, zero gate weakening, and loud failures instead of silent drift.
- **Verified & DO NOT:**
  - Verified: `whoosh_2.mp3` `corr=1.0000`; `build_timeline._compile_sfx_hit({"id":"marker_1","at":3.5})` hard-failed cleanly; `unittest discover -s tests` -> `21/22` pass (only pre-existing `test_protected_publication` missing `openssl`).
  - **Full End-to-End 13-Gate Live Proof (`projects/india-china-v3`, run `dc31ee9f95ef4df28c15566535186afd`):** Real Pixabay 1080p drone video (`china_port_broll.mp4`, `11.6–15.6s`) passed **13/13 gates (`READY_FOR_REVIEW`)** via `pipeline.py run --workers 4 --renderer native` (`4m 35s`, `45` sampled frames, `warnings=0`, `sampled_real=78.4%`, `1440` decoded frames, `-14.1 LUFS / -2.1 dBTP`, `bellergy (via Pixabay)` credited in `CREDITS.txt`).
  - **Verified real motion & chunk boundary inside encoded `candidate.mp4`:** `12.0s -> 13.6s` `mean_abs_diff=18.42`, `13.6s -> 14.8s` `12.85`, cross-chunk `14.8s -> 15.1s` (across `15.0s` worker seam) `9.13` (vs jump-to-start `12.0s -> 15.1s = 19.34`); visually inspected `broll_motion_sheet.jpg`, `qa_sheet_1.jpg`, and `verify.jpg`.
  - **DO NOT** put `.mp4` files inside `ASSET_FILES` (breaks Chrome `loadImages()`; keep them in `VIDEO_ASSETS`), **DO NOT** dump extracted raw frame folders to disk inside `render_native.mjs`, and **DO NOT** ignore unknown keys in `_compile_sfx_hit()`.


---

## 38. P1 Hardening Sprint — Jev 768px Screening + `english_gloss`, HTTP `429` Backoff, Drift-Safe Capture Checks, `--reuse-render`, Whisper `small` Auto-Retry & Shorthand Unit Regex

- **Problem kya aa rhi thi:**
  1. `jev_gate.py` sent still photos at `MAX_SIDE=1568` (`10k–23k tok/img`) even when `box` coords weren't requested, and `audit-plan` had no `english_gloss` slot for Hinglish lines (driving ~75% false `DISPUTED` splits).
  2. `media_hub.py` and `capture_screenshots.mjs` had zero/minimal retry & per-host rate spacing on `HTTP 429`/`5xx`.
  3. `studio/sources.py` `compare_capture()` broke on minor live Wikipedia banner/typo shifts (`mean >= 6`) even when every linked fact quote stayed verbatim on the live page.
  4. `pipeline.py run` had no hash-locked way to reuse `silent.mp4` during audio-only iterations.
  5. `transcribe_words.py` defaulted to `base` and only reported `GARBLED_SCRIPT` flags without retrying garbled chunks with `small`.
  6. `validate_chapter.py` missed shorthand suffixes (`$18.73T`, `3.76T`, `3.91B`, `5.0x`).
  7. `check_pacing.py` only warned on repeated `layout`, not repeated `kind` streaks or single-bucket dominance.
- **Kya kiya:**
  - **`scripts/jev_gate.py` + `references/visual-decision-rules.md`:** Lowered default photo screening resolution to `768px` (`1568px` retained ONLY when `locate_subject` box coords are requested; `ms` included in cache key); added optional blind-safe `english_gloss` field in `audit_shot_plan()`.
  - **`scripts/media_hub.py` + `scripts/capture_screenshots.mjs`:** Added per-host minimum spacing (`0.4s` / `450ms`) and exponential backoff retries (`3` attempts, honoring `Retry-After`) on `HTTP 429/502/503/504`.
  - **`studio/sources.py`:** Verified linked verbatim quotes BEFORE `compare_capture()`; allows `6.0 <= mean_delta < 18.0` banner/layout drift ONLY when all linked quotes match verbatim (recorded transparently in `metrics["capture_drift_warnings"]`); keeps `mean_delta >= 18.0` and missing quotes hard-blocked.
  - **`pipeline.py`:** Added `--reuse-render` with SHA-256 `visual_inputs_sha256` hash (`chapters/*.js`, `index.html`, `captions.js`, registries, visual `assets/*`, `doc_engine.js`, renderers, bundled fonts) saved in `.studio/last_render.json`; skips render cleanly only on exact hash + `silent.mp4` SHA-256 match, rejecting loudly on any visual change.
  - **`scripts/transcribe_words.py`:** Added automatic `model='small'` retry on `GARBLED_SCRIPT` segments when running `tiny`/`base` Whisper (`--no-auto-upgrade` opt-out); replaces only when upgraded text passes with zero `GARBLED_SCRIPT` flags and logs `auto_upgraded_segments`.
  - **`scripts/validate_chapter.py`:** Updated `_RAW_NUM_RE` and `_FORMATTED_STAT_RE` to parse `$18.73T`, `3.76T`, `3.91B`, `5.0x`, `₹43.3L`, `12.5Cr` cleanly without forcing spaces.
  - **`scripts/check_pacing.py`:** Added non-blocking `WARN:` advisories for `3+ consecutive identical kind` and `> 75%` single-bucket dominance (`len(shots) >= 6`).
- **Kyun kiya:**
  - Slashes Jev screening token cost ~3–4× on long films, cuts Hinglish false disputes, prevents flaky `429`/Wikipedia-banner build breaks without loosening anti-swap safety, makes audio tweaks instant without risking stale renders, auto-repairs garbled Hindi/Hinglish Whisper chunks, removes regex friction, and flags monotonous shot-type mixes without blocking history documentaries.
- **Verified & DO NOT:**
  - Verified: `py_compile` (7 files) + `node --check capture_screenshots.mjs`; all 6 focused P1 checks PASS (`validate_chapter` shorthand units, `check_pacing` advisories, `compare_capture` drift separation, `media_hub` `429` retry, `jev_gate` `max_side=[768, 1568]` + blind `english_gloss`, `pipeline._visual_hash` deterministic); `unittest discover -s tests` -> `21/22` pass (only pre-existing `test_protected_publication` missing `openssl`).
  - **Honest note:** Live `transcribe_words.py` `small` auto-upgrade was syntax-verified (not triggered on a synthetic garbled audio clip in this pass), and `adapter_pexels_photo`/`adapter_unsplash_photo` keep their separate auth `urlopen` calls untouched until keyed testing.
  - **DO NOT** allow `mean_delta >= 18.0` or unverified quotes in `compare_capture()`, **DO NOT** weaken `_visual_hash()` by dropping `chapters/*.js` or `captions.js`, and **DO NOT** include `chosen_type` inside `audit_shot_plan()`'s Jev state.


---

## 39. P2 Hardening Sprint — Golden E2E Smoke Test, Devanagari Variable-Weight Parity (`0.92/255`), `screen_probe` Clear Bug Fix & Preflight Advisories

- **Problem kya aa rhi thi:**
  1. No single fast command exercised `photo + video (.mp4) + drawDeclassifiedDoc + map + chart + Devanagari + SFX guards + --reuse-render` together, allowing phase drift to slip through unnoticed.
  2. Devanagari conjunct shaping (`प्रक्रिया`, `आर्थिक`, `विश्वविद्यालय`, `फ़ैसलों`) had not been parity-tested head-to-head between Node `@napi-rs/canvas` (Skia+HarfBuzz) and Headless Chrome (Blink+HarfBuzz).
  3. **`screen_probe.mjs` real hidden bug (caught by golden smoke test!):** `mini` canvas was never cleared via `ctx.clearRect(0, 0, 160, 90)` before redrawing `canvas`; because `vendor/stage.js` calls `clearRect` (transparent) and `templates/index.html` did not fill opaque `#0D0F14`, hiding an opaque full-bleed photo/video without `drawPlate()` left stale pixels on `mini` and reported `0%` visible evidence!
  4. `pipeline.py run` gave no free-disk advisory (`< 1.5 GB`) and no transparent note showing `shot_plan_audit.json` is advisory-only (unresolved `DISPUTED` shots without `override_reason`).
- **Kya kiya:**
  - **`scripts/smoke_test_e2e.py` (NEW):** Reusable ~25s offline golden smoke test verifying 8 invariants end-to-end (unknown SFX key `"at"` blocked, `uisfx:*` blocked, `$18.73T / 3.91B / 5.0x` parsing, `whoosh_2.mp3` mono correlation `>= 0.95`, `VIDEO_ASSETS` split, `qa_project`/`screen_probe` pixel-suppression evidence on photo + `.mp4` video + `proof:smoke_doc` + map + chart, `render_native.mjs` BT.709 1080p + live video motion, and `pipeline._visual_hash` 1-byte invalidation), with auto temp cleanup.
  - **`scripts/screen_probe.mjs` & `templates/index.html`:** Added `ctx.clearRect(0, 0, 160, 90);` inside `sample()` and opaque `ctx.fillStyle = "#0D0F14"; ctx.fillRect(0, 0, W, H);` in `templates/index.html` (exact parity with `render_native.mjs`).
  - **`pipeline.py` (`_preflight_advisories`):** Warns cleanly on `< 1.50 GB` free disk and reports unresolved `DISPUTED` shots lacking `override_reason` in `shot_plan_audit.json` (or notes explicitly when `shot_plan_audit.json` is absent).
- **Kyun kiya:**
  - Prevents future phase drift with one fast 25-second test, confirms zero Devanagari shaping drop on native Skia, fixes a real `screen_probe.mjs` false-zero bug on full-bleed shots, and keeps disk/governance state transparent before rendering.
- **Verified & DO NOT:**
  - Verified **Devanagari variable-weight `700` parity (`Skia` vs `Chrome`, `{ weight: "100 900" }`):** **`mean_abs_diff = 0.92/255`** across `प्रक्रिया · आर्थिक · विश्वविद्यालय · फ़ैसलों की असली क़ीमत किसने चुकाई?` (matras, reph, nukta, conjuncts crisp & identical; visually inspected `devanagari_compare.png`).
  - Verified **`python scripts/smoke_test_e2e.py`:** **`8/8 PASS` in `25s`** (`whoosh_2 corr=1.0000`, `hard=0`, `render_native` BT.709 `mean_abs_diff=6.32`, 1-byte `captions.js` hash invalidated).
  - Verified `python -m unittest discover -s tests` after edits (`21/22` pass — only pre-existing `test_protected_publication` missing `openssl`).
  - **DO NOT** remove `ctx.clearRect(0, 0, 160, 90)` from `screen_probe.mjs`'s `sample()`, and **DO NOT** pass `FontFace` without `{ weight: "100 900" }` when comparing variable fonts in Chrome vs Skia.


---

## 40. Safe Explicit Post-Approval Project Cleanup (`pipeline.py finalize`)

- **Problem kya aa rhi thi:**
  - Completed projects left `~150–700+ MB` of `.studio/` runs, `chunks/`, `recapture/`, WAV stems, preview `qa/` outputs, and duplicate strips after delivery when the user only needs the final video + credits (+ audit).
- **Kya kiya:**
  - **`pipeline.py` (`finalize` action + `finalize_project()`):** Never runs automatically during `pipeline.py run` — invoked ONLY after the user approves the rendered video. Supports `--dry-run`, safe default (`keep-sources`: preserves small editable source files while deleting `.studio/`, `qa/`, WAV stems, `audio_critique.md`, `_audio_mix.log`, `real_sfx_cues.json`, `*.targets.json`, `*_strip.jpg`, `assets_preview.jpg`, `downloads.json`), and `--video-only` (keeps strictly `final/{candidate.mp4,CREDITS.txt,CREDITS.md,audit.json,verify.jpg}`).
  - **Safety locks:** Rejects symlinks and non-`READY_FOR_REVIEW`/`APPROVED` statuses; copies & SHA-256 verifies `candidate.mp4`, `CREDITS.txt`, `CREDITS.md`, and `audit.json` against `audit.json["artifacts"]` BEFORE removing a single byte; checks every removal path stays strictly inside `--project`.
  - **`SKILL.md`:** Added explicit 1-line post-approval `finalize` step.
- **Kyun kiya:**
  - Reclaims `150–700+ MB` per finished video with zero risk of deleting a blocked project, unverified export, or `CREDITS.txt`.
- **Verified & DO NOT:**
  - Verified on temp project: `BLOCKED` refused, tampered SHA-256 refused, `--dry-run` deleted `0` bytes, default `keep-sources` kept `chapters/` + `assets/` + verified `final/` while removing `.studio/` + stems + `qa/`, and `--video-only` left strictly `final/{candidate.mp4,CREDITS.txt,CREDITS.md,audit.json,verify.jpg}`.
  - **DO NOT** auto-invoke `finalize` inside `pipeline.py run`, and **DO NOT** remove the SHA-256 copy check before deletion.


---

## 41. Soft B-Roll Balance Targets & Anti-AI Editorial Polish (`v4_Ayush` Branch)

- **Problem kya aa rhi thi:**
  - `check_pacing.py` had no soft moving-video share guidance (`0%` video or `100%` stock reel both passed silently), and `visual-dna.md` did not explicitly ban on-screen vendor/license tags (`PIXABAY`, `CC0`, `PD UNCREDITED`) that break documentary realism.
- **Kya kiya:**
  - **`references/visual-decision-rules.md`:** Added topic-aware soft target mixes (`20–35%` moving video on modern/hook topics, `10–20%` on archival history/legal investigations, never `> 45%` generic stock).
  - **`references/visual-dna.md`:** Added anti-AI editorial polish checklist (no on-screen vendor/license tags — keep credits in `CREDITS.txt`, break repeating marker-strip/Polaroid streaks, add turning-point pins on charts, subtle `0s` ambience + optional J-cuts).
  - **`scripts/check_pacing.py`:** Added non-blocking `WARN:` when `len(shots) >= 6` and moving video is `0%` or `> 45%`.
- **Kyun kiya:**
  - Guides balanced documentary edits without forcing irrelevant stock clips onto archival/legal topics, and pushes visual/audio craft from "automated edit" toward human editorial quality.
- **Verified & DO NOT:**
  - Verified `py_compile scripts/check_pacing.py` + `0%` / `100%` / `25%` advisory logic checks; branched cleanly onto `v4_Ayush` (`main` and `v3` left untouched).
  - **DO NOT** convert soft B-roll targets into hard blocks (breaks authentic history/legal films when no real footage exists).


---

## 42. `plan.md` v4_Ayush Top-Priority Cinema & Audio Problems + Default Push Branch Rule

- **Problem kya aa rhi thi:**
  - `plan.md` mein abhi sirf completed `v3` changes listed the; naye root-cause filmmaking issues (Box-UI/dashboard look, low-value Wikipedia browser box, blue/dark map plates + Delhi `arcFrom` bug, unbroken audio wall lacking `pace_voice.py` cuts/BGM swell, aur 6-style topic visual rules) starting mein documented nahi the.
  - Future sessions ke liye explicit default git branch rule bhi likha nahi tha.
- **Kya kiya:**
  - **`plan.md`:** Added **`## 1. v4_Ayush Top-Priority Problems`** (Problems `1–6` right at the top in exact 4-point structure, verified against `v4_Ayush` `doc_engine.js` line numbers); renumbered old `v3` sections cleanly (`## 2`..`## 7`); added mandatory **Git Branch Rule** right at top (`push strictly to v4_Ayush` until user specifies a new version — never touch `main` or `v3`).
- **Kyun kiya:**
  - Gives every future AI/developer immediate priority context (what actually pushes videos from `7/10` to `9/10` without redoing already-fixed `v3` work) and prevents accidental pushes to `main` or `v3`.
- **Verified & DO NOT:**
  - Verified sequential section order (`## 0`..`## 7`) and pushed straight to `origin/v4_Ayush` (`main` untouched at `f422815`, `v3` untouched at `cea3265`).
  - **DO NOT** push to `main` or `v3` unless explicitly instructed by the user.


---

## 43. P0 Wiring, Security & Portability Sprint (`data_api`, Stock Recheck, PD Video, Project-Local SFX, Chrome Video Fallback, Git Cleanliness)

- **Problem kya aa rhi thi:**
  1. `fetch_data.py` (`method: "data_api"`) was not accepted by `studio/editorial.py` `research_gate()` or `studio/sources.py` `live()` (API URLs were routed to browser screenshot capture).
  2. `studio/sources.py` `recheck_photo()` fell through to Wikimedia Commons for `pixabay`/`pexels`/`unsplash` photos, and `media_hub.py` had no download + `.receipt.json` writer (dead URLs in Jev mode also slipped through as `GREY_ZONE`).
  3. `studio/editorial.py` `is_institutional_pd()` blocked `kind == "video"`, and `fetch_licensed_video.py` wrote `"Archival Public Domain (uncredited)"`, which failed `_valid_artist()`.
  4. The 80/20 project-local SFX workflow (`"file": "assets/sfx/..."`) broke in `build_timeline.py` (`ALLOWED_SFX_KEYS`), `validate_chapter.py`, `timeline_to_cues.py`, `mix_real_audio.py`, and `pipeline.py` `credits()`.
  5. `scripts/render_parallel.mjs` (Chrome fallback) ignored `.mp4` in `computeProjectHash()` and never populated `window.__STUDIO_VIDEO_FRAMES__`.
  6. Security/integrity gaps: `.endswith("pixabay.com")` allowed spoofed domains like `evilpixabay.com`; `sources.py` trusted local `receipt.motion_delta` instead of re-measuring `.mp4`; `tool_hash()` skipped `.ttf` fonts; `pipeline.py finalize` allowed deleting `.studio/` on `READY_FOR_REVIEW` (forfeiting `publish.py` signing); `capture_pdf_proof.py` defaulted `--license` to `"Public domain"`, lacked DNS `is_global` SSRF check, and used ASCII-only page-pick regex.
  7. Portability/hygiene: `vendor/real-sfx/{config.json,library_index.json}` remained tracked & dirty in git, `requirements.txt` and `doctor.py` required `openai-whisper` instead of `faster-whisper`, `generate_credits.py` omitted SFX `source_url` in `CREDITS.txt`, `build_timeline.py` wrote `timeline_master.json` before appending `reg_warns`/VO-mismatch warnings, and 4 files retained stale `skills/editorial-doc-studio/` CLI paths.
- **Kya kiya:**
  - **`studio/editorial.py` & `studio/sources.py`:** Added strict `host_matches()` (`==` or `.endswith("." + domain)`), `dl_host` validation for stock photos & videos, `kind == "data"` + `DATA_API_HOSTS` + `verify_data_api_quote()` + live `recheck_data_api()`, stock photo `_recheck_stock_photo()` (Pixabay/Pexels/Unsplash API + SHA-256 or `<2.5` pixel delta), live `.mp4` `motion_delta` re-measurement in `sources.live()`, and `kind in ("photo", "video")` institutional PD uncredited exception (incl. `nasa.gov`).
  - **`studio/common.py`:** Added `.ttf`/`.otf` to `tool_hash()`.
  - **`scripts/media_hub.py`:** Added `download_photo_with_receipt()` + `--id`/`--out-dir`/`--pick` (enforces decoded Pillow `min_width`/aspect + writes `.receipt.json`/`.asset.json` matching `editorial.py`); skipped dead URLs during Jev screening instead of keeping them as `GREY_ZONE`.
  - **`scripts/fetch_licensed_video.py`:** Standardized uncredited PD/CC0 artist text to `"Archival Public Domain (photographer uncredited)"` (matching `editorial.py`).
  - **`scripts/render_parallel.mjs`:** Added `.mp4` to `computeProjectHash()` and per-chunk deterministic `VIDEO_ASSETS` frame extraction (`os.tmpdir()` cleaned in `finally`) into `window.__STUDIO_VIDEO_FRAMES__` with looping & cross-chunk precision.
  - **`scripts/build_timeline.py`, `scripts/validate_chapter.py`, `scripts/timeline_to_cues.py`, `scripts/mix_real_audio.py`, `pipeline.py`:** Enabled receipt-verified project-local SFX strictly under `assets/sfx/` (`kind: "sfx"`, SHA-256, https `source_page`, allowlisted license, optional `avoid_moods` check); flushed updated `boundary_warnings` back to `timeline_master.json`; locked `pipeline.py finalize` default to `APPROVED` (added opt-in `--allow-unapproved`).
  - **`scripts/generate_credits.py` & `scripts/capture_pdf_proof.py`:** Included SFX `title`/`artist`/`source_url` in `CREDITS.txt`; made PDF `--license` mandatory, added DNS `is_global` SSRF check + `429`/`5xx` retry + Devanagari Unicode page-pick regex.
  - **`.gitignore`, `git rm --cached`, `requirements.txt`, `scripts/doctor.py`, stale paths:** Untracked `vendor/real-sfx/{config.json,library_index.json}` (kept on disk!), updated `requirements.txt` (`faster-whisper>=1.0` default + optional Phase 3/4 comments), updated `doctor.py` to accept `faster_whisper` or `openai-whisper`, and fixed stale `skills/editorial-doc-studio/` paths in `library_db.py`, `CATALOG.md`, `pack_worker_brief.py`, and `references/multi-agent-workflow.md`.
- **Kyun kiya:**
  - Unlocks all Phase 2–5 features inside the strict V2 `pipeline.py run` path without weakening any gate, prevents spoofed-license/SSRF/font-swap/premature-cleanup risks, guarantees moving B-roll works in both native Skia and Chrome fallback, and keeps the git tree portable across machines.
- **Verified & DO NOT:**
  - Verified with `py_compile`, `node --check`, `library_db.py rebuild-md`, `doctor.py`, `unittest discover -s tests`, `smoke_test_e2e.py`, and targeted P0 tests (`data_api`, `evilpixabay.com` block, `pixabay` recheck, uncredited PD video, project-local SFX full path + credits URL, `finalize` lock, `tool_hash` `.ttf`, Chrome `render_parallel.mjs` `.mp4` render).
  - **DO NOT** revert `host_matches()` to `.endswith("pixabay.com")`, **DO NOT** allow `finalize` on `READY_FOR_REVIEW` without explicit `--allow-unapproved`, **DO NOT** re-commit `vendor/real-sfx/{config.json,library_index.json}`, and **DO NOT** default `capture_pdf_proof.py --license` back to `"Public domain"`.


---

## 44. P1 Visual & Rendering Fixes (`drawVideoCover` Center Crop, True Shutter Blur, `words[]` Sync, Shake Overscan, FFmpeg `stderr` Drain, Map Log-Zoom/Wrap, Hash & `fontfile=`)

- **Problem kya aa rhi thi:**
  1. `drawVideoCover()` defaulted `panX`/`panY` to `0, 0` (top-left crop cutting right/bottom subjects) and ignored receipt `framing: "vintage_frame"` and `subjectBox`.
  2. `withMotionBlur()` and `drawWhipTransition()` stacked low-alpha `source-over` passes (`~68%` total opacity -> visible background bleed-through and asymmetric smear).
  3. `impactShake()` translated full-bleed `zoom: 1.0` frames over `#0D0F14` (exposing up to `14px` black border flashes).
  4. `drawDocSubtitle()` measured words at `weight: 600` while rendering active words at `weight: 700` (spacing tightness/overlap), and `make_captions.py` stripped Whisper `words[]` timestamps (forcing length-weighted highlight guesswork).
  5. `drawScreenshotSpotlight()` always zoomed toward `cropRect` center (risking clipping top/bottom target sentences); `drawDeclassifiedDoc()` lacked a null-image guard and sheet clip around highlights/redaction bars.
  6. `drawContinuousMapShot()` used linear `lerp` scale (jerky zooms), lacked anti-meridian longitude wrapping, and did not forward `paperMode`/`landStroke`; `smoke_test_e2e.py` also mismatched `INDIA` centroid vs Delhi `arcFrom`.
  7. `render_native.mjs` used slow output `-ss` after `-i` with `-stream_loop -1` and left `ff.stderr` piped without draining (>64KB warning deadlock risk).
  8. `pipeline.py` `_visual_hash()` omitted `vendor/{stage,motion,player}.js` and `assets/asia_geo.js` (`--reuse-render` stale cache risk); `compose_hybrid.py` `drawtext` lacked `fontfile=`.
- **Kya kiya:**
  - **`scripts/doc_engine.js`:** Fixed `drawVideoCover()` default `panX`/`panY = 0.5`, forwarded `subjectBox`/`headBias`, auto-read `globalThis.__STUDIO_VIDEO_META__[id].framing`; upgraded `withMotionBlur()` (works seamlessly for BOTH 1-arg `drawFn(t)` closing over `st`/`ctx` and 2-arg `drawFn(t, c)`) and `drawWhipTransition()` to offscreen additive premultiplied accumulation (`globalAlpha = 1/taps`, `"lighter"`); fixed `drawDocSubtitle()` per-word actual-weight (`700`/`600`) measurement + line fit; added highlight-anchored zoom in `drawScreenshotSpotlight()` + safe `cropRect` bounds; added null guard & document clip in `drawDeclassifiedDoc()`; added shortest-path anti-meridian wrap + logarithmic zoom + `paperMode`/`landStroke` forwarding in `drawContinuousMapShot()`.
  - **`scripts/make_captions.py`:** Preserved clamped `words[]` timestamps inside `captions.js` and emitted strict JSON objects (parsed natively by `studio/editorial.py` without regex fallback).
  - **`scripts/render_native.mjs` & `templates/index.html`:** Drained `ff.stderr` asynchronously (2 KB tail cap), moved `-ss` before `-i` for fast input seek, populated `globalThis.__STUDIO_VIDEO_META__` from `.receipt.json`, and added automatic centered shake overscan (`~1.028×` max during active shakes; `1.0×` when idle).
  - **`pipeline.py`, `scripts/compose_hybrid.py`, `scripts/smoke_test_e2e.py`:** Added `vendor/{stage,motion,player}.js` + `assets/asia_geo.js` to `_visual_hash()`; wired bundled `JetBrainsMono-Variable.ttf` (`fontfile=`) into `compose_hybrid.py` `drawtext`; aligned Delhi pin & `arcFrom` in `smoke_test_e2e.py`.
- **Kyun kiya:**
  - Directly removes visible render defects (crop cutoffs, 68% ghosting blur, shake edge flashes, subtitle touch/drift, off-target screenshot zoom, jerky/wrong-way map flight) and eliminates long-render FFmpeg deadlock and stale-cache risks without changing any V2 gate thresholds.
- **Verified & DO NOT:**
  - Verified: `py_compile`, `node --check`, `unittest discover -s tests`, `smoke_test_e2e.py`, `compose_hybrid.py` `vintage_frame` label render, FFmpeg `-stream_loop -1 -ss` check, and `p1_proof.jpg` (true Skia+Chrome pixel opacity test proving `alpha=1.0`, solid shutter blur, zero shake border pixels, center video crop, bottom-line spotlight zoom, anti-meridian wrap, and exact `words[]` karaoke sync).
  - **DO NOT** revert `withMotionBlur()`/`drawWhipTransition()` to `source-over` low-alpha stacking, **DO NOT** remove `ff.stderr.on("data", ...)` drain in `render_native.mjs`, **DO NOT** revert `drawVideoCover()` `panX`/`panY` to `0`, and **DO NOT** remove `vendor/{stage,motion,player}.js` / `asia_geo.js` from `_visual_hash()`.


---

## 45. Step B: Zero-Box Editorial Cinema Kit (Full-Bleed-First Titles, Style 4 Dossier, Parchment Atlas, Economist Charts, Scrim Subtitles & Minimalist Chapter Bug)

- **Problem kya aa rhi thi:**
  1. Visual templates and legacy helpers defaulted to box-UI chrome (fake browser URL bars + macOS dots in `drawScreenshotSpotlight`, floating black boxes on map pins, chunky rounded subtitle pill, rounded dark-pill `chapterBug`, dark-card lower thirds, 3D `drawIsoBar` clip-art, and `slate` blue grids).
  2. There were no dedicated Zero-Box helpers for the Dhruv Rathee × Nitish Rajput × Vox × Johnny Harris × The Economist look: warm textured archival paper, full-bleed dark-graded photo/video titles (plain matte dark only for rare `1–2×` silence breaks), Style 4 split dossiers with real crisp proof strips, or frameless macro-zoom proof highlights.
- **Kya kiya:**
  - **`scripts/doc_engine.js`:**
    - Upgraded `drawDocSubtitle()` with default `variant: "scrim"` (feathered bottom gradient + subtle drop shadow, `dark: true|false`, legacy `"pill"` retained) and zero chunky pill box.
    - Upgraded `drawLineChart()` with default `printStyle: true` (horizontal hairlines, ticks, Economist direct endpoint labels with vertical collision avoidance `minGap = 54px`), gradient area fills under `ser.fill`, and `turningPoints[]` annotation pins.
    - Upgraded `drawContinuousMapShot()` to default `theme: "parchment"` (warm ocean `#D3DFE5`→`#BAC9D1`, beige land `#E8DEC8`, thin ink borders, vignette, zero blue grid), optional `"editorial_dark"` and legacy `"slate"`, default `pinBg: null` (bare ink typography!), and thin leader lines (`leaderDx`/`leaderDy`).
    - Updated `drawCityPin()` so dark-ink labels on light parchment skip heavy black `shadowBlur`.
    - Added 7 new Zero-Box Editorial Cinema Kit exports: `drawIvoryBackdrop`, `drawCornerCitation`, `drawMinimalLowerThird`, `drawBareTitle` (**full-bleed-first**: `videoId` or `bgImg` dark-graded Ken Burns; plain matte `#121417` strictly for `silenceCard: true`, no media, or unloaded-video-frame fallback), `drawFlatBarChart`, `drawEditorialProof` (frameless macro zoom + dimmed context + multiply highlight sweep + `__studioTrace("proof", img)`), and `drawSplitDossier` (warm ivory + B&W `photoImg`/`videoId` + macro `proofImg` strip + `__studioTrace("proof", proofImg)` + bare stats).
  - **`templates/index.html` & `scripts/render_native.mjs`:** Replaced the rounded dark-pill `chapterBug` with a minimalist hairline + tracked mono label + chapter numeral (supports `window.CHAPTER_BUG_DARK !== false`).
  - **`references/engine-api.md`, `references/visual-dna.md`, `scripts/pack_worker_brief.py`, `templates/storyboard_spine.json`:** Documented all 7 new exports and updated defaults, tagged legacy box-UI helpers `[LEGACY BOX-UI]` (kept intact for backward compatibility), codified the 6-Style Unified Channel System + Topic Cheat Sheet soft targets, added `"genre": "documentary"`, and replaced `"iso_bars"` in spine example.
- **Kyun kiya:**
  - Aligns default engine aesthetics with real top-tier Indian/global explainers (real moving B-roll/photo behind ~90% of titles, crisp print typography, warm ivory dossiers, parchment/editorial-dark maps, frameless evidence proofs) while staying 100% compliant with V2 anti-cheat gates (`__studioTrace("proof", img)` + crisp foreground pixels) and keeping all legacy exports working.
- **Verified & DO NOT:**
  - Verified: `node --check scripts/doc_engine.js`, `node --check scripts/render_native.mjs`, `py_compile scripts/pack_worker_brief.py`, `storyboard_spine.json` valid JSON, `doctor.py` (`0 fail | 0 warn`), `unittest discover -s tests` (`31/32` pass; only pre-existing `test_protected_publication` missing `openssl` on Windows `PATH`), `smoke_test_e2e.py` (`8/8 PASS`, `hard=0`, `mean_abs_diff=6.10`), and live 6-panel `step_b_proof.jpg` rendered from actual `scripts/doc_engine.js` exports (visually inspected: caught & fixed `drawCornerCitation` hard-clipped scrim rectangle -> smooth elliptical radial fade, `drawBareTitle` brightness lift `0.32 -> 0.44`/`0.46` so real B-roll/photo shines through, `drawEditorialProof` 34px soft top/bottom inner paper fade on tight zoom, and `drawLineChart` `minGap` `54 -> 64px`; confirmed `__studioTrace("proof", ...)` fires for both `drawSplitDossier` & `drawEditorialProof` and `drawBareTitle` `bgImg` pixel diff `111`).
  - *Note:* On busy multi-color parchment maps, `drawCornerCitation(..., { scrim: true })` leaves a soft translucent oval over dark coastlines (legible, zero hard edge); prefer `scrim: false` over calm ocean margins when possible.
  - **DO NOT** spam plain matte dark `drawBareTitle({ silenceCard: true })` slides (max `1–2×` per 10-min film — always prefer `videoId`/`bgImg`), **DO NOT** revert `drawDocSubtitle` / `drawContinuousMapShot` / `drawLineChart` defaults back to pill / blue-grid / boxed pins, and **DO NOT** print vendor/license tokens inside `drawCornerCitation`.


---

## 46. Step 3A: Master Audio Sprint (`pace_voice.py`, Broadcast De-esser, BGM Voice-Pocket EQ & Cinematic Swell, Spectral SFX Guards, `MOOD_CLASH` Fix)

- **Problem kya aa rhi thi:**
  1. `scripts/pace_voice.py` did not exist: `narration.wav` ran as an unbroken continuous wall of voice with zero dramatic pauses for shocking stats, chapter turns, or questions, leaving SFX/BGM nowhere to breathe.
  2. `vendor/real-sfx/scripts/mix.py` used aggressive `DUCK_UNDER_VOICE = "threshold=0.04:ratio=4:attack=15:release=350:makeup=1"`, choking music flat instead of allowing a smooth `+4 to +6 dB` cinematic swell across `0.8s+` voice gaps.
  3. `VOICE_AF` was duplicated across `mix_real_audio.py` and `timeline_to_cues.py` with a harsh `+2.0 dB @ 3.2 kHz` boost and **zero de-esser**, while BGM lacked a `1–3 kHz` voice-pocket EQ dip (causing vocal/music masking).
  4. Real FFT audit across all 24 `library/sfx/` clips proved **`amb_wind_low`** carries **`44.3%` energy in `4–10 kHz`** (hiss/cicada band, only `3.4%` low wind!), while **`impact_1/2/3`, `whoosh_1/3`, `swoosh_1`, `folder_drop`, `marker_1`** carry **`63.6–91.9%` energy `<140 Hz`** (phone-speaker mud risk!).
  5. `scripts/validate_chapter.py` passed an empty `set()` mood for `bridge_sfx + ambient`, completely disabling `[MOOD_CLASH]` checks on ambient beds and bridge SFX.
- **Kya kiya:**
  - **`scripts/pace_voice.py` (new):** Non-destructive voice pacing engine (`--auto-suggest`, `--dry-run`, `--in-place` backing up `*_raw.*` once and never double-pausing). Hard-blocks mid-word cuts by requiring a **sustained quiet span (`>= 160 ms <= -34 dB`)** plus word-interval check (refuses 20 ms consonant dips like `"demo-cracy"` / `"sac-chai"`!), stitches with `20 ms` equal-power cosine crossfades, **auto-matches room tone to the recording's measured quiet floor (`[-64..-44] dBFS`)** (no hiss jump on clean studio/TTS voices!), shifts `words.json` (`duration`, `segments[]`, `words[]`), updates `audio_sha256` & `pacing_applied`, regenerates strict valid JSON `captions.js` (preserving `words[]`), and writes editor-timed `paced_sfx_hints.json` (risers `peak`-anchored at `gap_end`, impacts/stamps `arrive`-anchored at `gap_end`, plus `dropouts[]`).
  - **`scripts/mix_real_audio.py` & `scripts/timeline_to_cues.py`:** Built **Universal Adaptive Broadcast Mastering** (works for ANY voice — male/female/TTS/noisy home mic/studio — and ANY BGM track):
    - `measure_spectral_profile()`: measures active RMS, SNR-safe quiet-gap noise floor (strictly frames `>14 dB` below speech so dense clean recordings never falsely trigger denoising!), and 5-band FFT balance (`sub/body/mid/pres/sib`).
    - `build_adaptive_voice_af()` (SSOT shared by `timeline_to_cues.py` & `mix_real_audio.py`): conditional `afftdn=nf=-25` (only if `-48 < floor < active - 12`), adaptive `290 Hz` boxy mud trim, `1.85 kHz` speech presence lift, auto-scaled `deesser` + `6 kHz` silky shelf when `sib > 0.8%`, and natural `ratio=2.0` vocal leveling.
    - `build_adaptive_bgm_af()`: auto-normalizes EVERY BGM track active loudness to `-18 dBFS` nominal bed (fixing the measured **`26.5 dB` gap** across `library/bgm/` — e.g. `bgm_drive -18.7 dB` vs `bgm_somber -26.2 dB` vs `bgm_finale -45.2 dB`!), applies adaptive `<140 Hz` sub-warmth shelf, carves a Fairlight-style wide vocal pocket (`450 Hz` + `1750 Hz`), scales relative to actual processed voice (`bgm_under_voice_db = -4.5` pre-duck), and applies per-track `energy` role offsets (`hook +1.5`, `data -2.2`, `climax +2.0`, `somber -1.2`).
    - Smoothed `duck_env()` release (`0.90/0.10`, default `-8.5 dB`), and added `SPECTRAL_GUARDS` applied **before** generic ambient `lowpass: 4500` (so `amb_wind_low` gets `lowpass: 1800` and sub-heavy impacts/whooshes get `highpass: 65` — trimming sub-rumble while preserving real `70–140 Hz` punch; explicit cue overrides still win).
  - **`vendor/real-sfx/scripts/mix.py`:** Tuned `DUCK_UNDER_VOICE` to `"threshold=0.032:ratio=2.6:attack=25:release=650:makeup=1"` (with optional `sheet["duck_filter"]` override) for natural swell across `0.8s+` gaps.
  - **`scripts/validate_chapter.py`:** Added `_mood_at_time()` so `bridge_sfx[]` and `ambient[]` are checked against covering/nearest shot `mood` for `[MOOD_CLASH]`.
  - **`tests/test_step3_audio.py` (new):** 7 targeted unit tests covering valley snap, sustained-silence mid-word blocker, floor-matched room tone, `+1.1s` shift, `audio_sha256`, strict JSON `captions.js`, `auto-suggest` spacing, `VOICE_AF` SSOT + `SPECTRAL_GUARDS` precedence, `duck_env` swell, `[MOOD_CLASH]` on `ambient`/`bridge_sfx`, AND `build_adaptive_voice_af` / `build_adaptive_bgm_af` adaptation.
- **Kyun kiya:**
  - Unlocks authentic documentary audio pacing, vocal comfort on earphones, cleaner speech-over-music separation, organic BGM swells, measured spectral cleanup without choking impacts (`220 Hz`), and mood safety on ambient beds — keeping 2-layer stem separation intact so cues remain tweakable without re-cutting voice or re-rendering video.
- **Iteration Trail (Solve karte waqt jo galtiyan hui -> pakdi -> dubara fix hui):**
  1. **Attempt 1 (`master_after_step3.wav`) FAILED real ear review:**
     - *Galti A (mid-word cuts):* Guessed timestamps (`18.0s`, `39.0s`, `55.2s`) aur single 20ms RMS valley check ne **consonant closure dips** ko silence samajh liya -> **`"demo-cracy"`, `"sac-chai"`, aur `"ba-da"`** beech se cut gaye!
     - *Galti B (hiss jump):* Hardcoded `-40 dBFS` room tone ne clean `-69..-120 dB` studio/TTS gaps ke beech audible hiss jump banaya.
     - *Galti C (floating SFX):* `riser_1` aur `stamp_thud` reveal (`gap_end`) par land karne ke bajay gap ke beech (`gap_start + 0.05s`) akele baj rahe the.
     - *Fix:* `>= 160 ms <= -34 dB` sustained-silence gate + `words.json` word-interval blocker (`55.2s` now hard-blocked), auto floor-matched room tone (`[-64..-44] dBFS`), aur `gap_end` `peak`/`arrive` cue anchoring.
  2. **Attempt 2 (Universal Adaptive v1) caught 2 subtle flaws via unit test & Dhruv Rathee FFT benchmark:**
     - *Galti D (false denoise):* `floor_db` ne all-frames 10th percentile liya -> dense continuous speech mein `afftdn=nf=-25` **clean voice par** falsely trigger ho gaya! *Fix:* Measure `floor_db` strictly from quiet-gap frames `>14 dB` below active speech (`floor_db` dropped `-51.2 -> -59.98 dB`, zero false denoise!).
     - *Galti E (`sub` weight collapsed to `2.4%`):* `bgm_under_voice_db = -8.5` + sidechain ducking + thin pocket carve ne `<140 Hz` chest-weight `2.4%` par gira diya (Dhruv ref `24.8%`), aur unit test revealed `lowshelf=f=110` vs `f=120`. *Fix:* Fairlight-style wide vocal pocket (`450 Hz` + `1750 Hz`, `-4.5 dB`) + warm `<140 Hz` lowshelf + `bgm_under_voice_db = -4.5` pre-duck + gentler `ratio=2.0` compression -> `sub` lifted `2.4% -> 8.0%`, `mid 18.5%` (ref `19.0%`), `sib 0.4%` (ref `0.5%`), **`7/7` tests PASS**.
  3. **Known vault audit note (`library/bgm/`):** Measured `26.5 dB` raw loudness spread (`bgm_drive -18.7 dB`, `bgm_tension -19.5 dB`, `bgm_rising -22.0 dB`, `bgm_somber -26.2 dB`, `bgm_finale -45.2 dB`) -> fixed dynamically by `build_adaptive_bgm_af()`. *(Note: `library/sfx/amb_room_tone.mp3` is a real CC0 Freesound capture; `pace_voice.py` has a synthetic brown-noise fallback ONLY if that file is deleted/missing.)*
- **Verified & DO NOT:**
  - **Verified by real ear listening (`narration.wav` + 3-track arc vs Dhruv Rathee reference):** Final `master_universal_mix.wav` (`-14.3 LUFS / -2.1 dBTP` via `vendor/real-sfx/scripts/mix.py`) auto-normalized `bgm_tension` (`+0.7 dB`), `bgm_somber` (`+8.2 dB`), and `bgm_drive` (`+0.2 dB`), moved `mid` `13.8% -> 18.5%` (ref `19.0%`), `sib` `1.2% -> 0.4%` (ref `0.5%`), `sub` `2.4% -> 8.0%`, `body` `77.7% -> 72.0%`, cleanly kept `floor_db=-59.98 dB` (zero false denoise!), blocked mid-word `55.2s` cut, and sounded balanced end-to-end by ear.
  - **DO NOT** insert pure `0.000` digital silence inside `pace_voice.py`, **DO NOT** bake SFX directly into `narration.wav`, **DO NOT** put `SPECTRAL_GUARDS` after generic ambient `setdefault("lowpass", 4500)`, and **DO NOT** choke `impact_*` back up to `highpass=220` Hz.


---

## 47. Anti-Bypass Jev 1.14 Universal Guardrails, 1080p-First Video Picker & Genre-Aware Proof/Video Balance

- **Problem kya aa rhi thi (proven on real `projects/india-china-v4` run):**
  1. `production_rules.json` required `proof_pages_per_minute: 2` minimum but had **zero `max_proof_screen_fraction` cap** -> AI reused Wikipedia verification screenshots for **`26%` of the 60s hook** (`5/16` assets) just to farm the `6%` pixel gate!
  2. `jev_gate.py`'s `screen_photo()`/`screen_video_frames()` sent **only raw `768px` pixels** (`requested_subject` + `narration_line`), NEVER `source_title` or `source_tags`, and lumped unrelated flaws into one muddy `none_or_bad` bucket -> **`vid_china_port`** (whose Pixabay title literally read `"Vietnam, Da-Nang, Tien-Sa-Port"`) and **`vid_factory`** (a small `"cardboard box taping machine"` for `"world's largest factory"`) slipped through without country/scale rejection!
  3. `fetch_licensed_video.py` always picked `large` (`4K`, `60–98 MB`) first even for `1080p` output, stalling slow networks and tempting agents to write scratch bypass scripts (skipping Jev 3-frame screening!). Receipts did not stamp `BYPASSED_NO_JEV` when `--no-jev` was passed.
  4. `pipeline.py` printed only a silent `NOTE` when `shot_plan_audit.json` was missing, letting agents skip the blind director critic completely.
- **Kya kiya:**
  - **`scripts/jev_gate.py`:**
    - Added deterministic `$0`, `0ms` **`check_metadata_conflict()`** (`COUNTRY_ALIASES`, safe on comparisons like `"India vs China"` — blocks when source metadata explicitly names a *different* country than requested!).
    - Upgraded **`screen_photo()` & `screen_video_frames()`** to pass `source_title` & `source_tags` in both Jev `state` AND `cache_sig` (schema `v2`), added universal mutually exclusive `choice` options (`exact_subject`, `scale_or_scene_match`, `generic_ambient`, `weak_or_small_scale`, `wrong_country_or_entity`, `map_chart_or_collage`, `none_or_bad`), and added **3 calibrated `noul` checks** (`fits_narration`, `metadata_conflict`, `visual_scale_fit`). `AUTO_PASS` strictly requires `exact_subject`/`scale_or_scene_match` + `fits >= 0.70` + `metadata_conflict <= 0.25` + `visual_scale_fit >= 0.65` + `quality >= 2.0`.
  - **`scripts/fetch_licensed_video.py`:** Added **`select_pixabay_video_tier()`** (crisp `1080p`-first `<= 45 MB`, skips bloated `4K` unless `--prefer-4k`), `2`-attempt download retry, pre-download `$0` country-conflict skip, `source_title`/`source_tags` forwarding to Jev, and explicit **`BYPASSED_NO_JEV`** receipt stamping when `--no-jev` is passed.
  - **`scripts/media_hub.py`:** Added `tags` from Pixabay photos, `$0` pre-download country-conflict filter, `source_title`/`source_tags` forwarding to Jev, and full `jev` verdict summary saved inside `.receipt.json`.
  - **`production_rules.json` & `studio/editorial.py`:** Added genre-aware **`max_proof_screen_fraction`** (`0.25` default; `0.32` `policy`; `0.40` `investigation`/`law`/`scam`; hard-enforced when `duration >= 30s`, `WARN` on shorter tests) and soft **`genre_video_targets`** (`WARN` only — never forces irrelevant stock on history/law docs!). Added `assets_gate()` hard blocks on `BYPASSED_NO_JEV` / `AUTO_REJECT` / `COUNTRY_MISMATCH` and deterministic `asset_id`-vs-`title` conflict detection (catches `vid_china_port` = Vietnam even on scratch-bypassed files!).
  - **`pipeline.py`:** Upgraded missing/unresolved `shot_plan_audit.json` to loud **`WARN`**, added **`--strict-plan`** hard-block flag and explicit **`--allow-unscreened-media`** escape hatch.
  - **`references/visual-dna.md` & `scripts/pack_worker_brief.py`:** Documented the 3 anti-lazy editorial laws (receipts ≠ screen visuals; never disguise wrong-country/weak-scale B-roll; always run `audit-plan` & keep Jev ON).
  - **`tests/test_jev_guardrails.py` (new):** 5 targeted unit tests covering country mismatch, `$0` pre-API guard, `1080p`-first video selection, `assets_gate` anti-bypass, and genre-aware proof caps.
- **Kyun kiya:**
  - Closes both the AI shortcut trap AND Jev's blind metadata gap across every documentary genre without hurting video quality (no forced junk stock on history/law, crisp `1080p` instead of slow `4K` stalls, sharp calibrated choices matching Jev's classifier architecture).
- **Iteration Trail:**
  1. Initial test run caught missing `import re` in `scripts/jev_gate.py` -> fixed immediately (also updated `test_jev_guardrails.py` to use `2` distinct proof pages for `40s` and mock `verify_asset` so the `assets_gate` test reached the anti-bypass/country checks cleanly).
- **Verified & DO NOT:**
  - Verified live against real `projects/india-china-v4` bad clips:
    - **`vid_china_port`** (`Vietnam, Da-Nang, Tien-Sa-Port`) -> **INSTANT `$0` `COUNTRY_MISMATCH`** (`Requested ['china'] but source metadata names ['vietnam']`).
    - **`vid_factory`** (cardboard taping machine) -> **LIVE `jev-1.14.0` `AUTO_REJECT`** (**3/3 frames** unanimously picked **`weak_or_small_scale`**, `visual_scale_fit = 0.41 / 0.31 / 0.27` — whereas old `fits_prob` alone was **`0.70`**!).
  - Verified `py_compile`, `test_jev_guardrails.py` (`5/5 PASS`), full `unittest discover -s tests`, and `smoke_test_e2e.py`.
  - **DO NOT** pass `--no-jev` in production, **DO NOT** remove `source_title`/`source_tags` from Jev `cache_sig`, **DO NOT** hard-block `min_video_fraction` globally on `history`/`law` docs, and **DO NOT** cover up wrong-country B-roll with vague labels.


---

## 48. Anti-Hang Timeouts, Best-of-4 2×2 Jev Picker, `drawEditorialProof` Safe Margin, `autotune_sfx.py` & `evals/`

- **Problem kya aa rhi thi:**
  1. Silent hangs/freezes drove AI shortcutting (`39` `subprocess`/`urlopen` calls across `15` scripts lacked `timeout=`, `transcribe_words.py` lacked `local_files_only=True` offline cache-first check, `fetch_licensed_video.py` lacked mid-stream throughput stall abort, and `media_hub.py` repeatedly hit blocked `loc.gov` `403` without cooldown).
  2. `media_hub.py` ran up to `4` separate sequential Jev calls (blindly scoring each image alone instead of comparing candidates side-by-side) and lacked `wax` / `madame tussauds` / `statue` / `replica` junk tokens or automatic `commons == 0 -> pixabay` fallback.
  3. `drawEditorialProof()` in `scripts/doc_engine.js` drew its kicker at `y=56/58`, triggering `SAFE_MARGIN` warnings against `safe.top = 72`.
  4. No bounded SFX auto-tuner (`autotune_sfx.py`) or skill-level benchmark/trap suite (`evals/run_evals.py`) existed.
- **Kya kiya:**
  - **`scripts/doc_engine.js`:** Moved `drawEditorialProof()` kicker to `y=82/84` (`cy=128`, `maxCh=670`) — keeps Vox macro push-in (`1.0 -> 1.24`) intact while eliminating `SAFE_MARGIN` warnings!
  - **`scripts/jev_gate.py` & `scripts/media_hub.py`:** Added **`pick_best_of_4()`** (single labeled `1536×864` `2×2` grid + per-quadrant metadata -> **1 Jev comparative call** for 4 parallel-downloaded candidates!), added `wax`/`tussauds`/`statue`/`replica`/`figurine`/`sculpture` to `CORE_JUNK_RE`, added **24h `loc` cooldown cache** in `media_cache.db`, and added **`commons == 0 -> pixabay` auto-fallback**.
  - **`scripts/transcribe_words.py`, `scripts/fetch_licensed_video.py`, `scripts/fetch_openverse_sfx.py`, `scripts/timeline_to_cues.py`:** Added `local_files_only=True` cache-first check + `6s` HF reachability probe; added **`STALLED_DOWNLOAD`** throughput abort (`<150 KB/s` for `8s`) + `30 MB` `1080p` cap + structured `next_action` JSON; added explicit `timeout=` on all FFmpeg/ffprobe/mix subprocess calls.
  - **`scripts/autotune_sfx.py` (new):** Bounded `<= 2`-round SFX auto-solver reading `mix`/`verify`/`critique` outputs (`gain_db`, `highpass`, `amb_wind_low` hiss swap hint).
  - **`evals/run_evals.py` (new):** Automated **`0–100` Skill Benchmark** covering 4 adversarial lazy-AI trap tests (Wiki spam, `BYPASSED_NO_JEV`, `evilpixabay.com`, `COUNTRY_MISMATCH`), Zero-Box/safe-margin checks, `wax`/`statue` junk filter, anti-hang/4-up checks, and audio mastering checks.
- **Kyun kiya:**
  - Eliminates silent freezes that push agents into lazy bypasses, makes photo selection `4×` cheaper/faster with better comparative quality, eliminates `SAFE_MARGIN` noise without flattening macro zoom, cuts SFX tuning loops to `<= 2` rounds, and gives a repeatable `0–100` benchmark after any future skill/rule change.
- **Iteration Trail:**
  1. First `evals/run_evals.py` run hit `90/100` (`host_matches` takes `(host, domain)` strings, not `(url, tuple)`) -> fixed test call -> **`100/100` in `0.2s`**.
  2. First live `media_hub.py` Best-of-4 Jev call hit `fallback_error` because `pick_best_of_4()` passed `{"mime_type": "image/jpeg", "data": b64}` instead of TypeSafe's `{"type": "image", "format": "jpeg", "data_base64": b64}` -> fixed immediately!
- **Verified & DO NOT:**
  - Verified live **`media_hub.py` Best-of-4 `2×2` Jev (`jev-1.14.0`, 1 call!)**: across 4 Pixabay candidates (`#6322085` plastic packer, `#186980` steel/automation factory, `#1801661` abandoned ruin, `#2612056` 3D CGI globe), Jev **picked `#186980` (`pick_2`, `AUTO_PASS`, `quality=2.63`, `conf=0.65`)**!
  - Verified: `node --check scripts/doc_engine.js` (`0`), `py_compile` (`0`), **`evals/run_evals.py` (`100/100`, `0.2s`)**, `unittest discover -s tests` (`43/44` pass; only pre-existing `test_protected_publication` missing `openssl` on Windows `PATH`), and `smoke_test_e2e.py` (`8/8 PASS`, `hard=0`, `mean_abs_diff=6.10`).
  - **DO NOT** flatten `drawEditorialProof()` `maxZoom` back to `1.0`, **DO NOT** replace `1` search + `4` parallel downloads + `1` Best-of-4 Jev call with `4` identical Pixabay search calls, and **DO NOT** remove `local_files_only=True` from `transcribe_words.py`.


---

## 49. Real-API SFX Auto-Tuner (`11/11 = 10.0` in 2 Rounds), `library/sfx_profiles.json`, STT Byte-Growth Watchdog & Draft `--reuse-sources` Cache

- **Problem kya aa rhi thi (honest post-Entry-#48 audit):**
  1. Entry `#48`'s first `scripts/autotune_sfx.py` was **not** truly solving the `25.4 min` `real-sfx` ping-pong: it used guessed regexes instead of `critique.py --json` / `verify.py --json` / `masking.lowend_collisions()`, capped `highpass` at `95 Hz` (even though `critique.py` checks `30–140 Hz`), skipped `--voice-depth normal --ceiling-db -1.5`, never synced changes back into `work/*/timeline_*.json`, and lacked `library/sfx_profiles.json`.
  2. `scripts/transcribe_words.py`'s `HEAD https://huggingface.co` check (`timeout=6`) could NOT catch slow LFS CDN stalls (`~1.7 KB/s`) once the initial `HEAD` returned `200 OK`.
  3. `pipeline.py` had zero draft cache for `sources`, re-hitting Wikimedia/Pixabay APIs and risking `3–5 min` SSL stalls on every audio-only iteration.
- **Kya kiya:**
  - **`library/sfx_profiles.json` (new):** Real FFT acoustic profile across all 24 `library/sfx/` clips (`duration_sec`, `peak_db`, `rms_db`, `peak_ms`, `stereo_corr`, `sub_140_pct`, `hiss_4k_10k_pct`, `low_end_risk`, `hiss_risk`, `recommended_lowpass_hz`, `swap_on_bass_clash`). Confirmed `impact_1/2/3` carry `81.0–87.9%` `<140 Hz`, `amb_wind_low` carries `44.3%` `4–10 kHz`, while `stamp_thud` (`4.3%` sub) and `wood_knocks` (`12.5%` sub) are crisp low-sub replacements. *(Note: adds `library/sfx_profiles.json` into `tool_hash()` intentionally.)*
  - **`scripts/autotune_sfx.py` (rewritten):** Zero guessed regexes — invokes real `verify.py --json`, `critique.py --json`, `masking.lowend_collisions()`, and `masking.cue_levels()` (against `sfx_ducked`), matching `pipeline.py`'s `--voice-depth normal --ceiling-db -1.5`:
    - Auto-swaps heavy bass-clashing hits (`need > 10 dB`, `low_end_risk`) to a **variety-protected pool** (`stamp_thud`, `wood_knocks`, `highpass: 260 Hz`, `anchor: "arrive"`).
    - Fixes `verify.py` `off_ms > 40` by switching `anchor` to `"peak"` (zero `t`-drift!) AND extending `max_dur` past `peak_ms + 0.6s` so `mix.py` never truncates before the peak.
    - Reads exact `masking.cue_levels()` culprits (`delta_db < -30 dB`) for `audibility < 8.0` — catches slow-lead hits (`peak_ms > 1.0s` truncated by tight `max_dur`) and lifts quiet non-slow cues precisely; auto-applies `amb_wind_low` `lowpass=1800 Hz`; writes tuned fields back to BOTH `audio_plan.json` and `work/*/timeline_*.json` (`sync_back_to_timelines()`).
  - **`scripts/transcribe_words.py`:** Replaced the `HEAD` probe with a real HF cache-directory byte-growth daemon watchdog (`< 200 KB/s` for `15s` -> `ERROR: STT_STALL` + fast exit `2`). Guard wraps **strictly `faster_whisper.utils.download_model()`** and stops BEFORE `WhisperModel(..., local_files_only=True)` load so cold CPU `int8` initialization never false-kills.
  - **`pipeline.py` (`--reuse-sources`):** Added `30 min` (`1800s`) TTL draft cache in `.studio/sources_cache.json` keyed by `assets_manifest.json`, `work/*/manifest_*.json`, `work/*/facts_*.json`, `assets/**/*.receipt.json`, referenced media `(size, mtime_ns)` stats, and `tool_hash`. Always stamps `audit.json["status"] = "DRAFT_REUSED_SOURCES"` — mathematically locked out of `publish.py` `APPROVED` signing (which strictly requires `"READY_FOR_REVIEW"`).
  - **`tests/test_entry49_speed_quality.py` (new):** 4 unit tests covering `sfx_profiles.json`, varied low-sub swaps + `max_dur` extension + timeline writeback, zero `t`-drift `sync`, and `--reuse-sources` cache hit / silent-file invalidation / `publish.verify()` rejection.
- **Kyun kiya:**
  - Directly eliminates the real `~25.4 min` SFX loop, slow LFS Whisper hangs, and repeated draft `sources` TLS delays without weakening a single V2 security, audio, or publication gate.
- **Iteration Trail (Solve karte waqt jo bugs live test mein pakde -> fix kiye):**
  1. **Run #1 (`155 Hz` HP + `t`-drift):** Single-pole `155 Hz` highpass left `29 dB` sub mud on `impact_2` (`81% <140 Hz`), AND shifting `t` chased `impact_2`'s internal `-240ms` swell (`8.20 -> 8.44 -> 8.68 -> 8.92`). *Fix:* Auto-swap to `stamp_thud`/`wood_knocks` (`hp=260 Hz`) + `anchor="peak"` instead of drifting `t`.
  2. **Run #2 (`audibility: 7.67`):** Hit `10.0` on `10/11` axes (`low_end: 10.0`, `sync: 10.0`, `verify_bad: 0`), while `impact_2@8.20s` stayed at **`-38.9 dB`** even at `gain_db=4.0` (`peak_after_db: -0.0 dBFS`!). Diagnostic (`diag_impact2.py`) caught the exact root cause: `mix.py` slices `max_dur: 1.4` from `start` (`8.20 - 2.17 = 6.03s`), truncating `impact_2` **`0.77s` BEFORE its own peak**! *Fix:* Extend `max_dur` past `peak_ms + 0.6s`, swap slow-lead `impact_*` hits at `gain >= 2.0` to crisp `arrive` hits via variety-aware `_pick_low_sub_swap()`, and add `swapped_indices` guard.
  3. **Review catch on `transcribe_words.py` & `pipeline.py`:** Scoped STT watchdog strictly to `download_model()` (avoids killing slow cold CPU load) and added `assets/**/*.receipt.json` + non-receipt file `(size, mtime_ns)` stats to `_sources_cache_key()`.
- **Verified & DO NOT:**
  - **Live proof (`run_autotune_live_proof.py` on deliberately failing bass-clash 20s mix with `narration.wav` + `bgm_tension` + `impact_1/2` + `amb_wind_low`):** **`EXIT: 0`, `ok: true`, `converged_round: 2` (`40s` total cold-start)** — Round 1 (`verify_bad=1, low_end=7.0, sync=8.2, variety=8.29, audibility=7.67`) -> 4 auto-fixes + `12` timeline fields synced -> **Round 2 (`verify_ok: true, verify_bad: 0, critique: PASS`, ALL 11 axes = `10.0`, `lowend_count: 0`!)**.
  - Verified: `py_compile`, `test_entry49_speed_quality.py` (`4/4 PASS`), `evals/run_evals.py`, full `unittest discover -s tests`, and `smoke_test_e2e.py`.
  - *Honest caveats:* `transcribe_words.py`'s watchdog was syntax/logic-verified (not triggered against a live throttled HuggingFace CDN stall); Pillar 3's 5 security/copyright/cache/chart items (`capture_pdf_proof.py` redirect SSRF, `sources.py:313` PD fallback, `common.py` audio `tool_hash`, `finalize` `--release` check, `drawLineChart` tuple ticks) remain separate next work; a stopwatch-timed real 60s `india-china-v4` rebuild is still needed to measure end-to-end wall-clock drop.
  - **DO NOT** weaken `critique.py`, `verify.py`, or `publish.py`, **DO NOT** pass `--reuse-sources` for final `APPROVED` releases, **DO NOT** leave `mix.py` `max_dur` shorter than `peak_ms` on `anchor="peak"` cues, and **DO NOT** guess regexes against `critique.py` prose when `--json` + `masking.py` APIs exist.


---

## 50. 4-Point Smart Anti-Bypass Lockdown (`require_shot_plan_audit: true`, Key-Aware Jev Gate, `DRAFT_UNSCREENED` Lock & `preview-sound -> autotune_sfx.py`)

- **Problem kya aa rhi thi (honest post-Entry-#49 audit):**
  1. `production_rules.json` still had `"require_shot_plan_audit": false`, so default `pipeline.py run` only warned when `shot_plan_audit.json` was skipped or `DISPUTED` shots had trivial/missing `override_reason`.
  2. `studio/editorial.py` only warned when a photo/video receipt omitted `"jev"` entirely (even when `TYPESAFE_API_KEY` was configured), and `media_hub.py` labeled losing Best-of-4 candidates `"GREY_ZONE"` (`4up_runner_up`), letting an agent pick a rejected runner-up without individual Jev screening.
  3. `--allow-unscreened-media` only printed a `WARN` without locking `audit.json["status"]` out of `publish.py` `APPROVED` signing.
  4. `pipeline.py preview-sound` and `SKILL.md` still ran/recommended raw `timeline_to_cues.py` instead of `scripts/autotune_sfx.py`, and `autotune_sfx.py` still parsed `speech:` prose with regex instead of calling `masking.masked_cues()` directly.
- **Kya kiya:**
  - **`production_rules.json`:** Flipped `"require_shot_plan_audit": true` (default ON — intentionally updates `tool_hash()`). Creative choices (`genre_video_targets` soft warnings, SFX placement taste) stay completely unblocked.
  - **`pipeline.py`:** Enforced `len(override_reason.strip()) >= 15` on every `DISPUTED` shot; tracked `self.used_unscreened_media` and stamped **`"DRAFT_UNSCREENED"`** (takes precedence over `"DRAFT_REUSED_SOURCES"` — locked out of `publish.py` `APPROVED` signing!); wired **`preview-sound`** directly to **`scripts/autotune_sfx.py --max-rounds 2 --voice-depth normal --ceiling-db -1.5`**.
  - **`studio/editorial.py` & `scripts/media_hub.py`:** Always hard-block `RUNNER_UP_UNSCREENED` / `4up_runner_up` (renamed losing Best-of-4 runner-ups from `GREY_ZONE` -> `RUNNER_UP_UNSCREENED`). Made missing `"jev"` / `no_api_key` / `no_jev_data` / `bypassed` **key-aware**: **hard-block when `TYPESAFE_API_KEY` is configured**, clean offline `WARN` when unset (preserves free/offline & CI workflows!).
  - **`scripts/autotune_sfx.py`:** Added direct `masking.masked_cues()` call inside `analyze_mix()` (`speech_masked` list) so speech masking trims use real API output (zero prose regex when `speech_masked` is present).
  - **`SKILL.md`:** Replaced raw `preview-sound` guidance with mandatory `autotune_sfx.py`-backed `pipeline.py preview-sound` rule.
  - **`tests/fixture.py` & `tests/test_entry50_lockdown.py` (new):** Added minimal synthetic `shot_plan.json` + `shot_plan_audit.json` to `fixture.py` and 5 targeted unit tests covering every new lock.
- **Kyun kiya:**
  - Moves zero-excuse process/safety rules from "polite `SKILL.md` suggestions" into enforceable code laws while keeping free/offline runs and genuine creative choices (`SFX` taste, video % in history/law docs, legitimate `>= 15`-char `override_reason`) completely unrestricted.
- **Iteration Trail:**
  1. Initial parallel `py_compile` + `evals/run_evals.py` hit a transient Windows `[WinError 5]` `.pyc` lock on `autotune_sfx.pyc`; re-ran `py_compile` sequentially.
  2. Initial `test_entry50_lockdown.py` offline case #3 passed the key-aware Jev warning then raised `FileNotFoundError: editorial.json` inside `coverage()` -> added minimal `editorial.json` + `storyboard_spine.json` in temp dir.
- **Verified & DO NOT:**
  - Verified: `py_compile`, `evals/run_evals.py` (`100/100`), `smoke_test_e2e.py` (`8/8 PASS`), `test_entry50_lockdown.py` (`5/5 PASS`), full `unittest discover -s tests` (`52/53` pass — only pre-existing `test_protected_publication` missing `openssl` on Windows `PATH`).
  - *Honest remaining notes:* `balance` inside `autotune_sfx.py` still reads `critique.py` prose (since `critique.py --json` omits raw `balance_db`), `LOW_SUB_SWAP_POOL` intentionally stays tasteful (`stamp_thud`, `wood_knocks`), and creative SFX/visual taste stays with the editor AI.
  - **DO NOT** flip `require_shot_plan_audit` back to `false`, **DO NOT** allow `DRAFT_UNSCREENED` or `DRAFT_REUSED_SOURCES` through `publish.verify()`, and **DO NOT** hide `4up_runner_up` candidates behind `"GREY_ZONE"`.
