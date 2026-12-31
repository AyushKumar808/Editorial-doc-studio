"""Check short evidence excerpts against public articles, tables or JSON before drawing data."""
import argparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, urldefrag
from fetch_licensed_assets import _http_get


def normalize(text):
    return " ".join(str(text).split()).casefold()


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "template"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "template"}:
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def check_url(url):
    p = urlsplit(url)
    host = p.hostname or ""
    if (p.scheme != "https" or "." not in host or p.username or p.password or
        any(host == h or host.endswith("." + h) for h in
            ("pexels.com", "openverse.org", "example.com", "example.org", "example.net", "localhost", "local", "invalid"))):
        raise ValueError("Supply a public HTTPS data source. Stock pages cannot substantiate a claim.")


def read_page(url):
    check_url(url)
    raw = _http_get(urldefrag(url).url).decode("utf-8-sig", errors="replace")
    if raw.lstrip().startswith("<"):
        parser = Page()
        parser.feed(raw)
        raw = " ".join(parser.parts)
    return normalize(raw)


def signature(row):
    # Bind the checked receipt to this fact, its display and its citation.
    return hashlib.sha256(json.dumps({k: v for k, v in row.items() if k != "source_check"},
                                     sort_keys=True).encode()).hexdigest()


def checked(row):
    receipt = row.get("source_check") or {}
    return bool(row.get("citation") and row.get("status") == "verified" and receipt.get("checked_at")
                and receipt.get("signature") == signature(row))


def compute(row, excerpt, display):
    """Decimal arithmetic from source operands. No authored code is evaluated."""
    calc = row["citation"].get("calculation") or {}
    if not isinstance(calc, dict):
        raise ValueError("Expected calculation {op, inputs, places, scale}")
    try:
        inputs = [Decimal(str(x).replace(",","")) for x in calc["inputs"]]
        available = {Decimal(x) for x in re.findall(r"-?\d+(?:\.\d+)?",excerpt.replace(",",""))}
        if not inputs or not set(inputs).issubset(available):
            raise ValueError("Calculation operands must occur in the cited excerpt")
        op = calc["op"]
        if op == "sum":
            result = sum(inputs)
        elif op == "convert" and len(inputs) == 1:
            result = inputs[0]
        elif op in ("difference","ratio","growth") and len(inputs)==2:
            a,b = inputs
            result = a-b if op=="difference" else a/b if op=="ratio" else (a-b)/b
        else:
            raise ValueError("Expected sum, convert, difference, ratio or growth")
        scale = int(calc.get("scale",0))
        places = int(calc.get("places",0))
        if abs(scale)>15 or not 0<=places<=8:
            raise ValueError("Invalid decimal scale or precision")
        value = result.scaleb(scale).quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_UP)
        values = re.findall(r"-?\d+(?:\.\d+)?",display.replace(",",""))
        if len(values)!=1 or value != Decimal(values[0]):
            raise ValueError(f"Derived display mismatch, expected {value}")
    except (KeyError, TypeError, ArithmeticError, InvalidOperation) as exc:
        raise ValueError(f"Invalid calculation: {exc}") from exc


def verify(row, cache):
    citation = row["citation"]
    for key in ("publisher", "url", "locator", "excerpt"):
        if not str(citation.get(key) or "").strip():
            raise ValueError("Missing citation." + key)
    url = citation["url"]
    check_url(url)
    excerpt = normalize(citation["excerpt"])
    if len(excerpt) < 8:
        raise ValueError("Include the row or claim context with the value")
    if url not in cache:
        cache[url] = read_page(url)
    if excerpt not in cache[url]:
        raise ValueError("Excerpt missing from source. Inspect the exact row and revision.")
    display = str(row.get("display") or row.get("display_value") or row.get("value") or "")
    for field, term in (citation.get("scope") or {}).items():
        if not str(term).strip() or normalize(term) not in excerpt:
            raise ValueError(f"Missing source context for {field}")
    def numbers(text):
        return set(re.findall(r"(?<!\d)-?\d+(?:\.\d+)?",text.replace(",", "").replace("−","-")))
    if not row.get("derived") and "%" in display:
        for amount in re.findall(r"(-?\d+(?:\.\d+)?)\s*%",display.replace(",","")):
            if not re.search(r"(?<![\d.\-])"+re.escape(amount)+r"\s*(?:%|percent\b|per cent\b)",excerpt.replace(",","").replace("−","-")):
                raise ValueError("Percentage missing or wrong unit in cited row")
    if row.get("derived"):
        compute(row,excerpt,display)
    elif not display or not numbers(display).issubset(numbers(excerpt)):
        raise ValueError("Missing displayed number. Verify the unit and the cited row.")
    elif not numbers(display) and normalize(display) not in excerpt:
        raise ValueError("Displayed text is absent from the cited row")
    row["source_check"] = dict(checked_at=datetime.now(timezone.utc).isoformat(), signature=signature(row))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--facts", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.facts.read_text(encoding="utf-8-sig"))
    cache, errors = {}, []
    for row in data["facts"]:
        if not row.get("citation"):
            continue
        row.pop("source_check", None)
        try:
            verify(row, cache)
        except (OSError, ValueError, TypeError) as exc:
            errors.append(f"{row.get('id')}: {exc}")
    tmp = args.facts.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    tmp.replace(args.facts)
    print(f"Checked {len(cache)} pages, {len(errors)} errors")
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
