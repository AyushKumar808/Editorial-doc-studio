"""Offline test doubles. All records, voices and documents here are synthetic."""

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.common import command, digest, write, read, SCRIPTS
from PIL import Image, ImageDraw


def build(p):
    p.mkdir(parents=True, exist_ok=True)
    (p / "input").mkdir()
    f = p / "input/tone.wav"
    command("ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=360:duration=6", f)
    command(
        sys.executable,
        SCRIPTS / "init_project.py",
        "--title",
        "Synthetic QA fixture",
        "--project",
        p,
        "--audio",
        f,
    )
    s = read(p / "storyboard_spine.json")
    s["story_anchor"] = {k: "Test fixture" for k in s["story_anchor"]}
    s["chapters"][0].update(arc_role="Inspect test record")
    write(p / "storyboard_spine.json", s)
    write(
        p / "editorial.json",
        dict(
            alignment_note="Synthetic test, no actual narration",
            requirements=dict(map=False, chart=False, proof=True),
            not_applicable=dict(map="No geography", chart="No comparison"),
        ),
    )
    quote = "The test edition was printed in 1912."
    write(
        p / "words.json",
        dict(audio_sha256=digest(f), duration=6, segments=[dict(start=0, end=6, text=quote)]),
    )
    (p / "captions.js").write_text(
        "export const CAPTIONS = " + json.dumps([dict(start=0, end=6, text=quote)]) + ";"
    )
    write(
        p / "work/ch00/facts_ch00.json",
        dict(
            chapter="ch00",
            facts=[
                dict(
                    id="edition",
                    t0=0,
                    t1=6,
                    raw_quote=quote,
                    status="verified",
                    source_id="page",
                    evidence_quote=quote,
                )
            ],
        ),
    )
    im = Image.new("RGB", (1200, 640), "#254859")
    d = ImageDraw.Draw(im)
    d.rectangle((80, 80, 1120, 560), fill="#ede5ce")
    d.text((120, 180), "SYNTHETIC TEST IMAGE", fill="black", font_size=50)
    d.text((120, 300), quote, fill="black", font_size=44)
    im.save(p / "assets/page.png")
    entry = dict(
        id="page",
        kind="screenshot",
        file="page.png",
        title="QA test pattern",
        source_page="https://example.invalid/document",
        artist="Synthetic fixture",
        license="Public domain",
        license_url="",
        sha256=digest(p / "assets/page.png"),
    )
    write(
        p / "assets/page.receipt.json",
        dict(**entry, text=quote, method="browser", final_url=entry["source_page"]),
    )
    write(p / "assets_manifest.json", dict(assets=[entry]))
    write(
        p / "shot_plan.json",
        dict(
            shots=[
                dict(
                    id="s01",
                    t=0,
                    end=6,
                    narration=quote,
                    chosen_type="proof_screenshot",
                )
            ]
        ),
    )
    write(
        p / "shot_plan_audit.json",
        dict(
            auto_locked=["s01"],
            disputed=[],
            note="Synthetic test fixture audit",
        ),
    )
    write(
        p / "work/ch00/timeline_ch00.json",
        dict(
            chapter="ch00",
            mode="body",
            start=0,
            end=6,
            shots=[
                dict(
                    t=0,
                    end=6,
                    kind="screenshot",
                    layout="highlight",
                    media_ids=["page"],
                    sfx=[dict(id="paper_1", gain=0.35, t=1)],
                )
            ],
        ),
    )
    (
        p / "chapters/ch00_intro.js"
    ).write_text("""import {drawScreenshotSpotlight} from '/skill/scripts/doc_engine.js';
export function drawCh0(st,t,IMG) {
  drawScreenshotSpotlight(st.ctx,st,IMG.page,t,0,6,[0,0,1200,640],
    [{t0:0,t1:1.5,x:120,y:300,w:800,h:50}],{urlLabel:'example.invalid',badge:'TEST',bgBlur:0});
}
""")
    return p


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
