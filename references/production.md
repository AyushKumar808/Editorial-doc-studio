# Production workflow

This is the V2 contract for authoring. The scripts accept legacy draft projects but the release pipeline requires the following evidence. Work in a trusted, disposable authoring environment with public web access and no signing secrets. Do not execute arbitrary downloaded project code. All times are seconds from the beginning of the cut. Use UTF-8 files.

## What runs automatically

| Gate | Evidence and blocking conditions |
| --- | --- |
| inputs | One input voice, voice hash and duration match, fresh STT audit, documented corrections, captions in range, minimum speech coverage |
| research | Re-extracted candidate coverage, unique facts, reviewed status, quoted source receipts, conflicts resolved, numeric caption coverage |
| assets | Source receipts and image hashes, actual decodable files, license rules, distinct source limits, planned screen time |
| storyboard | Completed spine, valid chapter roles, cut continuity, mode-specific pacing, scene files, numeric checks, music continuity |
| preflight | Dependency doctor, Python interpreter, browser, codecs, fonts, local music and SFX database |
| sources | Fresh Commons metadata and image bytes, live source quotes, screenshot re-capture and comparison |
| compile | Compile once from chapter files. Strict fact checks, JS syntax, SFX IDs, no boundary warnings |
| visual | Start, middle and end of each shot. Readcheck, pixels, disclosure, captions and helper traces. Real media coverage recomputed |
| render | Fresh isolated 24 fps PNG to H.264 chunks. No partial production builds |
| sound | real-sfx, narration key, continuous BGM, cue count, strict event verification and critique PASS |
| credits | Resolved audio, used visual assets, source links, no credit warnings |
| playback | Decoded MP4 specs, stream length, A/V start, loudness, true peak, sampled picture comparison and frozen scenes |
| integrity | Hash the inputs, engine, policy, compiled files and delivery artifacts. Refuse mid-run changes |

Read [production_rules.json](../production_rules.json) for central defaults. Existing per-mode creative pacing rules live in scripts/check_pacing.py. Install policy changes deliberately on both trusted and authoring copies before a new project. Never relax a rule merely to make a failing project pass.

## Prepare

```sh
python pipeline.py prepare --project projects/demo --title "Economic history" --audio narration.wav --script narration.md --lang hi
```

Prepare requires a new folder. It calls init_project, transcribe_words, make_captions and per-chapter extract_facts. Choose `--lang en`, `hi` or `auto`. For very long voiceovers set `--workers 2` if RAM allows. The optional argument `--mode hook` creates an opening of at most 60 seconds. The rest is divided into windows up to 120 seconds. Adjust chapter boundaries before research. Use `seed` to fill missing transcript, starter captions and absent fact files after interruption. Archive stale evidence before regenerating. It will never re-hash a mismatched voice as if transcribed.

The original text lives at input/script.txt. Only use the matching excerpt for the clip. Proofread captions.js, retaining narration timing even when spelling differs. The captions format is an exported array of JSON objects with start, end and text. The original make_captions writer is also accepted. Do not add executable code to captions. Compare every voiced claim against the real audio. Words with incorrect script context cannot be resolved by simply copying an entire script over the timing.

Edit the generated editorial.json once per film. Keep the script hash set by prepare. Example for a film without geographical explanation:

```json
{
  "requirements": {"map": false, "chart": true, "proof": true},
  "not_applicable": {"map": "The story compares prices over time in one city. No routes or geography are explained."},
  "alignment_note": "Checked against the selected voiceover and corrected the dates.",
  "corrections": {"0": "Replayed the flagged interval and restored the date from the recording."},
  "numeric_corrections": {}
}
```

The defaults require all three features. Explain each false value to the independent reviewer. The map rule applies to a geographic explanation, chart to a quantitative comparison and proof to document-based claims. Text evidence is mandatory for factual claims even when a screenshot need not be shown. The corrections keys are zero-based indices into the recomputed transcript flags. Use numeric_corrections to explain a caption number absent from the supplied script, keyed by the normalized number. These are review notes, never automatic proof of accuracy.

## Collect evidence

Use work/ch00/asset_requests_ch00.json and work/ch00/screenshots_ch00.json. The first chapter also accepts the project-level starter filenames when its local config is absent. Use distinct, stable alphanumeric IDs with underscores or hyphens. Check source availability and usage rights before downloading. Installations need trusted TLS certificates in Python and Chromium. Fix missing trust through the host administrator. Never disable verification.

```json
{"items":[{"id":"earth","mode":"commons_title","query":"File:The Earth seen from Apollo 17.jpg","min_width":1000}]}
```

See [storyboard-schema.md](storyboard-schema.md) for search modes. Inspect the result in context, identify whether it is authentic and check author attribution, restrictions and commercial reuse. Acquisition is limited to supported Commons photographs and live browser screenshots for the sourced-media gate. Reusing an existing photo without its V2 receipt will fail. Archive it and acquire again. Never put generated photographs in this pool.

```json
{
  "viewport":{"width":1280,"height":800,"scale":1.5},
  "pages":[{"id":"declaration","url":"https://www.archives.gov/founding-docs/declaration-transcript","target_queries":["1776"]}]
}
```

