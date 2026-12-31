"""Cross-check narration, chapter continuity, claims and creative intent before production."""
import json
import re
import unicodedata
from pathlib import Path

from fact_sources import checked, normalize


def tokens(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in text).split()


GENERIC = re.compile(r"\b(?:make it (?:interesting|engaging|dynamic)|choose a pleasing image|"
                     r"viewer understands the story|keep the flow going|good for the story|"
                     r"relevant to this story|add some motion|visual goes here|replace|placeholder|todo|tbd)\b", re.I)


def specific(s):
    return isinstance(s, str) and len(tokens(s)) >= 3 and not GENERIC.search(s)


def numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", unicodedata.normalize("NFKC", text).replace(",", "")))


def editorial_plan(root, chapters, facts, *, chapter_only=False):
    """Require complete script coverage even when a model never calls the fact extractor."""
    root = Path(root)
    spine = json.loads((root/"storyboard_spine.json").read_text(encoding="utf-8-sig"))
    script = (root/"input/script.txt").read_text(encoding="utf-8-sig")
    anchor = spine.get("story_anchor") or {}
    entries = spine.get("chapters", [])
    errors, lines, memory = [], [], []
    if not script.strip() or not all(specific(anchor.get(k)) for k in ("central_question","hook_promise","tone_palette")):
        errors.append("Complete the original script and the three story anchor fields")
    previous = None
    if chapter_only:
        idx = next((i for i,e in enumerate(entries) if e["chapter"]==chapters[0]["chapter"]), None)
        if idx is None:
            return ["Chapter is missing from the spine"]
        previous = entries[idx-1] if idx else None
        entries = entries[idx:idx+1]
    if [c["chapter"] for c in chapters] != [c["chapter"] for c in entries]:
        return ["Spine and chapter order differ"]
    if not chapter_only and abs(spine["duration"] - chapters[-1]["end"]) > .06:
        errors.append("Spine and timeline durations differ")
    prev, used = (previous["end"] if previous else 0), set()
    for c, entry in zip(chapters, entries):
        name = c["chapter"]
        if (not re.fullmatch(r"ch\d+", name) or abs(prev-c["start"])>.05 or
                any(abs(c[k]-entry[k])>.05 for k in ("start","end")) or c.get("mode","body") != entry.get("mode","body")):
            errors.append(f"{name}: resolve chapter boundaries/mode before production")
        prev = c["end"]
        for key in ("arc_role","turn","payoff","handoff"):
            if not specific(entry.get(key)):
                errors.append(f"{name}: missing specific {key} in spine")
        if previous and entry.get("from_previous") != previous["chapter"]:
            errors.append(f"{name}: name preceding chapter in from_previous")
        previous = entry
        folder = root/"work"/name
        local_ids = {r["id"] for r in json.loads((folder/f"facts_{name}.json").read_text(encoding="utf-8-sig"))["facts"]}
        segment = (folder/f"script_{name}.txt").read_text(encoding="utf-8-sig")
        lines.append(segment)
        if chapter_only and tokens(segment) and normalize(segment) not in normalize(script):
            errors.append(f"{name}: script slice does not occur in the original narration")
        passages = []
        for s in c["shots"]:
            d = s.get("direction") or {}
            pos = f"{name}@{s['t']}"
            line = d.get("line", "")
            passages.append(line)
            if not tokens(line) and not specific(d.get("nonverbal")):
                errors.append(f"{pos}: missing narration line or reason for nonverbal beat")
            for key in ("takeaway","visual","motion","connection","emotion","hierarchy"):
                if not specific(d.get(key)):
                    errors.append(f"{pos}: give a specific {key}")
            focus = d.get("focus")
            if not isinstance(focus,str) or not focus.strip() or GENERIC.search(focus):
                errors.append(f"{pos}: specify the lead image ID or exact visible text in focus")
            if d.get("movement") not in ("animate","hold"):
                errors.append(f"{pos}: choose animate or hold")
            if d.get("hero"):
                choices = d.get("alternatives", [])
                if not isinstance(choices, list):
                    choices = []
                if not any(specific(x) and normalize(x)!=normalize(d["visual"]) for x in choices) or not specific(d.get("choice")):
                    errors.append(f"{pos}: compare a different composition and explain the hero choice")
            mids = s.get("media_ids") or []
            if mids and not all(s.get("media_use",{}).get(mid) for mid in mids):
                errors.append(f"{pos}: missing reviewed use")
            look = (normalize(d.get("visual","")),normalize(d.get("motion","")))
            if any(look == old[0] or (mids and set(mids)==old[1] and s.get("layout")==old[2])
                   for old in memory[-5:]) and not specific(d.get("callback")):
                errors.append(f"{pos}: recent composition repeated without a meaningful callback")
            memory.append((look,set(mids),s.get("layout")))
            memory = memory[-5:]
            keys = {p["fact_id"] for p in s.get("proof",[])} | set(d.get("claims",[]))
            if not keys and not specific(d.get("nonclaim")):
                errors.append(f"{pos}: link claims or explain the question, opinion or transition")
            matched = set()
            for key in keys:
                if key not in local_ids:
                    errors.append(f"{pos}: unknown local claim {key}")
                    continue
                row = facts[key]
                used.add(key)
                quote = row.get("raw_quote","")
                if not quote or normalize(quote) not in normalize(segment):
                    errors.append(f"{pos}: {key} needs its exact quote in chapter script")
                if not (set(tokens(quote)) & set(tokens(line))) and not specific(d.get("callback")):
                    errors.append(f"{pos}: {key} unrelated to this line")
                if row.get("status") != "verified" or (not checked(row) and
                    (row.get("critical",True) is not False or not specific(row.get("basis")))):
                    errors.append(f"{pos}: verify {key} against a source or document a noncritical basis")
                if checked(row):
                    matched.update(numbers(str(row.get("display_value") or row.get("display") or row.get("value"))))
                    matched.update(numbers(row["citation"]["excerpt"]) & numbers(quote))
            missing = numbers(line)-matched
            if missing:
                errors.append(f"{pos}: narration numbers missing from checked claims {sorted(missing)}")
        if tokens(" ".join(passages)) != tokens(segment):
            errors.append(f"{name}: shot lines must cover the entire script slice once, in order")
        if not any(s.get("direction",{}).get("hero") for s in c["shots"]):
            errors.append(f"{name}: choose a key reveal and compare creative options")
    if not chapter_only and tokens(" ".join(lines)) != tokens(script):
        errors.append("Chapter scripts do not cover input/script.txt in order")
    if not chapter_only and not any(checked(facts[k]) for k in used):
        errors.append("No externally checked narrative claims")
    for key, row in facts.items():
        if row.get("critical", True) and key not in used:
            errors.append(f"Unassigned critical fact {key}")
    return errors
