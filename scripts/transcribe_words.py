#!/usr/bin/env python3
"""
Pluggable Word-Level ASR Transcriber (`transcribe_words.py`).
Supports:
  - faster-whisper (default in `auto` when installed; int8 CPU + Silero VAD, ~4x faster)
  - openai-whisper (fallback)
  - tinyasr (C-API ctypes adapter for dkaraush/tinyasr; requires built shared lib + .tzf + silero_vad.onnx)

Safety guards:
  - Filters zero-duration / empty EOF segments cleanly (with transparent warning log).
  - Extracts compact context terms (years, numbers, proper nouns) from optional --script
    for Whisper `initial_prompt` or `tinyasr_file_set_context` (audio stays ground truth).
  - Optional --emit-beats writes word-level key-token timestamps for syllable-accurate triggers.
"""

import argparse
import ctypes
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import tempfile
import time
import wave
from concurrent.futures import ProcessPoolExecutor

import numpy as np


def audit_transcript(segs: list[dict], duration: float) -> dict:
    flags = []
    prev_end = 0.0
    prev_norm = ""
    repeat_streak = 0
    # Unexpected scripts for hi/en/hinglish narration (Hangul, Tamil, CJK, replacement chars)
    weird_re = re.compile(r"[\uAC00-\uD7AF\u0B80-\u0BFF\u0C00-\u0C7F\u0D00-\u0D7F\u4E00-\u9FFF\uFFFD]")
    for s in segs:
        st, en, txt = float(s["start"]), float(s["end"]), (s.get("text") or "").strip()
        if st - prev_end > 4.5:
            flags.append({"type": "GAP", "t0": round(prev_end, 2), "t1": round(st, 2), "detail": f"{st - prev_end:.1f}s missing transcript"})
        prev_end = max(prev_end, en)

        if weird_re.search(txt):
            flags.append({"type": "GARBLED_SCRIPT", "t0": st, "t1": en, "detail": txt[:90]})
        toks = txt.split()
        if len(toks) >= 8 and len(set(toks)) / len(toks) < 0.30:
            flags.append({"type": "TOKEN_LOOP", "t0": st, "t1": en, "detail": txt[:90]})
        norm = re.sub(r"\W+", "", txt.lower())
        if norm and norm == prev_norm:
            repeat_streak += 1
            if repeat_streak >= 1:
                flags.append({"type": "REPEAT_LINE", "t0": st, "t1": en, "detail": txt[:90]})
        else:
            repeat_streak = 0
        prev_norm = norm

    if duration - prev_end > 4.5:
        flags.append({"type": "TAIL_GAP", "t0": round(prev_end, 2), "t1": round(duration, 2), "detail": f"{duration - prev_end:.1f}s trailing gap"})
    return {
        "duration": round(duration, 2),
        "segments": len(segs),
        "flags_count": len(flags),
        "needs_original_script_or_manual_check": len(flags) > 0,
        "flags": flags,
    }


def extract_context_prompt(script_path: str | None, max_chars: int = 220) -> str:
    """Pull compact years, numbers, acronyms, and capitalized proper nouns from optional script."""
    if not script_path or not os.path.isfile(script_path):
        return ""
    txt = open(script_path, "r", encoding="utf-8-sig").read()
    hits = []
    seen = set()
    for m in re.finditer(r"\b(?:\d{4}|\d+(?:\.\d+)?%?|[A-Z][A-Za-z0-9&.-]{2,})\b", txt):
        tok = m.group(0).strip(".,;:!?()[]\"'")
        key = tok.casefold()
        if not tok or key in seen:
            continue
        seen.add(key)
        hits.append(tok)
    out = ", ".join(hits)
    return out[:max_chars].rsplit(",", 1)[0].strip() if len(out) > max_chars else out


