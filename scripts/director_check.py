"""Mandatory shot decisions, source checks and sampled on-screen evidence."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re

from fact_sources import checked, check_url, normalize
from media_review import inspect_asset
from story_review import GENERIC, editorial_plan


def read(path, default=None):
    if default is not None and not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def prose(s):
    return (isinstance(s, str) and len(s.strip()) >= 8 and not GENERIC.search(s) and
            not re.search(r"\b(todo|tbd|placeholder|lorem ipsum|replace me)\b", s, re.I))


def check_scenes(ch, facts):
    errors, seen, last = [], set(), None
    beats = []
    for shot in ch["shots"]:
        a, b = shot["t"], shot["end"]
        at = f"{ch['chapter']} {a}s"
        d = shot.get("direction")
        if not isinstance(d, dict):
            errors.append(f"{at}: missing seven director decisions")
            continue
        for key in ("takeaway", "visual", "motion", "connection"):
            if not prose(d.get(key)):
                errors.append(f"{at}: specify {key}")
        if all(prose(d.get(k)) for k in ("takeaway", "visual", "motion", "connection")):
            pair = (normalize(d["takeaway"]), normalize(d["visual"]))
            if pair in seen or pair[0] == pair[1]:
                errors.append(f"{at}: repeated takeaway and visual. Explain what changes.")
            seen.add(pair)
            if last == (pair[1], normalize(d["motion"])) and not prose(d.get("callback")):
                errors.append(f"{at}: explain intentional visual callback or vary the composition")
            last = (pair[1], normalize(d["motion"]))
        ev = d.get("evidence") or {}
        role = ev.get("role") if isinstance(ev, dict) else None
        if role not in ("data", "document", "context", "illustration") or not prose(ev.get("why")):
            errors.append(f"{at}: explain how evidence supports or limits the narration")
        if role in ("document", "context") and not shot.get("media_ids"):
            errors.append(f"{at}: {role} requires reviewed media")
        proofs = shot.get("proof") or []
        if (role == "data" or shot.get("kind") in ("chart", "stat", "counter", "data")) and not proofs:
            errors.append(f"{at}: visible claims need timed proof")
        reading = d.get("reading") or {}
        try:
            ready, hold, words = reading["ready"], reading["hold"], reading["words"]
            if not (isinstance(words, int) and words >= 0 and a <= ready < b and
                    max(0.6, words / 3) <= hold <= b-ready + .001):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            errors.append(f"{at}: budget reading time after the reveal (3 words/s)")
            ready, hold = a, b-a
        for p in proofs:
            row = facts.get(p.get("fact_id"))
            if not row or row.get("status") != "verified" or not str(p.get("value") or "").strip():
                errors.append(f"{at}: name a verified fact and its visible value")
            elif normalize(row.get("display") or row.get("display_value") or row.get("value")) != normalize(p["value"]):
                errors.append(f"{at}: displayed value differs from {row['id']}. Use one row per displayed claim")
            elif row.get("citation") and not checked(row):
                errors.append(f"{at}: stale citation for {row['id']}. Run fact_sources.py")
            if not (ready <= p.get("at", -1) < min(b, ready + hold)):
                errors.append(f"{at}: check the claim during its reading hold")
        sound = d.get("sound") or {}
        mode = sound.get("mode") if isinstance(sound, dict) else None
        if mode not in ("accent", "bed", "pause") or not prose(sound.get("why")):
            errors.append(f"{at}: choose accent, bed or pause and explain it")
            continue
        cues = [fx.get("t", a) for fx in shot.get("sfx", [])]
        if any(not a <= t < b for t in cues):
            errors.append(f"{at}: put cross-cut sounds in bridge_sfx")
        cues += [fx["t"] for fx in ch.get("bridge_sfx", []) if a <= fx.get("t", -1) < b]
        beds = [fx for fx in ch.get("ambient", []) if fx.get("t", ch["start"]) < b and fx.get("end", ch["end"]) > a]
        if mode == "bed" and not beds:
            errors.append(f"{at}: no overlapping location bed")
        if mode != "accent" and cues or mode == "pause" and beds:
            errors.append(f"{at}: sound plan conflicts with effects or ambience")
        sync = sound.get("sync", [])
        if mode == "accent" and (not sync or not cues):
            errors.append(f"{at}: specify the visible beat and a matching accent")
        for t in sync:
            if mode != "accent" or not a <= t < b or not any(abs(t-u) <= .18 for u in cues):
                errors.append(f"{at}: no linked sound within 180ms of {t}s")
            beats.append({"t": t, "kind": "reveal", "strength": 1})
    return errors, beats


def check_sound(ch):
    hits = [(fx.get("t", s["t"]), fx.get("id", "")) for s in ch["shots"] for fx in s.get("sfx", [])]
    hits += [(fx.get("t", ch["start"]), fx.get("id", "")) for fx in ch.get("bridge_sfx", [])]
    errors = []
    if ch["end"] - ch["start"] >= 30 and not hits:
        errors.append("Chapter has no accents. Score the key visible actions.")
    hits.sort()
    for i, (t, _) in enumerate(hits):
        if i and t-hits[i-1][0] < .12:
            errors.append(f"Combine simultaneous accents at {t}s into layers")
    if sum(s.startswith("uisfx:") for _, s in hits) * 3 > len(hits):
        errors.append("UI sounds exceed one third of the accents. Choose location or object recordings.")
    for fx in ch.get("ambient", []):
        a, b = fx.get("t", ch["start"]), fx.get("end", ch["end"])
        if not ch["start"] <= a < b <= ch["end"] or fx.get("id", "").startswith("uisfx:"):
            errors.append("Use a real location bed within chapter bounds")
    if ch["end"]-ch["start"] >= 30 and not ch.get("ambient") and not prose(ch.get("no_ambience_reason")):
        errors.append("Plan a scene-specific bed or explain why music/voice alone fits this chapter")
    return errors


def plan(project, chapters, *, complete=True):
    errors, moments, claims, verified = [], [], set(), set()
    facts, media = {}, {}
    for ch in chapters:
        cid = ch["chapter"]
        folder = project/"work"/cid
        rows = read(folder/f"facts_{cid}.json", {}).get("facts", [])
        local = {r["id"]:r for r in rows}
        if len(local) != len(rows) or facts.keys() & local.keys():
            errors.append(f"{cid}: duplicate fact ID")
        facts.update(local)
        for asset in read(folder/f"manifest_{cid}.json", {}).get("assets", []):
            media[asset["id"]] = asset
        problems, events = check_scenes(ch, local)
        moments.extend(events)
        errors.extend(problems + [cid + ": " + e for e in check_sound(ch)])
        for shot in ch["shots"]:
            for p in shot.get("proof", []):
                key = p.get("fact_id")
                claims.add(key)
                if checked(local.get(key, {})):
                    verified.add(key)
    if complete:
        if not claims:
            errors.append("No registered displayed facts. A 0/0 evidence ratio cannot pass.")
        if claims and 5*len(verified) < 3*len(claims):
            errors.append(f"External facts {len(verified)}/{len(claims)} below 60%")
        for key in verified:
            try:
                check_url(facts[key]["citation"]["url"])
            except ValueError as e:
                errors.append(f"{key}: {e}")
    return errors, moments, facts, media


STATISTIC = re.compile(
    r"(?<!\d)(?:1[0-9]{3}|20[0-9]{2}|21[0-9]{2})(?!\d)|[$\u20b9\u20ac\u00a3]\s*\d|"
    r"\d\s*(?:%|\u00d7|crore|lakh|million|billion|trillion)|\d,\d{3}|^-?\d{2,}(?:\.\d+)?$"
)


def coverage(shots, facts, media, observations):
    """Count each equal-time sample once. Only approved material or attributed values count."""
    errors = []
    seconds, total = 0., 0.
    claimed, sourced, identities = set(), set(), {}
    for key, row in facts.items():
        identity = (normalize(row.get("raw_quote") or ""),normalize(row.get("display_value") or row.get("display") or row.get("value")),
                    normalize(row.get("label","")))
        identities[key] = identity
    samples = {round(o["t"], 6): o for o in observations if o.get("tag") == "coverage"}
    proof_frames = {round(o["t"], 6):o for o in observations if o.get("tag") == "proof"}
    hold_frames = {round(o["t"], 6):o for o in observations if o.get("tag") == "hold"}
    misses = []
    for shot in shots:
        a, b = shot["t"], shot["end"]
        if abs(a-total) > .05:
            errors.append(f"Non-contiguous coverage at {a}s")
        length = b-a
        if length <= 0:
            errors.append(f"Invalid shot at {a}s")
            continue
        n = math.ceil(length)
        total += length
        proofs = shot.get("proof", [])
        approved = set(shot.get("media_ids", [])) & media.keys()
        reading = shot["direction"]["reading"]
        focus = normalize(shot["direction"].get("focus",""))
        focus_seen = False
        registered = {normalize(p["value"]) for p in proofs}
        registered.update(normalize((facts[p["fact_id"]].get("citation") or {}).get("publisher","")) for p in proofs)
        def check_statistics(frame,when):
            # Include raw Canvas body text, but ignore transient counters outside the reading window.
            labels = {normalize(x) for k in ("foreground","body") for x in frame.get(k,[])}
            for label in labels - registered:
                if STATISTIC.search(label):
                    errors.append(f"{when}s: unregistered statistic {label!r}")

        # The full audit requires these samples even for shots with no proofs.
        if focus:
            for ratio in (.08, .5, .92):
                when = round(reading["ready"] + ratio*reading["hold"], 6)
                frame = hold_frames.get(when, {})
                check_statistics(frame,when)
                readable = {normalize(x) for x in frame.get("foreground", [])}
                visible = {normalize(x) for x in frame.get("media", [])}
                if focus not in readable | visible:
                    errors.append(f"{when}s: focus missing during reading hold")
                for proof in proofs:
                    row = facts[proof["fact_id"]]
                    if (normalize(proof["value"]) not in readable or
                            (checked(row) and normalize(row["citation"]["publisher"]) not in readable)):
                        errors.append(f"{when}s: keep {row['id']} and its attribution readable throughout the hold")
        for p in proofs:
            key = p["fact_id"]
            claimed.add(key)
            row = facts[key]
            if not checked(row):
                continue
            publisher = normalize(row["citation"]["publisher"])
            def present(o):
                labels = {normalize(x) for x in o.get("foreground", [])}
                return publisher in labels and normalize(p["value"]) in labels
            if not present(proof_frames.get(round(p["at"],6),{})):
                errors.append(f"{key}: show the source and value together at {p['at']}s")
            else:
                sourced.add(key)
        for i in range(n):
            t = round(a+(i+.5)*length/n, 6)
            obs = samples.get(t)
            if obs is None:
                errors.append(f"Missing coverage sample at {t}s")
                continue
            texts = {normalize(v) for v in obs.get("foreground", [])}
            supported = any(p["fact_id"] in sourced and normalize(p["value"]) in texts and
                            normalize(facts[p["fact_id"]]["citation"]["publisher"]) in texts for p in proofs)
            drawn = set(obs.get("prominent", [])) & approved
            if focus in texts or focus in {normalize(x) for x in obs.get("media", [])}:
                focus_seen = True
            if supported or drawn:
                seconds += length/n
            else:
                misses.append(t)
            if reading["ready"] <= t < reading["ready"]+reading["hold"]:
                check_statistics(obs,t)
        if focus and not focus_seen:
            errors.append(f"{a}s: focal element {focus!r} absent from composed picture")
    claimed = {identities[k] for k in claimed}
    sourced = {identities[k] for k in sourced}
    if not total or seconds + .0001 < .60 * total:
        errors.append(f"Sourced screen time {seconds:.1f}/{total:.1f}s below 60%")
    if not claimed:
        errors.append("No displayed claims in this film")
    if len(sourced)*5 < len(claimed)*3:
        errors.append("Fewer than 60% of distinct displayed facts visibly sourced")
    return dict(errors=errors, sourced_seconds=round(seconds, 3), total_seconds=round(total, 3),
                sourced_facts=len(sourced), displayed_facts=len(claimed), uncovered_samples=misses)


def inputs(project):
    digest = hashlib.sha256()
    for source in ("doc_engine.js", "story_motion.mjs", "qa_project.mjs"):
        digest.update(Path(__file__).with_name(source).read_bytes())
    for pattern in ("*.js", "index.html", "chapters/**/*.js", "timeline_master.json", "assets_manifest.json",
                    "audio_plan.json","bgm_map.json","input/*","storyboard_spine.json","work/*/script_*.txt",
                    "facts_master.json", "work/*/timeline_*.json", "work/*/facts_*.json", "work/*/manifest_*.json"):
        for f in sorted(project.glob(pattern)):
            digest.update(f.relative_to(project).as_posix().encode())
            if f.is_file():
                with f.open("rb") as stream:
                    for chunk in iter(lambda:stream.read(1024*1024), b""):
                        digest.update(chunk)
    return digest.hexdigest()


def audit(project, report, final=False):
    master = read(project/"timeline_master.json")
    chapters = [read(project/"work"/c["chapter"]/f"timeline_{c['chapter']}.json") for c in master["chapters"]]
    errors, _, facts, media = plan(project, chapters)
    if not errors:
        errors.extend(editorial_plan(project, chapters, facts))
    if master.get("scaffold"):
        errors.append("Starter project. Complete the plan and run build_timeline.py.")
    shots = master["shots"]
    fresh = [dict(s, chapter=c["chapter"], t=round(s["t"],3), end=round(s["end"],3))
             for c in chapters for s in c["shots"]]
    if shots != sorted(fresh, key=lambda s:s["t"]):
        errors.append("Timeline changed. Compile and run QA again.")
    registered = {r["id"]:r for r in read(project/"assets_manifest.json", {}).get("assets", [])}
    for shot in shots:
        for key in shot.get("media_ids", []):
            row = registered.get(key) or {}
            if row != media.get(key, row) or shot.get("media_use", {}).get(key) not in (row.get("review") or {}).get("uses", []):
                errors.append(f"{key}: missing or stale approved use")
            media[key] = row
    for k in {key for s in shots for key in s.get("media_ids", [])}:
        row = media[k]
        try:
            if row.get("provider") != "pexels":
                check_url(row.get("source_page", ""))
        except ValueError:
            errors.append(f"{k}: missing public source page")
        errors.extend(f"{k}: {e}" for e in inspect_asset(row, project/"assets"))
    qa = read(report)
    fingerprint = inputs(project)
    if (qa.get("errors") or qa.get("hard_readcheck_issues") or not qa.get("readcheck_active")
            or qa.get("sample_mode") != "tri" or qa.get("no_subtitles") or qa.get("manual")
            or Path(qa.get("target","")).resolve() != (project/"index.html").resolve()
            or qa.get("input_digest") != fingerprint):
        errors.append("Visual QA has unresolved errors")
    if abs(qa.get("duration", 0)-master["duration"]) > .05:
        errors.append("QA and timeline durations differ")
    if errors:
        raise SystemExit("\n".join(errors[:20]))
    result = coverage(shots, facts, media, qa["observed"])
    if abs(result["total_seconds"]-master["duration"]) > .1:
        result["errors"].append("Shot coverage must span the full movie")
    result["inputs"] = fingerprint
    result["qa_hash"] = hashlib.sha256(report.read_bytes()).hexdigest()
    output = report.with_name("evidence_report.json")
    if final:
        if not output.exists() or read(output) != result:
            raise SystemExit("Evidence or scene changed since visual QA. Rerun qa_project.mjs.")
    else:
        output.write_text(json.dumps(result, indent=2), encoding="utf8")
    print(f"Evidence: {result['sourced_seconds']}/{result['total_seconds']}s | "
          f"facts {result['sourced_facts']}/{result['displayed_facts']}")
    if result["errors"]:
        raise SystemExit("\n".join(result["errors"][:20]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", type=Path, required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--chapter")
    group.add_argument("--digest", action="store_true")
    group.add_argument("--qa-report", type=Path)
    p.add_argument("--final", action="store_true")
    args = p.parse_args()
    if args.digest:
        print(inputs(args.project))
    elif args.chapter:
        ch = read(args.project/"work"/args.chapter/f"timeline_{args.chapter}.json")
        errors, _, facts, _ = plan(args.project, [ch], complete=False)
        if not errors:
            errors.extend(editorial_plan(args.project, [ch], facts, chapter_only=True))
        if errors:
            raise SystemExit("\n".join(errors))
        print(f"{args.chapter}: seven decisions complete for {len(ch['shots'])} shots")
    else:
        audit(args.project, args.qa_report, args.final)


if __name__ == "__main__":
    main()