Run `python pipeline.py collect --project projects/demo`. A research-only page needs no media license field because the screenshot stays private. To use the screenshot on screen add artist, license, license_url and optionally title to the page config after checking permission for the cropped area. This produces a manifest entry. Browser target files use screenshot pixels, including device scale. Use a visible source label and a highlight timed to the spoken evidence. Receipt body text can contain non-public details on private pages. Only use public HTTPS sources. Do not distribute the evidence directory publicly.

Collector saves chapter manifests and individual acquisition receipts. Keep authored entries in chapter manifests when using chapter mode. The compiler regenerates the global manifest from them. Re-running collect updates matching entries. Delete obsolete requests and archive unused assets deliberately. Check all failures before retrying. Source availability, copyright exceptions, complete attribution and authenticity require editorial judgment.

For generated and original work, register an entry in the chapter manifest with id, file, title, artist, kind (`ai` or `original`), license set to `Original` and sha256 of the exact image. Compute a hash with `python -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('image.png').read_bytes()).hexdigest())"`. Disclose AI reconstructions visibly with the letters AI throughout their appearance. Generated contact sheets count as one asset. A crop, derivative or duplicate alias is not a new verified source.

## Review facts

In work/ch00/facts_ch00.json retain all extracted candidates and add other material claims. Change the following fields only after reading the source and confirming the meaning. Examples illustrate the schema. Use actual project timestamps.

```json
{
  "chapter":"ch00", "start":0, "end":60,
  "facts":[{
    "id":"ch00_f01","t0":0,"t1":3.2,"raw_quote":"In Congress, July 4, 1776",
    "source_id":"declaration","evidence_quote":"In Congress, July 4, 1776",
    "display":"1776","value":1776,"status":"verified"
  }]
}
```

For a correction, retain the exact bad transcript in stt_quote, write the corrected narration in raw_quote and add resolution. Never change the underlying transcript just to suppress flags. Record conflict_note for discrepancies. Any derived value, correction, conflict or difference in numeric representation needs a resolution describing the evidence or calculation. Split unrelated claims into supplemental rows with their own sources. A genuine non-factual regex hit without numbers or a displayed value may use non_claim_reason plus verified. The reviewer checks these exceptions. An evidence quote must contain at least eight characters and occur on the live page. A match cannot prove the claim follows from its context.

## Author and render

Fill each story_anchor field, arc_role and hero_style. Update labels. Use a complete ordered shot list per chapter from its exact start to end. Track every image that contributes to a shot, including both sides of a transition. Do not inventory the whole asset library in media_ids. Use kind photo or split_photo only with acquired photos. Use kind illustration for generated or hand-drawn imagery. Build each chapter module per the engine API. Draw through the registered IMG image objects on the main Canvas. Pre-rendering an entire image into a cached texture can prevent evidence detection.

For maps use drawWorldMap. For comparisons use drawIsoBar or drawLineChart. A proof shot uses kind screenshot and drawScreenshotSpotlight with actual highlight boxes and opts.urlLabel. Link every displayed source to a fact via source_id. Keep the template's drawDocSubtitle and readcheck. Use FACTS imports for displayed numbers. Paper cuts, visual transitions and SFX stay in timelines. Choose BGM entries from the local database and use db: IDs and explicit positive gains for continuous coverage. Use registered effects and review audio critique suggestions even if scores pass.

Run check and then run as in README. Direct tests may use `node scripts/render_parallel.mjs projects/demo/index.html --out projects/demo/qa/cut.preview.mp4`. The official run re-renders with its own fresh chunks. Standalone previews are never eligible for publication.

### Measurement limits

- Sourced screen time is the union of photo and proof shot durations. AI time overlaps in a mixed shot. Each percentage also has a sampled check using three equally weighted frame observations per shot. The sourced minimum is 60 percent, AI maximum 20 percent. Each declared asset must change at least 6 percent of pixels in one sample. A source can appear in at most two shots. The proof target is two distinct pages per minute, rounded up when applicable. This is not continuous image recognition.
- The probe redraws each frame without each registered image and compares downsampled pixels. It checks sampled helper use and subtitle bounds. The decoded 32×18 grayscale thumbnails must match the QA render within codec tolerance. A freeze detector checks the picture above the subtitle area. Motion noise, outlined text, hand-coded graphics, incorrect labels and subtle substitutions can still mislead automated checks.
- Creative margin/overlap warnings are recorded for review. Technical blank, clipping and subtitle-zone errors block. The critique must pass even if technical loudness is fine. Final target is −14 ±1 LUFS with true peak at or below −1 dBTP.
- Annual figures, source attribution, on-screen readability, licensing context and the quality of the story remain review responsibilities. See [release.md](release.md).

### Migrating older projects

Work on a copy. Re-transcribe via V2, refresh receipts using collect, add editorial.json, complete the storyboard, migrate evidence rows and regenerate timelines. Do not set hashes on old files to simulate acquisition. Existing drafts remain accessible. Keep generated build directories isolated until sign-off. Archive or remove unused intermediate chunks and stems after review. Never edit a signed run.
