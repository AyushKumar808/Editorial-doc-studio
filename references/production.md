# Production contract

Use `scripts/production_pipeline.py` for delivery. Use individual tools only for diagnosis or to prepare chapter inputs. Each mode runs all earlier checks as needed.

| Mode | Last step | May encode a draft |
| --- | --- | --- |
| `plan` | Check narration, score, external sources, decisions and continuity. Write compact handoffs. | No |
| `prepare` | Compile with strict chapter validation, inspect actual browser frames, motion and evidence. | No |
| `draft` | Render, mix, measure, decode, check credits and assemble the review packet. | Yes |
| `run` | Verify the independent review and release the exact approved edition. | Yes |
| `status` | Recheck the latest approved release against current inputs and reports. Other states exit nonzero. | No |

From the skill directory use `python scripts/production_pipeline.py prepare --project "<project>"`. Install packages from `requirements.txt` and `package.json`. Chrome or Chromium, Node.js, FFmpeg and ffprobe must be available. Use a short project path on Windows. No render or mix is allowed before the requested permission.

## Editing contract

1. Supply one voice file and `input/script.txt`, proofread `captions.js` and `bgm_map.json`. Keep the original caption template. Use only authorized local tracks in the score. For a deliberate absence of music set `bgm_tracks` to an empty list and give a specific `no_music_reason`. Keep the score and voice durations aligned.
2. In `storyboard_spine.json` write `story_anchor.central_question`, `hook_promise`, `tone_palette` and the visual motifs. Give every chapter an `arc_role`, `turn`, `payoff` and `handoff`. Set `from_previous` to the previous chapter ID from the second chapter onward. Chapter times start at zero and must tile the narration.
3. In `work/chXX/` keep `script_chXX.txt`, `facts_chXX.json`, `manifest_chXX.json` and `timeline_chXX.json`. Use `{"facts":[]}` or `{"assets":[]}` for an empty chapter inventory. Check narration even when no automatic fact extraction was requested.
4. For every shot use [the seven decisions](direction.md#required-decisions-before-writing-the-scene) and include `line`, `emotion`, `hierarchy`, `focus` and `movement` inside `direction`. Use `animate` or `hold`. The focus is a visible asset ID or exact stage text. It must survive the reading hold. Concatenate lines in order to reproduce the chapter script. For an unspoken beat use `line: ""` and explain `nonverbal`. For a question, transition or opinion with no factual content explain `nonclaim`. Link narrated facts through `claims` and displayed facts through `proof`. State why a composition recurs in `callback` when needed.
5. Choose at least one `hero: true` beat per chapter. Consider a genuinely different composition in `alternatives` and give the editorial reason in `choice`. Use an alternative action, spatial relationship or evidence type. Avoid applying a fixed visual rotation. Match cuts may preserve a location, scale or direction of travel.
6. For each fact use a unique ID, a verbatim `raw_quote` and `status: "verified"`. Material claims default to critical and require external verification. Document any noncritical exception with `critical: false` and a specific `basis`. Every narrated number still requires checked evidence. A photo of a setting cannot establish a figure.
7. Review media at original size and record each approved use. Check source context, historical date and geography. Respect licensing and attribution. For a screenshot use `kind: "screenshot"` and specify `ocr: [x,y,width,height]` on the relevant proof in **composed 1920 × 1080 coordinates** above the caption band. Crop the source row, separate from added callouts. Draw the same value and publisher as readable stage text. Where a table header supplies the unit, `ocr_value` may specify the literal cell text using the same signed numbers as the callout. Verify the unit and period against the source header. If OCR fails, enlarge the source region or choose clearer evidence.

### Evidence example

The following data is illustrative. Substitute the original source, verified words and exact visible text. A proof and its short publisher badge must remain readable through the reading window.

```json
{
  "proof": [{"at": 62.8, "fact_id": "port_share", "value": "45%", "label": "Port"}],
  "direction": {
    "line": "The port handled 45% of the cargo.",
    "claims": ["port_share"],
    "takeaway": "One port handled almost half the cargo.",
    "emotion": "Surprise at the concentration",
    "hierarchy": "Highlight the port share above the denominator",
    "visual": "Fill one segment of a shared cargo scale",
    "focus": "45%",
    "movement": "animate",
    "evidence": {"role":"data","why":"The port and total use the same time period."},
    "reading": {"ready":62.1,"words":8,"hold":3.5},
    "motion": "The rising segment stops below the halfway marker.",
    "connection": "The quay outline becomes the cargo scale.",
    "sound": {"mode":"accent","why":"Mark the arrival at the measured share.","sync":[62.1]},
    "hero": true,
    "alternatives": ["Follow a single crate through the port."],
    "choice": "The shared scale makes the denominator visible."
  }
}
```

Match the sound sync time to a real cue. Give each citation a `publisher`, public HTTPS `url`, `locator` and short exact `excerpt`. Optional `scope` terms such as `{"year":"2024","country":"India"}` must occur in the excerpt. For derived values set `derived` to true and use for example `"calculation":{"op":"ratio","inputs":[9,20],"scale":2,"places":0}` inside `citation`. Supported operations are `sum`, `difference`, `ratio`, `growth` and `convert`. Scale multiplies by a power of ten before decimal rounding. Growth is (new − old) / old. Inspect the unit, operands and reporting period against the original table.

At least 60% of distinct displayed facts and at least 60% of weighted screen time must independently qualify across the film. Zero displayed facts fails. The screen check counts each time bin once. Credit requires reviewed media contributing at least 15% of pixels or a visible externally checked value with its publisher. The controller compares the composed picture with each relevant element removed. Keep the focus, facts and attribution legible at the start, middle and end of the reading hold. All sampling has blind spots. Review unlabeled visual claims, cropped documents, implied causal links and missing claims in the actual film.

## Sound and export

Plan location beds separately from accents. Keep chapter pacing limits, sync each intended impact within 180 ms and keep UI effects at or below one third of accents. Listen for repetition across chapter boundaries. Use pauses deliberately. Check dialogue clarity under effects, bass, the phone fold-down, quiet spaces, music changes and the ending.

The controller uses real-sfx with voice-safe processing, role stems and masking. Speech, sync, coverage, audibility, variety, headroom, loudness, mono and low-end scores must each exist and reach 8/10. The controller can try one 1.5 dB effects adjustment for a clear speech or audibility issue. Other problems require a targeted edit. Address warnings and pacing trade-offs in review. The H.264/AAC master must pass stream sync, integrated loudness of −14 ±1 LUFS, true peak at or below −1 dBTP, full decode and sampled picture comparisons.

## Long projects and repairs

Before authoring, use `pack_worker_brief.py` with the chapter slice. After planning, use one `.production/<revision>/chXX.md` handoff at a time. It includes the last five beats, the next opening, the current promise and evidence counts. Open the matching chapter file when detail is needed. Keep raw tool logs on disk.

Every run records status and stage receipts. If blocked, read `.production/repair.json` and the named log, fix the first cause in authored material and rerun the same mode. Keep successful chapters intact. No blind retries or automatic creative rewrites. If the same issue persists after two targeted edits, surface the exact evidence to the director. Preserve the project and its QA records. Never manually mark a check complete.

Unchanged authenticated stages resume. A change to authored inputs, skill code or the local library starts a new revision. Reusable external row checks across revisions have a one-day lifetime. A fixed edition retains its checked sources. Rendering can reuse unchanged chunks when a self-contained chapter module changes. Shared files invalidate the global cache. Keep chapter-specific drawing in its own module, with shared helpers outside the chapter modules.

## Independent review

The reviewer's private key stays outside the producing account. Set up the public key once. These commands belong to the independent reviewer. Run them from the skill directory on their machine or account.

```powershell
python scripts/release_review.py init --key "<private-dir>/reviewer.key"
```

Install **only** the resulting `reviewer.pub` in the producer's `~/.editorial-doc-studio/`. Protect it and the controller scripts from modification by the production worker when a separate security boundary is required. The controller creates its own local receipt key on first use. Never upload a private key or put it in a project.

Inspect the encoded movie and audio, compare each chapter against sources, examine the flagged times and copy `notes.template.json` to `notes.json`. For each chapter fill all seven areas with a concrete original observation and an absolute time inside the chapter. Explain each accepted warning. List unresolved issues and return for repair if any remain. Sign only after resolving every issue.

```powershell
python scripts/release_review.py sign --key "<private-dir>/reviewer.key" --packet "<review-dir>/review.json" --notes "<review-dir>/notes.json"
```

Return `review.signed.json` next to the unchanged `review.json` in the draft directory. The producing account runs `run` then `status`. Only a verified `final/<revision-prefix>/final.mp4` with matching receipts qualifies. A signature establishes who attested to which files. It cannot prove attentive viewing, factual interpretation or audience retention. An operator who controls the code, keys and filesystem can circumvent local checks. Use independent permissions for a stronger boundary.

## Project mix settings

An optional `mix_settings.json` records production-specific sound choices.
For example, `{"sfx_trim_db": 10, "voice_depth": "light"}`.
The trim is bounded to -6 through 12 dB and voice depth accepts light, normal or deep.
Choose levels from the actual mix and critique. All sound and export checks still apply.
Changing this file starts a new production revision.
