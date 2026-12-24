"""Prepare a frame-addressable, silent video insert for the Canvas engine."""
import argparse
import json
import math
import subprocess
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("--out", required=True, type=Path, help="assets/clip.frames.json")
    p.add_argument("--start", type=float, required=True, help="Global timeline seconds")
    p.add_argument("--offset", type=float, default=0)
    p.add_argument("--duration", type=float, required=True)
    p.add_argument("--fps", default=24, type=int)
    a = p.parse_args()
    if not a.out.name.endswith(".frames.json") or min(a.start, a.offset) < 0 or min(a.duration, a.fps) <= 0:
        p.error("Use a .frames.json output and valid times")
    folder = a.out.with_suffix("")
    folder.mkdir(parents=True, exist_ok=False)
    n = math.ceil(a.fps*a.duration)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(a.offset), "-i", str(a.source),
                    "-an", "-vf", f"fps={a.fps},scale='min(1920,iw)':-2",
                    "-frames:v", str(n), "-q:v", "2", "-start_number", "0",
                    str(folder/"%05d.jpg")], check=True)
    if not (folder/f"{n-1:05d}.jpg").is_file():
        raise SystemExit("Footage ends before the requested out point")
    a.out.write_text(json.dumps(dict(start=a.start, end=a.start+a.duration, fps=a.fps,
                                     count=n, directory=folder.name, offset=a.offset)), encoding="utf8")


if __name__ == "__main__":
    main()
