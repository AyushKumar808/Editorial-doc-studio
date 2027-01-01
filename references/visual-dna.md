# Editorial Documentary Visual DNA (Pilot v2 Standard)

**Single Source of Truth** for aesthetic, pacing thresholds, framing, safe zone, and hard visual guardrails (Vox × Johnny Harris × Dhruv Rathee × Nitish Rajput × ColdFusion). Function signatures live in [engine-api.md](engine-api.md).

## 1. Palette (Max 2 Hero Accents All Film — Pick To Fit Topic!)
- **Default Hero Accent A (`PAL.accentA`):** Vermilion `#C8322D` / Dark `#8F1F1B` / Glow `#E85A4F`
- **Default Hero Accent B (`PAL.accentB`):** Deep Saffron `#D97706` / Dark `#9A4F04` (+ Teal `#0E7C7B` `PAL.accentTeal` for institutions/neutral data)
- **Proof Highlight:** Marker Gold `#FFDA36` / `#F2B705` (active emphasis only)
- **Tactile Plates (rotate per act — never one flat dark UI):** `paper` (`#F2ECE0`), `ledger` (`#F6F3EC`), `slate` (`#112432`), `charcoal` (`#181B21`), `blueprint` (`#10283D`), `steel` (`#151921`, *note: currently rendered via charcoal fallback in `drawPlate`*).

## 2. Typography (Bundled OFL Variable Fonts — `vendor/fonts/`)
- Display / Numbers / Stamps: `"Oswald"` (`200–700`, Hindi fallback `"Noto Sans Devanagari"`)
- Editorial Serif / Quotes: `"Georgia"` (regular & *italic*, Devanagari fallback)
- Sans / Subtitles (Hindi-safe): `"Inter", "Noto Sans Devanagari"` (zero extra `letterSpacing` on Devanagari!)
- Dates / Kickers / URLs / Sources: `"JetBrains Mono"` (tabular, tracked uppercase)

## 3. Aspect-Safe Media Framing
- **Portrait photos (`ratio < 1.1`):** Never stretch full-bleed `16:9` — frame in `drawPhotoPrint(...)` over a softly blurred desaturated backdrop.
- **Landscape photos (`ratio >= 1.25`):** Full-bleed `drawCover(...)` + gentle Ken Burns (`1.04 → 1.18`); history `grayscale(1) contrast(1.24) sepia(0.14)` / modern `contrast(1.15) saturate(1.12)` (or `gradeFilter(mood)`).
- **Live screenshots (`1920×1200`):** `drawScreenshotSpotlight(...)` (warm `#F6F2E8` paper wash, subtle tilt `±0.012 rad`, zoom `1.0 → 1.07`, **borderless soft yellow** `multiply` highlighter sweeps — Nitish Rajput / Vox editorial look, never harsh red borders; optional `dimOthers: 0.24` for spotlight focus).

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
- Reserve `y: 930..1080` strictly for `drawDocSubtitle(...)` (`28px`, 1–2 line dark-frosted pill; `?nocap=1` disables).
- Keep titles, stamps, map pins, and source tags inside `x: 96..1824, y: 72..905`.

## 6. Hard Technical Guardrails
- **Rubber stamp contrast:** `drawRubberStamp(..., { backing: true })` uses a light cream plaque — **never** pass `PAL.goldBright`; use `PAL.china`, `PAL.ink`, or `PAL.emerald`.
- **Cached blur only:** Never use per-frame `ctx.filter = "blur(...)"` (collapses CPU Chromium FPS) — use `getBlurredImage()` / `drawRackFocus()`.
- **Heavy shake zoom margin:** On full-bleed shots with `hitTimes` shake (`±14px`), keep `zoom ≥ 1.04`.
- **Highlighter coords:** Never guess — run `measure_highlights.py` and verify on `qa_sheet_*.jpg`.
- **Official geography:** Always draw `DataMeet India` composite silhouette (`asia_geo.js`) ON TOP of neighbors.
- **Human-grade anti-AI polish:** Never print license/vendor labels on screen (`PIXABAY`, `CC0`, `PD UNCREDITED`, `1080P B-ROLL` — keep credits in `CREDITS.txt`, use clean editorial context like `"CHINA · MODERN LOGISTICS"`). Vary typography/layouts instead of repeating marker strips + rotated Polaroids on every beat; annotate charts with key turning-point pins (`1978`, `1991`, `2001`); run subtle room/vinyl ambience from `0s` where fitting and consider `0.2–0.3s` audio J-cuts across hard picture cuts.
- **Per-project quirks:** Put crop/zoom/mislabel notes (wipers, railings, mislabeled buildings) in `projects/<slug>/NOTES.md` (or manifest `note`), never here.
