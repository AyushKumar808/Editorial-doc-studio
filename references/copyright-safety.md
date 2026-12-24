# Copyright, Content ID & YouTube Monetization Safety

**Single Source of Truth** for licensing & source rules. Practical creator checklist (not legal advice): **YouTube Audio Library** and **Public Domain** carry the lowest automated Content ID risk.

## 1. Photos (`assets_manifest.json`)
- **ALLOWED (`fetch_licensed_assets.py`):** Public Domain (`PD`, `PD-old`, `PD-US`, `PD-China`, `PD-India`, `CC0`), `CC BY` (`2.0–4.0`, attribution **required**), `CC BY-SA` (`2.0–4.0`, attribution + license URL **required**), `GODL-India` (credit govt. source), `Unsplash` (manual review), or Pexels via the API after reviewing [license](https://www.pexels.com/license/) and [credit guidance](https://help.pexels.com/hc/en-us/articles/900005851903-How-should-I-give-credit-Can-I-use-your-logo). Credit the creator and link the Pexels page. Check sensitive portrayals, brands and identifiable people. Never redistribute standalone files. For [Openverse images](https://docs.openverse.org/meta/media_properties/api.html), inspect the original landing page, author, reuse terms and license version before approval.
- **BLOCKED:** Any `NC` (`BY-NC`, `BY-NC-SA`, `BY-NC-ND`), any `ND` (edits/crops violate ND), `Fair use`, `Copyrighted`, `All rights reserved`, `Unknown`, `Permission required`; watermarked agencies (**Getty, Shutterstock, Alamy, iStock, Reuters, AP, AFP, ANI, PTI**); paywalled press graphics (FT/Economist/NYT) or competing YouTube frames.

## 2. Live Web Screenshots
- Safe sources: **Wikipedia** (`CC BY-SA 4.0`, keep URL visible & credit Wikipedia) and official/open portals (`IMF`, `World Bank`, `RBI`, `MOSPI`, `Census of India`, `BLS`, `Our World in Data` `CC BY 4.0`, `Data.gov.in`).
- Always add transformative value (narration, highlight sweep, comparison, source URL strip). Never show a full article verbatim without commentary.

## 3. Background Music (BGM)
- **Tier 1 (safest):** YouTube Audio Library; Public Domain / CC0 recordings (Musopen CC0, FreePD).
- **Tier 2 (safe with attribution):** Kevin MacLeod / Incompetech (`CC BY 4.0`, reliable mirror `https://archive.org/details/abook-music-incompetech-cc-by-4.0` if `freepd.com` times out — paste exact credit); Pixabay Music (keep PDF license certificate for claim release).
- **Tier 3 (do NOT monetize):** SoundCloud/Jamendo `CC BY-NC-SA` (e.g., non-commercial *Infraction* releases), Bollywood/Hollywood OSTs, news themes, unverified "no copyright" re-uploads.

## 4. Sound Effects (SFX)
- **Mixkit Free License** (`mixkit.co/license/#sfxFree`): commercial YouTube OK, logged in `audio_credits.json`.
- **Freesound CC0** & **Openverse Audio API** (`fetch_openverse_sfx.py`): auto-fetch allows **only** `CC0`, `PDM`, `CC BY` (`--allow-sa` optional); `CC BY-NC` stays hard-blocked.
- **No scraping:** Pixabay Music & Mixkit have no official public audio API — never scrape or bypass; download manually, drop in `library/bgm/` or `library/sfx/`, register via `library_db.py add`.
- **Avoid:** Movie packs, trademarked UI chimes (iPhone/Netflix/Windows), TV news stingers.

## 5. Maps & Vectors
- **Natural Earth** (`naturalearthdata.com`): Public Domain.
- **DataMeet India** (`github.com/datameet/maps`): `CC BY 4.0` — credit `DataMeet India` in description.

## 6. Pre-Publish Checklist
- [ ] Zero `NC`/`ND`/`unknown`/watermarked items in `assets_manifest.json` or `audio_credits.json`
- [ ] `YOUTUBE_DESCRIPTION_CREDITS.txt` generated via `generate_credits.py` (`0` warnings) and pasted in YouTube description
- [ ] Proof screenshots visibly show source URL; `CC BY-SA` photos include license URL
