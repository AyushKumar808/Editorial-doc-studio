# Editorial Doc Studio — Master Upgrade Plan (`plan.md`)

> **Channel Goal:** Pooray YouTube channel ke **har tarah ke documentary videos** (History, Wars, Geopolitics, Economics, India Politics/Law/Scams, Business Case Studies, Science/Space/Tech, True Crime, Biographies, Society/Infra) **Nitish Rajput / Dhruv Rathee** level quality par banana — **zero quality drop**, **zero copyright strike risk**, **fast repeatable workflow**.
>
> **Git Branch Rule (Mandatory):** Jab tak user naya branch/version explicitly na bole, **saare commits aur pushes sirf `v4_Ayush` branch (`origin/v4_Ayush`) par hi karo.** `main` (`f422815`) aur `v3` (`cea3265`) ko kabhi mat chhedo!
>
> **How to use this file:** Koi bhi future AI agent ya developer is file ko padh kar bina guesswork ke kaam kar sake, isliye **har change mein 4 cheezein detail mein likhi hain**:
> 1. **Problem kya hai?** (Current code/architecture mein exact dikkat aur file path)
> 2. **Iske wajah se dikkat kya aa rahi hai?** (Real production run mein jo failures/slowness/quality loss dekha gaya)
> 3. **Isko kaise solve karna hai?** (Exact step-by-step design, new/updated files, schemas, rules)
> 4. **Aise hi kyun solve karna hai?** (Shortcuts/galat options kyun reject kiye gaye aur yahi tarika kyun best hai)

---

## 0. Non-Negotiable Golden Rules (Har Change Par Apply Honge)

1. **Zero Quality Drop:** Speed ya convenience ke naam par blurry videos, fake upscales, stretched low-res clips, cheesy UI sounds, ya AI-slop visuals kabhi allow nahi honge.
2. **Strict Copyright & Monetization Safety:** Sirf commercial YouTube-safe licenses (`PD`, `CC0`, `CC BY`, `CC BY-SA`, `GODL-India`, aur official `Pexels` / `Unsplash` / `Pixabay` licenses). Koi `NC`, `ND`, `Unknown`, watermarked agency (`Getty`, `Shutterstock`, `Alamy`, `iStock`, `Reuters`, `AP`, `AFP`, `ANI`, `PTI`), paywalled press graphics, ya TV news/movie/YouTube clips kabhi nahi.
3. **Never Cheat the Gates:** Kisi validator (`studio/editorial.py`, `studio/quality.py`, `scripts/check_pacing.py`) ko soft mat karo, receipts forge mat karo, reviewer ke naam se sign mat karo. Quality fix karni hai **architecture** mein, thresholds gira kar nahi.
4. **100% Deterministic Rendering:** Har frame sirf time `t` ka deterministic function hona chahiye (`Math.random()` / `Date.now()` / async live `<video>` seek banned).
5. **Preserve Existing Tests & V2 Security:** Har phase ke baad `python -m unittest discover -s tests` aur `python scripts/doctor.py` green rehna chahiye. Purana `APPROVED` / `READY_FOR_REVIEW` contract safe rahe.

---

## 1. v4_Ayush Top-Priority Problems (Abhi Baki Asli Root-Cause — Senior Chat Audit)

> **Sabse Zaroori Insight (Pehle Ye Samjho):**
> Engineering aur pipeline (`13/13` gates, native Skia `23×` speed, moving `.mp4` B-roll, `Jev 1.14`, World Bank API, `finalize`) ab kaam kar rahi hai. Ab video ko **`7/10` ("achha automated edit")** se **`9/10` (*Vox / Johnny Harris / The Economist / LEMMiNO / Nitish Rajput / Dhruv Rathee*)** par le jaane mein **code ka bug nahi, filmmaking craft ke ye 5 asli problems** roke huye hain.
>
> *(Note: Is section ke saare line numbers current `v4_Ayush` branch `fe9a3bb` ke `scripts/doc_engine.js` se verify kiye gaye hain.)*

---

### Problem 1 — Box-UI & Fake Dashboard Syndrome (Sabse Bada "Cheap AI / Template" Feel)

#### 1. Problem kya hai?
- Asli dikkat *"dark background vs light background"* nahi hai — asli dikkat **code se bane UI boxes / CSS pills / synthetic grid plates aur unke andar band text** hai.
- Current `scripts/doc_engine.js` ke default helpers yehi dashboard look banate hain:
  - **`drawPlate()` (`line 492–536`):** `blueprint`, `slate`, aur dotted `charcoal` radial gradient + grid lines (real film backdrop nahi, 2015 PowerPoint slide lagta hai).
  - **`drawArchivalTag()` (`line 735–746`):** Har shot ke kone mein solid dark box (`rgba(12,14,18,0.88)`) + side coloured patti + monospace text (`CHINA · 1950s`, `FACT CHECK #1`).
  - **`drawMarkerStrip()` (`line 748–763`):** `fillRect` se slide hoti hui tedhi solid rectangle + shadow aur uske andar text (`THE WORLD'S FACTORY`, `SAME START LINE?`).
  - **`drawRubberStamp()` (`line 765–784`):** `backing: true` ke saath cream rectangle + double border (`FATAL ERROR`, `PENDING · 80 FILES`).
  - **`drawLowerThird()` (`line 1601–1645`):** Heavy dark card wipe box.
  - **`drawIsoBar()` (`line 1091`) & `drawFactoryIcon()` (`line 1169`):** 3D extruded isometric bars aur chhote cartoon vector smokestacks — real footage/photo ke bagal mein sasta clip-art lagte hain.
  - **`drawCityPin()` (`line 1052–1076`):** Optional `bg` ke saath map ke upar black floating label boxes.
  - **On-screen vendor/license tags:** Demo labels jaise `"PIXABAY 1080P B-ROLL"`, `"(CC0)"`, `"(PD UNCREDITED)"` — koi top creator screen pe ye nahi likhta (credits sirf `CREDITS.txt` mein jaate hain!).

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Viewer ka dimaag **1 second mein** dark grid + floating pills + skewed colour strips + glowing text dekh kar video ko *"generic AI template / PowerPoint / coding tutorial"* tag kar deta hai.
- Har 2nd shot pe wahi 2 primitives (`drawMarkerStrip` + `drawArchivalTag` + rotated `drawPhotoPrint` Polaroid) repeat hone se **"script se generated video"** saaf pakda jaata hai.
- Phone screen (din ki roshni mein — India ki primary audience!) par dark grey frosted cards aur chhota neon/blue/white text muddy lagta hai.
- *Asli comparison:*

| Cheap code-UI feel (abhi ho raha hai) | Top documentary feel (jo chahiye) |
| :--- | :--- |
| Solid blue/black gradient + grid background | Full-bleed real footage / graded photo / warm textured ivory paper (`#F4EFE2`) ya parchment atlas map |
| Text ko box / pill / patti / double-border mein band karna | Seedha visual par **bare typography** — soft feathered shadow/scrim ya sirf `1px` hairline rule |
| `fillRect` se slide hone wale title boxes & rubber stamps | Slow mask/fade reveal, clean typography tracking, depth-of-field blur, subtle Ken Burns |
| Map/chart ke andar CSS badges aur floating boxes | Clean ink labels, patli leader line, direct line-end numbers (*Economist / FT / LEMMiNO* style) |

#### 3. Isko kaise solve karna hai?
- **Legacy box-UI helpers ko delete mat karo** (purane projects break na hon) — unhe `references/engine-api.md` aur `references/visual-dna.md` mein **`[LEGACY BOX-UI — DO NOT USE IN NEW FILMS]`** mark karo.
- **Naye Zero-Box Cinema Helpers `scripts/doc_engine.js` mein jodo:**
  - `drawBareTitle(stage, kicker, headline, progress, opts)`: seedha full-bleed footage/photo (soft feathered scrim ke saath) ya warm ivory paper par clean bare `Oswald`/`Georgia` typography + optional `1px` hairline rule (ZERO background box/patti!).
  - `drawMinimalLowerThird(stage, name, role, progress, opts)`: dark card wipe hatakar sirf `1px–2px` accent vertical/horizontal hairline + crisp bare text.
  - `drawFlatBarChart(stage, rect, bars, progress, opts)`: *The Economist / FT* print-style flat 2D bars + hairline grid + generous whitespace + direct value labels (replaces 3D `drawIsoBar`).
  - `drawLineChart()` upgrade: turning-point annotation pins (`1978: Deng`, `1991: Reforms`, `2001: WTO`) + subtle `ser.fill` gradient area tint + smart endpoint label offset taaki `"INDIA · $3.9T"` curve ko na chhooye.
  - `drawCornerCitation(stage, text, opts)`: tiny minimalist uppercase text corner tag (no black box, no coloured side stripe, no vendor/license word like `PIXABAY`/`CC0`).
- **Dark vs Light ka sahi rule:** Blindly har video pe 75% light mat thooso! Policy/Economy/History/Data/Maps par **65–75% Warm Ivory Paper (`#F4EFE2`)** rakho; Crime/War/Espionage/Night Tech (*LEMMiNO / MagnatesMedia*) par **moody full-bleed dark-graded footage + bare typography** rakho. **Invariant hamesha ek hi rahe: `ZERO BOX-UI` light aur dark dono mein!**

#### 4. Aise hi kyun solve karna hai?
- *Dark-only* ya *Light-only* force karne se topic ka mood bigad jaata hai; asli bura look colour se nahi **box-UI gimmicks** se aata hai.
- `drawRubberStamp` ko *poora ban* karne ke bajay **`backing: false` multiply-ink stamp (max 1× per film)** rakhna *Johnny Harris / Nitish Rajput* investigative feel deta hai — sirf cream plaque box + spam hatana hai.
- Pure legacy exports rakhne se `tests/` aur old projects 100% safe rehte hain.

---

