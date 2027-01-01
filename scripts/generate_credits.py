#!/usr/bin/env python3
"""
Compiles `assets_manifest.json` + `audio_credits.json` into:
  1. `CREDITS.md` (complete legal audit sheet)
  2. `YOUTUBE_DESCRIPTION_CREDITS.txt` (ready to paste directly into YouTube description!)
Flags ANY non-commercial (`NC`) or unverified license immediately before publishing.
"""

import argparse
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
            s_url = (s.get("source_url") or "").strip()
            s_title = (s.get("title") or "").strip()
            s_artist = (s.get("artist") or "").strip()
            s_attr = (s.get("attribution") or "").strip()
            md_label = f"{s_title} — {s_artist}" if (s_title and s_artist) else (s.get("pack") or s_title or "SFX")
            md.append(f"- **{md_label}** — {s_lic} · {s_url}")
            if s_attr:
                yt_line = s_attr if (s_url and s_url in s_attr) else f"{s_attr} {s_url}".strip()
            elif s_title and s_artist:
                yt_line = f"{s_title} — {s_artist} ({s_lic}) {s_url}".strip()
            else:
                yt_line = f"{s.get('pack')} ({s_lic}) {s_url}".strip()
            yt.append(f"- {yt_line}")
        yt.append("")

    # Maps & Data
    if audio.get("maps"):
        md.append("\n## Cartography & Data\n")
        yt.append("Maps & Data:")
        for mp in audio["maps"]:
            md.append(f"- **{mp.get('name')}** — {mp.get('license')} · {mp.get('source_url', '')}")
            yt.append(f"- {mp.get('name')} ({mp.get('license')}) — {mp.get('source_url', '')}")
        yt.append("")

    # Photos
    unused_ids = []
    md.append("\n## Archival & Editorial Images\n")
    yt.append("Editorial media and reconstructions:")
    for a in assets.get("assets", []):
        aid = a.get("id", "")
        if code_blob is not None:
            # Check if asset ID or non-empty filename appears in active (uncommented) code
            a_file = (a.get("file") or "").strip()
            used = (bool(aid) and bool(re.search(rf"\b{re.escape(aid)}\b", code_blob))) or (bool(a_file) and a_file in code_blob)
            if not used:
                unused_ids.append(aid)
                if args.used_only:
                    continue
        lic = a.get("license", "unknown")
        if UNSAFE_RE.search(lic):
            warnings.append(f"IMAGE WARNING: '{aid}' has unsafe license '{lic}'!")
        title_clean = (a.get("title") or aid).replace("File:", "")
        md.append(f"- `{aid}` — {title_clean} | {a.get('artist')} | **{lic}** | {a.get('source_page') or a.get('kind','original')}")
        origin = a.get("source_page") or a.get("kind", "original")
        details = f"{origin} {a.get('license_url') or ''}".strip()
        yt.append(f"- [{a.get('kind', 'image')}] {title_clean} — {a.get('artist')} ({lic}) {details}")
        if a.get("license_url"):
            md.append("  " + a["license_url"])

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
