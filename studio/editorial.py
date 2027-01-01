"""Pre-render gates. Treat all declarations as untrusted inputs."""

from collections import Counter
import json
import math
import os
import re
from urllib.parse import urlsplit

from .common import ROOT, RULES, digest, number, plain, probe, read, require, safe_id, voice
from check_pacing import MODES, check_chapter
from extract_facts import FACT_RE
from transcribe_words import audit_transcript
from validate_chapter import find_chapter_js, audit_facts_and_numbers, _extract_all_numbers


def norm(s):
    return " ".join(s.split()).casefold()


INSTITUTIONAL_PD_HOSTS = (
    "commons.wikimedia.org",
    "www.loc.gov",
    "loc.gov",
    "catalog.archives.gov",
    "archives.gov",
    "www.si.edu",
    "si.edu",
    "archive.org",
    "images.nasa.gov",
    "www.nasa.gov",
    "nasa.gov",
)
DATA_API_HOSTS = (
    "api.worldbank.org",
    "ourworldindata.org",
    "www.imf.org",
    "api.data.gov.in",
    "api.stlouisfed.org",
)
_PD_LIC_RE = re.compile(
    r"^(?:public[\s-]*domain(?:\s*mark)?|pd(?:-old(?:-\d+)?|-US(?:-expired|-Gov)?|-China|-India)?|cc0(?:\s*1\.0)?|cc-zero)$",
    re.I,
)


def host_matches(host, domain):
    """Strict domain match: exact host or genuine subdomain (blocks evilpixabay.com!)."""
    h = (host or "").lower().rstrip(".")
    d = (domain or "").lower().rstrip(".")
    return bool(h and d) and (h == d or h.endswith("." + d))


def is_institutional_pd(a):
    """Allow uncredited creator ONLY for verified Public Domain/CC0 photos/videos from trusted archives."""
    if not isinstance(a, dict) or a.get("kind") not in ("photo", "video"):
        return False
    lic = (a.get("license") or "").strip()
    if not _PD_LIC_RE.fullmatch(lic):
        return False
    host = (urlsplit(a.get("source_page") or "").hostname or "").lower()
    return any(host_matches(host, d) for d in INSTITUTIONAL_PD_HOSTS)


def _valid_artist(a):
    art = (a.get("artist") or "").strip()
    if re.search(r"\b(?:uncredited|unknown|anonymous)\b", art, re.I):
        return is_institutional_pd(a) and bool(
            re.fullmatch(
                r"Archival Public Domain \((?:photographer )?uncredited\)|unknown(?:\s+author)?|anonymous",
                art,
                re.I,
            )
        )
    return plain(art)


def https(s):
    u = urlsplit(s or "")
    return u.scheme == "https" and bool(u.hostname and "." in u.hostname) and not u.username


def captions(p):
    js = (p / "captions.js").read_text(encoding="utf-8-sig")
    m = re.fullmatch(r"(?:\s*//[^\n]*\n)*\s*export\s+const\s+CAPTIONS\s*=\s*(\[.*\])\s*;?\s*", js, re.S)
    require(m, "Use make_captions.py or export const CAPTIONS = [JSON...]")
    try:
        return json.loads(m[1])
    except json.JSONDecodeError:
        # Compatibility with v1's generated { start: ..., end: ..., text: "..." }.
        pat = r'\s*\{\s*start:\s*([\d.]+),\s*end:\s*([\d.]+),\s*text:\s*("(?:[^"\\]|\\.)*")\s*\},?\s*'
        src = m[1][1:-1]
        require(not re.sub(pat, "", src), "Invalid captions.js data")
        return [
            dict(start=float(a), end=float(b), text=json.loads(c)) for a, b, c in re.findall(pat, src)
        ]


