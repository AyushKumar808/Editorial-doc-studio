# `doc_engine.js` API Cheatsheet

> Import from `"/skill/scripts/doc_engine.js"` (plus math/easing from `"/skill/vendor/motion.js"` and `GEO_DATA` from `"/skill/assets/asia_geo.js"`).
> **Do NOT read** full `scripts/doc_engine.js` or `assets/asia_geo.js` (111 KB) unless editing the engine itself.
> Pure deterministic functions of `t` — zero `Math.random()` / `Date.now()`.

## Constants & Time Helpers
- **`PAL`**: `accentA`, `accentADark`, `accentAGlow`, `accentB`, `accentBDark`, `accentTeal`, `gold`, `goldBright`, `emerald`, `paper`, `paperWarm`, `ledger`, `docWhite`, `ink`, `muted`, `paperMuted`, `white` *(legacy aliases `china*`/`india*` still exist)*
- **`FONT`**: `display` (`Oswald` / `Noto Sans Devanagari`), `heavy` (`Oswald`), `serif` (`Georgia`), `sans` (`Inter` / `Noto Sans Devanagari`), `mono` (`JetBrains Mono`)
- **`loadEditorialFonts(opts = {})`** → loads all 4 bundled OFL variable fonts from `vendor/fonts/` (auto-called by `loadImages()` & `templates/index.html`; opts: `baseUrl`, `force`, `strict`)
- **`COLOR_GRADES`**: `editorial_clean` *(alias of `modern_india_data`)*, `archival_history`, `crisis_tension`, `editorial_night`
- **`prog(t, s, e)`** → `[0..1]`; **`eo(x)`** easeOutCubic; **`eio(x)`** easeInOutCubic
- **`loadImages(map)`** → `Promise<{ [id]: HTMLImageElement }>` *(also awaits `loadEditorialFonts()`)*

## Color Grading, Blur & Film Polish
- **`gradeFilter(gradeName, extraFilter = "")`** → CSS filter string
- **`applyColorGrade(ctx, gradeName = "editorial_clean", t = 0, opts = {})`** — opts: `W=1920, H=1080, intensity=1.0, grain, leak, vignette`
- **`drawFilmGrain(ctx, t, alpha = 0.07, W = 1920, H = 1080)`** — cached 256×256 tile shifted at 16fps
- **`getBlurredImage(img, radius = 10)`** → WeakMap-cached half-res canvas (use instead of live `ctx.filter`)
- **`drawRackFocus(ctx, img, x, y, w, h, focusAmount = 1, opts = {})`** — opts: `blurRadius=10, zoom=1, panX=0.5, panY=0.5, filter="none", alpha=1, radius=0`
- **`drawCinemaOverlay(ctx, t, dark = true, leak = 0, W = 1920, H = 1080)`** — vignette + leak + 16fps dust
- **`drawCutFX(ctx, t, cutTimes, W = 1920, H = 1080)`** — 0.14s warm cut flash
- **`impactShake(t, hitTimes, amp = 14)`** → `[dx, dy]` (0.28s decay)

