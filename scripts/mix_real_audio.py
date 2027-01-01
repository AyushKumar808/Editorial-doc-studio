#!/usr/bin/env python3
"""
Real-Audio Broadcast Mixer & BGM Stem Builder (`mix_real_audio.py`).
Supports two clean workflows:
  1. `--bgm-only`: outputs continuous, loop-crossfaded `bgm_stem.wav` (for `vendor/real-sfx/scripts/mix.py`)!
  2. Full standalone mix: low-RAM float32 mixing, smooth BGM loop crossfade, 50ms SFX fade-out
     (zero click/pop!), percentile-adaptive voice ducking, FFmpeg `alimiter`, and 2-pass linear
     `loudnorm` targeting `-14 LUFS` / `-1.5 dBTP`.
"""

import argparse
import json
import math
import os
import re
import subprocess
import tempfile
import wave
import numpy as np

SR = 48000


def load_stereo(path: str, start: float = 0.0, trim: float = None, af: str = None) -> np.ndarray:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp = tf.name
    try:
        cmd = ["ffmpeg", "-y"]
        if start > 0:
            cmd += ["-ss", f"{start:.3f}"]
        cmd += ["-i", path]
        if trim:
            cmd += ["-t", f"{trim:.3f}"]
        if af:
            cmd += ["-af", af]
        cmd += ["-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", tmp]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with wave.open(tmp, "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            return (np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0).reshape(-1, 2)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def loop_with_crossfade(clip: np.ndarray, need: int, xfade_sec: float = 3.0) -> np.ndarray:
    if len(clip) == 0:
        return np.zeros((need, 2), dtype=np.float32)
    if len(clip) >= need:
        return clip[:need].copy()
    xf = min(int(xfade_sec * SR), len(clip) // 4)
    if xf < 64:
        reps = math.ceil(need / len(clip))
        return np.tile(clip, (reps, 1))[:need]
    out = clip.copy()
    t = np.linspace(0.0, 1.0, xf, dtype=np.float32)[:, None]
    fade_out = np.cos(t * math.pi * 0.5)
    fade_in = np.sin(t * math.pi * 0.5)
    while len(out) < need:
        tail = out[-xf:] * fade_out + clip[:xf] * fade_in
        out = np.concatenate([out[:-xf], tail, clip[xf:]], axis=0)
    return out[:need]


def place(buf: np.ndarray, clip: np.ndarray, t_sec: float, gain: float = 1.0, max_dur: float = None):
    if max_dur is not None:
        cap = max(1, int(max_dur * SR))
        if len(clip) > cap:
            clip = clip[:cap].copy()
            fo = min(len(clip) // 3, int(0.055 * SR))  # 55ms smooth tail -> zero pop/click!
            if fo > 4:
                clip[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    st = int(t_sec * SR)
    if st >= len(buf) or st + len(clip) <= 0:
        return
    c0, b0 = max(0, -st), max(0, st)
    n = min(len(clip) - c0, len(buf) - b0)
    if n > 0:
        buf[b0 : b0 + n] += clip[c0 : c0 + n] * np.float32(gain)


def duck_env(voice: np.ndarray, total_n: int, duck_db: float = -10.0) -> np.ndarray:
    env = np.ones(total_n, dtype=np.float32)
    vlen = min(len(voice), total_n)
    if vlen <= 0:
        return env
    mono = np.max(np.abs(voice[:vlen]), axis=1)
    hop = 2400
    blocks = math.ceil(vlen / hop)
    padded = np.pad(mono, (0, blocks * hop - vlen))
    rms = np.sqrt(np.mean(padded.reshape(blocks, hop) ** 2, axis=1))
    # Adaptive threshold based on actual voice distribution (works for quiet & noisy mics!)
    nz = rms[rms > 1e-4]
    if len(nz) >= 10:
        p20, p85 = float(np.percentile(nz, 20)), float(np.percentile(nz, 85))
        thresh = max(0.008, min(0.06, p20 + 0.25 * max(0.0, p85 - p20)))
    else:
        thresh = 0.015
    active = (rms > thresh).astype(np.float32)
    sm = np.zeros_like(active)
    val = 0.0
    for i, a in enumerate(active):
        val = val * 0.25 + a * 0.75 if a > val else val * 0.80 + a * 0.20
        sm[i] = val
    dg = np.float32(10.0 ** (duck_db / 20.0))
    env[:vlen] = np.interp(
        np.arange(vlen, dtype=np.float32),
        np.arange(blocks, dtype=np.float32) * hop + hop * 0.5,
        1.0 - sm * (1.0 - dg),
    ).astype(np.float32)
    return env


def apply_dropouts(bgm: np.ndarray, dropouts: list[dict]) -> int:
    """Apply smooth raised-cosine emotional silence windows on BGM (silent across [t0, t1])."""
    n = len(bgm)
    if n == 0 or not dropouts:
        return 0
    dur = n / SR
    global_env = np.ones(n, dtype=np.float32)
    applied = 0
    for dp in dropouts:
        try:
            t0 = max(0.0, float(dp.get("t0", -1.0)))
            t1 = min(dur, float(dp.get("t1", -1.0)))
            fo = max(0.0, float(dp.get("fade_out", 0.25)))
            fi = max(0.0, float(dp.get("fade_in", 0.40)))
        except (TypeError, ValueError):
            continue
        if t1 <= t0:
            continue
        env = np.ones(n, dtype=np.float32)
        i0, i1 = int(round(t0 * SR)), int(round(t1 * SR))
        env[i0:i1] = 0.0
        if fo > 0.0 and i0 > 0:
            fs = max(0, int(round((t0 - fo) * SR)))
            m = i0 - fs
            if m > 0:
                x = np.linspace(0.0, 1.0, m, dtype=np.float32)
                env[fs:i0] = 0.5 * (1.0 + np.cos(math.pi * x))
        if fi > 0.0 and i1 < n:
            fe = min(n, int(round((t1 + fi) * SR)))
            m = fe - i1
            if m > 0:
                x = np.linspace(0.0, 1.0, m, dtype=np.float32)
                env[i1:fe] = 0.5 * (1.0 - np.cos(math.pi * x))
        global_env = np.minimum(global_env, env)
        applied += 1
    if applied:
        bgm *= global_env[:, None]
    return applied


_IMPACT_KEYS = ("impact", "hit", "thud", "stamp", "boom", "slam", "folder_drop")
_NON_IMPACT_KEYS = ("amb_", "whoosh", "swoosh", "paper", "shutter", "coin", "marker", "pencil", "typewriter", "clock", "riser")


def _find_impact_times(sfx_hits: list[dict], cat_sfx_meta: dict) -> list[float]:
    times = []
    for h in sfx_hits or []:
        sid = str(h.get("sfx") or h.get("id") or "").strip().lower()
        role = str(h.get("role") or "").strip().lower()
        meta = cat_sfx_meta.get(sid) or {}
        fam = str(meta.get("family") or "").strip().lower()
        is_hit = False
        if role == "hit" or fam in ("impact", "stamp"):
            is_hit = True
        elif sid and not any(k in sid for k in _NON_IMPACT_KEYS):
            if any(k in sid for k in _IMPACT_KEYS):
                is_hit = True
        if is_hit:
            try:
                times.append(float(h["t"]))
            except (KeyError, TypeError, ValueError):
                pass
    return sorted(times)


def _split_low_high_ola(audio: np.ndarray, cutoff_hz: float = 150.0, trans_hz: float = 35.0) -> tuple[np.ndarray, np.ndarray]:
    """Constant-RAM linear-phase Hann overlap-add FFT crossover (low + high == audio)."""
    n = len(audio)
    if n == 0:
        return audio.copy(), audio.copy()
    block = 16384
    hop = block // 2
    # Periodic Hann with 50% overlap satisfies w[i] + w[i + hop] == 1.0 identically (zero synthesis window!).
    win = (0.5 - 0.5 * np.cos(2.0 * math.pi * np.arange(block, dtype=np.float32) / block))[:, None]
    freqs = np.fft.rfftfreq(block, d=1.0 / SR).astype(np.float32)
    f_lo = max(10.0, cutoff_hz - trans_hz)
    f_hi = cutoff_hz + trans_hz
    mask = np.zeros_like(freqs)
    mask[freqs <= f_lo] = 1.0
    mid = (freqs > f_lo) & (freqs < f_hi)
    mask[mid] = 0.5 * (1.0 + np.cos(math.pi * (freqs[mid] - f_lo) / (f_hi - f_lo)))
    mask = mask[:, None]

    pad_end = (math.ceil((n + hop) / hop) * hop + hop) - n
    padded = np.pad(audio, ((hop, pad_end), (0, 0)), mode="constant")
    low_out = np.zeros_like(padded)
    for pos in range(0, len(padded) - block + 1, hop):
        seg = padded[pos : pos + block] * win
        spec = np.fft.rfft(seg, axis=0)
        low_seg = np.fft.irfft(spec * mask, n=block, axis=0).astype(np.float32)
        low_out[pos : pos + block] += low_seg
    low = low_out[hop : hop + n]
    high = audio - low
    return low, high


def apply_impact_bass_duck(
    bgm: np.ndarray,
    sfx_hits: list[dict],
    cat_sfx_meta: dict,
    duck_db: float = -7.0,
    cutoff_hz: float = 150.0,
    attack_sec: float = 0.010,
    hold_sec: float = 0.140,
    release_sec: float = 0.380,
) -> int:
    """Gently duck ONLY BGM low frequencies (<150 Hz) under impact/stamp/thud hits."""
    hit_times = _find_impact_times(sfx_hits, cat_sfx_meta)
    n = len(bgm)
    if not hit_times or n == 0:
        return 0
    dur = n / SR
    duck_gain = float(10.0 ** (duck_db / 20.0))
    env = np.ones(n, dtype=np.float32)
    applied = 0
    for ht in hit_times:
        if ht < -release_sec or ht > dur + attack_sec:
            continue
        t_att = max(0.0, ht - attack_sec)
        t_h0 = max(0.0, ht)
        t_h1 = min(dur, ht + hold_sec)
        t_rel = min(dur, ht + hold_sec + release_sec)
        cur = np.ones(n, dtype=np.float32)
        ia, ih0, ih1, ir = int(round(t_att * SR)), int(round(t_h0 * SR)), int(round(t_h1 * SR)), int(round(t_rel * SR))
        if ih1 > ih0:
            cur[ih0:ih1] = duck_gain
        if ih0 > ia:
            x = np.linspace(0.0, 1.0, ih0 - ia, dtype=np.float32)
            cur[ia:ih0] = duck_gain + (1.0 - duck_gain) * 0.5 * (1.0 + np.cos(math.pi * x))
        if ir > ih1:
            x = np.linspace(0.0, 1.0, ir - ih1, dtype=np.float32)
            cur[ih1:ir] = duck_gain + (1.0 - duck_gain) * 0.5 * (1.0 - np.cos(math.pi * x))
        env = np.minimum(env, cur)
        applied += 1
    if not applied:
        return 0
    low, high = _split_low_high_ola(bgm, cutoff_hz=cutoff_hz)
    bgm[:] = high + low * env[:, None]
    return applied


def write_wav_s16(path: str, buf: np.ndarray):
    pcm = (np.clip(buf, -0.99, 0.99) * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def loudnorm_two_pass(src_wav: str, dst_wav: str, target_i: float = -14.0, target_tp: float = -1.5, lra: float = 11.0):
    # Pre-limit single loud transients instead of scaling down the entire documentary!
    limit_af = "alimiter=limit=0.89:level=0:latency=1"
    probe = subprocess.run(
        [
            "ffmpeg", "-i", src_wav,
            "-af", f"{limit_af},loudnorm=I={target_i}:TP={target_tp}:LRA={lra}:print_format=json",
            "-f", "null", "-",
        ],
        capture_output=True, text=True, check=True,
    )
    m = re.search(r"\{\s*\"input_i\".*?\}", probe.stderr, re.S)
    if m:
        stats = json.loads(m.group(0))
        ln = (
            f"{limit_af},loudnorm=I={target_i}:TP={target_tp}:LRA={lra}:linear=true"
            f":measured_I={stats['input_i']}:measured_TP={stats['input_tp']}"
            f":measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}"
            f":offset={stats['target_offset']}"
        )
    else:
        ln = f"{limit_af},loudnorm=I={target_i}:TP={target_tp}:LRA={lra}"
    subprocess.run(
        ["ffmpeg", "-y", "-i", src_wav, "-af", ln, "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s24le", dst_wav],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--plan", required=True)
    p.add_argument("--voice", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--bgm-only", action="store_true", help="Output only continuous loop-crossfaded BGM stem (for vendor/real-sfx)")
    args = p.parse_args()

    plan_dir = os.path.dirname(os.path.abspath(args.plan))
    skill_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    lib_dir = os.path.join(skill_root, "library")
    lib_catalog = {}
    cat_sfx_meta = {}
    cat_path = os.path.join(lib_dir, "catalog.json")
    if os.path.exists(cat_path):
        raw_cat = json.load(open(cat_path, "r", encoding="utf-8"))
        for b in raw_cat.get("bgm", []):
            lib_catalog[b["id"]] = os.path.join(skill_root, b["file"])
        for s in raw_cat.get("sfx", []):
            cat_sfx_meta[s["id"]] = s

    def resolve_bgm(spec: str) -> str:
        if spec.startswith("db:"):
            key = spec[3:].strip()
            if key in lib_catalog and os.path.exists(lib_catalog[key]):
                return lib_catalog[key]
            cand = os.path.join(lib_dir, "bgm", f"{key}.mp3")
            if os.path.exists(cand):
                return cand
            raise FileNotFoundError(f"BGM id not found in local DB: {spec}")
        if os.path.isabs(spec):
            return spec
        cand = os.path.join(plan_dir, spec)
        return cand if os.path.exists(cand) else os.path.join(skill_root, spec)

    plan = json.load(open(args.plan, "r", encoding="utf-8"))
    voice_af = "highpass=f=75,equalizer=f=220:t=q:w=1.2:g=-1.5,equalizer=f=3200:t=q:w=1.0:g=2.0,acompressor=threshold=-19dB:ratio=2.5:attack=10:release=120"
    voice = load_stereo(args.voice, trim=plan.get("duration"), af=None if args.bgm_only else voice_af)
    dur = max(float(plan.get("duration", 0)), len(voice) / SR)
    total_n = int(dur * SR)

    bgm = np.zeros((total_n, 2), dtype=np.float32)
    xfade = float(plan.get("crossfade", 2.2))
    tracks = plan.get("bgm_tracks", [])
    for i, tr in enumerate(tracks):
        tpath = resolve_bgm(tr["file"])
        s0, s1 = float(tr["start"]), min(dur, float(tr["end"]))
        sec_dur = s1 - s0
        if sec_dur <= 0.2:
            continue
        # Load full remaining clip from offset so looping crossfades smoothly instead of hard-tiling!
        clip = load_stereo(tpath, start=float(tr.get("offset", 0.0)), af=f"lowpass=f={int(tr.get('lowpass', 7200))}")
        need = int(sec_dur * SR)
        clip = loop_with_crossfade(clip, need, xfade_sec=3.0)
        fi = min(need // 2, int((xfade if i > 0 else 1.0) * SR))
        fo = min(need // 2, int((xfade if i < len(tracks) - 1 else 2.2) * SR))
        if fi > 1:
            clip[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
        if fo > 1:
            clip[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
        place(bgm, clip, s0, gain=float(tr.get("gain", 0.42)))

    n_drop = apply_dropouts(bgm, plan.get("dropouts") or [])
    n_bduck = apply_impact_bass_duck(bgm, plan.get("sfx_hits") or [], cat_sfx_meta)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    if args.bgm_only:
        write_wav_s16(args.out, bgm)
        print(f"BGM STEM DONE: {args.out} ({os.path.getsize(args.out)/1024/1024:.1f} MB, dur={dur:.2f}s, dropouts={n_drop}, bass_ducks={n_bduck})")
        return

    bgm *= duck_env(voice, total_n, duck_db=float(plan.get("duck_db", -10.0)))[:, None]
    master = bgm
    vc = min(len(voice), total_n)
    master[:vc] += voice[:vc] * np.float32(0.98)

    sfx_dir = plan.get("sfx_dir")
    if sfx_dir:
        if sfx_dir == "db:sfx":
            sdir = os.path.join(lib_dir, "sfx")
        elif os.path.isabs(sfx_dir):
            sdir = sfx_dir
        else:
            cand = os.path.join(plan_dir, sfx_dir)
            sdir = cand if os.path.exists(cand) else os.path.join(lib_dir, "sfx")
        # Lazy-load ONLY SFX actually referenced in audio_plan.json (saves RAM!)
        wanted = {hit["sfx"] for hit in plan.get("sfx_hits", []) if hit.get("sfx")}
        sfx_lib = {}
        for fn in os.listdir(sdir):
            stem, ext = os.path.splitext(fn)
            if stem in wanted and ext.lower() in (".mp3", ".wav", ".ogg", ".flac", ".m4a"):
                sfx_lib[stem] = load_stereo(os.path.join(sdir, fn))
        for hit in plan.get("sfx_hits", []):
            name = hit.get("sfx")
            hfile = hit.get("file")
            if name and name in sfx_lib:
                place(master, sfx_lib[name], float(hit["t"]), gain=float(hit.get("gain", 0.5)), max_dur=hit.get("max_dur"))
            elif hfile:
                cand = os.path.realpath(hfile if os.path.isabs(hfile) else os.path.join(plan_dir, hfile))
                sfx_root = os.path.realpath(os.path.join(plan_dir, "assets", "sfx"))
                if cand.startswith(sfx_root + os.sep) and os.path.isfile(cand):
                    place(master, load_stereo(cand), float(hit["t"]), gain=float(hit.get("gain", 0.5)), max_dur=hit.get("max_dur"))

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        pre = tf.name
    try:
        write_wav_s16(pre, master)
        loudnorm_two_pass(pre, args.out, target_i=-14.0, target_tp=-1.5, lra=11.0)
    finally:
        if os.path.exists(pre):
            os.unlink(pre)
    print(f"DONE (2-pass -14 LUFS + alimiter): {args.out} ({os.path.getsize(args.out)/1024/1024:.1f} MB)")


if __name__ == "__main__":
    main()
