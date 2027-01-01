import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"
for p in (str(SKILL_ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import fetch_licensed_video  # noqa: E402
import jev_gate  # noqa: E402
from studio import editorial  # noqa: E402


class TestJevAndEditorialGuardrails(unittest.TestCase):
    def test_country_metadata_conflict_blocks_vietnam_for_china(self):
        c = jev_gate.check_metadata_conflict(
            "vid_china_port",
            "",
            "seaport, port, harbor, container-terminal, Vietnam, Da-Nang, Tien-Sa-Port (Pixabay #174458)",
            "Vietnam, Da-Nang",
        )
        self.assertIsNotNone(c)
        self.assertEqual(c["code"], "COUNTRY_MISMATCH")
        self.assertIn("china", c["requested_countries"])
        self.assertIn("vietnam", c["source_countries"])

        # Safe on comparisons (mentions both India & China -> China skyline passes!)
        ok = jev_gate.check_metadata_conflict(
            "India vs China economic comparison",
            "",
            "Shanghai Pudong skyline at dusk, China",
            "china, shanghai, skyline",
        )
        self.assertIsNone(ok)

    def test_screen_photo_runs_deterministic_guard_before_api(self):
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            img_p = Path(tf.name)
            img_p.write_bytes(b"not-needed-because-guard-runs-first")
        try:
            with patch.object(jev_gate, "_call_systemone") as mock_call:
                res = jev_gate.screen_photo(
                    img_p,
                    query="China container port",
                    narration="China became the world's largest exporter",
                    source_title="Vietnam Da-Nang Tien-Sa-Port aerial",
                    source_tags="vietnam, da-nang, harbor",
                )
                mock_call.assert_not_called()
            self.assertEqual(res["decision"], "AUTO_REJECT")
            self.assertEqual(res["mode"], "deterministic_metadata_guard")
            self.assertEqual(res["choice"], "wrong_country_or_entity")
        finally:
            img_p.unlink(missing_ok=True)

    def test_pixabay_video_tier_prefers_1080p_over_heavy_4k(self):
        vids_4k = {
            "large": {"url": "https://cdn.pixabay.com/4k.mp4", "width": 3840, "height": 2160, "size": 78 * 1024 * 1024},
            "medium": {"url": "https://cdn.pixabay.com/med.mp4", "width": 1280, "height": 720, "size": 9 * 1024 * 1024},
            "small": {"url": "https://cdn.pixabay.com/sm.mp4", "width": 960, "height": 540, "size": 4 * 1024 * 1024},
        }
        picked = fetch_licensed_video.select_pixabay_video_tier(vids_4k, min_width=640, prefer_4k=False)
        self.assertEqual(picked["url"], "https://cdn.pixabay.com/med.mp4")

        picked_4k = fetch_licensed_video.select_pixabay_video_tier(vids_4k, min_width=640, prefer_4k=True)
        self.assertEqual(picked_4k["url"], "https://cdn.pixabay.com/4k.mp4")

        vids_1080 = {
            "large": {"url": "https://cdn.pixabay.com/1080.mp4", "width": 1920, "height": 1080, "size": 19 * 1024 * 1024},
            "medium": {"url": "https://cdn.pixabay.com/med.mp4", "width": 1280, "height": 720, "size": 7 * 1024 * 1024},
        }
        picked_1080 = fetch_licensed_video.select_pixabay_video_tier(vids_1080, min_width=640, prefer_4k=False)
        self.assertEqual(picked_1080["url"], "https://cdn.pixabay.com/1080.mp4")

    def test_assets_gate_blocks_bypassed_no_jev_and_country_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "assets").mkdir()
            (p / "work" / "ch00").mkdir(parents=True)
            data = b"fake-mp4-bytes"
            sha = hashlib.sha256(data).hexdigest()
            (p / "assets" / "vid_china_port.mp4").write_bytes(data)
            (p / "assets" / "vid_china_port.receipt.json").write_text(json.dumps({
                "id": "vid_china_port",
                "kind": "video",
                "method": "pixabay_video",
                "file": "vid_china_port.mp4",
                "source_page": "https://pixabay.com/videos/id-174458/",
                "title": "container port aerial, Vietnam, Da-Nang",
                "artist": "Test User (via Pixabay)",
                "license": "Pixabay Content License",
                "sha256": sha,
                "jev": {"decision": "BYPASSED_NO_JEV", "mode": "bypassed"},
            }), encoding="utf-8")
            (p / "work" / "ch00" / "manifest_ch00.json").write_text(json.dumps({
                "assets": [{
                    "id": "vid_china_port", "kind": "video", "file": "vid_china_port.mp4",
                    "source_page": "https://pixabay.com/videos/id-174458/", "sha256": sha,
                    "title": "container port aerial, Vietnam, Da-Nang",
                    "artist": "Test User (via Pixabay)", "license": "Pixabay Content License",
                }],
            }), encoding="utf-8")
            (p / "work" / "ch00" / "timeline_ch00.json").write_text(json.dumps({
                "chapter": "ch00", "mode": "body", "start": 0.0, "end": 6.0,
                "shots": [{"t": 0.0, "end": 6.0, "kind": "video", "media_ids": ["vid_china_port"], "layout": "full"}],
            }), encoding="utf-8")
            with patch.object(editorial, "verify_asset"):
                with self.assertRaises(Exception) as ctx:
                    editorial.assets_gate(p, {})
                self.assertIn("BYPASSED_NO_JEV", str(ctx.exception))

                # Even without jev=BYPASSED_NO_JEV, deterministic id-vs-title check blocks Vietnam port!
                rec_p = p / "assets" / "vid_china_port.receipt.json"
                r = json.loads(rec_p.read_text(encoding="utf-8"))
                r["jev"] = {"decision": "AUTO_PASS", "mode": "jev_live"}
                rec_p.write_text(json.dumps(r), encoding="utf-8")
                with self.assertRaises(Exception) as ctx2:
                    editorial.assets_gate(p, {})
                self.assertIn("vietnam", str(ctx2.exception).lower())

    def test_genre_aware_proof_cap_blocks_wiki_spam_in_documentary_allows_investigation(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "editorial.json").write_text(json.dumps({"requirements": {"proof": True}}), encoding="utf-8")
            (p / "storyboard_spine.json").write_text(json.dumps({"genre": "documentary"}), encoding="utf-8")
            (p / "work" / "ch00").mkdir(parents=True)
            shots = [
                {"t": 0.0, "end": 6.0, "chapter": "ch00", "kind": "screenshot", "media_ids": ["s1"]},
                {"t": 6.0, "end": 12.0, "chapter": "ch00", "kind": "screenshot", "media_ids": ["s2"]},
                {"t": 12.0, "end": 24.0, "chapter": "ch00", "kind": "photo", "media_ids": ["p1"]},
                {"t": 24.0, "end": 36.0, "chapter": "ch00", "kind": "photo", "media_ids": ["p2"]},
                {"t": 36.0, "end": 40.0, "chapter": "ch00", "kind": "photo", "media_ids": ["p3"]},
            ]
            # 12/40 = 30% screenshot proof (2 distinct proof pages) -> exceeds 25% documentary cap!
            (p / "work" / "ch00" / "timeline_ch00.json").write_text(json.dumps({
                "chapter": "ch00", "mode": "body", "start": 0.0, "end": 40.0, "shots": shots,
            }), encoding="utf-8")
            media = {
                "s1": {"kind": "screenshot"}, "s2": {"kind": "screenshot"},
                "p1": {"kind": "photo"}, "p2": {"kind": "photo"}, "p3": {"kind": "photo"},
            }
            with self.assertRaises(Exception) as ctx:
                editorial.coverage(p, shots, media, {})
            self.assertIn("Proof screenshot spam", str(ctx.exception))

            # Switch genre to 'investigation' (40% cap) -> 30% passes cleanly!
            (p / "storyboard_spine.json").write_text(json.dumps({"genre": "investigation"}), encoding="utf-8")
            m = {}
            editorial.coverage(p, shots, media, m)
            self.assertAlmostEqual(m["proof_fraction"], 0.30, places=2)


if __name__ == "__main__":
    unittest.main()
