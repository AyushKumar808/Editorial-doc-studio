#!/usr/bin/env python3
"""
Non-Destructive Broadcast Voice Pacing Engine (`pace_voice.py`).

Adds natural Dhruv Rathee / Nitish Rajput dramatic breathing pauses into narration
WITHOUT cutting mid-word, WITHOUT clicks/pops, and WITHOUT digital 0.000 dead silence:
  1. Preserves raw recording untouched (`<stem>_raw.<ext>`, created once on first `--in-place`).
  2. Snaps every cut in `pauses.json` to the quietest RMS valley inside ±search window.
  3. Stitches segments with equal-power cosine micro-crossfades (default 20 ms).
  4. Fills gaps with continuous subtle room tone (default -40 dBFS RMS — never 0.000 mute!).
  5. Shifts `words.json` (`duration`, `segments[]`, `words[]`) and regenerates strict-JSON
     `captions.js` (preserving `words[]` karaoke sync and V2 `audio_sha256` integrity!).
  6. Exports `paced_sfx_hints.json` (`sfx_hints[]` & BGM `dropouts[]`) at shifted timeline times.

Modes:
  - Auto-draft editable pauses:
      python scripts/pace_voice.py --project projects/<slug> --auto-suggest
  - Preview cuts without writing audio:
      python scripts/pace_voice.py --project projects/<slug> --dry-run
  - Apply non-destructively to project (updates narration.wav, words.json, captions.js):
      python scripts/pace_voice.py --project projects/<slug> --in-place
  - Standalone output (leaves original files untouched):
      python scripts/pace_voice.py --voice in.wav --words words.json --pauses pauses.json --out paced.wav
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 48000
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
DEFAULT_ROOM_TONE = SKILL_ROOT / "library" / "sfx" / "amb_room_tone.mp3"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from make_captions import normalize_cues, split_chunks  # noqa: E402

SHOCK_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:×|x|%|percent|million|billion|trillion|lakh|crore|thousand)\b"
    r"|\b(?:19\d\d|20\d\d)\b"
    r"|\b(?:famine|war|crisis|collapse|turning point|secret|shocking|truth|why|how|lekin|par|kyun|kaise|sach|raz|saal)\b)",
    re.I,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_stereo_f32(path: Path) -> np.ndarray:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp = tf.name
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(path), "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", tmp],
            check=True,
        )
        with wave.open(tmp, "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        return (np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0).reshape(-1, 2)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_wav_s16(path: Path, buf: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".wav", dir=str(path.parent), delete=False) as tf:
        tmp = tf.name
    try:
        pcm = (np.clip(buf, -0.995, 0.995) * 32767.0).astype(np.int16)
        with wave.open(tmp, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(pcm.tobytes())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_audio_like_target(out_path: Path, buf: np.ndarray) -> None:
    ext = out_path.suffix.lower()
    if ext == ".wav":
        write_wav_s16(out_path, buf)
        return
    # Encode cleanly (mp3/m4a/flac/ogg) via temp WAV so original container stays valid
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp_wav = Path(tf.name)
    tmp_out = out_path.with_name(out_path.stem + ".__tmp__" + out_path.suffix)
    try:
        write_wav_s16(tmp_wav, buf)
        codec = ["-c:a", "libmp3lame", "-b:a", "256k"] if ext == ".mp3" else ["-c:a", "aac", "-b:a", "256k"] if ext == ".m4a" else []
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(tmp_wav), "-ar", str(SR), "-ac", "2", *codec, str(tmp_out)],
            check=True,
        )
        os.replace(tmp_out, out_path)
    finally:
        tmp_wav.unlink(missing_ok=True)
        tmp_out.unlink(missing_ok=True)


def build_room_tone_bed(need_n: int, tone_path: Path | None, target_db: float, seed: int = 1947) -> np.ndarray:
    """Return continuous subtle stereo room tone scaled to target_db RMS (never pure 0.000!)."""
    target_rms = float(10.0 ** (target_db / 20.0))
    if tone_path and tone_path.is_file():
        src = load_stereo_f32(tone_path)
        if len(src) >= 1024:
            # Skip first/last 0.5s edges to avoid recording fade-ins
            trim = min(int(0.5 * SR), len(src) // 8)
            body = src[trim : len(src) - trim] if trim > 0 else src
            if len(body) >= need_n:
                seg = body[:need_n].copy()
            else:
                xf = min(int(0.4 * SR), len(body) // 4)
                out = body.copy()
                t = np.linspace(0.0, 1.0, xf, dtype=np.float32)[:, None]
                fo, fi = np.cos(t * math.pi * 0.5), np.sin(t * math.pi * 0.5)
                while len(out) < need_n:
                    tail = out[-xf:] * fo + body[:xf] * fi
                    out = np.concatenate([out[:-xf], tail, body[xf:]], axis=0)
                seg = out[:need_n]
            cur_rms = float(np.sqrt(np.mean(seg ** 2))) + 1e-8
            return np.clip(seg * (target_rms / cur_rms), -0.05, 0.05).astype(np.float32)

    # Deterministic gentle brown-tinted room air fallback (never harsh white hiss or 0.000 mute)
    rng = np.random.default_rng(seed)
    white = rng.standard_normal((need_n, 2)).astype(np.float32)
    brown = np.cumsum(white, axis=0)
    brown -= np.mean(brown, axis=0, keepdims=True)
    # Mild high-cut smoothing via moving average
    k = 11
    kernel = np.ones(k, dtype=np.float32) / k
    for ch in range(2):
        brown[:, ch] = np.convolve(brown[:, ch], kernel, mode="same")
    # Detrend tiny DC drift from cumsum
    brown -= np.convolve(brown[:, 0], np.ones(4096, dtype=np.float32) / 4096, mode="same")[:, None]
    cur_rms = float(np.sqrt(np.mean(brown ** 2))) + 1e-8
    return np.clip(brown * (target_rms / cur_rms), -0.05, 0.05).astype(np.float32)


def measure_source_floor_db(audio: np.ndarray) -> float:
    """Measure recording's real quiet floor (clamped [-64, -44] dBFS) so pause beds never jump louder!"""
    mono = np.mean(audio, axis=1)
    win = max(256, int(0.050 * SR))
    n_blk = len(mono) // win
    if n_blk < 4:
        return -60.0
    frames = mono[: n_blk * win].reshape(n_blk, win)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    # Ignore pure digital zero gaps (<-85 dB) when estimating mic air; clean TTS drops safely to -64 dB.
    real = rms[rms > 5.6e-5]
    if len(real) < 4:
        return -64.0
    p10 = float(np.percentile(real, 10))
    db = 20.0 * math.log10(max(1e-6, p10))
    return max(-64.0, min(-44.0, db))


