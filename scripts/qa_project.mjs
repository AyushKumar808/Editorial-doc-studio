#!/usr/bin/env node
/**
 * Creative-Friendly Shot-Level Pre-Render QA (`qa_project.mjs`).
 * Zero template lock-in — inspects custom `chapters/chXX.js` AFTER rendering:
 *   - Multi-point sampling (`start+0.35s`, `mid`, `end-0.35s` per shot via `--from-timeline`).
 *   - Uses `window.__EXPLAINER_READCHECK__(t)` (already built into `vendor/stage.js`):
 *       HARD FAIL: JS/console/HTTP>=400/requestfailed, BLANK/flat frame (ignoring cut flash windows),
 *                  non-creative text clipped outside frame edges, non-subtitle text inside y>928 subtitle zone.
 *       WARN + annotated crops: minor overlaps, small type, repeated frames,
 *                  soft safe-margin drifts, creative role edge-bleeds (`stamp`, `parallax_*`).
 *   - Saves: `qa_report.json` (full details), compact `qa_sheet_*.jpg` (1 mid frame/shot, 4x4 overview),
 *            and `qa_flagged_*.jpg` (960x540 red/amber-boxed crops ONLY for flagged frames).
 */
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { startStaticServer, resolvePythonBin, SKILL_ROOT, REPO_ROOT } from "../vendor/server.mjs";
import { launchHeadlessBrowser, resolveTargetUrl } from "../vendor/browser.mjs";

const getOpt = (args, flag, def = null) => {
  const i = args.indexOf(flag);
  return i >= 0 && i + 1 < args.length ? args[i + 1] : def;
};

const CREATIVE_BLEED_ROLES = new Set(["parallax_headline", "parallax_sub", "stamp"]);
const SUBTITLE_SAFE_Y_16X9 = 928; // visual-dna.md §5 reserves y: 930..1080 for drawDocSubtitle
const EDGE_MARGIN_PX = 12;

function intersectArea(a, b) {
  const ix = Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0));
  const iy = Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
  return ix * iy;
}

function boxArea(b) {
  return Math.max(0, b.x1 - b.x0) * Math.max(0, b.y1 - b.y0);
}

function analyzeReadcheck(rc, { noSubtitles = false, aspect = "16:9" } = {}) {
  const hard = [];
  const warns = [];
  const W = rc?.width || 1920;
  const H = rc?.height || 1080;
  const texts = (rc?.texts || []).filter((tx) => (tx.alpha ?? 1) >= 0.40 && tx.x1 > tx.x0 && tx.y1 > tx.y0);
  const subCeiling = aspect === "9:16" ? (rc?.safe?.bottom ?? H - 220) : Math.min(SUBTITLE_SAFE_Y_16X9, rc?.safe?.bottom ?? SUBTITLE_SAFE_Y_16X9);
  const safeLeft = rc?.safe?.left ?? 96;
  const safeRight = rc?.safe?.right ?? W - 96;
  const safeTop = rc?.safe?.top ?? 72;
  const safeBottom = aspect === "9:16" ? subCeiling : Math.min(905, subCeiling);

  // 1) Frame cutoff & subtitle-zone collision checks
  for (const tx of texts) {
    const role = tx.role || "body";
    const creativeBleed = CREATIVE_BLEED_ROLES.has(role);
    const label = `"${String(tx.text).slice(0, 32)}" [${role}]`;
    const clipped =
      tx.x0 < EDGE_MARGIN_PX ||
      tx.x1 > W - EDGE_MARGIN_PX ||
      tx.y0 < EDGE_MARGIN_PX ||
      tx.y1 > H - EDGE_MARGIN_PX;

    if (clipped) {
      const item = {
        kind: "FRAME_CUTOFF",
        msg: `${label} clipped outside frame (${tx.x0},${tx.y0})-(${tx.x1},${tx.y1})`,
        box: [tx.x0, tx.y0, tx.x1, tx.y1],
      };
      if (creativeBleed) warns.push(item);
      else hard.push(item);
      continue;
    }

    if (!noSubtitles && !creativeBleed && (tx.alpha ?? 1) >= 0.45 && tx.y1 > subCeiling) {
      hard.push({
        kind: "SUBTITLE_COLLISION",
        msg: `${label} enters subtitle zone (y1=${tx.y1} > ${subCeiling})`,
        box: [tx.x0, tx.y0, tx.x1, tx.y1],
      });
      continue;
    }

    if (!creativeBleed && (tx.x0 < safeLeft || tx.x1 > safeRight || tx.y0 < safeTop || tx.y1 > safeBottom)) {
      warns.push({
        kind: "SAFE_MARGIN",
        msg: `${label} drifts past safe guide (${tx.x0},${tx.y0})-(${tx.x1},${tx.y1})`,
        box: [tx.x0, tx.y0, tx.x1, tx.y1],
      });
    }
  }

  // 2) Text-on-text overlap checks (ALWAYS WARN + annotated crop — preserves intentional artistic layering!)
  for (let i = 0; i < texts.length; i++) {
    for (let j = i + 1; j < texts.length; j++) {
      const a = texts[i], b = texts[j];
      const inter = intersectArea(a, b);
      if (inter <= 0) continue;
      const minA = Math.min(boxArea(a), boxArea(b));
      if (minA <= 0) continue;
      const ratio = inter / minA;
      if (ratio < 0.15) continue;
      // Ignore identical duplicate text drawn at near-identical box (e.g., manual drop-shadow pass)
      if (
        String(a.text).trim() === String(b.text).trim() &&
        Math.abs(a.x0 - b.x0) <= 8 &&
        Math.abs(a.y0 - b.y0) <= 8
      ) {
        continue;
      }
      const obstruction = ratio >= .55 && [a,b].some(tx => !CREATIVE_BLEED_ROLES.has(tx.role));
      (obstruction ? hard : warns).push({
        kind: obstruction ? "OBSCURED_TEXT" : "OVERLAP",
        msg: `"${String(a.text).slice(0, 22)}" [${a.role || "body"}] ↔ "${String(b.text).slice(0, 22)}" [${b.role || "body"}] (${Math.round(ratio * 100)}%)`,
        box: [Math.min(a.x0, b.x0), Math.min(a.y0, b.y0), Math.max(a.x1, b.x1), Math.max(a.y1, b.y1)],
      });
    }
  }

  return { hard, warns };
}

