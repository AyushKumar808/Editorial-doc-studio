#!/usr/bin/env python3
"""
Verified Hard-Data & Time-Series Chart Engine (`fetch_data.py`).
Pulls official structured statistical series directly from zero-key public APIs
so `drawLineChart()` and `drawIsoBar()` plot EXACT verified arrays (zero Wikipedia rounding!):

  - `worldbank`: World Bank Open Data API v2 (CC BY 4.0, 1960+, NO key)
  - `owid`:      Our World in Data Grapher CSV (CC BY 4.0, 1800s+, NO key)
  - `imf`:       IMF DataMapper JSON API (attribution required, NO key)

Outputs:
  - `<out-dir>/data_<id>.json`          clean sorted series + metadata + sha256
  - `<out-dir>/data_<id>.receipt.json`  provenance receipt (`method: "data_api"`)
  - Optional `--emit-js <project>/data_registry.js` exporting `DATA` for chapters/chXX.js!
"""

import argparse
import csv
import hashlib
import io
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = {"User-Agent": "EditorialDocStudio/3.0 (https://github.com/AyushKumar808/Editorial-doc-studio; data-verification)"}


def _http_get_bytes(url: str, timeout: int = 35, retries: int = 2) -> bytes:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last_err = e
            if attempt < retries - 1:
                import time
                time.sleep(1.5)
    raise last_err


def fetch_worldbank(indicator: str, countries: list[str], start: int, end: int) -> dict:
    iso = ";".join(c.strip().upper() for c in countries if c.strip())
    url = (
        f"https://api.worldbank.org/v2/country/{urllib.parse.quote(iso)}/indicator/{urllib.parse.quote(indicator)}"
        f"?format=json&date={int(start)}:{int(end)}&per_page=1000"
    )
    raw = _http_get_bytes(url)
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, list) or len(payload) < 2 or not payload[1]:
        raise ValueError(f"World Bank returned no rows for {indicator} ({iso} {start}-{end})")
    series = {}
    label = indicator
    for row in payload[1]:
        val = row.get("value")
        yr = row.get("date")
        code = (row.get("countryiso3code") or (row.get("country") or {}).get("id") or "").upper()
        if row.get("indicator", {}).get("value"):
            label = row["indicator"]["value"]
        if val is None or not yr or not code:
            continue
        series.setdefault(code, []).append([int(yr), round(float(val), 4)])
    for code in series:
        series[code].sort(key=lambda x: x[0])
    return {
        "source": "worldbank",
        "indicator": indicator,
        "label": label,
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "source_page": f"https://data.worldbank.org/indicator/{urllib.parse.quote(indicator)}",
        "download_url": url,
        "series": series,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
    }


def fetch_owid(slug: str, countries: list[str], start: int, end: int) -> dict:
    url = f"https://ourworldindata.org/grapher/{urllib.parse.quote(slug)}.csv"
    raw = _http_get_bytes(url)
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    cols = reader.fieldnames or []
    value_cols = [c for c in cols if c not in ("Entity", "Code", "Year")]
    if not value_cols:
        raise ValueError(f"OWID CSV '{slug}' has no value column (cols={cols})")
    val_col = value_cols[0]
    wanted = {c.strip().lower() for c in countries if c.strip()}
    series = {}
    for row in reader:
        ent = (row.get("Entity") or "").strip()
        code = (row.get("Code") or "").strip().upper()
        yr_s = (row.get("Year") or "").strip()
        val_s = (row.get(val_col) or "").strip()
        if not yr_s or not val_s:
            continue
        if wanted and (code.lower() not in wanted and ent.lower() not in wanted):
            continue
        yr = int(float(yr_s))
        if yr < start or yr > end:
            continue
        try:
            v = round(float(val_s), 4)
        except ValueError:
            continue
        key = code or ent
        series.setdefault(key, []).append([yr, v])
    if not series:
        raise ValueError(f"OWID '{slug}' matched 0 rows for countries={countries} {start}-{end}")
    for key in series:
        series[key].sort(key=lambda x: x[0])
    return {
        "source": "owid",
        "indicator": slug,
        "label": val_col,
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "source_page": f"https://ourworldindata.org/grapher/{urllib.parse.quote(slug)}",
        "download_url": url,
        "series": series,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
    }


