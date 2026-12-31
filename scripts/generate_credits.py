#!/usr/bin/env python3
"""
Compiles `assets_manifest.json` + `audio_credits.json` into:
  1. `CREDITS.md` (complete legal audit sheet)
  2. `YOUTUBE_DESCRIPTION_CREDITS.txt` (ready to paste directly into YouTube description!)
Flags ANY non-commercial (`NC`) or unverified license immediately before publishing.
"""

import argparse
from media_review import inspect_asset
from fact_sources import checked
import json
import os
import re

UNSAFE_RE = re.compile(r"(?:\bnc\b|\bnd\b|by-nc|by-nd|-nc\b|-nd\b|non-?commercial|no-?deriv|fair\s*use|all\s*rights\s*reserved|\bunknown\b)", re.I)


def collect_code_blob(scan_dir: str) -> str:
    parts = []
    for root, _, files in os.walk(scan_dir):
        for fn in files:
            if fn.endswith((".html", ".js", ".mjs")):
                try:
                    parts.append(open(os.path.join(root, fn), "r", encoding="utf-8", errors="ignore").read())
                except OSError:
                    pass
    return "\n".join(parts)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--assets", required=True)
    p.add_argument("--audio", required=True)
    p.add_argument("--out-md", required=True)
    p.add_argument("--out-yt", required=True)
    p.add_argument("--scan-dir", help="Optional project folder to check which manifest image IDs are actually used")
    p.add_argument("--used-only", action="store_true", help="With --scan-dir, credit ONLY images referenced in code")
    args = p.parse_args()

    assets = json.load(open(args.assets, "r", encoding="utf-8")) if os.path.exists(args.assets) else {"assets": []}
    audio = json.load(open(args.audio, "r", encoding="utf-8")) if os.path.exists(args.audio) else {}
    code_blob = collect_code_blob(args.scan_dir) if args.scan_dir and os.path.isdir(args.scan_dir) else None
    if code_blob is not None:
        # Strip JS/HTML comments so commented-out IDs do not count as used (preserve http(s):// URLs).
        code_blob = re.sub(r"/\*[\s\S]*?\*/", " ", code_blob)
        code_blob = re.sub(r"<!--[\s\S]*?-->", " ", code_blob)
        code_blob = re.sub(r"(?<!:)//[^\n]*", " ", code_blob)

    warnings = []
    if not os.path.exists(args.assets):
        warnings.append("Missing asset manifest")
    if not os.path.exists(args.audio):
        warnings.append("Missing audio credits")
    if args.used_only and code_blob is None:
        warnings.append("Missing scan directory for --used-only")
    # Prefer sampled media when available, but never drop a credit on a sampling miss.
    declared = set()
    if args.scan_dir:
        timeline = os.path.join(args.scan_dir, "timeline_master.json")
        if os.path.isfile(timeline):
            with open(timeline, encoding="utf8") as f:
                declared = {mid for sh in json.load(f)["shots"] for mid in sh.get("media_ids", [])}
        report = os.path.join(args.scan_dir, "qa", "qa_report.json")
        if os.path.isfile(report):
            with open(report, encoding="utf8") as f:
                declared.update(mid for fr in json.load(f).get("observed", []) for mid in fr["media"])
    for mid in declared - {row["id"] for row in assets.get("assets", [])}:
        warnings.append(f"Uncredited media: {mid}")
    md = ["# Licensing & Attribution Audit\n"]
    yt = ["SOURCES, ARCHIVAL MEDIA & CREDITS", ""]

    # Music
    md.append("## Music\n")
    yt.append("Music:")
    for m in audio.get("music", []):
        lic = m.get("license", "unknown")
        if UNSAFE_RE.search(lic):
            warnings.append(f"MUSIC WARNING: '{m.get('title')}' has license '{lic}' — DO NOT monetize on YouTube without replacement!")
        md.append(f"- **{m.get('title')}** — {m.get('artist')} ({lic}) · {m.get('source_url', '')}")
        yt.append(f"- {m.get('attribution') or (m.get('title') + ' — ' + m.get('artist') + ' (' + lic + ')')}")
    yt.append("")

    # SFX
    if audio.get("sfx"):
        md.append("\n## Sound Effects\n")
        yt.append("Sound Effects:")
        for s in audio["sfx"]:
            s_lic = s.get("license", "unknown")
            if UNSAFE_RE.search(s_lic):
                warnings.append(f"SFX WARNING: '{s.get('pack')}' has unsafe license '{s_lic}' — DO NOT monetize without replacement!")
            md.append(f"- **{s.get('pack')}** — {s_lic} · {s.get('source_url', '')}")
            yt.append(f"- {s.get('pack')} ({s_lic})")
        yt.append("")

    # Maps & Data
    if audio.get("maps") and (not args.used_only or not code_blob or "asia_geo" in code_blob or "drawWorldMap" in code_blob):
        md.append("\n## Cartography & Data\n")
        yt.append("Maps & Data:")
        for mp in audio["maps"]:
            md.append(f"- **{mp.get('name')}** — {mp.get('license')} · {mp.get('source_url', '')}")
            yt.append(f"- {mp.get('name')} ({mp.get('license')}) — {mp.get('source_url', '')}")
        yt.append("")

    if args.scan_dir:
        path = os.path.join(args.scan_dir, "facts_master.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8-sig") as f:
                rows = json.load(f).get("facts", [])
            used = None
            if args.used_only and os.path.isfile(timeline):
                with open(timeline, encoding="utf8") as f:
                    shots = json.load(f)["shots"]
                    used = {p.get("fact_id") for sh in shots for p in sh.get("proof", [])}
                    used.update(fid for sh in shots for fid in sh.get("direction", {}).get("claims", []))
            links = {}
            for row in rows:
                if used is not None and row.get("id") not in used or not row.get("citation"):
                    continue
                if not checked(row):
                    warnings.append(f"Unverified citation for {row['id']}")
                    continue
                cite = row["citation"]
                if not links:
                    md.append("\n## Data sources\n")
                md.append(f"- {row['id']} | {cite['publisher']} | {cite['locator']} | {cite['url']}")
                links[cite["url"]] = cite["publisher"]
            if links:
                yt.append("Data sources")
                yt.extend(f"- {name} {url}" for url, name in links.items())
                yt.append("")
    # Photos
    unused_ids = []
    md.append("\n## Archival & Editorial Images\n")
    yt.append("Visuals (cropped, animated or excerpted):")
    licenses = {}
    for a in assets.get("assets", []):
        aid = a.get("id", "")
        if code_blob is not None:
            # Check if asset ID or non-empty filename appears in active (uncommented) code
            a_file = (a.get("file") or "").strip()
            used = (bool(aid) and bool(re.search(rf"\b{re.escape(aid)}\b", code_blob))) or (bool(a_file) and a_file in code_blob)
            if not used and aid not in declared:
                unused_ids.append(aid)
                if args.used_only:
                    continue
        folder = os.path.join(args.scan_dir or os.path.dirname(args.assets), "assets")
        warnings.extend(f"{aid}: {msg}" for msg in inspect_asset(a, folder))
        lic = a.get("license") or "unknown"
        if UNSAFE_RE.search(lic):
            warnings.append(f"IMAGE WARNING: '{aid}' has unsafe license '{lic}'!")
        title_clean = (a.get("title") or aid).replace("File:", "")
        md.append(f"- `{aid}` — {title_clean} | {a.get('artist')} | **{lic}** | {a.get('source_page')}")
        if a.get("license_url"):
            licenses[lic] = a["license_url"]
        url = a.get("source_page", "")
        # Commons file URLs already contain the full title.
        prefix = "" if "commons.wikimedia.org/wiki/File" in url else title_clean + " - "
        if a.get("provider") == "pexels":
            yt.append(f"- Photo by {a['artist']} on Pexels {url}")
        else:
            yt.append(f"- {prefix}{a.get('artist')} ({lic}) {url}")
    yt.extend(f"{key}: {url}" for key, url in sorted(licenses.items()))
    if len("\n".join(yt)) >= 5000:
        warnings.append("Credits too long for a single description. Review attribution formatting.")

    if unused_ids:
        md.append(f"\n> **Unused Manifest Assets (not referenced in scanned code):** `{', '.join(unused_ids)}`\n")

    if warnings:
        md.insert(1, "\n> **WARNINGS (FIX BEFORE MONETIZING):**\n" + "\n".join(f"> - {w}" for w in warnings) + "\n")

    os.makedirs(os.path.dirname(os.path.abspath(args.out_md)), exist_ok=True)
    with open(args.out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    with open(args.out_yt, "w", encoding="utf-8") as f:
        f.write("\n".join(yt) + "\n")

    print(f"Credits written: {args.out_md} & {args.out_yt} | Warnings: {len(warnings)}")
    for w in warnings:
        print("  !", w)
    if warnings:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
