#!/usr/bin/env python3
"""Editorial Doc Studio 2. Run from any directory. No force-approve option."""

import argparse
import math
import os
from pathlib import Path
import re
import shutil
import sys
import uuid

from studio.common import (
    GATES,
    ROOT,
    RULES,
    SCRIPTS,
    command,
    digest,
    fingerprint,
    inputs,
    plain,
    read,
    require,
    tool_hash,
    voice,
    write,
)
from studio.editorial import (
    assets_gate,
    chapters,
    inputs_gate,
    manifests,
    research_gate,
    storyboard_gate,
)
from studio.quality import playback, visual

PY = sys.executable
STATIC = dict(
    inputs=inputs_gate, research=research_gate, assets=assets_gate, storyboard=storyboard_gate
)


def prepare(args):
    """Create new project, preserve timing, seed chapter work and review decisions."""
    p = args.project
    require(
        args.audio and args.audio.is_file() and args.title, "prepare needs --audio FILE --title TITLE"
    )
    require(
        not p.exists() or not any(p.iterdir()),
        "Use a new project folder. Existing work is never overwritten.",
    )
    require(not args.script or args.script.is_file(), "Missing script")
    print(
        command(
            PY,
            SCRIPTS / "init_project.py",
            "--project",
            p,
            "--title",
            args.title,
            "--audio",
            args.audio,
            "--mode",
            args.mode,
        )
    )
    cfg = dict(
        requirements=dict(map=True, chart=True, proof=True),
        not_applicable={},
        alignment_note="",
        corrections={},
        numeric_corrections={},
    )
    if args.script:
        dst = p / "input/script.txt"
        shutil.copyfile(args.script, dst)
        cfg["script_sha256"] = digest(dst)
    write(p / "editorial.json", cfg)
    spine = read(p / "storyboard_spine.json")
    dur = spine["duration"]
    first = min(60, dur) if args.mode == "hook" else 0
    n = math.ceil((dur - first) / 120)
    ends = ([first] if first else []) + [
        round(first + (dur - first) * (i + 1) / n, 2) for i in range(n)
    ]
    template = spine["chapters"][0]
    spine["chapters"] = []
    start = 0
    for j, end in enumerate(ends):
        cid = f"ch{j:02}"
        item = dict(
            template,
            chapter=cid,
            start=start,
            end=end,
            mode=args.mode if not j else "body",
            label=cid.upper(),
            full_video_offset=start,
            hero_style="REPLACE",
        )
        spine["chapters"].append(item)
        write(
            p / f"work/{cid}/timeline_{cid}.json",
            dict(
                chapter=cid,
                start=start,
                end=end,
                mode=item["mode"],
                label=cid.upper(),
                shots=[],
                bridge_sfx=[],
            ),
        )
        start = end
    write(p / "storyboard_spine.json", spine)
    transcribe(args)


def transcribe(args):
    p = args.project
    words = p / "words.json"
    if not words.exists():
        t_args = [
            PY,
            SCRIPTS / "transcribe_words.py",
            "--audio",
            voice(p),
            "--out",
            words,
            "--lang",
            args.lang,
            "--model",
            args.model,
            "--workers",
            args.workers,
            "--emit-beats",
            p / "beats.json",
        ]
        script_file = p / "input/script.txt"
        if script_file.is_file():
            t_args.extend(["--script", script_file])
        print(command(*t_args)[-700:])
    require(
        read(words).get("audio_sha256") == digest(voice(p)),
        "Archive stale transcript before re-seeding",
    )
    if not (p / "captions.js").exists() or "Replace with proofread" in (p / "captions.js").read_text(
        "utf8"
    ):
        print(command(PY, SCRIPTS / "make_captions.py", "--words", words, "--out", p / "captions.js"))
    for c in chapters(p):
        cid = c["chapter"]
        dst = p / f"work/{cid}/facts_{cid}.json"
        if not dst.exists():
            print(
                command(
                    PY,
                    SCRIPTS / "extract_facts.py",
                    "--words",
                    words,
                    "--chapter",
                    cid,
                    "--start",
                    c["start"],
                    "--end",
                    c["end"],
                    "--out",
                    dst,
                )
            )
    print(
        "Draft ready. Read references/production.md for research, sourcing and scenes. Run check next."
    )