def inputs_gate(p, metrics):
    f = voice(p)
    data = read(p / "words.json")
    dur = float(probe(f)["format"]["duration"])
    require(
        dur > 0 and abs(number(data["duration"]) - dur) <= RULES["max_duration_error_seconds"],
        "Transcript duration differs from narration",
    )
    segments = data["segments"]
    require(segments, "Empty transcript")
    last = 0
    for s in segments:
        require(
            last - 0.05 <= number(s["start"]) < number(s["end"]) <= dur + 0.15 and s["text"].strip(),
            f"Bad transcript interval near {s.get('start')}",
        )
        last = s["end"]
    flags = audit_transcript(segments, dur)["flags"]
    metrics.update(duration=dur, transcript_flags=flags)
    require(data.get("audio_sha256") == digest(f), "Missing/stale audio hash. Re-transcribe with v2.")
    decisions = read(p / "editorial.json")
    require(
        plain(decisions.get("alignment_note")),
        "Review captions against narration and write alignment_note",
    )
    for i, flag in enumerate(flags):
        require(plain(decisions.get("corrections", {}).get(str(i))), f"Unresolved STT flag {i}: {flag}")
    cues = captions(p)
    require(cues, "No subtitles")
    last = covered = 0
    for i, c in enumerate(cues):
        a, b = number(c["start"]), number(c["end"])
        require(
            0 <= a
            and last - 0.001 <= a < b <= dur + 0.10
            and plain(c["text"])
            and len(c["text"]) <= RULES["max_caption_chars"],
            f"Invalid/overlapping/long subtitle {i}",
        )
        last = b
        covered += sum(max(0, min(b, s["end"]) - max(a, s["start"])) for s in segments)
    ratio = covered / sum(s["end"] - s["start"] for s in segments)
    metrics.update(captions=len(cues), speech_coverage=round(ratio, 4))
    require(ratio >= RULES["min_caption_coverage"], f"Only {ratio:.0%} speech covered by captions")
    script = p / "input/script.txt"
    if script.exists():
        require(decisions.get("script_sha256") == digest(script), "Script changed since caption review")
        missing = _extract_all_numbers(" ".join(c["text"] for c in cues)) - _extract_all_numbers(
            script.read_text(encoding="utf8")
        )
        for n in missing:
            require(
                plain(decisions.get("numeric_corrections", {}).get(n)),
                f"Caption number {n} missing from script",
            )
    elif decisions.get("script_sha256"):
        raise ValueError("Original script missing")


def chapters(p):
    return sorted(
        (read(f) for f in (p / "work").glob("*/timeline_*.json")), key=lambda c: number(c["start"])
    )


def receipt(p, aid):
    rec = read(p / "assets" / (safe_id(aid) + ".receipt.json"))
    require(rec["id"] == aid and https(rec["source_page"]), f"{aid}: invalid source")
    name = rec["file"]
    kind = rec.get("kind")
    if kind == "video":
        allowed_ext = r"\.mp4"
    elif kind == "data":
        allowed_ext = r"\.json"
    else:
        allowed_ext = r"\.(?:jpg|jpeg|png|webp)"
    require(
        re.fullmatch(re.escape(aid) + allowed_ext, name, re.I),
        f"{aid}: invalid filename",
    )
    require(rec["sha256"] == digest(p / "assets" / name), f"{aid}: source hash mismatch")
    return rec


def data_api_evidence_blob(rec, data_doc):
    """Canonical searchable text for verifying facts against a fetched data_api JSON dataset."""
    parts = [
        str(rec.get("source") or ""),
        str(rec.get("indicator") or ""),
        str(data_doc.get("label") or ""),
    ]
    series = data_doc.get("series") or {}
    for code, pts in sorted(series.items()):
        for pt in pts or []:
            if isinstance(pt, list) and len(pt) == 2:
                parts.append(f"{code} {pt[0]} = {pt[1]}")
    return " | ".join(parts)


