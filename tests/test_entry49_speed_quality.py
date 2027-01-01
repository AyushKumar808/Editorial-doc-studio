import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))
SCRIPTS = SKILL_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import autotune_sfx  # noqa: E402
import pipeline  # noqa: E402
import publish  # noqa: E402
from studio.common import write  # noqa: E402


class TestEntry49SpeedQuality(unittest.TestCase):
    def test_sfx_profiles_schema_and_risk_flags(self):
        prof = autotune_sfx._load_profiles()
        self.assertEqual(len(prof), 24)
        for iid in ("impact_1", "impact_2", "impact_3"):
            self.assertTrue(prof[iid]["low_end_risk"])
            self.assertEqual(prof[iid]["swap_on_bass_clash"], "stamp_thud")
        self.assertTrue(prof["amb_wind_low"]["hiss_risk"])
        self.assertEqual(prof["amb_wind_low"]["recommended_lowpass_hz"], 1800)
        self.assertFalse(prof["stamp_thud"]["low_end_risk"])
        self.assertFalse(prof["wood_knocks"]["low_end_risk"])

    def test_autotune_swaps_varied_low_sub_and_syncs_timeline(self):
        prof = autotune_sfx._load_profiles()
        plan = {
            "duration": 20.0,
            "sfx_hits": [
                {"t": 0.2, "sfx": "impact_2", "gain_db": 2.5, "highpass": 20, "max_dur": 1.4, "role": "hit", "anchor": "arrive"},
                {"t": 8.2, "sfx": "impact_2", "gain_db": 4.0, "highpass": 20, "max_dur": 1.4, "role": "hit", "anchor": "peak"},
                {"t": 12.2, "sfx": "paper_1", "gain_db": -10.0, "max_dur": 0.8, "role": "foley", "anchor": "start"},
                {"t": 16.2, "sfx": "impact_1", "gain_db": 2.5, "highpass": 20, "max_dur": 1.0, "role": "hit", "anchor": "arrive"},
            ],
            "ambient_beds": [{"t": 0.0, "sfx": "amb_wind_low", "loop_to": 20.0, "gain_db": -16.0}],
        }
        analysis = {
            "verify": {"rows": [], "bad": 0},
            "critique": {"axes": {"low_end": 7.0, "audibility": 7.0}, "problems": []},
            "lowend_collisions": [
                {"t": 0.2, "label": "impact_2", "need_db": 29.3},
                {"t": 16.2, "label": "impact_1", "need_db": 26.3},
            ],
            "audibility_under": [
                {"t": 8.2, "label": "impact_2", "delta_db": -38.9},
                {"t": 12.2, "label": "paper_1", "delta_db": -35.0},
            ],
        }
        out, changes, meta = autotune_sfx.compute_tweaks(plan, analysis, prof)
        self.assertEqual(out["sfx_hits"][0]["sfx"], "stamp_thud")
        self.assertEqual(out["sfx_hits"][0]["highpass"], 260)
        # Variety protection: second bass-clash swap picks wood_knocks instead of repeating stamp_thud!
        self.assertEqual(out["sfx_hits"][3]["sfx"], "wood_knocks")
        self.assertEqual(out["sfx_hits"][3]["highpass"], 260)
        # Slow-lead impact_2 at gain=4.0 & max_dur=1.4 extends max_dur AND swaps to crisp arrive hit!
        self.assertGreater(out["sfx_hits"][1]["max_dur"], 2.17)
        self.assertIn(out["sfx_hits"][1]["sfx"], ("stamp_thud", "wood_knocks"))
        self.assertEqual(out["sfx_hits"][1]["anchor"], "arrive")
        # Quiet non-slow cue gets lifted precisely
        self.assertGreater(out["sfx_hits"][2]["gain_db"], -10.0)
        # Hiss profile lowpass applied
        self.assertEqual(out["ambient_beds"][0]["lowpass"], 1800)
        self.assertTrue(any("max_dur" in c for c in changes))

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            tf = proj / "work" / "ch00" / "timeline_ch00.json"
            tf.parent.mkdir(parents=True)
            write(tf, {
                "chapter": "ch00", "shots": [{
                    "t": 0.0, "end": 20.0, "sfx": [
                        {"t": 0.2, "id": "impact_2", "gain_db": 2.5},
                        {"t": 8.2, "id": "impact_2", "gain_db": 4.0},
                        {"t": 12.2, "id": "paper_1", "gain_db": -10.0},
                        {"t": 16.2, "id": "impact_1", "gain_db": 2.5},
                    ],
                }],
            })
            updated = autotune_sfx.sync_back_to_timelines(proj, meta["timeline_patches"])
            self.assertGreater(updated, 0)
            tl_after = json.loads(tf.read_text(encoding="utf-8"))
            self.assertEqual(tl_after["shots"][0]["sfx"][0]["id"], "stamp_thud")
            self.assertEqual(tl_after["shots"][0]["sfx"][3]["id"], "wood_knocks")

    def test_autotune_sync_peak_zero_t_drift_and_extends_max_dur(self):
        prof = autotune_sfx._load_profiles()
        plan = {
            "duration": 10.0,
            "sfx_hits": [
                {"t": 5.0, "sfx": "impact_2", "gain_db": 0.0, "max_dur": 1.4, "role": "hit", "anchor": "arrive"},
            ],
            "ambient_beds": [],
        }
        analysis = {
            "verify": {"rows": [{"t": 5.0, "label": "impact_2", "judged": True, "ok": False, "off_ms": -240}], "bad": 1},
            "critique": {"axes": {"sync": 8.2}, "problems": []},
            "lowend_collisions": [],
            "audibility_under": [],
        }
        out, _, _ = autotune_sfx.compute_tweaks(plan, analysis, prof)
        h = out["sfx_hits"][0]
        self.assertEqual(h["t"], 5.0)
        self.assertEqual(h["anchor"], "peak")
        self.assertAlmostEqual(h["max_dur"], 2.77, places=2)

    def test_pipeline_reuse_sources_cache_invalidation_and_publish_lock(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "work" / "ch00").mkdir(parents=True)
            (proj / "assets").mkdir(parents=True)
            mf = proj / "work" / "ch00" / "manifest_ch00.json"
            asset = proj / "assets" / "hero.jpg"
            write(mf, {"assets": [{"id": "hero", "file": "hero.jpg"}]})
            asset.write_bytes(b"img-v1")

            b1 = pipeline.Build(proj, workers=1, mode="run", reuse_sources=True)
            calls = []

            def fake_live(p, out, report, m):
                calls.append(1)
                m["pages"] = 2
                m["photos"] = 1

            with mock.patch("studio.sources.live", side_effect=fake_live):
                m1 = {}
                b1.sources(m1)
                self.assertEqual(len(calls), 1)
                self.assertFalse(b1.used_cached_sources)

                b2 = pipeline.Build(proj, workers=1, mode="run", reuse_sources=True)
                m2 = {}
                b2.sources(m2)
                self.assertEqual(len(calls), 1)  # cache hit!
                self.assertTrue(b2.used_cached_sources)
                self.assertTrue(m2["reused_sources_cache"])
                self.assertEqual(m2["pages"], 2)

                # Silent on-disk asset replacement invalidates cache immediately!
                asset.write_bytes(b"img-v2-longer")
                b3 = pipeline.Build(proj, workers=1, mode="run", reuse_sources=True)
                m3 = {}
                b3.sources(m3)
                self.assertEqual(len(calls), 2)
                self.assertFalse(b3.used_cached_sources)

            # publish.verify() strictly refuses DRAFT_REUSED_SOURCES!
            run_dir = proj / ".studio" / "abc123"
            run_dir.mkdir(parents=True)
            write(run_dir / "audit.json", {
                "version": 2,
                "status": "DRAFT_REUSED_SOURCES",
                "mode": "run",
                "run": "abc123",
            })
            with self.assertRaises(Exception) as ctx:
                publish.verify(proj, run_dir)
            self.assertIn("not reviewable", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
