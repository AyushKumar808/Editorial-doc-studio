#!/usr/bin/env python3
"""
1-Command Chapter Validator (`validate_chapter.py`).
Replaces 4-5 separate worker validation turns with one crisp PASS/FAIL pass:
  1. Checks `work/<ch>/timeline_<ch>.json` pacing & continuity (imports `check_pacing.py` SSOT)
  2. Cross-checks shot `media_ids[]` against `manifest_<ch>.json` / `assets_manifest.json`
  3. Cross-checks `sfx[]`, `bridge_sfx[]`, `ambient[]` against `library/catalog.json` (allows `pick:*` & `uisfx:*`)
  4. Checks `storyboard_spine.json` start/end/mode alignment + `facts_<ch>.json` `NEEDS_CHECK` count
  5. Fact-Lock Number Auditor (catches medium-model rounding like $245 -> $250 & duplicate bars!):
     - Verifies each `facts_<ch>.json` row's `value`/`display` matches its own verbatim `raw_quote`
     - Verifies every `FACTS.<id>` / `FACTS["<id>"]` in `chapters/<ch>.js` exists
     - Checks displayed numeric strings & `drawCounter` literal values in `chapters/<ch>.js` against
       `facts_<ch>.json` + chapter transcript slice (skipping layout coords, ticks & `// ok-math:` lines!)
     - Warns on consecutive duplicate `FACTS.<id>` / identical display strings across `drawIsoBar`/`drawCounter`
  6. Checks `chapters/<ch>.js` syntax (`node --check`), determinism (`Math.random`/`Date.now`),
     stray `/core/` imports, and live `ctx.filter = "...blur(` anti-pattern.
"""

import argparse
import json
import os
import re
import subprocess
import sys

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from check_pacing import check_chapter, resolve_mode

CATALOG_PATH = os.path.join(SKILL_ROOT, "library", "catalog.json")


def load_json_opt(path: str):
    if not path or not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def strip_js_comments(src: str) -> str:
    src = re.sub(r"/\*[\s\S]*?\*/", " ", src)
    src = re.sub(r"(?<!:)//[^\n]*", " ", src)
    return src