def snap_to_sustained_silence(
    audio: np.ndarray,
    target_sec: float,
    search_ms: float,
    min_idx: int,
    min_silence_ms: float = 160.0,
    silence_thresh_db: float = -34.0,
) -> tuple[int, float, float]:
    """Snap ONLY to a sustained quiet span (>= min_silence_ms below silence_thresh_db),
    NEVER to a 20ms consonant closure inside a spoken word!
    Returns (center_sample_idx, valley_db, silence_span_ms)."""
    n = len(audio)
    win = max(64, int(0.020 * SR))
    hop = max(32, int(0.005 * SR))
    half = int((search_ms / 1000.0) * SR)
    center = int(round(target_sec * SR))
    lo = max(min_idx, center - half)
    hi = min(n - win, center + half)
    if hi <= lo:
        idx = max(min_idx, min(n - 1, center))
        return idx, 0.0, 0.0

    mono = np.mean(audio[lo : hi + win], axis=1)
    dbs = []
    pos_list = []
    for off in range(0, len(mono) - win + 1, hop):
        frame = mono[off : off + win]
        rms = float(np.sqrt(np.mean(frame * frame)))
        dbs.append(20.0 * math.log10(max(1e-6, rms)))
        pos_list.append(lo + off + win // 2)

    # Group contiguous frames quieter than silence_thresh_db -> pick widest span nearest target_sec!
    runs = []
    st = None
    for i, db in enumerate(dbs):
        if db <= silence_thresh_db:
            if st is None:
                st = i
        elif st is not None:
            runs.append((st, i))
            st = None
    if st is not None:
        runs.append((st, len(dbs)))

    hop_ms = (hop / SR) * 1000.0
    valid = []
    for a, b in runs:
        span_ms = (b - a) * hop_ms + 20.0
        if span_ms >= min_silence_ms:
            mid_i = (a + b) // 2
            mid_db = float(min(dbs[a:b]))
            dist_ms = abs((pos_list[mid_i] - center) / SR) * 1000.0
            valid.append((dist_ms, -span_ms, pos_list[mid_i], mid_db, span_ms))

    if valid:
        valid.sort(key=lambda x: (x[0] > 280.0, x[1] * 0.5 + x[0]))
        _, _, best_idx, best_db, span_ms = valid[0]
        return best_idx, best_db, span_ms

    # No sustained silence found — return quietest point & actual 0ms span so caller hard-blocks!
    best_i = int(np.argmin(dbs))
    return pos_list[best_i], float(dbs[best_i]), 0.0


def auto_suggest_pauses(words_data: dict, max_per_min: int = 5, min_spacing: float = 8.5) -> list[dict]:
    """Draft 3-5 strategic dramatic pauses/min from words.json (editable before applying!)."""
    dur = float(words_data.get("duration") or 0.0)
    if dur <= 0 and words_data.get("segments"):
        dur = float(words_data["segments"][-1]["end"])
    budget = max(1, int(round((dur / 60.0) * max_per_min)))
    cands: list[tuple[float, dict]] = []

    words = words_data.get("words") or []
    items = words if words else words_data.get("segments") or []
    if words:
        buf = []
        for w in words:
            tok = str(w.get("word") or "").strip()
            if not tok:
                continue
            buf.append(w)
            if tok.endswith((".", "!", "?", "।", "॥")):
                en = float(w["end"])
                if en < 3.5 or en > dur - 2.0:
                    buf = []
                    continue
                sent = " ".join(str(x.get("word") or "") for x in buf)
                score = 1.0
                sfx = "riser_1"
                dropout = False
                if tok.endswith("?"):
                    score += 3.0
                    dropout = True
                    sfx = "impact_1"
                if SHOCK_RE.search(sent):
                    score += 2.2
                if len(buf) >= 12:
                    score += 0.8
                if en >= dur - 8.0:
                    score += 1.5
                    dropout = True
                gap = 1.15 if dropout else (1.0 if score >= 3.2 else 0.85)
                reason = sent.strip()[-68:]
                cands.append((score, {"after_sec": round(en, 2), "gap": gap, "sfx": sfx, "dropout": dropout, "reason": reason}))
                buf = []
    else:
        for seg in items:
            en = float(seg.get("end") or 0.0)
            txt = str(seg.get("text") or "").strip()
            if en < 3.5 or en > dur - 2.0 or not txt:
                continue
            score = 1.0 + (2.5 if "?" in txt else 0.0) + (2.0 if SHOCK_RE.search(txt) else 0.0)
            cands.append((score, {
                "after_sec": round(en, 2),
                "gap": 1.05 if score >= 3.0 else 0.85,
                "sfx": "riser_1",
                "dropout": "?" in txt,
                "reason": txt[-68:],
            }))

    cands.sort(key=lambda x: (-x[0], x[1]["after_sec"]))
    picked: list[dict] = []
    for _, item in cands:
        if len(picked) >= budget:
            break
        if any(abs(item["after_sec"] - p["after_sec"]) < min_spacing for p in picked):
            continue
        picked.append(item)
    picked.sort(key=lambda p: p["after_sec"])
    return picked


def validate_pauses(raw_pauses: list[dict], raw_dur: float) -> list[dict]:
    if not isinstance(raw_pauses, list):
        raise SystemExit("pauses.json must be a JSON array of {after_sec, gap, ...} objects.")
    cleaned = []
    for i, item in enumerate(raw_pauses):
        if not isinstance(item, dict) or "after_sec" not in item or "gap" not in item:
            raise SystemExit(f"pauses[{i}] missing required 'after_sec' or 'gap'.")
        after_sec = float(item["after_sec"])
        gap = float(item["gap"])
        if after_sec <= 0.1 or after_sec >= raw_dur - 0.1:
            raise SystemExit(f"pauses[{i}].after_sec={after_sec} out of range (0.1..{raw_dur - 0.1:.2f}).")
        if gap < 0.15 or gap > 4.0:
            raise SystemExit(f"pauses[{i}].gap={gap} out of safe range (0.15..4.0s).")
        cleaned.append({
            "after_sec": after_sec,
            "gap": gap,
            "sfx": str(item.get("sfx") or "").strip() or None,
            "dropout": bool(item.get("dropout", False)),
            "reason": str(item.get("reason") or "").strip(),
        })
    cleaned.sort(key=lambda x: x["after_sec"])
    for i in range(1, len(cleaned)):
        if cleaned[i]["after_sec"] - cleaned[i - 1]["after_sec"] < 0.5:
            raise SystemExit(f"Two pauses too close (<0.5s): {cleaned[i-1]['after_sec']}s and {cleaned[i]['after_sec']}s")
    per_min = len(cleaned) / max(0.1, raw_dur / 60.0)
    if per_min > 6.0:
        print(f"WARN: {per_min:.1f} pauses/min (>6/min can sound robotic; aim for 3-5 dramatic beats/min).", file=sys.stderr)
    return cleaned


def apply_pauses(
    audio: np.ndarray,
    pauses: list[dict],
    tone_path: Path | None,
    room_tone_db: float | None,
    xfade_ms: float,
    search_ms: float,
    words: list[dict] | None = None,
    min_silence_ms: float = 160.0,
    force: bool = False,
) -> tuple[np.ndarray, list[dict]]:
    eff_floor_db = measure_source_floor_db(audio) if room_tone_db is None else float(room_tone_db)
    xf_n = max(16, int(round((xfade_ms / 1000.0) * SR)))
    total_gap_n = sum(int(round(p["gap"] * SR)) + 2 * xf_n for p in pauses)
    bed = build_room_tone_bed(max(SR, total_gap_n + SR), tone_path, eff_floor_db)
    bed_pos = 0

    t_xf = np.linspace(0.0, 1.0, xf_n, dtype=np.float32)[:, None]
    fade_out = np.cos(t_xf * math.pi * 0.5)
    fade_in = np.sin(t_xf * math.pi * 0.5)

    out_chunks: list[np.ndarray] = []
    applied: list[dict] = []
    prev_idx = 0
    cum_added_n = 0

    for p in pauses:
        min_idx = min(len(audio) - 1, prev_idx + max(xf_n * 3, int(0.25 * SR)))
        snap_idx, valley_db, span_ms = snap_to_sustained_silence(
            audio, p["after_sec"], max(search_ms, 380.0), min_idx, min_silence_ms=min_silence_ms
        )
        snap_sec = snap_idx / SR
        if not force:
            if span_ms < min_silence_ms:
                raise SystemExit(
                    f"BLOCKED MID-WORD CUT near {p['after_sec']:.2f}s! "
                    f"No sustained silence >= {min_silence_ms:.0f}ms found (best dip {valley_db:.1f} dB). "
                    f"Always cut inside real sentence gaps between words (use --auto-suggest or real words.json boundaries)."
                )
            for w in words or []:
                ws, we = float(w.get("start", 0.0)), float(w.get("end", 0.0))
                if ws + 0.03 < snap_sec < we - 0.03:
                    raise SystemExit(
                        f"BLOCKED MID-WORD CUT at {snap_sec:.2f}s inside word '{w.get('word')}' [{ws:.2f}-{we:.2f}s]!"
                    )

        gap_n = max(xf_n * 2, int(round(p["gap"] * SR)))
        seg = audio[prev_idx:snap_idx].copy()

        # Pull continuous slice of floor-matched room tone (zero pop, zero hiss jump!)
        need_rt = gap_n + 2 * xf_n
        if bed_pos + need_rt > len(bed):
            bed_pos = 0
        rt = bed[bed_pos : bed_pos + need_rt].copy()
        bed_pos += need_rt

        if len(seg) >= xf_n:
            seg[-xf_n:] = seg[-xf_n:] * fade_out + rt[:xf_n] * fade_in
            out_chunks.append(seg)
            rt_mid = rt[xf_n:]
        else:
            out_chunks.append(seg)
            rt_mid = rt

        next_len = len(audio) - snap_idx
        if next_len >= xf_n:
            head_next = audio[snap_idx : snap_idx + xf_n].copy()
            seam_r = rt_mid[-xf_n:] * fade_out + head_next * fade_in
            out_chunks.append(rt_mid[:-xf_n])
            out_chunks.append(seam_r)
            prev_idx = snap_idx + xf_n
        else:
            out_chunks.append(rt_mid)
            prev_idx = snap_idx

        gap_start_new = (snap_idx + cum_added_n) / SR
        actual_gap_sec = gap_n / SR
        gap_end_new = gap_start_new + actual_gap_sec
        applied.append({
            **p,
            "snapped_sec": round(snap_sec, 4),
            "valley_db": round(valley_db, 1),
            "silence_span_ms": round(span_ms, 0),
            "room_tone_db": round(eff_floor_db, 1),
            "new_gap_start": round(gap_start_new, 3),
            "new_gap_end": round(gap_end_new, 3),
        })
        cum_added_n += gap_n

    out_chunks.append(audio[prev_idx:].copy())
    return np.concatenate(out_chunks, axis=0), applied


def shift_timestamp(t: float, applied: list[dict], is_end: bool = False) -> float:
    shift = 0.0
    for ap in applied:
        cut = ap["snapped_sec"]
        if is_end:
            if t > cut + 0.002:
                shift += ap["gap"]
        else:
            if t >= cut - 0.002:
                shift += ap["gap"]
    return t + shift


def shift_words_data(words_data: dict, applied: list[dict], new_dur: float) -> dict:
    out = json.loads(json.dumps(words_data))
    out["duration"] = round(new_dur, 3)
    for seg in out.get("segments") or []:
        s0 = float(seg["start"])
        s1 = float(seg["end"])
        seg["start"] = round(shift_timestamp(s0, applied, is_end=False), 3)
        seg["end"] = round(shift_timestamp(s1, applied, is_end=True), 3)
        if seg["end"] < seg["start"]:
            seg["end"] = seg["start"]
    for w in out.get("words") or []:
        s0 = float(w["start"])
        s1 = float(w["end"])
        w["start"] = round(shift_timestamp(s0, applied, is_end=False), 3)
        w["end"] = round(shift_timestamp(s1, applied, is_end=True), 3)
        if w["end"] < w["start"]:
            w["end"] = w["start"]
    return out


def write_captions_js(words_data: dict, out_path: Path, max_chars: int = 72, max_dur: float = 5.0, pause_gap: float = 0.55, min_hold: float = 0.9) -> int:
    dur = float(words_data.get("duration") or 0.0)
    if words_data.get("words"):
        raw = split_chunks(words_data["words"], max_chars, max_dur, pause_gap)
    else:
        raw = [
            {"start": round(float(s["start"]), 2), "end": round(float(s["end"]), 2), "text": (s.get("text") or "").strip()}
            for s in (words_data.get("segments") or [])
            if (s.get("text") or "").strip()
        ]
    cues = normalize_cues(raw, max(dur, max((c["end"] for c in raw), default=0.0)), min_hold)
    lines = ["// AUTO-GENERATED by scripts/pace_voice.py — strict JSON array with shifted words[]", "export const CAPTIONS = ["]
    for i, c in enumerate(cues):
        comma = "," if i < len(cues) - 1 else ""
        lines.append("  " + json.dumps(c, ensure_ascii=False) + comma)
    lines.append("];\n")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return len(cues)


def build_hints(applied: list[dict]) -> dict:
    """Real film-editor timing: risers END on reveal (`gap_end`), impacts HIT on reveal (`gap_end`),
    never randomly dropped alone at `gap_start + 0.05`!"""
    sfx_hints = []
    dropouts = []
    for ap in applied:
        gs, ge = ap["new_gap_start"], ap["new_gap_end"]
        sid = ap.get("sfx")
        if sid:
            low_id = sid.lower()
            if "riser" in low_id or "swell" in low_id:
                anchor_t, anchor_mode = round(ge, 3), "peak"
            elif any(k in low_id for k in ("impact", "hit", "stamp", "thud", "boom")):
                anchor_t, anchor_mode = round(ge, 3), "arrive"
            else:
                anchor_t, anchor_mode = round(gs + 0.05, 3), "start"
            sfx_hints.append({
                "t": anchor_t,
                "anchor": anchor_mode,
                "gap_start": gs,
                "gap_end": ge,
                "id": sid,
                "reason": ap.get("reason", ""),
            })
        if ap.get("dropout"):
            dropouts.append({
                "t0": round(max(0.0, gs - 0.12), 3),
                "t1": round(ge + 0.06, 3),
                "fade_out": 0.22,
                "fade_in": 0.42,
                "reason": ap.get("reason", ""),
            })
    return {"sfx_hints": sfx_hints, "dropouts": dropouts}


def find_project_voice(proj: Path) -> Path:
    idir = proj / "input"
    if not idir.is_dir():
        raise SystemExit(f"Missing {idir}")
    cands = sorted(
        p for p in idir.iterdir()
        if p.is_file()
        and p.suffix.lower() in (".wav", ".mp3", ".m4a", ".flac", ".ogg")
        and not p.stem.endswith("_raw")
    )
    if not cands:
        raise SystemExit(f"No narration audio found in {idir}")
    return cands[0]


def main() -> None:
    p = argparse.ArgumentParser(description="Non-destructive dramatic voice pacing with room tone & timestamp sync")
    p.add_argument("--project", help="Project directory (derives input/narration*, words.json, captions.js, pauses.json)")
    p.add_argument("--voice", help="Input voiceover audio path")
    p.add_argument("--words", help="Input words.json path")
    p.add_argument("--pauses", help="Input/output pauses.json path")
    p.add_argument("--out", help="Output paced audio path")
    p.add_argument("--out-words", help="Output shifted words.json path")
    p.add_argument("--out-captions", help="Output shifted captions.js path")
    p.add_argument("--out-hints", help="Output paced_sfx_hints.json path")
    p.add_argument("--room-tone", default=str(DEFAULT_ROOM_TONE), help="Room tone recording for pause beds")
    p.add_argument("--room-tone-db", type=float, default=None, help="Override room-tone RMS dBFS (default: auto-match source noise floor [-64..-44])")
    p.add_argument("--xfade-ms", type=float, default=20.0, help="Equal-power cosine crossfade ms (default: 20)")
    p.add_argument("--search-ms", type=float, default=380.0, help="Sustained-silence search ±ms (default: 380)")
    p.add_argument("--min-silence-ms", type=float, default=160.0, help="Minimum contiguous quiet span to allow cut (default: 160ms; blocks mid-word cuts!)")
    p.add_argument("--force", action="store_true", help="Emergency bypass of mid-word silence guard (not recommended)")
    p.add_argument("--auto-suggest", action="store_true", help="Draft editable pauses.json from words.json without modifying audio")
    p.add_argument("--in-place", action="store_true", help="Backup raw once (*_raw.*), replace project narration & update audio_sha256")
    p.add_argument("--dry-run", action="store_true", help="Validate & print snapped cuts without writing audio/words")
    args = p.parse_args()

    proj = Path(args.project).resolve() if args.project else None
    voice_path = Path(args.voice).resolve() if args.voice else (find_project_voice(proj) if proj else None)
    words_path = Path(args.words).resolve() if args.words else (proj / "words.json" if proj else None)
    pauses_path = Path(args.pauses).resolve() if args.pauses else (proj / "pauses.json" if proj else None)
    if not voice_path or not voice_path.is_file():
        raise SystemExit("Voice file not found (pass --project or --voice).")
    if not words_path or not words_path.is_file():
        raise SystemExit("words.json not found (pass --project or --words).")

    # Preserve pristine raw copy on first --in-place so re-runs never double-pause!
    raw_backup = voice_path.with_name(f"{voice_path.stem}_raw{voice_path.suffix}")
    src_audio_path = raw_backup if (args.in_place and raw_backup.is_file()) else voice_path
    words_data = json.loads(words_path.read_text(encoding="utf-8-sig"))
    raw_words_backup = words_path.with_name(f"{words_path.stem}_raw.json")
    if args.in_place and raw_words_backup.is_file():
        words_data = json.loads(raw_words_backup.read_text(encoding="utf-8-sig"))

    if args.auto_suggest:
        suggested = auto_suggest_pauses(words_data)
        target = pauses_path or (voice_path.parent / "pauses.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(suggested, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"SUGGESTED PAUSES: {target} ({len(suggested)} beats)")
        for s in suggested:
            print(f"  after={s['after_sec']:6.2f}s  gap={s['gap']:.2f}s  sfx={s['sfx']}  drop={s['dropout']}  | {s['reason']}")
        return

    if not pauses_path or not pauses_path.is_file():
        raise SystemExit(f"Missing pauses.json ({pauses_path}) — run with --auto-suggest or create it first.")
    audio = load_stereo_f32(src_audio_path)
    raw_dur = len(audio) / SR
    pauses = validate_pauses(json.loads(pauses_path.read_text(encoding="utf-8-sig")), raw_dur)

    tone_path = Path(args.room_tone) if args.room_tone else None
    paced_audio, applied = apply_pauses(
        audio, pauses, tone_path, args.room_tone_db, args.xfade_ms, args.search_ms,
        words=words_data.get("words"), min_silence_ms=args.min_silence_ms, force=args.force,
    )
    eff_rt_db = applied[0]["room_tone_db"] if applied else (args.room_tone_db or -60.0)
    new_dur = len(paced_audio) / SR
    added = new_dur - raw_dur
    print(f"PACE PLAN: {len(applied)} pauses | raw={raw_dur:.2f}s -> paced={new_dur:.2f}s (+{added:.2f}s) | room_tone={eff_rt_db:.1f} dBFS (floor-matched) | xfade={args.xfade_ms:.0f}ms")
    for ap in applied:
        delta = ap["snapped_sec"] - ap["after_sec"]
        print(
            f"  cut {ap['after_sec']:6.2f}s -> snap {ap['snapped_sec']:6.2f}s ({delta:+.3f}s, span {ap['silence_span_ms']:.0f}ms, valley {ap['valley_db']:5.1f} dB)"
            f" | gap [{ap['new_gap_start']:6.2f}-{ap['new_gap_end']:6.2f}s] | sfx={ap.get('sfx') or '-'} drop={ap.get('dropout', False)}"
        )

    if args.dry_run:
        return

    if args.in_place:
        if not raw_backup.is_file():
            shutil.copy2(voice_path, raw_backup)
        if not raw_words_backup.is_file():
            shutil.copy2(words_path, raw_words_backup)
        out_voice = voice_path
        out_words = words_path
        out_captions = Path(args.out_captions).resolve() if args.out_captions else (proj / "captions.js" if proj else words_path.with_name("captions.js"))
        out_hints = Path(args.out_hints).resolve() if args.out_hints else (proj / "paced_sfx_hints.json" if proj else words_path.with_name("paced_sfx_hints.json"))
    else:
        out_voice = Path(args.out).resolve() if args.out else voice_path.with_name(f"{voice_path.stem}_paced.wav")
        out_words = Path(args.out_words).resolve() if args.out_words else out_voice.with_name("words_paced.json")
        out_captions = Path(args.out_captions).resolve() if args.out_captions else out_voice.with_name("captions_paced.js")
        out_hints = Path(args.out_hints).resolve() if args.out_hints else out_voice.with_name("paced_sfx_hints.json")

    write_audio_like_target(out_voice, paced_audio)
    new_words = shift_words_data(words_data, applied, new_dur)
    new_words["audio_sha256"] = sha256_file(out_voice)
    new_words["pacing_applied"] = {
        "raw_file": src_audio_path.name,
        "raw_sha256": sha256_file(src_audio_path),
        "total_added_sec": round(added, 3),
        "room_tone_db": eff_rt_db,
        "xfade_ms": args.xfade_ms,
        "pauses": applied,
    }
    out_words.write_text(json.dumps(new_words, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    n_cues = write_captions_js(new_words, out_captions)
    hints = build_hints(applied)
    out_hints.write_text(json.dumps(hints, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"PACED DONE: voice={out_voice.name} ({new_dur:.2f}s) | words={out_words.name} "
        f"| captions={out_captions.name} ({n_cues} cues) | hints={out_hints.name} "
        f"({len(hints['sfx_hints'])} sfx, {len(hints['dropouts'])} dropouts)"
    )


if __name__ == "__main__":
    main()
