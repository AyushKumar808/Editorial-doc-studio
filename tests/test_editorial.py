import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from media_review import fingerprint, identity, inspect_asset
from check_pacing import check_chapter
from validate_chapter import _extract_all_numbers
from timeline_to_cues import main as build_audio_sheet, run_verify
from mix_real_audio import music_gain


class AmbientCueTests(unittest.TestCase):
    def test_ambient_is_a_continuous_bed(self):
        from timeline_to_cues import build_cue
        cue,missing=build_cue({"sfx":"amb_city_distant","t":2,"loop_to":5}, {}, {}, auto_vary=False, is_ambient=True)
        self.assertIsNone(missing)
        self.assertTrue(cue["bed"])
        self.assertEqual(cue["role"],"ambience")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_no_phantom_placements(self):
        shots = [dict(kind="photo", t=i*6, end=i*6+6, media_ids=[], sfx=[{"t":i*6+.4},{"t":i*6+3}]) for i in range(10)]
        issues = check_chapter("control", 0, 60, shots, [], "body")
        self.assertTrue(any("Real media 0.0" in s for s in issues))
        for i, shot in enumerate(shots):
            shot["media_ids"] = [f"image_{i}"]
        self.assertFalse(check_chapter("control", 0, 60, shots, [], "body"))

    def test_file_and_credit_changes_invalidate_review(self):
        f = self.root / "book.jpg"
        f.write_bytes(b"original")
        a = dict(id="book", file=f.name, title="File:Book.jpg", artist="Author", license="CC0",
                 source_page="https://commons.wikimedia.org/wiki/File:Book.jpg", sha256=fingerprint(f))
        a["review"] = dict(subject="Booklet", uses=["registration"], identity=identity(a))
        self.assertFalse(inspect_asset(a, self.root))
        for k in ("title", "artist", "source_page", "license"):
            self.assertTrue(inspect_asset(dict(a, **{k: "other"}), self.root))
        f.write_bytes(b"other")
        self.assertTrue(inspect_asset(a, self.root))

    def test_footage_frame_change(self):
        path = self.root / "sky.frames.json"
        path.write_text('{"directory":"sky.frames","count":1}')
        path.with_suffix("").mkdir()
        f = path.with_suffix("") / "00000.jpg"
        f.write_bytes(b"original")
        before = fingerprint(path)
        f.write_bytes(b"changed")
        self.assertNotEqual(before, fingerprint(path))

    def test_decimal_suffixes(self):
        self.assertEqual(_extract_all_numbers("$21.55T, $4.06T and 15,371"), {"21.55", "4.06", "15371"})

        self.assertEqual(_extract_all_numbers("5.6x"), {"5.6"})

    def test_cleared_music_plan_ignores_old_stem(self):
        (self.root / "audio_plan.json").write_text('{"duration":3,"bgm_tracks":[]}')
        voice = self.root / "voice_stem.wav"
        voice.touch()
        (self.root / "bgm_stem.wav").touch()
        args = ["timeline_to_cues.py", "--project", str(self.root), "--voice", str(voice), "--skip-stems"]
        with patch.object(sys, "argv", args), patch("timeline_to_cues.sync_real_sfx_config"):
            build_audio_sheet()
        sheet = json.loads((self.root / "real_sfx_cues.json").read_text())
        self.assertEqual([s["file"] for s in sheet["base_audio"]], [voice.as_posix()])

    def test_music_trim_is_optional_and_preserves_headroom(self):
        clip = np.full((1000, 2), .005, dtype=np.float32)
        self.assertEqual(music_gain(clip, {"gain": .3}), .3)
        setting = {"reference_rms_db": -18, "gain": .3}
        self.assertGreater(music_gain(clip, setting), 1)
        clip[0] = .8
        self.assertLessEqual(music_gain(clip, setting)*.8, .65001)
        with self.assertRaises(ValueError):
            music_gain(clip*0, setting)

    def test_verify_handles_real_integer_and_old_list(self):
        path = self.root / "resolved.json"
        path.write_text('{"cues":[{}]}')
        for bad in (0, 1, [{"off_ms": 100}]):
            data = dict(rows=[dict(present=True)], bad=bad, peak_db=-4)
            proc = subprocess.CompletedProcess([], int(bool(bad)), stdout=json.dumps(data))
            with patch("timeline_to_cues.subprocess.run", return_value=proc):
                run_verify(str(path), str(path), strict=False)
                if bad:
                    with self.assertRaises(SystemExit):
                        run_verify(str(path), str(path), strict=True)
        self.assertTrue((self.root / "audio_verify.json").exists())

    def test_chrome_catches_wrong_value_hidden_asset_and_placeholder(self):
        def cmd(*args):
            return subprocess.run(args, capture_output=True, text=True, encoding="utf8", errors="replace")
        project = self.root / "example"
        init = cmd(sys.executable, "scripts/init_project.py", "--project", str(project), "--title", "QA", "--duration", "6")
        self.assertEqual(init.returncode, 0, init.stderr)
        master = project/"timeline_master.json"
        data = json.loads(master.read_text())
        data["shots"][0].update(media_ids=["unseen"], proof=[dict(at=2.1, value="$999")])
        master.write_text(json.dumps(data))
        check = cmd("node", "scripts/qa_project.mjs", str(project/"index.html"), "--from-timeline", str(master))
        self.assertNotEqual(check.returncode, 0)
        report = json.loads((project/"qa/qa_report.json").read_text(encoding="utf8"))
        self.assertTrue(report["errors"])
        for issue in ("PLACEHOLDER", "UNSEEN_MEDIA", "PROOF"):
            self.assertIn(issue, str(report["findings"]))


if __name__ == "__main__":
    unittest.main()
