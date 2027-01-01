# Editorial Documentary Visual DNA (Pilot v2 Standard)

**Single Source of Truth** for aesthetic, pacing thresholds, framing, safe zone, and hard visual guardrails (Vox × Johnny Harris × Dhruv Rathee × Nitish Rajput × ColdFusion). Function signatures live in [engine-api.md](engine-api.md).

## 1. Palette (Max 2 Hero Accents All Film — Pick To Fit Topic!)
- **Default Hero Accent A (`PAL.accentA`):** Vermilion `#C8322D` / Dark `#8F1F1B` / Glow `#E85A4F`
- **Default Hero Accent B (`PAL.accentB`):** Deep Saffron `#D97706` / Dark `#9A4F04` (+ Teal `#0E7C7B` `PAL.accentTeal` for institutions/neutral data)
- **Proof Highlight:** Marker Gold `#FFDA36` / `#F2B705` (active emphasis only)
- **Tactile Plates & Zero-Box Surfaces (rotate per act — NEVER repeat one flat dark UI or blue grid!):**
  - *Light Editorial (default proofs, dossiers, charts, maps):* textured ivory `drawIvoryBackdrop()` (`#F5F0E3` → `#E7DEC8`), `paper` (`#F2ECE0`), `ledger` (`#F6F3EC`), parchment map (`#D3DFE5`/`#E8DEC8`).
  - *Dark Cinema (real B-roll/photo heroes & rare silence cards):* dark-graded `videoId`/`bgImg` under `drawBareTitle()`, neutral matte charcoal (`#121417`–`#181B21`), `editorial_dark` atlas (`#1A1F26`/`#262B33`). *(Legacy `slate`/`blueprint` blue grids are discouraged for new documentary films.)*

## 2. Typography (Bundled OFL Variable Fonts — `vendor/fonts/`)
- Display / Numbers / Stamps: `"Oswald"` (`200–700`, Hindi fallback `"Noto Sans Devanagari"`)
- Editorial Serif / Quotes: `"Georgia"` (regular & *italic*, Devanagari fallback)
- Sans / Subtitles (Hindi-safe): `"Inter", "Noto Sans Devanagari"` (zero extra `letterSpacing` on Devanagari!)
- Dates / Kickers / URLs / Sources: `"JetBrains Mono"` (tabular, tracked uppercase)

## 2B. 6-Style Unified Channel System (Zero-Box Standard — Light & Dark)
> Rotate styles to match the spoken beat. **Hard invariant:** Zero fake browser bars, zero macOS dots, zero floating black boxes around map pins, zero rounded dark pills for lower-thirds, chapter bugs, or subtitles.
1. **Full-Bleed Hero Title (`drawBareTitle` w/ `videoId`/`bgImg`):** *~90% of hero titles* — desaturated dark-graded real photo or moving `.mp4` B-roll + centered/left Oswald headline + hairline rule.
2. **Rare Silence / Chapter Break (`drawBareTitle` w/ `silenceCard: true`):** *Max `1–2×` per 10-min film (`2–3s` hold)* — matte charcoal `#121417` for dramatic pauses or act breaks only.
3. **Style 4 Split Dossier (`drawSplitDossier`):** Warm ivory paper, crisp B&W archival portrait/video (`subjectBox` face-safe), macro `proofImg` strip with yellow highlight, bare big stats strip.
4. **Macro-Zoom Editorial Proof (`drawEditorialProof`):** Frameless paper excerpt, camera dives onto the active sentence, dimmed context, soft yellow multiply sweep, bare corner citation.
5. **Parchment / Dark Atlas (`drawContinuousMapShot`):** Default `theme: "parchment"` (warm ocean, beige land, crisp ink borders, `pinBg: null`, leader lines); `"editorial_dark"` for night geopolitics.
6. **Print Data Graphics (`drawFlatBarChart` & `drawLineChart` w/ `printStyle: true`):** Economist/FT flat 2D bars + direct-label curves with `turningPoints[]` pins & gradient fills (never 3D `drawIsoBar` clip-art).

### Topic Cheat Sheet (Soft Targets — Override Freely If Script Demands!)
| `genre` | Recommended Mix |
| :--- | :--- |
| `documentary` *(default)* | Full-bleed B-roll/photo titles, Style 4 dossiers, parchment maps, macro proofs, flat print charts |
| `geopolitics` | `editorial_dark` & parchment maps, full-bleed B-roll, `drawEditorialProof`, restrained `1–2` silence breaks |
| `history_archive` | Heavy ivory `drawSplitDossier`, B&W Ken Burns + `drawMinimalLowerThird`, `drawDeclassifiedDoc`, serif quotes |
| `economy_data` | `drawLineChart` (`turningPoints`), `drawFlatBarChart`, `drawCounter`, crisp full-bleed industrial B-roll |

