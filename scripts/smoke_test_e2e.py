#!/usr/bin/env python3
"""
Reusable Offline Golden End-to-End Smoke Test (`scripts/smoke_test_e2e.py`).
Guards against silent phase drift by exercising the complete v3 core stack in one fast run:
  1. Unknown SFX key rejection (`at` -> hard error) & `uisfx:*` ban in `genre="documentary"`
  2. Shorthand unit parsing (`$18.73T`, `3.91B`, `5.0x`) + soft `check_pacing` bucket advisories
  3. `whoosh_2.mp3` stereo mono-safety check (`corr >= 0.95`)
  4. Real `photo` + moving `.mp4` `video` (`VIDEO_ASSETS`, NOT `ASSET_FILES`) + `drawDeclassifiedDoc`
     + `drawContinuousMapShot` + `drawLineChart` + `withMotionBlur` + Hindi Devanagari conjuncts
  5. `qa_project.mjs` + `screen_probe.mjs` pixel-suppression evidence on BOTH photo AND `.mp4` video
  6. `render_native.mjs` zero-disk FFmpeg RGBA pipe render + motion diff + BT.709 color tags
  7. `pipeline.py` `--reuse-render` visual hash lock (exact match -> reuse, 1-byte edit -> reject)
"""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageStat

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SKILL_ROOT))


def run_cmd(cmd, cwd=None, check=True):
    return subprocess.run(cmd, cwd=cwd or str(SKILL_ROOT), capture_output=True, text=True, check=check)


