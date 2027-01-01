#!/usr/bin/env python3
"""
Automatic Subtitle Generator (`make_captions.py`): `words.json` -> `captions.js`.
Produces clean, readable 1-2 line editorial documentary subtitle cues with:
  - Punctuation / natural pause chunking
  - Configurable max chars & duration (safe for 1080p subtitle bar)
  - Optional original script `.txt` text override (when STT misspelled names/numbers)
  - Zero overlaps & strict min-display hold
"""

import argparse
import json
import os
import re


def split_chunks(words: list[dict], max_chars: int, max_dur: float, pause_gap: float) -> list[dict]:
    cues = []
    buf = []
    buf_len = 0

    def flush():
        nonlocal buf, buf_len
        if not buf:
            return
        txt = " ".join(w["word"].strip() for w in buf if w["word"].strip())
        txt = re.sub(r"\s+([,।.?!:;])", r"\1", txt)
        if txt:
            cue_words = [
                {
                    "word": w["word"].strip(),
                    "start": round(float(w["start"]), 2),
                    "end": round(max(float(w["start"]), float(w["end"])), 2),
                }
                for w in buf
                if w["word"].strip()
            ]
            cues.append({
                "start": round(float(buf[0]["start"]), 2),
                "end": round(float(buf[-1]["end"]), 2),
                "text": txt,
                "words": cue_words,
            })
        buf, buf_len = [], 0

    for w in words:
        tok = (w.get("word") or "").strip()
        if not tok:
            continue
        if buf:
            gap = float(w["start"]) - float(buf[-1]["end"])
            dur = float(w["end"]) - float(buf[0]["start"])
            prev_tok = buf[-1]["word"].strip()
            end_punct = prev_tok.endswith((".", "!", "?", "।", "॥"))
            soft_punct = prev_tok.endswith((",", ";", ":", "—")) and buf_len >= max_chars * 0.52
            if gap >= pause_gap or end_punct or soft_punct or (buf_len + 1 + len(tok) > max_chars) or (dur > max_dur):
                flush()
        buf.append(w)
        buf_len += (1 if buf_len else 0) + len(tok)
    flush()
    return cues


def cues_from_script(script_text: str, total_dur: float, max_chars: int) -> list[dict]:
    # Split cleanly into clauses/sentences and distribute proportionally by character length
    parts = [p.strip() for p in re.split(r"(?<=[।.!?\n])\s+", script_text.strip()) if p.strip()]
    chunks = []
    for part in parts:
        if len(part) <= max_chars:
            chunks.append(part)
            continue
        words = part.split()
        cur = []
        clen = 0
        for wd in words:
            if cur and clen + 1 + len(wd) > max_chars:
                chunks.append(" ".join(cur))
                cur, clen = [wd], len(wd)
            else:
                cur.append(wd)
                clen += (1 if clen else 0) + len(wd)
        if cur:
            chunks.append(" ".join(cur))
    weights = [max(4, len(c)) for c in chunks]
    wsum = sum(weights) or 1
    t = 0.0
    out = []
    for c, wt in zip(chunks, weights):
        dt = (wt / wsum) * total_dur
        out.append({"start": round(t, 2), "end": round(min(total_dur, t + dt), 2), "text": c})
        t += dt
    return out


def cues_from_segments(segs: list[dict], max_chars: int) -> list[dict]:
    out = []
    for s in segs:
        txt = (s.get("text") or "").strip()
        if not txt:
            continue
        st, en = float(s["start"]), float(s["end"])
        if len(txt) <= max_chars:
            out.append({"start": round(st, 2), "end": round(en, 2), "text": txt})
            continue
        sub = cues_from_script(txt, max(0.4, en - st), max_chars)
        for c in sub:
            out.append({"start": round(st + c["start"], 2), "end": round(st + c["end"], 2), "text": c["text"]})
    return out


def normalize_cues(cues: list[dict], duration: float, min_hold: float) -> list[dict]:
    cues = [c for c in cues if c.get("text")]
    cues.sort(key=lambda c: c["start"])
    for i, c in enumerate(cues):
        c["start"] = max(0.0, min(duration, float(c["start"])))
        c["end"] = max(c["start"] + min_hold, float(c["end"]))
        if i + 1 < len(cues) and c["end"] > cues[i + 1]["start"]:
            c["end"] = max(c["start"] + 0.25, round(cues[i + 1]["start"] - 0.04, 2))
        c["end"] = round(min(duration, c["end"]), 2)
        c["start"] = round(c["start"], 2)
        if c.get("words"):
            for w in c["words"]:
                w["start"] = round(max(c["start"], min(c["end"], float(w["start"]))), 2)
                w["end"] = round(max(w["start"], min(c["end"], float(w["end"]))), 2)
    return [c for c in cues if c["end"] > c["start"]]


def main():
    p = argparse.ArgumentParser(description="Compile words.json (or script.txt) into captions.js")
    p.add_argument("--words", required=True, help="Path to words.json from transcribe_words.py")
    p.add_argument("--script", help="Optional proofread script .txt (overrides STT spelling; time-distributed)")
    p.add_argument("--out", required=True, help="Output captions.js path")
    p.add_argument("--max-chars", type=int, default=72)
    p.add_argument("--max-dur", type=float, default=5.0)
    p.add_argument("--pause-gap", type=float, default=0.55)
    p.add_argument("--min-hold", type=float, default=0.9)
    p.add_argument("--offset", type=float, default=0.0, help="Optional timeline shift in seconds")
    args = p.parse_args()

    data = json.load(open(args.words, "r", encoding="utf-8"))
    dur = float(data.get("duration") or 0.0)
    if dur <= 0 and data.get("segments"):
        dur = float(data["segments"][-1]["end"])

    if args.script:
        txt = open(args.script, "r", encoding="utf-8").read()
        raw = cues_from_script(txt, dur, args.max_chars)
        src_mode = "script_proportional"
    elif data.get("words"):
        raw = split_chunks(data["words"], args.max_chars, args.max_dur, args.pause_gap)
        src_mode = "whisper_words"
    else:
        raw = cues_from_segments(data.get("segments") or [], args.max_chars)
        src_mode = "whisper_segments"

    if args.offset:
        for c in raw:
            c["start"] += args.offset
            c["end"] += args.offset
        dur += max(0.0, args.offset)

    cues = normalize_cues(raw, max(dur, max((c["end"] for c in raw), default=0.0)), args.min_hold)
    lines = ["// AUTO-GENERATED by scripts/make_captions.py — review spelling/numbers against original script!", "export const CAPTIONS = ["]
    for i, c in enumerate(cues):
        # Strict valid JSON array (NO trailing comma!) so studio/editorial.py parses `words[]` natively
        comma = "," if i < len(cues) - 1 else ""
        lines.append("  " + json.dumps(c, ensure_ascii=False) + comma)
    lines.append("];\n")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"CAPTIONS WRITTEN: {args.out} ({len(cues)} cues, mode={src_mode}, dur={dur:.2f}s)")


if __name__ == "__main__":
    main()