function buildSamples({ timesArg, fromTlPath, count, dur, sampleMode }) {
  if (timesArg) {
    const ts = timesArg.split(",").map((x) => Number(x.trim())).filter((n) => !Number.isNaN(n));
    return {
      samples: ts.map((t) => ({ t, tag: "manual", overview: true })),
      shotCount: ts.length,
      cutTimes: [],
    };
  }
  if (fromTlPath) {
    const absTl = path.resolve(fromTlPath);
    if (!fs.existsSync(absTl)) {
      throw new Error(`--from-timeline file not found: ${absTl}`);
    }
    const tl = JSON.parse(fs.readFileSync(absTl, "utf-8"));
    const shots = tl.shots || [];
    const cutTimes = (tl.cut_times || []).map(Number);
    if (!shots.length) {
      throw new Error(`--from-timeline contains 0 shots: ${absTl}`);
    }
    const raw = [];
    for (const s of shots) {
      const s0 = Number(s.t);
      const s1 = Number(s.end);
      const sd = Math.max(0.0, s1 - s0);
      const mid = Number(((s0 + s1) * 0.5).toFixed(2));
      if (sampleMode === "mid" || sd < 0.8) {
        raw.push({ t: mid, tag: "mid", overview: true });
      } else {
        const pad = Math.min(0.35, sd * 0.2);
        raw.push({ t: Number((s0 + pad).toFixed(2)), tag: "start", overview: false });
        raw.push({ t: mid, tag: "mid", overview: true });
        raw.push({ t: Number((s1 - pad).toFixed(2)), tag: "end", overview: false });
      }
    }
    for (const sh of shots) {
      // Equal-duration bins avoid rewarding short shots or repeated proof events.
      if (!Number.isFinite(sh.t) || !Number.isFinite(sh.end) || sh.t < 0 || sh.end <= sh.t || sh.end > dur+.1) {
        throw new Error("Invalid shot interval at " + sh.t);
      }
      const bins = Math.ceil(sh.end-sh.t);
      for (let j=0; j<bins; j++) {
        const t = Number((sh.t + (j+.5)*(sh.end-sh.t)/bins).toFixed(6));
        raw.push({t, tag:"coverage", overview:false});
      }
      if(sh.direction?.reading) {
        const {ready,hold}=sh.direction.reading;
        for(const ratio of [.08,.5,.92]) raw.push({t:ready+hold*ratio,tag:"hold",overview:false});
      }
      for (const check of sh.proof || []) {
        if (!Number.isFinite(check.at) || check.at < sh.t || check.at >= sh.end || !check.value) {
          throw new Error("Invalid proof check at " + sh.t);
        }
        raw.push({ t:check.at, tag:"proof", overview:false, check });
      }
    }
    // Deduplicate timestamps closer than 0.15s (preserve overview=true)
    raw.sort((a, b) => a.t - b.t);
    const dedup = [];
    for (const item of raw) {
      const prev = dedup[dedup.length - 1];
      if (prev && !["coverage","hold"].includes(prev.tag) && !["coverage","hold"].includes(item.tag) && !prev.check && !item.check && Math.abs(item.t - prev.t) < 0.15) {
        if (item.overview) prev.overview = true;
      } else {
        dedup.push(item);
      }
    }
    return { samples: dedup, shotCount: shots.length, cutTimes };
  }
  const samples = Array.from({ length: count }, (_, i) => ({
    t: Number(((i + 0.5) * dur / count).toFixed(2)),
    tag: "grid",
    overview: true,
  }));
  return { samples, shotCount: count, cutTimes: [] };
}

