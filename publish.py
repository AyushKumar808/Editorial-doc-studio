#!/usr/bin/env python3
"""Run only on the release host, under a separate identity, from a trusted copy."""

import argparse
from pathlib import Path
import re
import shutil
import sys
import tempfile

from studio.common import (
    ROOT,
    RULES,
    GATES,
    command,
    digest,
    inputs,
    read,
    require,
    safe_id,
    tool_hash,
    write,
)

PUBLIC_KEY = ROOT / "reviewer.pem"
CHECKS = (
    "narration_and_captions",
    "claims_and_context",
    "media_authenticity_and_rights",
    "visual_relevance_and_label_accuracy",
    "sound_and_qa_warnings",
    "complete_playback",
)


def decision_template(audit):
    return dict(
        audit_sha256=digest(audit),
        decision="PENDING",
        reviewer="",
        reviewed={k: False for k in CHECKS},
        notes="",
    )


def verify(p, run):
    require(
        run.is_dir() and not run.is_symlink() and not run.parent.is_symlink(), "Missing or linked run"
    )
    audit = read(run / "audit.json")
    require(
        audit["version"] == 2
        and audit["status"] == "READY_FOR_REVIEW"
        and audit["mode"] == "run"
        and audit["run"] == run.name,
        "Run is not reviewable",
    )
    require(
        audit["policy"] == RULES and audit["tool_hash"] == tool_hash(),
        "Policy or trusted engine changed",
    )
    require(
        set(audit["gates"]) == set(GATES) and all(audit["gates"][k]["passed"] is True for k in GATES),
        "Missing or failed gate",
    )
    require(
        audit["gates"]["sound"]["metrics"]["critique"] == "PASS"
        and audit["gates"]["credits"]["metrics"]["warnings"] == 0,
        "Unresolved audio or rights findings",
    )
    files = audit["artifacts"]
    for k in (
        "inputs.json",
        "candidate.mp4",
        "CREDITS.txt",
        "CREDITS.md",
        "qa/qa_report.json",
        "verify.jpg",
        "audio_critique.md",
        "candidate_resolved_cues.json",
        "used.json",
        "audio.json",
    ):
        require(k in files, f"Missing artifact {k}")
    for name, hash_value in files.items():
        require(
            re.fullmatch(r"(?:qa/)?[a-zA-Z0-9_.-]+", name) and Path(name).name not in ("..", "."),
            "Invalid artifact name",
        )
        path = run / name
        require(
            path.resolve().is_relative_to(run.resolve())
            and path.is_file()
            and not path.is_symlink()
            and digest(path) == hash_value,
            f"Altered artifact: {name}",
        )
    require(inputs(p) == read(run / "inputs.json"), "Inputs changed after QA")
    for k, v in audit["gates"]["compile"]["metrics"]["compiled"].items():
        require(
            re.fullmatch(r"[a-zA-Z0-9_]+\.(js|json)", k) and digest(p / k) == v,
            f"Stale compiler output: {k}",
        )
    return audit


def release(p, run, out):
    require(PUBLIC_KEY.is_file(), "No trusted reviewer.pem installed. See references/release.md.")
    require(not out.exists(), "Supply a fresh output directory")
    require(not out.is_relative_to(p), "Release folder must be outside project")
    # Stage only fixed filenames in a trusted parent. Never execute project programs here.
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        staged = Path(tmp) / "approved"
        staged.mkdir()
        for name in (
            "review.json",
            "review.sig",
            "audit.json",
            "candidate.mp4",
            "CREDITS.md",
            "CREDITS.txt",
        ):
            require(
                (run / name).is_file() and not (run / name).is_symlink(), f"Missing or linked {name}"
            )
            shutil.copyfile(run / name, staged / name)
        command(
            "openssl",
            "dgst",
            "-sha256",
            "-verify",
            PUBLIC_KEY,
            "-signature",
            staged / "review.sig",
            staged / "review.json",
        )
        decision = read(staged / "review.json")
        require(
            decision["decision"] == "APPROVE"
            and decision["reviewer"].strip()
            and decision["notes"].strip()
            and all(decision["reviewed"][k] is True for k in CHECKS),
            "Incomplete independent review",
        )
        require(
            decision["audit_sha256"] == digest(staged / "audit.json"),
            "Signature refers to different run",
        )
        verified = verify(p, run)
        require(verified == read(staged / "audit.json"), "Run changed during publication")
        for k in ("candidate.mp4", "CREDITS.md", "CREDITS.txt"):
            require(digest(staged / k) == verified["artifacts"][k], f"Altered delivery: {k}")
        (staged / "candidate.mp4").rename(staged / "final.mp4")
        write(
            staged / "release.json",
            dict(
                status="APPROVED",
                video_sha256=digest(staged / "final.mp4"),
                audit_sha256=decision["audit_sha256"],
                reviewer=decision["reviewer"],
            ),
        )
        staged.rename(out)
    print("APPROVED", out / "final.mp4")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    p = a.project.resolve()
    name = safe_id(read(p / ".studio/latest.json")["run"])
    require(re.fullmatch("[a-f0-9]{32}", name), "Invalid build id")
    release(p, p / ".studio" / name, a.out.resolve())


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"RELEASE BLOCKED: {exc}")
