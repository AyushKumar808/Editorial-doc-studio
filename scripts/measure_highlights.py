#!/usr/bin/env python3
"""
Exact pixel coordinate measurer for live screenshot highlighter boxes.
Eliminates guessing: detects bar-chart rectangles (`--mode bars`) or
dark text-line Y-bands (`--mode lines`) directly inside Playwright PNGs.
"""

import argparse
import numpy as np
from PIL import Image


def detect_bars(img_path: str, x0: int, y0: int, x1: int, y1: int):
    im = np.asarray(Image.open(img_path).convert("RGB"))
    h_max, w_max = im.shape[:2]
    x1 = x1 or w_max
    y1 = y1 or h_max
    sub = im[y0:y1, x0:x1]
    r, g, b = sub[:, :, 0].astype(int), sub[:, :, 1].astype(int), sub[:, :, 2].astype(int)
    mask = (b > 165) & (r < 75) & (g > 70) & (g < 170)
    col_sum = mask.sum(axis=0)
    bars = []
    in_b, s = False, 0
    for x, v in enumerate(col_sum):
        if v > 12 and not in_b:
            in_b, s = True, x
        elif v <= 12 and in_b:
            in_b = False
            if x - s >= 16:
                ys = np.where(mask[:, s:x].sum(axis=1) > 10)[0]
                bars.append({"x": x0 + s, "y": y0 + int(ys[0]), "w": x - s, "h": int(ys[-1] - ys[0])})
    print(f"Detected {len(bars)} bars in ({x0},{y0})-({x1},{y1}):")
    for i, b in enumerate(bars):
        print(f"  #{i}: x={b['x']}, y={b['y']}, w={b['w']}, h={b['h']}")


def detect_lines(img_path: str, x0: int, y0: int, x1: int, y1: int):
    im = np.asarray(Image.open(img_path).convert("L"))
    h_max, w_max = im.shape[:2]
    x1 = x1 or w_max
    y1 = y1 or h_max
    sub = (im[y0:y1, x0:x1] < 135).sum(axis=1)
    min_ink = max(60, int((x1 - x0) * 0.14))
    lines, in_l, s = [], False, 0
    for y, v in enumerate(sub):
        if v > min_ink and not in_l:
            in_l, s = True, y
        elif v <= min_ink and in_l:
            in_l = False
            if y - s >= 6:
                lines.append({"y_top": y0 + s, "y_bot": y0 + y, "pad_y": y0 + s - 6, "pad_h": (y - s) + 14})
    print(f"Detected {len(lines)} text lines in x={x0}..{x1}, y={y0}..{y1}:")
    for i, ln in enumerate(lines):
        print(f"  Line {i:02d}: y={ln['pad_y']}, h={ln['pad_h']}  (ink {ln['y_top']}..{ln['y_bot']})")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--image", required=True)
    p.add_argument("--mode", choices=["bars", "lines"], required=True)
    p.add_argument("--x0", type=int, default=0)
    p.add_argument("--y0", type=int, default=0)
    p.add_argument("--x1", type=int, default=0)
    p.add_argument("--y1", type=int, default=0)
    args = p.parse_args()
    if args.mode == "bars":
        detect_bars(args.image, args.x0, args.y0, args.x1, args.y1)
    else:
        detect_lines(args.image, args.x0, args.y0, args.x1, args.y1)


if __name__ == "__main__":
    main()
