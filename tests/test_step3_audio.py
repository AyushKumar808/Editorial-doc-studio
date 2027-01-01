import json
import math
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import mix_real_audio  # noqa: E402
import pace_voice  # noqa: E402
import timeline_to_cues  # noqa: E402


def _write_test_wav(path: Path, buf: np.ndarray, sr: int = 48000) -> None:
    pcm = (np.clip(buf, -0.99, 0.99) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


class TestStep3Audio(unittest.TestCase):
    def test_pace_voice_valley_snap_room_tone_and_shift(self):
        sr = pace_voice.SR
        t = np.arange(sr * 6, dtype=np.float32) / sr
        tone = 0.25 * np.sin(2.0 * math.pi * 240.0 * t)
        # Put a clean quiet valley at 2.95..3.15s so target 2.92s snaps cleanly inside it
        env = np.ones_like(t)
        env[(t >= 2.95) & (t <= 3.15)] = 0.002
        buf = np.stack([tone * env, tone * env], axis=1).astype(np.float32)

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            raw_wav = tdp / "narration.wav"
            words_p = tdp / "words.json"
            pauses_p = tdp / "pauses.json"
            _write_test_wav(raw_wav, buf, sr)
            words = {
                "audio_sha256": pace_voice.sha256_file(raw_wav),
                "duration": 6.0,
                "segments": [
                    {"start": 0.1, "end": 2.9, "text": "Part one ends here?"},
                    {"start": 3.2, "end": 5.8, "text": "Part two continues cleanly."},
                ],
                "words": [
                    {"word": "Part", "start": 0.1, "end": 0.5},
                    {"word": "here?", "start": 2.5, "end": 2.9},
                    {"word": "Part", "start": 3.2, "end": 3.6},
                    {"word": "cleanly.", "start": 5.4, "end": 5.8},
                ],
            }
            words_p.write_text(json.dumps(words), encoding="utf-8")
            pauses_p.write_text(
                json.dumps([{"after_sec": 2.92, "gap": 1.1, "sfx": "riser_1", "dropout": True, "reason": "question pause"}]),
                encoding="utf-8",
            )
            subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "pace_voice.py"),
                    "--voice", str(raw_wav), "--words", str(words_p),
                    "--pauses", str(pauses_p), "--in-place",
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            # Raw backup preserved!
            self.assertTrue((tdp / "narration_raw.wav").is_file())
            paced_words = json.loads(words_p.read_text(encoding="utf-8"))
            self.assertEqual(paced_words["audio_sha256"], pace_voice.sha256_file(raw_wav))
            self.assertGreater(paced_words["duration"], 7.0)
            ap = paced_words["pacing_applied"]["pauses"][0]
            self.assertGreaterEqual(ap["snapped_sec"], 2.95)
            self.assertLessEqual(ap["snapped_sec"], 3.16)
            # Word after pause shifted strictly by +1.1s
            self.assertAlmostEqual(paced_words["words"][2]["start"], 4.3, delta=0.02)
            # Room tone inside gap must match clean source floor (~ -64 dBFS), NOT jump to -40 dBFS!
            paced_audio = pace_voice.load_stereo_f32(raw_wav)
            g0 = int((ap["new_gap_start"] + 0.15) * sr)
            g1 = int((ap["new_gap_end"] - 0.15) * sr)
            gap_rms = float(np.sqrt(np.mean(paced_audio[g0:g1] ** 2)))
            gap_db = 20.0 * math.log10(max(1e-8, gap_rms))
            self.assertGreater(gap_db, -72.0)
            self.assertLess(gap_db, -42.0)
            # Captions.js strictly valid JSON array (no trailing comma)
            cap_txt = (tdp / "captions.js").read_text(encoding="utf-8")
            marker = "export const CAPTIONS = "
            body_txt = cap_txt[cap_txt.index(marker) + len(marker) :]
            arr_txt = body_txt[: body_txt.rindex("]") + 1]
            cues = json.loads(arr_txt)
            self.assertGreaterEqual(len(cues), 2)
            self.assertIn("words", cues[0])
            # Hints JSON uses real film-editor anchor: riser ENDS on reveal (`gap_end`)!
            hints = json.loads((tdp / "paced_sfx_hints.json").read_text(encoding="utf-8"))
            self.assertEqual(hints["sfx_hints"][0]["id"], "riser_1")
            self.assertEqual(hints["sfx_hints"][0]["anchor"], "peak")
            self.assertAlmostEqual(hints["sfx_hints"][0]["t"], ap["new_gap_end"], delta=0.01)
            self.assertEqual(len(hints["dropouts"]), 1)

    def test_pace_voice_blocks_mid_word_cut(self):
        sr = pace_voice.SR
        t = np.arange(sr * 4, dtype=np.float32) / sr
        tone = 0.25 * np.sin(2.0 * math.pi * 240.0 * t)
        # Put ONLY a tiny 25ms consonant dip inside continuous speech (like "demo-cracy")!
        env = np.ones_like(t)
        env[(t >= 2.00) & (t <= 2.025)] = 0.002
        buf = np.stack([tone * env, tone * env], axis=1).astype(np.float32)
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            raw_wav = tdp / "narration.wav"
            words_p = tdp / "words.json"
            pauses_p = tdp / "pauses.json"
            _write_test_wav(raw_wav, buf, sr)
            words_p.write_text(json.dumps({"duration": 4.0, "segments": [], "words": []}), encoding="utf-8")
            pauses_p.write_text(json.dumps([{"after_sec": 2.01, "gap": 1.0}]), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "pace_voice.py"), "--voice", str(raw_wav), "--words", str(words_p), "--pauses", str(pauses_p)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("BLOCKED MID-WORD CUT", proc.stderr + proc.stdout)

    def test_auto_suggest_spacing(self):
        words = []
        t = 0.2
        for i in range(60):
            w = f"word{i}"
            if i in (8, 18, 28, 42, 55):
                w = "1991?" if i in (18, 55) else "1978."
            words.append({"word": w, "start": round(t, 2), "end": round(t + 0.4, 2)})
            t += 0.9
        sug = pace_voice.auto_suggest_pauses({"duration": t, "words": words}, max_per_min=5, min_spacing=8.5)
        self.assertGreaterEqual(len(sug), 2)
        self.assertLessEqual(len(sug), 5)
        for a, b in zip(sug, sug[1:]):
            self.assertGreaterEqual(b["after_sec"] - a["after_sec"], 8.5)

    def test_voice_af_ssot_and_spectral_guards(self):
        self.assertIn("deesser=", mix_real_audio.VOICE_AF)
        self.assertEqual(timeline_to_cues.VOICE_AF, mix_real_audio.VOICE_AF)
        cat = json.loads((SKILL_ROOT / "library" / "catalog.json").read_text(encoding="utf-8"))
        cat_map = {s["id"]: s for s in cat["sfx"]}
        c_wind, _ = timeline_to_cues.build_cue({"t": 0.0, "sfx": "amb_wind_low"}, cat_map, {}, auto_vary=False, is_ambient=True)
        self.assertEqual(c_wind["lowpass"], 1800)  # SPECTRAL_GUARDS beats generic 4500 ambient default
        c_wind_ovr, _ = timeline_to_cues.build_cue({"t": 0.0, "sfx": "amb_wind_low", "lowpass": 3200}, cat_map, {}, auto_vary=False, is_ambient=True)
        self.assertEqual(c_wind_ovr["lowpass"], 3200)  # explicit cue override still wins
        c_imp, _ = timeline_to_cues.build_cue({"t": 1.0, "sfx": "impact_2"}, cat_map, {}, auto_vary=False)
        self.assertEqual(c_imp["highpass"], 65)

    def test_duck_env_swells_smoothly_in_gap(self):
        sr = mix_real_audio.SR
        voice = np.zeros((sr * 4, 2), dtype=np.float32)
        voice[: sr * 1] = 0.25
        voice[sr * 3 :] = 0.25
        env = mix_real_audio.duck_env(voice, sr * 4, duck_db=-8.5)
        ducked = float(np.mean(env[int(0.4 * sr) : int(0.8 * sr)]))
        swelled = float(np.mean(env[int(2.4 * sr) : int(2.8 * sr)]))
        self.assertLess(ducked, 0.5)
        self.assertGreater(swelled, 0.85)  # recovered cleanly across 2.0s pause!

    def test_validate_chapter_mood_clash_on_ambient(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            ch = proj / "work" / "ch00"
            ch.mkdir(parents=True)
            (proj / "storyboard_spine.json").write_text(json.dumps({"genre": "documentary"}), encoding="utf-8")
            (ch / "timeline_ch00.json").write_text(json.dumps({
                "chapter": "ch00",
                "mode": "body",
                "start": 0.0,
                "end": 12.0,
                "shots": [
                    {"t": 0.0, "end": 6.0, "kind": "photo", "layout": "a", "mood": "mourning", "media_ids": ["p1"], "sfx": []},
                    {"t": 6.0, "end": 12.0, "kind": "photo", "layout": "b", "mood": "industrial", "media_ids": ["p2"], "sfx": []},
                ],
                "bridge_sfx": [{"t": 2.0, "id": "mechanism"}],  # avoid_moods includes 'mourning'!
                "ambient": [{"t": 8.0, "id": "amb_wind_low", "loop_to": 3.0}],  # avoid_moods includes 'industrial'!
            }), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "validate_chapter.py"), "--project", str(proj), "--chapter", "ch00", "--strict-mood"],
                capture_output=True, text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("MOOD_CLASH", proc.stdout + proc.stderr)
            self.assertIn("mechanism", proc.stdout + proc.stderr)
            self.assertIn("amb_wind_low", proc.stdout + proc.stderr)

    def test_adaptive_voice_af_and_bgm_normalization(self):
        sr = mix_real_audio.SR
        t = np.arange(sr * 2, dtype=np.float32) / sr
        # 1. Boxy noisy voice (with real quiet gaps containing noise) vs clean bright sibilant voice (with clean gaps)
        rng = np.random.default_rng(7)
        speech_mask = np.ones(len(t), dtype=np.float32)
        speech_mask[(t >= 0.6) & (t <= 1.2)] = 0.0
        boxy_noisy = (0.20 * np.sin(2 * math.pi * 280 * t) * speech_mask + 0.015 * rng.standard_normal(len(t))).astype(np.float32)
        sibilant_clean = ((0.20 * np.sin(2 * math.pi * 1200 * t) + 0.08 * np.sin(2 * math.pi * 6200 * t)) * speech_mask).astype(np.float32)
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            p_boxy = tdp / "boxy.wav"
            p_sib = tdp / "sib.wav"
            _write_test_wav(p_boxy, np.stack([boxy_noisy, boxy_noisy], axis=1), sr)
            _write_test_wav(p_sib, np.stack([sibilant_clean, sibilant_clean], axis=1), sr)
            af_boxy, pr_boxy = mix_real_audio.build_adaptive_voice_af(str(p_boxy), return_profile=True)
            af_sib, pr_sib = mix_real_audio.build_adaptive_voice_af(str(p_sib), return_profile=True)
            self.assertIn("afftdn=", af_boxy)  # noisy floor triggers adaptive denoise!
            self.assertNotIn("afftdn=", af_sib)  # clean voice untouched by denoise!
            self.assertIn("highshelf=f=6000", af_sib)  # sibilant voice triggers silky shelf!
            self.assertGreater(pr_boxy["body"], pr_sib["body"])

            # 2. Quiet BGM (-20 dB quieter) gets positive norm_db boost so tracks stay balanced!
            b_loud = (0.25 * np.sin(2 * math.pi * 90 * t)).astype(np.float32)
            b_quiet = (0.025 * np.sin(2 * math.pi * 320 * t)).astype(np.float32)
            pb_loud = tdp / "loud.wav"
            pb_quiet = tdp / "quiet.wav"
            _write_test_wav(pb_loud, np.stack([b_loud, b_loud], axis=1), sr)
            _write_test_wav(pb_quiet, np.stack([b_quiet, b_quiet], axis=1), sr)
            _, norm_loud, _ = mix_real_audio.build_adaptive_bgm_af(str(pb_loud), 0.0, {})
            af_quiet, norm_quiet, _ = mix_real_audio.build_adaptive_bgm_af(str(pb_quiet), 0.0, {})
            self.assertGreater(norm_quiet - norm_loud, 15.0)
            self.assertIn("lowshelf=f=120", af_quiet)  # thin track gets gentle sub-warmth!


if __name__ == "__main__":
    unittest.main()
