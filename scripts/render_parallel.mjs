#!/usr/bin/env node
/**
 * Resumable chunked parallel headless Chrome -> FFmpeg H.264 renderer (`render_parallel.mjs`).
 * Phase 1 Hardening:
 *   - Fails fast on ANY `pageerror` or failed local request (404 asset/script) — ZERO broken blank frames!
 *   - Content-hash cache per chunk (`chunk_XXX.mp4.hash`) so edited code/assets auto-invalidate stale chunks!
 *   - `--format png` (lossless crisp text/highlighters) or `--format jpeg` (default `quality: 94`).
 *   - Verifies audio vs video duration before `-shortest` concat (no silent ending truncation!).
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { spawn, execFileSync } from "node:child_process";
import { startStaticServer, resolvePythonBin, SKILL_ROOT, REPO_ROOT } from "../vendor/server.mjs";
import { launchHeadlessBrowser, resolveTargetUrl } from "../vendor/browser.mjs";

const getOpt = (args, f, d = null) => {
  const i = args.indexOf(f);
  return i >= 0 && i + 1 < args.length ? args[i + 1] : d;
};

const NON_VISUAL_DIRS = new Set(["_chunks", "qa", "input", "work", "__pycache__", "real-sfx", ".production", "drafts", "final"]);
const NON_VISUAL_FILES = new Set([
  "facts_master.json", "audio_plan.json", "audio_credits.json",
  "real_sfx_cues.json", "picture_moments.json", "bgm_map.json", "storyboard_spine.json",
  "assets_manifest.json", "timeline_master.json",
  "words.json", "words_quality_report.json",
]);
const MAX_CHUNKS_PER_BROWSER = 4;

function computeProjectHash(projDir, opts) {
  const h = crypto.createHash("sha256");
  h.update(JSON.stringify(opts));
  const hashFile = (label, fp) => {
    h.update(`${label}:`);
    h.update(fs.readFileSync(fp));
    h.update("\n");
  };
  const local = new Map();
  const chapterFiles=fs.readdirSync(path.join(projDir,"chapters")).filter(file=>/^ch\d+(?:_.*)?\.js$/i.test(file));
  // Fall back to global invalidation if a module imports another chapter.
  const timeline=JSON.parse(fs.readFileSync(path.join(projDir,"timeline_master.json"),"utf8"));
  const share=chapterFiles.some(file=>/['"][^'"]*ch\d+(?:_[^'"]*)?\.js['"]/.test(fs.readFileSync(path.join(projDir,"chapters",file),"utf8")));
  const walk = (dir, baseDir, labelPrefix = "", isProjRoot = false) => {
    if (!fs.existsSync(dir)) return;
    for (const ent of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      if (NON_VISUAL_DIRS.has(ent.name)) continue;
      if (isProjRoot && NON_VISUAL_FILES.has(ent.name)) continue;
      const fp = path.join(dir, ent.name);
      if (ent.isDirectory()) walk(fp, baseDir, labelPrefix, false);
      else if (/\.(html|js|mjs|json|png|jpe?g|webp|ttf|woff2?)$/i.test(ent.name)) {
        if (!labelPrefix && isProjRoot && /^audio_round_\d+\.json$/.test(ent.name)) continue;
        if (!share && dir===path.join(projDir,"chapters") && chapterFiles.includes(ent.name)) {
          const id=ent.name.match(/^ch\d+/i)[0];
          const entry=timeline.chapters.find(c=>c.chapter===id);
          if (entry && !local.has(id)) {
            local.set(id,{...entry,hash:crypto.createHash("sha256").update(fs.readFileSync(fp)).digest("hex")});
            continue;
          }
        }
        hashFile(`${labelPrefix}${path.relative(baseDir, fp)}`, fp);
      }
    }
  };
  walk(projDir, projDir, "", true);
  const eng = path.join(SKILL_ROOT, "scripts", "doc_engine.js");
  if (fs.existsSync(eng)) hashFile("skill/scripts/doc_engine.js", eng);
  hashFile("skill/scripts/story_motion.mjs",path.join(SKILL_ROOT, "scripts", "story_motion.mjs"));
  hashFile("skill/scripts/render_parallel.mjs",path.join(SKILL_ROOT, "scripts", "render_parallel.mjs"));
  const geo = path.join(SKILL_ROOT, "assets", "asia_geo.js");
  if (fs.existsSync(geo)) hashFile("skill/assets/asia_geo.js", geo);
  walk(path.join(SKILL_ROOT, "vendor"), SKILL_ROOT, "skill/", false);
  const globalHash=h.digest("hex");
  return idx=>{
    const start=idx*opts.chunkSec;
    const hashes=[...local.values()].filter(c=>c.end>start-.1 && c.start<start+opts.chunkSec+.1).map(c=>c.hash);
    return crypto.createHash("sha256").update([globalHash,...hashes].join("/")).digest("hex");
  };
}

function chunkStamp(cacheHash, file) {
  return cacheHash+" "+crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
}

function probeDuration(mediaPath) {
  const out = execFileSync("ffprobe", [
    "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", mediaPath,
  ], { encoding: "utf-8" }).trim();
  return Number(out);
}

async function renderChunk({ browser, baseUrl, urlPath, aspect, fps, idx, t0, t1, outFile, hashFile, cacheHash, format, quality, crf, preset }) {
  const W = aspect === "9:16" ? 1080 : 1920;
  const H = aspect === "9:16" ? 1920 : 1080;
  const f0 = Math.round(t0 * fps), f1 = Math.round(t1 * fps), n = Math.max(1, f1 - f0);
  const fatalErrors = [];
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  try {
    const page = await ctx.newPage();
    page.on("pageerror", (e) => fatalErrors.push(`pageerror: ${e.message}`));
    page.on("requestfailed", (req) => {
      const u = req.url();
      if (u.startsWith(baseUrl)) fatalErrors.push(`requestfailed: ${u} (${req.failure()?.errorText || "unknown"})`);
    });
    page.on("response", (res) => {
      const u = res.url();
      if (u.startsWith(baseUrl) && res.status() >= 400 && !u.endsWith("/favicon.ico")) {
        fatalErrors.push(`HTTP ${res.status()}: ${u}`);
      }
    });

    await page.goto(`${baseUrl}${urlPath}?aspect=${encodeURIComponent(aspect)}&capture=1`, { waitUntil: "networkidle", timeout: 45000 });
    await page.waitForFunction(() => window.READY === true && typeof window.seekTo === "function", null, { timeout: 30000 });
    if (fatalErrors.length) {
      throw new Error(`[chunk ${idx}] Page load errors:\n  ${fatalErrors.join("\n  ")}`);
    }

    const tmpOut = `${outFile}.part.mp4`;
    const isPng = format === "png";
    const ffArgs = [
      "-y", "-f", "image2pipe", "-vcodec", isPng ? "png" : "mjpeg", "-framerate", String(fps), "-i", "-",
      "-vf", "scale=out_color_matrix=bt709:out_range=tv,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
      "-c:v", "libx264", "-preset", preset, "-crf", String(crf), "-pix_fmt", "yuv420p",
      "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709:fullrange=off",
      "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
      "-r", String(fps), "-g", String(fps * 2), "-movflags", "+faststart", tmpOut,
    ];
    const startMs = Date.now();
    await new Promise((resolve, reject) => {
      const ff = spawn("ffmpeg", ffArgs, { stdio: ["pipe", "ignore", "pipe"] });
      let err = "";
      ff.stderr.on("data", (d) => (err += d.toString()));
      ff.stdin.on("error", () => {}); // handled by ffmpeg close/exit rejection
      ff.on("error", reject);
      ff.on("close", (code) => (code === 0 ? resolve() : reject(new Error(`chunk ${idx} ffmpeg exit ${code}: ${err.slice(-300)}`))));
      (async () => {
        try {
          for (let i = 0; i < n; i++) {
            const frame = await page.evaluate(async ({t, direct, mime, quality, W, H}) => {
              await window.prepareMedia?.(t);
              window.seekTo(t);
              if (!direct) return null;
              const canvas = document.getElementById("explainer-canvas");
              if (canvas?.width !== W || canvas?.height !== H) throw new Error("Unexpected capture dimensions");
              return canvas.toDataURL(mime, quality/100).split(",")[1];
            }, { t:(f0+i)/fps, direct:args.includes("--canvas"), mime:isPng?"image/png":"image/jpeg", quality, W, H });
            if (fatalErrors.length) throw new Error(`[chunk ${idx}] Runtime error at f=${f0 + i}: ${fatalErrors[0]}`);
            const buf = frame ? Buffer.from(frame, "base64") : await page.screenshot(isPng ? { type: "png" } : { type: "jpeg", quality });
            if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
          }
          ff.stdin.end();
        } catch (e) { ff.kill("SIGKILL"); reject(e); }
      })();
    });
    fs.renameSync(tmpOut, outFile);
    fs.writeFileSync(hashFile, chunkStamp(cacheHash,outFile), "utf-8");
    const dt = (Date.now() - startMs) / 1000;
    console.log(`[chunk ${String(idx).padStart(2, "0")}] ${t0.toFixed(1)}s-${t1.toFixed(1)}s | ${n}f (${format}) | ${dt.toFixed(1)}s (${(n / dt).toFixed(1)} fps) | ${(fs.statSync(outFile).size / 1024 / 1024).toFixed(1)} MB`);
  } finally {
    await ctx.close();
  }
}

const args = process.argv.slice(2);
if (!args.length || args.includes("--help")) {
  console.log("Usage: node render_parallel.mjs <html-path> --out picture.mp4 [--audio mix.wav] [--fps 24] [--chunk 60] [--workers 4] [--format png|jpeg] [--quality 94] [--crf 20] [--only 0,1] [--force]");
  process.exit(0);
}
const target = args[0];
const projDir = path.dirname(path.resolve(target));
if (path.basename(target)!=="index.html" || !fs.existsSync(path.join(projDir,"timeline_master.json"))) {
  throw new Error("A compiled editorial project is required");
}
{
  const report = getOpt(args, "--qa-report", path.join(projDir, "qa", "qa_report.json"));
  if (!fs.existsSync(report)) throw new Error("Run full timeline QA before rendering.");
  execFileSync(resolvePythonBin(), [path.join(SKILL_ROOT, "scripts", "director_check.py"),
    "--project", projDir, "--qa-report", report, "--final"], {stdio:"inherit"});
}
const outMp4 = path.resolve(getOpt(args, "--out", "out/picture.mp4"));
if (path.relative(projDir,outMp4).split(path.sep)[0].toLowerCase()==="final") throw new Error("Reserved for reviewed releases");
const audioPath = getOpt(args, "--audio");
const aspect = getOpt(args, "--aspect", "16:9");
const fps = Number(getOpt(args, "--fps", "24"));
const chunkSec = Number(getOpt(args, "--chunk", "60"));
const workers = Math.max(1, Number(getOpt(args, "--workers", "4")));
const format = (getOpt(args, "--format", "jpeg") || "jpeg").toLowerCase();
const quality = Number(getOpt(args, "--quality", "94"));
const crf = Number(getOpt(args, "--crf", "20"));
const preset = getOpt(args, "--preset", "fast");
const force = args.includes("--force");
const noConcat = args.includes("--no-concat");
const allowDurDiff = args.includes("--allow-duration-mismatch");
const onlyArg = getOpt(args, "--only");
const chunksDir = path.resolve(getOpt(args, "--chunks-dir", path.join(path.dirname(outMp4), "_chunks")));
fs.mkdirSync(chunksDir, { recursive: true });
fs.mkdirSync(path.dirname(outMp4), { recursive: true });

const chunkHash = computeProjectHash(projDir, { directCanvas: args.includes("--canvas"), aspect, fps, chunkSec, format, quality, crf, preset });
const resolved = resolveTargetUrl(target, "", REPO_ROOT);
const srv = await startStaticServer({ rootDir: REPO_ROOT, extraMount: resolved.extraMount, mounts: { "/skill/": SKILL_ROOT } });
try {
  let duration = getOpt(args, "--duration") ? Number(getOpt(args, "--duration")) : null;
  if (duration === null) {
    const b = await launchHeadlessBrowser();
    try {
      const ctx = await b.newContext({ viewport: { width: 1280, height: 720 } });
      const p = await ctx.newPage();
      await p.goto(`${srv.baseUrl}${resolved.urlPath}?aspect=${encodeURIComponent(aspect)}&capture=1`, { waitUntil: "networkidle" });
      await p.waitForFunction(() => window.READY === true, null, { timeout: 25000 });
      duration = await p.evaluate(() => window.DUR || (window.EXPLAINER_META && window.EXPLAINER_META.duration) || 12);
      await ctx.close();
    } finally { await b.close(); }
  }
  const totalChunks = Math.ceil(duration / chunkSec);
  const onlySet = onlyArg ? new Set(onlyArg.split(",").map((x) => Number(x.trim()))) : null;
  const jobs = [], chunkFiles = [];
  for (let i = 0; i < totalChunks; i++) {
    const cf = path.join(chunksDir, `chunk_${String(i).padStart(3, "0")}.mp4`);
    const hf = `${cf}.hash`;
    chunkFiles.push(cf);
    if (onlySet && !onlySet.has(i)) continue;
    const cacheHash=chunkHash(i);
    const hashOk = !force && fs.existsSync(hf) && fs.existsSync(cf) && fs.readFileSync(hf, "utf-8").trim() === chunkStamp(cacheHash,cf);
    if (!force && hashOk && fs.existsSync(cf) && fs.statSync(cf).size > 10000) {
      console.log(`[chunk ${String(i).padStart(2, "0")}] cached (hash=${cacheHash})`);
      continue;
    }
    jobs.push({ idx: i, t0: i * chunkSec, t1: Math.min(duration, (i + 1) * chunkSec), cf, hf });
  }
  console.log(`Rendering ${jobs.length}/${totalChunks} chunks | dur=${duration.toFixed(2)}s | fps=${fps} | format=${format} | workers=${workers} | crf=${crf} | inputs=${chunkHash(0).slice(0,12)}`);
  let cur = 0;
  await Promise.all(Array.from({ length: Math.min(workers, jobs.length || 1) }, async () => {
    let browser = null;
    let used = 0;
    try {
      while (cur < jobs.length) {
        const j = jobs[cur++];
        if (!browser || used >= MAX_CHUNKS_PER_BROWSER) {
          if (browser) await browser.close();
          browser = await launchHeadlessBrowser();
          used = 0;
        }
        await renderChunk({ browser, baseUrl: srv.baseUrl, urlPath: resolved.urlPath, aspect, fps, idx: j.idx, t0: j.t0, t1: j.t1, outFile: j.cf, hashFile: j.hf, cacheHash:chunkHash(j.idx), format, quality, crf, preset });
        used++;
      }
    } finally {
      if (browser) await browser.close();
    }
  }));
  if (!noConcat) {
    const missingIdx = [];
    const staleIdx = [];
    for (let i = 0; i < chunkFiles.length; i++) {
      const cf = chunkFiles[i];
      if (!fs.existsSync(cf) || fs.statSync(cf).size < 1024) {
        missingIdx.push(i);
      } else {
        const hf = `${cf}.hash`;
        const hVal = fs.existsSync(hf) ? fs.readFileSync(hf, "utf-8").trim() : "";
        if (hVal !== chunkStamp(chunkHash(i),cf)) staleIdx.push(i);
      }
    }
    let doConcat = true;
    if (missingIdx.length) {
      if (onlySet) {
        console.warn(`WARN: --only skipped concat because chunk(s) missing: ${missingIdx.join(", ")} (re-run full render or pass --no-concat).`);
        doConcat = false;
      } else {
        throw new Error(`Cannot concat — missing chunk(s): ${missingIdx.join(", ")}`);
      }
    }
    if (doConcat && staleIdx.length) {
      throw new Error(`Concat includes chunk(s) rendered with an older hash: ${staleIdx.join(", ")} (pass --force to re-render all).`);
    }
    if (doConcat) {
      const listFile = path.join(chunksDir, "concat.txt");
      fs.writeFileSync(listFile, chunkFiles.map((f) => `file '${f.replace(/\\/g, "/").replace(/'/g, "'\\''")}'`).join("\n"), "utf-8");
      const cargs = ["-y", "-f", "concat", "-safe", "0", "-i", listFile];
      if (audioPath) {
        const absAudio = path.resolve(audioPath);
        if (!fs.existsSync(absAudio)) {
          throw new Error(`Audio file not found: ${absAudio}`);
        }
        const adur = probeDuration(absAudio);
        if (Math.abs(adur - duration) > 1.5 && !allowDurDiff) {
          throw new Error(`Audio/video duration mismatch: audio=${adur.toFixed(2)}s vs video=${duration.toFixed(2)}s (pass --allow-duration-mismatch to override)`);
        }
        cargs.push("-i", absAudio, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest");
      } else cargs.push("-c", "copy");
      cargs.push("-movflags", "+faststart", outMp4);
      execFileSync("ffmpeg", cargs, { stdio: "inherit" });
      console.log(`SUCCESS: ${outMp4} (${(fs.statSync(outMp4).size / 1024 / 1024).toFixed(1)} MB)`);
    }
  }
} finally {
  await srv.close();
}