const args = process.argv.slice(2);
if (!args.length || args.includes("--help")) {
  console.log("Usage: node qa_project.mjs <project/index.html> [--out-dir qa] [--times 1,4,8] [--count 12] [--pacing timeline.json] [--from-timeline timeline_master.json] [--sample-mode tri|mid] [--aspect 16:9|9:16] [--no-subtitles] [--strict-readcheck] [--no-overview]");
  process.exit(0);
}

const target = args[0];
const outDir = path.resolve(getOpt(args, "--out-dir", path.join(path.dirname(path.resolve(target)), "qa")));
const timesArg = getOpt(args, "--times");
const pacingPath = getOpt(args, "--pacing");
const fromTlPath = getOpt(args, "--from-timeline");
const sampleMode = (getOpt(args, "--sample-mode", "tri") || "tri").toLowerCase();
const aspect = getOpt(args, "--aspect", "16:9");
const noSubtitles = args.includes("--no-subtitles");
const strictReadcheck = args.includes("--strict-readcheck");
const project = path.dirname(path.resolve(target));
const inputDigest = fromTlPath && !timesArg ? execFileSync(resolvePythonBin(),
  [path.join(SKILL_ROOT,"scripts","director_check.py"),"--project",project,"--digest"],{encoding:"utf8"}).trim() : null;
const noOverview = args.includes("--no-overview");
const count = Math.max(1, Number(getOpt(args, "--count", "12")));
fs.mkdirSync(outDir, { recursive: true });

if (pacingPath) {
  const checker = path.join(SKILL_ROOT, "scripts", "check_pacing.py");
  execFileSync(resolvePythonBin(), [checker, "--timeline", path.resolve(pacingPath)], { stdio: "inherit" });
}

const resolved = resolveTargetUrl(target, "", REPO_ROOT);
const srv = await startStaticServer({ rootDir: REPO_ROOT, extraMount: resolved.extraMount, mounts: { "/skill/": SKILL_ROOT } });
const browser = await launchHeadlessBrowser();
const errors = [];
const framesDir = path.join(outDir, "_qa_frames");