### Problem 2 — Low-Value Proof Presentation (`"Box mein Wikipedia + upar link"`) → Style 4 Macro Zoom & Split Dossier

#### 1. Problem kya hai?
- `drawScreenshotSpotlight()` (`scripts/doc_engine.js:644–670`) ek chunky **`46px` dark browser bar (`#1E2430`)**, fake **macOS dots (`#EF4444`, `#F59E0B`, `#10B981`)**, aur **`#334155` URL bar** draw karta hai.
- Uske andar poora dense Wikipedia paragraph chhote text mein fit kar diya jaata hai (aur `cropRect` tight hone par top/bottom lines aadhi kat jaati hain — jaise `chk_famine.jpg` mein `(PRC).[21]...` aur `inefficiencies` kata tha!).

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Screenshot cinema nahi, **cheap screen-share box / coding tutorial** lagta hai.
- Mobile viewers ko chhote-chhote Wikipedia letters padhne mein strain hota hai — trust aur authority badhne ke bajay "low value" feel aata hai.
- `drawDeclassifiedDoc` ab honest `__studioTrace("proof", img)` emit karta hai (`965e573` pe fixed), par uska crop/framing abhi bhi pure full-paragraph card jaisa lagta hai.

#### 3. Isko kaise solve karna hai?
`scripts/doc_engine.js` mein **2 naye Zero-Box Proof Helpers** add karo (100% compatible with V2 `screen_probe.mjs` `>= 6%` rule!):
1. **`drawEditorialProof(ctx, stage, img, t, start, end, cropRect, highlights, opts)`:**
   - **Zero browser dots, zero `#1E2430` top bar, zero URL pill!**
   - **Dynamic Macro Zoom (`250–350%` feel):** `0.35s` slight wide context → smooth punch-in zoom exact spoken `1–2` `targets.json` lines par taaki wo sentence screen ka `~65–70%` area bhare!
   - Upar/neeche ki lines soft blur/dim fade, target line par crisp soft-yellow `multiply` sweep + optional subtle hand-drawn underline (`drawCalloutCircle`).
   - Minimal corner citation (`SOURCE · WIKIPEDIA · 1959`) — NO chunky URL bar!
   - Clean crop padding (top/bottom lines kabhi half-cut na hon — `targets.json` line box + generous vertical margin).
2. **`drawSplitDossier(ctx, stage, photoImg, proofImg, t, start, end, opts)` ("Style 4 DNA"):**
   - Warm ivory paper base (`#F4EFE2`), hairline rules, sharp black ink (`#181B21`), serif italic kicker/quote, left side crisp B&W archival portrait (Jev `subjectBox` face-safe!), right side clean zero-box proof excerpt OR pop-out big stat (`15–46 MILLION`, `80 AGENCIES`) — **luxury *Economist / FT / Vox / Nitish Rajput* vibe!**

#### 4. Aise hi kyun solve karna hai?
- **Critical V2 `6%` anti-cheat trap bachane ke liye:** Agar hum sirf typed `Georgia` quote upar utha dein aur peeche screenshot ko `opacity: 0.1` kar dein, to `screen_probe.mjs` `< 6%` pixel diff bol kar **`visual` gate block** kar dega! Macro-cropped **asli screenshot strip** ko crisp foreground paper card pe rakhna dono kaam ek saath karta hai: **10/10 Vox/Style-4 readability AND 100% genuine V2 pixel-evidence proof!**
- Real *Style 4* dossier viewer ko instant editorial trust deta hai aur default dark-mode AI videos se channel ko turant alag banata hai.

---

### Problem 3 — Synthetic Blue/Dark Map Plates & Black Pin Boxes (+ Delhi `arcFrom` Bug)

#### 1. Problem kya hai?
- `drawContinuousMapShot()` (`scripts/doc_engine.js:1912–1957`) abhi hardcoded **`opts.plate || "slate"`** (blue grid background!), **`landFill: "#203647"`**, aur **`drawCityPin(..., { bg: "rgba(12,16,22,0.82)" })`** (black floating label boxes!) use karta hai.
- Jabki **`drawWorldMap()` mein already `paperMode: true` (4 hits)** aur **`drawCityPin()` mein already `bg: null` (bare text + feathered shadow)** mojood hain!
- **Real coordinate bug (`india-china-v3` `chk_map_chn.jpg`):** `NEW DELHI` stop pe India ka centroid (`78.9, 22.8`) diya gaya aur `arcFrom` pe actual Delhi (`77.2, 28.6`) — isliye yellow flight arc `NEW DELHI` dot ke exact center se nahi, Rajasthan/Punjab side se nikla tha!

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Map shots documentary *atlas* ke bajay **PowerPoint slide / stock infographic** lagte hain.
- Har city label ke peeche black box aane se clean borders aur coastlines dhak jaate hain.
- Galat `arcFrom` coordinate ek sharp viewer/editor ke samne sloppiness pakda deta hai.

#### 3. Isko kaise solve karna hai?
- `drawContinuousMapShot()` ka default **`theme: "parchment"`** set karo (`paperMode: true`, warm beige land `#E8DEC8`, soft grey-blue ocean `#CBD8DF`, thin ink borders, **`DataMeet India` composite silhouette ALWAYS ON TOP**), saath optional `"editorial_dark"` matte atlas mode (no blue grid lines!).
- Pin labels default **`bg: null`** (bare crisp uppercase ink text + subtle hairline leader line — NO floating black boxes!).
- `arcFrom` validation rule: agar stop pe `label === "NEW DELHI"`, exact city coords `[77.2, 28.6]` use karo (geographic centroid kabhi city pin ke liye mat pass karo — centroid sirf country label ke liye hota hai!).

#### 4. Aise hi kyun solve karna hai?
- *Johnny Harris / Vox / RealLifeLore* ke iconic maps hamesha tactile paper atlas ya matte low-noise geography hote hain — kabhi glowing blue dashboard grids nahi.
- Code mein `paperMode` aur `bg: null` already built hain, isliye zero extra library/bloat ke saath sirf defaults aur styling clean karni hai.

---

### Problem 4 — Unbroken Wall of Audio (`0:00–60:00`): Sentence Cuts, Breathing Pauses & BGM Swell Missing

#### 1. Problem kya hai?
- Abhi pipeline `input/narration.wav` ko `0:00` se end tak ek **unbroken continuous wall** ki tarah rakhta hai.
- Koi built-in tool (`scripts/pace_voice.py`) nahi hai jo original audio chhuye bina strategic pauses/breathing gaps add kare aur `words.json` / `captions.js` / `timeline` timestamps auto-shift kare.
- `mix_real_audio.py` mein voice ke neeche BGM kaafi flat duck rehta hai — `0.8s+` gaps mein natural `+4 to +6 dB` emotional swell ka explicit tuning nahi hai.
- *(Note: Purane chat mein bataya gaya `sfx.at` bug `v4_Ayush` `965e573` mein **already fix** ho chuka hai — valid key `"t"` hai aur `"at"` par ab hard-error aata hai.)*

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Jab bada number (`5.0× GAP`), shock stat (`80 government agencies`), ya chapter switch (`1978 & 1991`) aata hai, to narrator bina saans liye agli line pe chala jaata hai.
- SFX aur BGM ko bajne ki jagah nahi milti — voice-safe ducking saare impacts/risers/swells ko daba deti hai.
- Continuous uninterrupted narration se audience fatigue badhta hai aur Dhruv Rathee / Nitish Rajput jaisa cinematic dramatic tension feel nahi hota.

#### 3. Isko kaise solve karna hai?
Ek chhota non-destructive script **`scripts/pace_voice.py`** banao:
- **Preserve Raw:** Original `input/narration.wav` ko `input/narration_raw.wav` mein intact rakho (kabhi overwrite/destroy mat karo).
- **Simple `pauses.json` schema (max 3–5 strategic pauses per 60s!):**
  ```json
  [
    { "after_sec": 24.46, "gap": 1.3, "sfx": "riser_1", "reason": "1978 & 1991 turning point" },
    { "after_sec": 49.70, "gap": 0.9, "sfx": "stamp_thud", "reason": "puzzle reveal" },
    { "after_sec": 55.90, "gap": 1.1, "dropout": true, "reason": "final question silence" }
  ]
  ```
- **Cut-Quality Rules (Zero Robotic Pop!):**
  1. Nearest quiet valley (`RMS` dip) snap karo — word ke beech mein kabhi mat kaato.
  2. Har slice edge pe **`15–25ms` micro-crossfade** lagao.
  3. Gap ke andar **kabhi pure `0.000` digital silence mat daalo** — continuous subtle **`-38 to -42 dB` room tone** bed chalta rahe!
- **Auto Timestamp Sync:** `voice_paced.wav` generate hone ke saath `words.json`, `captions.js`, aur optional `bgm_map.json` `dropouts[]` ke timestamps exact cumulative offset se shift karo, aur `editorial.json` mein `"pacing_applied"` + new `audio_sha256` record karo.
- **Pipeline Order (Critical!):** `prepare` → `words.json` review → **`pace_voice.py`** → *phir* `timeline_chXX.json` & `chapters/*.js` likho!
- **BGM Swell (`mix_real_audio.py`):** Release curve tune karo taaki `0.8s+` voice gaps mein music smoothly **`+4 to +6 dB` breathe/swell** kare aur voice wapas aate hi clean duck ho jaye.

#### 4. Aise hi kyun solve karna hai?
- **3 production traps se bachne ke liye:**
  1. Har sentence ke baad gap = robotic laggy podcast; sirf **3–5 turning-point/shock pauses per minute** natural drama dete hain.
  2. Pure digital silence = headphones pe *"mic mute ho gaya"* pop; room tone + crossfade invisible cinema feel deta hai.
  3. Authoring se pehle clock shift karne se `research`, `captions`, `visual`, aur `sound` saare V2 gates **ek hi exact timeline** pe lock rehte hain (baad mein shift karoge to `audio_sha256` aur shots break ho jayenge!).

