#!/usr/bin/env python3
"""
Local Reusable Asset DB Manager (`library_db.py`) for `editorial-doc-studio`.
Stores & searches ONLY reusable assets (BGM, SFX, animation helpers, maps) —
so the AI NEVER re-downloads the same BGM/SFX across projects!

Commands:
  list [--type bgm|sfx|animation|map]
  search <keyword> [--type ...]
  add --type bgm|sfx --id <id> --file <path> --title "..." --what "..." --when "..." --license "..." [--artist ...] [--mood a,b] [--tags a,b] [--gain 0.4] [--max-dur 1.0] [--source-url ...] [--attribution ...]
  rebuild-md
  emit-credits --bgm bgm_somber,bgm_tension --out projects/<slug>/audio_credits.json
"""

import argparse
import json
import os
import re
import shutil
import subprocess
from datetime import date

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(SKILL_ROOT, "library")
CATALOG_PATH = os.path.join(LIB_DIR, "catalog.json")
CATALOG_MD = os.path.join(LIB_DIR, "CATALOG.md")

UNSAFE_RE = re.compile(
    r"(?:\bnc\b|\bnd\b|by-nc|by-nd|-nc\b|-nd\b|non-?commercial|no-?deriv|fair\s*use|all\s*rights\s*reserved|\bunknown\b)",
    re.I,
)


def load_catalog() -> dict:
    with open(CATALOG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_catalog(cat: dict):
    cat["updated"] = str(date.today())
    with open(CATALOG_PATH, "w", encoding="utf-8") as f:
        json.dump(cat, f, indent=2, ensure_ascii=False)
    rebuild_md(cat)


def probe_duration(path: str) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path]
    ).decode("utf-8")
    return round(float(json.loads(out)["format"]["duration"]), 2)


