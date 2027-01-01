#!/usr/bin/env python3
"""
Unified Single-Source-of-Truth Timeline & Shared-File Merger (`build_timeline.py`).
Safely merges isolated chunk worker outputs (`work/chXX/*.json`) into global master files
so ZERO child agents ever race/overwrite shared JSONs AND animation/flash/shake/SFX
NEVER drift by even 1 millisecond!

Reads inside `<project>/`:
  - bgm_map.json                     (global continuous BGM arc)
  - work/chXX/timeline_chXX.json     (per-chapter shots, cuts, shakes, SFX)
  - work/chXX/facts_chXX.json        (optional per-chapter fact sheets)
  - work/chXX/manifest_chXX.json     (optional per-chapter verified image manifests)

Writes inside `<project>/`:
  - timeline_master.json             (merged shots + chapters + boundary report)
  - timeline_master.js               (exports CUT_TIMES, HIT_TIMES, CHAPTERS for index.html)
  - chapters_registry.js             (auto-imports chapters/chXX*.js with aliased draw fns)
  - assets_registry.js               (used-only verified ASSET_FILES for index.html)
  - facts_registry.js                (read-only FACTS map from facts_chXX.json -> zero rounding!)
  - audio_plan.json                  (global continuous BGM + ALL merged SFX hits)
  - audio_credits.json               (auto-emitted from local PC DB for used BGM IDs)
  - facts_master.json                (merged if any facts_chXX.json exist)
  - assets_manifest.json             (deduplicated merge if any manifest_chXX.json exist)
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REAL_SFX_EXTRAS = (
    "pick", "role", "anchor", "gain_db", "pack",
    "fade_in", "fade_out", "fade_curve", "loop_to", "fit_dur",
    "pitch", "reverse", "lowpass", "highpass", "pan", "mono",
    "layers", "bed", "keep_level", "label",
)


ALLOWED_SFX_KEYS = {"id", "file", "t", "gain", "max_dur", "end"} | set(REAL_SFX_EXTRAS)


def _compile_sfx_hit(src: dict, default_t: float, default_gain: float, default_max_dur: float, context: str = "sfx", proj: str | None = None) -> dict:
    unknown = sorted(set(src.keys()) - ALLOWED_SFX_KEYS)
    if unknown:
        hint = " (did you mean 't' instead of 'at'?)" if "at" in unknown else ""
        raise SystemExit(
            f"Unknown key(s) {unknown} in {context} entry {src}{hint}. "
            f"Allowed keys: {sorted(ALLOWED_SFX_KEYS)}"
        )
    hit = {"t": round(float(src.get("t", default_t)), 2)}
    if src.get("id") is not None:
        hit["sfx"] = src["id"]
    if src.get("file") is not None:
        raw_f = str(src["file"]).replace("\\", "/").strip()
        if not raw_f or os.path.isabs(raw_f) or ".." in raw_f.split("/"):
            raise SystemExit(f"Unsafe project-local SFX 'file' path in {context}: {src['file']!r} (must be relative under assets/sfx/)")
        norm_f = os.path.normpath(raw_f).replace("\\", "/")
        if not norm_f.startswith("assets/sfx/"):
            raise SystemExit(f"Project-local SFX 'file' in {context} must live under assets/sfx/ (got {src['file']!r})")
        if proj:
            abs_p = os.path.realpath(os.path.join(proj, norm_f))
            sfx_root = os.path.realpath(os.path.join(proj, "assets", "sfx"))
            if not abs_p.startswith(sfx_root + os.sep) or not os.path.isfile(abs_p):
                raise SystemExit(f"Missing or escaped project-local SFX file in {context}: {norm_f}")
        hit["file"] = norm_f
    if src.get("gain") is not None:
        hit["gain"] = float(src["gain"])
    elif src.get("gain_db") is None:
        hit["gain"] = default_gain
    if src.get("max_dur") is not None:
        hit["max_dur"] = float(src["max_dur"])
    elif not src.get("loop_to") and not src.get("fit_dur"):
        hit["max_dur"] = default_max_dur
    for k in REAL_SFX_EXTRAS:
        if k in src and src[k] is not None:
            hit[k] = src[k]
    return hit


def _strip_js_comments(src: str) -> str:
    src = re.sub(r"/\*[\s\S]*?\*/", " ", src)
    src = re.sub(r"(?<!:)//[^\n]*", " ", src)
    return src


def _find_chapter_js(proj: str, cid: str) -> str | None:
    cdir = os.path.join(proj, "chapters")
    if not os.path.isdir(cdir):
        return None
    exact = os.path.join(cdir, f"{cid}.js")
    if os.path.exists(exact):
        return exact
    matches = sorted(fn for fn in os.listdir(cdir) if fn.startswith(f"{cid}_") and fn.endswith(".js"))
    return os.path.join(cdir, matches[0]) if matches else None


def _detect_chapter_export(js_path: str) -> tuple[str, str]:
    with open(js_path, "r", encoding="utf-8-sig") as f:
        code = _strip_js_comments(f.read())
    m_draw = re.search(r"\bexport\s+(?:async\s+)?function\s+(draw\w*)\s*\(", code)
    if m_draw:
        return "named", m_draw.group(1)
    m_const = re.search(r"\bexport\s+const\s+(draw\w*)\s*=", code)
    if m_const:
        return "named", m_const.group(1)
    if re.search(r"\bexport\s+default\s+(?:async\s+)?function\b|\bexport\s+default\s+\(", code):
        return "default", "default"
    raise SystemExit(f"Cannot detect draw export in {js_path} (export `function draw*` or `export default`)")


def _safe_alias(cid: str, idx: int) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_]", "_", cid)
    return f"_ch_{idx:02d}_{slug}"


def write_registries(proj: str, chapters: list[dict], all_shots: list[dict]) -> tuple[list[str], int, int]:
    warnings = []
    # 1) chapters_registry.js (aliased imports -> ZERO name collisions even if every file exports `draw`!)
    imp_lines = []
    reg_entries = []
    chapter_blobs = []
    for idx, c in enumerate(chapters):
        cid = c["chapter"]
        js_path = _find_chapter_js(proj, cid)
        if not js_path:
            warnings.append(f"No JS module found for chapter '{cid}' (expected chapters/{cid}.js or chapters/{cid}_*.js)")
            continue
        with open(js_path, "r", encoding="utf-8-sig") as f:
            chapter_blobs.append(_strip_js_comments(f.read()))
        rel_js = "./" + os.path.relpath(js_path, proj).replace("\\", "/")
        kind, exp_name = _detect_chapter_export(js_path)
        alias = _safe_alias(cid, idx)
        if kind == "default":
            imp_lines.append(f'import {alias} from {json.dumps(rel_js)};')
        else:
            imp_lines.append(f'import {{ {exp_name} as {alias} }} from {json.dumps(rel_js)};')
        reg_entries.append(
            f'  {{ chapter: {json.dumps(cid)}, start: {c["start"]:.2f}, end: {c["end"]:.2f}, draw: {alias} }},'
        )
    ch_reg_txt = (
        "// AUTO-GENERATED by scripts/build_timeline.py — DO NOT EDIT MANUALLY!\n"
        + ("\n".join(imp_lines) + "\n\n" if imp_lines else "\n")
        + "export const CHAPTERS_REGISTRY = [\n"
        + ("\n".join(reg_entries) + "\n" if reg_entries else "")
        + "];\n"
    )
    with open(os.path.join(proj, "chapters_registry.js"), "w", encoding="utf-8") as f:
        f.write(ch_reg_txt)

    # 2) assets_registry.js (used-only assets from assets_manifest.json -> leaner Chromium RAM!)
    manifest_path = os.path.join(proj, "assets_manifest.json")
    manifest_assets = []
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8-sig") as f:
            manifest_assets = json.load(f).get("assets") or []

    code_blob = "\n".join(chapter_blobs)
    used_ids = {mid for sh in all_shots for mid in (sh.get("media_ids") or []) if mid}
    # Catch IMG.foo and IMG["foo"] / IMG['foo'] references in chapter JS
    for m in re.finditer(r"\bIMG\s*\.\s*([a-zA-Z_][a-zA-Z0-9_]*)", code_blob):
        used_ids.add(m.group(1))
    for m in re.finditer(r"""\bIMG\s*\[\s*['"]([^'"]+)['"]\s*\]""", code_blob):
        used_ids.add(m.group(1))

    asset_lines = []
    video_lines = []
    included_ids = set()
    for a in manifest_assets:
        aid = (a.get("id") or "").strip()
        fn = (a.get("file") or "").strip()
        if not aid or not fn:
            continue
        is_used = (aid in used_ids) or bool(re.search(rf"\b{re.escape(aid)}\b", code_blob)) or (fn in code_blob)
        if not is_used:
            continue
        rel_fn = f"./assets/{fn}" if not fn.startswith(("./", "/", "assets/")) else (fn if fn.startswith("./") else f"./{fn}")
        if (a.get("kind") or "").lower() == "video" or fn.lower().endswith(".mp4"):
            video_lines.append(f'  {json.dumps(aid)}: {json.dumps(rel_fn)},')
        else:
            asset_lines.append(f'  {json.dumps(aid)}: {json.dumps(rel_fn)},')
        included_ids.add(aid)

    # Warn if chapter JS explicitly references IMG.<id> not present in assets_manifest.json
    unmanifested = sorted(used_ids - included_ids)
    if unmanifested:
        warnings.append(f"Referenced asset ID(s) missing from assets_manifest.json: {', '.join(unmanifested)}")

    asset_reg_txt = (
        "// AUTO-GENERATED by scripts/build_timeline.py — DO NOT EDIT MANUALLY!\n"
        "export const ASSET_FILES = {\n"
        + ("\n".join(asset_lines) + "\n" if asset_lines else "")
        + "};\n"
        "export const VIDEO_ASSETS = {\n"
        + ("\n".join(video_lines) + "\n" if video_lines else "")
        + "};\n"
    )
    with open(os.path.join(proj, "assets_registry.js"), "w", encoding="utf-8") as f:
        f.write(asset_reg_txt)
    return warnings, len(reg_entries), len(asset_lines) + len(video_lines)


def write_facts_registry(proj: str, facts_rows: list[dict]) -> int:
    entries = []
    for row in facts_rows:
        fid = (row.get("id") or "").strip()
        if not fid:
            continue
        disp = str(row.get("display") if row.get("display") not in (None, "") else (row.get("display_value") or "")).strip()
        val = row.get("value")
        if val is None and not disp:
            continue
        obj = {}
        if val is not None:
            obj["value"] = val
        if disp:
            obj["display"] = disp
        if row.get("label"):
            obj["label"] = str(row["label"]).strip()
        if row.get("status"):
            obj["status"] = str(row["status"]).strip()
        if row.get("raw_quote"):
            obj["quote"] = str(row["raw_quote"]).strip()[:140]
        entries.append(f"  {json.dumps(fid)}: {json.dumps(obj, ensure_ascii=False)},")
    txt = (
        "// AUTO-GENERATED by scripts/build_timeline.py — DO NOT EDIT MANUALLY!\n"
        "// Import in chapters/chXX.js to lock graph values & display labels to verified facts.\n"
        "export const FACTS = {\n"
        + ("\n".join(entries) + "\n" if entries else "")
        + "};\n"
    )
    with open(os.path.join(proj, "facts_registry.js"), "w", encoding="utf-8") as f:
        f.write(txt)
    return len(entries)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    args = p.parse_args()

    proj = os.path.abspath(args.project)
    work_dir = os.path.join(proj, "work")
    tl_files = sorted(glob.glob(os.path.join(work_dir, "*", "timeline_*.json")))
    if not tl_files:
        raise SystemExit(f"No work/chXX/timeline_*.json files found inside {proj}")

    chapters = []
    all_shots = []
    cut_times = set()
    hit_times = set()
    sfx_hits = []
    ambient_beds = []
    boundary_warnings = []

    raw_chapters = []
    for tf in tl_files:
        d = json.load(open(tf, "r", encoding="utf-8"))
        raw_chapters.append((float(d["start"]), d))
    raw_chapters.sort(key=lambda x: x[0])

    prev_end = None
    for _, ch in raw_chapters:
        cid = ch["chapter"]
        st, en = float(ch["start"]), float(ch["end"])
        label = ch.get("label") or cid.upper()
        if prev_end is not None and abs(st - prev_end) > 0.25:
            boundary_warnings.append(f"Boundary gap/overlap before {cid}: prev_end={prev_end:.2f}s vs start={st:.2f}s")
        prev_end = en
        raw_mode = (ch.get("mode") or "").lower()
        mode = raw_mode if raw_mode in ("hook", "body") else "body"
        if not raw_mode:
            print(f"  NOTE: [{cid}] omitted 'mode' -> defaulted safely to 'body' (set 'mode': 'hook' explicitly only for true opening trailer).")
        chapters.append({
            "chapter": cid,
            "start": st,
            "end": en,
            "label": label,
            "mode": mode,
            "full_video_offset": float(ch.get("full_video_offset", 0.0)),
            "bridge_sfx": ch.get("bridge_sfx") or [],
        })

        for shot in ch.get("shots", []):
            ts = round(float(shot["t"]), 3)
            te = round(float(shot["end"]), 3)
            all_shots.append({**shot, "chapter": cid, "t": ts, "end": te})
            if shot.get("flash", False) and ts > 0.0:
                cut_times.add(round(ts, 2))
            if shot.get("shake"):
                hit_t = round(float(shot["shake_t"]) if shot.get("shake_t") is not None else ts, 2)
                hit_times.add(hit_t)
            for s in shot.get("sfx") or []:
                sfx_hits.append(_compile_sfx_hit(s, ts, 0.44, 1.0, context=f"{cid} shot@{ts}s sfx", proj=proj))

        # Optional chapter-edge bridge SFX (e.g. riser before boundary / whoosh across edge)
        for s in ch.get("bridge_sfx") or []:
            sfx_hits.append(_compile_sfx_hit(s, float(s.get("t", st)), 0.40, 1.4, context=f"{cid} bridge_sfx", proj=proj))

        # Optional chapter ambient beds (passed to real-sfx via loop_to + role=ambience)
        for ab in ch.get("ambient") or []:
            t0 = round(float(ab.get("t", st)), 2)
            t1 = round(float(ab.get("end", en)), 2)
            bed = _compile_sfx_hit(ab, t0, 0.20, 0.0, context=f"{cid} ambient", proj=proj)
            bed.pop("max_dur", None)
            if "loop_to" not in bed and t1 > t0:
                bed["loop_to"] = round(t1 - t0, 2)
            bed.setdefault("role", "ambience")
            bed.setdefault("anchor", "start")
            bed.setdefault("fade_in", 0.6)
            bed.setdefault("fade_out", 0.9)
            bed.setdefault("lowpass", 4500)
            if "gain_db" not in bed and "gain" not in ab:
                bed.pop("gain", None)
                bed["gain_db"] = -14.0
            ambient_beds.append(bed)

    all_shots.sort(key=lambda x: x["t"])
    sfx_hits.sort(key=lambda x: x["t"])
    ambient_beds.sort(key=lambda x: x["t"])
    cut_list = sorted(cut_times)
    hit_list = sorted(hit_times)
    total_dur = max(float(c["end"]) for c in chapters)

    # Load global continuous BGM map & optional documentary genre / dropouts
    spine_path = os.path.join(proj, "storyboard_spine.json")
    genre = "documentary"
    if os.path.exists(spine_path):
        spine_data = json.load(open(spine_path, "r", encoding="utf-8-sig"))
        raw_genre = str(spine_data.get("genre") or "documentary").strip().lower()
        genre = raw_genre if raw_genre in ("documentary", "ui_tutorial") else "documentary"

    bgm_map_path = os.path.join(proj, "bgm_map.json")
    dropouts = []
    if os.path.exists(bgm_map_path):
        bgm_map = json.load(open(bgm_map_path, "r", encoding="utf-8-sig"))
        bgm_tracks = bgm_map.get("bgm_tracks", [])
        crossfade = float(bgm_map.get("crossfade", 2.2))
        duck_db = float(bgm_map.get("duck_db", -10.5))
        total_dur = max(total_dur, float(bgm_map.get("duration", total_dur)))
        for idx, dp in enumerate(bgm_map.get("dropouts") or []):
            t0 = float(dp.get("t0", -1.0))
            t1 = float(dp.get("t1", -1.0))
            if t1 <= t0 or t0 < 0.0:
                boundary_warnings.append(f"Ignoring invalid BGM dropout[{idx}]: t0={t0}, t1={t1}")
                continue
            dropouts.append({
                "t0": round(t0, 3),
                "t1": round(min(total_dur, t1), 3),
                "fade_out": round(max(0.0, float(dp.get("fade_out", 0.25))), 3),
                "fade_in": round(max(0.0, float(dp.get("fade_in", 0.40))), 3),
            })
    else:
        bgm_tracks = [{"file": "db:bgm_tension", "start": 0.0, "end": total_dur, "offset": 0.0, "gain": 0.35, "lowpass": 6800}]
        crossfade, duck_db = 2.2, -10.5

    # 1. timeline_master.json
    master_tl = {
        "duration": round(total_dur, 2),
        "chapters": chapters,
        "shots": all_shots,
        "cut_times": cut_list,
        "hit_times": hit_list,
        "sfx_count": len(sfx_hits),
        "boundary_warnings": boundary_warnings,
    }
    with open(os.path.join(proj, "timeline_master.json"), "w", encoding="utf-8") as f:
        json.dump(master_tl, f, indent=2, ensure_ascii=False)

    # 2. timeline_master.js (single source of truth imported by index.html!)
    ch_js = ",\n".join(f'  [{c["start"]:.2f}, {json.dumps(c["label"])}]' for c in chapters)
    js_txt = (
        "// AUTO-GENERATED by scripts/build_timeline.py — DO NOT EDIT MANUALLY!\n"
        f"export const DURATION = {total_dur:.2f};\n"
        f"export const CUT_TIMES = {json.dumps(cut_list)};\n"
        f"export const HIT_TIMES = {json.dumps(hit_list)};\n"
        f"export const CHAPTERS = [\n{ch_js}\n];\n"
    )
    with open(os.path.join(proj, "timeline_master.js"), "w", encoding="utf-8") as f:
        f.write(js_txt)

    # 3. audio_plan.json (global continuous BGM + dropouts + ALL merged chapter SFX + optional ambient beds!)
    audio_plan = {
        "duration": round(total_dur, 2),
        "genre": genre,
        "crossfade": crossfade,
        "duck_db": duck_db,
        "bgm_tracks": bgm_tracks,
        "sfx_dir": "db:sfx",
        "sfx_hits": sfx_hits,
    }
    if dropouts:
        audio_plan["dropouts"] = dropouts
    if ambient_beds:
        audio_plan["ambient_beds"] = ambient_beds
    with open(os.path.join(proj, "audio_plan.json"), "w", encoding="utf-8") as f:
        json.dump(audio_plan, f, indent=2, ensure_ascii=False)

    # 4. Auto-emit audio_credits.json from local DB for used BGM & explicit SFX IDs
    #    (pick:* cues get exact credits refreshed by timeline_to_cues.py after mix.py resolves files!)
    bgm_ids = sorted({tr["file"].replace("db:", "").strip() for tr in bgm_tracks if tr.get("file", "").startswith("db:")})
    sfx_ids = sorted({
        h["sfx"].strip()
        for h in (sfx_hits + ambient_beds)
        if h.get("sfx") and not h.get("file") and not h["sfx"].startswith(("uisfx:", "pick:"))
    })
    lib_script = os.path.join(SKILL_ROOT, "scripts", "library_db.py")
    cmd = [sys.executable, lib_script, "emit-credits", "--out", os.path.join(proj, "audio_credits.json")]
    if bgm_ids:
        cmd += ["--bgm", ",".join(bgm_ids)]
    if sfx_ids:
        cmd += ["--sfx", ",".join(sfx_ids)]
    subprocess.run(cmd, check=True)

    # 4b. Check voiceover duration mismatch against compiled timeline (prevent silent -shortest tail clip!)
    input_dir = os.path.join(proj, "input")
    if os.path.isdir(input_dir):
        audio_files = sorted(fn for fn in os.listdir(input_dir) if fn.lower().endswith((".mp3", ".wav", ".m4a", ".flac", ".ogg")))
        if audio_files:
            ap = os.path.join(input_dir, audio_files[0])
            try:
                vo_dur = float(subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", ap],
                    text=True,
                ).strip())
                diff = abs(vo_dur - total_dur)
                if diff > 1.5:
                    boundary_warnings.append(f"Voiceover duration mismatch: {audio_files[0]}={vo_dur:.2f}s vs timeline={total_dur:.2f}s (diff={diff:.2f}s)")
            except Exception:
                pass

    # 5. Merge per-chapter facts_chXX.json (if present) + emit read-only facts_registry.js
    fact_files = sorted(glob.glob(os.path.join(work_dir, "*", "facts_*.json")))
    all_facts = []
    if fact_files:
        needs_check = 0
        for ff in fact_files:
            with open(ff, "r", encoding="utf-8-sig") as f:
                fd = json.load(f)
            for row in fd.get("facts", []):
                all_facts.append(row)
                if str(row.get("status", "")).lower() != "verified":
                    needs_check += 1
        with open(os.path.join(proj, "facts_master.json"), "w", encoding="utf-8") as f:
            json.dump({"total": len(all_facts), "needs_check": needs_check, "facts": all_facts}, f, indent=2, ensure_ascii=False)
        n_fact_reg = write_facts_registry(proj, all_facts)
        print(f"FACTS MERGED: {len(all_facts)} total ({n_fact_reg} in facts_registry.js) | NEEDS_CHECK: {needs_check}")
    else:
        write_facts_registry(proj, [])

    # 6. Merge per-chapter manifest_chXX.json (deduplicated by asset id!)
    man_files = sorted(glob.glob(os.path.join(work_dir, "*", "manifest_*.json")))
    if man_files:
        by_id = {}
        for mf in man_files:
            md = json.load(open(mf, "r", encoding="utf-8"))
            for a in md.get("assets", []):
                by_id[a["id"]] = a
        with open(os.path.join(proj, "assets_manifest.json"), "w", encoding="utf-8") as f:
            json.dump({"assets": list(by_id.values())}, f, indent=2, ensure_ascii=False)
        print(f"MANIFEST MERGED: {len(by_id)} unique declared assets")

    # 7. Auto-generate chapters_registry.js & used-only assets_registry.js (zero manual index.html wiring!)
    reg_warns, n_ch_reg, n_assets_reg = write_registries(proj, chapters, all_shots)
    boundary_warnings.extend(reg_warns)
    if reg_warns or len(boundary_warnings) != len(master_tl["boundary_warnings"]):
        master_tl["boundary_warnings"] = boundary_warnings
        with open(os.path.join(proj, "timeline_master.json"), "w", encoding="utf-8") as f:
            json.dump(master_tl, f, indent=2, ensure_ascii=False)

    amb_txt = f" | {len(ambient_beds)} ambient" if ambient_beds else ""
    print(f"COMPILED: {len(chapters)} chapters ({n_ch_reg} JS, {n_assets_reg} assets) | {len(all_shots)} shots | {len(cut_list)} flashes | {len(hit_list)} shakes | {len(sfx_hits)} SFX{amb_txt} | dur={total_dur:.2f}s")
    for w in boundary_warnings:
        print("  ! BOUNDARY WARNING:", w)


if __name__ == "__main__":
    main()