---

### Problem 5 — Inconsistent Topic Visual Rules (Lock the 6-Style Unified Channel System)

#### 1. Problem kya hai?
- Naye users/AI ko har video pe confusion hota hai: *"aaj India–China history hai, kal AI/Nvidia/UPI ya court scam hoga — to look kya rakhein?"*
- Abhi `doc_engine.js` mein acche editorial helpers ke saath purane gimmicky/box-UI helpers bhi mix hain, jisse AI kabhi-kabhi inconsistent flashy/template look bana deta hai.

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Har video mein alag-alag look aane se subscriber home feed pe channel ko `0.5s` mein pehchan nahi paata.
- Ya phir AI laziness se poora video 100% still photos (`6.7%` video in our `india-china-v3` run!) ya `>45%` generic stock reel bana deta hai.

#### 3. Isko kaise solve karna hai?
**80% Fixed Channel DNA** (fonts `Oswald`/`Inter`/`JetBrains Mono`/`Noto Sans Devanagari`, warm ivory/matte dark base, clean hairline margin grid, subtitle bar, subtle paper texture) + **20% Topic Swap (1 Accent Color + Media Mix)** ko **sirf ye 6 Visual Styles** pe lock karo:

| # | Visual Style | Benchmark Channels | Kab Use Karo |
| :-: | :--- | :--- | :--- |
| 1 | **Full-Bleed Moving B-Roll (`1080p/4K`)** | Bloomberg Originals, DW, ColdFusion, WSJ | Modern action — factories, cities, servers, ports, crowds, drones (max 1 crisp bare line!) |
| 2 | **Flat Editorial Charts (Print Style)** | The Economist, Vox, FT, PolyMatter | GDP, inflation, market share, growth curves — flat 2D bars/lines, hairline grid, curve pins |
| 3 | **Style 4 Proof Dossier & Macro Quote** | Nitish Rajput, Dhruv Rathee, WSJ, Vox | Laws, reports, Wikipedia, PIB/RBI/Court PDFs — no browser box, macro zoom + gold highlight + corner source |
| 4 | **Archival Photo Print / 2.5D Ken Burns** | Johnny Harris, MagnatesMedia, Vox | History, leaders, wars, biographies — crisp B&W photo, Jev `subjectBox` crop, slow push-in |
| 5 | **Parchment Paper Atlas Map (`paperMode: true`)** | Johnny Harris, Vox, RealLifeLore | Geopolitics, borders, trade routes, oil, migration — warm beige land, soft ocean, `DataMeet India` ON TOP |
| 6 | **Minimal Title / Breathing Card** | Bloomberg, ColdFusion, Vox, LEMMiNO | Chapter openers, shocking single stat (`5.0×`), silence pause — cream or matte dark `#121417` + bare typography |

**Topic Cheat Sheet (Soft Targets — Hard Block Nahi!):**

| Video Topic | Light : Dark | Topic Accent | Target Mix |
| :--- | :---: | :--- | :--- |
| History / War / Biography | `75% : 25%` | Vermilion + Ochre | Photos `35%` · Dossier `25%` · Parchment Map `20%` · Flat Charts `10%` · B-Roll/Reels `10–20%` |
| Modern Tech / AI / Business | `60% : 40%` | Deep Teal + Amber | Moving B-Roll `30–40%` · Flat Charts `25%` · Proof/News `20%` · Leader/Product `15%` |
| Scams / Finance / Policy | `75% : 25%` | Crimson + Ink | PDF/Proof Clippings `35%` · Flat Charts `30%` · Moving B-Roll `20%` · Quiet Title Cards `15%` |
| Geopolitics / Trade / Energy | `80% : 20%` | Terracotta + Ocean Teal | Parchment Maps `35%` · Port/Ship B-Roll `25–30%` · Flat Charts `20%` · Proof Headlines `15%` |

#### 4. Aise hi kyun solve karna hai?
- **Brand recognition:** Top 10 doc channels kabhi fonts, grid, aur margins nahi badalte — sirf 1 accent + media mix swap karte hain.
- **No forced garbage clips:** History/legal topics pe `video >= 30%` hard-block karne se AI irrelevant stock clips thoos deta hai — soft target (`check_pacing.py` `WARN` already added on `v4_Ayush`!) quality protect karta hai.

---

### Problem 6 — Already-Fixed v3 Items (Confusion Bachao — Dubara Mat Chhedna!)

Purani chat ek older `v3` copy pe thi. Ye items current **`v4_Ayush` (`fe9a3bb`)** mein **already fixed & verified** hain:
- ✅ `kind: "video"` moving `.mp4` end-to-end inside `candidate.mp4` (`render_native.mjs` + `qa_project.mjs` + `screen_probe.mjs` + `quality.py`, commit `965e573`).
- ✅ `drawDeclassifiedDoc()` `__studioTrace("proof", img)` inside active highlight loop (`965e573`).
- ✅ Wikimedia doubled `"Unknown author Unknown author"` PD regex fix (`965e573`).
- ✅ Unknown SFX key `"at"` hard-block (valid schema key `"t"` hai, `965e573`).
- ✅ `whoosh_2.mp3` mono-phase fix (`corr=1.0000`) + `verify.py` detailed error rows (`965e573`).
- ✅ `jev_gate.py` `768px` photo screening + blind `english_gloss`, HTTP `429` backoff, drift-safe screenshot check, `--reuse-render`, Whisper `small` auto-upgrade, `$18.73T` regex, `smoke_test_e2e.py` `8/8 PASS`, Devanagari parity `0.92/255`, `screen_probe.mjs` `clearRect` bugfix (`cea3265`).
- ✅ `pipeline.py finalize` safe cleanup + soft B-roll targets + anti-AI checklist (`fe9a3bb`).

### v4_Ayush Execution Order (Recommended)
1. **Step A (Visual Proof First):** 3 crisp `1920×1080` preview frames render karo — (1) *Style 4* Light Split Dossier, (2) Zero-Box Dark *LEMMiNO* Title, (3) Parchment `paperMode` Map + Flat *Economist* Chart w/ turning-point pins — user approve kare tab code lock ho!
2. **Step B (`doc_engine.js` Zero-Box Cinema Kit):** Problems 1, 2, 3, 5 implement karo (`drawEditorialProof`, `drawSplitDossier`, `drawBareTitle`, `drawMinimalLowerThird`, `drawFlatBarChart`, `drawCornerCitation`, `drawContinuousMapShot` `paperMode` + `bg: null` defaults, chart pins, legacy box-UI deprecate in `visual-dna.md` / `pack_worker_brief.py`).
3. **Step C (`scripts/pace_voice.py` + BGM Swell):** Problem 4 implement karo (crossfades, room-tone bed, `pauses.json`, timestamp shifting, `mix_real_audio.py` natural swell) + full 60s **Before vs After** re-render!

---

## 2. Historical v3 Baseline (60-Second India vs China Test Run se Mile Exact Facts)

`projects/india-china-hook` (60.0s, 19 shots, run `df9ffe14a6d64b2c88235dea95ae3b7a`) ne **`13/13` automated gates PASS** kiye (`-14.0 LUFS`, `-1.7 dBTP`, `83.9%` sourced media, `0` readcheck warnings), **lekin** real production quality aur speed mein ye **concrete issues** saamne aaye:

| Observed Issue | Exact Evidence / Impact |
| :--- | :--- |
| Render bahut slow hai | `1440` lossless 1080p PNG frames CPU Chrome mein **`0.9 fps`** pe bane = **`1672.0s` (~27.9 min)** sirf 1 min video ke liye! 10-min video = **~4.5 ghante**. |
| `--workers 4` kaam nahi kiya | `scripts/render_parallel.mjs` mein `totalChunks = Math.ceil(duration / chunkSec)` aur `chunkSec` default `60` hone se 60s video **1 single chunk** (`chunk_000`) ban gaya — 3 workers idle baithe rahe. |
| Audio fix karne pe poora video re-render | `sound` gate fail hone ke baad sirf SFX badalne par bhi fresh ~28 min render karna pada. |
| Photo search bahut narrow & noisy | `commons_search` ne 14 mein se **8 photos skip** kar di. Aur jab Wikipedia/Commons results aaye toh unme **P. V. Narasimha Rao ka funeral photo** aur **1949 Events Collage** aur **military campaign map** ghus gaye (manually pakad kar hatane pade!). |
| Iconic Public Domain photos lose hui | `studio/common.py` ka `plain()` regex `"Unknown author"` reject karta hai — isliye Nehru ka *Tryst with Destiny* (1947), Constituent Assembly (1950), Deng Xiaoping (1979 NARA), aur PLA Lanzhou bridge (1949) jaisi museum-grade photos reject ho gayi. |
| Dynamic CDN byte-hash flake | `studio/sources.py` ke `recheck_photo()` ne `india_parliament` fail kar diya kyunki `thumb.wikimedia.org` ne **623,195 bytes ki jagah 623,143 bytes** (52 bytes ka JPEG metadata/re-encode difference!) bhej diya. |
| Zero real video / B-roll & zero motion blur | Sirf still photos + Ken Burns + Canvas shapes; fast transitions aur stamp slams mein koi shutter motion blur nahi. |
| UI synth sounds documentary mein pass ho gaye | `critique.py` ke `variety` / `low_end` numbers pass karne ke liye 1947 Partition refugee train pe `uisfx:studio/forward` aur `CLOSED` stamp pe `uisfx:rubber/drop` laga — aur `critique.py` ne **`PASS` (9.2/10)** de diya! |
| Highpass se impacts patle ho gaye | `low_end` check (30–140 Hz) pass karne ke liye `impact_2` pe `220 Hz` highpass lagana pada, jis se cinematic bass weight kam ho gaya. |
| Whisper Hinglish accuracy & EOF bug | `whisper small` ne `59.96-59.96` empty segment diya (jo `inputs_gate` tod deta hai) + last 10s hallucinate kiya; `whisper base` ne `1978/1991` ko `1908/1911`, `ek generation` ko `8 generation`, aur line `28.5–32.1s` ko Hangul/Tamil mein garble kar diya! |
| Consecutive identical photo repeat | Shot 11 (`35.7s`) aur Shot 12 (`38.5s`) mein exact same Mao 1949 aur Red Fort 1947 photos back-to-back repeat hui (`max_shots_per_source: 2` pass ho gaya!). |
| Engine coordinate confusion | `drawPhotoPrint(ctx, img, x, y, w, h)` **top-left `(x, y)`** leta hai jabki docs/intuition se agent ne center `(x, y)` pass kiya — pehle QA pass mein 5 Polaroids shift ho gayi. |
| Koi structured data/news API nahi | GDP numbers haath se Wikipedia infobox text se nikalne pade (`$21.55T` / `$4.06T`), 1960–2026 trend line chart ke liye clean time-series API hi nahi tha. |

