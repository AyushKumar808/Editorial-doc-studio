#!/usr/bin/env python3
"""Editorial Doc Studio 2. Run from any directory. No force-approve option."""

import argparse
import math
import os
from pathlib import Path
import re
import shutil
import sys
import time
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
    def __init__(self, p, workers, mode, renderer="auto", reuse_render=False, strict_plan=False, reuse_sources=False):
        self.p, self.workers, self.mode, self.renderer = p, workers, mode, renderer
        self.reuse_render = reuse_render
        self.strict_plan = strict_plan
        self.reuse_sources = reuse_sources
        self.used_cached_sources = False
        self.used_unscreened_media = os.environ.get("STUDIO_ALLOW_UNSCREENED_MEDIA") == "1"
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

    def _preflight_advisories(self):
        free_gb = shutil.disk_usage(self.p).free / (1024 ** 3)
        if free_gb < 1.5:
            print(f"WARN | Low free disk space: {free_gb:.2f} GB (< 1.50 GB recommended for renders)", flush=True)
        audit_p = self.p / "shot_plan_audit.json"
        plan_p = self.p / "shot_plan.json"
        require_plan = bool(self.strict_plan or RULES.get("require_shot_plan_audit"))
        if audit_p.is_file():
            try:
                aud = read(audit_p)
                disputed = aud.get("disputed") or []
                overrides = {}
                if plan_p.is_file():
                    for sh in read(plan_p).get("shots") or []:
                        reason = str(sh.get("override_reason") or "").strip()
                        if len(reason) >= 15:
                            overrides[str(sh.get("id"))] = True
                unresolved = [d.get("id") for d in disputed if str(d.get("id")) not in overrides]
                if unresolved:
                    msg = (
                        f"shot_plan_audit.json has {len(unresolved)} DISPUTED shot(s) without override_reason (>=15 chars): "
                        f"{', '.join(str(x) for x in unresolved[:8])}"
                    )
                    if require_plan:
                        raise RuntimeError(msg)
                    print(f"WARN | {msg} (pass --strict-plan to hard-block)", flush=True)
            except RuntimeError:
                raise
            except Exception as exc:
                if require_plan:
                    raise RuntimeError(f"Could not inspect shot_plan_audit.json ({exc})")
                print(f"WARN | Could not inspect shot_plan_audit.json ({exc})", flush=True)
        elif plan_p.is_file():
            msg = "shot_plan.json exists without shot_plan_audit.json (run scripts/jev_gate.py audit-plan!)"
            if require_plan:
                raise RuntimeError(msg)
            print(f"WARN | {msg}", flush=True)
        else:
            msg = "Missing shot_plan_audit.json — blind Jev director critic was skipped! Run jev_gate.py audit-plan before rendering."
            if require_plan:
                raise RuntimeError(msg)
            print(f"WARN | {msg}", flush=True)

    def run(self):
        print("Evidence:", self.out, flush=True)
        self._preflight_advisories()
        self.source = inputs(self.p)
        ok = [self.gate(key, lambda m, fn=fn: fn(self.p, m)) for key, fn in STATIC.items()]
        if not all(ok):
            return self.finish("BLOCKED")
        if self.mode == "check":
            return self.finish("STATIC_CHECKS_ONLY")
        for stage in GATES[len(STATIC) :]:
            if not self.gate(stage, getattr(self, stage)):
                return self.finish("BLOCKED")
        if self.used_unscreened_media:
            final_status = "DRAFT_UNSCREENED"
        elif self.used_cached_sources:
            final_status = "DRAFT_REUSED_SOURCES"
        else:
            final_status = "READY_FOR_REVIEW"
        return self.finish(final_status)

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

    def _sources_cache_key(self):
        parts = {}
        for pat in ("assets_manifest.json", "work/*/manifest_*.json", "work/*/facts_*.json", "assets/**/*.receipt.json"):
            for f in sorted(self.p.glob(pat)):
                if f.is_file():
                    parts[f.relative_to(self.p).as_posix()] = digest(f)
        # Also detect silent on-disk replacement of referenced media files without rewriting receipts.
        assets_dir = self.p / "assets"
        if assets_dir.is_dir():
            for f in sorted(assets_dir.rglob("*")):
                if f.is_file() and not f.name.endswith(".receipt.json"):
                    st = f.stat()
                    parts["stat:" + f.relative_to(self.p).as_posix()] = [st.st_size, st.st_mtime_ns]
        return fingerprint({"sources_v1": parts, "tool_hash": self.report["tool_hash"]})

    def sources(self, m):
        cache_p = self.p / ".studio" / "sources_cache.json"
        key = self._sources_cache_key()
        if self.reuse_sources and cache_p.is_file():
            try:
                cached = read(cache_p)
                age = time.time() - float(cached.get("ts", 0))
                if cached.get("key") == key and 0 <= age <= 1800:
                    m.update(cached.get("metrics") or {})
                    m["reused_sources_cache"] = True
                    m["cache_age_sec"] = round(age, 1)
                    self.used_cached_sources = True
                    print(f"WARN | --reuse-sources hit (age={age:.0f}s) — run marked DRAFT_REUSED_SOURCES; final seal requires live check!", flush=True)
                    return
            except Exception:
                pass
        from studio.sources import live

        live(self.p, self.out, self.report, m)
        write(cache_p, {"key": key, "ts": time.time(), "metrics": dict(m)})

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

    def _visual_hash(self, engine):
        import hashlib
        h = hashlib.sha256()
        h.update(f"visual-reuse-v1:{engine}:{RULES['width']}x{RULES['height']}@{RULES['fps']}:".encode())
        rels = [
            "index.html", "captions.js", "timeline_master.js",
            "assets_registry.js", "facts_registry.js", "data_registry.js", "chapters_registry.js",
        ]
        files = [self.p / r for r in rels if (self.p / r).is_file()]
        if (self.p / "chapters").is_dir():
            files += sorted((self.p / "chapters").glob("*.js"))
        if (self.p / "assets").is_dir():
            files += sorted(
                f for f in (self.p / "assets").iterdir()
                if f.is_file() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".mp4")
            )
        for sf in (
            SCRIPTS / "doc_engine.js",
            SCRIPTS / "render_native.mjs",
            SCRIPTS / "render_parallel.mjs",
            ROOT / "vendor" / "stage.js",
            ROOT / "vendor" / "motion.js",
            ROOT / "vendor" / "player.js",
            ROOT / "assets" / "asia_geo.js",
        ):
            if sf.is_file():
                files.append(sf)
        if (ROOT / "vendor" / "fonts").is_dir():
            files += sorted((ROOT / "vendor" / "fonts").glob("*"))
        for f in files:
            h.update(f.name.encode("utf-8", errors="replace"))
            h.update(b":")
            h.update(digest(f).encode("ascii"))
            h.update(b"\n")
        return h.hexdigest()

    def render(self, m):
        self.silent = self.out / "silent.mp4"
        dur = max(1.0, float(self.tl["duration"]))
        engine = self._resolve_renderer()
        vhash = self._visual_hash(engine)
        last_meta_path = self.p / ".studio" / "last_render.json"
        if self.reuse_render and last_meta_path.is_file():
            try:
                last = read(last_meta_path)
                prev_mp4 = self.p / ".studio" / last["run"] / "silent.mp4"
                if (
                    last.get("visual_inputs_sha256") == vhash
                    and prev_mp4.is_file()
                    and digest(prev_mp4) == last.get("silent_sha256")
                ):
                    shutil.copy2(prev_mp4, self.silent)
                    m.update(
                        silent_sha256=last["silent_sha256"],
                        visual_inputs_sha256=vhash,
                        renderer=engine,
                        reused_render=True,
                        reused_from=last["run"],
                    )
                    print(f"REUSED silent.mp4 from {last['run']} (visual hash matched)", flush=True)
                    return
                print("REUSE REJECTED (visual inputs or cached silent.mp4 changed) -> re-rendering", flush=True)
            except Exception as exc:
                print(f"REUSE REJECTED ({exc}) -> re-rendering", flush=True)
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
        s_sha = digest(self.silent)
        m["silent_sha256"] = s_sha
        m["visual_inputs_sha256"] = vhash
        m["renderer"] = engine
        m["reused_render"] = False
        m["chunk_sec"] = chunk_sec
        m["workers"] = self.workers
        write(
            last_meta_path,
            dict(run=self.out.name, silent_sha256=s_sha, visual_inputs_sha256=vhash, renderer=engine),
        )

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
        local_sfx_root = (p / "assets" / "sfx").resolve()
        db, ui_used, local_sfx_rows, seen_local = set(), False, [], set()
        for cue in self.resolved["cues"]:
            raw_path = Path(cue.get("source_file") or cue["file"])
            path = raw_path.resolve()
            if path.is_relative_to(ui):
                ui_used = True
            elif path in lookup:
                db.add(lookup[path])
            elif not raw_path.is_symlink() and path.is_relative_to(local_sfx_root) and path.is_file():
                if path in seen_local:
                    continue
                rec_path = path.with_suffix(".receipt.json")
                require(rec_path.is_file() and not rec_path.is_symlink(), f"Missing receipt for local SFX {path.name}")
                rec = read(rec_path)
                lic = str(rec.get("license") or "").strip()
                src_page = str(rec.get("source_page") or rec.get("source_url") or "").strip()
                require(
                    rec.get("kind") == "sfx"
                    and rec.get("sha256") == digest(path)
                    and plain(lic)
                    and src_page.startswith("https://")
                    and not re.search(r"(?:^|[^a-z])(nc|nd|unknown|copyrighted)([^a-z]|$)", lic, re.I)
                    and re.fullmatch(
                        r"CC[ -]BY(?:[ -]SA)?[ -][234]\.0|CC0(?: 1\.0)?|CC-Zero|PD(?:-old(?:-\d+)?|-US|-China|-India)?|Public[ -]domain(?: mark)?|Mixkit(?: Sound Effects)? Free(?: License)?|Pixabay Content License",
                        lic,
                        re.I,
                    ),
                    f"Invalid license/receipt/hash for local SFX {path.name}",
                )
                local_sfx_rows.append(
                    dict(
                        pack=rec.get("pack") or rec.get("title") or path.name,
                        title=rec.get("title") or path.name,
                        artist=rec.get("artist") or "",
                        license=lic,
                        license_url=rec.get("license_url") or "",
                        source_url=src_page,
                        attribution=rec.get("attribution") or "",
                    )
                )
                seen_local.add(path)
            else:
                require(False, f"Unregistered resolved audio {path.name}")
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
        if local_sfx_rows:
            ac["sfx"].extend(local_sfx_rows)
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
        SCRIPTS / "autotune_sfx.py",
        "--project",
        p,
        "--voice",
        voice(p),
        "--video",
        silent,
        "--out-audio",
        out_mp4,
        "--max-rounds",
        "2",
        "--voice-depth",
        "normal",
        "--ceiling-db",
        "-1.5",
    )
    print(log.strip())
    print(f"DRAFT ONLY (auto-tuned via autotune_sfx.py <=2 rounds): {out_mp4} (not eligible for APPROVED release; run `pipeline.py run` for sealed build.)")