def sanitize_segments(segs: list[dict], dur: float) -> tuple[list[dict], int]:
    """Drop empty or zero/negative-duration segments (prevents Whisper EOF bugs) and clamp monotonically."""
    clean = []
    dropped = 0
    prev_end = 0.0
    for s in segs:
        txt = (s.get("text") or "").strip()
        st = max(0.0, float(s.get("start", 0.0)))
        en = min(dur + 0.12, float(s.get("end", 0.0)))
        if not txt or en <= st + 0.01:
            dropped += 1
            continue
        if st < prev_end - 0.04:
            st = prev_end
            if en <= st + 0.01:
                dropped += 1
                continue
        words = []
        for w in s.get("words") or []:
            wt = (w.get("word") or "").strip()
            ws = max(st, float(w.get("start", st)))
            we = min(en, float(w.get("end", en)))
            if wt and we >= ws:
                words.append({"word": wt, "start": round(ws, 2), "end": round(we, 2)})
        clean.append({"start": round(st, 2), "end": round(en, 2), "text": txt, "words": words})
        prev_end = max(prev_end, round(en, 2))
    return clean, dropped


def resolve_engine(requested: str) -> str:
    if requested != "auto":
        return requested
    if importlib.util.find_spec("faster_whisper") is not None:
        return "faster-whisper"
    return "openai-whisper"


def _run_openai_whisper(wav_path, offset, model_name, lang, prompt):
    import torch
    import whisper
    torch.set_num_threads(3)
    m = whisper.load_model(model_name)
    kwargs = dict(
        task="transcribe",
        fp16=False,
        temperature=0.0,
        condition_on_previous_text=False,
        word_timestamps=True,
        verbose=False,
    )
    if lang and lang != "auto":
        kwargs["language"] = lang
    if prompt:
        kwargs["initial_prompt"] = prompt
    r = m.transcribe(wav_path, **kwargs)
    segs = []
    for s in r.get("segments", []):
        seg_words = [
            {"word": w["word"].strip(), "start": round(w["start"] + offset, 2), "end": round(w["end"] + offset, 2)}
            for w in (s.get("words") or [])
        ]
        segs.append({
            "start": round(s["start"] + offset, 2),
            "end": round(s["end"] + offset, 2),
            "text": (s.get("text") or "").strip(),
            "words": seg_words,
        })
    return segs


