#!/usr/bin/env python3
"""
Standalone Preflight Checker (`doctor.py`) for `editorial-doc-studio`.
Stdlib-only — safe to run on any fresh Windows/Linux/macOS cloud VM before starting a project.

Usage:
  python3 scripts/doctor.py                  # offline check
  python3 scripts/doctor.py --fix            # auto-sync vendor/real-sfx/config.json + library_index.json
  python3 scripts/doctor.py --check-network  # also probe Wikimedia Commons & Openverse reachability
"""

import argparse
import ctypes
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)


def total_ram_gb() -> float | None:
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            ms = MEMORYSTATUSEX()
            ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                return ms.ullTotalPhys / (1024 ** 3)
        elif hasattr(os, "sysconf") and "SC_PAGE_SIZE" in os.sysconf_names and "SC_PHYS_PAGES" in os.sysconf_names:
            return (os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) / (1024 ** 3)
    except Exception:
        return None
    return None


def find_chrome() -> str | None:
    env_p = os.environ.get("CHROME_PATH")
    if env_p and os.path.exists(env_p):
        return env_p
    sys_name = platform.system()
    cands = []
    if sys_name == "Windows":
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        cands = [
            os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(local, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
        ]
    elif sys_name == "Darwin":
        cands = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    else:
        cands = [
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/snap/bin/chromium",
        ]
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


def check_cmd(cmd: list[str]) -> tuple[bool, str]:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, timeout=10)
        return True, (out.strip().splitlines() or ["ok"])[0][:90]
    except Exception as e:
        return False, str(e)[:90]


def count_files(folder: str, exts: tuple[str, ...], recursive: bool = False) -> int:
    if not os.path.isdir(folder):
        return 0
    if not recursive:
        return sum(1 for fn in os.listdir(folder) if fn.lower().endswith(exts))
    n = 0
    for _, _, files in os.walk(folder):
        n += sum(1 for fn in files if fn.lower().endswith(exts))
    return n


