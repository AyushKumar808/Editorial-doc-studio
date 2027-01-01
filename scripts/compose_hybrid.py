#!/usr/bin/env python3
"""
Deterministic Hybrid B-Roll Compositor (`compose_hybrid.py`).
Premiere/After-Effects-grade layering at blazing FFmpeg speed:
  - `full_bleed` (`width >= 1280`): aspect-safe 1920x1080 crop, editorial grade, subtle film grain,
    optional transparent PNG overlay composited crisply ON TOP (zero double-compression, zero flicker!).
  - `vintage_frame` (`width < 1280`): NEVER stretches blurry 480p-720p archival newsreels!
    Builds dark blurred 1920x1080 backdrop + clean unstretched matte frame (max 1240x720) +
    subtle vintage tone + fine grain + optional archive stamp overlay ON TOP.

Outputs BT.709 `libx264` `yuv420p` `24fps` CFR MP4 (`crf=19`).
"""

import argparse
import json
import subprocess
from pathlib import Path

GRADE_FILTERS = {
    "none": "",
    "editorial_clean": "eq=contrast=1.04:saturation=0.95:brightness=-0.01",
    "archival_history": "eq=contrast=1.06:saturation=0.72:brightness=-0.02,colorbalance=rs=0.04:gs=0.01:bs=-0.04",
    "crisis_tension": "eq=contrast=1.10:saturation=0.68:brightness=-0.04,colorbalance=rs=-0.03:gs=0.0:bs=0.05",
}


SKILL_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FONT_FILE = SKILL_ROOT / "vendor" / "fonts" / "JetBrainsMono-Variable.ttf"


def _ff_escape_path(path: Path) -> str:
    return path.resolve().as_posix().replace(":", "\\:")


def probe_video(path: Path) -> tuple[int, int, float]:
    raw = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,duration", "-show_entries", "format=duration", "-of", "json", str(path)],
        text=True,
    )
    d = json.loads(raw)
    st = (d.get("streams") or [{}])[0]
    dur = float(st.get("duration") or (d.get("format") or {}).get("duration") or 0.0)
    return int(st.get("width") or 0), int(st.get("height") or 0), dur


def build_filter_graph(
    width: int,
    height: int,
    framing: str,
    grade: str = "editorial_clean",
    has_overlay: bool = False,
    grain: int = 4,
    archive_label: str = "",
) -> str:
    mode = ("full_bleed" if width >= 1280 else "vintage_frame") if framing == "auto" else framing
    g_af = GRADE_FILTERS.get(grade, GRADE_FILTERS["editorial_clean"])
    grade_part = f",{g_af}" if g_af else ""
    grain_part = f",noise=alls={int(grain)}:allf=t" if grain > 0 else ""

    if mode == "full_bleed":
        # Cover-crop cleanly to 1920x1080 without distortion or black edges
        base = (
            f"[0:v]fps=24,scale=1920:1080:force_original_aspect_ratio=increase,"
            f"crop=1920:1080,setsar=1{grade_part}{grain_part},"
            f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[bg]"
        )
    else:
        # Vintage archival matte frame over dark blurred 1920x1080 backdrop (zero blurry upscale!)
        draw_lbl = ""
        if archive_label:
            safe_lbl = archive_label.replace("\\", "").replace("'", "").replace(":", "\\:")
            font_opt = f"fontfile='{_ff_escape_path(DEFAULT_FONT_FILE)}':" if DEFAULT_FONT_FILE.is_file() else ""
            draw_lbl = f",drawtext={font_opt}text='{safe_lbl}':x=(w-text_w)/2:y=96:fontsize=24:fontcolor=0xF3E6C8:box=1:boxcolor=0x111318@0.75:boxborderw=10"
        base = (
            f"[0:v]fps=24,split=2[bg_src][fg_src];"
            f"[bg_src]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
            f"gblur=sigma=28,eq=brightness=-0.38:saturation=0.45,setsar=1[blurbg];"
            f"[fg_src]scale=1240:720:force_original_aspect_ratio=decrease,"
            f"pad=iw+28:ih+28:14:14:color=0xEDE5CE@0.92,"
            f"pad=iw+8:ih+8:4:4:color=0x14171D@0.85{grade_part}{grain_part}[framed];"
            f"[blurbg][framed]overlay=(W-w)/2:(H-h)/2-24{draw_lbl},"
            f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[bg]"
        )

    if has_overlay:
        return (
            f"{base};"
            f"[1:v]scale=1920:1080,format=rgba[ov];"
            f"[bg][ov]overlay=0:0:format=auto,"
            f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[vout]"
        )
    return f"{base};[bg]copy[vout]"


def compose_shot(
    video_path: Path,
    out_path: Path,
    overlay_path: Path | None = None,
    duration: float | None = None,
    framing: str = "auto",
    grade: str = "editorial_clean",
    grain: int = 4,
    archive_label: str = "",
) -> dict:
    w, h, src_dur = probe_video(video_path)
    if w <= 0 or h <= 0:
        raise ValueError(f"Invalid video dimensions for {video_path}")
    target_dur = float(duration) if duration else src_dur
    resolved_framing = ("full_bleed" if w >= 1280 else "vintage_frame") if framing == "auto" else framing
    fg = build_filter_graph(
        w, h, resolved_framing, grade=grade, has_overlay=bool(overlay_path), grain=grain, archive_label=archive_label
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(video_path)]
    if overlay_path:
        if overlay_path.suffix.lower() in (".png", ".webp"):
            cmd += ["-loop", "1", "-t", f"{target_dur:.3f}", "-i", str(overlay_path)]
        else:
            cmd += ["-i", str(overlay_path)]
    cmd += [
        "-t", f"{target_dur:.3f}",
        "-filter_complex", fg,
        "-map", "[vout]",
        "-an",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709:fullrange=off",
        "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-movflags", "+faststart",
        str(out_path),
    ]
    subprocess.run(cmd, check=True)
    ow, oh, od = probe_video(out_path)
    return {
        "ok": True,
        "out": str(out_path),
        "input_size": f"{w}x{h}",
        "output_size": f"{ow}x{oh}",
        "duration": round(od, 3),
        "framing": resolved_framing,
        "grade": grade,
        "overlay": bool(overlay_path),
    }


def main():
    p = argparse.ArgumentParser(description="Composite real B-roll video (full-bleed or vintage matte frame) + transparent overlay")
    p.add_argument("--video", required=True)
    p.add_argument("--overlay", help="Optional transparent 1920x1080 PNG or alpha video overlay")
    p.add_argument("--out", required=True)
    p.add_argument("--duration", type=float)
    p.add_argument("--framing", choices=["auto", "full_bleed", "vintage_frame"], default="auto")
    p.add_argument("--grade", choices=list(GRADE_FILTERS.keys()), default="editorial_clean")
    p.add_argument("--grain", type=int, default=4)
    p.add_argument("--label", default="", help="Optional archive badge text (e.g. 'NEWSREEL · 1954')")
    args = p.parse_args()

    res = compose_shot(
        video_path=Path(args.video).resolve(),
        out_path=Path(args.out).resolve(),
        overlay_path=Path(args.overlay).resolve() if args.overlay else None,
        duration=args.duration,
        framing=args.framing,
        grade=args.grade,
        grain=args.grain,
        archive_label=args.label,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