def fetch_imf(indicator: str, countries: list[str], start: int, end: int) -> dict:
    iso = "/".join(c.strip().upper() for c in countries if c.strip())
    url = f"https://www.imf.org/external/datamapper/api/v1/{urllib.parse.quote(indicator)}/{iso}"
    raw = _http_get_bytes(url)
    payload = json.loads(raw.decode("utf-8"))
    values = ((payload.get("values") or {}).get(indicator)) or {}
    if not values:
        raise ValueError(f"IMF DataMapper returned no values for {indicator}/{iso}")
    wanted = {c.strip().upper() for c in countries if c.strip()}
    series = {}
    for code, year_map in values.items():
        if not isinstance(year_map, dict):
            continue
        if wanted and code.upper() not in wanted:
            continue
        pts = []
        for yr_s, v in year_map.items():
            try:
                yr = int(yr_s)
                if start <= yr <= end and v is not None:
                    pts.append([yr, round(float(v), 4)])
            except (ValueError, TypeError):
                continue
        if pts:
            pts.sort(key=lambda x: x[0])
            series[code.upper()] = pts
    if not series:
        raise ValueError(f"IMF DataMapper had 0 rows in {start}-{end} for {indicator}/{iso}")
    return {
        "source": "imf",
        "indicator": indicator,
        "label": indicator,
        "license": "IMF Data (attribution required)",
        "license_url": "https://www.imf.org/external/terms.htm",
        "source_page": f"https://www.imf.org/external/datamapper/{urllib.parse.quote(indicator)}",
        "download_url": url,
        "series": series,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
    }


def emit_data_registry(assets_dir: Path, out_js: Path) -> int:
    entries = {}
    for fp in sorted(assets_dir.glob("data_*.json")):
        if fp.name.endswith(".receipt.json"):
            continue
        d = json.loads(fp.read_text(encoding="utf-8-sig"))
        did = d.get("id") or fp.stem.removeprefix("data_")
        entries[did] = {
            "source": d.get("source"),
            "indicator": d.get("indicator"),
            "label": d.get("label"),
            "license": d.get("license"),
            "source_page": d.get("source_page"),
            "series": d.get("series", {}),
        }
    js = (
        "// AUTO-GENERATED by scripts/fetch_data.py — DO NOT EDIT MANUALLY!\n"
        "// Import in chapters/chXX.js to plot exact verified API arrays.\n"
        "export const DATA = " + json.dumps(entries, indent=2, ensure_ascii=False) + ";\n"
    )
    out_js.parent.mkdir(parents=True, exist_ok=True)
    out_js.write_text(js, encoding="utf-8")
    return len(entries)


def main():
    p = argparse.ArgumentParser(description="Fetch verified World Bank / OWID / IMF time-series data")
    p.add_argument("--source", required=True, choices=["worldbank", "owid", "imf"])
    p.add_argument("--id", required=True, help="Short dataset id (e.g. gdp_ind_chn)")
    p.add_argument("--indicator", required=True, help="World Bank code (NY.GDP.MKTP.CD), OWID slug, or IMF code (NGDP_RPCH)")
    p.add_argument("--countries", default="IND,CHN", help="Comma-separated ISO3 codes or OWID entity names")
    p.add_argument("--start", type=int, default=1960)
    p.add_argument("--end", type=int, default=2027)
    p.add_argument("--out-dir", required=True, help="Project assets/ directory")
    p.add_argument("--emit-js", help="Optional path to auto-generate <project>/data_registry.js")
    args = p.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.id):
        raise SystemExit(f"Unsafe dataset id: {args.id}")
    countries = [c.strip() for c in args.countries.split(",") if c.strip()]

    if args.source == "worldbank":
        data = fetch_worldbank(args.indicator, countries, args.start, args.end)
    elif args.source == "owid":
        data = fetch_owid(args.indicator, countries, args.start, args.end)
    else:
        data = fetch_imf(args.indicator, countries, args.start, args.end)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    data_name = f"data_{args.id}.json"
    data_path = out_dir / data_name
    rec_path = out_dir / f"data_{args.id}.receipt.json"

    row_count = sum(len(v) for v in data["series"].values())
    doc = {
        "id": args.id,
        "file": data_name,
        **data,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "row_count": row_count,
    }
    raw_doc = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    data_path.write_bytes(raw_doc)
    file_sha = hashlib.sha256(raw_doc).hexdigest()

    receipt = {
        "id": f"data_{args.id}",
        "kind": "data",
        "method": "data_api",
        "file": data_name,
        "source": data["source"],
        "indicator": data["indicator"],
        "source_page": data["source_page"],
        "download_url": data["download_url"],
        "license": data["license"],
        "license_url": data["license_url"],
        "retrieved_at": doc["retrieved_at"],
        "row_count": row_count,
        "sha256": file_sha,
    }
    rec_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    msg = f"DATA OK: {data_path.name} ({args.source}:{args.indicator}, {len(data['series'])} series, {row_count} rows, {data['license']})"
    if args.emit_js:
        n = emit_data_registry(out_dir, Path(args.emit_js).resolve())
        msg += f" | emitted {Path(args.emit_js).name} ({n} datasets)"
    print(msg)


if __name__ == "__main__":
    main()
