"""Independent QA decisions from sampled pixels, helper traces and decoded media."""

from fractions import Fraction
import math
import re
import subprocess
from .common import RULES, command, probe, read, require
from .editorial import coverage, captions


def visual(p, qa, metrics):
    report = read(qa / "qa_report.json")
    tl = read(p / "timeline_master.json")
    shots = tl["shots"]
    media = {a["id"]: a for a in read(p / "assets_manifest.json")["assets"]}
    require(
        report["readcheck_active"]
        and not report["errors"]
        and not report["hard_readcheck_issues"]
        and not report["blank_error"],
        "Visual QA did not pass",
    )
    frames = report["evidence"]
    require(
        len(frames) == len(shots) * 3 == report["sampled_frames"] and report["shots"] == len(shots),
        "Incomplete QA evidence",
    )
    req = read(p / "editorial.json")["requirements"]
    cues = captions(p)
    features = set()
    observed = []
    metrics.update(sampled_frames=len(frames), warnings=report["warn_readcheck_issues"])
    real_time = ai_time = 0
    for i, s in enumerate(shots):
        batch = frames[3 * i : 3 * i + 3]
        declared = set(s.get("media_ids", []))
        visible = set()
        events = set()
        highlights = set()
        for frame in batch:
            t = frame["time"]
            require(s["t"] <= t < s["end"], f"Sample outside shot {i}")
            items = frame["visible"]
            require(
                not (items.keys() - declared), f"Undeclared images at {t}: {items.keys() - declared}"
            )
            current = {k for k, v in items.items() if v >= RULES["min_visible_pixel_fraction"]}
            visible.update(current)
            events.update(frame["events"])
            highlights.update(key for key in current if "proof:" + key in frame["events"])
            require("subtitle-overflow" not in frame["events"], f"Subtitles out of bounds at {t}")
            if any(c["start"] + 0.1 < t < c["end"] - 0.1 for c in cues):
                require("subtitle" in frame["events"], f"Missing active subtitle at {t}")
            labels = " ".join(frame["labels"])
            require(
                not re.search(r"REPLACE WITH|placeholder|studio · ready", labels, re.I),
                f"Starter text at {t}",
            )
            dt = (s["end"] - s["t"]) / 3
            if any(media[k]["kind"] in ("photo", "screenshot", "video") for k in current):
                real_time += dt
            if any(media[k]["kind"] == "ai" and v > 0.001 for k, v in items.items()):
                require(re.search(r"\bAI\b", labels, re.I), f"Missing on-screen AI disclosure at {t}")
                ai_time += dt
        require(
            visible == declared, f"Shot {i}: no visible pixel evidence for {sorted(declared - visible)}"
        )
        for key in visible:
            if media[key]["kind"] == "screenshot":
                require(key in highlights, f"{key}: no visible proof highlight in shot {i}")
        if s["kind"] == "video":
            require(
                any(media[k]["kind"] == "video" for k in visible),
                f"Shot {i}: video shot lacks visible .mp4 video frame evidence",
            )
        if s["kind"] in ("map", "chart", "screenshot"):
            kind = "proof" if s["kind"] == "screenshot" else s["kind"]
            require(kind in events, f"Shot {i}: missing {kind} drawing helper")
        features.update(events)
        observed.append(dict(s, media_ids=sorted(visible)))
    for k, v in req.items():
        require(not v or k in features, f"Required feature missing: {k}")
    coverage(p, observed, media, metrics)
    metrics.update(
        sampled_real=real_time / tl["duration"],
        sampled_ai=ai_time / tl["duration"],
        helpers=sorted(features),
    )
    require(
        metrics["sampled_real"] + 1e-6 >= RULES["min_real_screen_fraction"],
        "Low sampled sourced coverage",
    )
    require(
        metrics["sampled_ai"] <= RULES["max_ai_screen_fraction"] + 1e-6, "Excess sampled AI coverage"
    )


def spec(data, duration):
    require(len(data["streams"]) == 2, "Expected one video and one audio track")
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    a = next(s for s in data["streams"] if s["codec_type"] == "audio")
    require(
        (v["codec_name"], v["width"], v["height"], Fraction(v["avg_frame_rate"]))
        == ("h264", RULES["width"], RULES["height"], RULES["fps"]),
        "Wrong video format",
    )
    require(
        (a["codec_name"], a["channels"], int(a["sample_rate"])) == ("aac", 2, 48000),
        "Expected stereo AAC 48kHz",
    )
    for stream in (v, a, data["format"]):
        require(
            abs(float(stream["duration"]) - duration) <= RULES["max_duration_error_seconds"],
            "Duration drift",
        )
    require(abs(float(v["start_time"]) - float(a["start_time"])) < 0.06, "AV start drift")


def levels(log):
    loudness = float(re.search(r"LOUDNESS:\s+I:\s+(\S+) LUFS", log)[1])
    peak = float(re.search(r"LOUDNESS:\s+Peak:\s+(\S+) dBFS", log)[1])
    require(
        math.isfinite(loudness) and abs(loudness - RULES["target_lufs"]) <= RULES["lufs_tolerance"],
        f"Loudness {loudness} LUFS outside target",
    )
    require(
        math.isfinite(peak) and peak <= RULES["max_true_peak_db"],
        f"True peak {peak} dBTP exceeds limit",
    )
    return dict(lufs=loudness, true_peak=peak)


def playback(movie, qa, dur, metrics, log):
    spec(probe(movie), dur)
    metrics.update(levels(log))
    # Decode all frames. Compare QA evidence to actual encoded output, ignoring small codec shifts.
    samples = read(qa / "qa_report.json")["evidence"]
    commandline = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(movie),
        "-an",
        "-vf",
        "scale=32:18:flags=area,format=gray",
        "-f",
        "rawvideo",
        "-",
    ]
    frames = subprocess.check_output(commandline)
    require(abs(len(frames) / 576 - dur * RULES["fps"]) <= 1.1, "Incomplete decode")
    max_error = 0
    for row in samples:
        idx = round(row["time"] * RULES["fps"]) * 576
        block = frames[idx : idx + 576]
        require(len(block) == len(row["luma"]) == 576, "Missing decoded sample")
        error = sum(abs(a - b) for a, b in zip(block, row["luma"])) / 576
        require(error < 14, f"Encoded picture differs from QA at {row['time']}s")
        max_error = max(max_error, error)
    metrics.update(decoded_frames=len(frames) // 576, max_thumbnail_error=round(max_error, 2))
    result = command(
        "ffmpeg",
        "-nostdin",
        "-nostats",
        "-hide_banner",
        "-i",
        movie,
        "-an",
        "-vf",
        f"crop=iw:920:0:0,freezedetect=n=-50dB:d={RULES['max_static_seconds']}",
        "-f",
        "null",
        "-",
    )
    require("freeze_start:" not in result, "Static picture exceeds permitted duration")
