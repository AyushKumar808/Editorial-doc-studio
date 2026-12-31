"""Official fail-closed entry point. Only independently reviewed drafts can be released."""
import argparse
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from cryptography.hazmat.primitives.serialization import load_pem_public_key
from director_check import read, plan, audit
from fact_sources import verify as verify_source, checked
from release_review import canonical, digest, verify, template
from story_review import editorial_plan
from production_qc import verify_mix, verify_screens, review_motion, validate_score

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
HOME = Path.home()/".editorial-doc-studio"
PY = sys.executable


class Blocked(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Blocked(message)


def write(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    tmp.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf8")
    tmp.replace(path)


def signature(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


@contextmanager
def exclusive(folder):
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/"run.lock").open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise Blocked("Another production is running for this project") from exc
        yield


def machine_key():
    HOME.mkdir(mode=0o700, parents=True,exist_ok=True)
    file=HOME/"controller.key"
    if not file.exists():
        try:
            with os.fdopen(os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as stream:
                stream.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
    secret=file.read_bytes()
    require(len(secret)==32,"Invalid controller key")
    return secret


def run(cmd, log):
    """Preserve complete tool output without filling the model context."""
    log.parent.mkdir(parents=True,exist_ok=True)
    with log.open("w",encoding="utf8") as stream:
        ret=subprocess.run(list(map(str,cmd)),cwd=SKILL,stdout=stream,stderr=subprocess.STDOUT,
                           env={**os.environ,"PYTHONIOENCODING":"utf-8","PYTHONDONTWRITEBYTECODE":"1"})
    if ret.returncode:
        with log.open("rb") as stream:
            stream.seek(max(0,log.stat().st_size-1600))
            raise Blocked(f"{log.name} failed. {stream.read().decode('utf8','replace')}")


def filemap(folder, files):
    hashes={}
    folder=folder.resolve()
    for file in sorted(set(files)):
        path=file.resolve()
        require(path.is_relative_to(folder) and path.is_file() and path.stat().st_size,
                f"Missing or invalid artifact {file}")
        hashes[path.relative_to(folder).as_posix()]=digest(path)
    require(hashes,"Stage produced no artifacts")
    return hashes


def revision(p):
    # Generated plans are outputs. Source edits start a different run, even for voice and score changes.
    files=[p/"index.html",p/"captions.js",p/"storyboard_spine.json",p/"bgm_map.json",p/"input/script.txt"]
    if (p/"mix_settings.json").is_file():
        files.append(p/"mix_settings.json")
    for pat in ("chapters/**/*.js","assets/**/*","input/*","work/*/timeline_*.json",
                "work/*/manifest_*.json","work/*/facts_*.json","work/*/script_*.txt"):
        files.extend(f for f in p.glob(pat) if f.is_file())
    skill_files=[]
    for pat in ("scripts/*.py","scripts/*.js","scripts/*.mjs","vendor/*.js","vendor/*.mjs",
                "vendor/real-sfx/scripts/*.py","vendor/fonts/**/*","assets/*.js","library/catalog.json",
                "library/sfx/*","library/bgm/*","vendor/real-sfx/vendor/node_modules/uisfx/**/*.mp3"):
        skill_files.extend(f for f in SKILL.glob(pat) if f.is_file())
    return signature([str(p),filemap(p,files),filemap(SKILL,skill_files)])


class Ledger:
    """Never use a PASS string or an unsigned stage cache as approval."""
    def __init__(self, project, rev, key):
        self.project=project
        self.root=project/".production"/rev
        self.root.mkdir(parents=True,exist_ok=True)
        self.key=key
        self.rev=rev
        self.chain=rev
        self.records=[]
        self.refresh=False
        self.stage="preflight"

    def mac(self, data):
        return hmac.new(self.key,canonical(data),"sha256").hexdigest()

    def step(self, name, action, *, reuse=True):
        self.stage=name
        write(self.project/".production"/"progress.json",dict(stage=name,revision=self.rev))
        receipt=self.root/(name+".json")
        data=read(receipt,{}) if reuse and not self.refresh else {}
        body=data.get("body",{})
        ok=(body.get("stage")==name and body.get("parent")==self.chain
            and hmac.compare_digest(str(data.get("seal","")), self.mac(body)))
        if ok:
            try:
                ok=body["files"]==filemap(self.project,[self.project/f for f in body["files"]])
            except (Blocked,OSError):
                ok=False
        if not ok:
            self.refresh=True
            paths=action()
            body=dict(stage=name,parent=self.chain,files=filemap(self.project,paths))
            data=dict(body=body,seal=self.mac(body),completed=time.time_ns())
            write(receipt,data)
        self.chain=data["seal"]
        self.records.append(dict(stage=name,seal=self.chain))
        print(f"{name} {'cached' if ok else 'verified'}",flush=True)


def preflight(p):
    paths=sorted((p/"work").glob("*/timeline_*.json"))
    require(paths,"Prepare chapter timelines first")
    chapters=sorted((read(f) for f in paths),key=lambda c:c["start"])
    require(len(chapters)==len({c["chapter"] for c in chapters}),"Duplicate chapters")
    for c in chapters:
        name=c["chapter"]
        require(re.fullmatch(r"ch\d+",name) and (p/"work"/name/f"timeline_{name}.json") in paths,"Incorrect chapter path")
    captions=(p/"captions.js").read_text(encoding="utf-8-sig")
    require("Replace with proofread" not in captions and re.search(r'\bstart\b',captions) and re.search(r'\btext\b',captions),
            "Supply prepared captions, preserving the original renderer")
    require(all(shutil.which(bin) for bin in ("node","ffmpeg","ffprobe")),"Install node, ffmpeg and ffprobe")
    voice=[f for f in (p/"input").iterdir() if f.suffix.lower() in (".mp3",".wav",".flac",".m4a",".ogg")]
    require(len(voice)==1,"Use one narration file in input/")
    duration=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration",
                    "-of","default=nw=1:nk=1",voice[0]],text=True))
    require(abs(duration-chapters[-1]["end"])<.1,"Align the end of the timeline with the voice track")
    validate_score(read(p/"bgm_map.json"),duration)
    return chapters, voice[0]