def verify_data_api_quote(rec, data_doc, quote):
    """Require evidence_quote to reference an exact verified data point (or metadata+value) in data_doc."""
    series = data_doc.get("series") or {}
    require(isinstance(series, dict) and bool(series), f"{rec['id']}: empty data_api series")
    q_norm = norm(quote)
    require(len(q_norm) >= 4, f"{rec['id']}: evidence_quote too short")
    # Strict pair verification: parse "CODE YEAR [=] VALUE" tokens when present, or exact canonical substring.
    blob = norm(data_api_evidence_blob(rec, data_doc))
    if q_norm in blob:
        # Must include at least one numeric datum (year or value) so bare "worldbank" cannot pass!
        return bool(re.search(r"\d", quote))
    # Also allow compact multi-point quotes formatted like "IND 2023=3549918918709.61; CHN 2023=17794781986094.1"
    pairs = re.findall(r"([A-Za-z0-9_.\s-]{2,20})\s+(\d{4})\s*[:=]\s*(-?\d+(?:\.\d+)?)", quote)
    if pairs:
        for raw_code, yr_s, val_s in pairs:
            code = raw_code.strip().upper()
            yr = int(yr_s)
            val = float(val_s)
            matched = False
            for k, pts in series.items():
                if k.upper() == code and any(
                    isinstance(pt, list) and len(pt) == 2 and int(pt[0]) == yr and abs(float(pt[1]) - val) <= max(1e-4, abs(float(pt[1])) * 1e-6)
                    for pt in pts
                ):
                    matched = True
                    break
            if not matched:
                return False
        return True
    return False


def research_gate(p, metrics):
    segments = read(p / "words.json")["segments"]
    seen = set()
    problems = []
    rows = []
    plan = chapters(p)
    require(plan, "No fact windows")
    for c in plan:
        cid = safe_id(c["chapter"])
        doc = read(p / f"work/{cid}/facts_{cid}.json")
        require(doc["chapter"] == cid, f"{cid}: wrong facts chapter")
        candidates = [
            s for s in segments if c["start"] <= s["start"] < c["end"] and FACT_RE.search(s["text"])
        ]
        for s in candidates:
            if not any(
                norm(r.get("stt_quote") or r["raw_quote"]) == norm(s["text"])
                and r["t0"] <= s["start"] + 0.03
                and r["t1"] >= s["end"] - 0.03
                for r in doc["facts"]
            ):
                problems.append(f"{cid}: missing candidate @{s['start']}")
        for row in doc["facts"]:
            fid = safe_id(row["id"])
            require(fid not in seen, f"duplicate fact {fid}")
            seen.add(fid)
            if row.get("status") != "verified":
                problems.append(f"{fid}: NEEDS_CHECK")
                continue
            require(
                number(row["t0"]) < number(row["t1"])
                and row["t0"] < c["end"]
                and row["t1"] > c["start"],
                f"{fid}: invalid fact timing",
            )
            require(plain(row["raw_quote"]), f"{fid}: missing narration quote")
            if row.get("conflict_note") or row.get("stt_quote") or row.get("derived"):
                require(plain(row.get("resolution")), f"{fid}: unresolved correction/conflict")
            if row.get("non_claim_reason"):
                require(
                    plain(row["non_claim_reason"])
                    and not re.search(r"\d", row["raw_quote"])
                    and not any(row.get(k) for k in ("value", "display", "display_value")),
                    f"{fid}: numeric or displayed claims require evidence",
                )
                continue
            if not row.get("source_id") or not plain(row.get("evidence_quote")):
                problems.append(f"{fid}: missing source_id/evidence_quote")
                continue
            rec = receipt(p, row["source_id"])
            if rec["method"] == "data_api":
                dl_host = (urlsplit(rec.get("download_url") or "").hostname or "").lower()
                require(
                    rec.get("kind") == "data"
                    and https(rec.get("download_url"))
                    and any(host_matches(dl_host, d) for d in DATA_API_HOSTS),
                    f"{fid}: unverified data_api source",
                )
                data_doc = read(p / "assets" / rec["file"])
                require(
                    data_doc.get("source") == rec.get("source")
                    and data_doc.get("indicator") == rec.get("indicator"),
                    f"{fid}: data_api file differs from receipt",
                )
                require(
                    verify_data_api_quote(rec, data_doc, row["evidence_quote"]),
                    f"{fid}: evidence_quote not verified against data_api series",
                )
            else:
                require(
                    rec["method"] in ("browser", "pdf_proof")
                    and len(norm(row["evidence_quote"])) >= 8
                    and norm(row["evidence_quote"]) in norm(rec["text"]),
                    f"{fid}: quote not in captured source",
                )
            nums = _extract_all_numbers(row["raw_quote"])
            missing = nums - _extract_all_numbers(row["evidence_quote"])
            if missing:
                require(
                    plain(row.get("resolution")), f"{fid}: evidence does not show {sorted(missing)}"
                )
            rows.append(
                dict(
                    id=fid,
                    source_id=row["source_id"],
                    source=rec["source_page"],
                    quote=row["evidence_quote"],
                    claim=row["raw_quote"],
                    resolution=row.get("resolution", ""),
                )
            )
    metrics.update(fact_rows=len(seen), evidence=rows, unresolved=len(problems))
    require(not problems, " | ".join(problems))
    require(rows, "No sourced facts. Add qualitative claims manually if extraction found none.")
    numbers = set().union(*(_extract_all_numbers(r["claim"]) for r in rows))
    extra = _extract_all_numbers(" ".join(c["text"] for c in captions(p))) - numbers
    require(not extra, f"Caption numbers missing from reviewed facts: {sorted(extra)}")


