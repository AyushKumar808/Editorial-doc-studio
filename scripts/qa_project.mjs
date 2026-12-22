#!/usr/bin/env node
/**
 * Shot-Level Pre-Render QA Contact-Sheet & Black-Frame Checker (`qa_project.mjs`).
 * Usage:
 *   node qa_project.mjs <project/index.html> --out-dir <qa> --pacing timeline_master.json --from-timeline timeline_master.json
 *   (or --times 1.2,4.5,9.0 | --count 24)
 */
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { startStaticServer, SKILL_ROOT, REPO_ROOT } from "../vendor/server.mjs";
import { launchHeadlessBrowser, resolveTargetUrl } from "../vendor/browser.mjs";

const getOpt = (args, flag, def = null) => {
  const i = args.indexOf(flag);
  return i >= 0 && i + 1 < args.length ? args[i + 1] : def;
};

const args = process.argv.slice(2);
if (!args.length || args.includes("--help")) {
  console.log("Usage: node qa_project.mjs <project/index.html> [--out-dir qa] [--times 1,4,8] [--count 12] [--pacing timeline.json] [--from-timeline timeline_master.json]");
  process.exit(0);
}

const target = args[0];
const outDir = path.resolve(getOpt(args, "--out-dir", path.join(path.dirname(path.resolve(target)), "qa")));
const timesArg = getOpt(args, "--times");
const pacingPath = getOpt(args, "--pacing");
const fromTlPath = getOpt(args, "--from-timeline");
const count = Math.max(1, Number(getOpt(args, "--count", "12")));
fs.mkdirSync(outDir, { recursive: true });

if (pacingPath) {
  const checker = path.join(SKILL_ROOT, "scripts", "check_pacing.py");
  execFileSync("python", [checker, "--timeline", path.resolve(pacingPath)], { stdio: "inherit" });
}

const resolved = resolveTargetUrl(target, "", REPO_ROOT);
const srv = await startStaticServer({ rootDir: REPO_ROOT, extraMount: resolved.extraMount, mounts: { "/skill/": SKILL_ROOT } });
const browser = await launchHeadlessBrowser();
const errors = [];

try {
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push(`PAGEERROR: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`CONSOLE: ${m.text()}`); });
  page.on("response", (res) => {
    if (res.url().startsWith(srv.baseUrl) && res.status() >= 400 && !res.url().endsWith("/favicon.ico")) {
      errors.push(`HTTP ${res.status()}: ${res.url()}`);
    }
  });

  await page.goto(`${srv.baseUrl}${resolved.urlPath}?aspect=16:9&capture=1`, { waitUntil: "networkidle", timeout: 60000 });
  await page.waitForFunction(() => window.READY === true && typeof window.seekTo === "function", null, { timeout: 60000 });

  const dur = await page.evaluate(() => window.DUR || (window.EXPLAINER_META && window.EXPLAINER_META.duration) || 12);
  let times;
  if (timesArg) {
    times = timesArg.split(",").map((x) => Number(x.trim())).filter((n) => !Number.isNaN(n));
  } else if (fromTlPath && fs.existsSync(fromTlPath)) {
    const tl = JSON.parse(fs.readFileSync(fromTlPath, "utf-8"));
    const shots = tl.shots || [];
    times = shots.map((s) => Number((((Number(s.t) + Number(s.end)) * 0.5)).toFixed(2)));
    if (!times.length) times = Array.from({ length: count }, (_, i) => Number(((i + 0.5) * dur / count).toFixed(2)));
    console.log(`QA SHOT-LEVEL SAMPLING: ${times.length} shot midpoints from ${path.basename(fromTlPath)}`);
  } else {
    times = Array.from({ length: count }, (_, i) => Number(((i + 0.5) * dur / count).toFixed(2)));
  }

  const framesDir = path.join(outDir, "_qa_frames");
  fs.mkdirSync(framesDir, { recursive: true });
  for (let i = 0; i < times.length; i++) {
    await page.evaluate((tt) => window.seekTo(tt), times[i]);
    const buf = await page.screenshot({ type: "jpeg", quality: 88 });
    fs.writeFileSync(path.join(framesDir, `f_${String(i).padStart(3, "0")}.jpg`), buf);
  }

  // Pass metadata safely via JSON file (no fragile Windows inline string escaping!)
  const metaFile = path.join(framesDir, "meta.json");
  fs.writeFileSync(metaFile, JSON.stringify({ times, frames_dir: framesDir, out_dir: outDir }), "utf-8");

  const pyScript = [
    "import json, os, sys",
    "import numpy as np",
    "from PIL import Image, ImageDraw",
    "meta = json.load(open(sys.argv[1], 'r', encoding='utf-8'))",
    "times, frames_dir, out_dir = meta['times'], meta['frames_dir'], meta['out_dir']",
    "blank_flags = []",
    "for si in range((len(times) + 11) // 12):",
    "    batch = list(range(si * 12, min(len(times), (si + 1) * 12)))",
    "    cols, rows = 4, (len(batch) + 3) // 4",
    "    tw, th = 480, 270",
    "    sheet = Image.new('RGB', (cols * tw, rows * th), (12, 14, 18))",
    "    d = ImageDraw.Draw(sheet)",
    "    for k, idx in enumerate(batch):",
    "        raw = Image.open(os.path.join(frames_dir, f'f_{idx:03d}.jpg')).convert('RGB')",
    "        arr = np.asarray(raw, dtype=np.float32)",
    "        mean_l, std_l = float(arr.mean()), float(arr.std())",
    "        is_blank = (mean_l < 6.0 and std_l < 4.0) or (std_l < 2.5)",
    "        t = times[idx]",
    "        if is_blank: blank_flags.append(f't={t:.2f}s (mean={mean_l:.1f}, std={std_l:.1f})')",
    "        im = raw.resize((tw, th), Image.Resampling.LANCZOS)",
    "        x, y = (k % cols) * tw, (k // cols) * th",
    "        sheet.paste(im, (x, y))",
    "        d.rectangle([x, y, x + 210, y + 22], fill=(180, 20, 20) if is_blank else (0, 0, 0))",
    "        lbl = f't={int(t//60):02d}:{t%60:04.1f} ({t:.1f}s)' + (' BLANK!' if is_blank else '')",
    "        d.text((x + 6, y + 4), lbl, fill=(255, 255, 255) if is_blank else (255, 224, 60))",
    "    outp = os.path.join(out_dir, f'qa_sheet_{si+1}.jpg')",
    "    sheet.save(outp, quality=88)",
    "    print('SAVED', outp, sheet.size)",
    "if blank_flags:",
    "    print('BLANK_FRAMES:', '; '.join(blank_flags), file=sys.stderr)",
    "    sys.exit(2)",
  ].join("\n");

  try {
    execFileSync("python", ["-c", pyScript, metaFile], { stdio: "inherit" });
  } catch (e) {
    errors.push("BLANK/FLAT FRAME DETECTED — inspect qa_sheet_*.jpg!");
  }
  fs.rmSync(framesDir, { recursive: true, force: true });
  await ctx.close();
} finally {
  await browser.close();
  await srv.close();
}

console.log(`QA DONE | Errors: ${errors.length}`);
if (errors.length) {
  console.error(errors.join("\n"));
  process.exit(1);
}
