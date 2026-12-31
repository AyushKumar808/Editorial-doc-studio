import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import director_check as director
from fact_sources import verify, checked
from fetch_licensed_assets import fetch_candidates_for_item
from check_pacing import check_chapter
from timeline_to_cues import run_critique_compact


def scene():
    return dict(t=0, end=6, kind="photo", media_ids=["city"], media_use={"city":"city context"},
        layout="skyline", sfx=[dict(id="paper_1", t=.5), dict(id="marker_1", t=3.1)],
        direction=dict(takeaway="Read the port location", visual="Draw the harbor boundary",
            evidence=dict(role="context", why="Shows the port but cannot prove cargo totals"),
            reading=dict(ready=.5, words=3, hold=4),
            motion="Trace the quay to show the boundary", connection="Open on the harbor from the title",
            sound=dict(mode="accent", why="Point to the map with a marker", sync=[3.1])))


def fact():
    r = dict(id="f", display_value="45%", status="verified",
             citation=dict(publisher="Survey", locator="Table 4", excerpt="2024 share 45%",
                           url="https://en.wikipedia.org/wiki/Survey"))
    verify(r, {r["citation"]["url"]:"2024 share 45%"})
    return r


class DirectionTests(unittest.TestCase):
    def test_requires_each_decision_and_readable_hold(self):
        ch = dict(chapter="ch00", start=0, end=6, shots=[scene()])
        self.assertFalse(director.check_scenes(ch, {})[0])
        for field in scene()["direction"]:
            test = copy.deepcopy(ch)
            del test["shots"][0]["direction"][field]
            self.assertTrue(director.check_scenes(test, {})[0], field)
        ch["shots"][0]["direction"]["reading"]["ready"] = 4
        self.assertTrue(director.check_scenes(ch, {})[0])

    def test_silence_and_ui_overuse(self):
        shot = scene()
        ch = dict(chapter="ch00", start=0, end=6, shots=[shot])
        shot["direction"]["sound"] = dict(mode="pause", why="Let the consequence sink in")
        self.assertTrue(director.check_scenes(ch, {})[0])
        shot["sfx"] = []
        self.assertFalse(director.check_scenes(ch, {})[0])
        shot["sfx"] = [dict(id="uisfx:studio/open")] * 4
        self.assertTrue(director.check_sound(ch))

    def test_sound_density(self):
        shots = [dict(t=i*6, end=i*6+6, media_ids=["p"+str(i)]) for i in range(10)]
        for count in (12, 20, 38):
            for sh in shots:
                sh["sfx"] = []
            for i in range(count):
                shots[i % 10]["sfx"].append(dict(id=f"effect_{i}"))
            problems = check_chapter("control",0,60,shots,[],"body")
            self.assertEqual(bool(problems), count != 20)

    def test_mix_uses_picture_events_and_detects_masking(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/"sheet.json"
            f.touch()
            result = {"verdict":"FIX", "axes":{"speech":4, "coverage":10, "pacing":9}}
            with patch("timeline_to_cues.subprocess.run",return_value=subprocess.CompletedProcess([],1,json.dumps(result))) as run:
                with self.assertRaises(SystemExit):
                    run_critique_compact(tmp, str(f), str(f), False, [dict(t=.5,kind="reveal",strength=1)],2,True)
                flags = run.call_args.args[0]
                for flag in ("--moments","--voice","--listen-out","--append","--rounds"):
                    self.assertIn(flag, flags)
                self.assertEqual(json.loads((Path(tmp)/"picture_moments.json").read_text())["moments"][0]["t"], .5)

    def test_external_excerpt_not_an_arbitrary_link(self):
        row = fact()
        self.assertTrue(checked(row))
        row["display_value"] = "46%"
        self.assertFalse(checked(row))
        with self.assertRaises(ValueError):
            verify(row, {row["citation"]["url"]:"2024 share 45%"})
        row["citation"]["url"] = "https://www.pexels.com/photo/test"
        with self.assertRaises(ValueError):
            verify(row, {})

    def test_distinct_claims_and_repeated_screens(self):
        s = scene()
        s["end"] = 5
        facts = {}
        proofs = []
        labels = ["Survey"]
        for i in range(5):
            r = fact()
            r["id"] = f"f{i}"
            val = f"{40+i}%"
            r["display_value"] = val
            labels.append(val)
            r["citation"]["excerpt"] = f"2024 share {val}"
            verify(r,{r["citation"]["url"]:r["citation"]["excerpt"]})
            if i > 2:
                del r["citation"]
            facts[r["id"]] = r
            proofs.append(dict(at=2.5,fact_id=r["id"],value=val))
        s["proof"] = proofs + proofs[:2]*5
        obs = [dict(t=i+.5, tag="coverage", prominent=["city","city"],foreground=labels) for i in range(5)]
        obs.append(dict(obs[2],tag="proof"))
        report = director.coverage([s],facts,{"city":{}},obs)
        self.assertEqual(report["displayed_facts"],5)
        self.assertEqual(report["sourced_seconds"],5)
        self.assertEqual(report["sourced_facts"],3)
        self.assertFalse(report["errors"])
        del facts["f2"]["citation"]
        self.assertTrue(director.coverage([s],facts,{"city":{}},obs)["errors"])

    def test_screen_time_60_percent_and_source_visibility(self):
        s = scene()
        s["end"] = 5
        obs = [dict(t=i+.5, tag="coverage", prominent=["city"] if i < 3 else [],foreground=[]) for i in range(5)]
        def audit():
            return director.coverage([s], {"f":fact()}, {"city":{}}, obs)
        self.assertIn("No displayed claims in this film",audit()["errors"])
        self.assertEqual(3, audit()["sourced_seconds"])
        obs[2]["prominent"] = []
        self.assertIn("below 60%",str(audit()["errors"]))
        s["proof"] = [dict(fact_id="f", at=2.5, value="45%")]
        obs[2]["foreground"] = ["Survey","45%"]
        self.assertTrue(audit()["errors"])
        obs.append(dict(obs[2],tag="proof"))
        self.assertFalse(audit()["errors"])
        obs[-1]["foreground"] = ["45%"]
        self.assertTrue(audit()["errors"])

    def test_openverse_filters_and_pins(self):
        row = dict(title="Shanghai from the Bund", creator="Name", url="https://images.test/photo.jpg",
                   foreign_landing_url="https://photos.test/1",width=1220,height=800,
                   license_url="https://creativecommons.org/licenses/by/4.0/",license="by",license_version="4.0",id="ok")
        rows = [dict(row,id="nc",license="by-nc"), dict(row,id="nd",license="by-nd"),
                dict(row,id="watermark",watermarked=True),dict(row,id="bad",license_url="https://x.org"),row]
        with patch("fetch_licensed_assets.fetch_json",return_value={"results":rows}) as fetch:
            q = {"mode":"openverse_images","query":"Shanghai"}
            self.assertEqual([r["provider_id"] for r in fetch_candidates_for_item(q)], ["ok"])
            self.assertIn("/v1/images/", fetch.call_args.args[0])
            self.assertFalse(fetch_candidates_for_item(dict(q,provider_id="missing")))

    def test_pexels_header_and_attribution(self):
        q = dict(mode="pexels",query="Shanghai")
        with patch.dict(os.environ, {"PEXELS_API_KEY":""}):
            with self.assertRaisesRegex(ValueError, "PEXELS_API_KEY"):
                fetch_candidates_for_item(q)
        row = dict(id=42,photographer="Camera Person",width=1200,height=800,src=dict(original="https://images.pexels.com/photo.jpg"),
                   url="https://www.pexels.com/photo/42/")
        with patch.dict(os.environ, {"PEXELS_API_KEY":"mock-key"}), patch("fetch_licensed_assets._http_get",return_value=json.dumps({"photos":[row]})) as fetch:
            result = fetch_candidates_for_item(q)
            self.assertEqual(result[0]["artist"], row["photographer"])
            self.assertEqual(result[0]["license"],"Pexels License")
            self.assertEqual(fetch.call_args.kwargs["api_key"],"mock-key")
            self.assertNotIn("mock-key", str(result)+fetch.call_args.args[0])

    def test_successful_canvas_and_stale_evidence(self):
        # In-memory browser probes on a temporary still. No video or audio is encoded.
        from media_review import identity, fingerprint
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def cmd(*args):
                proc=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,encoding="utf8",errors="replace")
                self.assertEqual(proc.returncode,0,proc.stdout[-500:]+proc.stderr[:900])
            cmd(sys.executable,"scripts/init_project.py","--project",tmp,"--title","Probe","--duration","6")
            f = root/"assets/city.jpg"
            Image.new("RGB",(960,540),"#21506a").save(f)
            row = dict(id="city",file="city.jpg",sha256=fingerprint(f),artist="Sample",title="Sample",license="CC0",
                       source_page="https://commons.wikimedia.org/wiki/Shanghai")
            row["review"]=dict(uses=["city context"],subject="Test only",identity=identity(row))
            folder=root/"work/ch00"
            (folder/"manifest_ch00.json").write_text(json.dumps({"assets":[row]}))
            ch = dict(chapter="ch00", start=0, end=6, mode="body", shots=[scene()])
            ch["shots"][0]["proof"] = [dict(at=2.1, value="45%", fact_id="f")]
            (folder/"timeline_ch00.json").write_text(json.dumps(ch))
            s = ch["shots"][0]
            line="The port share was 45%."
            s["direction"].update(line=line,emotion="Surprise at the port share",hierarchy="Survey figure above the port",
                                  focus="city",movement="hold",hero=True,alternatives=["Aerial view without the label"],
                                  choice="Put the figure over the quay")
            (folder/"timeline_ch00.json").write_text(json.dumps(ch))
            (root/"input/script.txt").write_text(line)
            (folder/"script_ch00.txt").write_text(line)
            spine=json.loads((root/"storyboard_spine.json").read_text(encoding="utf8"))
            spine["story_anchor"]=dict(central_question="What is the share?",hook_promise="Trace the port share",tone_palette="Ivory and ocean blue")
            spine["chapters"][0].update(arc_role="Compare the port",turn="Reveal the share",payoff="State the market share",handoff="Return to the harbor")
            (root/"storyboard_spine.json").write_text(json.dumps(spine))
            r = dict(fact(),raw_quote=line)
            verify(r,{r["citation"]["url"]:"2024 share 45%"})
            (folder/"facts_ch00.json").write_text(json.dumps({"facts":[r]}))
            (root/"captions.js").write_text("export const CAPTIONS=[];")
            code = root/"chapters/ch00_intro.js"
            code.write_text('export function draw(st,t,I){st.ctx.drawImage(I.city,0,0,1920,1080);st.ctx.fillStyle="#dec887";st.ctx.fillRect(100,100,780,270);st.drawText("Survey",200,520,{size:54,color:"#ffffff"});st.drawText("45%",200,720,{size:80,color:"#ffffff"})}')
            cmd(sys.executable,"scripts/build_timeline.py","--project",tmp)
            cmd("node","scripts/qa_project.mjs",str(root/"index.html"),"--from-timeline",str(root/"timeline_master.json"),"--no-overview")
            report = root/"qa/qa_report.json"
            director.audit(root,report,True)
            self.assertEqual(json.loads((root/"qa/evidence_report.json").read_text())["sourced_facts"],1)
            self.assertEqual(json.loads((root/"qa/evidence_report.json").read_text())["sourced_seconds"],6)
            # Exercise real research orchestration, compilation, Chromium and motion QA.
            # Stub network and voice duration only. This mode has no encoder.
            import production_pipeline as pipeline
            (root/"captions.js").write_text("export const CAPTIONS=[{start:0,end:5.9,text:'The port share was 45%.'}];")
            (root/"input/voice.wav").write_bytes(b"duration probe fixture")
            with patch.object(pipeline,"HOME",root/"trust"), patch("fact_sources.read_page",return_value="2024 share 45%") as fetch, \
                    patch("production_pipeline.subprocess.check_output",return_value="6.0"):
                status,folder=pipeline.execute(root,"prepare")
                self.assertEqual(status,"VISUAL QA COMPLETE")
                self.assertFalse((root/"drafts").exists())
                seal=pipeline.read(folder/"visual.json")["seal"]
                pipeline.execute(root,"prepare")
                self.assertEqual(seal,pipeline.read(folder/"visual.json")["seal"])
                self.assertEqual(fetch.call_count,1)
                self.assertIn("port share",(folder/"ch00.md").read_text())
            audio=root/"audio_plan.json"
            old=audio.read_bytes()
            audio.write_text("{}")
            with self.assertRaises(SystemExit):
                director.audit(root,report,True)
            audio.write_bytes(old)
            code.write_text(code.read_text().replace("100,100,780,270","0,0,1920,1080"))
            fail=subprocess.run(["node","scripts/qa_project.mjs",str(root/"index.html"),"--from-timeline",str(root/"timeline_master.json"),"--no-overview"],cwd=ROOT,capture_output=True)
            self.assertNotEqual(fail.returncode,0)
            self.assertIn("UNSEEN_MEDIA",report.read_text(encoding="utf8"))
            code.write_text("export function draw(){}")
            with self.assertRaises(SystemExit):
                director.audit(root,report,True)
            self.assertEqual(json.loads((root/"qa/evidence_report.json").read_text())["sourced_facts"],1)


if __name__ == "__main__":
    unittest.main()
