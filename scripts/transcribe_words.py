#!/usr/bin/env python3
"""
Fast N-worker parallel Whisper transcription with word-level timestamps.
Sets temperature=0.0 & condition_on_previous_text=False to prevent Hindi/Hinglish retry loops.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor


def audit_transcript(segs: list[dict], duration: float) -> dict:
    flags = []
    prev_end = 0.0
    prev_norm = ""
    repeat_streak = 0
    # Unexpected scripts for hi/en/hinglish narration (Hangul, Tamil, CJK, replacement chars)
    weird_re = re.compile(r"[\uAC00-\uD7AF\u0B80-\u0BFF\u0C00-\u0C7F\u0D00-\u0D7F\u4E00-\u9FFF\uFFFD]")
    for s in segs:
        st, en, txt = float(s["start"]), float(s["end"]), (s.get("text") or "").strip()
        if st - prev_end > 4.5:
            flags.append({"type": "GAP", "t0": round(prev_end, 2), "t1": round(st, 2), "detail": f"{st - prev_end:.1f}s missing transcript"})
        prev_end = max(prev_end, en)

        if weird_re.search(txt):
            flags.append({"type": "GARBLED_SCRIPT", "t0": st, "t1": en, "detail": txt[:90]})
        toks = txt.split()
        if len(toks) >= 8 and len(set(toks)) / len(toks) < 0.30:
            flags.append({"type": "TOKEN_LOOP", "t0": st, "t1": en, "detail": txt[:90]})
        norm = re.sub(r"\W+", "", txt.lower())
        if norm and norm == prev_norm:
            repeat_streak += 1
            if repeat_streak >= 1:
                flags.append({"type": "REPEAT_LINE", "t0": st, "t1": en, "detail": txt[:90]})
        else:
            repeat_streak = 0
        prev_norm = norm

    if duration - prev_end > 4.5:
        flags.append({"type": "TAIL_GAP", "t0": round(prev_end, 2), "t1": round(duration, 2), "detail": f"{duration - prev_end:.1f}s trailing gap"})
    return {
        "duration": round(duration, 2),
        "segments": len(segs),
        "flags_count": len(flags),
        "needs_original_script_or_manual_check": len(flags) > 0,
        "flags": flags,
    }


def _run_chunk(args):
    idx, wav_path, offset, model_name, lang = args
    import torch
    import whisper
    torch.set_num_threads(3)
    m = whisper.load_model(model_name)
    kwargs = dict(
        task="transcribe",
        fp16=False,
        temperature=0.0,
        condition_on_previous_text=False,
        word_timestamps=True,
        verbose=False,
    )
    if lang and lang != "auto":
        kwargs["language"] = lang
    r = m.transcribe(wav_path, **kwargs)
    segs = []
    words = []
    for s in r.get("segments", []):
        st, en = round(s["start"] + offset, 2), round(s["end"] + offset, 2)
        seg_words = []
        for w in s.get("words") or []:
            wo = {"word": w["word"].strip(), "start": round(w["start"] + offset, 2), "end": round(w["end"] + offset, 2)}
            seg_words.append(wo)
            words.append(wo)
        segs.append({"start": st, "end": en, "text": s["text"].strip(), "words": seg_words})
    return idx, segs, words


def main():
    p = argparse.ArgumentParser(description="Parallel Whisper word-level transcriber")
    p.add_argument("--audio", help="Audio file (required unless --audit-only)")
    p.add_argument("--out", help="Output words.json path")
    p.add_argument("--audit-only", help="Run STT corruption/gap/loop audit on an existing words.json")
    p.add_argument("--model", default="base", choices=["tiny", "base", "small", "medium"])
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--lang", default="hi", help="ISO language code or 'auto'")
    args = p.parse_args()

    if args.audit_only:
        data = json.load(open(args.audit_only, "r", encoding="utf-8"))
        rep = audit_transcript(data.get("segments", []), float(data.get("duration", 0)))
        rp = os.path.splitext(args.audit_only)[0] + "_quality_report.json"
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        print(f"AUDIT: {rep['segments']} segs | {rep['flags_count']} flags -> {rp}")
        for fl in rep["flags"][:15]:
            print(f"  [{fl['type']}] {fl['t0']:.1f}s-{fl['t1']:.1f}s: {fl['detail']}")
        return

    if not args.audio or not args.out:
        p.error("--audio and --out are required unless using --audit-only")

    dur = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", args.audio
    ], text=True).strip())
    workers = max(1, min(args.workers, 1 if dur < 120 else args.workers))
    step = dur / workers
    tmp_dir = tempfile.mkdtemp(prefix="doc_whisper_")
    jobs = []
    t0 = time.time()
    try:
        for i in range(workers):
            s0 = i * step
            wav = os.path.join(tmp_dir, f"c{i}.wav")
            subprocess.run([
                "ffmpeg", "-y", "-ss", f"{s0:.2f}", "-t", f"{step:.2f}",
                "-i", args.audio, "-ar", "16000", "-ac", "1", wav
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            jobs.append((i, wav, s0, args.model, args.lang))

        all_segs, all_words = [], []
        if workers == 1:
            results = [_run_chunk(jobs[0])]
        else:
            with ProcessPoolExecutor(max_workers=workers) as ex:
                results = sorted(ex.map(_run_chunk, jobs), key=lambda x: x[0])
        for _, segs, words in results:
            all_segs.extend(segs)
            all_words.extend(words)
    finally:
        for _, wav, *_ in jobs:
            if os.path.exists(wav):
                os.unlink(wav)
        if os.path.isdir(tmp_dir):
            os.rmdir(tmp_dir)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    h = hashlib.sha256()
    with open(args.audio, "rb") as af:
        for block in iter(lambda: af.read(1048576), b""):
            h.update(block)
    payload = {"audio_sha256": h.hexdigest(), "model": args.model, "duration": round(dur, 3), "language": args.lang, "segments": all_segs, "words": all_words}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    txt_out = os.path.splitext(args.out)[0] + ".txt"
    with open(txt_out, "w", encoding="utf-8") as f:
        for s in all_segs:
            m0, s0 = divmod(int(s["start"]), 60)
            m1, s1 = divmod(int(s["end"]), 60)
            f.write(f"[{m0:02d}:{s0:02d}->{m1:02d}:{s1:02d}] ({s['start']:.2f}-{s['end']:.2f}) {s['text']}\n")
    rep = audit_transcript(all_segs, dur)
    rp = os.path.splitext(args.out)[0] + "_quality_report.json"
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print(f"DONE in {time.time() - t0:.1f}s | dur={dur:.2f}s | {len(all_segs)} segs | {len(all_words)} words | STT flags={rep['flags_count']} -> {args.out}")
    if rep["flags_count"]:
        print(f"  WARNING: Check {rp} (or supply original script .txt to avoid STT errors!)")


if __name__ == "__main__":
    main()