def research(p, chapters):
    # Re-fetch only once per unique URL. A manually edited source_check never skips this step.
    pages, records={},{}
    cache_dir=p/".production"/"citations"
    key=machine_key()
    for ch in chapters:
        cid=ch["chapter"]
        path=p/"work"/cid/f"facts_{cid}.json"
        data=read(path)
        changed=False
        for row in data["facts"]:
            if row.get("citation"):
                old=row.get("source_check") if checked(row) else None
                # Keep successful page checks across unrelated scene edits for one day.
                token=signature({k:v for k,v in row.items() if k!="source_check"})
                cache_path=cache_dir/(token+".json")
                cached=read(cache_path,{})
                entry=cached.get("entry",{})
                if (old and entry.get("token")==token and entry.get("check")==old and
                        0<=time.time()-entry["time"]<86400 and
                        hmac.compare_digest(cached.get("seal",""),hmac.new(key,canonical(entry),"sha256").hexdigest())):
                    records[row["id"]]=old["signature"]
                    continue
                try:
                    verify_source(row,pages)
                except (ValueError,OSError) as exc:
                    raise Blocked(f"{cid} {row['id']}: {exc}") from exc
                if old:
                    row["source_check"]=old
                else:
                    changed=True
                entry=dict(token=token,check=row["source_check"],time=time.time())
                write(cache_path,dict(entry=entry,seal=hmac.new(key,canonical(entry),"sha256").hexdigest()))
                records[row["id"]]=row["source_check"]["signature"]
        if changed:
            write(path,data)
    return records


