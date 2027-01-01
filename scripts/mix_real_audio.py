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

# Fallback broadcast vocal chain (SSOT — shared with scripts/timeline_to_cues.py).
# Prefer build_adaptive_voice_af(voice_path) so ANY voice (male/female/TTS/noisy mic) gets sculpted cleanly!
VOICE_AF = (
    "highpass=f=75,equalizer=f=290:t=q:w=1.3:g=-2.6,"
    "equalizer=f=1850:t=q:w=1.0:g=1.8,"
    "deesser=i=0.62:m=0.55:f=0.45:s=o,"
    "highshelf=f=6000:g=-1.8,"
    "acompressor=threshold=-20dB:ratio=2.8:attack=12:release=140:makeup=1.5"
)

ENERGY_OFFSETS_DB = {
    "hook": 1.5,
    "climax": 2.0,
    "tension": 0.8,
    "body": 0.0,
    "somber": -1.2,
    "data": -2.2,
    "outro": 0.5,
}


def measure_spectral_profile(audio: np.ndarray, sample_sec: float = 90.0) -> dict:
    """Measure active RMS, quiet floor, and 5-band spectral balance on any stereo audio."""
    if len(audio) < 1024:
        return {"active_rms_db": -20.0, "floor_db": -64.0, "sub": 0.2, "body": 0.55, "mid": 0.20, "pres": 0.03, "sib": 0.008}
    mono = audio.mean(axis=1)
    # 50ms window RMS for active loudness & floor (robust to long quiet intros!)
    win = max(256, int(0.050 * SR))
    n_blk = len(mono) // win
    frames = mono[: n_blk * win].reshape(n_blk, win)
    f_rms = np.sqrt(np.mean(frames * frames, axis=1))
    f_db = 20.0 * np.log10(np.maximum(1e-6, f_rms))
    nz = f_db[f_db > -55.0]
    if len(nz) >= 8:
        active_thresh = max(-55.0, float(np.percentile(nz, 30)))
        active_rms_db = float(np.median(nz[nz >= active_thresh]))
    else:
        active_rms_db = float(20.0 * math.log10(max(1e-6, float(np.sqrt(np.mean(mono * mono))))))
    # Estimate true background noise floor strictly from non-speech quiet frames (>14 dB below active speech),
    # so dense/continuous clean speech or studio recordings NEVER falsely trigger afftdn denoising!
    quiet_gaps = f_db[(f_db > -78.0) & (f_db < active_rms_db - 14.0)]
    floor_db = float(np.percentile(quiet_gaps, 20)) if len(quiet_gaps) >= 6 else -64.0

    # FFT over highest-energy representative slice (up to sample_sec)
    cap = min(len(mono), int(sample_sec * SR))
    chunk = mono[:cap]
    spec = np.abs(np.fft.rfft(chunk)) ** 2
    fr = np.fft.rfftfreq(len(chunk), 1.0 / SR)
    tot = float(spec.sum()) + 1e-12
    share = lambda a, b: float(spec[(fr >= a) & (fr < b)].sum()) / tot
    return {
        "active_rms_db": round(active_rms_db, 2),
        "floor_db": round(floor_db, 2),
        "sub": round(share(0, 140), 4),
        "body": round(share(140, 600), 4),
        "mid": round(share(600, 3000), 4),
        "pres": round(share(3000, 5000), 4),
        "sib": round(share(5000, 8000), 4),
    }


