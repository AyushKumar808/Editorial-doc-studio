# Visual Decision Rules (`shot_plan.json` — Director Guide)

Compact rulebook for deciding **what goes on screen for every spoken line** before fetching assets.
Workflow: **Main AI writes `shot_plan.json` → `jev_gate.py audit-plan` blind-checks every shot → ONLY disputed shots return to Main AI!**

## 1. The 5 Visual Buckets (1 Spoken Thought = 1 Best Visual)

| If the narration is... | `chosen_type` | `source_hint` | Why |
| :--- | :--- | :--- | :--- |
| Numbers, comparisons, ratios, multi-year growth/debt/GDP trends | `data_chart` | `api_data_chart` | `World Bank / OWID / IMF` line charts & `drawIsoBar`/`drawCounter` lock facts visually |
| Law, rule, report claim, quote, policy approval, news proof | `proof_screenshot` | `pdf_or_portal` | `capture_pdf_proof.py` / `PIB / PRS / RBI / Wikipedia / Wayback` + yellow highlight builds trust |
| Specific leader, historic event, exact year/era (1947, 1949, 1979) | `archival_photo` | `commons_photo` | Authentic B&W archival photo (or `archive_newsreel` if real PD reel exists — NEVER stock actors!) |
| Geography, borders, trade routes, migration, multi-country comparison | `animated_map` | `map_engine` | `drawContinuousMapShot` / `drawWorldMap` + `drawGeoArc` (`DataMeet India` always ON TOP) |
| Action, atmosphere, scale, industry, traffic, crowd, launch, mood | `moving_video` | `pixabay_video` / `nasa_video` / `archive_newsreel` | Real moving footage brings energy (`vintage_frame` automatically if `< 1280px`!) |

## 2. Anti-Laziness Mix & Fallback Ladder
- **No monotony:** Never stack 3 consecutive shots of the same `chosen_type` or `layout`.
- **No extremes:** Not 100% photos (slideshow feel) and not 100% stock video (generic reel feel). Mix real proofs + charts + archival photos + moving B-roll naturally.
- **Fallback Ladder (when ideal asset is missing):**
  1. Historic moving event: `archive_newsreel` → `commons_photo` (`kenBurns` + grade) → moody desaturated B-roll inside `vintage_frame` *(NEVER fake a leader's face!)*
  2. Modern scene: `pixabay_video` (`1080p/4K`) → `pexels_video` (if key set) → `pixabay_photo` / `commons_photo`
  3. Data claim: `fetch_data.py` (`worldbank` / `owid` / `imf`) → official PDF/portal screenshot (`capture_pdf_proof.py`)

## 3. `shot_plan.json` Schema
```json
{
  "title": "Video Title",
  "genre": "documentary",
  "shots": [
    {
      "id": "s01",
      "t": 0.0,
      "end": 4.2,
      "narration": "Exact spoken line for this beat",
      "english_gloss": "Optional 1-line English meaning when narration is Hindi/Hinglish (cuts Jev false disputes!)",
      "era": "1947",
      "chosen_type": "archival_photo",
      "source_hint": "commons_photo",
      "mood": "history",
      "query": "Red Fort Independence Day 1947 India",
      "reason": "Specific historic event & year"
    }
  ]
}
```
Run blind critic right after creating `shot_plan.json`:
```bash
python scripts/jev_gate.py audit-plan --plan projects/<slug>/shot_plan.json --out projects/<slug>/shot_plan_audit.json
```
- **`AUTO_LOCKED`**: Main AI == Jev (`conf >= 0.70`). Proceed directly to fetching!
- **`DISPUTED`**: Review ONLY these shots — either adopt `jev_choice` OR keep `ai_choice` with a 1-line `override_reason` (e.g., `"deliberate emotional silence on single archival portrait"`).
