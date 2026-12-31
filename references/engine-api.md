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
> **Anchor contract:** `[TOP-LEFT]` means `(x, y)` is the box's top-left corner; `[CENTER]` means `(x, y)` is the center point.
- **`drawPlate(ctx, kind, W = 1920, H = 1080)`** — `kind`: `"paper" | "ledger" | "slate" | "blueprint" | (else charcoal)`
- **`drawCover(ctx, img, x, y, w, h, opts = {})`** — `[TOP-LEFT]` opts: `zoom=1, panX=0.5, panY=0.5, subjectBox?, headBias=-0.04, filter="none", alpha=1, radius=0` *(auto face-safe framing when `Jev` `subjectBox` passed!)*
- **`drawPhotoPrint(ctx, img, x, y, w, h, opts = {})`** — `[TOP-LEFT]` *(x, y is top-left, NOT center!)* opts: `angle=0, border=16, zoom=1.04, panX=0.5, panY=0.25, subjectBox?, headBias=-0.04, filter="contrast(1.08) sepia(0.16)", tape=true, paper="#F5EFE3", alpha=1`
- **`drawVideoCover(ctx, frames, t, shotStart, x, y, w, h, opts = {})`** — `[TOP-LEFT]` deterministic pre-extracted frame sequence player (`fps=24, loop=false, vintageFrame=false, pad=14, zoom=1, filter=""`)
- **`drawPaperTearWipe(ctx, imgBefore, imgAfter, p, W = 1920, H = 1080, opts = {})`** — opts: `{ before, after }`
- **`drawScreenshotSpotlight(ctx, stage, img, t, start, end, cropRect, highlights, opts = {})`** — `cropRect=[sx,sy,sw,sh]`; `highlights=[{t0,t1,x,y,w,h,color?,border?,borderWidth?,radius?}]` *(clean borderless soft yellow `rgba(255,226,82,0.62)` multiply sweep; `border` draws only if passed as explicit CSS color string)*; opts: `urlLabel="source.org", badge="VERIFIED SOURCE", tilt=-0.01, paperTint=true, paperColor=PAL.docWhite, bgBlur=8, bgGrade="editorial_clean", dimOthers=0`
- **`drawDeclassifiedDoc(ctx, stage, img, t, start, end, cropRect, highlights, opts = {})`** — investigative desk card (aged folder backing, masking tape, 3D shadow, multiply highlighter sweeps, optional peeling `redactionBars[]`); opts: `stamp="OFFICIAL RECORD", sourceLabel="PUBLIC ARCHIVE", tilt=-0.022, paper="#EFE5CE", bgBlur=10`
- **`withMotionBlur(ctx, t, start, end, drawFn, opts = {})`** — deterministic 5-tap shutter blur ONLY inside active `[start, end]` slam/entry window (`taps=5, shutter=0.022`; zero cost when settled!)
- **`drawWhipTransition(ctx, drawA, drawB, p, opts = {})`** — directional whip-pan smear (`dir="left"|"right"|"up"|"down", taps=4, smear=96`)
- **`drawZoomThrough(ctx, drawA, drawB, p, opts = {})`** — camera dive match-cut into `[focusX, focusY]` (`maxScale=2.6, startScale=0.65`)
- **`drawContinuousMapShot(ctx, stage, geoData, stops, t, opts = {})`** — single smooth multi-country camera flight (`stops:[{t, lon, lat, scale, label?, iso?, color?, arcFrom?, pinColor?}]`; `DataMeet India` always ON TOP)

## Typography, Cards, Stamps & Subtitles
- **`drawHeader(stage, kicker, title, opts = {})`** — `[TOP-LEFT]` opts: `dark=true, alpha=1, x=96, y=78, kickerColor=PAL.goldBright, maxWidth=1400`
- **`drawArchivalTag(stage, text, x, y, alpha = 1, accent = PAL.china)`** — `[TOP-LEFT]`
- **`drawMarkerStrip(stage, text, x, y, progress, opts = {})`** — `[TOP-LEFT]` (or `align: "center"|"right"`) opts: `size=54, bg=PAL.goldBright, color=PAL.ink, family=FONT.display, weight=800, align="left", padX=22, padY=10, skew=-0.05, maxWidth=1400, alpha=1`
- **`drawRubberStamp(stage, text, x, y, hitProgress, opts = {})`** — `[CENTER]` opts: `color=PAL.china, angle=-0.10, size=48, backing=false` *(never `PAL.goldBright` when `backing:true`!)*
- **`drawArchivalCard(ctx, x, y, w, h, opts = {})`** — `[TOP-LEFT]` opts: `bg="#FAF6EE", border="rgba(23,26,31,0.16)", angle=0, shadow=0.34, tape=false, pin=null, alpha=1`
- **`drawChapterCard(stage, kicker, title, sub, p, opts = {})`** — opts: `dark=true, accent=PAL.goldBright, bgImg=null`
- **`drawDocSubtitle(stage, t, cues, opts = {})`** — opts: `size=28, maxWidth=1360, maxLines=3, wordHighlight=true, highlightColor=PAL.goldBright, spokenColor, upcomingColor, highlightBg=null, bg` *(uses exact `cue.words[]` if present, else length-weighted sweep; Devanagari-safe; `y: 930..1080` safe zone)*

## Kinetic Documentary Widgets
- **`drawCounter(stage, value, x, y, progress, opts = {})`** — `[CENTER]` (when `align:"center"`) rolling number counter (`{ current, formatted }`); opts: `from=0, prefix="", suffix="", decimals=0, locale="en-US"|"en-IN", fmt, size=118, weight=700, color, align="center", ease="eo", label, delta, deltaColor, deltaBg, source, dark=true, bar=false, barColor, barWidth=220`
- **`drawTimelineRail(stage, x, y, w, events, progress, opts = {})`** — `[LEFT-CENTER]` (`y` is rail centerline!) `events=[{year,title,sub?,color?,highlight?,pos?}]`; opts: `dark=true, activeColor=PAL.goldBright, alternate=true, titleSize=23, yearSize=30, subSize=17, t=0, pulseActive=true, maxLabelWidth`
- **`drawCalloutCircle(ctx, cx, cy, rx, ry, progress, opts = {})`** — `[CENTER]` hand-drawn Vox loop/underline; opts: `mode="circle"|"underline", color=PAL.accentA, width=6, seed=17, wobble=6, passes=1, angle=-0.05, alpha=1, glow=false`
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