def chapter_briefs(p, chapters, folder):
    """One pass over the spine. Keep the handoff bounded even if a chapter is very long."""
    spine=read(p/"storyboard_spine.json")
    anchor=spine["story_anchor"]
    packets, history=[], []
    for idx,chapter in enumerate(chapters):
        cid=chapter["chapter"]
        entry=spine["chapters"][idx]
        shots=chapter["shots"]
        folder_in=p/"work"/cid
        facts=read(folder_in/f"facts_{cid}.json")["facts"]
        following=chapters[idx+1]["shots"][0]["direction"] if idx+1<len(chapters) else {}
        path=folder/f"{cid}.md"
        lines=[f"# {cid}  {chapter['start']} to {chapter['end']} s",
               "Use only this handoff, the local script, timeline, facts, manifest and chapter module.",
               f"Local files live in work/{cid}/. Keep proof IDs, prepared captions and time boundaries.",
               "## Film"]
        for key in ("central_question","hook_promise","tone_palette","recurring_motifs"):
            lines.append(f"- {key} = {str(anchor.get(key,''))[:220]}")
        for key in ("arc_role","turn","payoff","handoff"):
            lines.append(f"- {key} = {entry[key][:260]}")
        lines.extend(["## Previous five beats",*history, "## Current chapter",
            f"- {len(shots)} shots. Checked {sum(checked(r) for r in facts)} of {len(facts)} facts externally.",
            "- Lead in with "+shots[0]["direction"].get("line","")[:200],
            "- Close on "+shots[-1]["direction"].get("line","")[-200:],
            "- Next narration "+following.get("line","")[:200],
            "- Hero takeaway "+next(s["direction"]["takeaway"] for s in shots if s["direction"].get("hero"))[:250],
            "- Run validate_chapter.py --strict-facts, then resume the production pipeline."])
        path.write_text("\n".join(lines)+"\n",encoding="utf8")
        packets.append(path)
        for sh in shots[-5:]:
            cues=[fx.get("id",fx.get("pick",{}).get("role")) for fx in sh.get("sfx",[])]
            history.append(f"- {sh['t']}s {sh.get('layout')} / {sh['direction']['focus']} / {sh['direction']['motion']} / {cues}"[:300])
        history=history[-5:]
    return packets