def build_adaptive_voice_af(voice_path: str, return_profile: bool = False):
    """Auto-profile ANY voiceover (deep male, bright female, TTS, noisy mic, studio condenser)
    and build a broadcast-safe EQ + de-esser + conditional denoise + leveling chain."""
    audio = load_stereo(voice_path, trim=90.0)
    prof = measure_spectral_profile(audio)
    filters = ["highpass=f=75"]
    # Clean room noise ONLY when actual non-speech gaps have audible noise (> -48 dB and SNR < 40 dB)
    if -48.0 < prof["floor_db"] < (prof["active_rms_db"] - 12.0):
        filters.append("afftdn=nf=-25")
    # Adaptive boxy mud trim at 290 Hz (scales smoothly with measured 140-600 Hz excess)
    if prof["body"] > 0.62:
        mud_cut = -min(3.8, 1.8 + (prof["body"] - 0.62) * 8.0)
    elif prof["body"] < 0.45:
        mud_cut = -0.4
    else:
        mud_cut = -1.6
    filters.append(f"equalizer=f=290:t=q:w=1.3:g={mud_cut:.2f}")
    # Adaptive speech presence at 1.85 kHz (pulls recessed voices cleanly in front of BGM)
    if prof["mid"] < 0.22:
        pres_boost = min(2.8, 1.4 + (0.22 - prof["mid"]) * 12.0)
    else:
        pres_boost = 0.8
    filters.append(f"equalizer=f=1850:t=q:w=1.0:g={pres_boost:.2f}")
    # Adaptive de-esser + silky 6 kHz taming (targets ~0.5-0.7% sibilance band on earphones!)
    sib_excess = max(0.0, prof["sib"] - 0.005)
    deess_i = min(0.82, max(0.35, 0.42 + sib_excess * 26.0))
    filters.append(f"deesser=i={deess_i:.2f}:m=0.55:f=0.45:s=o")
    if prof["sib"] > 0.008:
        shelf_cut = -min(3.5, 1.0 + (prof["sib"] - 0.008) * 140.0)
        filters.append(f"highshelf=f=6000:g={shelf_cut:.2f}")
    # Gentle broadcast compression (ratio=2.0 keeps natural cinematic LRA dynamic swing!)
    filters.append("acompressor=threshold=-18dB:ratio=2.0:attack=14:release=160:makeup=1.0")
    af = ",".join(filters)
    return (af, prof) if return_profile else af


def build_adaptive_bgm_af(clip_path: str, start: float, tr: dict) -> tuple[str, float, dict]:
    """Auto-profile any BGM track: normalize active loudness to -18 dBFS nominal bed
    (eliminating 20+ dB jumps across tracks like bgm_drive vs bgm_finale!),
    preserve a rich warm cinema sub-foundation (<140 Hz), and carve a wide 250-3000 Hz
    vocal pocket so BGM gives Netflix chest-weight WITHOUT ever masking narrator speech!"""
    sample = load_stereo(clip_path, start=start, trim=75.0)
    prof = measure_spectral_profile(sample)
    norm_db = max(-14.0, min(24.0, -18.0 - prof["active_rms_db"]))
    lowpass = int(tr.get("lowpass", 8500))
    pocket_dip = float(tr.get("pocket_dip_db", -4.5))
    parts = [f"lowpass=f={lowpass}"]
    if prof["sub"] < 0.25:
        parts.append("lowshelf=f=120:g=5.5")
    elif prof["sub"] < 0.50:
        parts.append("lowshelf=f=120:g=3.0")
    else:
        parts.append("lowshelf=f=110:g=1.5")
    # Wide vocal-pocket carve (keeps sub warm below 140 Hz while opening space for speech 300-3000 Hz!)
    if abs(pocket_dip) > 0.05:
        parts.append(f"equalizer=f=450:t=q:w=1.0:g={pocket_dip * 0.55:.1f}")
        parts.append(f"equalizer=f=1750:t=q:w=0.9:g={pocket_dip:.1f}")
    return ",".join(parts), norm_db, prof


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


