#!/usr/bin/env python3
"""
Human-Ear SFX Vault Audition Builder (`audition_sfx.py`).
Stitches every clip in `library/catalog.json` (`sfx[]`) into one numbered, comfort-normalized
WAV preview + timestamped text legend so the creator can listen ONCE on headphones and
approve keepers or flag weak clips for removal/replacement.

Outputs (default: `<skill>/qa/` — gitignored so repo stays clean):
  - `sfx_audition.wav`  (48kHz stereo PCM16, 0.7s silence between clips)
  - `sfx_audition.txt`  (# | MM:SS.ss - MM:SS.ss | id | src_dur | clip_dur | family | mood | avoid | license | description)
"""

import argparse
import json
import os
import subprocess
import tempfile
import wave
import numpy as np

SR = 48000
SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CATALOG = os.path.join(SKILL_ROOT, "library", "catalog.json")
DEFAULT_OUT_DIR = os.path.join(SKILL_ROOT, "qa")


def fmt_mmss(sec: float) -> str:
    sec = max(0.0, float(sec))
    m = int(sec // 60)
    rem = sec - m * 60
    return f"{m:02d}:{rem:05.2f}"


def decode_slice(path: str, start: float, dur: float) -> np.ndarray:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp = tf.name
    try:
        cmd = ["ffmpeg", "-y"]
        if start > 0.0:
            cmd += ["-ss", f"{start:.3f}"]
        cmd += ["-i", path, "-t", f"{dur:.3f}", "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", tmp]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with wave.open(tmp, "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            return (np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0).reshape(-1, 2)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def comfort_normalize(clip: np.ndarray, target_db: float, fade_in_s: float = 0.02, fade_out_s: float = 0.08) -> np.ndarray:
    if len(clip) == 0:
        return clip
    out = clip.copy()
    peak = float(np.max(np.abs(out)))
    if peak > 1e-4:
        target = float(10.0 ** (target_db / 20.0))
        gain = min(target / peak, 12.0)  # never boost pure noise floor wildly
        out *= np.float32(gain)
    fi = min(len(out) // 4, int(fade_in_s * SR))
    fo = min(len(out) // 3, int(fade_out_s * SR))
    if fi > 4:
        out[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    if fo > 4:
        out[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    return np.clip(out, -0.98, 0.98)


def main():
    p = argparse.ArgumentParser(description="Stitch universal SFX library into one numbered audition WAV + legend")
    p.add_argument("--catalog", default=DEFAULT_CATALOG)
    p.add_argument("--out-wav", default=os.path.join(DEFAULT_OUT_DIR, "sfx_audition.wav"))
    p.add_argument("--out-txt", default=os.path.join(DEFAULT_OUT_DIR, "sfx_audition.txt"))
    p.add_argument("--gap", type=float, default=0.7, help="Silence gap between clips in seconds")
    p.add_argument("--max-sec", type=float, default=2.5, help="Max preview length per SFX clip")
    p.add_argument("--amb-sec", type=float, default=2.5, help="Preview length for ambient/long bed clips")
    args = p.parse_args()

    with open(args.catalog, "r", encoding="utf-8-sig") as f:
        cat = json.load(f)
    sfx_items = cat.get("sfx") or []
    if not sfx_items:
        raise SystemExit(f"No SFX entries found in {args.catalog}")

    gap = np.zeros((max(0, int(round(args.gap * SR))), 2), dtype=np.float32)
    chunks = []
    legend = [
        "EDITORIAL DOC STUDIO — UNIVERSAL 80% SFX AUDITION TRACK",
        f"Catalog: {args.catalog} | Clips: {len(sfx_items)} | Gap: {args.gap:.2f}s",
        "Levels comfort-normalized: SFX peak -6 dBFS, ambient beds peak -14 dBFS (just for listening).",
        "Format: # | START - END | ID | src_dur -> clip_dur | family | mood | avoid | license | description",
        "-" * 110,
    ]
    cursor = 0.0
    missing = []

    for idx, item in enumerate(sfx_items, 1):
        sid = item["id"]
        rel = item.get("file", "")
        fp = rel if os.path.isabs(rel) else os.path.join(SKILL_ROOT, rel)
        if not os.path.exists(fp):
            missing.append(sid)
            legend.append(f"{idx:02d} | MISSING FILE | {sid} | {rel}")
            continue

        src_dur = float(item.get("duration_sec") or 0.0)
        fam = str(item.get("family") or "-")
        is_amb = fam == "ambience" or sid.startswith("amb_")
        if is_amb:
            clip_dur = min(src_dur or args.amb_sec, args.amb_sec)
            start_off = min(2.0, src_dur * 0.15) if src_dur > 10.0 else 0.0
            target_db = -14.0
        else:
            hint = float(item.get("max_dur_hint") or args.max_sec)
            clip_dur = min(max(0.25, hint), args.max_sec)
            if src_dur > 0:
                clip_dur = min(clip_dur, src_dur)
            start_off = min(1.0, src_dur * 0.1) if src_dur > 10.0 else 0.0
            target_db = -6.0

        raw = decode_slice(fp, start_off, clip_dur)
        normed = comfort_normalize(raw, target_db=target_db)
        actual_dur = len(normed) / SR
        t0, t1 = cursor, cursor + actual_dur
        chunks.append(normed)
        if idx < len(sfx_items):
            chunks.append(gap)
            cursor = t1 + (len(gap) / SR)
        else:
            cursor = t1

        mood = ",".join(item.get("mood") or []) or "-"
        avoid = ",".join(item.get("avoid_moods") or []) or "-"
        lic = item.get("license") or "-"
        desc = item.get("what_it_is") or ""
        legend.append(
            f"{idx:02d} | {fmt_mmss(t0)} - {fmt_mmss(t1)} | {sid:<18} | "
            f"{src_dur:6.2f}s -> {actual_dur:4.2f}s | {fam:<10} | mood={mood} | avoid={avoid} | {lic} | {desc}"
        )

    full = np.concatenate(chunks, axis=0) if chunks else np.zeros((SR, 2), dtype=np.float32)
    os.makedirs(os.path.dirname(os.path.abspath(args.out_wav)), exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.out_txt)), exist_ok=True)

    pcm = (np.clip(full, -0.99, 0.99) * 32767.0).astype(np.int16)
    with wave.open(args.out_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    legend.append("-" * 110)
    legend.append(f"TOTAL LENGTH: {fmt_mmss(len(full) / SR)} ({len(full) / SR:.2f}s) | MISSING: {len(missing)}")
    with open(args.out_txt, "w", encoding="utf-8") as f:
        f.write("\n".join(legend) + "\n")

    mb = os.path.getsize(args.out_wav) / 1024 / 1024
    print(f"AUDITION READY: {args.out_wav} ({mb:.2f} MB, {len(full)/SR:.2f}s, {len(sfx_items)-len(missing)}/{len(sfx_items)} clips)")
    print(f"LEGEND: {args.out_txt}")
    if missing:
        print(f"MISSING: {', '.join(missing)}")


if __name__ == "__main__":
    main()