## 3. Aspect-Safe Media Framing
- **Portrait photos (`ratio < 1.1`):** Never stretch full-bleed `16:9` — frame in `drawSplitDossier(...)` (preferred) or `drawPhotoPrint(...)` over a softly blurred desaturated backdrop.
- **Landscape photos (`ratio >= 1.25`):** Full-bleed `drawCover(...)` + gentle Ken Burns (`1.04 → 1.18`); history `grayscale(1) contrast(1.24) sepia(0.14)` / modern `contrast(1.15) saturate(1.12)` (or `gradeFilter(mood)`).
- **Live screenshots (`1920×1200`):** Prefer **`drawEditorialProof(...)`** (frameless ivory excerpt, macro zoom locked on active line, dimmed context, soft yellow multiply sweep, **zero browser bar**). Legacy `drawScreenshotSpotlight(...)` is retained for backward compatibility only.

## 4. Pacing & Restraint Targets (SSOT — Enforced by `check_pacing.py`)

| Metric | `hook` (`0:00–1:00` true trailer) | `body` (story, data, standalone middle clips) |
| :--- | :---: | :---: |
| Avg cut (full screen switch) | `2.2–4.5s` (`min 1.5s`, `max 7.5s`) | `4.8–8.0s` (`min 2.8s`, `max 11.5s`) |
| Internal micro-beats | `1.5–2.5s` | `2.5–3.5s` (keep frame stable!) |
| Proof screenshot hold | `≥ 2.5s` | `≥ 5.0–8.5s` (3s+ read time) |
| SFX hits / min | `14–26/m` | `7–15/m` |
| Optical flashes (`flash: true`) | `≤ 18/m` | `≤ 4.5/m` |
| Camera shakes (`shake: true`) | `≤ 10/m` | `≤ 3.5/m` |
| Real media density | `≥ 10/m` | `≥ 6/m` |

- **1 Spoken Thought = 1 Main Frame:** Keep frames alive via micro-beats (bar grows, highlights, reveals); default `flash: false`; no 3+ identical consecutive `layout`s.
- **Rotate transitions:** diagonal torn-paper wipe (`before → after`), warm optical flash (major shifts only), shutter snap (portraits), smooth map zoom, dip-to-charcoal (chapter breaks).
- Finish every shot with `drawCinemaOverlay(ctx, t, dark, leakStrength)` (or `applyColorGrade` with grain/vignette).

## 5. Subtitles & Safe Area
- Reserve `y: 930..1080` strictly for `drawDocSubtitle(...)` (`28px`, default `variant: "scrim"` feathered bottom gradient — zero chunky rounded pill! Set `dark: false` on light ivory scenes if desired; `?nocap=1` disables).
- Minimalist `chapterBug` sits in the top-right corner (hairline + tracked mono label + numeral; set `window.CHAPTER_BUG_DARK = false` on bright paper chapters).
- Keep titles, stamps, map pins, citations, and source tags inside `x: 96..1824, y: 72..905`.

## 6. Hard Technical Guardrails
- **Rubber stamp contrast:** `drawRubberStamp(..., { backing: true })` uses a light cream plaque — **never** pass `PAL.goldBright`; use `PAL.china`, `PAL.ink`, or `PAL.emerald`.
- **Cached blur only:** Never use per-frame `ctx.filter = "blur(...)"` (collapses CPU Chromium FPS) — use `getBlurredImage()` / `drawRackFocus()`.
- **Heavy shake zoom margin:** On full-bleed shots with `hitTimes` shake (`±14px`), keep `zoom ≥ 1.04`.
- **Highlighter coords:** Never guess — run `measure_highlights.py` and verify on `qa_sheet_*.jpg`.
- **Official geography:** Always draw `DataMeet India` composite silhouette (`asia_geo.js`) ON TOP of neighbors.
- **Human-grade anti-AI polish:** Never print license/vendor labels on screen (`PIXABAY`, `CC0`, `PD UNCREDITED`, `1080P B-ROLL` — keep credits in `CREDITS.txt`, use clean editorial context like `"CHINA · MODERN LOGISTICS"`). Vary typography/layouts instead of repeating marker strips + rotated Polaroids on every beat; annotate charts with key turning-point pins (`1978`, `1991`, `2001`); run subtle room/vinyl ambience from `0s` where fitting and consider `0.2–0.3s` audio J-cuts across hard picture cuts.
- **Anti-lazy editorial laws (enforced by `jev_gate.py` + `editorial.py`):**
  1. **Verification receipts ≠ screen visuals:** Do NOT spam Wikipedia screenshots to farm the `6%` pixel gate (`max_proof_screen_fraction`: `25%` default docs, up to `40%` `investigation`/`law`/`scam`).
  2. **Never disguise wrong-country or weak-scale B-roll:** If a clip is Vietnam/Da-Nang for a China beat, or a cardboard box taping machine for `"world's largest factory"`, **replace it** — never slap a vague label like `"MODERN EXPORT TERMINAL"` on it.
  3. **Always run `shot_plan.json` → `jev_gate.py audit-plan` & keep Jev ON:** Never pass `--no-jev` or bypass `fetch_licensed_video.py` / `media_hub.py` with scratch scripts (`BYPASSED_NO_JEV` is hard-blocked by `pipeline.py`). When `PIXABAY_API_KEY` is active, always search Pixabay for modern photos/1080p video instead of stalling on Wikimedia/LOC.
- **Per-project quirks:** Put crop/zoom/mislabel notes (wipers, railings, mislabeled buildings) in `projects/<slug>/NOTES.md` (or manifest `note`), never here.