def manifests(p):
    files = sorted((p / "work").glob("*/manifest_*.json")) or [p / "assets_manifest.json"]
    out = {}
    for f in files:
        data = read(f)
        require(not data.get("skipped"), f"Unresolved asset requests in {f.name}")
        for a in data["assets"]:
            key = safe_id(a["id"])
            require(key not in out or a == out[key], f"Conflicting asset records for {key}")
            out[key] = a
    return out


def verify_asset(p, a):
    from PIL import Image

    aid = safe_id(a["id"])
    kind = a.get("kind")
    require(kind in ("photo", "screenshot", "video", "ai", "original"), f"{aid}: missing or invalid media kind")
    require(plain(a.get("title")) and _valid_artist(a), f"{aid}: missing title/artist")
    ext_pat = r"\.mp4" if kind == "video" else r"\.(?:png|jpe?g|webp)"
    require(re.fullmatch(r"[\w.-]+" + ext_pat, a["file"], re.I), f"{aid}: unsafe asset path")
    file = p / "assets" / a["file"]
    require(a.get("sha256") == digest(file), f"{aid}: media hash mismatch")
    if kind == "video":
        info = probe(file)
        vs = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
        require(vs and int(vs.get("width") or 0) > 0 and float(vs.get("duration") or info.get("format", {}).get("duration") or 0) > 0.3, f"{aid}: invalid video stream")
    else:
        with Image.open(file) as im:
            im.verify()
    if kind in ("ai", "original"):
        require(a.get("license") == "Original", f"{aid}: supply original work disclosure")
        return
    rec = receipt(p, aid)
    require(
        all(
            a.get(k) == rec[k]
            for k in (
                "file",
                "kind",
                "source_page",
                "title",
                "artist",
                "license",
                "license_url",
                "sha256",
            )
        ),
        f"{aid}: manifest differs from acquisition receipt",
    )
    lic = a["license"]
    require(
        not re.search(r"(^|[^a-z])(nc|nd|unknown|copyrighted)([^a-z]|$)", lic, re.I),
        f"{aid}: forbidden license",
    )
    require(
        re.fullmatch(
            r"CC[ -]BY(?:[ -]SA)?[ -][234]\.0|CC0(?: 1\.0)?|CC-Zero|PD(?:-old(?:-\d+)?|-US(?:-expired|-Gov)?|-China|-India)?|Public[ -]domain(?: mark)?|GODL-India|Pixabay Content License|Pexels License|Unsplash License",
            lic,
            re.I,
        ),
        f"{aid}: license not on allowlist: {lic}",
    )
    if re.match("CC[ -]BY", lic, re.I):
        slug = "by-sa" if "sa" in lic.lower() else "by"
        url = urlsplit(a["license_url"])
        require(
            url.scheme in ("https", "http")
            and url.hostname == "creativecommons.org"
            and url.path.rstrip("/") == f"/licenses/{slug}/{lic[-3:]}",
            f"{aid}: wrong license URL",
        )
    src_host_check = (urlsplit(a.get("source_page", "")).hostname or "").lower()
    dl_host_check = (urlsplit(a.get("download_url", "")).hostname or "").lower()
    if lic.lower() == "pixabay content license":
        require(host_matches(src_host_check, "pixabay.com"), f"{aid}: Pixabay license requires pixabay.com source_page")
        require(host_matches(dl_host_check, "pixabay.com"), f"{aid}: Pixabay license requires pixabay.com download_url")
    elif lic.lower() == "pexels license":
        require(host_matches(src_host_check, "pexels.com"), f"{aid}: Pexels license requires pexels.com source_page")
        require(host_matches(dl_host_check, "pexels.com"), f"{aid}: Pexels license requires pexels.com download_url")
    elif lic.lower() == "unsplash license":
        require(host_matches(src_host_check, "unsplash.com"), f"{aid}: Unsplash license requires unsplash.com source_page")
        require(host_matches(dl_host_check, "unsplash.com"), f"{aid}: Unsplash license requires unsplash.com download_url")
    if kind == "photo":
        src_host = (urlsplit(rec["source_page"]).hostname or "").lower()
        dl_host = (urlsplit(rec["download_url"]).hostname or "").lower()
        valid_commons = (
            rec["method"] == "commons"
            and src_host == "commons.wikimedia.org"
            and dl_host in ("upload.wikimedia.org", "thumb.wikimedia.org")
        )
        valid_inst = (
            rec["method"] in ("loc", "archive_pd")
            and any(host_matches(src_host, d) for d in INSTITUTIONAL_PD_HOSTS)
            and is_institutional_pd(a)
        )
        valid_stock = (
            (rec.get("method") == "pixabay" and host_matches(src_host, "pixabay.com") and host_matches(dl_host, "pixabay.com") and lic.lower() == "pixabay content license")
            or (rec.get("method") == "pexels" and host_matches(src_host, "pexels.com") and host_matches(dl_host, "pexels.com") and lic.lower() == "pexels license")
            or (rec.get("method") == "unsplash" and host_matches(src_host, "unsplash.com") and host_matches(dl_host, "unsplash.com") and lic.lower() == "unsplash license")
        )
        require(
            (valid_commons or valid_inst or valid_stock)
            and https(rec["download_url"])
            and a["download_url"] == rec["download_url"],
            f"{aid}: photo lacks verified archival/stock download evidence",
        )
    elif kind == "video":
        src_host = (urlsplit(rec["source_page"]).hostname or "").lower()
        dl_host = (urlsplit(rec.get("download_url", "")).hostname or "").lower()
        method_ok = (
            (rec.get("method") == "pixabay_video" and host_matches(src_host, "pixabay.com") and host_matches(dl_host, "pixabay.com") and lic.lower() == "pixabay content license")
            or (rec.get("method") == "pexels_video" and host_matches(src_host, "pexels.com") and host_matches(dl_host, "pexels.com") and lic.lower() == "pexels license")
            or (rec.get("method") == "archive_pd" and host_matches(src_host, "archive.org") and host_matches(dl_host, "archive.org"))
            or (rec.get("method") == "commons_video" and src_host == "commons.wikimedia.org" and dl_host in ("upload.wikimedia.org", "thumb.wikimedia.org"))
            or (rec.get("method") == "nasa_pd" and host_matches(src_host, "nasa.gov") and host_matches(dl_host, "nasa.gov"))
        )
        require(
            method_ok and https(rec.get("download_url", "")) and a.get("download_url") == rec.get("download_url"),
            f"{aid}: video lacks verified commercial-safe download evidence",
        )
        require(number(rec.get("motion_delta", 0)) >= 1.2, f"{aid}: video failed anti-fake motion check (delta < 1.2)")
        require(rec.get("framing") in ("full_bleed", "vintage_frame"), f"{aid}: video missing framing tag")
    else:
        require(
            rec["method"] in ("browser", "pdf_proof") and https(rec["final_url"]) and rec["text"].strip(),
            f"{aid}: missing screenshot/pdf proof receipt",
        )