**Existing Local Advantages (Is PC par pehle se cached & ready!):**
- `Systran--faster-whisper-small`, `faster-whisper-base`, `faster-whisper-tiny` cached hain!
- `sentence-transformers/all-MiniLM-L6-v2` aur `all-mpnet-base-v2` cached hain!
- 12 CPU cores, 15.4 GB RAM, Node v24, Python 3.11, FFmpeg (libx264, aac, ebur128, loudnorm, alimiter), Chrome, `playwright-core`, `uisfx` (936 MP3s) ready hain.

---

## 3. Final Master Source Stack (Poore Channel ke Liye Selected)

| Category | Tier 1 (Primary) | Tier 2 (Fallback) | Tier 3 (Deep Fallback) |
| :--- | :--- | :--- | :--- |
| **Archival / History Photos** | Wikimedia Commons *(no key)* | Library of Congress (`loc.gov`, *no key*) | NARA + Smithsonian Open Access (`DATA_GOV_KEY`) → Internet Archive *(strict PD/CC `licenseurl`)* |
| **Modern 4K Photos** | Pexels Photos API (`PEXELS_API_KEY`) | Unsplash API (`UNSPLASH_ACCESS_KEY`) | Pixabay API (`PIXABAY_API_KEY`) → Wikimedia modern CC |
| **Modern B-Roll Video** | Pexels Video API (`PEXELS_API_KEY`) | Pixabay Video API (`PIXABAY_API_KEY`) | Manual Mixkit Free local hero folder → 4K Photo + Ken Burns + motion blur |
| **Archival Video Reels** | Internet Archive *(Prelinger / Universal Newsreels / Gov PD, no key)* | Wikimedia Commons Video (`.webm`/`.ogv`, *no key*) | NASA Video Library (*space/science, no key*) → Framed archival photo |
| **Hard Data (Charts)** | World Bank (`wbgapi`, *no key, 1960+*) | Our World in Data CSV/JSON (*no key, `CC BY 4.0`, 1800s+*) | IMF DataMapper (*no key*) + FRED (`FRED_API_KEY`) → Data.gov.in (`DATA_GOV_KEY`, `GODL-India`) |
| **News / Proof / Primary Docs** | GDELT Doc API (*no key, 1979–today*) | Open Official Portals (`PIB`, `PRS India`, `RBI`, `MOSPI`, `IMF`, `World Bank`, `Supreme Court`) | Wayback Machine + Declassified PDFs (`CIA Reading Room` / `UK Archives` / `NSA`) → Wikipedia |
| **Maps** | Natural Earth (*bundled PD*) | DataMeet India (*bundled `CC BY 4.0`, India always on top*) | — |
| **Audio (BGM / SFX)** | Local `library/bgm/` (YT Audio Library, Kevin MacLeod, FreePD) | Freesound API v2 (`FREESOUND_API_KEY`, real film foley) | Openverse Audio API (*no key*) → Manual Mixkit Free SFX (`uisfx` banned in doc mode!) |

---

## 4. Detailed Changes (v3 — Completed, Har Change ke 4 Exact Points)

---

### Change 1 — Unified Clean Search & Junk-Filter Router (`scripts/media_hub.py`)

#### 1. Problem kya hai?
- Abhi [scripts/fetch_licensed_assets.py](scripts/fetch_licensed_assets.py) **sirf** Wikimedia Commons aur Wikipedia `pageimages` query kar sakta hai.
- Koi **unified search tool** nahi hai jo multiple legal sources ko parallel search kare, HTML/SEO kachra hataye, aur irrelevant/wrong-mood photos download hone se pehle hi reject kar de.
- Koi **local cache** nahi hai — har baar fresh API calls lagti hain aur rate limits aate hain.

#### 2. Iske wajah se dikkat kya aa rahi hai?
- `commons_search` query strict hone se 14 mein se **8 photos skip** hui — AI ko manually Python likh kar Wikipedia articles scrape karke exact `File:...` titles dhoondhne pade.
- Galat semantic matches aa gaye (e.g., `"P. V. Narasimha Rao"` pe **funeral photo**, `"1949 China"` pe **atom-bomb collage**, `"Chinese Civil War"` pe **campaign map**).
- Modern topics (startups, offices, factories, cities, money) ke liye Wikimedia par aksar crisp 4K editorial photos milte hi nahi — jabki Pexels/Unsplash par turant mil jaate hain.

#### 3. Isko kaise solve karna hai?
Ek naya script **`scripts/media_hub.py`** banao (aur existing `fetch_licensed_assets.py` ko iska Commons adapter bana kar reuse karo):
- **Parallel Multi-Source Adapters (Fallback Chain):**
  - `photo`: Wikimedia Commons → Openverse API → Library of Congress (`loc.gov/photos/?fo=json`) → Smithsonian CC0 / NARA → Internet Archive *(strict `licenseurl` check)* → Pexels → Unsplash → Pixabay.
  - `video`: Pexels Video → Pixabay Video → Internet Archive *(Prelinger / Universal Newsreels / Gov PD collections)* → Wikimedia Commons Video → NASA Video.
  - `news`: GDELT Doc API (structured JSON, 1979–today URLs & dates) + clean article extraction via `trafilatura` (no ads/navbars/junk!).
- **3-Layer Junk Filter (Before Download):**
  1. **Metadata Hard-Ban:** Reject titles/descriptions matching `funeral`, `mortal remains`, `cemetery`, `dead body`, `collage`, `events collage`, `stamp`, `coin`, `logo`, `icon`, `flag_of`, `coat_of_arms`, `emblem`, `diagram`, `chart`, `map`, `locator`, `watermark`, `getty`, `shutterstock`, `alamy`, `istock`, `reuters`, `ap photo` *(unless user explicitly passes `--allow-map` / `--allow-memorial`)*.
  2. **Technical & License Gate:** Only allowlisted licenses, `min_width`, exact aspect ratio filter (`landscape` ≥ 1.2, `portrait` ≤ 1.1), dedupe by normalized URL + `sha256`.
  3. **Local Semantic Reranker:** Pehle se cached `sentence-transformers/all-MiniLM-L6-v2` (ya `all-mpnet-base-v2`) se query vs title/description similarity score nikalo; optional lightweight `open_clip` thumbnail rerank for top-12 candidates.
- **SQLite Cache (`library/media_cache.db`):** Query → candidate JSON metadata + license + score cache (TTL e.g. 7 days for news, 30 days for archival). Repeat lookups `<5 ms`.
- **Clean CLI Output:** AI ko poora noisy API dump nahi, sirf **top 3–6 ranked JSON items** + ek single `preview_strip.jpg` milega taaki final hero shot visual eye se confirm ho sake!

#### 4. Aise hi kyun solve karna hai?
- **No single library does everything well** — ek clean router (~300 lines Python) modular rehta hai; agar koi ek API down ho ya rate-limit kare, baaki fallback sources turant cover kar lete hain.
- **Semantic rerank + hard negative keywords** seedha funeral/collage/map jaise embarrassing mistakes rokte hain *download hone se pehle hi*.
- **Zero scraping** (sirf official APIs / open JSON feeds) = legal, fast, stable, zero captcha/anti-bot break.
- **Already-cached `MiniLM` model** use karne se extra heavy API cost ya download nahi lagta.

---

### Change 2 — Verified Hard Data & Chart Engine (`scripts/fetch_data.py`)

#### 1. Problem kya hai?
- Abhi [Editorial-doc-studio](SKILL.md) mein **koi structured statistical data API nahi hai** (zero World Bank, zero OWID, zero IMF, zero FRED, zero Data.gov.in).
- AI numbers haath se Wikipedia text / infobox se nikaal kar `facts_chXX.json` mein likhta hai.

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Full multi-decade historical line charts (`1960 → 2026` India vs China GDP, inflation, exports, literacy, CO₂, poverty) banana mushkil ya error-prone ho jata hai.
- Wikipedia infobox ke text mein numbers scattered hote hain (`$21.55T` vs `$21.55 T` regex mismatch!), aur agar Wikipedia edit ho jaye to `sources` gate fail ho sakta hai.
- Real time-series comparison ke bina documentary charts thode basic/static 2-bar scoreboard tak simit reh jate hain.

#### 3. Isko kaise solve karna hai?
Naya script **`scripts/fetch_data.py`** banao:
- **Connectors:**
  - `worldbank`: `wbgapi` (official Python client, **no API key**!) — indicator code + countries (`IND`, `CHN`) + year range (`1960:2026`).
  - `owid`: Our World in Data direct CSV/JSON endpoints (**no API key**, `CC BY 4.0`).
  - `imf`: IMF DataMapper JSON API (**no API key**) — latest growth, debt, projections.
  - `datagov`: Data.gov.in API (`DATA_GOV_KEY`, `GODL-India`) — India ministry/state datasets.
  - `fred`: FRED API (`FRED_API_KEY`) — US dollar, oil, interest rates.
