"""Production checks performed on actual rendered or measured material."""
import base64
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from director_check import read
from story_review import specific
from release_review import digest


def validate_score(score,duration):
    if abs(float(score["duration"])-duration)>.1:
        raise ValueError("Score duration differs from narration")
    tracks=score.get("bgm_tracks",[])
    if not tracks and not specific(score.get("no_music_reason")):
        raise ValueError("Plan the music arc or explain the absence of music")
    if not -24 <= float(score.get("duck_db",-10.5)) <= 0 or score.get("crossfade",2)<0:
        raise ValueError("Invalid music envelope")
    catalogue=read(Path(__file__).resolve().parents[1]/"library/catalog.json")
    known={row["id"] for row in catalogue["bgm"]}
    for track in tracks:
        if (not track["file"].startswith("db:") or track["file"][3:] not in known or
            not 0<=track["start"]<track["end"]<=duration+.1 or track.get("gain",1)<=0):
            raise ValueError(f"Check the licensed music excerpt {track['file']}")


def review_motion(master,qa,output):
    warnings=[]
    rows=[]
    obs=iter(qa["observed"])
    frame=next(obs,None)
    for shot in master["shots"]:
        a,b=shot["t"],shot["end"]
        points={}
        while frame is not None and frame["t"]<b:
            if frame["t"]>=a:
                points[frame["t"]]=frame
            frame=next(obs,None)
        times=sorted(points)
        if len(times)<3:
            raise ValueError(f"{a}s: missing motion samples")
        frames=np.stack([np.frombuffer(base64.b64decode(points[t]["green64x30"]),np.uint8) for t in times]).astype(float)
        deltas=np.abs(frames[1:]-frames[:-1]).mean(axis=1)
        motion=float(deltas.max())
        d=shot["direction"]
        if d["movement"]=="animate" and motion < .12:
            raise ValueError(f"{a}s: planned animation is static. Verify movement or direct a hold")
        if motion > 65:
            warnings.append(f"{a}s: inspect high contrast transition")
        window=d["reading"]
        counts=[sum(len(text.split()) for text in o["foreground"]) for t,o in points.items()
                if window["ready"]<=t<window["ready"]+window["hold"]]
        if not counts:
            raise ValueError(f"{a}s: no reading sample")
        if max(counts)>window["words"]+3:
            warnings.append(f"{a}s: measured {max(counts)} foreground words, budgeted {window['words']}")
        rows.append(dict(at=a,change=round(motion,3),samples=len(times),words=max(counts)))
    output.write_text(json.dumps(dict(shots=rows,warnings=warnings),indent=2),encoding="utf8")


def ocr_matches(proof,values):
    def clean(text):
        return re.sub(r"[\s,]","",str(text).casefold()).replace("−","-")
    display=clean(proof["value"])
    expected=clean(proof.get("ocr_value",display))
    # Permit a literal source cell without the callout's separately verified unit.
    numbers=lambda text: re.findall(r"-?\d+(?:\.\d+)?",text)
    if expected!=display and (not numbers(display) or numbers(expected)!=numbers(display)):
        raise ValueError("OCR value and displayed figure disagree")
    if not expected:
        raise ValueError("Missing OCR value")
    pattern=r"(?<![\d.\-])"+re.escape(expected)+r"(?![\d.])"
    return any(re.search(pattern,clean(s)) for s in values)


def verify_screens(p,master,output):
    """OCR only screenshot proof crops. All coordinates refer to the composed 1080p frame."""
    ocr=None
    results=[]
    for shot in master["shots"]:
        requests=[pr for pr in shot.get("proof",[]) if pr.get("ocr")]
        if shot["kind"]=="screenshot" and not requests:
            raise ValueError(f"{shot['t']}s: screenshot needs OCR proof")
        for pr in requests:
            if ocr is None:
                from rapidocr_onnxruntime import RapidOCR
                ocr=RapidOCR()
            rect=pr["ocr"]
            x,y,w,h=rect
            if min(rect)<0 or not w*h or x+w>1920 or y+h>930:
                raise ValueError("Invalid evidence region")
            file=p/"qa"/f"proof-{int(pr['at']*1000+.5)}.png"
            with Image.open(file) as im:
                crop=im.crop((x,y,x+w,y+h)).convert("RGB")
                text,_=ocr(np.asarray(crop)[:,:,::-1].copy())
            values=[r[1] for r in (text or []) if r[2]>=.6]
            if not ocr_matches(pr,values):
                raise ValueError(f"{pr['at']}s: unreadable or mismatched screenshot fact {pr['fact_id']}")
            results.append(dict(at=pr["at"],fact_id=pr["fact_id"],frame=digest(file)))
    output.write_text(json.dumps(results),encoding="utf8")


def verify_mix(project,draft,edition):
    sheet=read(draft/"draft_resolved_cues.json")
    report=read(draft/"audio_verify.json")
    critique=read(project/f"audio_round_{edition}.json")
    masking=read(draft/"draft_masking.json")
    plan=read(project/"audio_plan.json")
    axes=critique["axes"]
    targets=("speech","sync","coverage","audibility","variety","headroom","loudness","mono","low_end")
    weak=[k for k in targets if not isinstance(axes.get(k),(int,float)) or not 8<=axes[k]<=10]
    if weak:
        raise ValueError("Missing or weak measured mix axes: "+", ".join(weak))
    if not (sheet["flags"]["voice_safe"] and sheet["voice_key"] and sheet.get("masking")
            and masking["summary"]["n"]>0 and masking["cues"]):
        raise ValueError("Actual speech key and masking measurements required")
    rows=report["rows"]
    cues=[c for c in sheet["cues"] if not c.get("bed")]
    if (report["bad"] or report["mono"]["bad"] or len(rows)!=len(cues)
            or any(r.get("present") is not True for r in rows) or not any(r.get("judged") for r in rows)):
        raise ValueError("Missing, unmeasured, mistimed or phase-sensitive effects")
    accents=[c for c in cues if c.get("role")!="ambience" and not c.get("_layer")]
    if not accents or sum(c["source"]=="uisfx" for c in accents)*3>len(accents):
        raise ValueError("Check resolved UI vs location/foley balance")
    for event in plan["picture_moments"]:
        if not any(abs(c["t"]-event["t"])<=.18 for c in accents):
            raise ValueError(f"Missing resolved picture cue at {event['t']}")
    # Resolve by recording, so pitch variants and automatic picks cannot hide repeated files.
    seen={}
    warnings=[]
    for effect in sorted(accents,key=lambda c:c["t"]):
        path=Path(effect["file"])
        if not path.is_file():
            raise ValueError(f"Missing resolved recording {path.name}")
        key=effect.get("source_file") or str(path)
        t=effect["t"]
        past=[x for x in seen.get(key,[]) if t-x<30]
        if len(past)>=2:
            warnings.append(f"{t}s: review repeated recording {path.name}")
        seen[key]=past+[t]
    if axes.get("pacing",0)<8:
        warnings.append("Inspect generic pacing flags against intentional pauses and actual dialogue")
    count=masking["summary"]["classes"]["masked"]
    if count:
        warnings.append(f"Listen to {count} masked events in the encoded mix")
    result=dict(axes=axes,events=len(rows),judged=sum(bool(r.get("judged")) for r in rows),
                distinct=len(seen),warnings=warnings)
    (draft/"mix_review.json").write_text(json.dumps(result,indent=2),encoding="utf8")