def rebuild_md(cat: dict = None):
    if cat is None:
        cat = load_catalog()
    lines = [
        "# Local Reusable Asset Library DB (`editorial-doc-studio`)",
        "",
        f"> **Last Updated:** `{cat.get('updated', '')}` · **Catalog JSON:** `library/catalog.json` · **CLI:** `scripts/library_db.py`",
        "> **Rule #1 (Strict):** Check this DB FIRST before downloading ANY BGM/SFX. If it exists (`library_db.py has <id>` → exit 0), **DO NOT download again**. If genuinely missing, download a commercial-safe asset (`PD` / `CC0` / `CC BY 4.0` / `Mixkit Free`) and immediately register it via `library_db.py add` (Main Director ONLY writes to DB!). Topic-specific images/videos/screenshots stay inside `projects/<slug>/assets/`.",
        "",
        "## 1. Background Music (`library/bgm/` — `db:<id>`)",
        "",
        "| ID | Title / Artist | Dur | Mood | Gain | What It Is & When To Use | License |",
        "| :--- | :--- | :---: | :--- | :---: | :--- | :--- |",
    ]
    for b in cat.get("bgm", []):
        mood = ", ".join(b.get("mood", []))
        desc = f"{b.get('what_it_is', '')} **Use:** {b.get('when_to_use', '')}"
        lines.append(f"| `db:{b['id']}` | **{b['title']}** ({b['artist']}) | {b['duration_sec']}s | {mood} | `{b.get('gain_hint', 0.35)}` | {desc} | {b['license']} |")

    lines += [
        "",
        "## 2. Sound Effects (`library/sfx/` — `sfx_dir: \"db:sfx\"`)",
        "",
        "| ID | Dur | Tags | Gain / MaxDur | What It Is | When To Use |",
        "| :--- | :---: | :--- | :---: | :--- | :--- |",
    ]
    for s in cat.get("sfx", []):
        tags = ", ".join(s.get("tags", []))
        gm = f"`{s.get('gain_hint', 0.42)}` / `{s.get('max_dur_hint', 1.0)}s`"
        lines.append(f"| `{s['id']}` | {s['duration_sec']}s | {tags} | {gm} | {s['what_it_is']} | {s['when_to_use']} |")

    lines += [
        "",
        "## 3. Reusable Animation & Visual Helpers (`scripts/doc_engine.js`)",
        "",
        "| Helper Function | What It Does | When To Use |",
        "| :--- | :--- | :--- |",
    ]
    for a in cat.get("animations", []):
        lines.append(f"| `{a['id']}` | {a['what_it_is']} | {a['when_to_use']} |")

    lines += [
        "",
        "## 4. Official Map Vectors (`assets/`)",
        "",
        "| ID | File | What It Is | When To Use | License |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for m in cat.get("maps", []):
        lines.append(f"| `{m['id']}` | `{m['file']}` | {m['what_it_is']} | {m['when_to_use']} | {m['license']} |")

    lines += [
        "",
        "## Adding New Reusable Assets Later",
        "```powershell",
        'python "skills/editorial-doc-studio/scripts/library_db.py" add --type sfx --id bell_1 --file path\\to\\bell.mp3 --what "Crisp brass bell chime" --when "Correct fact or chapter chime" --license "Mixkit Sound Effects Free License" --tags bell,chime',
        "```",
    ]
    with open(CATALOG_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def cmd_list(args):
    cat = load_catalog()
    types = [args.type] if args.type else ["bgm", "sfx", "animations", "maps"]
    mapping = {"animation": "animations", "map": "maps"}
    for t in types:
        key = mapping.get(t, t)
        items = cat.get(key, [])
        print(f"\n=== {key.upper()} ({len(items)}) ===")
        for it in items:
            dur = f" {it['duration_sec']}s" if "duration_sec" in it else ""
            print(f"  - {it['id']}{dur} | {it.get('what_it_is', '')} -> USE: {it.get('when_to_use', '')}")


def cmd_search(args):
    cat = load_catalog()
    q = args.query.lower()
    mapping = {"animation": "animations", "map": "maps"}
    keys = [mapping.get(args.type, args.type)] if args.type else ["bgm", "sfx", "animations", "maps"]
    hits = 0
    for key in keys:
        for it in cat.get(key, []):
            blob = json.dumps(it, ensure_ascii=False).lower()
            if q in blob:
                hits += 1
                print(f"[{key}] {it['id']} :: {it.get('what_it_is','')} | USE: {it.get('when_to_use','')}")
    print(f"Matches: {hits}")


def cmd_has(args):
    cat = load_catalog()
    target = args.id.strip().replace("db:", "")
    for key in ("bgm", "sfx", "animations", "maps"):
        for it in cat.get(key, []):
            if it["id"] == target:
                fp = os.path.join(SKILL_ROOT, it.get("file", ""))
                ok = os.path.exists(fp) if key in ("bgm", "sfx", "maps") else True
                if ok:
                    print(f"FOUND [{key}] {target} -> {it.get('file', '')}")
                    raise SystemExit(0)
                print(f"MISSING_FILE [{key}] {target} -> expected {fp}")
                raise SystemExit(1)
    print(f"NOT_IN_DB {target} -> safe to download (commercial license!) & save via `library_db.py add`")
    raise SystemExit(1)


def cmd_add(args):
    if UNSAFE_RE.search(args.license):
        raise SystemExit(f"BLOCKED UNSAFE LICENSE: '{args.license}' (must be PD / CC0 / CC BY / CC BY-SA / GODL-India / Mixkit Free)")
    if not os.path.exists(args.file):
        raise SystemExit(f"Source file not found: {args.file}")
    cat = load_catalog()
    ext = os.path.splitext(args.file)[1].lower()
    subdir = "bgm" if args.type == "bgm" else "sfx"
    dst_dir = os.path.join(LIB_DIR, subdir)
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, f"{args.id}{ext}")
    shutil.copy2(args.file, dst)
    dur = probe_duration(dst)
    kb = round(os.path.getsize(dst) / 1024, 1)
    rel = f"library/{subdir}/{args.id}{ext}"

    if args.type == "bgm":
        entry = {
            "id": args.id,
            "file": rel,
            "title": args.title or args.id,
            "artist": args.artist or "Unknown",
            "duration_sec": dur,
            "kb": kb,
            "mood": [x.strip() for x in (args.mood or "").split(",") if x.strip()],
            "energy": args.energy or "medium",
            "gain_hint": args.gain if args.gain is not None else 0.35,
            "lowpass_hint": 6800,
            "what_it_is": args.what,
            "when_to_use": args.when,
            "license": args.license,
            "license_url": args.license_url or "",
            "source_url": args.source_url or "",
            "attribution": args.attribution or f"{args.title or args.id} — {args.artist or ''} ({args.license})",
        }
        cat["bgm"] = [b for b in cat["bgm"] if b["id"] != args.id] + [entry]
    else:
        entry = {
            "id": args.id,
            "file": rel,
            "duration_sec": dur,
            "kb": kb,
            "tags": [x.strip() for x in (args.tags or "").split(",") if x.strip()],
            "gain_hint": args.gain if args.gain is not None else 0.44,
            "max_dur_hint": args.max_dur if args.max_dur is not None else min(dur, 1.2),
            "what_it_is": args.what,
            "when_to_use": args.when,
            "license": args.license,
            "source_url": args.source_url or "",
        }
        cat["sfx"] = [s for s in cat["sfx"] if s["id"] != args.id] + [entry]

    save_catalog(cat)
    print(f"ADDED [{args.type}] {args.id} ({dur}s, {kb} KB) -> {rel} & rebuilt CATALOG.md")


def cmd_emit_credits(args):
    cat = load_catalog()
    wanted = {x.strip().replace("db:", "") for x in (args.bgm or "").split(",") if x.strip()}
    music = []
    for b in cat.get("bgm", []):
        if not wanted or b["id"] in wanted:
            music.append({
                "id": b["id"],
                "file": os.path.basename(b["file"]),
                "title": b["title"],
                "artist": b["artist"],
                "license": b["license"],
                "license_url": b.get("license_url", ""),
                "source_url": b.get("source_url", ""),
                "attribution": b.get("attribution", ""),
            })
    wanted_sfx = {x.strip() for x in (args.sfx or "").split(",") if x.strip()}
    sfx_by_lic = {}
    for s in cat.get("sfx", []):
        if wanted_sfx and s["id"] not in wanted_sfx:
            continue
        lic = s.get("license") or "Unknown"
        src_url = s.get("source_url") or ""
        if "mixkit" in lic.lower():
            key = ("Mixkit Sound Effects Free License", "https://mixkit.co/license/#sfxFree")
            sfx_by_lic.setdefault(key, []).append(s["id"])
        else:
            key = (lic, src_url)
            sfx_by_lic.setdefault(key, []).append(s.get("attribution") or s["id"])
    sfx_credits = []
    for (lic, src_url), items in sfx_by_lic.items():
        if "mixkit" in lic.lower():
            sfx_credits.append({
                "pack": f"Mixkit Free Sound Effects (local DB: {', '.join(items)})",
                "license": lic,
                "source_url": src_url,
            })
        else:
            for item in items:
                sfx_credits.append({
                    "pack": item,
                    "license": lic,
                    "source_url": src_url,
                })
    out = {
        "music": music,
        "sfx": sfx_credits,
        "maps": [{
            "name": m["id"] + " — " + m["what_it_is"],
            "license": m["license"],
            "source_url": m.get("source_url", ""),
        } for m in cat.get("maps", [])],
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f"Wrote {args.out} ({len(music)} BGM tracks + SFX pack + {len(out['maps'])} map credit)")


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)

    lp = sp.add_parser("list")
    lp.add_argument("--type", choices=["bgm", "sfx", "animation", "map"])

    qp = sp.add_parser("search")
    qp.add_argument("query")
    qp.add_argument("--type", choices=["bgm", "sfx", "animation", "map"])

    ap = sp.add_parser("add")
    ap.add_argument("--type", required=True, choices=["bgm", "sfx"])
    ap.add_argument("--id", required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--what", required=True)
    ap.add_argument("--when", required=True)
    ap.add_argument("--license", required=True)
    ap.add_argument("--title")
    ap.add_argument("--artist")
    ap.add_argument("--mood")
    ap.add_argument("--energy")
    ap.add_argument("--tags")
    ap.add_argument("--gain", type=float)
    ap.add_argument("--max-dur", type=float)
    ap.add_argument("--license-url")
    ap.add_argument("--source-url")
    ap.add_argument("--attribution")

    sp.add_parser("rebuild-md")

    hp = sp.add_parser("has")
    hp.add_argument("id")

    ep = sp.add_parser("emit-credits")
    ep.add_argument("--bgm", default="", help="Comma-separated BGM IDs (empty = all)")
    ep.add_argument("--sfx", default="", help="Comma-separated SFX IDs actually used (empty = all)")
    ep.add_argument("--out", required=True)

    args = p.parse_args()
    if args.cmd == "list":
        cmd_list(args)
    elif args.cmd == "search":
        cmd_search(args)
    elif args.cmd == "has":
        cmd_has(args)
    elif args.cmd == "add":
        cmd_add(args)
    elif args.cmd == "rebuild-md":
        rebuild_md()
        print(f"Rebuilt {CATALOG_MD}")
    elif args.cmd == "emit-credits":
        cmd_emit_credits(args)


if __name__ == "__main__":
    main()