- **Output Contract:**
  - Save raw clean JSON → `assets/data_<id>.json` + `assets/data_<id>.receipt.json` (`method: "data_api"`, `source_page`, `download_url`, `license`, `retrieved_at`, `sha256`, exact rows!).
  - Auto-export JS-ready module (`data_registry.js` / `FACTS` entries) taaki `drawLineChart(...)` aur `drawIsoBar(...)` **seedha API array** plot karein — zero manual copy-paste!
- **Gate Update (`studio/editorial.py` + `studio/sources.py`):**
  - `data_api` receipts allow karo (allowlisted hostnames: `api.worldbank.org`, `ourworldindata.org`, `www.imf.org`, `api.data.gov.in`, `api.stlouisfed.org`).
  - `sources` gate live JSON dobara fetch karke plotted values match check kare.
  - `validate_chapter.py`: chart series agar `DATA.<id>` se aa rahi hai to har single year ke number ko manually `raw_quote` mein type karne ki zaroorat nahi — poora dataset hash-locked rahega!

#### 4. Aise hi kyun solve karna hai?
- **Structured JSON > HTML Scraping:** Official data APIs mein ads/HTML break/formatting bugs nahi hote aur 65+ saal ka exact time-series **<1 second** mein aa jata hai.
- **Higher Credibility (Nitish/Dhruv standard):** Screen par `Source: World Bank API (NY.GDP.MKTP.CD)` dikhana random blog/Wikipedia infobox se **10× zyada authoritative** lagta hai.
- **Zero Hallucination:** AI na axis warp kar sakta hai na koi saal invent kar sakta hai.

---

### Change 3 — Real B-Roll Video Layer + Archival Framing (`scripts/fetch_licensed_video.py` + FFmpeg Hybrid Compositor)

#### 1. Problem kya hai?
- [studio/editorial.py](studio/editorial.py) mein `verify_asset()` sirf `kind in ("photo", "screenshot", "ai", "original")` accept karta hai.
- Poori pipeline mein **moving video B-roll (`kind: "video"`)** ka koi support nahi hai.

#### 2. Iske wajah se dikkat kya aa rahi hai?
- 60-second hook still photos pe chal jata hai, par **10–15 minute ki documentary** sirf static photos + Ken Burns + shapes pe banegi to boring/slideshow feel degi.
- Nitish Rajput / Dhruv Rathee jaisa kinetic flow (ports moving, trains rushing, cities alive, 1950s black-and-white newsreels) bina real moving clips ke aa hi nahi sakta.

#### 3. Isko kaise solve karna hai?
**A. Licensed Video Fetcher (`scripts/fetch_licensed_video.py`):**
- Sources:
  - Modern 1080p/4K: **Pexels Video API** → **Pixabay Video API** → local manual **Mixkit Free** folder.
  - Archival: **Internet Archive** *(ONLY trusted PD collections: `prelinger`, `universal_newsreels`, US Gov PD, ya explicit `publicdomain`/`cc0`/`cc-by` `licenseurl`!)* → **Wikimedia Commons Video** (`.webm`/`.ogv`) → **NASA Video Library**.
- Download ke time hi FFmpeg **sirf exact 3–8 second clip** trim karega (`-ss`, `-t`, `-an` audio strip, `24 fps` CFR, `yuv420p`, `h264`), poori 1 GB newsreel store nahi karega!
- Save `assets/<id>.mp4` + `assets/<id>.receipt.json` (`method: "video_api" | "archive_pd" | "commons_video"`, `source_page`, `download_url`, `artist`, `license`, `in_sec`, `out_sec`, `width`, `height`, `fps`, `sha256`).

**B. Smart Anti-Blur Archival Framing (Zero Quality Drop Rule!):**
- Agar clip width **`>= 1280` (1080p/4K crisp):** Full-bleed background + unified documentary color grade (`eq`/`curves` ya `.cube` LUT) + subtle film grain + vignette.
- Agar clip archival **`< 1280` (480p–720p vintage newsreel):** **Kabhi full-bleed stretch mat karo!** Automatic **blurred dark backdrop + clean vintage film/monitor frame + date/archive stamp + subtle grain** ke andar rakho.

**C. Deterministic Hybrid Compositor (`scripts/compose_hybrid.py` / `render_parallel.mjs` update):**
- **Full-bleed B-roll shots ke liye (PRIMARY — Best Quality + 10–20× FASTER!):**
  - Canvas2D sirf **transparent PNG overlay** render karega (stamps, headlines, arrows, source tag, subtitles).
  - FFmpeg actual color-graded `1080p 24fps` video clip ko **background layer** bana kar uske upar transparent Canvas overlay composite karega!
- **Polaroid / Split-screen / Paper-tear wipe ke andar short video clips ke liye:**
  - Pre-extract trimmed 2–4s clip into `assets/_frames/<id>/0001.jpg` (q=95), aur `doc_engine.js` mein `drawVideoCover(ctx, clip, t, shotStart, opts)` add karo jo deterministic `frameIdx = Math.floor((t - shotStart) * 24)` draw karega.

**D. Strict V2 Gate Updates (`studio/editorial.py` + `studio/quality.py` + `scripts/screen_probe.mjs`):**
- `kind: "video"` add karo (`ffprobe` decode check, allowlisted license, valid duration `>= shot duration`).
- **Motion-delta proof:** `start` aur `end` sample frames ke beech real pixel motion verify karo (taaki koi static photo ko fake MP4 bana kar cheat na kare!).
- Real sourced media calculation mein verified `video` shots count honge.

#### 4. Aise hi kyun solve karna hai?
- **Headless Chrome ke andar live `<video>` tag seek karna TRAP hai:** async decode ki wajah se blank/duplicate frames, flicker, aur broken determinism aata hai.
- **FFmpeg Base + Transparent Canvas Overlay** bilkul real **Premiere Pro / After Effects** jaisa workflow hai: zero double-compression, razor-sharp crisp text, smooth 24fps real footage, **aur** Chromium rendering load bhi dramatically kam!
- **Automatic film-frame rule** guarantee deta hai ki purani 480p archive reel bhi blurry nahi, balki authentic museum cinema lage.

---

### Change 4 — Subtle Motion Blur, Transition Choreography & Anti-Repeat Rules (`scripts/doc_engine.js` + `scripts/validate_chapter.py`)

#### 1. Problem kya hai?
- Abhi `doc_engine.js` mein fast slides, stamp slams, aur transitions **zero motion blur** ke saath render hote hain (slightly robotic/crisp digital feel).
- Cuts zyada tar straight cut + basic warm flash hain — reusable whip-pan, zoom-through, ya continuous camera-flight map helpers limited hain.
- `assets_gate` sirf `max_shots_per_source: 2` check karta hai — **consecutive repeat** check nahi karta.
- `drawPhotoPrint(ctx, img, x, y, w, h)` ka `(x, y)` **top-left** hai jabki kai helpers centered coords lete hain — `engine-api.md` mein clear anchor contract nahi hai.

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Real render (`candidate.mp4`) mein **`35.7s` aur `38.5s` pe exact same Mao 1949 & Red Fort 1947 photos back-to-back repeat hui**.
- Fast stamps/zooms/transitions mein After Effects jaisa natural **180° shutter motion feel** miss hota hai.
- Pehle QA pass mein `drawPhotoPrint` anchor confusion ki wajah se 5 Polaroids shift/clip hui thin (extra debug cycle laga!).

#### 3. Isko kaise solve karna hai?
- **Deterministic 5-Tap Entry Motion Blur (`withMotionBlur(ctx, t, start, end, drawFn)`):**
  - Sirf active entry/exit motion window (`0.15s–0.28s`) mein 5 evenly spaced sub-frame draws (`t + k * shutter/fps`, alpha `0.20`).
  - Settled frame par **zero blur** (100% razor-sharp text & photos!).
- **B-roll Transition Blur (FFmpeg):** Sirf transition seam (4–8 frames) par `tmix=frames=3:weights='1 2 1'` — overlay text ke neeche!
- **Reusable Pro Choreography Helpers (`doc_engine.js`):**
  - `drawWhipTransition(ctx, drawA, drawB, p, dir)` (directional whip-pan + blur!)
  - `drawZoomThrough(ctx, drawA, drawB, p, focusX, focusY)` (camera dive match-cut!)
  - `drawContinuousMapShot(ctx, geoData, stops, t)` (single smooth multi-country camera flight instead of choppy map cuts!)
  - `drawDeclassifiedDoc(ctx, stage, img, t, ...)` (scanned PDF / newspaper tear-card + ink highlight + subtle 3D shadow — true Johnny Harris / Nitish Rajput look!)
- **Consecutive Repeat Gate (`scripts/check_pacing.py` + `studio/editorial.py`):**
  - Warn/Block agar `shot[i].media_ids` aur `shot[i+1].media_ids` mein koi same photo ID back-to-back repeat ho *(except intentional tear-wipe/before-after marked `"continuation": true`)*.
- **Consistent Anchor Contract (`references/engine-api.md` + optional `anchor: "center"`):**
  - Har drawing function ke docs mein explicitly `[TOP-LEFT]` ya `[CENTER]` tag lagao, aur `drawPhotoPrint` mein optional `anchor: "topleft" | "center"` add karo (backward compatible!).

#### 4. Aise hi kyun solve karna hai?
- **Full-frame motion blur** CPU render ko 5× slow kar dega — **sirf 0.2s active slam window** pe 5-tap blur lagane se 95% frames fast rehte hain aur visual feel seedha AE-grade ho jata hai!
- **Prebuilt choreography helpers** LLM ko har video mein error-prone complex math likhne se bachate hain — consistent cinema quality har episode mein!

---

### Change 5 — Golden Real-Foley SFX Vault + Mood Gate + Emotional Silence (`library/sfx/`, `scripts/audition_sfx.py`, `scripts/timeline_to_cues.py`, `bgm_map.json`)