def assets_gate(p, metrics):
    media = manifests(p)
    shots = [dict(s, chapter=c["chapter"]) for c in chapters(p) for s in c["shots"]]
    counts = Counter()
    for s in shots:
        ids = s.get("media_ids", [])
        require(
            isinstance(ids, list) and len(ids) == len(set(ids)),
            f"Duplicate or invalid media_ids @{s['t']}",
        )
        counts.update(ids)
    require(counts, "No declared media")
    require(
        not (counts.keys() - media.keys()), f"Missing media: {sorted(counts.keys() - media.keys())}"
    )
    origins, hashes = {}, {}
    for k in counts:
        a = media[k]
        verify_asset(p, a)
        source = (a.get("source_page") or a["sha256"]).split("#")[0].split("?")[0]
        require(
            source not in origins and a["sha256"] not in hashes,
            f"Duplicate source or bytes under new id {k}",
        )
        origins[source] = hashes[a["sha256"]] = k
        require(counts[k] <= RULES["max_shots_per_source"], f"{k}: reused in {counts[k]} shots")
        # Anti-bypass media integrity check (catches --no-jev bypasses, 4up losers, missing Jev when keyed, & wrong-country metadata!)
        if a["kind"] in ("photo", "video"):
            allow_unscreened = os.environ.get("STUDIO_ALLOW_UNSCREENED_MEDIA") == "1"
            rec_data = receipt(p, k)
            jv = rec_data.get("jev") if isinstance(rec_data.get("jev"), dict) else None
            jv_dec = str((jv or {}).get("decision") or "").upper()
            jv_mode = str((jv or {}).get("mode") or "").lower()
            import sys as _sys
            _scripts = str(ROOT / "scripts")
            if _scripts not in _sys.path:
                _sys.path.insert(0, _scripts)
            _jg = None
            has_jev_key = False
            try:
                import jev_gate as _jg
                has_jev_key = bool(_jg.get_config().get("api_key"))
            except ImportError:
                pass
            if not allow_unscreened:
                if jv_dec in ("BYPASSED_NO_JEV", "AUTO_REJECT", "COUNTRY_MISMATCH", "RUNNER_UP_UNSCREENED") or jv_mode == "4up_runner_up":
                    require(False, f"{k}: blocked media screening status '{jv_dec or jv_mode}' (re-fetch/screen with Jev enabled!)")
                if not jv or jv_mode in ("no_api_key", "no_jev_data", "bypassed"):
                    if has_jev_key:
                        require(False, f"{k} ({a['kind']}): receipt lacks verified Jev verdict while TYPESAFE_API_KEY is configured (re-fetch via media_hub.py/fetch_licensed_video.py with Jev ON!)")
                    print(f"WARN | {k} ({a['kind']}): receipt lacks Jev screening verdict (TYPESAFE_API_KEY unset — offline mode)", flush=True)
                if _jg is not None:
                    mc = _jg.check_metadata_conflict(k.replace("_", " "), "", rec_data.get("title", ""), rec_data.get("tags", ""))
                    if mc:
                        require(False, f"{k}: {mc['reason']} (replace clip — never hide mismatch with vague labels!)")
    metrics["media"] = {
        k: dict(kind=media[k]["kind"], sha256=media[k]["sha256"], shots=n) for k, n in counts.items()
    }
    coverage(p, shots, media, metrics)


