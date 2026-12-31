#!/usr/bin/env python3
"""
Post-render MP4 broadcast verifier:
  - `ffprobe` stream specs & duration
  - `ebur128` integrated loudness check (target ~ -14 LUFS)
  - Extracts evenly spaced decoded frames into `verify_sheet.jpg`
"""

import argparse
import base64
from fractions import Fraction
from pathlib import Path
import numpy as np
import re
import json
import os
import subprocess
import tempfile
from PIL import Image, ImageDraw


def compare_render(mp4, report_path, probe):
    """Full video decode plus sampled visual parity against actual QA canvas probes."""
    qa = json.loads(Path(report_path).read_text(encoding="utf8"))
    if qa["errors"] or qa["hard_readcheck_issues"] or not qa.get("observed"):
        raise SystemExit("Expected a passing visual QA report with frame signatures")
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    fps = float(Fraction(v["r_frame_rate"]))
    if abs(float(v["duration"])-qa["duration"]) > 1/fps:
        raise SystemExit("Timeline duration and exported video differ")
    expected = {}
    for fr in qa["observed"]:
        expected.setdefault(round(fr["t"] * fps), []).append(fr)
    errors = []
    # Bound memory even for long documentaries.
    cmd = ["ffmpeg", "-v", "error", "-xerror", "-i", mp4, "-an", "-vf",
           "scale=64:36:flags=area", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    previous = prior = None
    flashes, jumps = [], []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as pipe:
        index = 0
        while True:
            frame = pipe.stdout.read(64*36*3)
            if not frame:
                break
            rgb = np.frombuffer(frame,dtype=np.uint8).reshape(36,64,3)[:30].astype(np.int16)
            if previous is not None:
                jump = np.abs(rgb-previous).mean()
                if jump>55:
                    jumps.append(index)
                    if prior is not None and np.abs(rgb-prior).mean()<7:
                        flashes.append(index)
            prior,previous=previous,rgb
            for fr in expected.pop(index, []):
                reference = np.frombuffer(base64.b64decode(fr["green64x30"]), dtype=np.uint8)
                decoded = np.frombuffer(frame, dtype=np.uint8).reshape(36,64,3)[:30,:,1].ravel()
                diff = float(np.abs(decoded.astype(float)-reference).mean())
                if diff > 20:
                    errors.append((fr["t"], round(diff,1)))
            index += 1
    if pipe.returncode or expected or errors:
        raise SystemExit(f"Decode or visual mismatch at {errors[:8]}, missing samples: {list(expected)[:8]}")
    if abs(index - float(v["duration"])*fps)>1:
        raise SystemExit("Truncated export or irregular frame cadence")
    flags=[f"{i/fps:.3f}s: check single-frame flash" for i in flashes]
    flags.extend(f"{i/fps:.3f}s: check rapid picture jumps" for n,i in enumerate(jumps)
                 if n>=3 and i-jumps[n-3] < fps*.5)
    print(f"DECODE OK: {index} frames, {len(qa['observed'])} visual comparisons passed")
    return dict(decoded_frames=index, comparisons=len(qa["observed"]), motion_flags=flags)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mp4", required=True)
    p.add_argument("--report",type=Path)
    p.add_argument("--sheet", required=True)
    p.add_argument("--qa-report", help="Full video decode and sampled comparison against qa_report.json")
    p.add_argument("--mobile", action="store_true", help="Use 360px tiles, with timestamps outside the image")
    p.add_argument("--samples", type=int, default=12)
    p.add_argument("--strict", action="store_true", help="Require 1080p H.264, stereo AAC, sync and mastering targets")
    p.add_argument("--target-lufs", type=float, default=-14)
    p.add_argument("--ceiling-db", type=float, default=-1)
    args = p.parse_args()

    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration,bit_rate,size:stream=codec_type,codec_name,duration,start_time,width,height,r_frame_rate,sample_rate,channels",
        "-of", "json", args.mp4
    ], text=True))
    dur = float(probe["format"]["duration"])
    sz = int(probe["format"]["size"]) / 1024 / 1024
    print(f"MP4: {args.mp4} | {sz:.2f} MB | dur={dur:.2f}s | streams={probe['streams']}")

    # Full-duration integrated loudness & true-peak check (summary only — no per-frame spam!)
    eb = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", args.mp4, "-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    sum_idx = eb.stderr.rfind("Summary:")
    eb_lines = eb.stderr[sum_idx:].splitlines() if sum_idx >= 0 else eb.stderr.splitlines()
    for line in eb_lines:
        s = line.strip()
        if (s.startswith("I:") and "LUFS" in s) or (s.startswith("Peak:") and "dBFS" in s):
            print("LOUDNESS:", s)

    if args.strict:
        v = next((s for s in probe["streams"] if s["codec_type"] == "video"), {})
        a = next((s for s in probe["streams"] if s["codec_type"] == "audio"), {})
        if (v.get("width"), v.get("height"), v.get("codec_name")) != (1920, 1080, "h264"):
            raise SystemExit("Expected 1920x1080 H.264")
        if (a.get("codec_name"), a.get("channels"), a.get("sample_rate")) != ("aac", 2, "48000"):
            raise SystemExit("Expected stereo 48 kHz AAC")
        if any(abs(float(a[k]) - float(v[k])) > .055 for k in ("duration", "start_time")):
            raise SystemExit("Audio/video stream timing mismatch")
        loud = re.search(r"I:\s+(-?[\d.]+) LUFS", eb.stderr[sum_idx:])
        peak = re.search(r"Peak:\s+(-?[\d.]+) dBFS", eb.stderr[sum_idx:])
        if eb.returncode or not loud or not peak or abs(float(loud[1]) - args.target_lufs) > 1 or float(peak[1]) > args.ceiling_db:
            raise SystemExit("Loudness/peak out of range or unavailable")

    if args.report and not (args.qa_report and args.strict and args.mobile):
        raise SystemExit("Production report requires strict mobile and full comparison checks")
    if args.qa_report:
        data=compare_render(args.mp4, args.qa_report, probe)

    # Decode evenly spaced real spot frames
    n = max(4, args.samples)
    cols = 4
    rows = (n + cols - 1) // cols
    tw, th = (360, 203) if args.mobile else (480, 270)
    row_h = th + 22
    sheet = Image.new("RGB", (cols * tw, rows * row_h), (10, 12, 16))
    dr = ImageDraw.Draw(sheet)
    for i in range(n):
        t = ((i + 0.5) / n) * dur
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tmp = tf.name
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", args.mp4, "-frames:v", "1", "-q:v", "2", tmp],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            im = Image.open(tmp).resize((tw, th), Image.Resampling.LANCZOS)
            gx, gy = (i % cols) * tw, (i // cols) * row_h
            sheet.paste(im, (gx, gy))
            dr.rectangle([gx, gy + th, gx + 140, gy + th + 22], fill=(0, 0, 0))
            dr.text((gx + 6, gy + th + 4), f"MP4 @ {t:.1f}s", fill=(120, 255, 160))
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    os.makedirs(os.path.dirname(os.path.abspath(args.sheet)), exist_ok=True)
    sheet.save(args.sheet, quality=90)
    if args.report:
        data.update(streams=probe["streams"], lufs=float(loud[1]), true_peak=float(peak[1]), seconds=dur)
        args.report.write_text(json.dumps(data,indent=2),encoding="utf8")
    print(f"Saved verify sheet: {args.sheet}")


if __name__ == "__main__":
    main()
