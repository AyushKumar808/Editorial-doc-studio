"""Controller tests. Never encode media or touch a production trust store."""
import base64
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import production_pipeline as pipeline
import release_review as review
from production_qc import ocr_matches, verify_mix, review_motion, validate_score
from story_review import specific, editorial_plan
from fact_sources import verify
from director_check import coverage
from test_direction import fact, scene


class ProductionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)
        self.home=self.p/"trust"
        mock=patch.object(pipeline,"HOME",self.home)
        mock.start()
        self.addCleanup(mock.stop)

    def test_mix_settings_are_bounded_and_revision_tracked(self):
        p=self.p
        self.assertEqual(pipeline.mix_settings(p),(0,"normal"))
        settings=p/"mix_settings.json"
        settings.write_text('{"sfx_trim_db":10,"voice_depth":"light"}')
        self.assertEqual(pipeline.mix_settings(p),(10,"light"))
        for invalid in ('{"sfx_trim_db":13}', '{"sfx_trim_db":true}', '{"voice_depth":"off"}', '{"skip":true}'):
            settings.write_text(invalid)
            with self.assertRaises(pipeline.Blocked):
                pipeline.mix_settings(p)

    def test_receipts_require_authenticity_and_current_bytes(self):
        p=self.p
        out=p/"frame.txt"
        calls=[]
        def action():
            calls.append(1)
            out.write_text("observed")
            return [out]
        with redirect_stdout(io.StringIO()):
            def step():
                ledger=pipeline.Ledger(p,"edition",pipeline.machine_key())
                ledger.step("visual",action)
                return ledger
            first=step()
            self.assertEqual(first.records,step().records)
            out.write_text("manually edited")
            second=step()
            self.assertEqual(first.records,second.records)
            receipt=second.root/"visual.json"
            data=pipeline.read(receipt)
            data["body"]["parent"]="unrelated"
            pipeline.write(receipt,data)
            step()
            self.assertEqual(len(calls),3)
            with self.assertRaisesRegex(pipeline.Blocked,"Incomplete"):
                pipeline.check_records(p,first)

    def test_review_needs_all_chapters_flags_times_and_authentic_signature(self):
        p=self.p
        self.home.mkdir()
        asset=p/"report.txt"
        asset.write_text("observed")
        request=dict(revision="v1",chapters={"ch00":dict(start=0,end=6)},
                     files=pipeline.filemap(p,[asset]),findings={"flag":"check the cut"})
        pipeline.write(p/"review.json",request)
        pipeline.write(p/"review.signed.json",dict(status="PASS"))
        with self.assertRaisesRegex(pipeline.Blocked,"Independent"):
            pipeline.approved(p)
        key=Ed25519PrivateKey.generate()
        (self.home/"reviewer.pub").write_bytes(key.public_key().public_bytes(
            serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        notes=review.template(request)
        notes["decision"]="Decision text for a test fixture"
        with self.assertRaisesRegex(ValueError,"time-specific"):
            review.validate(request,notes)
        for idx,area in enumerate(review.AREAS):
            notes["chapters"]["ch00"][area]=dict(at=.5+idx*.45,observation=f"Test checks the quay image for {area}")
        with self.assertRaisesRegex(ValueError,"exception"):
            review.validate(request,notes)
        notes["findings"]["flag"]="The cut reveals the harbor"
        def sign():
            pipeline.write(p/"review.signed.json",dict(notes=notes,
                signature=base64.b64encode(key.sign(review.canonical(notes))).decode()))
        sign()
        pipeline.approved(p)
        notes["chapters"]["ch00"]["encoded_playback"]["at"]=6
        sign()
        with self.assertRaisesRegex(ValueError,"time-specific"):
            pipeline.approved(p)
        notes["chapters"]["ch00"]["encoded_playback"]["at"]=5
        sign()
        saved=pipeline.read(p/"review.signed.json")
        saved["notes"]["decision"]="I approved a different edition"
        pipeline.write(p/"review.signed.json",saved)
        with self.assertRaisesRegex(ValueError,"signature invalid"):
            pipeline.approved(p)
        sign()
        asset.write_text("edited")
        with self.assertRaisesRegex(pipeline.Blocked,"changed"):
            pipeline.approved(p)
        with self.assertRaisesRegex(ValueError,"another edition"):
            review.validate(dict(request,revision="v2"),notes)

    def test_cannot_publish_until_review_and_all_receipts_match(self):
        # A byte-only fixture substitutes for the export. No media processor is run.
        p=self.p
        draft=p/"drafts"/"edition"
        draft.mkdir(parents=True)
        ledger=pipeline.Ledger(p,"edition",pipeline.machine_key())
        request=dict(revision="edition",chapters={"ch00":dict(start=0,end=9)},findings={})
        def stage(name):
            out=p/(name+".data")
            out.write_text(name)
            return [out]
        with redirect_stdout(io.StringIO()):
            for name in pipeline.STAGES[:-1]:
                ledger.step(name,lambda:stage(name))
            files=[draft/x for x in ("draft.mp4","evidence_report.json","mix_review.json","export.json")]
            for f in files:
                pipeline.write(f,dict(test=f.name))
            request["files"]=pipeline.filemap(draft,files)
            pipeline.write(draft/"review.json",request)
            ledger.step("packet",lambda:files+[draft/"review.json"])
        with self.assertRaisesRegex(pipeline.Blocked,"Independent"):
            pipeline.release(p,draft,ledger)
        self.assertFalse((p/"final").exists())
        key=Ed25519PrivateKey.generate()
        (self.home/"reviewer.pub").write_bytes(key.public_key().public_bytes(
            serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        notes=review.template(request)
        notes["decision"]="Decision text for a test fixture"
        for idx,area in enumerate(review.AREAS):
            notes["chapters"]["ch00"][area]=dict(at=idx,observation=f"Test observation for area {area}")
        pipeline.write(draft/"review.signed.json",dict(notes=notes,
            signature=base64.b64encode(key.sign(review.canonical(notes))).decode()))
        with patch.object(pipeline,"revision",return_value="edition") as revision,patch.object(pipeline,"audit"):
            revision.return_value="new"
            with self.assertRaisesRegex(pipeline.Blocked,"Inputs changed"):
                pipeline.release(p,draft,ledger)
            revision.return_value="edition"
            result=pipeline.release(p,draft,ledger)
            self.assertEqual(result.read_bytes(),files[0].read_bytes())
            self.assertEqual(result,pipeline.release(p,draft,ledger))
            (p/"compile.data").write_text("spoof")
            with self.assertRaisesRegex(pipeline.Blocked,"Artifacts changed"):
                pipeline.release(p,draft,ledger)

    def test_long_chapter_handoffs_are_bounded(self):
        chapters=[]
        for i in range(100):
            cid=f"ch{i:02d}"
            pipeline.write(self.p/"work"/cid/f"facts_{cid}.json",dict(facts=[]))
            d=dict(takeaway="Why cargo moved",hero=True,line="ports "*5000,focus=f"port_{i}",motion="trace the coast")
            chapters.append(dict(chapter=cid,start=i*60,end=i*60+60,shots=[dict(t=i*60,direction=d)],
                                 arc_role="Set up shipping route",turn="Redirect the cargo",payoff="Recall this port",handoff="Show the delay"))
        spine=[{k:v for k,v in c.items() if k!="shots"} for c in chapters]
        pipeline.write(self.p/"storyboard_spine.json",dict(story_anchor={},chapters=spine))
        paths=pipeline.chapter_briefs(self.p,chapters,self.p)
        last=paths[-1].read_text()
        self.assertIn("port_98",last)
        self.assertNotIn("port_93",last)
        self.assertLess(max(f.stat().st_size for f in paths),6200)

    def test_derived_source_requires_matching_operands_sign_unit_and_scope(self):
        r=fact()
        url=r["citation"]["url"]
        def check(excerpt):
            r["citation"]["excerpt"]=excerpt
            verify(r,{url:excerpt})
        for excerpt in ("2024 share -45%","2024 share 45 tons","2024 share 145%"):
            with self.assertRaises(ValueError):
                check(excerpt)
        r["derived"]=True
        r["citation"].update(calculation=dict(op="ratio",inputs=[9,20],scale=2),scope=dict(year="2024"))
        check("2024 share 9 out of 20")
        for excerpt in ("2023 share 9 out of 20","2024 share 8 out of 20"):
            with self.assertRaises(ValueError):
                check(excerpt)
        r["display_value"]="35%"
        with self.assertRaisesRegex(ValueError,"mismatch"):
            check("2024 share 9 out of 20")

    def test_unregistered_year_and_hidden_labels_fail(self):
        s=scene()
        s["direction"]["focus"]="city"
        s["proof"]=[dict(at=2.5,value="45%",fact_id="f")]
        sample=dict(foreground=["Survey","45%"],media=["city"],prominent=["city"])
        obs=[dict(sample,t=i+.5,tag="coverage") for i in range(6)]
        obs+=[dict(sample,t=2.5,tag="proof")]
        obs+=[dict(sample,t=.5+r*4,tag="hold") for r in (.08,.5,.92)]
        audit=lambda: coverage([s],{"f":fact()},{"city":{}},obs)["errors"]
        self.assertEqual(audit(),[])
        obs[-1]["foreground"]=["45%"]
        self.assertIn("attribution",str(audit()))
        obs[1]["body"]=["2024"]
        self.assertIn("unregistered",str(audit()))

    def test_original_script_and_creative_choices(self):
        self.assertFalse(specific("Make it engaging"))
        p=self.p
        (p/"input").mkdir()
        line="Compare the port share of 45%."
        (p/"input/script.txt").write_text(line)
        r=dict(fact(),raw_quote=line)
        verify(r,{r["citation"]["url"]:"2024 share 45%"})
        pipeline.write(p/"work/ch00/facts_ch00.json",dict(facts=[r]))
        (p/"work/ch00/script_ch00.txt").write_text(line)
        entry=dict(chapter="ch00",start=0,end=6,arc_role="Introduce cargo comparison",turn="Place the figure",
                   payoff="State the share",handoff="Exit the harbor")
        pipeline.write(p/"storyboard_spine.json",dict(duration=6,chapters=[entry],story_anchor=dict(
            central_question="Which port handled cargo?",hook_promise="Compare port shares",tone_palette="Navy and ivory")))
        s=scene()
        s["direction"].update(line=line,emotion="Surprise at share",hierarchy="Quay above map",
                              focus="city",movement="hold",claims=["f"],hero=True,
                              alternatives=["Photograph of an empty dock"],choice="Let the boundary explain scale")
        check=lambda: editorial_plan(p,[dict(entry,shots=[s])],{"f":r})
        self.assertEqual(check(),[])
        s["direction"]["alternatives"]=[]
        self.assertIn("different composition",str(check()))
        s["direction"]["line"]+=" Then 90% disappeared."
        self.assertIn("missing from checked",str(check()))
        self.assertIn("entire script",str(check()))

    def test_mix_rejects_ui_excess_missing_axes_bad_sync_and_silent_cues(self):
        p=self.p
        rec=p/"recording.data"
        rec.write_text("fixture")
        sheet=dict(flags=dict(voice_safe=True),voice_key=True,masking=True,
                   cues=[dict(t=2,source="local",file=str(rec))])
        axes={k:10 for k in "speech sync coverage audibility variety headroom loudness mono low_end pacing".split()}
        report=dict(bad=0,mono=dict(bad=0),rows=[dict(present=True,judged=True)])
        pipeline.write(p/"audio_plan.json",dict(picture_moments=[dict(t=2)]))
        pipeline.write(p/"draft_masking.json",dict(summary=dict(n=1,classes=dict(masked=0)),cues=[{}]))
        def check():
            pipeline.write(p/"audio_round_1.json",dict(axes=axes))
            pipeline.write(p/"audio_verify.json",report)
            pipeline.write(p/"draft_resolved_cues.json",sheet)
            verify_mix(p,p,1)
        check()
        sheet["cues"][0]["source"]="uisfx"
        with self.assertRaisesRegex(ValueError,"balance"):
            check()
        sheet["cues"][0].update(source="local",t=2.3)
        with self.assertRaisesRegex(ValueError,"picture cue"):
            check()
        report["rows"][0]["present"]=False
        with self.assertRaisesRegex(ValueError,"unmeasured"):
            check()
        del axes["speech"]
        with self.assertRaisesRegex(ValueError,"speech"):
            check()

    def test_research_cache_does_not_trust_user_receipts(self):
        p=self.p
        path=p/"work/ch00/facts_ch00.json"
        r=fact()
        pipeline.write(path,dict(facts=[r]))
        chapters=[dict(chapter="ch00")]
        with patch("fact_sources.read_page",return_value="2024 share 45%") as page:
            pipeline.research(p,chapters)
            pipeline.research(p,chapters)
            self.assertEqual(page.call_count,1)
            r["citation"]["excerpt"]="2024 share 46%"
            r["display_value"]="46%"
            verify(r,{r["citation"]["url"]:"2024 share 46%"})
            pipeline.write(path,dict(facts=[r]))
            with self.assertRaisesRegex(pipeline.Blocked,"Excerpt missing"):
                pipeline.research(p,chapters)
            self.assertEqual(page.call_count,2)

    def test_failed_preflight_produces_small_repair_record_and_no_release(self):
        p=self.p
        with patch.object(sys,"argv",["controller","run","--project",str(p)]):
            with self.assertRaisesRegex(pipeline.Blocked,"timelines"):
                pipeline.main()
        self.assertEqual(pipeline.read(p/".production/repair.json")["stage"],"preflight")
        self.assertFalse((p/"final").exists())
        with patch.object(sys,"argv",["controller","status","--project",str(p)]):
            with self.assertRaisesRegex(pipeline.Blocked,"BLOCKED"):
                pipeline.main()

    def test_auto_trim_stops_after_one_attempt(self):
        p=self.p
        def fail(args,log):
            edition=int(args[args.index("--review-round")+1])
            pipeline.write(p/f"audio_round_{edition}.json",dict(axes=dict(speech=5,audibility=9)))
            raise pipeline.Blocked("speech")
        with patch.object(pipeline,"run",side_effect=fail) as run:
            with self.assertRaisesRegex(pipeline.Blocked,"speech"):
                pipeline.sound(p,p,p/"voice.wav",p)
            self.assertEqual(run.call_count,2)
            args=run.call_args.args[0]
            self.assertEqual(args[args.index("--sfx-trim-db")+1],-1.5)

    def test_ocr_keeps_source_value_and_sign(self):
        proof=dict(value="$21.55T",ocr_value="21.55")
        self.assertTrue(ocr_matches(proof,["21.55"]))
        self.assertFalse(ocr_matches(proof,["121.55","-21.55","21.556"]))
        with self.assertRaisesRegex(ValueError,"disagree"):
            ocr_matches(dict(proof,ocr_value="21.56"),["21.56"])

    def test_static_animation_and_score(self):
        s=scene()
        s["direction"]["movement"]="animate"
        qa=dict(observed=[dict(t=i,green64x30=base64.b64encode(bytes(1920)).decode(),foreground=[]) for i in range(6)])
        with self.assertRaisesRegex(ValueError,"static"):
            review_motion(dict(shots=[s]),qa,self.p/"motion.json")
        with self.assertRaisesRegex(ValueError,"music arc"):
            validate_score(dict(duration=6),6)
        validate_score(dict(duration=6,no_music_reason="Leave space for narration"),6)

    def test_motion_math_is_seekable_and_uses_shared_scale(self):
        subprocess.run(["node","--input-type=module","-e","""
            import assert from 'node:assert/strict';
            import {route,progress,settle,project,bridgeBox,bar} from './scripts/story_motion.mjs';
            const path=route([[0,0],[3,0],[3,0],[3,7]]);
            assert.equal(path(.5).y,2);
            assert.equal(progress(1.5,1,2),.5);
            assert.equal(progress(0,1,2),0);
            assert.equal(settle(0,0),0);
            assert.equal(bar(-5,[-10,10],[0,100]).width,25);
            assert.equal(bar(5,[-10,10],[0,100]).zero,50);
            assert.equal(project({x:10,y:30,z:10},{x:0,y:0,z:0,ox:0,oy:0,focal:5}).x,5);
            assert.equal(bridgeBox({x:0},{x:10},.5).x,5);
            assert.deepEqual(path(.3),path(.3));
        """],cwd=ROOT,check=True)