try {
  const vpW = aspect === "9:16" ? 1080 : 1920;
  const vpH = aspect === "9:16" ? 1920 : 1080;
  const ctx = await browser.newContext({ viewport: { width: vpW, height: vpH }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push(`PAGEERROR: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`CONSOLE: ${m.text()}`); });
  page.on("requestfailed", (req) => {
    if (req.url().startsWith(srv.baseUrl) && !req.url().endsWith("/favicon.ico")) {
      errors.push(`REQUESTFAILED: ${req.url()} (${req.failure()?.errorText || "unknown"})`);
    }
  });
  page.on("response", (res) => {
    if (res.url().startsWith(srv.baseUrl) && res.status() >= 400 && !res.url().endsWith("/favicon.ico")) {
      errors.push(`HTTP ${res.status()}: ${res.url()}`);
    }
  });

  const qCap = noSubtitles ? "&nocap=1" : "";
  // Observe actual Canvas draw calls, including custom code outside the stage text API.
  await page.addInitScript(() => {
    const proto = CanvasRenderingContext2D.prototype;
    const draw = proto.drawImage, fill = proto.fillText;
    const sources = new WeakMap();
    const clear = proto.clearRect;
    proto.clearRect = function (x, y, w, h) {
      if (x === 0 && y === 0 && w >= this.canvas.width && h >= this.canvas.height) sources.delete(this.canvas);
      return clear.call(this, x, y, w, h);
    };
    proto.drawImage = function (img, ...args) {
      const dest = this.canvas, ids = img?.dataset?.mediaId ? [img.dataset.mediaId] : sources.get(img);
      if (dest.id === "explainer-canvas" && ids && window.qaOmit?.media && [...ids].includes(window.qaOmit.media)) return;
      if (ids && this.globalAlpha >= .1) {
        const x = args.at(args.length === 2 ? -2 : -4), y = args.at(args.length === 2 ? -1 : -3);
        const w = args.length === 2 ? img.width : args.at(-2), h = args.length === 2 ? img.height : args.at(-1);
        const m = this.getTransform();
        const rect = [[x,y],[x+w,y],[x+w,y+h],[x,y+h]].map(([x,y]) => m.transformPoint({x,y}));
        const span = (k, bound) => Math.min(bound, Math.max(...rect.map(p => p[k]))) - Math.max(0, Math.min(...rect.map(p => p[k])));
        if (span("x", dest.width) >= 20 && span("y", dest.height) >= 20) {
          if (!sources.has(dest)) sources.set(dest, new Set());
          for (const id of ids) {
            sources.get(dest).add(id);
            if (dest.id === "explainer-canvas") {
              window.qaDraw?.ids.add(id);
              if (this.globalAlpha >= .45 && span("x", dest.width)*span("y", dest.height) >= .15*dest.width*dest.height) {
                window.qaDraw?.prominent.add(id);
              }
            }
          }
        }
      }
      return draw.call(this, img, ...args);
    };
    proto.fillText = function (str, ...args) {
      if (this.globalAlpha > .35 && this.canvas.id === "explainer-canvas") {
        if (window.qaOmit?.label === String(str)) return;
        window.qaDraw?.labels.add(String(str));
        if (this.getTransform().transformPoint({x:args[0],y:args[1]}).y < 928)
          window.qaDraw?.body.add(String(str));
      }
      return fill.call(this, str, ...args);
    };
  });
  await page.goto(`${srv.baseUrl}${resolved.urlPath}?aspect=${encodeURIComponent(aspect)}&capture=1${qCap}`, { waitUntil: "networkidle", timeout: 60000 });
  await page.waitForFunction(() => window.READY === true && typeof window.seekTo === "function", null, { timeout: 60000 });

  const dur = await page.evaluate(() => window.DUR || (window.EXPLAINER_META && window.EXPLAINER_META.duration) || 12);
  const { samples, shotCount, cutTimes } = buildSamples({ timesArg, fromTlPath, count, dur, sampleMode });
  const hasReadcheck = await page.evaluate(() => typeof window.__EXPLAINER_READCHECK__ === "function");

  fs.mkdirSync(framesDir, { recursive: true });
  const overviewEntries = [];
  const flaggedEntries = [];
  const reportRows = [];
  let hardCount = 0;
  let warnCount = 0;

  const shots = fromTlPath ? JSON.parse(fs.readFileSync(fromTlPath, "utf8")).shots : [];
  const factsPath = path.join(project,"facts_master.json");
  const facts = new Map((fs.existsSync(factsPath) ? JSON.parse(fs.readFileSync(factsPath,"utf8")).facts : []).map(f=>[f.id,f]));
  const seen = new Map(), fingerprints = [], observed = [];
  let shotIndex = 0;
  for (let i = 0; i < samples.length; i++) {
    const s = samples[i];
    while (shotIndex < shots.length && s.t >= shots[shotIndex].end) shotIndex++;
    const shot = timesArg ? shots.find(sh => s.t >= sh.t && s.t < sh.end) : shots[shotIndex];
    const watch = [shot?.direction?.focus, ...(shot?.proof || []).flatMap(p=>[p.value,p.label,facts.get(p.fact_id)?.citation?.publisher])].filter(Boolean);
    const evalRes = await page.evaluate(async ({tt,watch}) => {
      await window.prepareMedia?.(tt);
      window.qaDraw = {ids:new Set(), prominent:new Set(), labels:new Set(), body:new Set()};
      const rc = typeof window.__EXPLAINER_READCHECK__ === "function"
        ? window.__EXPLAINER_READCHECK__(tt)
        : (window.seekTo(tt), null);
      // Fast (<1ms) 64x36 blank/flat probe on EVERY start/mid/end sample (even zero-text non-overview frames!)
      let probe = null;
      try {
        const cvs = document.querySelector("#explainer-canvas") || document.querySelector("canvas");
        if (cvs && cvs.width > 0 && cvs.height > 0) {
          if (!window.__QA_PROBE_CVS__) {
            const pc = document.createElement("canvas");
            pc.width = 64; pc.height = 36;
            window.__QA_PROBE_CVS__ = pc;
          }
          const pc = window.__QA_PROBE_CVS__;
          const pg = pc.getContext("2d", { willReadFrequently: true });
          pg.clearRect(0, 0, 64, 36);
          // Repeated 2:1 reductions preserve area averages for the export comparison.
          // A single large browser resize can alias photographic detail.
          let source = cvs;
          const stages = window.__QA_PROBE_STAGES__ ||= [];
          let stage = 0;
          while (source.width > 128 && source.height > 72) {
            const w = Math.ceil(source.width / 2), h = Math.ceil(source.height / 2);
            const next = stages[stage] ||= document.createElement("canvas");
            if (next.width !== w || next.height !== h) { next.width = w; next.height = h; }
            const ctx = next.getContext("2d");
            ctx.clearRect(0, 0, w, h);
            ctx.drawImage(source, 0, 0, w, h);
            source = next;
            stage++;
          }
          pg.drawImage(source, 0, 0, 64, 36);
          const data = pg.getImageData(0, 0, 64, 36).data;
          let sum = 0, sumSq = 0;
          const n = 64 * 36 * 3;
          for (let k = 0; k < data.length; k += 4) {
            const r = data[k], g = data[k + 1], b = data[k + 2];
            sum += r + g + b;
            sumSq += r * r + g * g + b * b;
          }
          const mean = sum / n;
          const variance = Math.max(0, sumSq / n - mean * mean);
          probe = { mean, std: Math.sqrt(variance),
            signature: Array.from(data.slice(0,64*30*4)).filter((_,k) => k%4 === 1) };
        }
      } catch {
        probe = null;
      }
      // A draw can be fully covered. Compare the finished picture with one source omitted.
      const record = window.qaDraw;
      const prominent = [], visible = [], hidden = [], contribution = {};
      const cvs = document.querySelector("#explainer-canvas");
      if (cvs && (record.ids.size || watch.length)) {
        const tmp = window.qaCompare ||= document.createElement("canvas");
        tmp.width=480; tmp.height=270;
        const g=tmp.getContext("2d",{willReadFrequently:true});
        const pixels=()=>{g.clearRect(0,0,480,270);g.drawImage(cvs,0,0,480,270);return g.getImageData(0,0,480,270).data;};
        const full=pixels();
        window.qaDraw=null;
        const delta = omit => {
          window.qaOmit=omit;
          window.seekTo(tt);
          const other=pixels();
          let n=0;
          for(let k=0;k<full.length;k+=4) {
            if(Math.max(Math.abs(full[k]-other[k]),Math.abs(full[k+1]-other[k+1]),Math.abs(full[k+2]-other[k+2]))>=12) n++;
          }
          return n;
        };
        try {
          for(const id of record.ids) {
            const ratio=delta({media:id})/(480*270);
            contribution[id]=Number(ratio.toFixed(4));
            if (ratio >= .005) visible.push(id);
            if (ratio >= .15 && record.prominent.has(id)) prominent.push(id);
          }
          const targets=new Set(watch.map(x=>String(x).trim().toLowerCase()));
          for(const label of record.body) {
            if (targets.has(label.trim().toLowerCase()) && delta({label})<6) hidden.push(label);
          }
        } finally {
          window.qaOmit=null;
          window.seekTo(tt);
        }
      }
      return {rc,probe,prominent,contribution,hidden,ids:visible,body:[...record.body],labels:[...record.labels]};
    }, {tt:s.t,watch});

    const rc = evalRes.rc;
    const probe = evalRes.probe;
    const { hard, warns } = rc ? analyzeReadcheck(rc, { noSubtitles, aspect }) : { hard: [], warns: [] };
    const isNearCutFlash = cutTimes.some((ct) => Math.abs(s.t - ct) < 0.16);
    if (probe && !isNearCutFlash && ((probe.mean < 6.0 && probe.std < 4.0) || probe.std < 2.5)) {
      hard.push({
        kind: "BLANK_FRAME",
        msg: `blank/flat frame detected (mean=${probe.mean.toFixed(1)}, std=${probe.std.toFixed(1)})`,
        box: [20, 20, vpW - 20, vpH - 20],
      });
    }
    const issue = (kind, msg, severity=hard) => severity.push({kind, msg, box:[18,18,vpW-18,vpH-18]});
    observed.push({t:s.t, media:evalRes.ids, prominent:evalRes.prominent, pixelShare:evalRes.contribution, body:evalRes.body, labels:evalRes.labels, tag:s.tag,
      foreground:(rc?.texts || []).filter(tx => tx.alpha >= .55 && tx.y1 <= 928 && !evalRes.hidden.includes(tx.text) && tx.y1-tx.y0 >= 24).map(tx => tx.text),
      green64x30: probe ? Buffer.from(probe.signature).toString("base64") : null});
    if (!probe) issue("MISSING_PROBE", "Could not sample the rendered canvas");
    if (s.check) {
      const {value, label, axis = "row"} = s.check;
      const visible = (rc?.texts || []).filter(tx => tx.alpha >= .55 && tx.y1 <= 928 && !evalRes.hidden.includes(tx.text));
      const find = literal => visible.filter(tx => tx.text.trim().toLowerCase() === String(literal).trim().toLowerCase());
      const matches = find(value);
      const coord = tx => axis === "column" ? (tx.x0 + tx.x1)/2 : (tx.y0 + tx.y1)/2;
      if (!matches.length || (label && !find(label).some(a => matches.some(b => Math.abs(coord(a)-coord(b)) <= 55)))) {
        issue("PROOF", "Missing or misplaced " + [label,value].filter(Boolean).join(" / "));
      }
    }
    const text = evalRes.labels.join(" ");
    if (/REPLACE WITH|LOREM IPSUM|INSERT (TITLE|IMAGE)|PLACEHOLDER/i.test(text)) issue("PLACEHOLDER", text.slice(0,110));
    if (shot) {
      if (s.tag==="coverage" && evalRes.ids.some(id=>!(shot.media_ids||[]).includes(id))) issue("UNDECLARED_MEDIA","Review all drawn assets");
      if (!seen.has(shot)) seen.set(shot, new Set());
      for (const id of evalRes.ids) seen.get(shot).add(id);
      const next = samples[i+1];
      if (!timesArg && (!next || next.t >= shot.end)) {
        for (const id of shot.media_ids || []) {
          if (!seen.get(shot).has(id)) issue("UNSEEN_MEDIA", id + " not drawn at any sample");
        }
      }
      if (s.overview && probe) {
        const avgDiff = prev => prev.reduce((sum,v,k)=>sum+Math.abs(v-probe.signature[k]),0)/prev.length;
        if (fingerprints.length >= 48) fingerprints.shift();
        const near = fingerprints.filter(f=>avgDiff(f) < 4);
        if (near.length >= 2) issue("REPEATED_FRAME", "Three near-identical shot midpoints. Review motion and layout.", warns);
        fingerprints.push(probe.signature);
      }
      const readable = (rc?.texts || []).filter(tx => tx.alpha >= .5 && tx.y1 < 928);
      const words = readable.reduce((n,tx)=>n+String(tx.text).trim().split(/\s+/).length,0);
      if (words > (shot.end-shot.t)*4+5) {
        issue("READ_TIME", words + " foreground words", words > (shot.end-shot.t)*6+8 ? hard : warns);
      }
      if (readable.some(tx=>tx.y1-tx.y0 < 24)) issue("PHONE_SIZE", "Check small type at 360px", warns);
    }
    if (s.check?.ocr) {
      await page.screenshot({type:"png",path:path.join(outDir,"proof-"+Math.round(s.t*1000)+".png")});
    }
    const hasFlags = hard.length > 0 || warns.length > 0;
    const needCapture = (!noOverview && s.overview) || hasFlags;
    const fp = path.join(framesDir, `f_${String(i).padStart(4, "0")}.jpg`);
    if (needCapture) {
      const buf = await page.screenshot({ type: "jpeg", quality: hasFlags ? 92 : 86 });
      fs.writeFileSync(fp, buf);
    }
    if (!noOverview && s.overview) {
      overviewEntries.push({ t: s.t, tag: s.tag, file: fp, hard: hard.length, warns: warns.length, near_flash: isNearCutFlash });
    }
    if (hasFlags) {
      hardCount += hard.length;
      warnCount += warns.length;
      flaggedEntries.push({
        t: s.t,
        tag: s.tag,
        file: fp,
        hard,
        warns,
        boxes: [
          ...hard.map((h) => ({ level: "hard", rect: h.box, kind: h.kind })),
          ...warns.map((w) => ({ level: "warn", rect: w.box, kind: w.kind })),
        ],
      });
      reportRows.push({ t: s.t, tag: s.tag, hard: hard.map((x) => `${x.kind}: ${x.msg}`), warns: warns.map((x) => `${x.kind}: ${x.msg}`) });
    }
  }

  const metaFile = path.join(framesDir, "meta.json");
  fs.writeFileSync(metaFile, JSON.stringify({
    out_dir: outDir,
    overview: overviewEntries,
    flagged: flaggedEntries,
    aspect,
  }), "utf-8");

  const pyScript = [
    "import json, os, sys",
    "import numpy as np",
    "from PIL import Image, ImageDraw",
    "meta = json.load(open(sys.argv[1], 'r', encoding='utf-8'))",
    "out_dir, aspect = meta['out_dir'], meta.get('aspect', '16:9')",
    "blank_flags = []",
    "tw, th = (270, 480) if aspect == '9:16' else (480, 270)",
    "ov = meta.get('overview') or []",
    "for si in range((len(ov) + 15) // 16):",
    "    batch = ov[si * 16 : (si + 1) * 16]",
    "    cols, rows = 4, (len(batch) + 3) // 4",
    "    sheet = Image.new('RGB', (cols * tw, rows * th), (12, 14, 18))",
    "    d = ImageDraw.Draw(sheet)",
    "    for k, ent in enumerate(batch):",
    "        raw = Image.open(ent['file']).convert('RGB')",
    "        arr = np.asarray(raw, dtype=np.float32)",
    "        mean_l, std_l = float(arr.mean()), float(arr.std())",
    "        is_blank = (not ent.get('near_flash')) and ((mean_l < 6.0 and std_l < 4.0) or (std_l < 2.5))",
    "        t = ent['t']",
    "        if is_blank: blank_flags.append(f't={t:.2f}s (mean={mean_l:.1f}, std={std_l:.1f})')",
    "        im = raw.resize((tw, th), Image.Resampling.LANCZOS)",
    "        x, y = (k % cols) * tw, (k // cols) * th",
    "        sheet.paste(im, (x, y))",
    "        bg = (180, 20, 20) if (is_blank or ent['hard'] > 0) else ((180, 120, 0) if ent['warns'] > 0 else (0, 0, 0))",
    "        d.rectangle([x, y, x + 224, y + 22], fill=bg)",
    "        sfx = ' BLANK!' if is_blank else (f' F:{ent[\"hard\"]}' if ent['hard'] else (f' W:{ent[\"warns\"]}' if ent['warns'] else ''))",
    "        d.text((x + 6, y + 4), f't={int(t//60):02d}:{t%60:04.1f}{sfx}', fill=(255, 255, 255) if bg != (0, 0, 0) else (255, 224, 60))",
    "    outp = os.path.join(out_dir, f'qa_sheet_{si+1}.jpg')",
    "    sheet.save(outp, quality=86)",
    "    print(f'SAVED {os.path.basename(outp)} ({len(batch)} tiles)')",
    "fl = meta.get('flagged') or []",
    "ftw, fth = (540, 960) if aspect == '9:16' else (960, 540)",
    "for si in range((len(fl) + 3) // 4):",
    "    batch = fl[si * 4 : (si + 1) * 4]",
    "    cols, rows = min(2, len(batch)), (len(batch) + 1) // 2",
    "    sheet = Image.new('RGB', (cols * ftw, rows * fth), (10, 12, 16))",
    "    d = ImageDraw.Draw(sheet)",
    "    for k, ent in enumerate(batch):",
    "        raw = Image.open(ent['file']).convert('RGB')",
    "        rw, rh = raw.size",
    "        sx, sy = ftw / max(1, rw), fth / max(1, rh)",
    "        im = raw.resize((ftw, fth), Image.Resampling.LANCZOS)",
    "        ox, oy = (k % cols) * ftw, (k // cols) * fth",
    "        sheet.paste(im, (ox, oy))",
    "        for bx in ent.get('boxes') or []:",
    "            r = bx.get('rect') or [0, 0, 0, 0]",
    "            col = (255, 50, 50) if bx['level'] == 'hard' else (255, 195, 40)",
    "            x0 = ox + max(0, min(ftw - 1, int(r[0] * sx)))",
    "            y0 = oy + max(0, min(fth - 1, int(r[1] * sy)))",
    "            x1 = ox + max(0, min(ftw - 1, int(r[2] * sx)))",
    "            y1 = oy + max(0, min(fth - 1, int(r[3] * sy)))",
    "            d.rectangle([x0, y0, x1, y1], outline=col, width=3)",
    "        d.rectangle([ox, oy, ox + 360, oy + 28], fill=(150, 20, 20) if ent['hard'] else (160, 105, 0))",
    "        lbl = f't={ent[\"t\"]:.2f}s [{ent[\"tag\"]}] H:{len(ent[\"hard\"])} W:{len(ent[\"warns\"])}'",
    "        d.text((ox + 8, oy + 7), lbl, fill=(255, 255, 255))",
    "    outp = os.path.join(out_dir, f'qa_flagged_{si+1}.jpg')",
    "    sheet.save(outp, quality=90)",
    "    print(f'FLAGGED {os.path.basename(outp)} ({len(batch)} zoomed crops)')",
    "if blank_flags:",
    "    print('BLANK_FRAMES:', '; '.join(blank_flags), file=sys.stderr)",
    "    sys.exit(2)",
  ].join("\n");

  let blankErr = false;
  try {
    execFileSync(resolvePythonBin({ imaging: true }), ["-c", pyScript, metaFile], { stdio: "inherit" });
  } catch (e) {
    if (e && e.status === 2) {
      blankErr = true;
      errors.push("BLANK/FLAT FRAME DETECTED — inspect qa_sheet_*.jpg!");
    } else {
      errors.push(`QA PYTHON ERROR: ${e?.message || String(e)}`);
    }
  }

  if (hardCount) errors.push("READCHECK HARD FAIL: " + hardCount + " issue(s). Inspect flagged frames.");
  if (strictReadcheck && warnCount) errors.push("STRICT FAIL: " + warnCount + " warning(s)");
  const report = {
    target: path.resolve(target), input_digest:inputDigest, no_subtitles:noSubtitles, manual:!!timesArg,
    aspect, duration:dur,
    sample_mode: sampleMode,
    readcheck_active: hasReadcheck,
    shots: shotCount,
    sampled_frames: samples.length,
    overview_tiles: overviewEntries.length,
    flagged_frames: flaggedEntries.length,
    hard_readcheck_issues: hardCount,
    warn_readcheck_issues: warnCount,
    blank_error: blankErr,
    errors,
    findings: reportRows, observed,
  };
  const reportPath = path.join(outDir, "qa_report.json");
  fs.writeFileSync(reportPath, JSON.stringify(report, null, 2), "utf-8");

  console.log(`QA READCHECK: ${samples.length} frames (${shotCount} shots, mode=${sampleMode}) | hard=${hardCount} | warn=${warnCount} | report=${path.basename(reportPath)}`);
  let shown = 0;
  for (const row of reportRows) {
    for (const h of row.hard) {
      if (shown++ < 8) console.log(`  [FAIL] t=${row.t.toFixed(2)}s (${row.tag}): ${h}`);
    }
    for (const w of row.warns) {
      if (shown++ < 8) console.log(`  [WARN] t=${row.t.toFixed(2)}s (${row.tag}): ${w}`);
    }
  }
  if (hardCount + warnCount > 8) {
    console.log(`  ... +${hardCount + warnCount - 8} more in qa_report.json & qa_flagged_*.jpg`);
  }

  await ctx.close();
} finally {
  fs.rmSync(framesDir, { recursive: true, force: true });
  await browser.close();
  await srv.close();
}

if (fromTlPath && !timesArg && !errors.length) {
  execFileSync(resolvePythonBin(), [path.join(SKILL_ROOT, "scripts", "director_check.py"),
    "--project", path.dirname(path.resolve(fromTlPath)), "--qa-report", path.join(outDir, "qa_report.json")],
    {stdio:"inherit"});
}
console.log(`QA DONE | Errors: ${errors.length}`);
if (errors.length) {
  console.error(errors.join("\n"));
  process.exit(1);
}