def main():
    ap = argparse.ArgumentParser(description="Preflight check for editorial-doc-studio")
    ap.add_argument("--fix", action="store_true", help="Auto-sync vendor/real-sfx/config.json and library_index.json")
    ap.add_argument("--check-network", action="store_true", help="Probe Wikimedia Commons and Openverse APIs")
    args = ap.parse_args()

    fails = []
    warns = []

    def ok(msg):
        print(f"  [OK]   {msg}")

    def warn(msg):
        warns.append(msg)
        print(f"  [WARN] {msg}")

    def fail(msg):
        fails.append(msg)
        print(f"  [FAIL] {msg}")

    print(f"editorial-doc-studio doctor | {platform.system()} {platform.release()} | Python {sys.version.split()[0]}")

    # 1. Python version & packages
    if sys.version_info >= (3, 10):
        ok(f"Python {sys.version.split()[0]} ({sys.executable})")
    else:
        fail(f"Python >= 3.10 required (found {sys.version.split()[0]})")

    for mod, pip_name in (("numpy", "numpy"), ("PIL", "Pillow")):
        if importlib.util.find_spec(mod) is not None:
            ok(f"Python package: {pip_name}")
        else:
            fail(f"Missing Python package '{pip_name}' -> pip install -r \"{os.path.join(SKILL_ROOT, 'requirements.txt')}\"")

    has_fw = importlib.util.find_spec("faster_whisper") is not None
    has_ow = importlib.util.find_spec("whisper") is not None
    has_torch = importlib.util.find_spec("torch") is not None
    if has_fw or has_ow:
        engines = [lbl for flag, lbl in ((has_fw, "faster-whisper (default)"), (has_ow, "openai-whisper (fallback)")) if flag]
        ok(f"ASR engine: {', '.join(engines)}")
    else:
        fail(f"No ASR engine found (install faster-whisper or openai-whisper) -> pip install -r \"{os.path.join(SKILL_ROOT, 'requirements.txt')}\"")
    if has_torch:
        ok("Python package: torch (for local reranker / openai-whisper)")
    else:
        ok("Python package: torch not installed (optional when using faster-whisper)")

    # Optional Phase 3 packages (never hard-fail)
    for mod, label in (
        ("fitz", "PyMuPDF (PDF proof renderer ready)"),
        ("trafilatura", "trafilatura (clean news text extractor ready)"),
        ("sentence_transformers", "sentence-transformers (local semantic reranker ready)"),
    ):
        if importlib.util.find_spec(mod) is not None:
            ok(f"Optional Phase 3: {label}")
        else:
            ok(f"Optional Phase 3: {mod} not installed (graceful fallback active)")

    env_path = os.path.join(SKILL_ROOT, ".env")
    has_ts = bool(os.environ.get("TYPESAFE_API_KEY", "").strip())
    if not has_ts and os.path.isfile(env_path):
        for raw in open(env_path, "r", encoding="utf-8-sig").read().splitlines():
            ln = raw.strip()
            if ln.startswith("TYPESAFE_API_KEY=") and ln.split("=", 1)[1].strip():
                has_ts = True
                break
    ok(f"Jev 1.14 (.env): {'TYPESAFE_API_KEY set' if has_ts else 'key blank (free local fallback active — paste in .env to enable)'}")

    for kname, desc in (
        ("PIXABAY_API_KEY", "Pixabay modern photos + 1080p video ready"),
        ("PEXELS_API_KEY", "Pexels 4K photo/video slot"),
        ("UNSPLASH_ACCESS_KEY", "Unsplash photo slot"),
    ):
        has_k = bool(os.environ.get(kname, "").strip())
        if not has_k and os.path.isfile(env_path):
            for raw in open(env_path, "r", encoding="utf-8-sig").read().splitlines():
                ln = raw.strip()
                if ln.startswith(f"{kname}=") and ln.split("=", 1)[1].strip():
                    has_k = True
                    break
        ok(f"Optional Phase 4 ({kname}): {'set — ' + desc if has_k else 'blank (optional slot)'}")

    # 2. System binaries
    for bin_name, flag in (("node", "--version"), ("ffmpeg", "-version"), ("ffprobe", "-version")):
        path = shutil.which(bin_name)
        if path:
            _, ver = check_cmd([path, flag])
            ok(f"{bin_name}: {ver}")
        else:
            fail(f"Missing binary '{bin_name}' on PATH")

    if shutil.which("ffmpeg"):
        try:
            filt = subprocess.check_output(["ffmpeg", "-hide_banner", "-filters"], text=True, stderr=subprocess.DEVNULL, timeout=10)
            encs = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True, stderr=subprocess.DEVNULL, timeout=10)
            missing = []
            for f_tok in ("ebur128", "loudnorm", "alimiter"):
                if f_tok not in filt:
                    missing.append(f"filter:{f_tok}")
            for e_tok in ("libx264", "aac"):
                if e_tok not in encs:
                    missing.append(f"encoder:{e_tok}")
            if missing:
                fail(f"FFmpeg missing required features: {', '.join(missing)}")
            else:
                ok("FFmpeg features: libx264, aac, ebur128, loudnorm, alimiter")
        except Exception as e:
            warn(f"Could not inspect FFmpeg filters/encoders: {e}")

    # 3. Node playwright-core + optional native Skia renderer + Chromium
    if shutil.which("node"):
        res_skia = subprocess.run(
            ["node", "--input-type=module", "-e", "import('@napi-rs/canvas').then(() => console.log('ok'))"],
            cwd=SKILL_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res_skia.returncode == 0:
            ok("Node package: @napi-rs/canvas (fast native Skia renderer ready)")
        else:
            warn("Optional Node package '@napi-rs/canvas' missing (falls back to slower Chrome PNG renderer)")
        res = subprocess.run(
            ["node", "--input-type=module", "-e", "import('playwright-core').then(m => console.log(m.chromium.executablePath() || 'ok'))"],
            cwd=SKILL_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode == 0:
            pw_chrome = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else ""
            ok("Node package: playwright-core resolvable")
        else:
            pw_chrome = ""
            fail(f"Missing Node package 'playwright-core' -> cd \"{SKILL_ROOT}\" && npm install")
    else:
        pw_chrome = ""

    chrome = find_chrome()
    if chrome:
        ok(f"Browser found: {chrome}")
    elif pw_chrome and os.path.exists(pw_chrome):
        ok(f"Playwright Chromium found: {pw_chrome}")
    else:
        fail("No Chrome/Chromium found (install Chrome/Chromium, set CHROME_PATH, or run `npx playwright-core install chromium`)")

    # 4. Bundled assets & fonts
    n_bgm = count_files(os.path.join(SKILL_ROOT, "library", "bgm"), (".mp3", ".wav", ".ogg", ".flac", ".m4a"))
    n_sfx = count_files(os.path.join(SKILL_ROOT, "library", "sfx"), (".mp3", ".wav", ".ogg", ".flac", ".m4a"))
    n_ui = count_files(os.path.join(SKILL_ROOT, "vendor", "real-sfx", "vendor", "node_modules", "uisfx"), (".mp3",), recursive=True)
    n_fnt = count_files(os.path.join(SKILL_ROOT, "vendor", "fonts"), (".ttf", ".otf", ".woff2"))
    (ok if n_bgm > 0 else fail)(f"Bundled BGM: {n_bgm} files")
    (ok if n_sfx > 0 else fail)(f"Bundled SFX: {n_sfx} files")
    (ok if n_ui > 0 else warn)(f"Bundled uisfx CC0 MP3s: {n_ui} files")
    (ok if n_fnt >= 4 else fail)(f"Bundled OFL fonts: {n_fnt} files")

    # 5. real-sfx config portability check (+ optional --fix)
    cfg_path = os.path.join(SKILL_ROOT, "vendor", "real-sfx", "config.json")
    expected_sfx = os.path.join(SKILL_ROOT, "library", "sfx").replace("\\", "/")
    if args.fix:
        from timeline_to_cues import sync_real_sfx_config
        sync_real_sfx_config(force_index=True)
        ok("Synced vendor/real-sfx/config.json & rebuilt library_index.json")
    elif not os.path.exists(cfg_path):
        warn("vendor/real-sfx/config.json not generated yet (auto-created by timeline_to_cues.py, or run `doctor.py --fix`)")
    else:
        try:
            cfg = json.load(open(cfg_path, "r", encoding="utf-8"))
            libs = cfg.get("libraries") or []
            cur = libs[0].get("path", "").replace("\\", "/") if libs else ""
            if len(libs) == 1 and os.path.normcase(os.path.abspath(cur)) == os.path.normcase(os.path.abspath(expected_sfx)):
                ok("vendor/real-sfx/config.json points to local library/sfx")
            else:
                warn(f"vendor/real-sfx/config.json points to '{cur}' (run `doctor.py --fix` or timeline_to_cues.py to sync)")
        except Exception as e:
            warn(f"Could not read vendor/real-sfx/config.json: {e}")

    # 6. RAM & Disk advisory
    ram = total_ram_gb()
    free_gb = shutil.disk_usage(SKILL_ROOT).free / (1024 ** 3)
    if ram is not None:
        if ram < 10.0:
            warn(f"RAM {ram:.1f} GB (<10 GB) -> use --workers 1 or 2 for Whisper & render_parallel.mjs")
        else:
            ok(f"RAM {ram:.1f} GB")
    if free_gb < 5.0:
        warn(f"Free disk {free_gb:.1f} GB (<5 GB) -> tight for 1080p PNG chunks / stems")
    else:
        ok(f"Free disk {free_gb:.1f} GB")

    # 7. Optional network probe
    if args.check_network:
        ua = {"User-Agent": "EditorialDocStudioDoctor/1.0"}
        for label, url in (
            ("Wikimedia Commons API", "https://commons.wikimedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
            ("Openverse Audio API", "https://api.openverse.org/v1/audio/?q=whoosh&license=cc0&page_size=1"),
        ):
            try:
                req = urllib.request.Request(url, headers=ua)
                with urllib.request.urlopen(req, timeout=10) as r:
                    ok(f"Network {label}: HTTP {r.status}")
            except Exception as e:
                warn(f"Network {label}: unreachable ({str(e)[:80]})")

    print(f"\nDOCTOR SUMMARY: {len(fails)} fail | {len(warns)} warn")
    if fails:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