def _run_faster_whisper(wav_path, offset, model_name, lang, prompt):
    from faster_whisper import WhisperModel
    # int8 CPU uses CTranslate2; try offline local cache FIRST so stalled HuggingFace CDN never hangs 11 min!
    try:
        m = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
    except Exception:
        if os.environ.get("HF_HUB_OFFLINE") == "1":
            raise RuntimeError(
                f"Cached faster-whisper model '{model_name}' not found locally while HF_HUB_OFFLINE=1. "
                f"Use a cached model (base/small/tiny) or pass --transcript."
            )
        # Monitor REAL cache-folder byte growth while downloading -> kills slow 1.7 KB/s LFS stalls fast!
        import threading
        hf_root = os.environ.get("HF_HUB_CACHE") or os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")

        def _dir_bytes(d):
            tot = 0
            if os.path.isdir(d):
                for r, _, fs in os.walk(d):
                    for fn in fs:
                        try:
                            tot += os.path.getsize(os.path.join(r, fn))
                        except OSError:
                            pass
            return tot

        done_ev = threading.Event()
        stalled = {"flag": False, "bps": 0.0}

        def _watchdog():
            prev = _dir_bytes(hf_root)
            stall_sec = 0.0
            while not done_ev.wait(3.0):
                cur = _dir_bytes(hf_root)
                bps = (cur - prev) / 3.0
                prev = cur
                if bps < 200 * 1024:
                    stall_sec += 3.0
                    if stall_sec >= 15.0:
                        stalled["flag"] = True
                        stalled["bps"] = bps
                        print(
                            f"ERROR: STT_STALL — HuggingFace download stalled ({bps / 1024:.0f} KB/s < 200 KB/s for 15s). "
                            f"Use a locally cached model (base/small/tiny) or pass --transcript.",
                            file=sys.stderr, flush=True,
                        )
                        os._exit(2)
                else:
                    stall_sec = 0.0

        wd = threading.Thread(target=_watchdog, daemon=True)
        wd.start()
        local_model_dir = None
        try:
            # Watchdog ONLY guards the network download phase so cold CPU int8 model load never false-kills!
            from faster_whisper.utils import download_model
            local_model_dir = download_model(model_name, local_files_only=False)
        finally:
            done_ev.set()
        m = WhisperModel(local_model_dir or model_name, device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
    kwargs = dict(
        task="transcribe",
        beam_size=5,
        temperature=0.0,
        condition_on_previous_text=False,
        word_timestamps=True,
        vad_filter=True,
    )
    if lang and lang != "auto":
        kwargs["language"] = lang
    # Only pass initial_prompt to Whisper when explicitly provided via --prompt (auto Roman script
    # terms can confuse lang='hi' decoding; tinyasr uses BPE-filtered context biasing instead).
    if prompt:
        kwargs["initial_prompt"] = prompt
    seg_iter, _info = m.transcribe(wav_path, **kwargs)
    segs = []
    for s in seg_iter:
        seg_words = [
            {"word": w.word.strip(), "start": round(w.start + offset, 2), "end": round(w.end + offset, 2)}
            for w in (s.words or [])
            if w.word and w.word.strip()
        ]
        segs.append({
            "start": round(s.start + offset, 2),
            "end": round(s.end + offset, 2),
            "text": (s.text or "").strip(),
            "words": seg_words,
        })
    return segs


def _load_wav_float32_16k(wav_path: str) -> np.ndarray:
    with wave.open(wav_path, "rb") as wf:
        if wf.getnchannels() != 1 or wf.getframerate() != 16000 or wf.getsampwidth() != 2:
            raise ValueError(f"Expected 16kHz mono PCM16 WAV for tinyasr: {wav_path}")
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _run_tinyasr(wav_path, offset, lang, prompt, lib_path, model_path, vad_path):
    """ctypes adapter matching dkaraush/tinyasr include/tinyasr.h (v10+)."""
    lib_path = lib_path or os.environ.get("TINYASR_LIB", "")
    model_path = model_path or os.environ.get("TINYASR_MODEL", "")
    vad_path = vad_path or os.environ.get("TINYASR_VAD", "")
    if not lib_path or not os.path.isfile(lib_path):
        raise FileNotFoundError(
            "tinyasr shared library not found. Build `cargo build --release --features c-api` "
            "(cdylib/.dll) and pass --tinyasr-lib or set TINYASR_LIB."
        )
    if not model_path or not os.path.isfile(model_path) or not vad_path or not os.path.isfile(vad_path):
        raise FileNotFoundError(
            "tinyasr model (.tzf) or silero_vad.onnx missing. Pass --tinyasr-model & --tinyasr-vad "
            "(or set TINYASR_MODEL / TINYASR_VAD). Note: models must be decompressed (.tzf / .onnx)."
        )
    if not lang or lang == "auto":
        raise ValueError("tinyasr requires a single explicit --lang code (e.g., hi or en).")

    lib = ctypes.CDLL(lib_path)
    lib.tinyasr_load_file.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.tinyasr_load_file.restype = ctypes.c_void_p
    lib.tinyasr_set_threads.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.tinyasr_file_new.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
    lib.tinyasr_file_new.restype = ctypes.c_void_p
    lib.tinyasr_file_set_context.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_float]
    lib.tinyasr_file_push.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.c_size_t]
    lib.tinyasr_file_finish.argtypes = [ctypes.c_void_p]
    lib.tinyasr_file_next.argtypes = [ctypes.c_void_p]
    lib.tinyasr_file_next.restype = ctypes.c_char_p
    lib.tinyasr_file_free.argtypes = [ctypes.c_void_p]
    lib.tinyasr_free.argtypes = [ctypes.c_void_p]

    err = ctypes.create_string_buffer(512)
    m = lib.tinyasr_load_file(model_path.encode("utf-8"), vad_path.encode("utf-8"), err, len(err))
    if not m:
        raise RuntimeError(f"tinyasr_load_file failed: {err.value.decode('utf-8', 'replace')}")
    try:
        lib.tinyasr_set_threads(m, 4)
        f = lib.tinyasr_file_new(m, lang.encode("utf-8"), 4, err, len(err))
        if not f:
            raise RuntimeError(f"tinyasr_file_new failed: {err.value.decode('utf-8', 'replace')}")
        try:
            if prompt:
                p_bytes = prompt.encode("utf-8")
                lib.tinyasr_file_set_context(f, None, p_bytes, None, 1.5)
            pcm = _load_wav_float32_16k(wav_path)
            chunk = 16000 * 10
            all_words = []
            for pos in range(0, len(pcm), chunk):
                sl = np.ascontiguousarray(pcm[pos : pos + chunk], dtype=np.float32)
                lib.tinyasr_file_push(f, sl.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), len(sl))
                while True:
                    res = lib.tinyasr_file_next(f)
                    if not res:
                        break
                    all_words.extend(json.loads(res.decode("utf-8")))
            lib.tinyasr_file_finish(f)
            while True:
                res = lib.tinyasr_file_next(f)
                if not res:
                    break
                all_words.extend(json.loads(res.decode("utf-8")))
        finally:
            lib.tinyasr_file_free(f)
    finally:
        lib.tinyasr_free(m)

    # Group tinyasr word objects into readable sentence/pause segments.
    segs, cur = [], []
    for w in all_words:
        wt = (w.get("text") or "").strip()
        if not wt:
            continue
        wo = {
            "word": wt,
            "start": round(float(w["start"]) + offset, 2),
            "end": round(float(w["end"]) + offset, 2),
        }
        cur.append(wo)
        ends_sentence = wt.endswith((".", "?", "!", "।", "\n"))
        if ends_sentence or len(cur) >= 16:
            segs.append({
                "start": cur[0]["start"],
                "end": cur[-1]["end"],
                "text": " ".join(x["word"] for x in cur),
                "words": cur,
            })
            cur = []
    if cur:
        segs.append({
            "start": cur[0]["start"],
            "end": cur[-1]["end"],
            "text": " ".join(x["word"] for x in cur),
            "words": cur,
        })
    return segs