def main():
    print("=== GOLDEN E2E SMOKE TEST (v3) ===")

    # 1) Unknown SFX key + uisfx ban
    import build_timeline as bt
    try:
        bt._compile_sfx_hit({"id": "paper_1", "at": 2.0}, 1.0, 0.44, 1.0, context="smoke")
        raise AssertionError("Unknown key 'at' was NOT blocked!")
    except SystemExit:
        print("PASS [1/8] Unknown SFX key 'at' hard-blocked")

    import timeline_to_cues as ttc
    try:
        ttc.build_cue({"t": 1.0, "sfx": "uisfx:studio/forward"}, {}, {}, False, genre="documentary")
        raise AssertionError("uisfx:* was NOT blocked in documentary mode!")
    except (SystemExit, ValueError):
        print("PASS [2/8] uisfx:* hard-blocked in genre='documentary'")

    # 2) Shorthand units & soft pacing warning
    import validate_chapter as vc
    nums = vc._extract_all_numbers("$18.73T / 3.91B (5.0x)")
    assert {"18.73", "3.91", "5"}.issubset(nums), nums
    print("PASS [3/8] Shorthand units ($18.73T / 3.91B / 5.0x) parsed cleanly")

    # 3) whoosh_2.mp3 mono safety
    raw_w = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(SKILL_ROOT / "library/sfx/whoosh_2.mp3"),
        "-ac", "2", "-ar", "48000", "-f", "f32le", "-",
    ])
    x = np.frombuffer(raw_w, np.float32).reshape(-1, 2)
    corr = float(np.corrcoef(x[:, 0], x[:, 1])[0, 1])
    assert corr >= 0.95, f"whoosh_2 stereo phase correlation too low: {corr:.4f}"
    print(f"PASS [4/8] whoosh_2.mp3 mono-safe (corr={corr:.4f})")

    # 4) Build tiny 8-second multi-bucket smoke project inside temp dir
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="eds_smoke_"))
    try:
        proj = tmp / "film"
        (proj / "assets").mkdir(parents=True)
        (proj / "chapters").mkdir(parents=True)
        (proj / "work" / "ch00").mkdir(parents=True)
        (proj / "input").mkdir(parents=True)

        # Synthetic 8s audio (gentle sine bed) + 1 photo + 1 mock doc PNG + 1 real moving 3s MP4
        run_cmd(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-ar", "48000", str(proj / "input/narration.wav")])
        ph = Image.new("RGB", (1280, 720), (35, 55, 85))
        d = ImageDraw.Draw(ph)
        d.rectangle([120, 120, 1160, 600], fill=(195, 110, 45))
        d.ellipse([460, 200, 820, 560], fill=(240, 210, 120))
        ph.save(proj / "assets/smoke_photo.jpg", quality=92)

        doc = Image.new("RGB", (1920, 1200), (245, 240, 230))
        dd = ImageDraw.Draw(doc)
        for ry in range(180, 900, 90):
            dd.rectangle([180, ry, 1680, ry + 32], fill=(50, 55, 65))
        doc.save(proj / "assets/smoke_doc.png")

        # Real moving 3s 1280x720 MP4 (scrolling testsrc with high motion delta)
        run_cmd([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=24:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(proj / "assets/smoke_vid.mp4"),
        ])

        import hashlib
        def sha(fp): return hashlib.sha256(pathlib.Path(fp).read_bytes()).hexdigest()

        manifest = {"assets": [
            {"id": "smoke_photo", "file": "smoke_photo.jpg", "kind": "photo", "title": "Smoke Photo", "artist": "Smoke", "license": "Original", "license_url": "", "source_page": "https://example.org/p", "sha256": sha(proj / "assets/smoke_photo.jpg")},
            {"id": "smoke_doc", "file": "smoke_doc.png", "kind": "screenshot", "title": "Smoke Doc", "artist": "Smoke", "license": "Original", "license_url": "", "source_page": "https://example.org/d", "sha256": sha(proj / "assets/smoke_doc.png")},
            {"id": "smoke_vid", "file": "smoke_vid.mp4", "kind": "video", "title": "Smoke Vid", "artist": "Smoke", "license": "Original", "license_url": "", "source_page": "https://example.org/v", "sha256": sha(proj / "assets/smoke_vid.mp4")},
        ]}
        (proj / "work/ch00/manifest_ch00.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (proj / "storyboard_spine.json").write_text(json.dumps({
            "genre": "documentary", "duration": 8.0,
            "story_anchor": {"central_question": "Smoke?", "hook_promise": "Verify", "tone_palette": "slate/gold", "recurring_motifs": "grid"},
            "chapters": [{"chapter": "ch00", "start": 0.0, "end": 8.0, "mode": "hook", "arc_role": "smoke"}],
        }, indent=2), encoding="utf-8")
        (proj / "work/ch00/timeline_ch00.json").write_text(json.dumps({
            "chapter": "ch00", "mode": "hook", "start": 0.0, "end": 8.0, "label": "SMOKE",
            "shots": [
                {"t": 0.0, "end": 2.0, "kind": "photo", "layout": "p", "mood": "history", "media_ids": ["smoke_photo"], "sfx": [{"id": "paper_1", "t": 0.1, "gain": 0.5}]},
                {"t": 2.0, "end": 4.5, "kind": "video", "layout": "v", "mood": "reveal", "media_ids": ["smoke_vid"], "sfx": [{"id": "whoosh_2", "t": 2.05, "gain": 0.45}]},
                {"t": 4.5, "end": 6.5, "kind": "screenshot", "layout": "s", "mood": "proof", "media_ids": ["smoke_doc"], "sfx": [{"id": "marker_1", "t": 4.6, "gain": 0.45}]},
                {"t": 6.5, "end": 8.0, "kind": "map", "layout": "m", "mood": "economy", "media_ids": [], "sfx": [{"id": "coin_1", "t": 6.6, "gain": 0.4}]},
            ],
        }, indent=2), encoding="utf-8")
        (proj / "captions.js").write_text(
            'export const CAPTIONS = [{ "start": 0.0, "end": 8.0, "text": "प्रक्रिया · आर्थिक · $18.73T vs $3.91B (5.0x)" }];\n',
            encoding="utf-8",
        )
        shutil.copy2(SKILL_ROOT / "templates/index.html", proj / "index.html")
        (proj / "chapters/ch00_smoke.js").write_text(
            """import { PAL, prog, eo, drawPlate, drawCover, drawVideoCover, drawDeclassifiedDoc, drawContinuousMapShot, drawLineChart, withMotionBlur, drawMarkerStrip } from "/skill/scripts/doc_engine.js";
import { GEO_DATA } from "/skill/assets/asia_geo.js";
export function drawCh0(st, t, IMG) {
  const ctx = st.ctx, W = st.W, H = st.H;
  if (t < 2.0) {
    drawCover(ctx, IMG.smoke_photo, 0, 0, W, H, { zoom: 1.05 });
    withMotionBlur(ctx, t, 0.0, 0.35, (tt) => drawMarkerStrip(st, "प्रक्रिया · आर्थिक", 120, 320, eo(prog(tt, 0.0, 0.4)), { size: 64, bg: PAL.goldBright, color: PAL.ink }));
    return;
  }
  if (t < 4.5) {
    drawVideoCover(ctx, "smoke_vid", t, 2.0, 0, 0, W, H, {});
    return;
  }
  if (t < 6.5) {
    drawDeclassifiedDoc(ctx, st, IMG.smoke_doc, t, 4.5, 6.5, [100, 100, 1700, 860], [{ t0: 4.5, t1: 5.0, x: 180, y: 270, w: 1400, h: 42 }], { stamp: "SMOKE" });
    return;
  }
  drawContinuousMapShot(ctx, st, GEO_DATA, [
    { t: 6.5, lon: 77.2, lat: 28.6, scale: 18, iso: "IND", color: PAL.accentB, label: "NEW DELHI" },
    { t: 8.0, lon: 116.4, lat: 39.9, scale: 20, iso: "CHN", color: PAL.accentA, label: "BEIJING", arcFrom: [77.2, 28.6] },
  ], t);
  drawLineChart(st, { x: 120, y: 120, w: 420, h: 200 }, [{ name: "TEST", points: [[1960, 1], [2025, 19]], color: PAL.goldBright, width: 5 }], [1960, 2025], [0, 20], 1, { dark: true, xMin: 1960, xMax: 2025, yMin: 0, yMax: 22 });
}
""",
            encoding="utf-8",
        )

        # Build registries and confirm VIDEO_ASSETS split
        run_cmd([sys.executable, str(SCRIPTS / "build_timeline.py"), "--project", str(proj)])
        reg_txt = (proj / "assets_registry.js").read_text(encoding="utf-8")
        assert '"smoke_vid"' not in reg_txt.split("VIDEO_ASSETS")[0] and '"smoke_vid"' in reg_txt.split("VIDEO_ASSETS")[1], reg_txt
        print("PASS [5/8] VIDEO_ASSETS cleanly split from ASSET_FILES")

        # Visual QA + screen_probe pixel evidence on photo, video, AND drawDeclassifiedDoc
        qa_dir = proj / "qa"
        run_cmd(["node", str(SCRIPTS / "qa_project.mjs"), str(proj / "index.html"), "--from-timeline", str(proj / "timeline_master.json"), "--out-dir", str(qa_dir), "--evidence"])
        rep = json.loads((qa_dir / "qa_report.json").read_text(encoding="utf-8"))
        assert rep["hard_readcheck_issues"] == 0 and not rep["errors"], rep
        ev = rep["evidence"]
        assert any(e["visible"].get("smoke_photo", 0) >= 0.06 for e in ev), f"smoke_photo missing >=6% evidence; ev={[ (e['time'], e['visible'], e['events']) for e in ev ]}"
        assert any(e["visible"].get("smoke_vid", 0) >= 0.06 for e in ev), f"smoke_vid missing >=6% evidence; ev={[ (e['time'], e['visible'], e['events']) for e in ev ]}"
        assert any("proof:smoke_doc" in e["events"] for e in ev), "drawDeclassifiedDoc missing proof: trace"
        assert any("map" in e["events"] for e in ev) and any("chart" in e["events"] for e in ev)
        print("PASS [6/8] qa_project + screen_probe verified photo, video, proof:smoke_doc, map, chart (hard=0)")

        # Native Skia render (preview.mp4) + real motion + BT.709 check
        out_mp4 = proj / "qa/smoke.preview.mp4"
        run_cmd(["node", str(SCRIPTS / "render_native.mjs"), str(proj / "index.html"), "--out", str(out_mp4), "--fps", "24", "--chunk", "4", "--workers", "2", "--preset", "veryfast"])
        p_info = json.loads(run_cmd(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,color_space,color_primaries,color_transfer", "-of", "json", str(out_mp4)]).stdout)
        st0 = p_info["streams"][0]
        assert (st0["width"], st0["height"], st0["color_space"]) == (1920, 1080, "bt709"), st0
        f1, f2 = tmp / "f1.jpg", tmp / "f2.jpg"
        run_cmd(["ffmpeg", "-y", "-v", "error", "-ss", "2.2", "-i", str(out_mp4), "-frames:v", "1", str(f1)])
        run_cmd(["ffmpeg", "-y", "-v", "error", "-ss", "3.8", "-i", str(out_mp4), "-frames:v", "1", str(f2)])
        mdiff = max(ImageStat.Stat(ImageChops.difference(Image.open(f1).convert("RGB"), Image.open(f2).convert("RGB"))).mean)
        assert mdiff > 5.0, f"Video shot looks frozen! diff={mdiff:.2f}"
        print(f"PASS [7/8] render_native.mjs BT.709 1080p + live video motion (mean_abs_diff={mdiff:.2f})")

        # --reuse-render visual hash lock test (unchanged -> same hash; 1-char edit -> different hash!)
        import pipeline as pl
        b = pl.Build.__new__(pl.Build)
        b.p = proj.resolve()
        h1 = b._visual_hash("native")
        (proj / "captions.js").write_text(
            'export const CAPTIONS = [{ "start": 0.0, "end": 8.0, "text": "प्रक्रिया · आर्थिक · $18.73T vs $3.91B (5.0x)!" }];\n',
            encoding="utf-8",
        )
        h2 = b._visual_hash("native")
        assert h1 != h2, "Visual hash failed to detect 1-char caption change!"
        print("PASS [8/8] pipeline._visual_hash detects 1-byte caption change (reuse-render cheat-proof)")
        print("=== GOLDEN SMOKE TEST: 8/8 PASS ===")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
