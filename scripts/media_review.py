"""Bind reviewed media to its file, source metadata and permitted editorial uses."""
import hashlib
import json
from pathlib import Path
from urllib.parse import unquote


def fingerprint(path):
    h = hashlib.sha256(path.read_bytes())
    if path.name.endswith(".frames.json"):
        spec = json.loads(path.read_text(encoding="utf8"))
        folder = path.with_suffix("")
        if folder.name != spec["directory"] or spec["count"] < 1:
            raise ValueError("Invalid frame directory/count")
        for i in range(spec["count"]):
            h.update(hashlib.sha256((folder/f"{i:05d}.jpg").read_bytes()).digest())
    return h.hexdigest()


def identity(row):
    keys = ("id", "file", "sha256", "title", "source_page", "license", "artist", "license_url", "download_url")
    if row.get("provider"):
        keys += ("provider", "provider_id")
    return hashlib.sha256(json.dumps([row.get(k) for k in keys]).encode()).hexdigest()


def inspect_asset(row, folder):
    errors = []
    name = row.get("file", "")
    if not name or Path(name).name != name:
        return ["Invalid asset filename"]
    try:
        actual = fingerprint(Path(folder)/name)
    except (OSError, ValueError, KeyError) as e:
        return [f"Unreadable asset: {e}"]
    if actual != row.get("sha256"):
        errors.append("File changed or missing import digest")
    review = row.get("review") or {}
    uses = review.get("uses")
    if (not str(review.get("subject") or "").strip() or not isinstance(uses, list) or not uses
            or any(not isinstance(use, str) or not use.strip() for use in uses)
            or review.get("identity") != identity(row)):
        errors.append("Missing or stale visual/source review")
    if any(not str(row.get(k) or "").strip() for k in ("title", "artist", "license", "source_page")):
        errors.append("Incomplete attribution")
    from fetch_licensed_assets import is_safe_license
    if row.get("provider") != "pexels" and not is_safe_license(str(row.get("license") or ""))[0]:
        errors.append("Review the source license and permitted reuse")
    title = str(row.get("title") or "")
    if row.get("provider") == "pexels":
        from urllib.parse import urlsplit
        if (urlsplit(row.get("source_page") or "").hostname not in ("www.pexels.com", "pexels.com")
                or urlsplit(row.get("download_url") or "").hostname != "images.pexels.com"
                or row.get("license") != "Pexels License" or row.get("license_url") != "https://www.pexels.com/license/"):
            errors.append("Invalid Pexels source or license")
    if title.startswith("File:") and row.get("provider") not in ("openverse_images", "pexels"):
        page = unquote(row.get("source_page") or "").replace("_", " ")
        if not page.endswith(title.replace("_", " ")):
            errors.append("Source title does not match Commons page")
    return errors


def main():
    import argparse
    p = argparse.ArgumentParser(description="Record a visual check AFTER comparing the exact file with its source.")
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--assets", required=True, type=Path)
    p.add_argument("--reviews", required=True, type=Path, help="JSON keyed by asset ID with subject, uses and source_page")
    args = p.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    notes = json.loads(args.reviews.read_text(encoding="utf-8-sig"))
    rows = {a["id"]: a for a in manifest["assets"]}
    for aid, note in notes.items():
        row = rows[aid]
        if not note.get("source_page") or note["source_page"] != row.get("source_page"):
            raise SystemExit(f"{aid}: review needs the exact source_page")
        path = args.assets / row["file"]
        if path.name != row["file"]:
            raise SystemExit("Expected basename")
        row.setdefault("sha256", fingerprint(path))
        row["review"] = dict(note, identity=identity(row))
        errs = inspect_asset(row, args.assets)
        if errs:
            raise SystemExit(f"{aid}: {errs}")
    args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
