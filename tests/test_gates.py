"""Offline regression suite. No live URLs or real release keys."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from fixture import build
from studio.common import ROOT, GATES, RULES, command, digest, inputs, read, write
from studio.editorial import (
    assets_gate,
    storyboard_gate,
    research_gate,
    inputs_gate,
    coverage,
    verify_asset,
)
from studio.quality import levels, visual, spec
from studio.sources import compare_capture, recheck_photo
import publish
import pipeline


class Gates(unittest.TestCase):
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
        self.tl = self.p / "work/ch00/timeline_ch00.json"
        self.facts = self.p / "work/ch00/facts_ch00.json"

    def test_valid_inputs(self):
        for check in pipeline.STATIC.values():
            check(self.p, {})

    def test_duplicate_policy_key(self):
        x = self.p / "editorial.json"
        x.write_text('{"proof":false,"proof":true}')
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            read(x)

    def test_old_audio(self):
        f = self.p / "words.json"
        w = read(f)
        w.pop("audio_sha256")
        write(f, w)
        with self.assertRaisesRegex(ValueError, "audio hash"):
            inputs_gate(self.p, {})

    def test_captions_gap(self):
        (self.p / "captions.js").write_text(
            'export const CAPTIONS=[{"start":0,"end":1,"text":"hello"}];'
        )
        with self.assertRaisesRegex(ValueError, "speech covered"):
            inputs_gate(self.p, {})

    def test_corruption_reaudited(self):
        f = self.p / "words.json"
        w = read(f)
        w["segments"][0]["text"] = "ab " * 12
        write(f, w)
        with self.assertRaisesRegex(ValueError, "STT flag"):
            inputs_gate(self.p, {})

    def test_omitted_candidate(self):
        write(self.facts, dict(chapter="ch00", facts=[]))
        with self.assertRaisesRegex(ValueError, "missing candidate"):
            research_gate(self.p, {})

    def test_fact_shortcuts(self):
        for change, reason in [
            (dict(status="NEEDS_CHECK"), "NEEDS_CHECK"),
            (dict(evidence_quote="invented quotation"), "quote not in"),
            (dict(conflict_note="wrong"), "unresolved"),
            (dict(non_claim_reason="intro"), "numeric"),
            (dict(source_id=""), "missing source_id"),
        ]:
            d = read(self.base / "work/ch00/facts_ch00.json")
            d["facts"][0].update(change)
            write(self.facts, d)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                research_gate(self.p, {})

    def test_edited_asset(self):
        with (self.p / "assets/page.png").open("ab") as f:
            f.write(b"edited")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            assets_gate(self.p, {})

    def test_generated_photo(self):
        mf = self.p / "assets_manifest.json"
        d = read(mf)
        d["assets"][0].update(kind="photo", license="Original")
        write(mf, d)
        with self.assertRaisesRegex(ValueError, "acquisition receipt"):
            assets_gate(self.p, {})

    def test_unsafe_license(self):
        a = read(self.p / "assets_manifest.json")["assets"][0]
        for lic in ("unknown", "CC BY-NC 4.0", "CC BY-ND 4.0", "CC BY 4.0", "PD-NC"):
            a.update(license=lic)
            write(
                self.p / "assets/page.receipt.json",
                dict(**a, method="browser", final_url=a["source_page"], text="a page"),
            )
            with self.subTest(lic=lic), self.assertRaises(ValueError):
                verify_asset(self.p, a)

    def test_padding(self):
        d = read(self.tl)
        d["shots"][0]["media_ids"] = ["page", "page"]
        write(self.tl, d)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            assets_gate(self.p, {})

    def test_ai_limit(self):
        shot = dict(t=0, end=6, chapter="ch00", media_ids=["page", "fake"], kind="screenshot")
        media = {"page": dict(kind="screenshot"), "fake": dict(kind="ai")}
        with self.assertRaisesRegex(ValueError, "AI screen time"):
            coverage(self.p, [shot], media, {})

    def test_gap(self):
        d = read(self.tl)
        d["shots"][0]["end"] = 5.7
        write(self.tl, d)
        with self.assertRaisesRegex(ValueError, "cover chapter"):
            storyboard_gate(self.p, {})

    def test_placeholder(self):
        shutil.copyfile(ROOT / "templates/ch00_example.js", self.p / "chapters/ch00_intro.js")
        with self.assertRaisesRegex(ValueError, "starter scene"):
            storyboard_gate(self.p, {})

    def test_commons_bytes(self):
        a = dict(
            id="a",
            title="test",
            artist="someone",
            license="CC0",
            license_url="",
            source_page="https://commons.wikimedia.org/wiki/File:Test",
            download_url="https://upload.wikimedia.org/test",
            sha256="0" * 64,
        )
        with (
            patch(
                "studio.sources.fetch_candidates_for_item",
                return_value=[dict(**a, url=a["download_url"])],
            ),
            patch("studio.sources._http_get", return_value=b"changed"),
            self.assertRaisesRegex(ValueError, "bytes differ"),
        ):
            recheck_photo(a)

    def test_replaced_page(self):
        from PIL import Image

        altered = self.p / "edited.png"
        Image.new("RGB", (1200, 640), "black").save(altered)
        with self.assertRaisesRegex(ValueError, "differs"):
            compare_capture(self.p / "assets/page.png", altered)

    def test_hidden_asset(self):
        shot = dict(read(self.tl)["shots"][0], chapter="ch00")
        write(self.p / "timeline_master.json", dict(duration=6, shots=[shot]))
        evidence = [
            dict(time=t, visible={"page": 0}, events=["proof", "subtitle"], labels=[])
            for t in (0.35, 3, 5.65)
        ]
        write(
            self.p / "qa/qa_report.json",
            dict(
                readcheck_active=True,
                shots=1,
                sampled_frames=3,
                errors=[],
                hard_readcheck_issues=0,
                blank_error=False,
                warn_readcheck_issues=0,
                evidence=evidence,
            ),
        )
        with self.assertRaisesRegex(ValueError, "pixel evidence"):
            visual(self.p, self.p / "qa", {})

    def test_audio_caps(self):
        for loud, peak in [(-16, -2), (-14, -0.9), ("nan", -1)]:
            with self.assertRaises(ValueError):
                levels(f"LOUDNESS: I: {loud} LUFS\nLOUDNESS: Peak: {peak} dBFS")

    def test_video_spec(self):
        v = dict(
            codec_type="video",
            codec_name="h264",
            width=1920,
            height=1080,
            avg_frame_rate="24/1",
            duration="6",
            start_time=0,
        )
        a = dict(
            codec_type="audio",
            codec_name="aac",
            channels=2,
            sample_rate="48000",
            duration=6,
            start_time=0,
        )
        data = dict(streams=[v, a], format=dict(duration=6))
        spec(data, 6)
        a["duration"] = 5.7
        with self.assertRaisesRegex(ValueError, "drift"):
            spec(data, 6)

    def test_direct_render_refused(self):
        result = subprocess.run(
            [
                "node",
                ROOT / "scripts/render_parallel.mjs",
                self.p / "index.html",
                "--out",
                self.p / "final.mp4",
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Production render requires", result.stderr)

    def test_failure_stops_render(self):
        self.facts.unlink()
        with patch.object(pipeline.Build, "render") as render:
            b = pipeline.Build(self.p, 1, "run")
            self.assertEqual(b.run(), 1)
            self.assertEqual(read(b.out / "audit.json")["status"], "BLOCKED")
            render.assert_not_called()
            self.assertFalse((b.out / "candidate.mp4").exists())

    def test_protected_publication(self):
        # Exercise the release protocol with ephemeral test-only keys and inert byte strings.
        base = self.p.parent
        run = self.p / ".studio" / ("1" * 32)
        run.mkdir(parents=True)
        write(run / "inputs.json", inputs(self.p))
        for name in [
            "candidate.mp4",
            "CREDITS.md",
            "CREDITS.txt",
            "qa/qa_report.json",
            "verify.jpg",
            "audio_critique.md",
            "used.json",
            "audio.json",
            "candidate_resolved_cues.json",
        ]:
            f = run / name
            f.parent.mkdir(exist_ok=True)
            f.write_bytes(b"test only")
        artifacts = {f.relative_to(run).as_posix(): digest(f) for f in run.rglob("*") if f.is_file()}
        gates = {k: dict(passed=True, metrics={}) for k in GATES}
        gates["compile"]["metrics"]["compiled"] = {}
        gates["sound"]["metrics"]["critique"] = "PASS"
        gates["credits"]["metrics"]["warnings"] = 0
        audit = dict(
            version=2,
            status="READY_FOR_REVIEW",
            policy=RULES,
            tool_hash=publish.tool_hash(),
            mode="run",
            run=run.name,
            gates=gates,
            artifacts=artifacts,
        )
        write(run / "audit.json", audit)
        review = publish.decision_template(run / "audit.json")
        review.update(
            decision="APPROVE",
            reviewer="test",
            notes="test only",
            reviewed={k: True for k in publish.CHECKS},
        )
        write(run / "review.json", review)
        command(
            "openssl",
            "genpkey",
            "-algorithm",
            "RSA",
            "-pkeyopt",
            "rsa_keygen_bits:2048",
            "-out",
            base / "test.key",
        )
        command("openssl", "pkey", "-in", base / "test.key", "-pubout", "-out", base / "test.pem")
        with patch.object(publish, "PUBLIC_KEY", base / "test.pem"):
            with self.assertRaisesRegex(ValueError, "review.sig"):
                publish.release(self.p, run, base / "unsigned")
            command(
                "openssl",
                "dgst",
                "-sha256",
                "-sign",
                base / "test.key",
                "-out",
                run / "review.sig",
                run / "review.json",
            )
            publish.release(self.p, run, base / "ok")
            self.assertEqual((base / "ok/final.mp4").read_bytes(), b"test only")
            (run / "candidate.mp4").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Altered artifact"):
                publish.release(self.p, run, base / "tamper")
            self.assertFalse((base / "tamper").exists())
            (run / "candidate.mp4").write_bytes(b"test only")
            (self.p / "captions.js").write_text("changed")
            with self.assertRaisesRegex(ValueError, "Inputs changed"):
                publish.release(self.p, run, base / "stale")
            review["notes"] = "modified after signing"
            write(run / "review.json", review)
            with self.assertRaisesRegex(ValueError, "openssl"):
                publish.release(self.p, run, base / "wrong")


if __name__ == "__main__":
    unittest.main()