def quality(p, folder):
    qa=p/"qa"
    master=p/"timeline_master.json"
    run(["node",HERE/"qa_project.mjs",p/"index.html","--from-timeline",master,"--pacing",master,
         "--out-dir",qa],folder/"visual.log")
    report=qa/"qa_report.json"
    audit(p,report,True)
    movie,observations=read(master),read(report)
    review_motion(movie,observations,folder/"motion.json")
    verify_screens(p,movie,folder/"screens.json")
    require(observations["overview_tiles"]==len(movie["shots"]),"Missing overview shots")
    sheets=[qa/f"qa_sheet_{i+1}.jpg" for i in range((len(movie["shots"])+15)//16)]
    proof=[qa/f"proof-{int(pr['at']*1000+.5)}.png" for s in movie["shots"] for pr in s.get("proof",[]) if pr.get("ocr")]
    return [report,qa/"evidence_report.json",folder/"motion.json",folder/"screens.json",*sheets,*proof]


def assemble(p,folder):
    run([PY,HERE/"build_timeline.py","--project",p],folder/"compile.log")
    outputs=["timeline_master.json","timeline_master.js","chapters_registry.js","assets_registry.js",
             "facts_registry.js","facts_master.json","assets_manifest.json","audio_plan.json"]
    return [p/f for f in outputs]


def picture(p, draft, folder):
    target=draft/"picture.mp4"
    run(["node",HERE/"render_parallel.mjs",p/"index.html","--out",target,
         "--chunks-dir",p/"_chunks","--fps",24,"--chunk",18,"--workers",min(os.cpu_count() or 1,4),
         "--format","png","--crf",17,"--preset","fast","--canvas"],folder/"picture.log")
    return [target]

def mix_settings(project):
    """Read bounded, revision-tracked mix choices made for this production."""
    path=project/"mix_settings.json"
    settings=read(path) if path.exists() else {}
    require(isinstance(settings,dict) and not (set(settings)-{"sfx_trim_db","voice_depth"}),
            "Invalid mix settings")
    trim=settings.get("sfx_trim_db",0)
    depth=settings.get("voice_depth","normal")
    require(type(trim) in (int,float) and -6 <= trim <= 12, "SFX trim must be between -6 and 12 dB")
    require(depth in ("light","normal","deep"), "Invalid voice depth")
    return trim,depth


def sound(p, draft, voice, folder):
    # Preserve the authored mix across revisions and allow one bounded correction.
    trim,depth=mix_settings(p)
    for n in (1,2):
        args=[PY,HERE/"timeline_to_cues.py","--project",p,"--voice",voice,
              "--video",draft/"picture.mp4","--out-audio",draft/"draft.mp4",
              "--masking","--stems","--strict-verify","--dialogue","controlled",
              "--review-round",n,"--sfx-trim-db",trim,"--voice-depth",depth,"--run"]
        report=p/f"audio_round_{n}.json"
        if report.exists():
            report.replace(folder/f"previous_{uuid.uuid4().hex}.json")
        try:
            run(args,folder/f"mix{n}.log")
            verify_mix(p,draft,n)
            break
        except (Blocked,ValueError):
            if n==2 or not report.exists():
                raise
            axes=read(report)["axes"]
            if axes.get("speech",10)<8 and axes.get("audibility",0)>=8:
                trim=max(-6,trim-1.5)
            elif axes.get("speech",0)==10 and min(axes.get("audibility",10),axes.get("balance",10))<8:
                trim=min(12,trim+3)
            else:
                raise
    stems=list(draft.glob("draft_stem_*.wav"))
    require(stems,"Missing real-sfx role stems")
    stems.append(draft/"draft_sfx_track.wav")
    return [p/"audio_credits.json",p/"audio_critique.md",p/"real_sfx_cues.json",p/"audio_review.wav",report,
            draft/"draft.mp4",draft/"audio_verify.json",draft/"draft_resolved_cues.json",
            draft/"draft_masking.json",draft/"mix_review.json",draft/"draft_cue_report.md",*stems]


def verify_export(p,draft,folder):
    run([PY,HERE/"verify_mp4.py","--mp4",draft/"draft.mp4","--qa-report",p/"qa/qa_report.json",
         "--strict","--mobile","--samples",24,"--sheet",draft/"mobile.jpg",
         "--report",draft/"export.json"],folder/"export.log")
    return [draft/"mobile.jpg",draft/"export.json"]


def credits(p,draft,folder):
    run([PY,HERE/"generate_credits.py","--assets",p/"assets_manifest.json","--audio",p/"audio_credits.json",
         "--scan-dir",p,"--used-only","--out-md",draft/"CREDITS.md","--out-yt",draft/"credits.txt"],folder/"credits.log")
    return [draft/"CREDITS.md",draft/"credits.txt"]


def packet(p,draft,folder,rev):
    qa=read(p/"qa/qa_report.json")
    master=read(p/"timeline_master.json")
    files=[draft/k for k in ("draft.mp4","export.json","mobile.jpg","CREDITS.md","credits.txt",
                             "mix_review.json","draft_cue_report.md","audio_verify.json")]
    for f in (p/"audio_critique.md",p/"audio_review.wav",p/"qa/evidence_report.json",folder/"motion.json",folder/"screens.json"):
        files.append(Path(shutil.copyfile(f,draft/f.name)))
    chapters={}
    by_chapter={}
    for shot in master["shots"]:
        by_chapter.setdefault(shot["chapter"],[]).append(shot)
    for c in master["chapters"]:
        a,b,cid=c["start"],c["end"],c["chapter"]
        chapters[cid]=dict(start=a,end=b)
        context=draft/(cid+".json")
        write(context,dict(shots=by_chapter[cid],
                           facts=read(p/"work"/cid/f"facts_{cid}.json")["facts"],
                           evidence=read(p/"work"/cid/f"manifest_{cid}.json",{}).get("assets",[])))
        files.append(context)
    flags=list(qa["findings"])+read(folder/"motion.json")["warnings"]+read(draft/"mix_review.json")["warnings"]
    flags+=read(draft/"export.json")["motion_flags"]
    body=dict(revision=rev,chapters=chapters,files=filemap(draft,files),
              findings={f"note{i}":note for i,note in enumerate(flags)})
    write(draft/"review.json",body)
    write(draft/"notes.template.json",template(body))
    return [*files,draft/"review.json",draft/"notes.template.json"]


def approved(draft):
    request=read(draft/"review.json")
    trust=HOME/"reviewer.pub"
    signed=draft/"review.signed.json"
    require(trust.exists() and signed.exists(),f"UNVERIFIED. Independent viewing and listening required. See {draft/'review.json'}")
    verify(request,read(signed),load_pem_public_key(trust.read_bytes()))
    for name,h in request["files"].items():
        file = draft/("final.mp4" if draft.parent.name=="final" and name=="draft.mp4" else name)
        require(digest(file)==h,f"{name} changed since review")
    return digest(signed)


def check_records(p,ledger):
    require(ledger.records and [s["stage"] for s in ledger.records]==STAGES,
            "Incomplete production sequence")
    parent=ledger.rev
    observed={}
    for record in ledger.records:
        data=read(ledger.root/(record["stage"]+".json"))
        body=data["body"]
        require(body["parent"]==parent and body["stage"]==record["stage"] and
                ledger.mac(body)==record["seal"]==data["seal"],"Stage history changed")
        parent=record["seal"]
        require(all(observed.get(k,v)==v for k,v in body["files"].items()),"Conflicting stage outputs")
        observed.update(body["files"])
    require(filemap(p,[p/f for f in observed])==observed,"Artifacts changed after validation")
    require(revision(p)==ledger.rev,"Inputs changed during production. Resume with current revision.")


STAGES=["research","direction","compile","visual","picture","sound","export","credits","packet"]


def release(p,draft,ledger):
    review=approved(draft)
    check_records(p,ledger)
    audit(p,p/"qa/qa_report.json",True)
    root=p/"final"
    root.mkdir(exist_ok=True)
    dest=root/ledger.rev[:20]
    request=read(draft/"review.json")
    expected={("final.mp4" if name=="draft.mp4" else name):sha for name,sha in request["files"].items()}
    expected.update({"review.signed.json":review,"review.json":digest(draft/"review.json")})
    body=dict(revision=ledger.rev,stages=ledger.records,files=expected,
              evidence=read(draft/"evidence_report.json"),sound=read(draft/"mix_review.json"),
              picture=read(draft/"export.json"),status="APPROVED")
    receipt=dict(body=body,seal=ledger.mac(body))
    if not dest.exists():
        with tempfile.TemporaryDirectory(prefix=".publish-",dir=p/".production") as tmp:
            staging=Path(tmp)/"release"
            staging.mkdir()
            for name,h in expected.items():
                source=draft/("draft.mp4" if name=="final.mp4" else name)
                shutil.copyfile(source,staging/name)
                require(digest(staging/name)==h,"Release copy changed")
            write(staging/"production_report.json",receipt)
            staging.rename(dest)
    require(read(dest/"production_report.json")==receipt and
            all(digest(dest/k)==v for k,v in expected.items()),"Existing release differs. Preserve and investigate.")
    return dest/"final.mp4"


def execute(p,mode):
    require(mode in ("plan","prepare","draft","run"),"Invalid mode")
    chapters,voice=preflight(p)
    # Refresh source receipts before calculating the immutable input revision.
    key=machine_key()
    rev=revision(p)
    write(p/".production"/"progress.json",dict(stage="research",revision=rev))
    ledger=Ledger(p,rev,key)
    receipt=read(ledger.root/"research.json",{})
    if (not receipt or ledger.mac(receipt.get("body",{}))!=receipt.get("seal") or
            receipt["body"].get("parent")!=rev):
        records=research(p,chapters)
        rev=revision(p)
        ledger=Ledger(p,rev,key)
        write(ledger.root/"sources.json",records)
        ledger.step("research",lambda:[ledger.root/"sources.json"],reuse=False)
        # Source checks are scoped to this edition. Do not reuse them on edited input.
    else:
        def refresh():
            write(ledger.root/"sources.json",research(p,chapters))
            return [ledger.root/"sources.json"]
        ledger.step("research",refresh)
    folder=ledger.root
    draft=p/"drafts"/rev[:20]
    def direction():
        issues,_,facts,_=plan(p,chapters)
        if not issues:
            issues=editorial_plan(p,chapters,facts)
        require(not issues,"\n".join(issues[:15]))
        return chapter_briefs(p,chapters,folder)
    ledger.step("direction",direction)
    if mode=="plan":
        return "PLAN VERIFIED",folder
    ledger.step("compile",lambda:assemble(p,folder))
    ledger.step("visual",lambda:quality(p,folder))
    if mode=="prepare":
        return "VISUAL QA COMPLETE",folder
    draft.mkdir(exist_ok=True,parents=True)
    ledger.step("picture",lambda:picture(p,draft,folder))
    ledger.step("sound",lambda:sound(p,draft,voice,folder))
    ledger.step("export",lambda:verify_export(p,draft,folder))
    ledger.step("credits",lambda:credits(p,draft,folder))
    ledger.step("packet",lambda:packet(p,draft,folder,rev))
    if mode=="draft":
        return "DRAFT ONLY",draft/"review.json"
    write(p/".production"/"progress.json",dict(stage="independent_review",revision=rev))
    return "APPROVED",release(p,draft,ledger)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["plan","prepare","draft","run","status"])
    parser.add_argument("--project",required=True,type=Path)
    args=parser.parse_args()
    p=args.project.resolve(strict=True)
    require(p.is_dir() and p!=SKILL,"Expected project folder")
    state=p/".production"
    with exclusive(state):
        if args.mode=="status":
            snapshot=read(state/"last.json",{})
            if snapshot.get("status")=="APPROVED":
                rev=revision(p)
                release_path=p/"final"/rev[:20]
                data=read(release_path/"production_report.json",{})
                ledger=Ledger(p,rev,machine_key())
                require(data.get("seal")==ledger.mac(data.get("body",{})) and data["body"]["revision"]==rev,
                        "No signed release for current inputs")
                ledger.records=data["body"]["stages"]
                check_records(p,ledger)
                require(all(digest(release_path/name)==sha for name,sha in data["body"]["files"].items()),
                        "Release modified")
                approved(release_path)
                print("APPROVED",release_path/"final.mp4")
            else:
                raise Blocked(str(snapshot)[:1400] if snapshot else "No active run")
            return
        run_id=uuid.uuid4().hex
        def log(status,detail):
            result=dict(run=run_id,status=status,detail=str(detail)[:2000],time=time.time())
            write(state/"last.json",result)
            write(state/"runs"/(run_id+".json"),result)
        write(state/"progress.json",dict(stage="preflight"))
        log("RUNNING",args.mode)
        try:
            status,path=execute(p,args.mode)
        except (Exception,SystemExit) as e:
            failure=read(state/"progress.json")
            failure.update(detail=str(e)[:1600],chapters=sorted(set(re.findall(r"ch\d+",str(e))))[:12],
                           run=run_id,resume=args.mode)
            write(state/"repair.json",failure)
            log("BLOCKED",failure)
            raise
        log(status,path)
        print(status,path)


if __name__=="__main__":
    try:
        main()
    except (Blocked,ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as e:
        raise SystemExit(f"BLOCKED: {e}")
