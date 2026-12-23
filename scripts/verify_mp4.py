#!/usr/bin/env python3
"""
Post-render MP4 broadcast verifier:
  - `ffprobe` stream specs & duration
  - `ebur128` integrated loudness check (target ~ -14 LUFS)
  - Extracts evenly spaced decoded frames into `verify_sheet.jpg`
"""

import argparse
import json
import os
import subprocess
import tempfile
from PIL import Image, ImageDraw


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mp4", required=True)
    p.add_argument("--sheet", required=True)
    p.add_argument("--samples", type=int, default=12)
    args = p.parse_args()

    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration,bit_rate,size:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels",
        "-of", "json", args.mp4
    ], text=True))
    dur = float(probe["format"]["duration"])
    sz = int(probe["format"]["size"]) / 1024 / 1024
    print(f"MP4: {args.mp4} | {sz:.2f} MB | dur={dur:.2f}s | streams={probe['streams']}")

    # Full-duration integrated loudness & true-peak check (summary only — no per-frame spam!)
    eb = subprocess.run(
        ["ffmpeg", "-hide_banner", "-xerror", "-i", args.mp4, "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    eb.check_returncode()
    sum_idx = eb.stderr.rfind("Summary:")
    eb_lines = eb.stderr[sum_idx:].splitlines() if sum_idx >= 0 else eb.stderr.splitlines()
    for line in eb_lines:
        s = line.strip()
        if (s.startswith("I:") and "LUFS" in s) or (s.startswith("Peak:") and "dBFS" in s):
            print("LOUDNESS:", s)

    # Decode evenly spaced real spot frames
    n = max(4, args.samples)
    cols = 4
    rows = (n + cols - 1) // cols
    tw, th = 480, 270
    sheet = Image.new("RGB", (cols * tw, rows * th), (10, 12, 16))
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
            gx, gy = (i % cols) * tw, (i // cols) * th
            sheet.paste(im, (gx, gy))
            dr.rectangle([gx, gy + th - 20, gx + 140, gy + th], fill=(0, 0, 0))
            dr.text((gx + 6, gy + th - 16), f"MP4 @ {t:.1f}s", fill=(120, 255, 160))
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    os.makedirs(os.path.dirname(os.path.abspath(args.sheet)), exist_ok=True)
    sheet.save(args.sheet, quality=90)
    print(f"Saved verify sheet: {args.sheet}")


if __name__ == "__main__":
    main()
