"""Shared I/O. No shell evaluation, skip flags or project-specific policy overrides."""

import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
GATES = (
    "inputs",
    "research",
    "assets",
    "storyboard",
    "preflight",
    "sources",
    "compile",
    "visual",
    "render",
    "sound",
    "credits",
    "playback",
    "integrity",
)


def reject(value):
    raise ValueError(f"invalid JSON constant {value}")


def unique(entries):
    out = {}
    for k, v in entries:
        if k in out:
            raise ValueError(f"duplicate JSON key {k}")
        out[k] = v
    return out


def read(path):
    return json.loads(
        path.read_text(encoding="utf-8-sig"), parse_constant=reject, object_pairs_hook=unique
    )


RULES = read(ROOT / "production_rules.json")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def fingerprint(d):
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def inputs(project):
    # Include custom JS/data modules as well as source materials. Exclude derived artifacts.
    out = {}
    skip = {".studio", "_chunks", "qa", "node_modules", ".git", "__pycache__"}
    generated = {
        "timeline_master.js",
        "timeline_master.json",
        "assets_registry.js",
        "facts_registry.js",
        "chapters_registry.js",
        "facts_master.json",
        "audio_plan.json",
        "real_sfx_cues.json",
        "audio_credits.json",
        "voice_stem.wav",
        "bgm_stem.wav",
        "_audio_mix.log",
        "audio_critique.md",
    }
    if any((project / "work").glob("*/manifest_*.json")):
        generated.add("assets_manifest.json")
    for base, dirs, names in os.walk(project):
        b = Path(base)
        if b == project:
            dirs[:] = [d for d in dirs if d not in skip]
        for name in dirs + names:
            f = b / name
            require(not f.is_symlink(), f"symlink in project: {f}")
        for name in names:
            if b == project and name in generated:
                continue
            f = b / name
            out[f.relative_to(project).as_posix()] = digest(f)
    return out


def tool_hash():
    files = [
        ROOT / "publish.py",
        ROOT / "pipeline.py",
        ROOT / "production_rules.json",
        ROOT / "package-lock.json",
    ]
    for folder in ("studio", "scripts", "templates", "vendor", "assets", "library"):
        for file in (ROOT / folder).rglob("*"):
            if file.is_file() and file.suffix.lower() in (
                ".py",
                ".js",
                ".mjs",
                ".html",
                ".json",
                ".ttf",
                ".otf",
                ".woff2",
                ".mp3",
            ):
                if file.parent == ROOT / "vendor/real-sfx" and file.name in (
                    "config.json",
                    "library_index.json",
                ):
                    continue
                files.append(file)
    return fingerprint({f.relative_to(ROOT).as_posix(): digest(f) for f in files})


def require(ok, why):
    if not ok:
        raise ValueError(why)


def plain(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and not re.search(
            r"\b(?:replace|placeholder|todo|tbd|unknown|undefined|none)\b|placeholder_", value, re.I
        )
    )


def safe_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value), f"unsafe id {value!r}")
    return value


def number(x):
    require(type(x) in (float, int) and math.isfinite(x), f"expected finite number, got {x!r}")
    return x


def command(*args, log=None):
    run = subprocess.run(
        list(map(str, args)),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
    )
    msg = run.stdout + "\n" + run.stderr
    if log:
        log.write_text(msg, encoding="utf8")
    if run.returncode:
        raise ValueError(f"{Path(str(args[0])).name} exited {run.returncode}: {msg.strip()[-1600:]}")
    return msg


def probe(file):
    return json.loads(
        command("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", file)
    )


def voice(p):
    files = [
        f
        for f in (p / "input").iterdir()
        if f.suffix.lower() in (".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".opus")
    ]
    require(len(files) == 1, "input/ must contain exactly one narration file")
    return files[0]
