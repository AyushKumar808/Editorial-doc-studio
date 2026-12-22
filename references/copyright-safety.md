# Copyright, Content ID & YouTube Monetization Safety Policy

This skill enforces strict, conservative licensing so channels can **upload and monetize safely on YouTube** with minimum risk of copyright strikes or Content ID claims.

> **Honest legal note:** This is a practical creator licensing checklist, not legal advice. Even properly licensed free music can occasionally receive automated Content ID claims if someone fraudulently registers it — **YouTube Audio Library** and **Public Domain** assets are the lowest-risk options.

---

## 1. Archival & Modern Photos (`assets_manifest.json`)

### ALLOWED Licenses (Auto-Accepted by `fetch_licensed_assets.py`)
| License | Commercial YouTube Monetization? | Attribution Required? |
| :--- | :---: | :---: |
| **Public Domain** (`PD`, `PD-old`, `PD-US`, `PD-China`, `PD-India`, `CC0`) | YES | Recommended |
| **CC BY** (`2.0`, `2.5`, `3.0`, `4.0`) | YES | **REQUIRED** in description |
| **CC BY-SA** (`2.0`, `3.0`, `4.0`) | YES (editorial use) | **REQUIRED** + license link |
| **GODL-India** (Govt. Open Data License – India) | YES | **REQUIRED** (credit govt. source) |
| **Unsplash / Pexels** (free license, manually logged) | YES | Recommended (never redistribute standalone) |

### STRICTLY BLOCKED (Auto-Rejected!)
- Any license containing **`NC`** (`NonCommercial`: `CC BY-NC`, `CC BY-NC-SA`, `CC BY-NC-ND`)
- Any license containing **`ND`** (`NoDerivatives`: modifying/cropping/grading into a video violates ND!)
- `Fair use`, `Copyrighted`, `All rights reserved`, `Unknown`, `Permission required`
- Watermarked agencies: **Getty Images, Shutterstock, Alamy, iStock, Reuters, AP, AFP, ANI, PTI**
- Screenshots of copyrighted paid articles / paywalled FT/Economist/NYT graphics or competing YouTube channels

---

## 2. Live Web Screenshots (Editorial Proof Shots)
Safe sources for zoomed educational commentary shots:
- **Wikipedia** articles (`CC BY-SA 4.0` — keep article URL visible in our browser bar & credit Wikipedia in description)
- **Public data / official portals**: `IMF`, `World Bank`, `RBI`, `MOSPI`, `Census of India`, `BLS`, `Our World in Data` (`CC BY 4.0` charts!), `Data.gov.in`
- Always add **transformative value**: narrator explanation, zoomed highlight marker, context comparison, source URL strip. Never display a full article verbatim without commentary.

---

## 3. Background Music (BGM) — Strict Monetization Tiers
1. **Tier 1 — SAFEST (Recommended for monetized channels):**
   - **YouTube Audio Library** (download directly from YouTube Studio → zero Content ID strikes, safe forever!)
   - **Public Domain / CC0 classical & ambient recordings** (Musopen CC0, FreePD)
2. **Tier 2 — SAFE WITH ATTRIBUTION:**
   - **Kevin MacLeod / Incompetech** (`CC BY 4.0`) — verified reliable mirror: `https://archive.org/details/abook-music-incompetech-cc-by-4.0` (useful when `freepd.com` times out on SSL; paste exact credit line in YouTube description)
   - **Pixabay Music** (note: keep the downloaded license certificate PDF; occasionally some tracks are Content ID registered for claim release)
3. **Tier 3 — DO NOT USE ON MONETIZED CHANNELS:**
   - Random SoundCloud / Jamendo tracks marked `CC BY-NC-SA` (e.g. *Infraction* non-commercial releases)
   - Bollywood/Hollywood songs, movie OSTs, news channel themes, or "no copyright" re-upload YouTube channels with no verifiable license page.

---

## 4. Sound Effects (SFX)
- **Mixkit Sound Effects Free License** (`mixkit.co/license/#sfxFree`): royalty-free for commercial YouTube videos, no attribution mandatory (still log in `audio_credits.json` for audit!).
- **Freesound CC0** (`Creative Commons 0`): public domain, safe for commercial use.
- **Avoid:** Movie sound packs, trademarked UI chimes (iPhone/Netflix/Windows boot sounds), TV news stingers.

---

## 5. Maps & Vector Geography
- **Natural Earth** (`naturalearthdata.com`): **Public Domain** — free for all commercial use.
- **DataMeet India composite boundary** (`github.com/datameet/maps`): **CC BY 4.0** — credit `DataMeet India` in description. **Always render India's official composite outline cleanly ON TOP of neighboring polygons.**

---

## 6. Mandatory Pre-Publish Checklist
- [ ] Zero `NC`, `ND`, `unknown`, or watermarked images inside `assets_manifest.json`
- [ ] Zero `NC` / non-commercial BGM tracks inside `audio_credits.json`
- [ ] `YOUTUBE_DESCRIPTION_CREDITS.txt` generated via `scripts/generate_credits.py` and pasted into YouTube description
- [ ] Every Wikipedia/IMF/World Bank screenshot visibly cites its source URL
- [ ] If using **CC BY-SA** photos inside a commercial edit, verify attribution + license URL are clearly listed
