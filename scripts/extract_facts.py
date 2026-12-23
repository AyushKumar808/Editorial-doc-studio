#!/usr/bin/env python3
"""
Deterministic Per-Chapter Fact Extractor (`extract_facts.py`)
NO AI guessing! Uses pure regex on ONE small chapter window [start, end] (60–120s)
to extract exact verbatim quotes containing numbers, dates, units, percentages,
or negations (`nahi` / `not` / `no`) into `facts_chXX.json`.
If `--script` is given, the original script ALWAYS overrides Whisper text!
"""

import argparse
import json
import os
import re

FACT_RE = re.compile(
    r"(\d[\d,./%-]*|\b(?:crore|karod|karor|lakh|lac|million|billion|trillion|tonne|ton|percent|percentage|saal|decade|dashak|generation|minute|weeks?|hafte|nahi|nhi|nahin|not|never|no|only)\b|نہیں|नहीं)",
    re.I,
)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--words", required=True, help="Path to words.json")
    p.add_argument("--chapter", required=True, help="Chapter ID, e.g. ch06")
    p.add_argument("--start", type=float, required=True)
    p.add_argument("--end", type=float, required=True)
    p.add_argument("--script", help="Optional original script text slice for this chapter (overrides Whisper!)")
    p.add_argument("--out", required=True, help="Output facts_chXX.json path")
    args = p.parse_args()

    facts = []
    if args.script and os.path.exists(args.script):
        raw_lines = [ln.strip() for ln in open(args.script, "r", encoding="utf-8") if ln.strip()]
        for i, ln in enumerate(raw_lines):
            hits = [m.group(0) for m in FACT_RE.finditer(ln)]
            if hits:
                facts.append({
                    "id": f"{args.chapter}_f{len(facts)+1:02d}",
                    "t0": args.start, "t1": args.end,
                    "source": "user_script",
                    "raw_quote": ln,
                    "matched_tokens": hits,
                    "display_value": "",
                    "screenshot_value": "",
                    "conflict_note": "",
                    "status": "NEEDS_CHECK",
                })
    else:
        data = json.load(open(args.words, "r", encoding="utf-8"))
        for s in data.get("segments", []):
            st, en = float(s["start"]), float(s["end"])
            if st < args.start or st >= args.end:
                continue
            txt = (s.get("text") or "").strip()
            hits = [m.group(0) for m in FACT_RE.finditer(txt)]
            if hits:
                facts.append({
                    "id": f"{args.chapter}_f{len(facts)+1:02d}",
                    "t0": round(st, 2), "t1": round(en, 2),
                    "source": "whisper_stt",
                    "raw_quote": txt,
                    "matched_tokens": hits,
                    "display_value": "",
                    "screenshot_value": "",
                    "conflict_note": "",
                    "status": "NEEDS_CHECK",
                })

    out = {
        "chapter": args.chapter,
        "start": args.start,
        "end": args.end,
        "source_mode": "user_script" if args.script else "whisper_stt",
        "facts": facts,
        "note": "Check each claim against the narration and a captured source. Supply source_id and evidence_quote before marking verified. See references/production.md.",
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"EXTRACTED {len(facts)} candidate fact/negation lines for {args.chapter} ({args.start:.1f}-{args.end:.1f}s) -> {args.out}")


if __name__ == "__main__":
    main()
