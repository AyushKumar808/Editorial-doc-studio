# Local Reusable Asset Library DB (`editorial-doc-studio`)

> **Last Updated:** `2026-12-22` · **Catalog JSON:** `library/catalog.json` · **CLI:** `scripts/library_db.py`
> **Rule #1 (Strict):** Check this DB FIRST before downloading ANY BGM/SFX. If it exists (`library_db.py has <id>` → exit 0), **DO NOT download again**. If genuinely missing, download a commercial-safe asset (`PD` / `CC0` / `CC BY 4.0` / `Mixkit Free`) and immediately register it via `library_db.py add` (Main Director ONLY writes to DB!). Topic-specific images/videos/screenshots stay inside `projects/<slug>/assets/`.

## 1. Background Music (`library/bgm/` — `db:<id>`)

| ID | Title / Artist | Dur | Mood | Gain | What It Is & When To Use | License |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- |
| `db:bgm_somber` | **Anguish** (Kevin MacLeod (incompetech.com)) | 239.1s | somber, tragic, serious, human-cost, dark-history | `0.35` | Slow emotional somber orchestral/ambient documentary underscore. **Use:** Prologue hooks with tragedy/mistakes, famine/crisis history, human cost chapters, reflective narration. | CC BY 4.0 |
| `db:bgm_tension` | **Crypto** (Kevin MacLeod (incompetech.com)) | 204.07s | tension, mystery, suspense, investigation, bureaucracy, crisis | `0.35` | Pulsing investigative tension bed with subtle rhythmic suspense. **Use:** Economic crises, scandals, red tape/License Raj, debt buildup, secret operations, exposing myths. | CC BY 4.0 |
| `db:bgm_rising` | **Ascending the Vale** (Kevin MacLeod (incompetech.com)) | 247.64s | rising, hopeful, reform, growth, data-reveal, turnaround | `0.34` | Warm steadily building cinematic score with forward momentum. **Use:** Turning points, reforms, boom/growth stories, modern city reveals, scoreboard data comparisons. | CC BY 4.0 |
| `db:bgm_drive` | **The Complex** (Kevin MacLeod (incompetech.com)) | 267.76s | drive, industrial, momentum, systems, explainer, fast | `0.32` | Driving rhythmic percussive-electronic explainer score with crisp forward pace. **Use:** Explaining complex systems, manufacturing scale, infrastructure speed, rapid stats/comparisons. | CC BY 4.0 |
| `db:bgm_finale` | **Reawakening** (Kevin MacLeod (incompetech.com)) | 214.07s | finale, inspiring, conclusion, future, thoughtful | `0.38` | Reflective, hopeful cinematic finale music that resolves smoothly. **Use:** Recap timelines, core thesis lessons, future outlook, closing question end cards. | CC BY 4.0 |

## 2. Sound Effects (`library/sfx/` — `sfx_dir: "db:sfx"`)

