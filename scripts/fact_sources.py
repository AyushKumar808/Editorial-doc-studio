"""Check short evidence excerpts against public articles, tables or JSON before drawing data."""
import argparse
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
    numbers = lambda text: set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))
    if not display or not numbers(display).issubset(numbers(excerpt)):
        if not row.get("derived") or not numbers(excerpt) or len(str(citation.get("calculation") or "").strip()) < 8:
            raise ValueError("Missing displayed number. Document the unit conversion or calculation.")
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
