# Local Reusable Asset Library (`library/`)

Updated: `2026-12-31` · Prefer `library_db.py search <kw>` / `has <id>` over reading this whole file. Rules: [SKILL.md](../SKILL.md) · Animation API: [engine-api.md](../references/engine-api.md).

## 1. BGM (`library/bgm/` — `db:<id>`)
| ID | Title / Artist | Dur | Mood | Gain | Use | License |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- |
| `db:bgm_somber` | Anguish (Kevin MacLeod (incompetech.com)) | 239.1s | somber, tragic, serious, human-cost, dark-history | `0.35` | Prologue hooks with tragedy/mistakes, famine/crisis history, human cost chapters, reflective narration. | CC BY 4.0 |
| `db:bgm_tension` | Crypto (Kevin MacLeod (incompetech.com)) | 204.07s | tension, mystery, suspense, investigation, bureaucracy, crisis | `0.35` | Economic crises, scandals, red tape/License Raj, debt buildup, secret operations, exposing myths. | CC BY 4.0 |
| `db:bgm_rising` | Ascending the Vale (Kevin MacLeod (incompetech.com)) | 247.64s | rising, hopeful, reform, growth, data-reveal, turnaround | `0.34` | Turning points, reforms, boom/growth stories, modern city reveals, scoreboard data comparisons. | CC BY 4.0 |
| `db:bgm_drive` | The Complex (Kevin MacLeod (incompetech.com)) | 267.76s | drive, industrial, momentum, systems, explainer, fast | `0.32` | Explaining complex systems, manufacturing scale, infrastructure speed, rapid stats/comparisons. | CC BY 4.0 |
| `db:bgm_finale` | Reawakening (Kevin MacLeod (incompetech.com)) | 214.07s | finale, inspiring, conclusion, future, thoughtful | `0.38` | Recap timelines, core thesis lessons, future outlook, closing question end cards. | CC BY 4.0 |

## 2. SFX (`library/sfx/` — `sfx_dir: "db:sfx"`)
| ID | Dur | Tags | Gain/Max | Use |
| :--- | :---: | :--- | :---: | :--- |
| `impact_1` | 4.06s | impact, boom, slam, hit, stamp | `0.44` / `0.9s` | Headline slams, stamp drops (PENDING / 80 APPROVALS), key number pops, year reveals. |
| `impact_2` | 7.93s | impact, sub, deep, trailer, dramatic | `0.46` / `1.4s` | Opening frame 0.00s, chapter titles, major tragedy/crisis reveals, closing thesis drop. |
| `impact_3` | 4.87s | impact, hard-slam, stamp, verdict | `0.52` / `1.0s` | Hard stamp hits (CLOSED, NOT THE SAME START, NEAR DEFAULT, PROOF., 5.6x GAP). |
| `whoosh_1` | 2.32s | whoosh, transition, air, cut | `0.42` / `0.8s` | Chapter switches, fast cuts between contrasting scenes, map pan-ins. |
| `whoosh_2` | 1.33s | whoosh, fast, whip, cut | `0.4` / `0.65s` | Quick 1.5–2.5s hook cuts, split-screen entries, side-by-side flips. |
| `whoosh_3` | 1.1s | whoosh, short, swipe, map | `0.4` / `0.65s` | Timeline jumps, rapid photo card slides, animated flight arc launches. |
| `swoosh_1` | 0.78s | swoosh, ui, card, light | `0.4` / `0.6s` | Subtle pop-in cards, rankings strip items, lightweight blueprint/label reveals. |
| `paper_1` | 1.09s | paper, page-turn, archive, document | `0.48` / `0.8s` | Opening paper plates, Polaroid photo placements, dossier/screenshot card flips. |
| `paper_2` | 0.45s | paper, tear, rip, wipe | `0.58` / `0.9s` | Diagonal torn-paper wipe transitions (`drawPaperTearWipe` before→after city/era reveals). |
| `shutter_1` | 0.63s | shutter, camera, photo, archive | `0.48` / `0.5s` | Archival portrait drops (`drawPhotoPrint`), freeze-frames, evidence pop-ins. |
| `shutter_2` | 0.35s | shutter, snap, screenshot, evidence | `0.5` / `0.5s` | Live Wikipedia/IMF screenshot reveals (`drawScreenshotSpotlight`), fast photo pairs. |
| `riser_1` | 2.57s | riser, build, tension, reveal | `0.32` / `1.8s` | 1.5–2.0s right BEFORE main title cards, big turning points, or final question reveal. |
| `marker_1` | 1.87s | marker, highlight, pen, scribble | `0.42` / `0.8s` | Yellow highlighter sweeps on screenshots, `drawMarkerStrip` reveals, chart annotations. |
| `coin_1` | 1.02s | coin, money, gold, gdp, economy | `0.4` / `0.8s` | GDP/wealth stats, gold reserves, bailouts, salary/trade money comparisons. |
| `clock_1` | 23.01s | clock, tick, countdown, waiting, bureaucracy | `0.22` / `2.4s` | Countdown tension (2–3 weeks forex left), long delays, bureaucratic wait/License Raj. |
| `train_1` | 5.1s | train, rail, infrastructure, transport | `0.34` / `2.2s` | High-speed rail, railway migration, infrastructure & supply-chain movement. |
| `typewriter_1` | 26.31s | typewriter, typing, archival, text, date | `0.24` / `1.6s` | Historical dates typing in, archival dossiers, newspaper/report excerpts. |
| `amb_city_distant` | 167.59s | ambience, ambient, city, distant, field-recording, music, night, people, street, traffic | `0.22` / `30.0s` | Auto-fetched ambient for 'distant city ambience night' |
| `wood_knocks` | 2.44s | wood_knocks | `0.44` / `1.0s` | Historical comparison and date transitions |
| `chain_lock` | 4.2s | chain_lock | `0.44` / `1.0s` | Physical restrictions and closed gates |
| `pencil_scribble` | 1.2s | pencil_scribble | `0.44` / `1.0s` | Documentary detail |
| `gate_latch` | 1.07s | gate_latch | `0.44` / `1.0s` | Documentary detail |
| `mechanism` | 1.0s | mechanical | `0.44` / `1.0s` | Mechanical and administrative transitions |

## 3. Maps (`assets/`)
| ID | File | License | Use |
| :--- | :--- | :--- | :--- |
| `asia_geo` | `assets/asia_geo.js` | Natural Earth (Public Domain) + DataMeet India (CC BY 4.0) | ALL map scenes — India is always drawn ON TOP of neighbors for accurate respectful borders. |

## Add New Asset
`python "skills/editorial-doc-studio/scripts/library_db.py" add --type sfx --id bell_1 --file path\to\bell.mp3 --what "..." --when "..." --license "Mixkit Sound Effects Free License" --tags bell,chime`
