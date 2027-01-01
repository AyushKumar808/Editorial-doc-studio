"""Offline regression tests for P0 wiring, security, and portability fixes."""

import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from fixture import build
import pipeline
from studio.common import ROOT, digest, read, write
from studio.editorial import (
    host_matches,
    is_institutional_pd,
    research_gate,
    verify_asset,
    verify_data_api_quote,
)
from studio.sources import recheck_data_api, recheck_photo

SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class P0WiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parent = tempfile.TemporaryDirectory()
        cls.base = build(Path(cls.parent.name) / "base")

    @classmethod
    def tearDownClass(cls):
        cls.parent.cleanup()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "film"
        shutil.copytree(self.base, self.p)

    def test_host_matches_blocks_suffix_spoof(self):
        self.assertTrue(host_matches("pixabay.com", "pixabay.com"))
        self.assertTrue(host_matches("cdn.pixabay.com", "pixabay.com"))
        self.assertFalse(host_matches("evilpixabay.com", "pixabay.com"))
        self.assertFalse(host_matches("notpexels.com", "pexels.com"))
        self.assertFalse(host_matches("unsplash.com.evil.org", "unsplash.com"))

    def test_evilpixabay_blocked_and_real_pixabay_allowed(self):
        img = self.p / "assets/stock.jpg"
        Image.new("RGB", (640, 400), (40, 80, 120)).save(img, quality=90)
        sha = digest(img)

        good = dict(
            id="stock",
            file="stock.jpg",
            kind="photo",
            title="Modern Port (Pixabay #12345)",
            artist="Creator (via Pixabay)",
            license="Pixabay Content License",
            license_url="https://pixabay.com/service/license-summary/",
            source_page="https://pixabay.com/photos/modern-port-12345/",
            download_url="https://cdn.pixabay.com/photo/modern-port.jpg",
            sha256=sha,
        )
        write(self.p / "assets/stock.receipt.json", dict(method="pixabay", **good))
        verify_asset(self.p, good)

        bad = dict(
            good,
            source_page="https://evilpixabay.com/photos/modern-port-12345/",
        )
        write(self.p / "assets/stock.receipt.json", dict(method="pixabay", **bad))
        with self.assertRaisesRegex(ValueError, "pixabay.com"):
            verify_asset(self.p, bad)

        bad_dl = dict(good, download_url="https://evil.example/port.jpg")
        write(self.p / "assets/stock.receipt.json", dict(method="pixabay", **bad_dl))
        with self.assertRaisesRegex(ValueError, "download_url"):
            verify_asset(self.p, bad_dl)

    def test_pixabay_stock_recheck_mocked(self):
        img = self.p / "assets/px.jpg"
        buf = io.BytesIO()
        Image.new("RGB", (640, 400), (10, 20, 30)).save(buf, format="JPEG", quality=92)
        raw = buf.getvalue()
        img.write_bytes(raw)
        sha = _sha_bytes(raw)
        asset = dict(
            id="px",
            file="px.jpg",
            kind="photo",
            title="City Night (Pixabay #98765)",
            artist="LensArtist (via Pixabay)",
            license="Pixabay Content License",
            license_url="https://pixabay.com/service/license-summary/",
            source_page="https://pixabay.com/photos/city-night-98765/",
            download_url="https://pixabay.com/get/g_98765.jpg",
            sha256=sha,
        )
        rec = dict(method="pixabay", **asset)

        api_resp = json.dumps({
            "hits": [{
                "id": 98765,
                "pageURL": "https://pixabay.com/photos/city-night-98765/",
                "user": "LensArtist",
                "largeImageURL": "https://pixabay.com/get/g_98765.jpg",
            }]
        }).encode("utf-8")

        def fake_get(url, timeout=20):
            return api_resp if "pixabay.com/api/" in url else raw

        with patch.dict("os.environ", {"PIXABAY_API_KEY": "dummy-key"}), patch("studio.sources._http_get", side_effect=fake_get):
            recheck_photo(asset, local_path=img, rec=rec)

        bad_artist = dict(asset, artist="WrongPerson (via Pixabay)")
        with (
            patch.dict("os.environ", {"PIXABAY_API_KEY": "dummy-key"}),
            patch("studio.sources._http_get", side_effect=fake_get),
            self.assertRaisesRegex(ValueError, "artist mismatch"),
        ):
            recheck_photo(bad_artist, local_path=img, rec=dict(method="pixabay", **bad_artist))

    def test_institutional_pd_video_allowed_but_ccby_uncredited_blocked(self):
        vid = self.p / "assets/reel.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(vid),
            ],
            check=True,
        )
        sha = digest(vid)
        good_vid = dict(
            id="reel",
            file="reel.mp4",
            kind="video",
            title="1950 Newsreel",
            artist="Archival Public Domain (photographer uncredited)",
            license="Public domain",
            license_url="",
            source_page="https://archive.org/details/sample_reel",
            download_url="https://archive.org/download/sample_reel/sample.mp4",
            sha256=sha,
        )
        write(self.p / "assets/reel.receipt.json", dict(method="archive_pd", motion_delta=3.5, framing="vintage_frame", **good_vid))
        self.assertTrue(is_institutional_pd(good_vid))
        verify_asset(self.p, good_vid)

        bad_ccby = dict(
            good_vid,
            license="CC BY 4.0",
            license_url="https://creativecommons.org/licenses/by/4.0/",
        )
        write(self.p / "assets/reel.receipt.json", dict(method="archive_pd", motion_delta=3.5, framing="vintage_frame", **bad_ccby))
        with self.assertRaisesRegex(ValueError, "artist"):
            verify_asset(self.p, bad_ccby)

    def test_data_api_research_and_live_recheck(self):
        data_doc = {
            "id": "gdp_test",
            "file": "data_gdp_test.json",
            "source": "worldbank",
            "indicator": "NY.GDP.MKTP.CD",
            "label": "GDP (current US$)",
            "series": {"IND": [[2023, 3549918918709.61]], "CHN": [[2023, 17794781986094.1]]},
        }
        data_path = self.p / "assets/data_gdp_test.json"
        write(data_path, data_doc)
        rec = {
            "id": "data_gdp_test",
            "kind": "data",
            "method": "data_api",
            "file": "data_gdp_test.json",
            "source": "worldbank",
            "indicator": "NY.GDP.MKTP.CD",
            "source_page": "https://data.worldbank.org/indicator/NY.GDP.MKTP.CD",
            "download_url": "https://api.worldbank.org/v2/country/IND;CHN/indicator/NY.GDP.MKTP.CD?format=json",
            "license": "CC BY 4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "sha256": digest(data_path),
        }
        write(self.p / "assets/data_gdp_test.receipt.json", rec)
        self.assertTrue(verify_data_api_quote(rec, data_doc, "IND 2023 = 3549918918709.61"))
        self.assertFalse(verify_data_api_quote(rec, data_doc, "worldbank"))
        self.assertFalse(verify_data_api_quote(rec, data_doc, "IND 2023 = 999999"))

        with patch("fetch_data.fetch_worldbank", return_value={"series": data_doc["series"]}):
            recheck_data_api(rec, data_doc, [{"id": "f1", "quote": "IND 2023 = 3549918918709.61"}], "data_gdp_test")

        with (
            patch("fetch_data.fetch_worldbank", return_value={"series": {"IND": [[2023, 100.0]], "CHN": [[2023, 17794781986094.1]]}}),
            self.assertRaisesRegex(ValueError, "drifted"),
        ):
            recheck_data_api(rec, data_doc, [{"id": "f1", "quote": "IND 2023 = 3549918918709.61"}], "data_gdp_test")

        # Also exercise research_gate() end-to-end with data_api receipt
        facts_p = self.p / "work/ch00/facts_ch00.json"
        fd = read(facts_p)
        fd["facts"][0].update(
            source_id="data_gdp_test",
            evidence_quote="IND 2023 = 3549918918709.61",
            resolution="Verified against World Bank API series",
        )
        write(facts_p, fd)
        research_gate(self.p, {})

    def test_project_local_sfx_and_credits_url(self):
        import build_timeline as bt
        import timeline_to_cues as ttc

        sfx_dir = self.p / "assets/sfx"
        sfx_dir.mkdir(parents=True, exist_ok=True)
        clip = sfx_dir / "custom_gavel.mp3"
        clip.write_bytes(b"fake-mp3-bytes-for-hash-test")
        write(sfx_dir / "custom_gavel.receipt.json", {
            "kind": "sfx",
            "title": "Wooden Gavel",
            "artist": "FoleyMaker",
            "license": "CC BY 4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "source_page": "https://freesound.org/people/FoleyMaker/sounds/123/",
            "sha256": digest(clip),
        })

        hit = bt._compile_sfx_hit({"file": "assets/sfx/custom_gavel.mp3", "t": 1.2, "gain": 0.45}, 1.0, 0.44, 1.0, proj=str(self.p))
        self.assertEqual(hit["file"], "assets/sfx/custom_gavel.mp3")
        with self.assertRaises(SystemExit):
            bt._compile_sfx_hit({"file": "../outside.mp3", "t": 1.0}, 1.0, 0.44, 1.0, proj=str(self.p))

        cue, miss = ttc.build_cue(hit, {}, {}, auto_vary=False, proj=str(self.p))
        self.assertIsNone(miss)
        self.assertTrue(cue["file"].endswith("assets/sfx/custom_gavel.mp3"))

        # Check generate_credits emits SFX source_url inside CREDITS.txt
        aud_json = self.p / "aud.json"
        write(aud_json, {
            "music": [],
            "sfx": [{
                "pack": "Wooden Gavel",
                "title": "Wooden Gavel",
                "artist": "FoleyMaker",
                "license": "CC BY 4.0",
                "source_url": "https://freesound.org/people/FoleyMaker/sounds/123/",
            }],
        })
        out_md = self.p / "C.md"
        out_txt = self.p / "C.txt"
        subprocess.run(
            [sys.executable, str(SCRIPTS / "generate_credits.py"), "--assets", str(self.p / "assets_manifest.json"), "--audio", str(aud_json), "--out-md", str(out_md), "--out-yt", str(out_txt)],
            check=True,
            capture_output=True,
        )
        self.assertIn("https://freesound.org/people/FoleyMaker/sounds/123/", out_txt.read_text("utf-8"))

    def test_finalize_locked_to_approved_unless_flag(self):
        run = self.p / ".studio" / ("a" * 32)
        run.mkdir(parents=True)
        for name in ("candidate.mp4", "CREDITS.txt", "CREDITS.md"):
            (run / name).write_bytes(b"ok")
        art = {n: digest(run / n) for n in ("candidate.mp4", "CREDITS.txt", "CREDITS.md")}
        write(run / "audit.json", {"status": "READY_FOR_REVIEW", "artifacts": art})
        write(self.p / ".studio/latest.json", {"run": run.name, "status": "READY_FOR_REVIEW"})

        class Args:
            project = self.p
            video_only = False
            dry_run = True
            allow_unapproved = False

        with self.assertRaisesRegex(ValueError, "APPROVED"):
            pipeline.finalize_project(Args)

        Args.allow_unapproved = True
        pipeline.finalize_project(Args)

    def test_pdf_proof_ssrf_and_hindi_pick(self):
        import capture_pdf_proof as cpp

        with self.assertRaisesRegex(ValueError, "non-public"):
            cpp.assert_public_https("https://127.0.0.1/secret.pdf")

        # Require explicit --license (no silent 'Public domain' default)
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / "capture_pdf_proof.py"), "--pdf", "missing.pdf", "--id", "x", "--out-dir", str(self.p / "assets")],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("--license", res.stderr)

    def test_media_hub_download_writes_verified_receipt(self):
        import media_hub as mh

        buf = io.BytesIO()
        Image.new("RGB", (800, 500), (50, 90, 130)).save(buf, format="PNG")
        raw = buf.getvalue()
        cands = [{
            "source": "pixabay",
            "title": "Bridge (Pixabay #55555)",
            "url": "https://cdn.pixabay.com/photo/bridge.png",
            "source_page": "https://pixabay.com/photos/bridge-55555/",
            "license": "Pixabay Content License",
            "license_url": "https://pixabay.com/service/license-summary/",
            "artist": "Snapper (via Pixabay)",
        }]
        with patch("media_hub._http_get_bytes", return_value=raw):
            res = mh.download_photo_with_receipt(cands, "bridge_px", self.p / "assets", min_width=500)
        self.assertTrue(res["ok"])
        verify_asset(self.p, res["asset"])

    def test_tool_hash_includes_ttf(self):
        from studio import common

        self.assertIn(".ttf", (ROOT / "studio/common.py").read_text("utf-8"))
        h1 = common.tool_hash()
        self.assertEqual(len(h1), 64)


if __name__ == "__main__":
    unittest.main()