#### 1. Problem kya hai?
- `library/sfx/` mein abhi sirf **18 sounds** hain (bahut chhoti library).
- `timeline_to_cues.py` documentary mode mein bhi **`uisfx:*` digital UI synth sounds** allow karta hai.
- `library/catalog.json` mein **emotional mood compatibility** (`mood`, `avoid_moods`) nahi hai.
- `bgm_map.json` mein **intentional music dropout (emotional silence)** ka built-in field nahi hai.
- `critique.py` ka `low_end` check (30–140 Hz) blind hai — real cinematic sub-boom aur muddy bass pileup mein farak nahi samajhta, aur numbers pass karne ke chakkar mein `impact_2` ko `220 Hz` highpass se patla karna pada!

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Real India-China run mein `critique.py` pass karne ke liye **1947 Partition refugee train** pe digital `uisfx:studio/forward` aur **CLOSED** rubber stamp pe `uisfx:rubber/drop` lagana pada — **aur automated score phir bhi `9.2–10.0 PASS` tha!**
- Repeated SFX families (`whoosh` ×5) se `variety: 4.2` fail hua kyunki library mein sirf 18 sounds the.
- Cinematic silence (jab shock line se pehle music 1.5s band hota hai — Nitish/Dhruv signature!) support hi nahi tha.

#### 3. Isko kaise solve karna hai?
- **A. One-Time "Golden 60" Real-Foley Vault (`library/sfx/`):**
  Existing `scripts/fetch_openverse_sfx.py` + `Freesound API v2` + manual `Mixkit Free SFX` se **~55–65 real recordings** (3–5 variations per family):
  - *Bureaucracy / Proof:* real wooden **rubber-stamp thuds** (`stamp_1..4`), thick **file folder drop/slam** (`folder_1..3`), **page flips & paper rustle** (`paper_1..4`, `tear_1..2`), **felt marker swipe** (`marker_1..3`), **mechanical typewriter** (`type_1..3`), **analog camera shutter** (`shutter_1..3`).
  - *History / Tragedy / Somber:* muted warm **cinematic booms** (`thud_soft_1..3`), **wind/desolation bed**, **film projector tick**, **distant somber bell**.
  - *Industry / Movement:* real **steam train rumble & distant horn**, **factory machinery hum**, **port crane/ship horn**, **distant crowd murmur** (`amb_*`).
  - *Transitions & Maps:* **low airy dark whooshes** (`whoosh_dark_1..4`), **soft breath risers** (`riser_1..3`), **clock tick-tock**, **soft wooden map pin ticks** (`pin_1..2`), **pen scratch**, **metallic coin**.
- **B. One-Time Human-Ear Audition Sheet (`scripts/audition_sfx.py`):**
  - Saari candidate SFX ko ek numbered **30–60s WAV + timestamp text list** mein stitch karega.
  - Creator **ek baar** headphones pe sun ke sirf real cinema-grade sounds approve karega; weak sounds delete! Uske baad poora channel lifetime wahi verified vault reuse karega.
- **C. Mood Tags & Hard `uisfx` Ban (`library/catalog.json` + `scripts/timeline_to_cues.py`):**
  - Har SFX row mein `mood[]`, `avoid_moods[]`, `family` fields add karo.
  - `"genre": "documentary"` (default) mein **`uisfx:*` hard-block** karo (only explicit `"genre": "ui_tutorial"` mein allowed!).
  - `validate_chapter.py` warn kare agar `shot.mood` aur `sfx.avoid_moods` clash karein (e.g., upbeat chime on `tragedy`/`famine`/`partition`!).
- **D. Smart BGM Dropouts (`bgm_map.json` + `scripts/build_timeline.py`):**
  - Optional `"dropouts": [{"t0": 56.4, "t1": 57.6, "fade_out": 0.25, "fade_in": 0.4}]` add karo — shock question ya big twist se pehle smooth 1–1.5s emotional silence!
- **E. Clean Impact Handling (Bina Sound Patla Kiye):**
  - Jab `impact` cue play ho, BGM bass band ko gently **sidechain dynamic-EQ / duck** karo (`-6 dB` below `140 Hz` for `0.4s`), bajaye `impact` ko `220–360 Hz` pe kaat kar patla karne ke!

#### 4. Aise hi kyun solve karna hai?
- **Automated metrics cannot hear taste or emotion** — isliye real foley curation + one-time human audition + hard `uisfx` ban hi ekmatra bharosemand solution hai.
- **55–65 real sounds (3–5 takes each)** = zero repetition even in 20-minute documentaries, bina synthetic fallback ke!
- **Sidechain bass ducking** se cinematic punch **aur** clean mix (no mud) dono ek saath milte hain.

---

### Change 6 — Render Speed, True Parallel Chunking & Fast Draft Loop (`scripts/render_parallel.mjs`, `pipeline.py`, `studio/sources.py`)

#### 1. Problem kya hai?
- `scripts/render_parallel.mjs` mein default `chunkSec = 60` hai — 60s video ke liye `totalChunks = 1`, isliye `--workers 4` dene ke baad bhi **sirf 1 worker** chalta hai!
- CPU-only headless Chrome `1920×1080` **PNG** screenshots `0.9 fps` pe capture karta hai (**~28 min per 1 min video**!).
- Sirf 1 SFX cue ya BGM volume badalne pe bhi `pipeline.py run` poora video dubara render karta hai.
- `studio/sources.py` mein `recheck_photo()` raw bytes SHA-256 compare karta hai, jo Wikimedia ke dynamic `thumb.wikimedia.org` CDN POPs pe randomly flip ho jata hai (52 bytes difference!).

#### 2. Iske wajah se dikkat kya aa rahi hai?
- 10-minute video render = **4–5 ghante**! Creative iteration aur testing practical nahi rehta.
- `--workers 4` dene par user ko lagta hai parallel chal raha hai, par andar 3 CPU cores/workers idle baithte hain!
- Har chhote audio tweak pe 28 min barbaad hue!
- `india_parliament` (valid licensed Wikimedia photo!) bina kisi real change ke `sources` gate pe fail ho gaya.

#### 3. Isko kaise solve karna hai?
- **A. Smart Dynamic Chunk Sizing (`scripts/render_parallel.mjs` + `pipeline.py`):**
  - Default chunk size: `chunkSec = Math.max(8, Math.min(20, Math.ceil(duration / workers)))` (so 60s with `--workers 4` = **4 chunks of 15s** = **ALL 4 workers active simultaneously!**).
  - Exact same lossless PNG quality → **~3.5–4× speedup** (`28 min → ~7–8 min`) with **ZERO quality drop**!
  - Plus **Hybrid Compositor (Change 3)** full-bleed B-roll shots ko Chromium se nikaal kar FFmpeg pe shift karega → aur **2–4× speedup** (`~3–4 min` per 1-min video!).
- **B. GPU / JPEG-97 Capture Option (Verified Lossless-Look Check):**
  - Fast draft preview (`--preview`): `jpeg q=94` + `workers=4` + `preset=veryfast` (1 min video in **~60–90 seconds**!).
  - Official production (`pipeline.py run`): stays crisp lossless `PNG` (OR pixel-PSNR-verified `jpeg q=98` only if PSNR > 48 dB vs PNG on test suite!).
- **C. Fast Audio-Only Iteration (`pipeline.py preview-sound`):**
  - Ek **separate draft-only** command jo latest `silent.mp4` reuse karke sirf `sound` + `verify.py` + `critique.py` 15 seconds mein chala de (`sound_preview.mp4` — **NEVER eligible for `APPROVED` release**!).
  - Final official `pipeline.py run` apna strict fresh full build contract intact rakhega!
- **D. Dynamic CDN Byte-Flake Fix (`scripts/fetch_licensed_assets.py` + `studio/sources.py`):**
  - Wikimedia Commons pe jab original image width `<= 2560px` (ya safe size) ho, to **`upload.wikimedia.org` static original URL** prefer karo bajaye dynamic `thumb.wikimedia.org` ke!
  - Agar `thumb.wikimedia.org` unavoidable ho (e.g. 6000px original), to `recheck_photo()` mein exact license/artist/URL metadata match + raw bytes fail hone pe **decoded RGB pixel mean-delta < 1.5** verify karo (detects replaced/tampered image, ignores 52-byte CDN header/re-encode noise!).

#### 4. Aise hi kyun solve karna hai?
- **Zero quality sacrifice:** Chunking aur FFmpeg compositing output pixels bilkul identical/better rakhte hain — sirf wasted idle CPU time khatam hota hai!
- **Strict release safety preserved:** Fast `preview-sound` aur draft mode kabhi `review.json` / `APPROVED` bundle nahi banate; sirf clean sealed `pipeline.py run` official release deta hai.
- **Pixel-delta fallback** sirf dynamic CDN JPEG metadata noise solve karta hai — agar kisi ne photo replace ki toh mean-delta turant catch kar lega!

---

### Change 7 — Pluggable ASR Engine (`faster-whisper` + `tinyasr`) & Exact Syllable-Level Sync (`scripts/transcribe_words.py`, `scripts/make_captions.py`)

