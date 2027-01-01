import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"
for p in (str(SKILL_ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import autotune_sfx  # noqa: E402
import jev_gate  # noqa: E402
import pipeline  # noqa: E402
import publish  # noqa: E402
from studio import editorial  # noqa: E402
from studio.common import RULES, write  # noqa: E402


class TestEntry50Lockdown(unittest.TestCase):
    def test_require_shot_plan_audit_is_on_and_enforces_override_length(self):
        self.assertTrue(RULES.get("require_shot_plan_audit"))
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            b = pipeline.Build(proj, workers=1, mode="run")
            with self.assertRaises(RuntimeError) as ctx_miss:
                b._preflight_advisories()
            self.assertIn("shot_plan_audit.json", str(ctx_miss.exception))

            # DISPUTED without override_reason -> BLOCK
            write(proj / "shot_plan.json", {"shots": [{"id": "s01", "override_reason": "ok"}]})
            write(proj / "shot_plan_audit.json", {"auto_locked": [], "disputed": [{"id": "s01"}]})
            with self.assertRaises(RuntimeError) as ctx_short:
                b._preflight_advisories()
            self.assertIn("override_reason (>=15 chars)", str(ctx_short.exception))

            # DISPUTED with honest >=15-char reason -> PASS
            write(proj / "shot_plan.json", {"shots": [{"id": "s01", "override_reason": "Archival original newspaper scan needed for context."}]})
            b._preflight_advisories()

    def test_assets_gate_blocks_runner_up_and_missing_jev_when_keyed(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "assets").mkdir()
            (p / "work" / "ch00").mkdir(parents=True)
            write(p / "editorial.json", {
                "requirements": {"map": False, "chart": False, "proof": False},
                "not_applicable": {"map": "n/a", "chart": "n/a", "proof": "n/a"},
            })
            write(p / "storyboard_spine.json", {"genre": "documentary"})
            data = b"fake-img-bytes"
            sha = hashlib.sha256(data).hexdigest()
            (p / "assets" / "factory.jpg").write_bytes(data)
            (p / "work" / "ch00" / "manifest_ch00.json").write_text(json.dumps({
                "assets": [{
                    "id": "factory", "kind": "photo", "file": "factory.jpg",
                    "source_page": "https://pixabay.com/photos/steel-186980/", "sha256": sha,
                    "title": "steel factory floor", "artist": "Test User (via Pixabay)",
                    "license": "Pixabay Content License",
                }],
            }), encoding="utf-8")
            (p / "work" / "ch00" / "timeline_ch00.json").write_text(json.dumps({
                "chapter": "ch00", "mode": "body", "start": 0.0, "end": 6.0,
                "shots": [{"t": 0.0, "end": 6.0, "kind": "photo", "media_ids": ["factory"], "layout": "full"}],
            }), encoding="utf-8")
            rec_p = p / "assets" / "factory.receipt.json"
            base_rec = {
                "id": "factory", "kind": "photo", "method": "pixabay",
                "file": "factory.jpg", "source_page": "https://pixabay.com/photos/steel-186980/",
                "title": "steel factory floor", "artist": "Test User (via Pixabay)",
                "license": "Pixabay Content License", "sha256": sha,
            }

            with mock.patch.object(editorial, "verify_asset"):
                # 1. Losing Best-of-4 runner-up is ALWAYS blocked (even without checking key!)
                write(rec_p, {**base_rec, "jev": {"decision": "RUNNER_UP_UNSCREENED", "mode": "4up_runner_up"}})
                with self.assertRaises(Exception) as ctx_ru:
                    editorial.assets_gate(p, {})
                self.assertIn("RUNNER_UP_UNSCREENED", str(ctx_ru.exception))

                # 2. Missing Jev verdict is BLOCKED when TYPESAFE_API_KEY is configured
                write(rec_p, base_rec)
                with mock.patch.object(jev_gate, "get_config", return_value={"api_key": "fake-live-key"}):
                    with self.assertRaises(Exception) as ctx_nk:
                        editorial.assets_gate(p, {})
                    self.assertIn("TYPESAFE_API_KEY", str(ctx_nk.exception))

                # 3. Missing Jev verdict warns cleanly when offline / no API key
                with mock.patch.object(jev_gate, "get_config", return_value={"api_key": ""}):
                    m = {}
                    editorial.assets_gate(p, m)
                    self.assertIn("factory", m["media"])

    def test_allow_unscreened_media_stamps_draft_unscreened_and_publish_locks(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            with mock.patch.dict(os.environ, {"STUDIO_ALLOW_UNSCREENED_MEDIA": "1"}, clear=False):
                b = pipeline.Build(proj, workers=1, mode="run")
                self.assertTrue(b.used_unscreened_media)
            run_dir = proj / ".studio" / ("b" * 32)
            run_dir.mkdir(parents=True)
            write(run_dir / "audit.json", {
                "version": 2,
                "status": "DRAFT_UNSCREENED",
                "mode": "run",
                "run": "b" * 32,
            })
            with self.assertRaises(Exception) as ctx:
                publish.verify(proj, run_dir)
            self.assertIn("not reviewable", str(ctx.exception))

    def test_autotune_uses_direct_speech_masked_api_without_regex(self):
        prof = autotune_sfx._load_profiles()
        plan = {
            "duration": 10.0,
            "sfx_hits": [{"t": 3.0, "sfx": "whoosh_1", "gain_db": 0.0, "role": "whoosh", "anchor": "peak"}],
            "ambient_beds": [],
        }
        analysis = {
            "verify": {"rows": [], "bad": 0},
            "critique": {"axes": {"speech": 7.0}, "problems": []},  # NO prose string!
            "lowend_collisions": [],
            "audibility_under": [],
            "speech_masked": [{"t": 3.0, "label": "whoosh_1", "over_db": 2.4}],
        }
        out, changes, _ = autotune_sfx.compute_tweaks(plan, analysis, prof)
        self.assertLess(out["sfx_hits"][0]["gain_db"], 0.0)
        self.assertAlmostEqual(out["sfx_hits"][0]["gain_db"], -4.9, places=1)
        self.assertTrue(any("speech[0]" in c for c in changes))

    def test_preview_sound_delegates_to_autotune_sfx(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "input").mkdir()
            (proj / "input" / "voice.wav").write_bytes(b"v")
            silent = proj / ".studio" / ("c" * 32) / "silent.mp4"
            silent.parent.mkdir(parents=True)
            silent.write_bytes(b"mp4")

            class Args:
                project = proj
                silent = None

            calls = []
            def fake_cmd(*cmd_args, **kw):
                calls.append([str(x) for x in cmd_args])
                return '{"ok": true}'

            with mock.patch.object(pipeline, "command", side_effect=fake_cmd), mock.patch.object(pipeline, "voice", return_value=proj / "input" / "voice.wav"):
                pipeline.preview_sound(Args())
            self.assertTrue(any("build_timeline.py" in " ".join(c) for c in calls))
            self.assertTrue(any("autotune_sfx.py" in " ".join(c) for c in calls))


if __name__ == "__main__":
    unittest.main()