class Build:
    def __init__(self, p, workers, mode, renderer="auto"):
        self.p, self.workers, self.mode, self.renderer = p, workers, mode, renderer
        self.out = p / ".studio" / uuid.uuid4().hex
        self.out.mkdir(parents=True)
        self.qa = self.out / "qa"
        self.movie = self.out / "candidate.mp4"
        self.report = dict(
            version=2,
            run=self.out.name,
            status="INCOMPLETE",
            mode=mode,
            gates={},
            policy=RULES,
            tool_hash=tool_hash(),
        )
        self.step = "setup"
        self.save()

    def save(self):
        write(self.out / "audit.json", self.report)
        write(
            self.p / ".studio/latest.json",
            dict(run=self.out.name, status=self.report["status"], report=self.out.name + "/audit.json"),
        )

    def gate(self, key, fn):
        self.step = key
        row = self.report["gates"][key] = {"passed": False, "metrics": {}}
        try:
            fn(row["metrics"])
            row["passed"] = True
            print("PASS", key, flush=True)
        except Exception as exc:
            row["error"] = str(exc) or type(exc).__name__
            print("BLOCK", key, row["error"], file=sys.stderr)
        self.save()
        return row["passed"]

    def run(self):
        print("Evidence:", self.out, flush=True)
        self.source = inputs(self.p)
        ok = [self.gate(key, lambda m, fn=fn: fn(self.p, m)) for key, fn in STATIC.items()]
        if not all(ok):
            return self.finish("BLOCKED")
        if self.mode == "check":
            return self.finish("STATIC_CHECKS_ONLY")
        for stage in GATES[len(STATIC) :]:
            if not self.gate(stage, getattr(self, stage)):
                return self.finish("BLOCKED")
        return self.finish("READY_FOR_REVIEW")

    def finish(self, status):
        self.report["status"] = status
        self.save()
        if status == "READY_FOR_REVIEW":
            from publish import decision_template

            write(self.out / "review.json", decision_template(self.out / "audit.json"))
        print(status, self.out / "audit.json")
        return int(status == "BLOCKED")

    def invoke(self, script, *args, name=None):
        runtime = "node" if script.endswith(".mjs") else PY
        return command(runtime, SCRIPTS / script, *args, log=self.out / ((name or self.step) + ".log"))

    def preflight(self, m):
        require(self.source == inputs(self.p), "Project changed during static checks")
        m["inputs_sha256"] = fingerprint(self.source)
        write(self.out / "inputs.json", self.source)
        self.invoke("doctor.py", "--fix")

    def sources(self, m):
        from studio.sources import live

        live(self.p, self.out, self.report, m)

    def compile(self, m):
        p = self.p
        log = self.invoke("build_timeline.py", "--project", p)
        require("BOUNDARY WARNING" not in log, "Compiler warnings. Inspect compile.log")
        self.tl = read(p / "timeline_master.json")
        require(
            not self.tl["boundary_warnings"] and read(p / "facts_master.json")["needs_check"] == 0,
            "Compiled timeline or facts have unresolved issues",
        )
        for c in self.tl["chapters"]:
            self.invoke(
                "validate_chapter.py",
                "--project",
                p,
                "--chapter",
                c["chapter"],
                "--strict-facts",
                name="validate_" + c["chapter"],
            )
        self.compiled = {
            k: digest(p / k)
            for k in (
                "timeline_master.json",
                "timeline_master.js",
                "assets_registry.js",
                "facts_registry.js",
                "chapters_registry.js",
                "assets_manifest.json",
                "audio_plan.json",
                "facts_master.json",
            )
        }
        m["compiled"] = self.compiled

    def visual(self, m):
        tl = self.p / "timeline_master.json"
        self.invoke(
            "qa_project.mjs",
            self.p / "index.html",
            "--pacing",
            tl,
            "--from-timeline",
            tl,
            "--out-dir",
            self.qa,
            "--evidence",
        )
        visual(self.p, self.qa, m)

    def _resolve_renderer(self):
        if self.renderer != "auto":
            return self.renderer
        if (ROOT / "node_modules" / "@napi-rs" / "canvas").is_dir():
            return "native"
        return "chrome"

    def render(self, m):
        self.silent = self.out / "silent.mp4"
        dur = max(1.0, float(self.tl["duration"]))
        engine = self._resolve_renderer()
        chunk_sec = max(8, min(20, math.ceil(dur / self.workers))) if self.workers > 1 else 60
        if engine == "native":
            self.invoke(
                "render_native.mjs",
                self.p / "index.html",
                "--out",
                self.silent,
                "--chunks-dir",
                self.out / "chunks",
                "--fps",
                RULES["fps"],
                "--chunk",
                chunk_sec,
                "--workers",
                self.workers,
                "--crf",
                19,
                "--preset",
                "fast",
            )
        else:
            self.invoke(
                "render_parallel.mjs",
                self.p / "index.html",
                "--out",
                self.silent,
                "--chunks-dir",
                self.out / "chunks",
                "--fps",
                RULES["fps"],
                "--chunk",
                chunk_sec,
                "--workers",
                self.workers,
                "--format",
                "png",
                "--crf",
                19,
                "--preset",
                "fast",
            )
        m["silent_sha256"] = digest(self.silent)
        m["renderer"] = engine
        m["chunk_sec"] = chunk_sec
        m["workers"] = self.workers

    def sound(self, m):
        p = self.p
        log = self.invoke(
            "timeline_to_cues.py",
            "--project",
            p,
            "--voice",
            voice(p),
            "--video",
            self.silent,
            "--out-audio",
            self.movie,
            "--run",
            "--strict-verify",
            "--strict-critique",
            "--ceiling-db",
            "-1.5",
        )
        res = read(self.out / "candidate_resolved_cues.json")
        plan = read(p / "audio_plan.json")
        expected = len(plan["sfx_hits"]) + len(plan.get("ambient_beds", []))
        require(
            expected
            and len(res["cues"]) >= expected
            and "VERIFY: OK" in log
            and res["flags"]["voice_safe"]
            and len(res["base_audio"]) == 2
            and res["voice_key"],
            "Missing verified cues, speech key or BGM",
        )
        critique = re.search(r"CRITIQUE: (FIX|PASS)", log)
        require(critique and critique[1] == "PASS", "Audio critique did not pass")
        shutil.copyfile(p / "audio_critique.md", self.out / "audio_critique.md")
        m.update(cues=len(res["cues"]), critique=critique[1], voice_safe=True)
        self.resolved = res

    def credits(self, m):
        p = self.p
        ids = {k for s in self.tl["shots"] for k in s.get("media_ids", [])}
        media = manifests(p)
        write(self.out / "used.json", dict(assets=[media[k] for k in sorted(ids)]))
        ac = read(p / "audio_credits.json")
        cat = read(ROOT / "library/catalog.json")
        lookup = {(ROOT / s["file"]).resolve(): s["id"] for s in cat["sfx"]}
        ui = (ROOT / "vendor/real-sfx/vendor/node_modules/uisfx").resolve()
        db, ui_used = set(), False
        for cue in self.resolved["cues"]:
            path = Path(cue.get("source_file") or cue["file"]).resolve()
            if path.is_relative_to(ui):
                ui_used = True
            else:
                require(path in lookup, f"Unregistered resolved audio {path.name}")
                db.add(lookup[path])
        if not db:
            ac["sfx"] = []
        else:
            self.invoke(
                "library_db.py",
                "emit-credits",
                "--sfx",
                ",".join(sorted(db)),
                "--out",
                self.out / "resolved.json",
                name="resolve",
            )
            ac["sfx"] = read(self.out / "resolved.json")["sfx"]
        if ui_used:
            ac["sfx"].append(
                dict(pack="uisfx", license="CC0", source_url="https://www.npmjs.com/package/uisfx")
            )
        if "map" not in self.report["gates"]["visual"]["metrics"]["helpers"]:
            ac["maps"] = []
        require(ac["music"] and ac["sfx"], "Missing audio credits")
        for row in ac["music"] + ac["sfx"]:
            require(
                plain(row.get("license")) and plain(row.get("source_url")),
                "Missing audio licence or source",
            )
        write(self.out / "audio.json", ac)
        log = self.invoke(
            "generate_credits.py",
            "--assets",
            self.out / "used.json",
            "--audio",
            self.out / "audio.json",
            "--out-md",
            self.out / "CREDITS.md",
            "--out-yt",
            self.out / "CREDITS.txt",
        )
        require("Warnings: 0" in log, "Unresolved credits warnings")
        sources = sorted(
            set(r["source"] for r in self.report["gates"]["research"]["metrics"]["evidence"])
        )
        for fn in ("CREDITS.md", "CREDITS.txt"):
            with (self.out / fn).open("a", encoding="utf8") as f:
                f.write("\n\nResearch sources\n" + "\n".join(sources) + "\n")
        m.update(assets=len(ids), sources=len(sources), warnings=0)

    def playback(self, m):
        log = self.invoke("verify_mp4.py", "--mp4", self.movie, "--sheet", self.out / "verify.jpg")
        playback(self.movie, self.qa, self.tl["duration"], m, log)

    def integrity(self, m):
        require(self.source == inputs(self.p), "Project changed during build. Re-run.")
        require(
            all(digest(self.p / k) == v for k, v in self.compiled.items()),
            "Compiled input changed during build",
        )
        require(self.report["tool_hash"] == tool_hash(), "Engine or policy changed during build")
        artifacts = [
            "candidate.mp4",
            "CREDITS.md",
            "CREDITS.txt",
            "verify.jpg",
            "qa/qa_report.json",
            "audio_critique.md",
            "inputs.json",
            "used.json",
            "audio.json",
            "candidate_resolved_cues.json",
        ]
        artifacts += [x.relative_to(self.out).as_posix() for x in self.qa.glob("*.jpg")]
        artifacts += [x.name for x in self.out.glob("*.log")]
        self.report["artifacts"] = {k: digest(self.out / k) for k in artifacts}
        m["video_sha256"] = self.report["artifacts"]["candidate.mp4"]


