# Storyboard, Asset Requests & Audio Plan Schemas

## 1. `asset_requests.json` (Input to `fetch_licensed_assets.py`)
```json
{
  "items": [
    {
      "id": "mao_portrait",
      "mode": "wikipedia_article",
      "query": "Mao Zedong",
      "prefer": ["portrait", "LEAD"],
      "min_width": 500
    },
    {
      "id": "shenzhen_skyline",
      "mode": "commons_search",
      "query": "Shenzhen skyline Futian",
      "min_width": 1200,
      "aspect": "landscape"
    }
  ]
}
```

## 2. `screenshots.json` (Input to `capture_screenshots.mjs`)
```json
{
  "viewport": { "width": 1280, "height": 800, "scale": 1.5 },
  "pages": [
    {
      "id": "ss_famine",
      "url": "https://en.wikipedia.org/wiki/Great_Chinese_Famine",
      "scroll_y": 0,
      "clean_wikipedia": true
    }
  ]
}
```

## 3. `audio_credits.json` (Input to `generate_credits.py`)
```json
{
  "music": [
    {
      "title": "Track Name",
      "artist": "Composer Name",
      "license": "CC BY 4.0",
      "license_url": "https://creativecommons.org/licenses/by/4.0/",
      "source_url": "https://incompetech.com/",
      "attribution": "Music: \"Track Name\" by Composer Name (incompetech.com), Licensed under CC BY 4.0"
    }
  ],
  "sfx": [
    {
      "pack": "Mixkit Free Sound Effects",
      "license": "Mixkit Sound Effects Free License",
      "source_url": "https://mixkit.co/license/#sfxFree"
    }
  ],
  "maps": [
    { "name": "Natural Earth 1:110m", "license": "Public Domain", "source_url": "https://www.naturalearthdata.com/" },
    { "name": "DataMeet India Composite Boundary", "license": "CC BY 4.0", "source_url": "https://github.com/datameet/maps" }
  ]
}
```

## 4. `audio_plan.json` (Input to `mix_real_audio.py`)
```json
{
  "duration": 65.65,
  "bgm_tracks": [
    { "file": "audio_real/track_1.mp3", "start": 0.0, "end": 65.65, "offset": 0.0, "gain": 0.42, "lowpass": 7200 }
  ],
  "duck_db": -10.0,
  "sfx_dir": "audio_real/sfx",
  "sfx_hits": [
    { "t": 1.80, "sfx": "impact_1", "gain": 0.44, "max_dur": 0.9 },
    { "t": 5.60, "sfx": "shutter_1", "gain": 0.52, "max_dur": 0.5 }
  ]
}
```

## 5. Modular Chapter Contract (`chapters/chXX.js`)
Every chapter module exports:
```js
export function drawChapter(stage, t, IMG, state) {
  // t = global film time in seconds (pure deterministic function!)
  // IMG = preloaded map of { assetId: HTMLImageElement }
  // Use drawCover, drawPhotoPrint, drawScreenshotSpotlight, drawWorldMap, etc.
}
```
And every long-form film splits cleanly into `ch00.js`..`ch09.js` so tweaking any 10-second shot only requires re-rendering that single 60s chunk via `render_parallel.mjs --only <chunkIndex>`.
