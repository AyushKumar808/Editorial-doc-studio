"""Opt-in integration run. Test tone, synthetic transcript, live US archival record. Never publish."""

import json
from pathlib import Path
import sys
import tempfile
from fixture import build
from studio.common import command, write, read, ROOT


def make_live(p):
    build(p)
    url = "https://www.archives.gov/founding-docs/declaration-transcript"
    quote = "In Congress, July 4, 1776"
    write(
        p / "screenshots.json",
        dict(
            pages=[
                dict(
                    id="record",
                    url=url,
                    artist="US National Archives",
                    license="Public domain",
                    license_url="https://www.archives.gov/global-pages/privacy.html",
                )
            ]
        ),
    )
    print(command(sys.executable, ROOT / "pipeline.py", "collect", "--project", p))
    spine = read(p / "storyboard_spine.json")
    spine["chapters"][0]["mode"] = "hook"
    write(p / "storyboard_spine.json", spine)
    words = read(p / "words.json")
    words["segments"][0]["text"] = quote
    write(p / "words.json", words)
    (p / "captions.js").write_text(
        "export const CAPTIONS = " + json.dumps([dict(start=0, end=6, text=quote)]) + ";"
    )
    write(
        p / "work/ch00/facts_ch00.json",
        dict(
            chapter="ch00",
            facts=[
                dict(
                    id="date",
                    t0=0,
                    t1=6,
                    raw_quote=quote,
                    status="verified",
                    source_id="record",
                    evidence_quote=quote,
                )
            ],
        ),
    )
    # The collector created a chapter manifest. No manual provenance fields.
    shots = []
    for t, fx, gain, offset in [(0, "whoosh_1", 0.34, 0.5), (3, "impact_1", 0.24, 0.4)]:
        shots.append(
            dict(
                t=t,
                end=t + 3,
                kind="screenshot",
                layout="focus" if t else "page",
                media_ids=["record"],
                sfx=[dict(id=fx, gain=gain, t=t + offset, max_dur=1.2 if t else 1.3)],
            )
        )
    write(
        p / "work/ch00/timeline_ch00.json",
        dict(chapter="ch00", mode="hook", start=0, end=6, shots=shots),
    )
    (
        p / "chapters/ch00_intro.js"
    ).write_text("""import {drawScreenshotSpotlight} from '/skill/scripts/doc_engine.js';
export function drawCh0(st,t,IMG) {
  const crop=t<3?[0,510,1850,680]:[15,720,1130,460];
  drawScreenshotSpotlight(st.ctx,st,IMG.record,t%3,0,3,crop,
    [{t0:0,t1:1.5,x:41,y:831,w:620,h:47}],{urlLabel:'archives.gov',badge:'TEST',bgBlur:0});
}
""")


if __name__ == "__main__":
    p = Path(tempfile.mkdtemp(prefix="studio-live-"))
    print(p, flush=True)
    make_live(p)
    print(command(sys.executable, ROOT / "pipeline.py", "run", "--project", p))
