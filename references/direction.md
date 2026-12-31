# Editorial direction and checks

## Required decisions before writing the scene

For each narration beat, record the resulting editorial choices in the shot's `direction` object. When two sentences need different explanations or evidence, give each a separate beat. Use short notes that another editor can act on. Run `director_check.py --project <project> --chapter chXX` on the planned timeline before drawing. The same decisions are checked during chapter validation, compilation, picture QA and render preflight.

1. **Takeaway** — What should a viewer understand from this sentence?
2. **Visual** — Which composition or action explains that takeaway most clearly?
3. **Evidence** — What does this shot actually establish? Identify any limitation, location or date mismatch.
4. **Reading** — When does the last important value settle and how much time remains to read it?
5. **Motion** — What relationship or change does the animation explain? State why a still works when holding.
6. **Sound** — Would a sound help or would the line land better with a pause? Identify the visible sync points.
7. **Connection** — What carries over or changes from the prior scene? For the opening, connect to the promise.

See [the production contract](production.md#editing-contract) for chapter handoffs, claims, reading holds and hero options.

Example shot fragment for a scene running from 60 to 66 seconds. All times are absolute seconds except the length of the hold.

```json
{
  "direction": {
    "line": "Nominal GDP measures the whole economy.",
    "claims": ["gdp_definition"],
    "emotion": "Curiosity about an everyday payment",
    "hierarchy": "The bill leads into the city",
    "focus": "city",
    "movement": "animate",
    "hero": true,
    "alternatives": ["Show a tax ledger from above."],
    "choice": "A familiar purchase makes the scale change clear.",
    "takeaway": "Nominal GDP measures the whole economy.",
    "visual": "Reveal a bill, then expand to the city behind it.",
    "evidence": {"role":"context","why":"The bill illustrates market prices. The next table establishes the amounts."},
    "reading": {"ready":62.1,"hold":3.2,"words":7},
    "motion": "Widen the frame from one payment to the whole market.",
    "sound": {"mode":"accent","why":"Paper meets the desk before the city opens up.","sync":[60.5,62.1]},
    "connection": "Reuse the currency unit from the question as a physical object."
  },
  "media_ids": ["city"],
  "media_use": {"city":"Modern city context"},
  "sfx": [
    {"id":"paper_1","t":60.5,"anchor":"peak","gain_db":-10},
    {"id":"swoosh_1","t":62.1,"anchor":"peak","gain_db":-15}
  ]
}
```

Use `data` with timed proof, `document` for an actual object or document, `context` for relevant setting or `illustration` for explanatory graphics. Document and context shots require reviewed media. Budget at least one second per three foreground words after the reveal, then extend it for units, difficult names and comparisons. A source badge must remain readable with the displayed fact. Keep subtitles out of this word count. Name the change in `direction.callback` if consecutive compositions and motion are intentionally identical.

## External evidence

Use the speaker's script to identify claims. For **each** displayed fact include a unique entry in the chapter facts file and a timed `proof` referencing that ID. Reuse the same ID for repeated displays within a chapter. Use separate entries for different countries, years or measures. A confirmed, current external citation on at least 60% of distinct displayed fact IDs is required across the film. Verify all critical claims externally. User-script-only figures never count toward the external total. When the evidence contradicts the voice, record NEEDS_CHECK and resolve the difference. Do not silently change a figure.

For each external fact, inspect the original data table or article, including reporting period, definition, currency and unit. Use the original publisher where possible. Add a `citation` object to the fact row. Set `publisher` to the exact source badge drawn in the shot. Supply a direct public HTTPS `url`, `locator` (table, row, revision or reporting period) and a short verbatim `excerpt` that includes context and value. Set `derived` to true and include `citation.calculation` for derived units or ratios. Choose a stable article revision, static HTML table, text or JSON endpoint. Use a readable original source when a page requires client-side scripts or PDF extraction.

Run `fact_sources.py --facts <chapter-facts.json>` after setting verified status. The checker fetches each public page once per run and matches whitespace-normalized excerpts. It stores the date and a fingerprint of each checked row. Recheck after changing a claim. The checker evaluates [supported decimal operations](production.md#evidence-example). Review meaning, authority, units and the choice of operands separately. Draw each value and publisher via separate stage.drawText calls. Keep the publisher visible throughout the reading hold. Send the link and locator to credits. A Pexels or Openverse image can establish the setting but never validates a statistic.

The second 60% check estimates whole-film screen time from equal-duration bins of at most one second per shot. A bin counts once if a reviewed external image/clip covers at least 15% of the frame at adequate opacity, or an externally checked value and its source appear together. The film may use pure illustrations and deliberate pauses in the remaining time. Avoid irrelevant filler. Inspect `qa/evidence_report.json` and review cases where overlays hide underlying draws. Canvas sampling cannot determine subject truth, read text embedded in images, or detect every occlusion. For a source screenshot, include an OCR crop of the original value and repeat critical values as readable attributed callouts.

## Composing the shot

Decide what the viewer should know, what could mislead them and what changes while the line is spoken. For a physical process, prefer verified footage. For a ratio, build both quantities on the same scale. For a personal consequence, show a person or the object affected. If only a loosely related photo is available, illustrate the mechanism and label the illustration. A modern image near a historical claim needs a clear date and a reason to be there.

Read the previous five layouts, asset IDs and SFX picks in the chapter brief. Write the chapter's arc_role, one callback and one deliberate change of perspective. Make the transition do something useful. A line can measure a gap, become a route and finally stop at a barrier. Use a fresh idea for the next film. Avoid cycling through templates, arbitrary camera motion, compulsory stamps or flashes. A restrained repeated composition can make a comparison easier.

## Media with provenance

Compare the full-resolution local file against the referenced page. Check author, reuse terms, period, location, subject, and what the shot implies. For a screenshot, add its id, file, title, artist, license, license_url and source_page to the chapter manifest. Preserve a source copy or URL. If uncertain, omit it. The review command records a decision and protects it from silent file or credit changes. It cannot authenticate an unrelated image by inspecting a title.

Example reviews.json keyed by ID (use a real source_page copied from the manifest).

```json
{
  "city": {
    "subject": "Shanghai skyline from the Bund, archival timelapse",
    "uses": ["Shanghai establishing shot"],
    "source_page": "https://commons.wikimedia.org/wiki/File:Shanghai_Bund,_Lujiazui_Skyline_Timelapse.webm"
  }
}
```

Run media_review.py as shown in SKILL.md. For each shot set `"media_ids":["city"], "media_use":{"city":"Shanghai establishing shot"}`. Review once per file across the film, copying the same record into any chapter that references it. When an older import has no digest, compare it against the source before reviewing it. For a replaced file, import a fresh entry under a new ID. A digest mismatch needs investigation.

For a licensed moving insert, run from the skill directory, using a new output name.

```powershell
python scripts/prepare_footage.py project/input/city.webm --out project/assets/city.frames.json --start 12 --duration 6 --offset 3 --fps 24
```

Set the manifest file to city.frames.json and kind to footage. Record origin and permission as above. Use drawCover(ctx, IMG.city, 0, 0, 1920, 1080) during 12 through 18 seconds. This insert carries picture only. The renderer seeks by global time. Use separate IDs for separate excerpts. Keep the frame folder together with its JSON. Direct Canvas capture via --canvas is optional for Canvas-only projects. Use regular capture when DOM layers are visible.

## Charts and mobile reading

Give the completed reveal time before cutting. Keep dates, units and labels next to their values. Prefer a separate shot for a second time series. Use the same baseline, scale and units, and check bars visually. Distinguish forecasts, historical observations and illustrative estimates. Record the original quote, source, displayed value and calculation. Keep unresolved items NEEDS_CHECK. Use the actual number in display_value. Supplying a fact sheet does not independently establish its truth.

For critical values add proof entries inside each shot. The fact_id points to a verified row in that chapter. Use separate stage.drawText calls for the label and the final number. A row compares vertical centers and a column compares horizontal centers. Leave out label for a standalone value. Choose at in global seconds, after the animation settles.

```json
{
  "points": ["The two economies differ in scale"],
  "proof": [
    {"at":23.1,"fact_id":"ch00_f03","label":"China","value":"$21.55T","axis":"row"},
    {"at":23.1,"fact_id":"ch00_f04","label":"India","value":"$4.06T","axis":"row"}
  ]
}
```

The QA report samples each shot plus proof times. Exact text matching covers registered stage text. Pixel probes, draw calls and neighboring labels are useful diagnostics. Inspect the image as well, especially for occlusion, cropped source text, edits within screenshots, timing, and raw Canvas text. The final verifier compares decoded picture samples to these probes. For VFR or third-party exports run separate timing checks.

## Sound direction

Mark a few events listeners should feel. Pick sound from an existing recording, tied to a visible event. Use location ambience for space, foley for objects and subtle UI sounds for small diagram changes. Check the same recording and family across chapters. Pitch variants still share a recording. Keep room around difficult phrases. Prefer the body pacing limits to adding arbitrary ticks to improve the general-purpose sound critic's density score. Review and explain any unresolved critique.

Choose one global music arc. Listen through every change and the ending. Compare levels of the excerpts actually used. Optional reference_rms_db on a bgm_tracks entry calibrates that excerpt before gain, limiting makeup to 24 dB with peak protection. Try -18.5 and gain 0.30, then listen in context. Leave it absent for the original gain path. Use --dialogue controlled for uneven peaks and standard for a previously mastered voice. Rebuild stems when changing the plan. Run --strict-verify for missing, mistimed or phase-sensitive cues. Inspect which cues were judged. Continuous beds have no single onset target. Check the exported stereo AAC, mono fold-down, music under speech, and the loudest and quietest sounds on headphones and a small speaker when available.

### Designing the mix

Use the energy of the older edit where reveals deserve it. Let the narrator carry quieter phrases. A practical body target is 18–22 accents per active minute, within the 16–24 range. The hook range is 20–30. These are editorial starting points to be checked by ear. For a location passage, start a quiet recording slightly before the establishing cut and fade it out over the next transition. Add the relevant bed to the chapter, for example `"ambient":[{"id":"amb_city_distant","t":60,"end":71.2,"gain_db":-17,"fade_in":0.7,"fade_out":1.1}]`. Use a different recording for a different environment. Give a specific `no_ambience_reason` for a chapter of 30 seconds or more without a bed.

Choose `accent` for a visible action, `bed` for continuous atmosphere alone, or `pause` for space free of new effects and beds. Voice and music may continue. Put `sync` on accent shots only, using picture times chosen before picking recordings. Link each to a cue within 180 ms. This is the planning tolerance. The audio verifier checks the much finer timing of the actual transients. Keep UI cues to at most one third of accent hits. Count a multi-layer action as one event. A third use of the same recording in 30 seconds needs a specific cue-level `motif` explanation. Space pauses deliberately and use a single bridge for a boundary.

- Preview local recordings and missing licensed sounds in context. Align an impact's peak, a button's onset and an arrival's landing. Check the timer against the actual motion. Vary the recording, distance or texture before varying pitch.
- Pass `--plan` to inspect resolved picks. Use `--masking --stems --strict-verify` for the actual mix. Measure overlapping sounds, speech, low end, mono loss, audible detail and picture-moment coverage. Music remains continuous and voice-keyed.
- Listen to `audio_review.wav`, then the original sequence in the stereo export. Inspect masking data, missing picture beats, and the most buried or over-loud accents. Adjust the specific cue or bed, rebuild the plan, and increment `--review-round` only after a real revision. Retain the prior scores. Strict verification stops on measured non-pacing axes below 8. The generic pacing score is also reported. Address gaps in context, documenting an intended pause. Use `--strict-critique` to require every scored axis. Review the final audio separately for taste and intelligibility.
