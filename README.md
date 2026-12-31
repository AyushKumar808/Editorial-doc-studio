# Editorial Doc Studio

Build documentary explainers from narration, checked source material and hand-authored scenes. Start with [SKILL.md](SKILL.md) and the [production workflow](references/production.md).

From this folder run `python scripts/production_pipeline.py prepare --project "<project>"` to check a prepared project without encoding video. Rendering a draft and publishing a reviewed release are separate operations. Only `status` confirms an approved current edition.

Run regression tests with `python -m unittest discover -s tests`. The tests use temporary files, browser probes and isolated review keys. They create no playable video.
