# Editorial Doc Studio 2.0

A portable documentary skill and command-line build system based on AyushKumar808/Editorial-doc-studio, revision a1cfc3c. The authoring model creates the research and story. A shared controller runs the checks. A separate reviewer controls approval.

**Hindi quick start** — ZIP extract karke poora `editorial-doc-studio` folder apne agent ke skills folder mein rakhein. Sirf SKILL.md copy karne se scripts aur media library nahi milengi. Agent ko audio, script aur neeche wala prompt dein. Aapko har shot ke liye gates configure nahi karne padenge.

> Use editorial-doc-studio V2. Prepare the requested clip, research the claims, acquire licensed evidence, author the scenes and run the complete pipeline. Fix failures. Return the candidate, credits and audit for review. Never use a draft as an approved delivery.

## Install

Use Python 3.10+ (tested on 3.12), Node 20+, FFmpeg and FFprobe with libx264, AAC, ebur128 and freezedetect, plus Chrome or Chromium. OpenSSL is used for signed release and its tests. Use a tool-enabled agent with filesystem, subprocess and network access. In a client without skill discovery, point the agent at SKILL.md explicitly.

From the extracted skill directory on Linux or macOS:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --ignore-scripts
python scripts/doctor.py --fix
python -m unittest discover -s tests
```

In Windows PowerShell use `py -3.12 -m venv .venv` and `.\.venv\Scripts\Activate.ps1` for the first two commands. Use the same remaining commands. If necessary set CHROME_PATH to your browser executable. For CPU-only machines install the appropriate PyTorch CPU wheel from the official PyTorch selector before installing the requirements. Whisper downloads its model on first use. The archive includes fonts, BGM, SFX and the vendored runtime. System binaries, top-level npm dependencies, Python environments, model weights, keys and user media are excluded. The doctor regenerates machine-specific audio indexes.

## A production run

```sh
python pipeline.py prepare --project projects/demo --audio voice.wav --script script.txt --title "My film" --lang hi
# Agent corrects captions and writes sourcing requests.
python pipeline.py collect --project projects/demo
# Agent checks evidence, writes timeline and scenes.
python pipeline.py check --project projects/demo
python pipeline.py run --project projects/demo --workers 1
```

See [agent instructions](SKILL.md), [the project schema and gates](references/production.md) and [signed release setup](references/release.md). The build requires online access to relevant public sources. The optional `python tests/live.py` uses a test tone, mock transcript and US National Archives page to exercise an actual 6-second render. It creates a temporary test project and stops at review. A changed site or a blocked connection can fail this test. The offline tests use synthetic evidence and temporary keys.

## How enforcement works

```text
Authoring environment                         Independent release environment
audio + script  -> prepare
research        -> collect
scenes + cuts   -> check
complete build  -> run -> audit + candidate -> reviewer checks + signs
                                  unchanged -> publish.py -> approved bundle
```

The four local checks report together so an agent can fix multiple issues in one pass. Downstream stages stop at the first failure. Each invocation of check or run writes a fresh audit below PROJECT/.studio and updates latest.json. Old files cannot serve as the latest passing result. Run one build per project at a time.

Automatic checks can detect missing evidence, many inconsistencies and changed files. They cannot certify historical truth, determine every image's origin, grant publication rights or evaluate all creative decisions. Keep the official release folder and private signing key off the agent's machine. Models with arbitrary shell access can produce other videos. Only accept releases signed under your independently trusted key.

This package does not install a global agent policy or push changes upstream. Review the original repository's terms and the individual media licences before redistributing or publishing. A source bundle does not grant new rights.
