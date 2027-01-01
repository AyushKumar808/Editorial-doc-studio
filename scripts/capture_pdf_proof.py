#!/usr/bin/env python3
"""
Public PDF Proof Page Renderer (`capture_pdf_proof.py`).
Renders crisp high-DPI page images from public HTTPS PDFs (Supreme Court judgments,
PIB reports, PRS bills, RBI circulars, CIA Reading Room declassified memos) using PyMuPDF (`fitz`).

Outputs:
  - `<out-dir>/<id>.png`           crisp PNG (max side 2400px, zero JPEG text ringing!)
  - `<out-dir>/<id>.targets.json`  pixel-exact highlight rects for `--query` terms
  - `<out-dir>/<id>.receipt.json`  provenance receipt (`method: "pdf_proof"`, text, page, sha256)

Optional `--auto-pick-page --claim "..."`:
  Ranks pages via keyword overlap, and if `TYPESAFE_API_KEY` is configured in `.env`,
  refines top candidate pages via `jev_gate.triage_proof()`!
"""

import argparse
import hashlib
import ipaddress
import json
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import jev_gate

UA = {"User-Agent": "EditorialDocStudio/3.0 (documentary-proof-capture)"}
MAX_PDF_BYTES = 25 * 1024 * 1024


def assert_public_https(url: str):
    u = urllib.parse.urlsplit(url or "")
    if u.scheme != "https" or not u.hostname or "." not in u.hostname or u.username or u.password or u.port not in (None, 443):
        raise ValueError(f"Only public https:// PDF URLs are allowed (got: {url!r})")
    for addr in socket.getaddrinfo(u.hostname, 443):
        ip = ipaddress.ip_address(addr[4][0])
        if not ip.is_global:
            raise ValueError(f"Blocked non-public PDF host address: {u.hostname} -> {ip}")


def download_pdf(url: str, retries: int = 3) -> bytes:
    assert_public_https(url)
    last_err = None
    data = b""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read(MAX_PDF_BYTES + 1)
            break
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 502, 503, 504) and attempt < retries - 1:
                time.sleep(min(12.0, 1.5 * (2 ** attempt)))
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(1.5)
                continue
            raise last_err
    if len(data) > MAX_PDF_BYTES:
        raise ValueError(f"PDF exceeds {MAX_PDF_BYTES // (1024 * 1024)} MB safety cap")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Downloaded URL did not return a valid PDF header (%PDF-)")
    return data


def _pick_best_page(doc, claim: str) -> int:
    q_toks = {t for t in re.findall(r"[\w\u0900-\u097F]{3,}", (claim or "").lower())}
    scored = []
    for i in range(len(doc)):
        txt = doc[i].get_text("text") or ""
        if not txt.strip():
            continue
        t_low = txt.lower()
        ov = sum(1 for tok in q_toks if tok in t_low)
        scored.append((ov, i, txt))
    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored:
        return 0
    top = scored[:6]
    if jev_gate.get_config()["api_key"] and claim:
        tri = jev_gate.triage_proof(claim, [{"id": str(i), "text": txt} for _, i, txt in top])
        best_jev = None
        for row in tri:
            if row.get("ok") and row.get("stance") in ("SUPPORTED", "PARTIAL"):
                sc = (1 if row["stance"] == "SUPPORTED" else 0, row.get("proof_strength", 0.0), row.get("confidence", 0.0))
                if best_jev is None or sc > best_jev[0]:
                    best_jev = (sc, int(row["id"]))
        if best_jev is not None:
            return best_jev[1]
    return top[0][1]