#### 1. Problem kya hai?
- [scripts/transcribe_words.py](scripts/transcribe_words.py) abhi purana **`openai-whisper`** use karta hai (slow CPU inference, Hinglish hallucinations, aur `whisper small` ne EOF pe empty `(59.96-59.96)` segment diya!).
- `extract_facts.py` + `captions.js` mein **script-guided context biasing / alignment** nahi hai.
- `drawDocSubtitle` mein kabhi-kabhi spacing minor tight dikhti hai (`universitiestak` at `7.6s`).
- Candidate ultra-fast engine **[dkaraush/tinyasr](https://github.com/dkaraush/tinyasr)** (Apache-2.0, `hi-mr-ur.tzf.gz` `30.4 MiB`, FLEURS Hindi **10.4% WER / 3.9% CER**, `48×–155×` realtime, built-in Silero VAD + `eou` + `tinypar` + `tinylid` + `set_context`) check kiya gaya, **par 2 real constraints mile:**
  1. `include/tinyasr.h` enforces **`ONE LANGUAGE PER RECOGNITION`** aur `hi-mr-ur` model mein English nahi hai (Hinglish code-switching risk!).
  2. GitHub Releases = `0` (prebuilt Windows `.dll` ya Python wheel nahi) aur PC par `cargo`/`rustc` abhi installed nahi hai.

#### 2. Iske wajah se dikkat kya aa rahi hai?
- `whisper small` ne last 10 seconds drop kar diye aur Hangul/Tamil garbage emit kiya (`3m42s` wasted!).
- `whisper base` ne `1978/1991` ko `1908/1911`, `ek generation` ko `8 generation`, aur poori Hinglish line ko Urdu/Hangul/Tamil mein convert kar diya.
- Shot visual beats (`1947` Polaroid, stamps, counters) exact spoken **syllable** pe land nahi karte (e.g. `1947` Polaroid ~1s pehle aa gaya jabki speaker `"Pehli sacchai:"` bol raha tha!).

#### 3. Isko kaise solve karna hai?
- **A. Pluggable Multi-Engine Adapter (`--engine auto|faster-whisper|openai-whisper|tinyasr`):**
  - Default **`faster-whisper`** *(already installed & cached `Systran--faster-whisper-small` / `base` on this PC! `int8` CPU, `vad_filter=True` — 4× faster, zero EOF loops!)*
  - **`tinyasr` adapter** ready (`--tinyasr-lib` / `TINYASR_LIB` + `.tzf` + `silero_vad.onnx` via Python `ctypes` calling `tinyasr_file_new`, `tinyasr_file_set_context`, `tinyasr_file_push`, `tinyasr_file_next`, `tinyasr_file_finish`).
  - Jab Rust toolchain install karke `tinyasr` `.dll` build ho, **same `narration.wav` pe side-by-side Hinglish test** (`tinyasr` `hi` + `context=script.txt` vs `faster-whisper-small` + `vad_filter=True`) karke winner ko default lock karo!
  - Hard guard: output segments save karne se pehle invalid zero-duration/empty EOF segments (`end <= start` or empty `text`) clean filter + transparent warning log!
- **B. Script-Guided Context Biasing (`--script`):**
  - Agar `script.txt` diya hai: key proper nouns/years/terms (`1947, 1949, 1978, 1991, China, India, Licence Raj`) Whisper ke `initial_prompt` mein aur `tinyasr_file_set_context(f, title, ..., script_terms, score)` mein pass honge *(audio hamesha ground truth rahega!)*.
- **C. `tinyasr` ke 5 Bonus Pipeline Uses (Sirf Transcription se Aage!):**
  1. **`eou` (End-of-Turn) head** → exact sentence-ending boundaries (`p > 0.5`) auto-detect karke shot cuts aur `1.2s` emotional BGM dropouts lagao (never cut mid-thought!).
  2. **Built-in Silero VAD (`silero_vad.onnx.gz`)** → pure speech intervals for tighter `real-sfx` voice-safe ducking & accurate caption coverage.
  3. **`tinylid` (4 MiB, 78 languages, VAD-gated)** → auto-detect `--lang` (intro/outro music skip karke!).
  4. **`tinypar` (700 KB)** → auto paragraph / chapter break suggestions for 15–30 min long-form documentaries (`2–3 MiB` RAM!).
  5. **Fast Archival Newsreel Indexing** → Internet Archive ke 30-min newsreels ko seconds mein transcribe karke exact relevant 5s quote timestamp nikaalna!
- **D. Beat-Trigger Timing File (`work/chXX/beats_chXX.json` via `--emit-beats`):**
  - Har spoken word + year/key token ka exact `start`/`end` timestamp save karo taaki `chapters/chXX.js` stamps/counters/highlights exact syllable `t` pe trigger kare!
- **E. Subtitle Spacing Sanity Check (`make_captions.py`):**
  - Normalize whitespace, clean merged word artifacts, balanced 1–2 lines within `max_caption_chars: 90`.

#### 4. Aise hi kyun solve karna hai?
- **Pluggable adapter = zero lock-in, zero risk:** Jab tak `tinyasr` real Hinglish `narration.wav` pe prove nahi hota, `faster-whisper` (already cached + `vad_filter=True`!) turant **4× speed + cleaner Hindi/Hinglish** deta hai.
- **Audio always stays ground truth** (script sirf context/bias hint + mismatch detector hai), taaki jab narrator script se alag bole, captions galat na hon.
- **`tinyasr` ke `eou` / VAD / `tinylid` / `tinypar`** reusable helpers ke roop mein pipeline ke baaki stages (cuts, BGM dropouts, ducking, newsreel search) ko bhi dramatically upgrade karte hain!

---

### Change 8 — Primary Proof, News Discovery & Historic `"Unknown Author"` Resilience (`studio/editorial.py`, `scripts/capture_screenshots.mjs`)

#### 1. Problem kya hai?
- `studio/common.py` ka `plain()` regex **har** `"Unknown"` string reject karta hai — Wikimedia Commons par kai genuine, museum-verified Public Domain (1940s–1970s) photos ke author field mein literal `"Unknown author"` likha hota hai.
- Abhi **Declassified PDFs** (`CIA Reading Room`, `UK Archives`, court PDFs) aur **Wayback Machine** historical snapshots ke liye clean page-capture helper nahi hai.
- Koi built-in **official portal preset** (PIB, PRS India, RBI, MOSPI, World Bank, OWID) nahi hai.

#### 2. Iske wajah se dikkat kya aa rahi hai?
- Historic **India 1947 Nehru *Tryst with Destiny*** speech, **1950 Constituent Assembly**, aur **1979 NARA Deng Xiaoping** jaisi priceless Public Domain photos drop karni padi — sirf author name archive mein recorded na hone ke kaaran!
- True crime, India politics, scams, aur Cold War geopolitical videos ke liye **real scanned PDF/newspaper proof shots** (Nitish/Johnny Harris ka strongest weapon!) abhi manual setup maangte hain.

#### 3. Isko kaise solve karna hai?
- **A. Verified Institutional PD Exception (`studio/editorial.py`):**
  - `plain()` ko global level pe loose **nahi** karenge!
  - Sirf `kind == "photo"` jab license explicitly verified **`Public domain` / `PD-old` / `PD-India` / `PD-US` / `PD-US-Gov` / `PD-China` / `CC0`** ho aur archive URL trusted institutional source (`commons.wikimedia.org`, `loc.gov`, `archives.gov`, `si.edu`, `archive.org` PD) ho, tab blank/`"Unknown author"` ki jagah structured field **`artist: "Archival Public Domain (photographer uncredited)"`** + **`source_institution`** allowed hoga! *(CC BY / CC BY-SA par real author attribution abhi bhi 100% mandatory rahega!)*
- **B. PDF Proof Page Renderer (`scripts/capture_pdf_proof.py`):**
  - Public HTTPS PDFs (Supreme Court judgments, PIB reports, CIA Reading Room declassified memos, PRS bills) ke exact target page ko crisp 2400px PNG render karega + extracted text `receipt.json` + highlight coords `targets.json` — seedha existing `drawScreenshotSpotlight` / `drawDeclassifiedDoc` mein drop-in!
- **C. Portal Presets + Wayback Support (`scripts/capture_screenshots.mjs`):**
  - Clean clutter-stripping presets add karo: `wikipedia`, `pib`, `prs`, `rbi`, `owid`, `worldbank`, `wayback` (automatic cookie-banner / header strip, exact DPR highlight boxes!).

#### 4. Aise hi kyun solve karna hai?
- **Legal Precision:** Public Domain works mein photographer naam na hona law ke against nahi hai (aur attribution requirement sirf `CC BY` / `CC BY-SA` pe hoti hai). Global `plain()` loose na karke sirf institutional PD photos allow karne se **strictness intact rehti hai** aur iconic historic photos bhi bach jati hain!
- **Real PDFs + Official India Portals** India politics/law/scam documentaries ko unbeatable journalist-grade credibility dete hain!

### Change 9 — Native Skia Canvas2D Renderer (`scripts/render_native.mjs` — Raw RGBA Pipe → FFmpeg)

#### 1. Problem kya hai?
- Abhi [scripts/render_parallel.mjs](scripts/render_parallel.mjs) har ek frame ke liye **headless Chrome** kholta hai aur `page.screenshot({ type: "png" })` call karta hai.
- Is flow mein har frame: `Canvas draw` → `Chrome compositor` → `PNG compress` → `Node IPC transfer` → `FFmpeg PNG decode` → `H.264 encode` se guzarta hai — sirf browser screenshot IPC aur PNG encode/decode mein hi ~80–90% time barbaad hota hai!
- HTML/JS Canvas2D khud slow nahi hai; **Chrome ka screenshot pipeline** slow hai.

#### 2. Iske wajah se dikkat kya aa rahi hai?
- CPU Chrome par `1440` 1080p PNG frames **`0.9 fps`** = **`~28 min` per 1 min video** (`~7–8 min` with 4 parallel chunks — par phir bhi 15-min documentary ke liye **~1.5–2 ghante**!).
- 4 Chromium instances ek saath chalane se heavy RAM usage (`~1–2 GB` per browser) aur extra startup overhead lagta hai.
- Visuals ke liye humein actually DOM/HTML layout nahi chahiye (sirf screenshots capture ke liye Chrome zaroori hai); `chapters/chXX.js` pure **Canvas2D API** calls karta hai!

#### 3. Isko kaise solve karna hai?
- **A. Native Skia Canvas2D Runtime (`scripts/render_native.mjs`):**
  - Prebuilt Node native Skia library (**`skia-canvas`** ya **`@napi-rs/canvas`** — jo Windows Node v24 pe bina C++ compiler ke clean install ho aur **`ctx.filter`, `letterSpacing`, `roundRect`, `multiply`, variable TTF + Devanagari HarfBuzz shaping, `shadowBlur`, `createPattern`** 100% pass kare!) use karo.
  - Lightweight shim (`document.createElement("canvas")`, `loadImage()`, `FontLibrary` for all 4 bundled OFL TTFs in `vendor/fonts/`, minimal `ExplainerStage` shim exporting `st.ctx` & `st.drawText` matching `vendor/stage.js`!).
  - **Same exact `chapters/chXX.js` + `doc_engine.js` + `asia_geo.js` + `captions.js` + `timeline_master.js`** run honge — **zero chapter rewrite!**
- **B. Zero-Compression Raw RGBA Pipe → FFmpeg:**
  - PNG encode/decode completely skip! Direct **`rgba` raw pixel buffer (`1920 × 1080 × 4` bytes/frame)** stdin se seedha FFmpeg `-f rawvideo -pix_fmt rgba -s 1920x1080 -r 24` mein pipe hoga!
  - Same exact BT.709 matrix/tags (`scale=out_color_matrix=bt709:out_range=tv,setparams=...` + `yuv420p` + `-x264-params` + `crf=19`).
  - Parallel chunk workers (`--workers 4`, `--chunk 15`) with identical SHA-256 content cache hash & `-c copy` lossless concat!
- **C. Strict Quality-Parity Gate (Zero Quality Drop!):**
  - Chrome `render_parallel.mjs` ko delete **nahi** karenge — clean **`--renderer {auto,native,chrome}`** flag `pipeline.py` mein add karenge!
  - Real `projects/india-china-hook` ke against side-by-side compare (`verify_parity`):
    - **Visual parity:** Chrome `qa_sheet` vs Native `render_native.mjs` frames ka pixel mean error (`< 8/255`) + `playback` gate `max_thumbnail_error < 14`!
    - **Typography & Devanagari check:** `Oswald`, `Inter`, `JetBrains Mono`, **`Noto Sans Devanagari` conjuncts** (`फ़ैसलों`, `विश्वविद्यालय`), `letterSpacing`, rubber-stamp border fit, soft-yellow `multiply` highlighter, blurred backdrop, shadows, aur `bt709` color tags visually inspect!
    - Agar kisi project/feature mein Chromium-only CSS/DOM needed ho, to `--renderer chrome` instant seamless fallback rahega!
- **D. Chrome Sirf Wahan Jahan Zaroori Ho:**
  - Live proof web screenshots (`capture_screenshots.mjs`) & DOM `readcheck` QA (`qa_project.mjs`) Chrome/Playwright par hi rahenge (best DOM accuracy).
  - Final frame rendering (`render_native.mjs`) native Skia par chalega!

#### 4. Aise hi kyun solve karna hai?
- **10×–25× Speedup without rewriting a single line of `ch00.js` or learning Rust/Python graphics!**
- **Zero compression loss:** Raw `RGBA → libx264` actually **PNG roundtrip se bhi zyada direct aur clean** hai!
- **Low RAM:** `1` Node native Skia worker ~`150–300 MB` leta hai vs `1–2 GB` per Chromium instance → 15.4 GB RAM par comfortably 4–6 parallel workers chal sakte hain!
- **Zero Lock-In:** Chrome `render_parallel.mjs` fallback hamesha ready rehta hai; quality 1% bhi compromise nahi hogi.

---

## 5. Recommended Phase-by-Phase Execution Roadmap

| Phase | Kya Build Hoga | API Keys Needed | Direct Impact |
| :--- | :--- | :--- | :--- |
| **Phase 1 (Immediate — Quickest Big Wins)** | Change 6A/6C/6D (true parallel chunking `15s`, `preview-sound`, static Commons URL + CDN pixel fallback) + Change 7 (`faster-whisper` + VAD + `BEATS` map) + Change 4 anchor docs + consecutive-repeat check | **ZERO keys** | **~4× faster render**, zero Hinglish EOF bugs, exact syllable sync, zero CDN random fails |
| **Phase 1.5 (Speed Breakthrough — Done Next!)** | Change 9: `render_native.mjs` (native Skia Canvas2D → raw RGBA pipe → FFmpeg) + `--renderer {auto,native,chrome}` + side-by-side parity & Devanagari verification | **ZERO keys** | **~10×–25× faster final renders** (`~28 min → ~1–2 min`!), zero rewrite of `chXX.js`! |
| **Phase 2 (Pro Sound Upgrade — DONE, awaiting ear review)** | Change 5 (80/20 policy): **24 universal core sounds** (`train_1` deleted; 3 CC0 from `work-a1cfc3c` + 4 CC0 Openverse; 20% topic-specific fetched per project) + `audition_sfx.py` (`qa/sfx_audition.wav`) + `family`/`mood`/`avoid_moods` + hard `uisfx` ban + `bgm_map.json` `dropouts` + `<150 Hz` `-7 dB` linear-phase bass ducking | **ZERO keys** *(optional `FREESOUND_API_KEY` for `whoosh_dark`/`boom_soft` — Openverse returned `HTTP 401` on retry)* | **Huge emotional jump** — zero digital UI cheese, silent shock beats, warm punchy impacts |
| **Phase 3 (Data + Research + Jev Powerhouse — DONE)** | `jev_gate.py` (TypeSafe `jev-1.14.0` + 4+1 routing + `box` + SQLite cache + free fallback) + `fetch_data.py` (World Bank + OWID + IMF) + `media_hub.py` (Commons + LOC + Archive PD + Openverse + GDELT + `trafilatura` + offline `MiniLM` + SQLite cache) + `capture_pdf_proof.py` + portal presets (`PIB/PRS/RBI/OWID/WB/Wayback`) + institutional PD uncredited rule | **ZERO keys** *(optional `TYPESAFE_API_KEY` in `.env` activates Jev 1.14!)* | **Clean main chat**, real `1960–2027` charts, zero funeral/collage junk, real PDFs & iconic PD photos |
| **Phase 4 (4K Modern + Real Video B-Roll — DONE)** | `fetch_licensed_video.py` (**Pixabay `1080p/4K` active** + Pexels slot + Archive PD + NASA PD + Commons Video + Jev 3-frame `@768px` + `motion_delta` gate) + `media_hub.py` Pixabay/Pexels/Unsplash + `compose_hybrid.py` (`full_bleed` vs `vintage_frame`) + `drawVideoCover` + V2 video gates | **`PIXABAY_API_KEY`** *(active in `.env`!)* + optional `PEXELS_API_KEY`, `UNSPLASH_ACCESS_KEY` | **Slideshow → True Documentary!** Moving B-roll + vintage film frames + anti-fake video gate |
| **Phase 5 (Cinema Polish + Full Wiring — DONE)** | `visual-decision-rules.md` + `jev_gate.py audit-plan` (blind critic) + `withMotionBlur`, `drawWhipTransition`, `drawZoomThrough`, `drawContinuousMapShot`, `drawDeclassifiedDoc`, `subjectBox` auto-crop + full `SKILL.md` / `engine-api.md` / `pack_worker_brief.py` wiring | **ZERO extra keys** *(uses existing `.env`!)* | **Full Nitish Rajput / Dhruv Rathee polish + unified Phase 1–5 workflow!** |

---

## 6. `.env` Key Summary (Ek Baar 10-Min Setup — Channel Lifetime Sorted)

> **Never commit `.env` or paste keys into chat/git!** Store in `Editorial-doc-studio/.env` (already `.gitignore`d).

- **Works with ZERO keys (10 sources):** Wikimedia Commons, Openverse Audio/Images, Library of Congress, Internet Archive (strict PD), NASA, World Bank (`wbgapi`), Our World in Data, IMF DataMapper, GDELT, Playwright (Wikipedia / PIB / PRS / RBI / MOSPI / Wayback).
- **4 Recommended Free Keys:**
  1. `PEXELS_API_KEY` *(4K modern photos + B-roll videos — biggest visual leap)*
  2. `FREESOUND_API_KEY` *(cinema-grade real foley SFX vault)*
  3. `UNSPLASH_ACCESS_KEY` *(magazine-grade editorial photo fallback)*
  4. `DATA_GOV_KEY` *(Smithsonian CC0 + Data.gov.in official India datasets)*
- **Optional Extras:** `PIXABAY_API_KEY`, `FRED_API_KEY`.

---

## 7. Verification & Definition of Done (Har Phase ke Liye)

Har phase tabhi `DONE` maana jayega jab:
1. `python scripts/doctor.py` → **`0 fail | 0 warn`**
2. `python -m unittest discover -s tests` → **saare existing + naye unit tests PASS** (negative-license block, junk-keyword drop, consecutive-repeat block, `uisfx` doc-mode block, zero-duration transcript filter, static-image-as-video motion-delta block!)
3. **Real 60-second end-to-end test render** (`projects/india-china-hook` copy pe):
   - Total render time measured & logged (Target Phase 1: `<10 min`, Target Phase 4: `<3–4 min`!)
   - **Zero** `uisfx` sounds, **zero** consecutive repeated photos, **real moving B-roll** visible & motion-verified, **real `wbgapi` World Bank 1960–2026 chart** verified, **real auditioned foley** confirmed by human ear!
   - `DECISIONS_AND_CHANGELOG.md` updated (per `SKILL.md` rule 4).
   - `policy` / `production_rules.json` updated cleanly before running any new official release build.

---

*Honest Closing Reality Note:* Free/legal stack duniya ke 95% documentary needs cover kar leta hai. Sirf fresh copyrighted TV news clips, latest Bollywood/movie footage, aur paid agency photos (Getty/ANI/PTI/Reuters) legally available nahi hote — aur top independent creators unki jagah **official document highlights + live data charts + animated maps + moody Pexels/Archive B-roll** hi use karte hain.