# Numeric helpers for Fact-Lock Number Auditor (catches $245 -> $250 rounding on medium models!)
_RAW_NUM_RE = re.compile(
    r"(?<![A-Za-z_])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?=$|[^A-Za-z0-9_]|(?:[KMBTL]|cr|crore|lakh|lac|x|×)(?![A-Za-z0-9_]))",
    re.I,
)
_FORMATTED_STAT_RE = re.compile(
    r"(?:[$₹€£]\s*(\d{1,3}(?:,\d{2,3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"|(\d{1,3}(?:,\d{2,3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?:%|×|x\b|cr\b|crore\b|lakh\b|lac\b|million\b|billion\b|trillion\b|T\b|L\b|B\b|M\b|K\b|k\b)"
    r"|(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?))",
    re.I,
)
_STRING_LIT_RE = re.compile(r"""(['"`])((?:\\.|(?!\1).)*)\1""")
_COUNTER_LIT_RE = re.compile(r"\bdrawCounter\s*\(\s*[^,]+,\s*(-?\d+(?:\.\d+)?)\s*,")
_FACT_REF_DOT_RE = re.compile(r"\bFACTS\s*\.\s*([a-zA-Z_][a-zA-Z0-9_]*)")
_FACT_REF_BRK_RE = re.compile(r"""\bFACTS\s*\[\s*['"]([^'"]+)['"]\s*\]""")


def _norm_num(raw: str | float | int) -> str | None:
    try:
        v = float(str(raw).replace(",", "").strip())
    except ValueError:
        return None
    if v == int(v):
        return str(int(v))
    return f"{v:.6f}".rstrip("0").rstrip(".")


def _extract_all_numbers(text: str) -> set[str]:
    out = set()
    for m in _RAW_NUM_RE.finditer(text or ""):
        n = _norm_num(m.group(1))
        if n is not None:
            out.add(n)
    return out


def _closest_numbers(target_s: str, allowed: set[str], limit: int = 3) -> str:
    try:
        tv = float(target_s)
    except ValueError:
        return ""
    ranked = []
    for a in allowed:
        try:
            av = float(a)
        except ValueError:
            continue
        if abs(av - tv) <= max(15.0, abs(tv) * 0.25):
            ranked.append((abs(av - tv), a))
    ranked.sort(key=lambda x: x[0])
    return ", ".join(x[1] for x in ranked[:limit])


def audit_facts_and_numbers(proj: str, ch_id: str, st: float, en: float, facts_data: dict | None, js_path: str | None) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    fact_rows = (facts_data or {}).get("facts") or []
    known_fact_ids = set()
    allowed_nums = set()

    # Load chapter transcript numbers as secondary grounded source
    words_data = load_json_opt(os.path.join(proj, "words.json")) or {}
    for seg in words_data.get("segments") or []:
        s0, s1 = float(seg.get("start", 0.0)), float(seg.get("end", 0.0))
        if s1 < st or s0 > en:
            continue
        allowed_nums.update(_extract_all_numbers(seg.get("text") or ""))

    # Validate each fact row's structured JSON (value/display) against its OWN verbatim raw_quote!
    for row in fact_rows:
        fid = (row.get("id") or "").strip()
        if fid:
            known_fact_ids.add(fid)
        quote_nums = _extract_all_numbers(row.get("raw_quote") or "")
        allowed_nums.update(quote_nums)
        is_derived = bool(row.get("derived"))
        disp = str(row.get("display") if row.get("display") not in (None, "") else (row.get("display_value") or "")).strip()
        val = row.get("value")
        if is_derived:
            if val is not None:
                nv = _norm_num(val)
                if nv is not None:
                    allowed_nums.add(nv)
            allowed_nums.update(_extract_all_numbers(disp))
            continue
        if quote_nums:
            if val is not None:
                nv = _norm_num(val)
                if nv is not None and nv not in quote_nums:
                    errs.append(f"[FACT_JSON_MISMATCH] {fid or '?'} value={val} not in raw_quote '{(row.get('raw_quote') or '')[:70]}'")
            for dn in _extract_all_numbers(disp):
                if dn not in quote_nums:
                    errs.append(f"[FACT_JSON_MISMATCH] {fid or '?'} display='{disp}' ({dn}) not in raw_quote '{(row.get('raw_quote') or '')[:70]}'")
        else:
            if val is not None:
                nv = _norm_num(val)
                if nv is not None:
                    allowed_nums.add(nv)
            allowed_nums.update(_extract_all_numbers(disp))

    # Include facts_master.json IDs (for intentional FACTS.<id> callbacks to Ch00 stats!)
    # Do NOT widen allowed_nums with unrelated chapters' raw numbers (keeps rounding detection tight!).
    fm = load_json_opt(os.path.join(proj, "facts_master.json")) or {}
    for row in fm.get("facts") or []:
        fid = (row.get("id") or "").strip()
        if fid:
            known_fact_ids.add(fid)

    if not js_path or not os.path.exists(js_path):
        return errs, warns

    with open(js_path, "r", encoding="utf-8-sig") as f:
        raw_lines = f.read().splitlines()

    # Check FACTS.<id> references exist!
    all_code = strip_js_comments("\n".join(raw_lines))
    referenced_fact_ids = []
    for m in _FACT_REF_DOT_RE.finditer(all_code):
        referenced_fact_ids.append(m.group(1))
    for m in _FACT_REF_BRK_RE.finditer(all_code):
        referenced_fact_ids.append(m.group(1))
    missing_fids = sorted({fid for fid in referenced_fact_ids if fid not in known_fact_ids})
    if missing_fids:
        errs.append(f"[UNKNOWN_FACT] {os.path.basename(js_path)} references missing FACTS key(s): {', '.join(missing_fids)}")

    # Audit displayed numeric literals & drawCounter numeric args (only if chapter has grounded numbers!)
    if allowed_nums:
        prev_fact_sig = None
        for lineno, raw_ln in enumerate(raw_lines, 1):
            if "ok-math" in raw_ln.lower():
                continue
            clean = strip_js_comments(raw_ln).strip()
            if not clean or clean.startswith("import "):
                continue
            if re.search(r"\b(?:xTicks|yTicks|xMin|xMax|yMin|yMax)\b", clean):
                continue

            # Consecutive duplicate FACTS key warning on bars/counters (classic medium-model copy-paste!)
            if re.search(r"\b(?:drawIsoBar|drawCounter)\s*\(", clean):
                fkeys = _FACT_REF_DOT_RE.findall(clean) + _FACT_REF_BRK_RE.findall(clean)
                if fkeys:
                    sig = fkeys[0]
                    if prev_fact_sig == sig:
                        warns.append(f"[DUP_FACT] {os.path.basename(js_path)}:{lineno} reuses FACTS.{sig} on consecutive bar/counter — verify no copy-paste!")
                    prev_fact_sig = sig

            # Check drawCounter literal numeric value
            for cm in _COUNTER_LIT_RE.finditer(clean):
                nv = _norm_num(cm.group(1))
                if nv is not None and nv not in ("0", "1") and nv not in allowed_nums:
                    hint = _closest_numbers(nv, allowed_nums)
                    errs.append(
                        f"[NUMBER_MISMATCH] {os.path.basename(js_path)}:{lineno} drawCounter literal '{nv}' not in script/facts"
                        + (f" (closest: {hint})" if hint else "")
                    )

            # Check formatted stat strings ("$250", "₹43.3L", "245%", "15,371", "5.4×")
            for sm in _STRING_LIT_RE.finditer(clean):
                lit = sm.group(2)
                if re.search(r"(?:px|rgba?|#[0-9a-f]{3,8}|^\./|^/skill/|https?://)", lit, re.I):
                    continue
                for fm_num in _FORMATTED_STAT_RE.finditer(lit):
                    raw_n = fm_num.group(1) or fm_num.group(2) or fm_num.group(3)
                    nv = _norm_num(raw_n)
                    if nv is not None and nv not in allowed_nums:
                        hint = _closest_numbers(nv, allowed_nums)
                        errs.append(
                            f"[NUMBER_MISMATCH] {os.path.basename(js_path)}:{lineno} displays '{lit[:36]}' ({nv}) — NOT in script/facts!"
                            + (f" (closest: {hint})" if hint else "")
                        )
    return errs, warns


def find_chapter_js(proj: str, ch_id: str, explicit: str | None) -> str | None:
    if explicit:
        return explicit if os.path.exists(explicit) else None
    cdir = os.path.join(proj, "chapters")
    if not os.path.isdir(cdir):
        return None
    exact = os.path.join(cdir, f"{ch_id}.js")
    if os.path.exists(exact):
        return exact
    # Match starter convention like ch00_intro.js for ch00
    matches = sorted(fn for fn in os.listdir(cdir) if fn.startswith(f"{ch_id}_") and fn.endswith(".js"))
    return os.path.join(cdir, matches[0]) if matches else None


def main():
    p = argparse.ArgumentParser(description="Single-pass validator for one chapter worker output")
    p.add_argument("--project", required=True)
    p.add_argument("--chapter", required=True)
    p.add_argument("--js", help="Optional explicit path to chapters/<ch>.js")
    p.add_argument("--skip-js", action="store_true")
    p.add_argument("--strict-facts", action="store_true", help="Fail if any facts_<ch>.json row is still NEEDS_CHECK")
    p.add_argument("--strict-mood", action="store_true", help="Fail on [MOOD_CLASH] between shot.mood and SFX avoid_moods")
    args = p.parse_args()

    proj = os.path.abspath(args.project)
    ch_id = args.chapter.strip()
    work_dir = os.path.join(proj, "work", ch_id)
    tl_path = os.path.join(work_dir, f"timeline_{ch_id}.json")
    errs: list[str] = []
    warns: list[str] = []

    tl = load_json_opt(tl_path)
    if not tl:
        raise SystemExit(f"FAIL [{ch_id}]: Missing {tl_path}")

    st = float(tl["start"])
    en = float(tl["end"])
    shots = tl.get("shots") or []
    bridge_sfx = tl.get("bridge_sfx") or []
    ambient = tl.get("ambient") or []
    mode, defaulted = resolve_mode(tl.get("mode"), st, None)
    if defaulted:
        warns.append(f"[{ch_id}] omitted 'mode' -> defaulted to 'body'")

    # 1. Spine alignment check & genre mode
    spine = load_json_opt(os.path.join(proj, "storyboard_spine.json")) or {}
    genre = str(spine.get("genre") or "documentary").strip().lower()
    sp_ent = next((c for c in (spine.get("chapters") or []) if c.get("chapter") == ch_id), None)
    if sp_ent:
        if abs(float(sp_ent["start"]) - st) > 0.25 or abs(float(sp_ent["end"]) - en) > 0.25:
            warns.append(f"Spine range mismatch: spine {sp_ent['start']}-{sp_ent['end']}s vs timeline {st}-{en}s")
        sp_mode = (sp_ent.get("mode") or "").lower()
        if sp_mode in ("hook", "body") and sp_mode != mode:
            errs.append(f"Spine mode mismatch: spine='{sp_mode}' vs timeline='{mode}'")

    # 2. Pacing & continuity check (SSOT from check_pacing.py)
    errs.extend(check_chapter(ch_id, st, en, shots, bridge_sfx, mode))

    # 3. Media IDs & SFX existence check
    known_media = set()
    for mp in (os.path.join(work_dir, f"manifest_{ch_id}.json"), os.path.join(proj, "assets_manifest.json")):
        md = load_json_opt(mp) or {}
        for a in md.get("assets") or []:
            if a.get("id"):
                known_media.add(a["id"])
    assets_dir = os.path.join(proj, "assets")
    disk_media = set()
    if os.path.isdir(assets_dir):
        for fn in os.listdir(assets_dir):
            disk_media.add(os.path.splitext(fn)[0])

    missing_media = []
    bad_shots = []
    for sh in shots:
        s0, s1 = float(sh.get("t", 0.0)), float(sh.get("end", 0.0))
        if s1 <= s0:
            bad_shots.append(f"t={s0}..{s1}")
        for mid in sh.get("media_ids") or []:
            if mid not in known_media:
                if mid in disk_media:
                    warns.append(f"Media '{mid}' exists on disk in assets/ but is missing from manifest_{ch_id}.json")
                else:
                    missing_media.append(mid)
    if bad_shots:
        errs.append(f"Invalid shot range (end <= t): {', '.join(bad_shots[:4])}")
    if missing_media:
        errs.append(f"Missing media_ids (not in manifest or assets/): {', '.join(sorted(set(missing_media)))}")

    cat = load_json_opt(CATALOG_PATH) or {}
    db_sfx = {}
    sfx_meta = {}
    for s in cat.get("sfx") or []:
        fp = os.path.join(SKILL_ROOT, s.get("file", ""))
        db_sfx[s["id"]] = os.path.exists(fp)
        sfx_meta[s["id"]] = s

    missing_sfx = []
    oof_sfx = []
    def _mood_set(raw_mood) -> set[str]:
        if isinstance(raw_mood, str):
            return {raw_mood.strip().lower()} if raw_mood.strip() else set()
        if isinstance(raw_mood, list):
            return {str(m).strip().lower() for m in raw_mood if str(m).strip()}
        return set()

    def _mood_at_time(ts_val: float) -> set[str]:
        for sh in shots:
            t0 = float(sh.get("t", st))
            t1 = float(sh.get("end", t0))
            if t0 - 0.15 <= ts_val <= t1 + 0.15:
                m = _mood_set(sh.get("mood"))
                if m:
                    return m
        # Fallback to nearest shot with mood metadata
        best_m, best_d = set(), 9999.0
        for sh in shots:
            m = _mood_set(sh.get("mood"))
            if not m:
                continue
            mid = 0.5 * (float(sh.get("t", st)) + float(sh.get("end", st)))
            d = abs(mid - ts_val)
            if d < best_d:
                best_m, best_d = m, d
        return best_m

    all_audio_entries = []
    for sh in shots:
        shot_moods = _mood_set(sh.get("mood"))
        sh_t = float(sh.get("t", st))
        for s in sh.get("sfx") or []:
            all_audio_entries.append((float(s.get("t", sh_t)), s, shot_moods, sh_t))
    for s in bridge_sfx + ambient:
        ts_val = float(s.get("t", st))
        all_audio_entries.append((ts_val, s, _mood_at_time(ts_val), ts_val))

    for ts, s, shot_moods, sh_t in all_audio_entries:
        if ts < st - 2.0 or ts > en + 2.0:
            oof_sfx.append(f"{s.get('id') or s.get('file') or 'pick'}@{ts:.1f}s")
        sid = (s.get("id") or "").strip()
        sfile = (s.get("file") or "").strip()
        if sid.startswith("uisfx:"):
            if genre != "ui_tutorial":
                errs.append(
                    f"[UISFX_BANNED] '{sid}' at {ts:.2f}s is blocked in genre='{genre}' — "
                    f"use real recorded foley from library/sfx/ or fetch via fetch_openverse_sfx.py"
                )
            continue
        if s.get("pick") or sid.startswith("pick:"):
            continue
        if sfile:
            import hashlib
            norm_f = os.path.normpath(sfile.replace("\\", "/")).replace("\\", "/")
            if os.path.isabs(sfile) or ".." in sfile.replace("\\", "/").split("/") or not norm_f.startswith("assets/sfx/"):
                errs.append(f"[LOCAL_SFX_BAD_PATH] '{sfile}' at {ts:.2f}s must be relative under assets/sfx/")
                continue
            abs_sfx = os.path.realpath(os.path.join(proj, norm_f))
            sfx_root = os.path.realpath(os.path.join(proj, "assets", "sfx"))
            if not abs_sfx.startswith(sfx_root + os.sep) or not os.path.isfile(abs_sfx):
                errs.append(f"[LOCAL_SFX_MISSING] '{norm_f}' not found inside project assets/sfx/")
                continue
            rec_path = os.path.splitext(abs_sfx)[0] + ".receipt.json"
            rec = load_json_opt(rec_path)
            if not rec or rec.get("kind") != "sfx":
                errs.append(f"[LOCAL_SFX_NO_RECEIPT] '{norm_f}' needs sibling {os.path.basename(rec_path)} with kind='sfx', sha256, license, source_page")
                continue
            actual_sha = hashlib.sha256(open(abs_sfx, "rb").read()).hexdigest()
            if rec.get("sha256") != actual_sha:
                errs.append(f"[LOCAL_SFX_HASH] '{norm_f}' sha256 mismatch vs receipt")
                continue
            lic = str(rec.get("license") or "").strip()
            src_page = str(rec.get("source_page") or "").strip()
            if not lic or not src_page.startswith("https://") or re.search(r"(?:\bnc\b|\bnd\b|non-?commercial|no-?deriv|unknown|copyrighted)", lic, re.I):
                errs.append(f"[LOCAL_SFX_LICENSE] '{norm_f}' has missing/unsafe license ({lic!r}) or non-https source_page")
                continue
            if shot_moods:
                avoid = {str(m).strip().lower() for m in (rec.get("avoid_moods") or [])}
                clash = sorted(shot_moods & avoid)
                if clash:
                    msg = f"[MOOD_CLASH] shot@{sh_t:.2f}s (mood={','.join(sorted(shot_moods))}) uses local '{norm_f}' (avoid_moods={','.join(sorted(avoid))})"
                    (errs if args.strict_mood else warns).append(msg)
            continue
        if not sid:
            errs.append(f"SFX entry at {ts:.2f}s has neither 'id', 'file', nor 'pick'")
        elif sid not in db_sfx:
            missing_sfx.append(sid)
        elif not db_sfx[sid]:
            errs.append(f"DB SFX '{sid}' file missing on disk!")
        elif shot_moods:
            avoid = {str(m).strip().lower() for m in (sfx_meta[sid].get("avoid_moods") or [])}
            clash = sorted(shot_moods & avoid)
            if clash:
                msg = (
                    f"[MOOD_CLASH] shot@{sh_t:.2f}s (mood={','.join(sorted(shot_moods))}) uses '{sid}' "
                    f"(avoid_moods={','.join(sorted(avoid))})"
                )
                (errs if args.strict_mood else warns).append(msg)
    if missing_sfx:
        errs.append(f"Unknown SFX IDs (not in library/catalog.json): {', '.join(sorted(set(missing_sfx)))}")
    if oof_sfx:
        warns.append(f"SFX timestamp outside chapter [{st:.1f}-{en:.1f}s]: {', '.join(oof_sfx[:5])}")

    # 4. Facts check
    facts_data = load_json_opt(os.path.join(work_dir, f"facts_{ch_id}.json"))
    if args.strict_facts and not facts_data:
        errs.append(f"Missing fact file for {ch_id}")
    if facts_data:
        rows = facts_data.get("facts") or []
        nc = sum(1 for r in rows if str(r.get("status", "")).lower() != "verified")
        if nc:
            msg = f"facts_{ch_id}.json has {nc}/{len(rows)} NEEDS_CHECK item(s)"
            (errs if args.strict_facts else warns).append(msg)

    # 5. Chapter JS checks + Fact-Lock Number Auditor
    js_path = None
    if not args.skip_js:
        js_path = find_chapter_js(proj, ch_id, args.js)
        if not js_path:
            errs.append(f"Missing chapter JS (expected chapters/{ch_id}.js or chapters/{ch_id}_*.js)")
        else:
            chk = subprocess.run(["node", "--check", js_path], capture_output=True, text=True)
            if chk.returncode != 0:
                errs.append(f"JS syntax error in {os.path.basename(js_path)}: {(chk.stderr or chk.stdout).strip()[:180]}")
            with open(js_path, "r", encoding="utf-8-sig") as f:
                code = strip_js_comments(f.read())
            if not re.search(r"\bexport\s+(?:async\s+)?function\b|\bexport\s+const\b|\bexport\s+default\b", code):
                errs.append(f"{os.path.basename(js_path)} has no exported chapter draw function")
            if re.search(r"\bMath\.random\s*\(|\bDate\.now\s*\(", code):
                errs.append(f"{os.path.basename(js_path)} uses non-deterministic Math.random() / Date.now()")
            if re.search(r"""['"]/core/""", code):
                errs.append(f"{os.path.basename(js_path)} contains forbidden legacy /core/ import")
            if re.search(r"\.filter\s*=\s*['\"`][^'\"`]*blur\(", code):
                warns.append(f"{os.path.basename(js_path)} uses live ctx.filter blur() — prefer getBlurredImage() / drawRackFocus()")

    f_errs, f_warns = audit_facts_and_numbers(proj, ch_id, st, en, facts_data, js_path)
    errs.extend(f_errs)
    warns.extend(f_warns)

    for w in warns:
        print(f"  [WARN] {w}")
    if errs:
        print(f"CHAPTER FAIL [{ch_id}] ({len(errs)} issues):")
        for e in errs:
            print(f"  ✕ {e}")
        raise SystemExit(1)
    print(f"CHAPTER PASS [{ch_id}] (warnings={len(warns)}) — ready for Main Director merge!")


if __name__ == "__main__":
    main()
