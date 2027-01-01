#!/usr/bin/env node
/**
 * High-Speed Native Skia Canvas2D -> Raw RGBA Pipe -> FFmpeg H.264 Renderer (`render_native.mjs`).
 * Eliminates headless Chrome screenshot IPC + PNG encode/decode overhead while running the exact
 * same deterministic `chapters/chXX.js`, `doc_engine.js`, `asia_geo.js`, `captions.js`, and
 * `timeline_master.js` modules untouched.
 *
 * Parity guarantees:
 *   - Registers all 4 bundled OFL variable fonts (Oswald, Inter, JetBrains Mono, Noto Sans Devanagari).
 *   - Exact ExplainerStage shim (`drawText`, `drawParagraph`, `drawChip`, `W`, `H`, `ctx`).
 *   - Same production guard, SHA-256 chunk cache, BT.709 VUI/matrix tags, and duration checks as render_parallel.mjs.
 *   - Parallel multi-chunk child workers (`--workers N --chunk S`) with zero quality loss.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import module from "node:module";
import path from "node:path";
import { spawn, execFileSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createCanvas, GlobalFonts, loadImage } from "@napi-rs/canvas";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const SKILL_ROOT = path.resolve(__dirname, "..");

const getOpt = (args, f, d = null) => {
  const i = args.indexOf(f);
  return i >= 0 && i + 1 < args.length ? args[i + 1] : d;
};

const NON_VISUAL_DIRS = new Set([".studio", "_chunks", "qa", "input", "work", "__pycache__", "real-sfx"]);
const NON_VISUAL_FILES = new Set([
  "facts_master.json", "audio_plan.json", "audio_credits.json",
  "real_sfx_cues.json", "bgm_map.json", "storyboard_spine.json",
  "assets_manifest.json", "timeline_master.json",
  "words.json", "words_quality_report.json",
]);

function computeProjectHash(projDir, opts) {
  const h = crypto.createHash("sha256");
  h.update("native-skia-v1:");
  h.update(JSON.stringify(opts));
  const hashFile = (label, fp) => {
    h.update(`${label}:`);
    h.update(fs.readFileSync(fp));
    h.update("\n");
  };
  const walk = (dir, baseDir, labelPrefix = "", isProjRoot = false) => {
    if (!fs.existsSync(dir)) return;
    for (const ent of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
      if (NON_VISUAL_DIRS.has(ent.name)) continue;
      if (isProjRoot && NON_VISUAL_FILES.has(ent.name)) continue;
      const fp = path.join(dir, ent.name);
      if (ent.isDirectory()) walk(fp, baseDir, labelPrefix, false);
      else if (/\.(html|js|mjs|json|png|jpe?g|webp|mp4|ttf|woff2?)$/i.test(ent.name)) {
        hashFile(`${labelPrefix}${path.relative(baseDir, fp)}`, fp);
      }
    }
  };
  walk(projDir, projDir, "", true);
  const eng = path.join(SKILL_ROOT, "scripts", "doc_engine.js");
  if (fs.existsSync(eng)) hashFile("skill/scripts/doc_engine.js", eng);
  const geo = path.join(SKILL_ROOT, "assets", "asia_geo.js");
  if (fs.existsSync(geo)) hashFile("skill/assets/asia_geo.js", geo);
  walk(path.join(SKILL_ROOT, "vendor"), SKILL_ROOT, "skill/", false);
  return h.digest("hex").slice(0, 16);
}

function probeDuration(mediaPath) {
  const out = execFileSync("ffprobe", [
    "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", mediaPath,
  ], { encoding: "utf-8" }).trim();
  return Number(out);
}

function installBrowserShims(W, H) {
  // Resolve `/skill/*` ESM imports straight to SKILL_ROOT inside Node 24 without copying files.
  module.registerHooks({
    resolve(specifier, context, nextResolve) {
      if (specifier.startsWith("/skill/")) {
        const mapped = path.join(SKILL_ROOT, specifier.slice(7));
        return { url: pathToFileURL(mapped).href, shortCircuit: true };
      }
      return nextResolve(specifier, context);
    },
  });

  if (typeof globalThis.window === "undefined") globalThis.window = globalThis;
  if (typeof globalThis.document === "undefined") {
    globalThis.document = {
      createElement(tag) {
        if (String(tag).toLowerCase() === "canvas") {
          const c = createCanvas(W, H);
          c.style = {};
          return c;
        }
        return { style: {}, appendChild() {}, setAttribute() {} };
      },
      fonts: { add() {} },
    };
  }
  if (typeof globalThis.location === "undefined") {
    globalThis.location = { search: "", href: "http://localhost/" };
  }
  if (typeof globalThis.performance === "undefined") {
    globalThis.performance = { now: () => Date.now() };
  }
}

function registerBundledFonts() {
  const fontDir = path.join(SKILL_ROOT, "vendor", "fonts");
  const specs = [
    ["Oswald-Variable.ttf", "Oswald"],
    ["Inter-Variable.ttf", "Inter"],
    ["JetBrainsMono-Variable.ttf", "JetBrains Mono"],
    ["NotoSansDevanagari-Variable.ttf", "Noto Sans Devanagari"],
  ];
  for (const [file, family] of specs) {
    const fp = path.join(fontDir, file);
    if (!fs.existsSync(fp)) throw new Error(`Missing bundled font: ${fp}`);
    const ok = GlobalFonts.registerFromPath(fp, family);
    if (!ok) throw new Error(`Failed to register font '${family}' from ${fp}`);
  }
}

function createStageShim(ctx, W, H, aspect) {
  const isPortrait = aspect === "9:16";
  const safe = isPortrait
    ? { left: 72, right: W - 72, top: 140, bottom: H - 220 }
    : { left: 96, right: W - 96, top: 72, bottom: H - 92 };
  const clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v));
  const stage = {
    W,
    H,
    width: W,
    height: H,
    aspect,
    safe,
    ctx,
    frameTexts: [],
    currentTime: 0,
    drawText(text, x, y, opts = {}) {
      const str = String(text ?? "");
      if (!str.trim()) return { width: 0, height: 0 };
      const {
        size = 36,
        weight = 700,
        family = 'Inter, "Noto Sans Devanagari", sans-serif',
        style = "normal",
        color = "#FFFFFF",
        align = "left",
        baseline = "alphabetic",
        alpha = 1,
        letterSpacing = 0,
        maxWidth = null,
        strokeColor = null,
        strokeWidth = 0,
        shadowBlur = 0,
        shadowColor = "rgba(0,0,0,0.45)",
      } = opts;

      ctx.save();
      ctx.globalAlpha *= clamp(alpha, 0, 1);
      let effectiveSize = size;
      ctx.font = `${style} ${weight} ${effectiveSize.toFixed(1)}px ${family}`;
      ctx.textAlign = align;
      ctx.textBaseline = baseline;
      if ("letterSpacing" in ctx) {
        ctx.letterSpacing = `${letterSpacing}px`;
      }
      let m = ctx.measureText(str);
      if (maxWidth && maxWidth > 10 && m.width > maxWidth) {
        const ratio = maxWidth / m.width;
        effectiveSize = Math.max(11, size * ratio);
        ctx.font = `${style} ${weight} ${effectiveSize.toFixed(1)}px ${family}`;
        if ("letterSpacing" in ctx && letterSpacing !== 0) {
          ctx.letterSpacing = `${(letterSpacing * ratio).toFixed(2)}px`;
        }
        m = ctx.measureText(str);
      }
      if (shadowBlur > 0) {
        ctx.shadowBlur = shadowBlur;
        ctx.shadowColor = shadowColor;
      }
      if (strokeColor && strokeWidth > 0) {
        ctx.strokeStyle = strokeColor;
        ctx.lineWidth = strokeWidth * (effectiveSize / size);
        ctx.lineJoin = "round";
        ctx.strokeText(str, x, y);
      }
      ctx.fillStyle = color;
      ctx.fillText(str, x, y);
      const rawW = m.width;
      const ascent = m.actualBoundingBoxAscent || effectiveSize * 0.78;
      const descent = m.actualBoundingBoxDescent || effectiveSize * 0.22;
      ctx.restore();
      return { width: rawW, height: ascent + descent };
    },
    drawParagraph(text, x, y, maxWidth, lineHeight, opts = {}) {
      const words = String(text ?? "").split(/\s+/).filter(Boolean);
      if (!words.length) return 0;
      const { size = 32, weight = 600, family = 'Inter, "Noto Sans Devanagari", sans-serif', style = "normal" } = opts;
      ctx.save();
      ctx.font = `${style} ${weight} ${Math.round(size)}px ${family}`;
      const lines = [];
      let current = words[0];
      for (let i = 1; i < words.length; i++) {
        const candidate = `${current} ${words[i]}`;
        if (ctx.measureText(candidate).width <= maxWidth) current = candidate;
        else { lines.push(current); current = words[i]; }
      }
      lines.push(current);
      ctx.restore();
      for (let i = 0; i < lines.length; i++) this.drawText(lines[i], x, y + i * lineHeight, { ...opts, maxWidth });
      return lines.length * lineHeight;
    },
    drawChip(label, x, y, opts = {}) {
      const {
        size = 20, weight = 700, padX = 18, padY = 9,
        bg = "rgba(255,255,255,0.1)", border = "rgba(255,255,255,0.22)",
        color = "#FFFFFF", align = "left", alpha = 1, dotColor = null, radius = 999,
        family = 'Inter, "Noto Sans Devanagari", sans-serif',
      } = opts;
      ctx.save();
      ctx.globalAlpha *= clamp(alpha, 0, 1);
      ctx.font = `${weight} ${Math.round(size)}px ${family}`;
      const tw = ctx.measureText(label).width;
      const dotSpace = dotColor ? size * 0.95 : 0;
      const w = tw + padX * 2 + dotSpace;
      const h = size + padY * 2;
      let bx = x;
      if (align === "center") bx = x - w / 2;
      else if (align === "right") bx = x - w;
      const by = y - h / 2;
      ctx.fillStyle = bg;
      ctx.beginPath(); ctx.roundRect(bx, by, w, h, radius); ctx.fill();
      if (border) { ctx.strokeStyle = border; ctx.lineWidth = 1.5; ctx.stroke(); }
      if (dotColor) {
        ctx.fillStyle = dotColor;
        ctx.beginPath(); ctx.arc(bx + padX + size * 0.25, y, size * 0.24, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();
      this.drawText(label, bx + padX + dotSpace, y, { size, weight, family, color, baseline: "middle", alpha });
      return { width: w, height: h };
    },
  };
  return stage;
}

async function runSingleChunkWorker(opts) {
  const { projDir, aspect, fps, idx, t0, t1, outFile, hashFile, cacheHash, crf, preset, noSubtitles } = opts;
  const W = aspect === "9:16" ? 1080 : 1920;
  const H = aspect === "9:16" ? 1920 : 1080;
  installBrowserShims(W, H);
  registerBundledFonts();

  const docEngine = await import("/skill/scripts/doc_engine.js");
  const { PAL, FONT, impactShake, drawCutFX, drawDocSubtitle } = docEngine;
  const { CAPTIONS } = await import(pathToFileURL(path.join(projDir, "captions.js")).href);
  const { DURATION, CUT_TIMES, HIT_TIMES, CHAPTERS } = await import(pathToFileURL(path.join(projDir, "timeline_master.js")).href);
  const { CHAPTERS_REGISTRY } = await import(pathToFileURL(path.join(projDir, "chapters_registry.js")).href);
  const assetsMod = await import(pathToFileURL(path.join(projDir, "assets_registry.js")).href);
  const ASSET_FILES = assetsMod.ASSET_FILES || {};
  const VIDEO_ASSETS = assetsMod.VIDEO_ASSETS || {};
  const tlJsonPath = path.join(projDir, "timeline_master.json");
  const tlShots = fs.existsSync(tlJsonPath) ? (JSON.parse(fs.readFileSync(tlJsonPath, "utf-8")).shots || []) : [];

  // Preload all used still image assets natively via Skia
  const IMG = {};
  for (const [id, relSrc] of Object.entries(ASSET_FILES)) {
    const cleanRel = String(relSrc).replace(/^\.\//, "");
    const absImg = path.isAbsolute(cleanRel) ? cleanRel : path.resolve(projDir, cleanRel);
    IMG[id] = await loadImage(absImg);
  }

  // Zero-disk streaming FFmpeg RGBA frame decoder for VIDEO_ASSETS (kind: "video")
  const videoMeta = {};
  globalThis.__STUDIO_VIDEO_META__ = {};
  for (const [id, relSrc] of Object.entries(VIDEO_ASSETS)) {
    const cleanRel = String(relSrc).replace(/^\.\//, "");
    const absVid = path.isAbsolute(cleanRel) ? cleanRel : path.resolve(projDir, cleanRel);
    const probeOut = execFileSync("ffprobe", [
      "-v", "error", "-select_streams", "v:0",
      "-show_entries", "stream=width,height:format=duration",
      "-of", "json", absVid,
    ], { encoding: "utf-8" });
    const info = JSON.parse(probeOut);
    const st0 = info.streams?.[0] || {};
    const vw = Number(st0.width) || W;
    const vh = Number(st0.height) || H;
    const vdur = Math.max(0.05, Number(info.format?.duration) || 1.0);
    let framing = vw >= 1280 ? "full_bleed" : "vintage_frame";
    const recPath = absVid.replace(/\.[^.]+$/, ".receipt.json");
    if (fs.existsSync(recPath)) {
      try {
        const rec = JSON.parse(fs.readFileSync(recPath, "utf-8"));
        if (rec.framing === "full_bleed" || rec.framing === "vintage_frame") framing = rec.framing;
      } catch {}
    }
    videoMeta[id] = { absPath: absVid, width: vw, height: vh, dur: vdur, framing };
    globalThis.__STUDIO_VIDEO_META__[id] = { width: vw, height: vh, framing };
  }
  const activeVideoStreams = new Map();
  globalThis.__STUDIO_VIDEO_FRAMES__ = {};

  function stopVideoStream(id) {
    const st = activeVideoStreams.get(id);
    if (!st) return;
    try { st.ff.kill("SIGKILL"); } catch {}
    activeVideoStreams.delete(id);
    delete globalThis.__STUDIO_VIDEO_FRAMES__[id];
  }
  function stopAllVideoStreams() {
    for (const id of [...activeVideoStreams.keys()]) stopVideoStream(id);
  }
  async function readNextRawFrame(st) {
    const need = st.frameBytes;
    while (st.accLen < need && !st.ended) {
      const chunk = await new Promise((resolve) => {
        const avail = st.ff.stdout.read();
        if (avail) return resolve(avail);
        const onRead = () => { cleanup(); resolve(st.ff.stdout.read()); };
        const onEnd = () => { cleanup(); st.ended = true; resolve(null); };
        const cleanup = () => {
          st.ff.stdout.off("readable", onRead);
          st.ff.stdout.off("end", onEnd);
          st.ff.stdout.off("close", onEnd);
        };
        st.ff.stdout.once("readable", onRead);
        st.ff.stdout.once("end", onEnd);
        st.ff.stdout.once("close", onEnd);
      });
      if (!chunk) break;
      st.chunks.push(chunk);
      st.accLen += chunk.length;
    }
    if (st.accLen < need) return null;
    const out = Buffer.allocUnsafe(need);
    let copied = 0;
    while (copied < need) {
      const head = st.chunks[0];
      const take = Math.min(head.length, need - copied);
      head.copy(out, copied, 0, take);
      copied += take;
      if (take === head.length) st.chunks.shift();
      else st.chunks[0] = head.subarray(take);
      st.accLen -= take;
    }
    return out;
  }
  async function syncVideoFramesForTime(t) {
    if (!Object.keys(videoMeta).length) return;
    const covering = tlShots.filter((sh) => Number(sh.t) <= t && t < Number(sh.end));
    const wanted = new Map();
    for (const sh of covering) {
      for (const mid of (sh.media_ids || [])) {
        if (videoMeta[mid] && !wanted.has(mid)) wanted.set(mid, sh);
      }
    }
    for (const id of [...activeVideoStreams.keys()]) {
      if (!wanted.has(id)) stopVideoStream(id);
    }
    for (const [id, sh] of wanted.entries()) {
      const vm = videoMeta[id];
      const shotKey = `${sh.t}:${sh.end}`;
      let st = activeVideoStreams.get(id);
      if (!st || st.shotKey !== shotKey) {
        if (st) stopVideoStream(id);
        const rawOff = Math.max(0, t - Number(sh.t));
        const localT = rawOff >= vm.dur ? (rawOff % vm.dur) : rawOff;
        const frameBytes = vm.width * vm.height * 4;
        // Fast input seek (-ss before -i) + continuous loop avoids decoding from 0 on every chunk seam.
        const ffArgs = ["-v", "error", "-stream_loop", "-1"];
        if (localT > 0.001) ffArgs.push("-ss", localT.toFixed(4));
        ffArgs.push("-i", vm.absPath, "-vf", `fps=${fps}`, "-f", "rawvideo", "-pix_fmt", "rgba", "-");
        const ff = spawn("ffmpeg", ffArgs, { stdio: ["ignore", "pipe", "pipe"] });
        // Always drain stderr so FFmpeg warnings (>64KB) can NEVER deadlock the pipe!
        let vErr = "";
        ff.stderr.on("data", (d) => {
          vErr += d.toString();
          if (vErr.length > 2048) vErr = vErr.slice(-2048);
        });
        ff.on("error", (e) => {
          vErr += ` ${e.message}`;
        });
        const vCanvas = createCanvas(vm.width, vm.height);
        const vCtx = vCanvas.getContext("2d");
        const imgData = vCtx.createImageData(vm.width, vm.height);
        st = { ff, shotKey, frameBytes, chunks: [], accLen: 0, ended: false, vCanvas, vCtx, imgData, getErr: () => vErr };
        activeVideoStreams.set(id, st);
      }
      const rawBuf = await readNextRawFrame(st);
      if (rawBuf) {
        st.imgData.data.set(rawBuf);
        st.vCtx.putImageData(st.imgData, 0, 0);
        globalThis.__STUDIO_VIDEO_FRAMES__[id] = st.vCanvas;
      }
    }
  }

  const canvas = createCanvas(W, H);
  const ctx = canvas.getContext("2d");
  const stage = createStageShim(ctx, W, H, aspect);

  function chapterBug(t) {
    if (t < 3.0 || t > DURATION - 4.0) return;
    let label = "";
    let idx = 0;
    for (let i = 0; i < CHAPTERS.length; i++) {
      if (t >= CHAPTERS[i][0]) { label = CHAPTERS[i][1]; idx = i + 1; }
    }
    if (!label) return;
    // Zero-Box minimalist corner bug (exact parity with templates/index.html)
    const dark = globalThis.window?.CHAPTER_BUG_DARK !== false;
    const numStr = String(idx).padStart(2, "0");
    const txtCol = dark ? "rgba(245,242,235,0.68)" : "rgba(24,27,33,0.52)";
    const ruleCol = dark ? "rgba(245,242,235,0.28)" : "rgba(24,27,33,0.22)";
    const numCol = dark ? PAL.accentAGlow : PAL.accentA;
    ctx.save();
    ctx.strokeStyle = ruleCol;
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(W - 96 - 150, 56); ctx.lineTo(W - 96 - 40, 56); ctx.stroke();
    ctx.restore();
    stage.drawText(numStr, W - 96, 56, {
      size: 13, weight: 700, family: FONT.mono, color: numCol,
      align: "right", baseline: "middle", letterSpacing: 2,
      shadowBlur: dark ? 8 : 0, shadowColor: "rgba(0,0,0,0.6)", decorative: true,
    });
    stage.drawText(label, W - 96 - 164, 56, {
      size: 12, weight: 600, family: FONT.mono, color: txtCol,
      align: "right", baseline: "middle", letterSpacing: 2, maxWidth: 420,
      shadowBlur: dark ? 8 : 0, shadowColor: "rgba(0,0,0,0.6)", decorative: true,
    });
  }

  function renderFrame(t) {
    stage.currentTime = t;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
    ctx.filter = "none";
    ctx.shadowBlur = 0;
    ctx.shadowOffsetX = 0;
    ctx.shadowOffsetY = 0;
    ctx.fillStyle = "#0D0F14";
    ctx.fillRect(0, 0, W, H);

    const [sx, sy] = impactShake(t, HIT_TIMES, 14);
    ctx.save();
    if (sx !== 0 || sy !== 0) {
      // Subtle centered overscan prevents 14px black border flashes on zoom=1.0 shots during shakes
      const shakeZoom = 1 + (Math.max(Math.abs(sx), Math.abs(sy)) * 2.2) / Math.min(W, H);
      ctx.translate(W * 0.5 + sx, H * 0.5 + sy);
      ctx.scale(shakeZoom, shakeZoom);
      ctx.translate(-W * 0.5, -H * 0.5);
    }

    let activeCh = null;
    for (let i = 0; i < CHAPTERS_REGISTRY.length; i++) {
      const c = CHAPTERS_REGISTRY[i];
      const isLast = i === CHAPTERS_REGISTRY.length - 1;
      if (t >= c.start && (isLast ? t <= c.end : t < c.end)) { activeCh = c; break; }
    }
    if (!activeCh && CHAPTERS_REGISTRY.length) activeCh = CHAPTERS_REGISTRY[CHAPTERS_REGISTRY.length - 1];
    if (activeCh) activeCh.draw(stage, t, IMG, DURATION, activeCh.start, activeCh.end);
    if (typeof globalThis.window?.CUSTOM_OVERLAY === "function") {
      globalThis.window.CUSTOM_OVERLAY(stage, t, IMG, DURATION);
    }

    ctx.restore();
    drawCutFX(ctx, t, CUT_TIMES, W, H);
    chapterBug(t);
    if (!noSubtitles) drawDocSubtitle(stage, t, CAPTIONS, { size: 28 });
  }

  const f0 = Math.round(t0 * fps), f1 = Math.round(t1 * fps), n = Math.max(1, f1 - f0);
  const tmpOut = `${outFile}.part.mp4`;
  const ffArgs = [
    "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", `${W}x${H}`, "-r", String(fps), "-i", "-",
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
    ff.stdin.on("error", () => {});
    ff.on("error", reject);
    ff.on("close", (code) => (code === 0 ? resolve() : reject(new Error(`chunk ${idx} ffmpeg exit ${code}: ${err.slice(-400)}`))));
    (async () => {
      try {
        for (let i = 0; i < n; i++) {
          const curT = (f0 + i) / fps;
          await syncVideoFramesForTime(curT);
          renderFrame(curT);
          const raw = canvas.data();
          if (!ff.stdin.write(raw)) await new Promise((r) => ff.stdin.once("drain", r));
        }
        stopAllVideoStreams();
        ff.stdin.end();
      } catch (e) {
        stopAllVideoStreams();
        ff.kill("SIGKILL");
        reject(e);
      }
    })();
  });
  fs.renameSync(tmpOut, outFile);
  fs.writeFileSync(hashFile, cacheHash, "utf-8");
  const dt = (Date.now() - startMs) / 1000;
  console.log(`[native chunk ${String(idx).padStart(2, "0")}] ${t0.toFixed(1)}s-${t1.toFixed(1)}s | ${n}f (rgba) | ${dt.toFixed(1)}s (${(n / dt).toFixed(1)} fps) | ${(fs.statSync(outFile).size / 1024 / 1024).toFixed(1)} MB`);
}

function runChunkSubprocess(payload) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [__filename, "--worker-json", JSON.stringify(payload)], {
      stdio: ["ignore", "inherit", "pipe"],
    });
    let err = "";
    child.stderr.on("data", (d) => (err += d.toString()));
    child.on("error", reject);
    child.on("close", (code) => (code === 0 ? resolve() : reject(new Error(`native worker chunk ${payload.idx} exit ${code}: ${err.slice(-500)}`))));
  });
}

const args = process.argv.slice(2);
if (args[0] === "--worker-json") {
  await runSingleChunkWorker(JSON.parse(args[1]));
  process.exit(0);
}
if (!args.length || args.includes("--help")) {
  console.log("Usage: node render_native.mjs <project/index.html> --out name.preview.mp4 [--audio mix.wav] [--fps 24] [--chunk 15] [--workers 4] [--crf 19] [--preset fast] [--only 0,1] [--force] [--no-subtitles]");
  process.exit(0);
}

const target = args[0];
const projDir = path.dirname(path.resolve(target));
const outMp4 = path.resolve(getOpt(args, "--out", "out/final.mp4"));
if (!outMp4.endsWith(".preview.mp4")) {
  const dir = path.dirname(outMp4);
  const audit = path.join(dir, "audit.json");
  if (path.dirname(dir) !== path.join(projDir, ".studio") ||
      path.basename(outMp4) !== "silent.mp4" || !fs.existsSync(audit) ||
      JSON.parse(fs.readFileSync(audit, "utf8")).gates?.visual?.passed !== true) {
    throw Error("Production render requires pipeline.py run. For drafts use --out name.preview.mp4");
  }
}

const audioPath = getOpt(args, "--audio");
const aspect = getOpt(args, "--aspect", "16:9");
const fps = Number(getOpt(args, "--fps", "24"));
const chunkSec = Number(getOpt(args, "--chunk", "15"));
const workers = Math.max(1, Number(getOpt(args, "--workers", "4")));
const crf = Number(getOpt(args, "--crf", "19"));
const preset = getOpt(args, "--preset", "fast");
const force = args.includes("--force");
const noConcat = args.includes("--no-concat");
const noSubtitles = args.includes("--no-subtitles");
const allowDurDiff = args.includes("--allow-duration-mismatch");
const onlyArg = getOpt(args, "--only");
const chunksDir = path.resolve(getOpt(args, "--chunks-dir", path.join(path.dirname(outMp4), "_chunks")));
fs.mkdirSync(chunksDir, { recursive: true });
fs.mkdirSync(path.dirname(outMp4), { recursive: true });

// Determine exact DURATION from timeline_master.js
const tlMod = await import(pathToFileURL(path.join(projDir, "timeline_master.js")).href);
const duration = getOpt(args, "--duration") ? Number(getOpt(args, "--duration")) : Number(tlMod.DURATION);
if (!Number.isFinite(duration) || duration <= 0) throw new Error(`Invalid duration: ${duration}`);

const cacheHash = computeProjectHash(projDir, { aspect, fps, chunkSec, crf, preset, noSubtitles });
const totalChunks = Math.ceil(duration / chunkSec);
const onlySet = onlyArg ? new Set(onlyArg.split(",").map((x) => Number(x.trim()))) : null;
const jobs = [], chunkFiles = [];
for (let i = 0; i < totalChunks; i++) {
  const cf = path.join(chunksDir, `chunk_${String(i).padStart(3, "0")}.mp4`);
  const hf = `${cf}.hash`;
  chunkFiles.push(cf);
  if (onlySet && !onlySet.has(i)) continue;
  const hashOk = fs.existsSync(hf) && fs.readFileSync(hf, "utf-8").trim() === cacheHash;
  if (!force && hashOk && fs.existsSync(cf) && fs.statSync(cf).size > 10000) {
    console.log(`[native chunk ${String(i).padStart(2, "0")}] cached (hash=${cacheHash})`);
    continue;
  }
  jobs.push({
    projDir, aspect, fps, idx: i,
    t0: i * chunkSec, t1: Math.min(duration, (i + 1) * chunkSec),
    outFile: cf, hashFile: hf, cacheHash, crf, preset, noSubtitles,
  });
}

console.log(`Rendering [native-skia] ${jobs.length}/${totalChunks} chunks | dur=${duration.toFixed(2)}s | fps=${fps} | format=rgba | workers=${workers} | crf=${crf} | hash=${cacheHash}`);
const tWall = Date.now();
if (jobs.length === 1) {
  await runSingleChunkWorker(jobs[0]);
} else if (jobs.length > 1) {
  let cur = 0;
  await Promise.all(Array.from({ length: Math.min(workers, jobs.length) }, async () => {
    while (cur < jobs.length) {
      await runChunkSubprocess(jobs[cur++]);
    }
  }));
}

if (!noConcat) {
  const missingIdx = [];
  const staleIdx = [];
  for (let i = 0; i < chunkFiles.length; i++) {
    const cf = chunkFiles[i];
    if (!fs.existsSync(cf) || fs.statSync(cf).size < 1024) missingIdx.push(i);
    else {
      const hf = `${cf}.hash`;
      const hVal = fs.existsSync(hf) ? fs.readFileSync(hf, "utf-8").trim() : "";
      if (hVal !== cacheHash) staleIdx.push(i);
    }
  }
  if (missingIdx.length) {
    if (onlySet) {
      console.log(`PARTIAL (--only): rendered requested chunk(s); skipped concat (missing: ${missingIdx.join(",")}).`);
      process.exit(0);
    }
    throw new Error(`Missing chunk(s) before concat: ${missingIdx.join(",")}`);
  }
  if (staleIdx.length) {
    console.warn(`WARN: chunk(s) [${staleIdx.join(",")}] have stale cache hash (!= ${cacheHash}) — run without --only or with --force before final export.`);
  }
  const concatList = path.join(chunksDir, "concat.txt");
  fs.writeFileSync(concatList, chunkFiles.map((f) => `file '${f.replace(/'/g, "'\\''")}'`).join("\n"), "utf-8");
  const baseCmd = ["-y", "-f", "concat", "-safe", "0", "-i", concatList];
  if (audioPath) {
    const absAudio = path.resolve(audioPath);
    if (!fs.existsSync(absAudio)) throw new Error(`Missing --audio file: ${absAudio}`);
    const aDur = probeDuration(absAudio);
    if (!allowDurDiff && Math.abs(aDur - duration) > 1.5) {
      throw new Error(`Audio (${aDur.toFixed(2)}s) vs video (${duration.toFixed(2)}s) mismatch > 1.5s.`);
    }
    baseCmd.push("-i", absAudio, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest");
  } else {
    baseCmd.push("-c", "copy");
  }
  baseCmd.push("-movflags", "+faststart", outMp4);
  execFileSync("ffmpeg", baseCmd, { stdio: "inherit" });
  const wallSec = (Date.now() - tWall) / 1000;
  console.log(`SUCCESS [native-skia]: ${outMp4} (${(fs.statSync(outMp4).size / 1024 / 1024).toFixed(1)} MB) in ${wallSec.toFixed(1)}s`);
}