| ID | Dur | Tags | Gain / MaxDur | What It Is | When To Use |
| :--- | :---: | :--- | :---: | :--- | :--- |
| `impact_1` | 4.06s | impact, boom, slam, hit, stamp | `0.44` / `0.9s` | Punchy deep cinematic thud / mid-heavy impact hit. | Headline slams, stamp drops (PENDING / 80 APPROVALS), key number pops, year reveals. |
| `impact_2` | 7.93s | impact, sub, deep, trailer, dramatic | `0.46` / `1.4s` | Deep resonant trailer boom with dramatic tail. | Opening frame 0.00s, chapter titles, major tragedy/crisis reveals, closing thesis drop. |
| `impact_3` | 4.87s | impact, hard-slam, stamp, verdict | `0.52` / `1.0s` | Hard crisp verdict slam / rubber-stamp thump. | Hard stamp hits (CLOSED, NOT THE SAME START, NEAR DEFAULT, PROOF., 5.6x GAP). |
| `whoosh_1` | 2.32s | whoosh, transition, air, cut | `0.42` / `0.8s` | Smooth medium cinematic air whoosh transition. | Chapter switches, fast cuts between contrasting scenes, map pan-ins. |
| `whoosh_2` | 1.33s | whoosh, fast, whip, cut | `0.4` / `0.65s` | Tight snappy fast-cut whip whoosh. | Quick 1.5–2.5s hook cuts, split-screen entries, side-by-side flips. |
| `whoosh_3` | 1.1s | whoosh, short, swipe, map | `0.4` / `0.65s` | Compact crisp wind swipe. | Timeline jumps, rapid photo card slides, animated flight arc launches. |
| `swoosh_1` | 0.78s | swoosh, ui, card, light | `0.4` / `0.6s` | Light tight UI/card swoosh. | Subtle pop-in cards, rankings strip items, lightweight blueprint/label reveals. |
| `paper_1` | 1.09s | paper, page-turn, archive, document | `0.48` / `0.8s` | Clean archival paper slide / document page turn. | Opening paper plates, Polaroid photo placements, dossier/screenshot card flips. |
| `paper_2` | 0.45s | paper, tear, rip, wipe | `0.58` / `0.9s` | Crisp fast paper rip / tear sound. | Diagonal torn-paper wipe transitions (`drawPaperTearWipe` before→after city/era reveals). |
| `shutter_1` | 0.63s | shutter, camera, photo, archive | `0.48` / `0.5s` | Classic mechanical DSLR / archival camera shutter click. | Archival portrait drops (`drawPhotoPrint`), freeze-frames, evidence pop-ins. |
| `shutter_2` | 0.35s | shutter, snap, screenshot, evidence | `0.5` / `0.5s` | Sharp quick camera snap. | Live Wikipedia/IMF screenshot reveals (`drawScreenshotSpotlight`), fast photo pairs. |
| `riser_1` | 2.57s | riser, build, tension, reveal | `0.32` / `1.8s` | Short rising tension swell leading into a drop. | 1.5–2.0s right BEFORE main title cards, big turning points, or final question reveal. |
| `marker_1` | 1.87s | marker, highlight, pen, scribble | `0.42` / `0.8s` | Marker / felt-pen swipe across paper. | Yellow highlighter sweeps on screenshots, `drawMarkerStrip` reveals, chart annotations. |
| `coin_1` | 1.02s | coin, money, gold, gdp, economy | `0.4` / `0.8s` | Metallic coin / currency clink. | GDP/wealth stats, gold reserves, bailouts, salary/trade money comparisons. |
| `clock_1` | 23.01s | clock, tick, countdown, waiting, bureaucracy | `0.22` / `2.4s` | Steady mechanical clock ticking bed (trim with `max_dur`). | Countdown tension (2–3 weeks forex left), long delays, bureaucratic wait/License Raj. |
| `train_1` | 5.1s | train, rail, infrastructure, transport | `0.34` / `2.2s` | Short passing train / rail rumble ambiance. | High-speed rail, railway migration, infrastructure & supply-chain movement. |
| `typewriter_1` | 26.31s | typewriter, typing, archival, text, date | `0.24` / `1.6s` | Vintage mechanical typewriter clatter (trim with `max_dur`). | Historical dates typing in, archival dossiers, newspaper/report excerpts. |

## 3. Reusable Animation & Visual Helpers (`scripts/doc_engine.js`)