def _dir_size(path):
    if path.is_file():
        return path.stat().st_size
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())
    return 0


def finalize_project(args):
    """After user likes the video: SHA-256 copy final bundle -> final/, then remove scratch files."""
    p = args.project
    require(not p.is_symlink(), "Unsafe symlink project path")
    studio = p / ".studio"
    require(studio.is_dir() and not studio.is_symlink(), "Missing or unsafe .studio directory")
    latest = read(studio / "latest.json")
    run_id = latest.get("run") or ""
    require(run_id and re.fullmatch(r"[0-9a-f]{32}", run_id), "Invalid latest run ID")
    run_dir = studio / run_id
    require(run_dir.is_dir() and not run_dir.is_symlink(), "Latest run directory missing")
    aud = read(run_dir / "audit.json")
    status = aud.get("status")
    allowed_statuses = ("APPROVED", "READY_FOR_REVIEW") if args.allow_unapproved else ("APPROVED",)
    require(
        status in allowed_statuses,
        f"Refusing to finalize status='{status}' (default requires APPROVED after publish.py signing; pass --allow-unapproved only for draft cleanup that forfeits signing!)",
    )
    if status == "READY_FOR_REVIEW":
        print("WARN | --allow-unapproved set: deleting .studio/ prevents later publish.py APPROVED signing for this run!", flush=True)
    art = aud.get("artifacts") or {}
    keep_names = ["candidate.mp4", "CREDITS.txt", "CREDITS.md", "verify.jpg"]
    for name in ("candidate.mp4", "CREDITS.txt", "CREDITS.md"):
        src = run_dir / name
        require(src.is_file() and not src.is_symlink(), f"Missing final artifact: {name}")
        expected = art.get(name)
        require(expected and digest(src) == expected, f"SHA-256 mismatch on source {name}")

    final_dir = p / "final"
    require(not final_dir.is_symlink(), "Unsafe final directory symlink")

    # Build exact removal list (never touches `final/`!)
    to_remove = []
    if args.video_only:
        for item in sorted(p.iterdir()):
            if item.name == "final":
                continue
            to_remove.append(item)
    else:
        for rel in (
            ".studio", "qa", "voice_stem.wav", "bgm_stem.wav",
            "audio_critique.md", "_audio_mix.log", "real_sfx_cues.json",
        ):
            t = p / rel
            if t.exists():
                to_remove.append(t)
        if (p / "assets").is_dir():
            for pat in ("*.targets.json", "*_strip.jpg"):
                to_remove.extend(sorted((p / "assets").glob(pat)))
        if (p / "work").is_dir():
            for pat in ("*/assets_preview.jpg", "*/downloads.json"):
                to_remove.extend(sorted((p / "work").glob(pat)))

    total_bytes = sum(_dir_size(x) for x in to_remove)
    mode_lbl = "video-only" if args.video_only else "keep-sources"
    if args.dry_run:
        print(f"DRY RUN finalize ({mode_lbl}) | run={run_id} status={status}")
        print(f"  KEEP -> {final_dir} ({{candidate.mp4, CREDITS.txt, CREDITS.md, audit.json, verify.jpg}})")
        print(f"  REMOVE {len(to_remove)} item(s) ({total_bytes / (1024 ** 2):.2f} MB):")
        for item in to_remove[:20]:
            print(f"    - {item.relative_to(p).as_posix()} ({_dir_size(item) / (1024 ** 2):.2f} MB)")
        if len(to_remove) > 20:
            print(f"    ... +{len(to_remove) - 20} more")
        return

    # 1) Copy & SHA-256 verify final bundle BEFORE deleting a single byte!
    final_dir.mkdir(parents=True, exist_ok=True)
    for name in keep_names:
        src = run_dir / name
        if not src.is_file():
            continue
        dst = final_dir / name
        shutil.copy2(src, dst)
        if name in art:
            require(digest(dst) == art[name], f"Copy verification failed for {name}")
    shutil.copy2(run_dir / "audit.json", final_dir / "audit.json")
    require(digest(final_dir / "audit.json") == digest(run_dir / "audit.json"), "Copy verification failed for audit.json")

    # 2) Safe cleanup strictly inside args.project
    proj_resolved = p.resolve()
    freed = 0
    for item in to_remove:
        resolved_item = item.resolve()
        require(proj_resolved in resolved_item.parents, f"Refusing path outside project: {item}")
        if not item.exists() and not item.is_symlink():
            continue
        freed += _dir_size(item)
        if item.is_dir() and not item.is_symlink():
            shutil.rmtree(item)
        else:
            item.unlink()
    print(f"FINALIZED ({mode_lbl}) | kept={final_dir} | freed={freed / (1024 ** 2):.2f} MB | verified candidate.mp4 sha256={art['candidate.mp4'][:12]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "seed", "collect", "check", "run", "preview-sound", "finalize"])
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
    parser.add_argument("--reuse-render", action="store_true", help="Reuse last silent.mp4 when visual_inputs_sha256 matches byte-for-byte")
    parser.add_argument("--video-only", action="store_true", help="For finalize: keep ONLY final/ (video + credits + audit + verify.jpg)")
    parser.add_argument("--dry-run", action="store_true", help="For finalize: preview items and MB to remove without deleting anything")
    parser.add_argument("--allow-unapproved", action="store_true", help="For finalize: explicitly permit cleanup of READY_FOR_REVIEW (forfeits later publish.py signing)")
    parser.add_argument("--strict-plan", action="store_true", help="Hard-block pipeline if shot_plan_audit.json is missing or has unresolved DISPUTED shots")
    parser.add_argument("--allow-unscreened-media", action="store_true", help="Explicitly bypass BYPASSED_NO_JEV / country-mismatch asset checks (not recommended)")
    parser.add_argument("--reuse-sources", action="store_true", help="Draft-only 30m TTL cache for sources gate (stamps DRAFT_REUSED_SOURCES — ineligible for APPROVED release!)")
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
    if args.action == "finalize":
        finalize_project(args)
        return 0
    if args.action == "collect":
        from studio.sources import collect

        collect(args.project)
        return 0
    if args.action == "seed":
        transcribe(args)
        return 0
    require(not (args.project / ".studio").is_symlink(), "Unsafe .studio directory")
    if args.allow_unscreened_media:
        print("WARN | --allow-unscreened-media set: Jev bypass / country-mismatch blocks are disabled for this run!", flush=True)
        os.environ["STUDIO_ALLOW_UNSCREENED_MEDIA"] = "1"
    return Build(args.project, args.workers, args.action, renderer=args.renderer, reuse_render=args.reuse_render, strict_plan=args.strict_plan, reuse_sources=args.reuse_sources).run()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit(f"BLOCKED: {exc}")