## Camera2D Rig v2
- **`clampCameraToFrame(cam, W = 1920, H = 1080)`** → rotation-safe clamped cam
- **`evalCameraPath(t, keyframes, opts = {})`** — kf: `{ t, x, y, target?: [tx,ty], zoom=1, tilt=0, focus=1, ease?: "linear"|"eo"|"ei"|"eio"|"soft" }`; opts: `W, H, breath=0, seed=19, breathSpeed=0.38, clamp`
- **`kenBurns(t, start, end, preset = "zoom_in", opts = {})`** — presets: `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `pan_up`, `pan_down`, `push_tl`, `push_tr`, `push_bl`, `push_br`; opts: `strength=1, W, H, ease="soft", breath=0.35, seed=19, clamp=true`
- **`timeRamp(t, start, end, mode = "slow_mid")`** — modes: `linear`, `fast_in`, `fast_out`, `ease_hold`, `slow_mid`, or `[{u, speed}]`
- **`camLayer(cam, depth = 1.0)`** → parallax-scaled cam
- **`withCamera(ctx, cam, drawFn, opts = {})`** — opts: `W, H, pivotX, pivotY, depth, shakeX=0, shakeY=0, t, hitTimes, shakeAmp=14` (`try/finally` safe)

## Plates, Media & Transitions
- **`drawPlate(ctx, kind, W = 1920, H = 1080)`** — `kind`: `"paper" | "ledger" | "slate" | "blueprint" | (else charcoal)`
- **`drawCover(ctx, img, x, y, w, h, opts = {})`** — opts: `zoom=1, panX=0.5, panY=0.5, filter="none", alpha=1, radius=0`
- **`drawPhotoPrint(ctx, img, x, y, w, h, opts = {})`** — opts: `angle=0, border=16, zoom=1.04, panX=0.5, panY=0.25, filter="contrast(1.08) sepia(0.16)", tape=true, paper="#F5EFE3", alpha=1`
- **`drawPaperTearWipe(ctx, imgBefore, imgAfter, p, W = 1920, H = 1080, opts = {})`** — opts: `{ before, after }`
- **`drawScreenshotSpotlight(ctx, stage, img, t, start, end, cropRect, highlights, opts = {})`** — `cropRect=[sx,sy,sw,sh]`; `highlights=[{t0,t1,x,y,w,h,color?,border?,borderWidth?,radius?}]` *(clean borderless soft yellow `rgba(255,226,82,0.62)` multiply sweep; `border` draws only if passed as explicit CSS color string)*; opts: `urlLabel="source.org", badge="VERIFIED SOURCE", tilt=-0.01, paperTint=true, paperColor=PAL.docWhite, bgBlur=8, bgGrade="editorial_clean", dimOthers=0`

## Typography, Cards, Stamps & Subtitles
- **`drawHeader(stage, kicker, title, opts = {})`** — opts: `dark=true, alpha=1, x=96, y=78, kickerColor=PAL.goldBright, maxWidth=1400`
- **`drawArchivalTag(stage, text, x, y, alpha = 1, accent = PAL.china)`**
- **`drawMarkerStrip(stage, text, x, y, progress, opts = {})`** — opts: `size=54, bg=PAL.goldBright, color=PAL.ink, family=FONT.display, weight=800, align="left", padX=22, padY=10, skew=-0.05, maxWidth=1400, alpha=1`
- **`drawRubberStamp(stage, text, x, y, hitProgress, opts = {})`** — opts: `color=PAL.china, angle=-0.10, size=48, backing=false` *(never `PAL.goldBright` when `backing:true`!)*
- **`drawArchivalCard(ctx, x, y, w, h, opts = {})`** — opts: `bg="#FAF6EE", border="rgba(23,26,31,0.16)", angle=0, shadow=0.34, tape=false, pin=null, alpha=1`
- **`drawChapterCard(stage, kicker, title, sub, p, opts = {})`** — opts: `dark=true, accent=PAL.goldBright, bgImg=null`
- **`drawDocSubtitle(stage, t, cues, opts = {})`** — opts: `size=28, maxWidth=1360, maxLines=3, wordHighlight=true, highlightColor=PAL.goldBright, spokenColor, upcomingColor, highlightBg=null, bg` *(uses exact `cue.words[]` if present, else length-weighted sweep; Devanagari-safe; `y: 930..1080` safe zone)*

## Kinetic Documentary Widgets
- **`drawCounter(stage, value, x, y, progress, opts = {})`** — rolling number counter (`{ current, formatted }`); opts: `from=0, prefix="", suffix="", decimals=0, locale="en-US"|"en-IN", fmt, size=118, weight=700, color, align="center", ease="eo", label, delta, deltaColor, deltaBg, source, dark=true, bar=false, barColor, barWidth=220`
- **`drawTimelineRail(stage, x, y, w, events, progress, opts = {})`** — `events=[{year,title,sub?,color?,highlight?,pos?}]`; opts: `dark=true, activeColor=PAL.goldBright, alternate=true, titleSize=23, yearSize=30, subSize=17, t=0, pulseActive=true, maxLabelWidth`
- **`drawCalloutCircle(ctx, cx, cy, rx, ry, progress, opts = {})`** — hand-drawn Vox loop/underline; opts: `mode="circle"|"underline", color=PAL.accentA, width=6, seed=17, wobble=6, passes=1, angle=-0.05, alpha=1, glow=false`
- **`drawCalloutArrow(ctx, x0, y0, x1, y1, progress, opts = {})`** — hand-drawn curved arrow + chevron head; opts: `color=PAL.goldBright, width=5, bend=0.22, headSize=18, seed=23, wobble=3.5, dashed=false, stage, label, labelBg, labelColor, labelSize`
- **`drawLowerThird(stage, name, roleTitle, progress, opts = {})`** — editorial ID card safe above `y=930`; opts: `x=96, y=786, accent=PAL.accentA, dark=true, kicker, nameSize=36, roleSize=20, maxWidth=760, alpha=1, outP=0`
- **`drawCutoutParallax(ctx, stage, bgImg, cutoutImg, opts = {})`** — 3-layer 2.5D parallax (blurred bg → giant headline behind → cutout PNG in front); opts: `cam | (t,start,end,preset,strength), bgDepth=0.28, textDepth=0.58, fgDepth=1.12, bgBlur=6, bgScrim, bgPlate, headline, subHeadline, headlineSize=230, headlineY, fgHeight, fgOffsetX, fgOffsetY, fgShadow=true, grade, gradeIntensity, kicker`

## Maps, Charts & Icons
- **`makeGeoProj(lonC, latC, scale, cx, cy)`** → `(lon, lat) => [x, y]`
- **`drawWorldMap(ctx, geoData, proj, opts = {})`** — opts: `landFill="#203647", landStroke, landAlpha=0.72, highlight={}, paperMode=false, graticule=true` *(177 world countries; `CHN`/`IND` render neutral unless `highlight.{CHN,IND}` or legacy `chinaFill/chinaAlpha/indiaFill/indiaAlpha` passed; official India outline always ON TOP)*
- **`drawGeoArc(ctx, proj, a, b, p = 1, opts = {})`** — `a/b=[lon,lat]`; opts: `color=PAL.goldBright, width=4.5, bend=0.22`
- **`drawCityPin(stage, proj, lon, lat, label, opts = {})`** — opts: `color=PAL.goldBright, textColor=PAL.white, t=0, pulse=true, align="left", dx=14, dy=-6, size=20, alpha=1, bg=null`
- **`drawIsoBar(stage, x, baseY, w, d, h, topCol, leftCol, rightCol, labelTop = null, labelBot = null, opts = {})`** — opts: `alpha=1, topSize=42, textColor=PAL.ink, botSize=20, botColor=PAL.muted`
- **`drawLineChart(stage, rect, seriesList, xTicks, yTicks, progress, opts = {})`** — `rect={x,y,w,h}`; `seriesList=[{points:[[x,y],...], color, width=6, fill?, name?, fmt?, labelDy=-28}]`; opts: `dark=false, xMin=0, xMax=1, yMin=0, yMax=100, unitPrefix="", unitSuffix=""`
- **`drawFactoryIcon(ctx, x, y, sc, col, t = 0, active = true)`**

## Common `vendor/motion.js` Helpers
- `clamp(v, min=0, max=1)`, `lerp(a, b, t)`, `smoothstep(e0, e1, x)`, `createRng(seed)`, `noise2D(x, y, seed)` *(returns `[-1, 1]`)*, `withAlpha(hex, a)`, `Easing`, `TAU`

## Optional documentary motion

Import the functions you need from `/skill/scripts/story_motion.mjs`. Draw from absolute time and adapt the layout to `st.safe` and `st.isPortrait`. Keep the final information stable through the reading hold.

- `progress(t, from, to)` gives a clamped smooth reveal. Use `settle(t, start, frequency, damping)` only where a physical object can overshoot.
- Build `const trace = route([[x0,y0],[x1,y1],[x2,y2]])` once. `trace(u, ctx)` draws the distance travelled and returns the point and heading. Omit the context to position a marker.
- `bridgeBox(from, to, u)` carries a rectangle with x, y, w, h from a highlighted document cell to the same value on a chart.
- `bar(value, [min,max], [left,right], u)` returns zero, tip, x and width. All series need the same domain including zero.
- `camera(ctx, viewport, from, to, u, paint)` moves between two x, y, zoom views. Use a viewport with w and h. `project(point, lens)` uses camera x, y, z, focal, ox, oy and returns null behind the camera.
