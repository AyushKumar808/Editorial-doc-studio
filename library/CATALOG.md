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
| ID | Dur | Family | Mood | Avoid | Gain/Max | Use |
| :--- | :---: | :--- | :--- | :--- | :---: | :--- |
| `impact_1` | 4.06s | impact | tension, reveal, proof, bureaucracy, data, neutral | - | `0.44` / `0.9s` | Headline slams, stamp drops (PENDING / 80 APPROVALS), key number pops, year reveals. |
| `impact_2` | 7.93s | impact | somber, tension, reveal, history, crisis | upbeat, comedy | `0.46` / `1.4s` | Opening frame 0.00s, chapter titles, major tragedy/crisis reveals, closing thesis drop. |
| `impact_3` | 4.87s | stamp | bureaucracy, verdict, proof, tension, reveal | peaceful, reflection | `0.52` / `1.0s` | Hard stamp hits (CLOSED, NOT THE SAME START, NEAR DEFAULT, PROOF., 5.6x GAP). |
| `whoosh_1` | 2.32s | transition | transition, neutral, tension, reveal, data | - | `0.42` / `0.8s` | Chapter switches, fast cuts between contrasting scenes, map pan-ins. |
| `whoosh_2` | 1.33s | transition | transition, fast, data, neutral | famine, mourning, casualties | `0.4` / `0.65s` | Quick 1.5–2.5s hook cuts, split-screen entries, side-by-side flips. |
| `whoosh_3` | 1.1s | transition | transition, map, neutral, data | famine, mourning | `0.4` / `0.65s` | Timeline jumps, rapid photo card slides, animated flight arc launches. |
| `swoosh_1` | 0.78s | transition | data, transition, neutral | tragedy, famine, mourning, partition, casualties | `0.4` / `0.6s` | Subtle pop-in cards, rankings strip items, lightweight blueprint/label reveals. |
| `paper_1` | 1.09s | paper | archive, proof, bureaucracy, history, neutral | - | `0.48` / `0.8s` | Opening paper plates, Polaroid photo placements, dossier/screenshot card flips. |
| `paper_2` | 0.45s | paper | archive, transition, reveal, history | mourning | `0.58` / `0.9s` | Diagonal torn-paper wipe transitions (`drawPaperTearWipe` before→after city/era reveals). |
| `shutter_1` | 0.63s | camera | archive, proof, history, neutral | - | `0.48` / `0.5s` | Archival portrait drops (`drawPhotoPrint`), freeze-frames, evidence pop-ins. |
| `shutter_2` | 0.35s | camera | proof, data, archive, neutral | mourning | `0.5` / `0.5s` | Live Wikipedia/IMF screenshot reveals (`drawScreenshotSpotlight`), fast photo pairs. |
| `riser_1` | 2.57s | riser | tension, reveal, crisis | mourning, reflection | `0.32` / `1.8s` | 1.5–2.0s right BEFORE main title cards, big turning points, or final question reveal. |
| `marker_1` | 1.87s | annotation | proof, data, archive, neutral | - | `0.42` / `0.8s` | Yellow highlighter sweeps on screenshots, `drawMarkerStrip` reveals, chart annotations. |
| `coin_1` | 1.02s | money | economy, data, wealth, reveal | tragedy, famine, partition, casualties, mourning, disaster | `0.4` / `0.8s` | GDP/wealth stats, gold reserves, bailouts, salary/trade money comparisons. |
| `clock_1` | 23.01s | time | tension, bureaucracy, crisis, waiting, history | - | `0.22` / `2.4s` | Countdown tension (2–3 weeks forex left), long delays, bureaucratic wait/License Raj. |
| `typewriter_1` | 26.31s | archive | archive, history, proof, bureaucracy, neutral | - | `0.24` / `1.6s` | Historical dates typing in, archival dossiers, newspaper/report excerpts. |
| `amb_city_distant` | 167.59s | ambience | ambience, urban, night, modern, neutral | ancient, forest, wilderness | `0.22` / `30.0s` | Auto-fetched ambient for 'distant city ambience night' |
| `pencil_scribble` | 1.2s | annotation | archive, map, proof, data, neutral | - | `0.44` / `1.0s` | Hand-drawn map circles, underlines, chart notes, dossier sketches. |
| `wood_knocks` | 2.44s | foley | archive, history, reveal, bureaucracy, neutral | - | `0.44` / `1.0s` | Date reveals, chapter beats, wooden stamp accents, subtle chart ticks. |
| `mechanism` | 1.0s | foley | bureaucracy, data, history, tension, neutral | mourning, reflection | `0.44` / `1.0s` | Timeline transitions, bureaucratic/institutional mechanisms, infographic snaps. |
| `stamp_thud` | 5.23s | stamp | bureaucracy, verdict, proof, archive, history | mourning | `0.4` / `2.0s` | Verdict stamps (CLOSED, PENDING, APPROVED), document certification, official notices. |
| `folder_drop` | 0.77s | foley | bureaucracy, proof, archive, tension, verdict | peaceful | `0.4` / `0.77s` | Dossier drops, thick report/file slams, evidence reveals, case-file openings. |
| `amb_room_tone` | 284.34s | ambience | ambience, somber, archive, tension, neutral | - | `0.22` / `30.0s` | Subtle bed under dramatic pauses, BGM emotional dropouts, archival office/indoor narration. |
| `amb_wind_low` | 58.0s | ambience | ambience, somber, history, calm, nature, neutral | fast, industrial | `0.22` / `30.0s` | Calm outdoor/rural/historical reflection beds, landscape establishing shots. |

## 3. Maps (`assets/`)
| ID | File | License | Use |
| :--- | :--- | :--- | :--- |
| `asia_geo` | `assets/asia_geo.js` | Natural Earth (Public Domain) + DataMeet India (CC BY 4.0) | ALL map scenes — India is always drawn ON TOP of neighbors for accurate respectful borders. |

## Add New Asset
`python "skills/editorial-doc-studio/scripts/library_db.py" add --type sfx --id bell_1 --file path\to\bell.mp3 --what "..." --when "..." --license "Mixkit Sound Effects Free License" --tags bell,chime`