def _run_chunk(args):
    idx, wav_path, offset, engine, model_name, lang, prompt, t_lib, t_model, t_vad = args
    if engine == "faster-whisper":
        segs = _run_faster_whisper(wav_path, offset, model_name, lang, prompt)
    elif engine == "tinyasr":
        segs = _run_tinyasr(wav_path, offset, lang, prompt, t_lib, t_model, t_vad)
    else:
        segs = _run_openai_whisper(wav_path, offset, model_name, lang, prompt)
    return idx, segs


def build_beats_payload(words: list[dict]) -> dict:
    """Compact word-level trigger map for syllable-accurate stamps, counters & cuts."""
    key_re = re.compile(r"(?:\d+|[\u0900-\u097F]{2,}|[A-Za-z]{4,})")
    triggers = []
    for w in words:
        tok = (w.get("word") or "").strip(".,;:!?\"'()[]।—-")
        if not tok:
            continue
        if re.search(r"\d", tok) or key_re.fullmatch(tok):
            triggers.append({"token": tok, "start": w["start"], "end": w["end"]})
    return {"word_count": len(words), "words": words, "triggers": triggers}


def main():
    p = argparse.ArgumentParser(description="Pluggable word-level ASR transcriber")
    p.add_argument("--audio", help="Audio file (required unless --audit-only)")
    p.add_argument("--out", help="Output words.json path")
    p.add_argument("--audit-only", help="Run STT corruption/gap/loop audit on an existing words.json")
    p.add_argument("--engine", default="auto", choices=["auto", "faster-whisper", "openai-whisper", "tinyasr"])
    p.add_argument("--model", default="base", choices=["tiny", "base", "small", "medium"])
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--lang", default="hi", help="ISO language code or 'auto'")
    p.add_argument("--script", help="Optional original script file (used for tinyasr context biasing; opt-in --use-script-prompt for Whisper)")
    p.add_argument("--prompt", default="", help="Optional explicit initial_prompt for Whisper/faster-whisper")
    p.add_argument("--use-script-prompt", action="store_true", help="Also pass extracted script terms as Whisper initial_prompt")
    p.add_argument("--emit-beats", help="Optional output path for word-level beats JSON")
    p.add_argument("--tinyasr-lib", help="Path to built tinyasr shared library (.dll/.so/.dylib)")
    p.add_argument("--tinyasr-model", help="Path to uncompressed tinyasr .tzf model file")
    p.add_argument("--tinyasr-vad", help="Path to uncompressed silero_vad.onnx file")
    p.add_argument("--no-auto-upgrade", action="store_true", help="Disable automatic 'small' model retry on GARBLED_SCRIPT segments")
    args = p.parse_args()

    if args.audit_only:
        data = json.load(open(args.audit_only, "r", encoding="utf-8"))
        rep = audit_transcript(data.get("segments", []), float(data.get("duration", 0)))
        rp = os.path.splitext(args.audit_only)[0] + "_quality_report.json"
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        print(f"AUDIT: {rep['segments']} segs | {rep['flags_count']} flags -> {rp}")
        for fl in rep["flags"][:15]:
            print(f"  [{fl['type']}] {fl['t0']:.1f}s-{fl['t1']:.1f}s: {fl['detail']}")
        return

    if not args.audio or not args.out:
        p.error("--audio and --out are required unless using --audit-only")

    engine = resolve_engine(args.engine)
    script_terms = extract_context_prompt(args.script)
    prompt = args.prompt.strip() or (script_terms if (engine == "tinyasr" or args.use_script_prompt) else "")

    dur = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", args.audio
    ], text=True, timeout=30).strip())
    workers = 1 if (dur < 120 or engine == "tinyasr") else max(1, args.workers)
    step = dur / workers
    tmp_dir = tempfile.mkdtemp(prefix="doc_asr_")
    jobs = []
    t0 = time.time()
    try:
        for i in range(workers):
            s0 = i * step
            wav = os.path.join(tmp_dir, f"c{i}.wav")
            subprocess.run([
                "ffmpeg", "-y", "-ss", f"{s0:.2f}", "-t", f"{step:.2f}",
                "-i", args.audio, "-ar", "16000", "-ac", "1", wav
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
            jobs.append((i, wav, s0, engine, args.model, args.lang, prompt, args.tinyasr_lib, args.tinyasr_model, args.tinyasr_vad))

        raw_segs = []
        if workers == 1:
            results = [_run_chunk(jobs[0])]
        else:
            with ProcessPoolExecutor(max_workers=workers) as ex:
                results = sorted(ex.map(_run_chunk, jobs), key=lambda x: x[0])
        for _, segs in results:
            raw_segs.extend(segs)
    finally:
        for _, wav, *_ in jobs:
            if os.path.exists(wav):
                os.unlink(wav)
        if os.path.isdir(tmp_dir):
            os.rmdir(tmp_dir)

    all_segs, dropped = sanitize_segments(raw_segs, dur)

    # Auto-upgrade garbled tiny/base Whisper chunks to 'small' so Hindi/Hinglish never ships Korean/Arabic gibberish.
    auto_upgraded = []
    if not args.no_auto_upgrade and engine in ("faster-whisper", "openai-whisper") and args.model in ("tiny", "base"):
        pre_flags = [fl for fl in audit_transcript(all_segs, dur)["flags"] if fl["type"] == "GARBLED_SCRIPT"]
        if pre_flags:
            up_tmp = tempfile.mkdtemp(prefix="doc_asr_up_")
            try:
                for fi, fl in enumerate(pre_flags):
                    a0 = max(0.0, float(fl["t0"]) - 0.2)
                    a1 = min(dur, float(fl["t1"]) + 0.2)
                    if a1 - a0 < 0.3:
                        continue
                    idx_match = [
                        k for k, s in enumerate(all_segs)
                        if abs(s["start"] - fl["t0"]) < 0.15 and abs(s["end"] - fl["t1"]) < 0.15
                    ]
                    if not idx_match:
                        continue
                    up_wav = os.path.join(up_tmp, f"u{fi}.wav")
                    subprocess.run([
                        "ffmpeg", "-y", "-ss", f"{a0:.2f}", "-t", f"{a1 - a0:.2f}",
                        "-i", args.audio, "-ar", "16000", "-ac", "1", up_wav
                    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
                    _, up_segs = _run_chunk((fi, up_wav, a0, engine, "small", args.lang, prompt, None, None, None))
                    up_clean, _ = sanitize_segments(up_segs, dur)
                    if up_clean and not any(x["type"] == "GARBLED_SCRIPT" for x in audit_transcript(up_clean, dur)["flags"]):
                        joined = " ".join(s["text"].strip() for s in up_clean if s["text"].strip())
                        target_i = idx_match[0]
                        old_txt = all_segs[target_i]["text"]
                        all_segs[target_i]["text"] = joined
                        all_segs[target_i]["words"] = [w for s in up_clean for w in (s.get("words") or [])]
                        auto_upgraded.append({"t0": round(a0, 2), "t1": round(a1, 2), "old": old_txt[:60], "new": joined[:80]})
            finally:
                for fn in os.listdir(up_tmp):
                    os.unlink(os.path.join(up_tmp, fn))
                os.rmdir(up_tmp)
            if auto_upgraded:
                print(f"AUTO-UPGRADED {len(auto_upgraded)} garbled segment(s) using model='small'", flush=True)

    all_words = [w for s in all_segs for w in (s.get("words") or [])]

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    h = hashlib.sha256()
    with open(args.audio, "rb") as af:
        for block in iter(lambda: af.read(1048576), b""):
            h.update(block)
    payload = {
        "audio_sha256": h.hexdigest(),
        "engine": engine,
        "model": args.model if engine != "tinyasr" else os.path.basename(args.tinyasr_model or os.environ.get("TINYASR_MODEL", "tinyasr")),
        "duration": round(dur, 3),
        "language": args.lang,
        "auto_upgraded_segments": auto_upgraded,
        "segments": all_segs,
        "words": all_words,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    txt_out = os.path.splitext(args.out)[0] + ".txt"
    with open(txt_out, "w", encoding="utf-8") as f:
        for s in all_segs:
            m0, s0 = divmod(int(s["start"]), 60)
            m1, s1 = divmod(int(s["end"]), 60)
            f.write(f"[{m0:02d}:{s0:02d}->{m1:02d}:{s1:02d}] ({s['start']:.2f}-{s['end']:.2f}) {s['text']}\n")

    if args.emit_beats:
        os.makedirs(os.path.dirname(os.path.abspath(args.emit_beats)), exist_ok=True)
        with open(args.emit_beats, "w", encoding="utf-8") as f:
            json.dump(build_beats_payload(all_words), f, ensure_ascii=False, indent=2)

    rep = audit_transcript(all_segs, dur)
    rp = os.path.splitext(args.out)[0] + "_quality_report.json"
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    extra = f" | dropped_empty={dropped}" if dropped else ""
    print(f"DONE [{engine}] in {time.time() - t0:.1f}s | dur={dur:.2f}s | {len(all_segs)} segs | {len(all_words)} words{extra} | STT flags={rep['flags_count']} -> {args.out}")
    if rep["flags_count"]:
        print(f"  WARNING: Check {rp} (or supply original script .txt to avoid STT errors!)")


if __name__ == "__main__":
    main()