def render_pdf_page(
    pdf_bytes: bytes | None,
    pdf_path: Path | None,
    source_url: str,
    asset_id: str,
    out_dir: Path,
    page_num_1idx: int | None = None,
    queries: list[str] | None = None,
    claim: str = "",
    title: str = "",
    artist: str = "Official Public Record",
    license_name: str = "Public domain",
    license_url: str = "",
    max_side: int = 2400,
) -> dict:
    try:
        import pymupdf as fitz  # PyMuPDF (modern import avoids deprecation warning)
    except ImportError:
        import fitz

    if not re.fullmatch(r"[A-Za-z0-9_-]+", asset_id):
        raise ValueError(f"Unsafe asset id: {asset_id!r}")
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf") if pdf_bytes is not None else fitz.open(str(pdf_path))
    try:
        if len(doc) == 0:
            raise ValueError("PDF has 0 pages")
        if page_num_1idx is not None:
            pidx = max(0, min(len(doc) - 1, int(page_num_1idx) - 1))
        elif claim:
            pidx = _pick_best_page(doc, claim)
        else:
            pidx = 0
        page = doc[pidx]
        rect = page.rect
        scale = min(3.0, max_side / max(rect.width, rect.height, 1.0))
        mat = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        png_path = out_dir / f"{asset_id}.png"
        png_bytes = pix.tobytes("png")
        png_path.write_bytes(png_bytes)
        sha = hashlib.sha256(png_bytes).hexdigest()

        page_text = (page.get_text("text") or "").strip()
        lines = []
        for q in queries or []:
            qs = q.strip()
            if not qs:
                continue
            for r in page.search_for(qs)[:12]:
                lines.append({
                    "kind": "line",
                    "query": qs,
                    "x": int(round(r.x0 * scale)),
                    "y": int(round(r.y0 * scale)),
                    "w": max(1, int(round((r.x1 - r.x0) * scale))),
                    "h": max(1, int(round((r.y1 - r.y0) * scale))),
                    "text": qs[:96],
                })
        # Also include first 15 non-empty lines for optional lookup if no query passed
        if not lines:
            d = page.get_text("dict")
            for blk in d.get("blocks") or []:
                for ln in blk.get("lines") or []:
                    spans = ln.get("spans") or []
                    txt = " ".join(s.get("text", "") for s in spans).strip()
                    if not txt:
                        continue
                    bx = ln["bbox"]
                    lines.append({
                        "kind": "line",
                        "x": int(round(bx[0] * scale)),
                        "y": int(round(bx[1] * scale)),
                        "w": max(1, int(round((bx[2] - bx[0]) * scale))),
                        "h": max(1, int(round((bx[3] - bx[1]) * scale))),
                        "text": txt[:96],
                    })
                    if len(lines) >= 25:
                        break
                if len(lines) >= 25:
                    break

        targets = {
            "id": asset_id,
            "url": source_url,
            "image": png_path.name,
            "page": pidx + 1,
            "image_size": [pix.width, pix.height],
            "lines": lines,
            "bars": [],
            "selectors": [],
        }
        (out_dir / f"{asset_id}.targets.json").write_text(json.dumps(targets, indent=2, ensure_ascii=False), encoding="utf-8")

        receipt = {
            "id": asset_id,
            "file": png_path.name,
            "kind": "screenshot",
            "method": "pdf_proof",
            "source_page": source_url,
            "final_url": source_url,
            "page": pidx + 1,
            "total_pages": len(doc),
            "title": title or f"{Path(urllib.parse.urlsplit(source_url).path).name or asset_id} (p.{pidx + 1})",
            "artist": artist,
            "license": license_name,
            "license_url": license_url,
            "sha256": sha,
            "text": page_text,
        }
        (out_dir / f"{asset_id}.receipt.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
        return receipt
    finally:
        doc.close()


def main():
    p = argparse.ArgumentParser(description="Render exact page of a public HTTPS PDF as crisp proof PNG + targets + receipt")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", help="Public https:// PDF URL")
    src.add_argument("--pdf", help="Local PDF file (for offline testing / pre-downloaded public records)")
    p.add_argument("--id", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--page", type=int, help="1-indexed page number (omit with --auto-pick-page + --claim)")
    p.add_argument("--auto-pick-page", action="store_true")
    p.add_argument("--claim", default="", help="Narration claim to pick the strongest proof page")
    p.add_argument("--query", action="append", default=[], help="Exact phrase to box in targets.json (repeatable)")
    p.add_argument("--title", default="")
    p.add_argument("--artist", default="Official Public Record")
    p.add_argument("--license", required=True, help="Explicit verified license (e.g. 'Public domain', 'GODL-India', 'CC BY 4.0' — never silently assumed!)")
    p.add_argument("--license-url", default="")
    p.add_argument("--source-url", default="", help="Attribution URL when using --pdf")
    p.add_argument("--max-side", type=int, default=2400)
    args = p.parse_args()

    pdf_bytes = None
    pdf_path = None
    src_url = args.url or args.source_url or "https://example.invalid/local.pdf"
    if args.url:
        pdf_bytes = download_pdf(args.url)
    else:
        pdf_path = Path(args.pdf).resolve()
        if not pdf_path.is_file():
            raise SystemExit(f"PDF not found: {pdf_path}")

    rec = render_pdf_page(
        pdf_bytes=pdf_bytes,
        pdf_path=pdf_path,
        source_url=src_url,
        asset_id=args.id,
        out_dir=Path(args.out_dir).resolve(),
        page_num_1idx=None if args.auto_pick_page else (args.page or 1),
        queries=args.query,
        claim=args.claim,
        title=args.title,
        artist=args.artist,
        license_name=args.license,
        license_url=args.license_url,
        max_side=args.max_side,
    )
    print(f"PDF PROOF OK: {rec['file']} (p.{rec['page']}/{rec['total_pages']}, {len(rec['text'])} chars) -> {args.out_dir}")


if __name__ == "__main__":
    main()