| Helper Function | What It Does | When To Use |
| :--- | :--- | :--- |
| `drawPlate` | Cached textured studio backdrops (`paper`, `ledger`, `slate`, `blueprint`, `charcoal`). | Every non-photo scene base plate. |
| `drawCover` | Aspect-safe cover-crop image drawer with zoom, panX/panY, CSS filters, blur, rounded radius. | Full-bleed landscapes, dark blurred backdrops behind foreground cards — never stretches faces. |
| `drawPhotoPrint` | Polaroid / archival print card with warm paper border, drop shadow, rotation tilt, masking tape. | ALL portrait photos & multi-photo stacks over a blurred backdrop. |
| `drawPaperTearWipe` | Deterministic jagged diagonal paper-tear wipe transitioning before-image to after-image. | Dramatic then-vs-now reveals (sync with `paper_2` rip SFX!). |
| `drawScreenshotSpotlight` | Live web proof screenshot inside rounded browser card with URL bar, yellow badge, slow zoom & multiply highlighter sweeps. | Every fact/stat proof shot from Wikipedia/IMF/World Bank (measure coords via `measure_highlights.py`!). |
| `drawArchivalTag` | Corner dark mono pill tag with colored left accent bar (safe letterSpacing measurement). | Date / location / archive labels (e.g., `CHINA · 1950s`, `SHENZHEN · TODAY`). |
| `drawMarkerStrip` | Skewed editorial highlighter tape strip wiping open left→right with bold display text. | Punchy short callouts (`5.3× GAP`, `THE WORLD'S FACTORY`, `KEY ↔ LOCK`). |
| `drawRubberStamp` | Oversized ink stamp slam (`1.9→0.94→1.0`) with optional high-contrast cream plaque backing. | Verdicts (`CLOSED`, `PENDING`, `HALF TRUTH`, `NEAR DEFAULT`). Sync with `impact_3` + `impactShake`! |
| `drawCinemaOverlay` | Radial vignette, optional amber film burn/light leak, and 16fps deterministic dust specks. | Call at the end of EVERY shot for cohesive 35mm documentary texture. |
| `drawCutFX` | Brief 0.14s warm cream optical screen flash synced to `CUT_TIMES`. | Fast editorial scene cuts and major chapter transitions. |
| `impactShake` | Decaying 0.28s XY micro-shake triggered on `HIT_TIMES`. | Rubber stamp slams and heavy trailer impact beats. |
| `drawDocSubtitle` | User-approved balanced 1–2 line dark-frosted rounded subtitle pill (`y: 930..1080` safe zone). | Every video (toggle off with `?nocap=1`). |
| `drawWorldMap` | Vector world/regional map renderer drawing Natural Earth + official DataMeet India outline cleanly ON TOP. | Geopolitics, borders, regional splits, economic tracks. |
| `drawGeoArc` | Animated curved route arc with glowing leading dot between `[lon, lat]` points. | Trade routes, airlifts, supply chains (`China+1`), national policy spread. |
| `drawCityPin` | Pulsing city pin marker with optional dark/gold backing label badge. | City/port/SEZ callouts on `drawWorldMap`. |
| `drawArchivalCard` | Clean shadowed dossier card with optional tilt, pin, and masking tape. | Comparison boxes, bullet breakdowns, myth quotes, timeline stats. |
| `drawIsoBar` | 3D isometric extruded bar chart block with floor shadow and top/bottom labels. | Side-by-side GDP, debt, job-count, or index comparisons. |
| `drawLineChart` | Animated multi-series line/area chart with grid ticks and live trailing value badges. | Time-series growth, debt jumps, population explosions. |
| `drawChapterCard` | Full-screen chapter opener over drifting desaturated photo or charcoal plate. | 3–5s openers between major documentary acts. |
| `drawHeader` | Consistent editorial mono kicker + bold display title header block. | Top-left header on chart/diagram/map slides. |
| `COLOR_GRADES / applyColorGrade / gradeFilter` | 4 cohesive documentary mood grades (`archival_history`, `crisis_tension`, `modern_india_data`, `editorial_night`) with faded shadow lift, split-tone wash, vignette, leak & cached 16fps film grain. | Apply `gradeFilter(mood)` to photos and `applyColorGrade(ctx, mood, t)` over full scenes so all archival/modern media share one cinema tone. |
| `drawFilmGrain` | Cached 256×256 deterministic monochrome film-grain pattern shifted at 16fps (ultra-fast on CPU). | Subtle organic 35mm texture on top of flat plates/photos. |
| `getBlurredImage / drawRackFocus` | WeakMap-cached half-res blurred image helper + smooth sharp↔blurred focus-pull crossfade (zero per-frame blur cost). | Backdrops behind cards/screenshots & cinematic rack-focus pulls (`focusAmount: 0..1`). |
| `evalCameraPath / clampCameraToFrame / kenBurns / timeRamp / withCamera / camLayer` | Unified deterministic `Camera2D` v2 rig: keyframed `x/y/zoom/tilt/focus` + `target: [tx, ty]` lookAt, rotation-safe edge clamping (`clamp: true`), handheld breathing, 1-line `kenBurns()` presets, `timeRamp()` slow-mo/speed-ramp curve, integrated `hitTimes` shake, and multi-layer parallax (`depth`). | Smooth A→B documentary camera moves, target zooms onto map cities/faces, Ken Burns stills, zero-black-edge clamps, and 2.5D depth stacks. |

## 4. Official Map Vectors (`assets/`)

| ID | File | What It Is | When To Use | License |
| :--- | :--- | :--- | :--- | :--- |
| `asia_geo` | `assets/asia_geo.js` | 177 Natural Earth 1:110m country polygons + official DataMeet India composite silhouette (4 rings, 508 pts). | ALL map scenes — India is always drawn ON TOP of neighbors for accurate respectful borders. | Natural Earth (Public Domain) + DataMeet India (CC BY 4.0) |

## Adding New Reusable Assets Later
```powershell
python "skills/editorial-doc-studio/scripts/library_db.py" add --type sfx --id bell_1 --file path\to\bell.mp3 --what "Crisp brass bell chime" --when "Correct fact or chapter chime" --license "Mixkit Sound Effects Free License" --tags bell,chime
```
