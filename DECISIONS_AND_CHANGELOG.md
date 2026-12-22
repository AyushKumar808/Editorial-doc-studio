# LLM Critical Decisions, Fixes & Root-Cause Log (`DECISIONS_AND_CHANGELOG.md`)

> **MANDATORY READ FOR EVERY LLM / SUBAGENT BEFORE MODIFYING OR RUNNING `editorial-doc-studio`.**
> Every rule and script fix below exists because a **real failure happened during production**. Do NOT revert, bypass, or simplify any item here without reading **why** it exists.
>
> **STRICT UPDATE RULE (EVERY SKILL CHANGE MUST APPEND A NEW NUMBERED SECTION IN THIS EXACT ORDER):**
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