def coverage(p, shots, media, metrics):
    dur = real = ai = proof_time = video_time = photo_time = chart_map_time = 0
    pages = set()
    stats = {}
    for s in shots:
        dt = number(s["end"]) - number(s["t"])
        require(dt > 0, "Invalid shot length")
        dur += dt
        ids = s.get("media_ids", [])
        kinds = [media[k]["kind"] for k in ids]
        sourced = sum(k in ("photo", "screenshot", "video") for k in kinds)
        if sourced:
            real += dt
        if "ai" in kinds:
            ai += dt
        if s["kind"] == "screenshot" or "screenshot" in kinds:
            proof_time += dt
        if s["kind"] == "video" or "video" in kinds:
            video_time += dt
        elif s["kind"] in ("photo", "split_photo") or "photo" in kinds:
            photo_time += dt
        elif s["kind"] in ("map", "chart"):
            chart_map_time += dt
        if "screenshot" in kinds:
            require(s["kind"] == "screenshot", "Mark proof shots as screenshot for reading-time gate")
            pages.update(k for k in ids if media[k]["kind"] == "screenshot")
        if s["kind"] == "screenshot":
            require("screenshot" in kinds, "Screenshot shot lacks captured page")
        if s["kind"] in ("photo", "split_photo"):
            require("photo" in kinds, "Photo label requires photographic provenance")
        if s["kind"] == "video":
            require("video" in kinds, "Video shot requires verified video provenance")
        stats[s["chapter"]] = stats.get(s["chapter"], 0) + sourced
    spine_p = p / "storyboard_spine.json"
    genre = str((read(spine_p) if spine_p.is_file() else {}).get("genre") or "documentary").strip().lower()
    proof_cap = float((RULES.get("genre_proof_caps") or {}).get(genre, RULES.get("max_proof_screen_fraction", 0.25)))
    vid_target = float((RULES.get("genre_video_targets") or {}).get(genre, 0.18))
    proof_frac = proof_time / dur
    vid_frac = video_time / dur
    metrics.update(
        real_fraction=real / dur,
        ai_fraction=ai / dur,
        proof_pages=len(pages),
        proof_fraction=round(proof_frac, 4),
        video_fraction=round(vid_frac, 4),
        photo_fraction=round(photo_time / dur, 4),
        chart_map_fraction=round(chart_map_time / dur, 4),
        genre=genre,
    )
    require(
        real / dur >= RULES["min_real_screen_fraction"], f"Only {real / dur:.1%} sourced screen time"
    )
    require(ai / dur <= RULES["max_ai_screen_fraction"], f"AI screen time {ai / dur:.1%} exceeds cap")
    if proof_frac > proof_cap + 1e-6:
        msg = (
            f"Proof screenshot spam: {proof_frac:.1%} exceeds max {proof_cap:.0%} for genre='{genre}' "
            f"(fetch real photos/videos/charts instead of reusing verification screenshots!)"
        )
        if dur >= 30.0:
            require(False, msg)
        print(f"WARN | {msg}", flush=True)
    elif proof_frac > max(0.18, proof_cap - 0.07):
        print(f"WARN | High proof screenshot share: {proof_frac:.1%} (target <= {max(0.18, proof_cap - 0.07):.0%} for balanced cinema)", flush=True)
    if dur >= 30.0 and vid_frac < vid_target - 1e-6:
        print(
            f"WARN | Low moving video B-roll: {vid_frac:.1%} (soft target >= {vid_target:.0%} for genre='{genre}'; "
            f"only add relevant crisp 1080p clips — never force filler!)",
            flush=True,
        )
    for ch in chapters(p):
        floor = MODES[ch["mode"]]["min_media_pm"] * (ch["end"] - ch["start"]) / 60
        require(
            stats[ch["chapter"]] + 1e-6 >= floor, f"{ch['chapter']}: insufficient sourced placements"
        )
    req = read(p / "editorial.json")["requirements"]
    if req["proof"]:
        require(
            len(pages) >= math.ceil(dur * RULES["proof_pages_per_minute"] / 60 - 1e-6),
            "Insufficient distinct proof pages",
        )


