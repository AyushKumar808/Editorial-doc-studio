# Editorial Documentary Visual DNA (Pilot v2 Standard)

Exact visual recipe behind the approved **Vox × Johnny Harris × Dhruv Rathee × Nitish Rajput × ColdFusion** hybrid aesthetic.

## 1. Core Palette (Consistent Coding All Film)
Keep **at most 2 hero accent colors** representing the two sides of any conflict/comparison, plus timeless archival neutrals:
- **Nation/Side A (e.g., China):** Vermilion `#C8322D` / Dark `#8F1F1B` / Glow `#E85A4F`
- **Nation/Side B (e.g., India):** Deep Saffron `#D97706` / Dark `#9A4F04` + Peacock Teal `#0E7C7B` (institutions/democracy/services)
- **Proof Highlight:** Marker Gold `#FFDA36` / `#F2B705` (reserved strictly for active emphasis!)
- **Tactile Worlds (rotate every act — NEVER one flat dark UI!):**
  - `paper` (`#F2ECE0` archival cotton rag + subtle center fold + fibers)
  - `ledger` (`#F6F3EC` clean daylight drafting grid for charts & GDP comparisons)
  - `slate` (`#112432` maritime slate for animated maps & geopolitics)
  - `charcoal` (`#181B21` halftone newsroom for somber history & dramatic reveals)
  - `blueprint` (`#10283D` architectural blue grid for systems/frameworks)
  - `steel` (`#151921` industrial brushed sweep for factories/tech/skyline)

## 2. Typography (Installed Windows Editorial Pairing)
- **Monumental Display / Numbers / Stamps:** `"Bahnschrift"` (`700–800`) and `"Impact"` (rubber stamps only)
- **Documentary Editorial Serif / Pull Quotes:** `"Georgia"` (regular & *italic*)
- **Clean Sans / Subtitles (Hindi-safe):** `"Segoe UI", "Nirmala UI", "Arial", sans-serif`
- **Dates / Kickers / URLs / Sources:** `"Consolas"` (tabular numerals, tracked uppercase)

## 3. Aspect-Safe Real Media Framing
- **Portrait archival photos (`ratio < 1.1`):** NEVER stretch or crop full-bleed `16:9`. Place inside `drawPhotoPrint(...)` (tilted cream archival border + deep drop shadow + masking tape) over a softly blurred desaturated copy of the photo or textured plate.
- **Landscape photos (`ratio >= 1.25`):** Full-bleed `drawCover(...)` with gentle Ken Burns push-in (`1.04 → 1.18`), aspect-safe pan, and subtle editorial grade (`grayscale(1) contrast(1.24) sepia(0.14)` for history; `contrast(1.15) saturate(1.12)` for modern).
- **Live Screenshots (`1920×1200`):** Framed inside crisp browser chrome via `drawScreenshotSpotlight(...)`, darkened surrounding desk, subtle tilt (`±0.012 rad`), gentle push-in (`1.0 → 1.07`), and **pixel-measured** `multiply`-blend golden highlighter sweeps (`±red` border on key numbers!).

## 4. Cut Language & Pacing (2-Mode Golden Middle Ground — "Cut on the IDEA, Not the Stopwatch!")
Never push trailer-speed cuts across heavy analytical body chapters! Match pace to viewer reading speed:

| Metric | **`hook` Mode (`0:00–1:00` Trailer)** | **`body` Mode (`1:00+` Story & Data)** |
| :--- | :---: | :---: |
| **Scene cut (full screen switch)** | **`2.2–4.5s`** avg (`max 7.5s`, `min 1.5s`) | **`4.8–8.0s`** avg (`max 11.5s`, **`min 2.8s`**) |
| **In-frame micro-beats** (bar grow, highlight, reveal) | every `1.5–2.5s` | every **`2.5–3.5s`** *(screen stays stable!)* |
| **Proof screenshot hold** (`Wikipedia`/`IMF`/`WB`) | `≥ 2.5s` tease | **`≥ 5.0–8.5s`** *(3s+ quiet read time!)* |
| **SFX hits / min** | `14–26 / min` | **`7–15 / min`** *(NO whoosh on every bullet!)* |
| **Optical flashes / min** (`flash: true`) | `≤ 18 / min` | **`≤ 4.5 / min`** *(major shifts/twists only!)* |
| **Camera shakes / min** (`shake: true`) | `≤ 10 / min` | **`≤ 3.5 / min`** *(heavy climax stamps only!)* |
| **Real media density** | `≥ 10 / min` | `≥ 6 / min` |

- **1 Spoken Thought = 1 Main Frame:** Keep the scene alive using **internal micro-beats** instead of cutting twice inside a single spoken sentence.
- **Restraint = Impact:** Quiet reading holds make a rare crisp `impact` slam feel 10× heavier. Normal transitions use clean cuts or gentle dissolves (`flash: false`, NO whoosh spam!).
- **Transitions:** Rotate intentionally — diagonal **torn-paper wipe** (before→after reveals), **warm optical flash** (major chapter/twist shifts only), **shutter snap** (key archival portraits), **smooth map zoom** (geographic shifts), **dip-to-charcoal** (chapter breaks).
- **Film Polish:** Always finish with `drawCinemaOverlay(ctx, t, dark, leakStrength)` (radial vignette, 16fps subtle film dust/scratch, optional amber light leak on major cuts).

## 5. Subtitles & Safe Area
- Reserve `y: 930..1080` strictly for `drawDocSubtitle(...)` (balanced 1–2 line dark-frosted rounded pill, `28px`, `Segoe UI` `600`, clean Romanized Hinglish or English).
- Keep key titles, stamps, map pins, and source tags strictly inside `x: 96..1824, y: 72..905`.
- Support `?nocap=1` so a clean master without burned-in captions can always be rendered in one command.