def duck_env(voice: np.ndarray, total_n: int, duck_db: float = -8.5) -> np.ndarray:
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
        # Fast duck on speech entry (~25ms feel), slower organic swell release (~0.5-0.7s across gaps!)
        val = val * 0.28 + a * 0.72 if a > val else val * 0.90 + a * 0.10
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
    adaptive_voice = bool(plan.get("adaptive_mastering", True))
    if args.bgm_only:
        voice = load_stereo(args.voice, trim=plan.get("duration"), af=None)
        v_prof = measure_spectral_profile(voice)
    elif adaptive_voice:
        v_af, v_prof_raw = build_adaptive_voice_af(args.voice, return_profile=True)
        voice = load_stereo(args.voice, trim=plan.get("duration"), af=v_af)
        v_prof = measure_spectral_profile(voice)
        print(f"ADAPTIVE VOICE: floor={v_prof_raw['floor_db']:.1f}dB body={v_prof_raw['body']*100:.0f}% mid={v_prof_raw['mid']*100:.0f}% sib={v_prof_raw['sib']*100:.2f}% -> af='{v_af}'")
    else:
        voice = load_stereo(args.voice, trim=plan.get("duration"), af=VOICE_AF)
        v_prof = measure_spectral_profile(voice)
    dur = max(float(plan.get("duration", 0)), len(voice) / SR)
    total_n = int(dur * SR)

    # Target BGM bed relative to actual processed voice stem (auto-balances ANY voice + ANY track!)
    # Pre-duck offset of -4.5 dB paired with the wide -4.5 dB vocal pocket carve:
    # gives warm cinema sub-foundation (<140 Hz) underneath crisp unobstructed voice,
    # swelling organically during breathing pauses & act shifts!
    bgm_rel_db = float(plan.get("bgm_under_voice_db", -4.5))
    target_bed_rms_db = v_prof["active_rms_db"] + bgm_rel_db
    auto_norm_bgm = bool(plan.get("auto_normalize_bgm", True))

    bgm = np.zeros((total_n, 2), dtype=np.float32)
    xfade = float(plan.get("crossfade", 2.2))
    tracks = plan.get("bgm_tracks", [])
    for i, tr in enumerate(tracks):
        tpath = resolve_bgm(tr["file"])
        s0, s1 = float(tr["start"]), min(dur, float(tr["end"]))
        sec_dur = s1 - s0
        if sec_dur <= 0.2:
            continue
        t_off = float(tr.get("offset", 0.0))
        if auto_norm_bgm and not tr.get("raw_gain"):
            bgm_af, norm_db, b_prof = build_adaptive_bgm_af(tpath, t_off, tr)
            energy_key = str(tr.get("energy") or "").strip().lower()
            energy_db = float(tr.get("energy_db", ENERGY_OFFSETS_DB.get(energy_key, 0.0)))
            # Explicit gain in plan still scales relative to default 0.38 if author nudged it
            user_trim_db = 20.0 * math.log10(max(0.05, float(tr.get("gain", 0.38)) / 0.38)) if "gain" in tr else 0.0
            final_db = (target_bed_rms_db - (-18.0)) + norm_db + energy_db + user_trim_db
            eff_gain = float(10.0 ** (max(-30.0, min(18.0, final_db)) / 20.0))
            print(
                f"ADAPTIVE BGM[{i}]: {os.path.basename(tpath)} raw={b_prof['active_rms_db']:.1f}dB "
                f"sub={b_prof['sub']*100:.0f}% -> norm={norm_db:+.1f}dB energy={energy_db:+.1f}dB eff_gain={eff_gain:.3f}"
            )
        else:
            pocket_dip = float(tr.get("pocket_dip_db", -3.0))
            bgm_af = f"lowpass=f={int(tr.get('lowpass', 8500))}"
            if abs(pocket_dip) > 0.05:
                bgm_af += f",equalizer=f=1850:t=q:w=1.1:g={pocket_dip:.1f}"
            eff_gain = float(tr.get("gain", 0.42))
        clip = load_stereo(tpath, start=t_off, af=bgm_af)
        need = int(sec_dur * SR)
        clip = loop_with_crossfade(clip, need, xfade_sec=3.0)
        fi = min(need // 2, int((xfade if i > 0 else 0.8) * SR))
        fo = min(need // 2, int((xfade if i < len(tracks) - 1 else 2.2) * SR))
        if fi > 1:
            clip[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
        if fo > 1:
            clip[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
        place(bgm, clip, s0, gain=eff_gain)

    n_drop = apply_dropouts(bgm, plan.get("dropouts") or [])
    n_bduck = apply_impact_bass_duck(bgm, plan.get("sfx_hits") or [], cat_sfx_meta)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    if args.bgm_only:
        write_wav_s16(args.out, bgm)
        print(f"BGM STEM DONE: {args.out} ({os.path.getsize(args.out)/1024/1024:.1f} MB, dur={dur:.2f}s, dropouts={n_drop}, bass_ducks={n_bduck})")
        return

    bgm *= duck_env(voice, total_n, duck_db=float(plan.get("duck_db", -8.5)))[:, None]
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