def preview_sound(args):
    """Draft-only fast audio remix against an existing silent.mp4 (never updates latest.json/audit)."""
    p = args.project
    silent = args.silent.resolve() if args.silent else None
    if silent is None:
        candidates = sorted(
            (p / ".studio").glob("*/silent.mp4"),
            key=lambda x: x.stat().st_mtime,
            reverse=True,
        )
        require(candidates, "No silent.mp4 found under .studio/. Run pipeline.py run first or pass --silent FILE.")
        silent = candidates[0]
    require(silent.is_file(), f"Missing silent video: {silent}")
    print(command(PY, SCRIPTS / "build_timeline.py", "--project", p))
    out_mp4 = p / "qa" / "sound_preview.preview.mp4"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    log = command(
        PY,
        SCRIPTS / "timeline_to_cues.py",
        "--project",
        p,
        "--voice",
        voice(p),
        "--video",
        silent,
        "--out-audio",
        out_mp4,
        "--run",
        "--strict-verify",
        "--strict-critique",
        "--ceiling-db",
        "-1.5",
    )
    print(log.strip())
    print(f"DRAFT ONLY: {out_mp4} (not eligible for APPROVED release; run `pipeline.py run` for sealed build.)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "seed", "collect", "check", "run", "preview-sound"])
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--title")
    parser.add_argument("--script", type=Path)
    parser.add_argument("--silent", type=Path)
    parser.add_argument("--lang", default="hi")
    parser.add_argument("--model", default="base")
    parser.add_argument("--mode", choices=["body", "hook"], default="body")
    parser.add_argument("--renderer", choices=["auto", "native", "chrome"], default="auto")
    args = parser.parse_args()
    args.project = args.project.resolve()
    os.environ["EXPLAINER_PYTHON"] = PY
    require(args.workers > 0, "Invalid worker count")
    if args.action == "prepare":
        prepare(args)
        return 0
    require(args.project.is_dir(), "Project missing. Run prepare first.")
    if args.action == "preview-sound":
        preview_sound(args)
        return 0
    if args.action == "collect":
        from studio.sources import collect

        collect(args.project)
        return 0
    if args.action == "seed":
        transcribe(args)
        return 0
    require(not (args.project / ".studio").is_symlink(), "Unsafe .studio directory")
    return Build(args.project, args.workers, args.action, renderer=args.renderer).run()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit(f"BLOCKED: {exc}")