def storyboard_gate(p, metrics):
    spine = read(p / "storyboard_spine.json")
    plan = chapters(p)
    require(plan, "No chapters")
    duration = read(p / "words.json")["duration"]
    for k in ("central_question", "hook_promise", "tone_palette", "recurring_motifs"):
        require(plain(spine["story_anchor"].get(k)), f"Complete story_anchor.{k}")
    require(
        len(plan) == len(spine["chapters"]) and abs(spine["duration"] - duration) < 0.12,
        "Wrong spine duration/chapter count",
    )
    cfg = read(p / "editorial.json")
    for k in ("map", "chart", "proof"):
        val = cfg["requirements"].get(k)
        require(
            type(val) == bool and (val or plain(cfg.get("not_applicable", {}).get(k))),
            f"Set requirement or explain why inapplicable: {k}",
        )
    metrics["requirements"] = cfg["requirements"]
    metrics["not_applicable"] = cfg.get("not_applicable", {})
    for pattern in ("timeline", "facts", "manifest"):
        actual = set((p / "work").glob(f"*/{pattern}_*.json"))
        expected = {p / f"work/{safe_id(c['chapter'])}/{pattern}_{c['chapter']}.json" for c in plan}
        require(
            actual == expected or (pattern == "manifest" and actual <= expected),
            f"Unexpected/missing {pattern} files",
        )
    require(len(set(c["chapter"] for c in plan)) == len(plan), "Duplicate chapters")
    prev = 0
    for c, entry in zip(plan, spine["chapters"]):
        cid = safe_id(c["chapter"])
        require(
            all(c[k] == entry[k] for k in ("chapter", "start", "end", "mode"))
            and plain(entry.get("arc_role"))
            and plain(entry.get("hero_style")),
            f"{cid}: storyboard mismatch or missing arc_role",
        )
        require(
            c["mode"] in MODES
            and (
                c["mode"] != "hook"
                or (prev == 0 and c["end"] <= 60.01 and not spine.get("full_video_offset"))
            ),
            f"{cid}: invalid hook placement",
        )
        require(
            abs(number(c["start"]) - prev) < 0.001 and 0 < c["end"] - c["start"] <= 120.01,
            f"{cid}: invalid chapter boundaries",
        )
        require(c["shots"], f"{cid}: no authored shots")
        for s in c["shots"]:
            require(
                abs(number(s["t"]) - prev) < 0.001
                and number(s["end"]) > prev
                and plain(s.get("layout"))
                and plain(s.get("kind")),
                f"{cid}: cut gap, overlap or missing layout at {prev}",
            )
            prev = s["end"]
        require(abs(c["end"] - prev) < 0.001, f"{cid}: shots do not cover chapter")
        errs = check_chapter(cid, c["start"], c["end"], c["shots"], c.get("bridge_sfx", []), c["mode"])
        require(not errs, " | ".join(errs))
        js = find_chapter_js(str(p), cid, None)
        require(js, f"{cid}: missing scene module")
        from pathlib import Path

        require(
            not re.search(
                r"REPLACE WITH|EDITORIAL DOC STUDIO · READY|placeholder_",
                Path(js).read_text("utf8"),
                re.I,
            ),
            f"{cid}: starter scene still present",
        )
        errs, _ = audit_facts_and_numbers(
            str(p), cid, c["start"], c["end"], read(p / f"work/{cid}/facts_{cid}.json"), js
        )
        require(not errs, " | ".join(errs))
    require(
        abs(prev - duration) <= RULES["max_duration_error_seconds"], "Timeline does not cover narration"
    )
    bgm = read(p / "bgm_map.json")
    cat = {r["id"]: r for r in read(ROOT / "library/catalog.json")["bgm"]}
    end = 0
    for t in bgm["bgm_tracks"]:
        key = t["file"].removeprefix("db:")
        require(
            t["file"].startswith("db:")
            and key in cat
            and (ROOT / cat[key]["file"]).is_file()
            and 0 <= number(t["start"]) <= end + 0.01
            and number(t["end"]) > t["start"]
            and number(t["gain"]) > 0,
            "Invalid BGM or gap",
        )
        end = max(end, t["end"])
    require(abs(end - prev) < 0.12, "BGM coverage differs from timeline")
    metrics.update(chapters=len(plan), shots=sum(len(c["shots"]) for c in plan))
