#!/usr/bin/env node
/**
 * Clean 1.5x DPI Playwright live screenshot capture for factual proof pages
 * (Wikipedia, IMF, World Bank, RBI, Our World in Data, Data.gov.in).
 * Strips sidebars/clutter cleanly AND extracts pixel-exact DOM highlight boxes
 * (`Range.getClientRects()` text lines + SVG chart bars + optional CSS selectors)
 * scaled by devicePixelRatio into `<id>.targets.json` (and merged `targets.json`)
 * — works on ANY site, color, or dark-mode chart! (`measure_highlights.py` stays
 * available as fallback for `<canvas>` charts or cross-origin iframes.)
 */
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { launchHeadlessBrowser } from "../vendor/browser.mjs";

const args = process.argv.slice(2);
const getOpt = (f, d = null) => {
  const i = args.indexOf(f);
  return i >= 0 && i + 1 < args.length ? args[i + 1] : d;
};

const cfgPath = getOpt("--config");
const outDir = path.resolve(getOpt("--out-dir", "."));
const noTargets = args.includes("--no-targets");
const noCombined = args.includes("--no-combined");
if (!cfgPath) {
  console.error("Usage: node capture_screenshots.mjs --config screenshots.json --out-dir assets/ [--no-targets] [--no-combined]");
  process.exit(1);
}

const cfg = JSON.parse(fs.readFileSync(cfgPath, "utf-8"));
fs.mkdirSync(outDir, { recursive: true });
const vp = cfg.viewport || { width: 1280, height: 800, scale: 1.5 };
const defaultScale = Number(vp.scale || 1.5);

function assertHttpUrl(rawUrl) {
  const u = new URL(rawUrl);
  if (u.protocol !== "http:" && u.protocol !== "https:") {
    throw new Error(`Unsupported URL scheme '${u.protocol}' (only http/https allowed)`);
  }
}

async function extractDomTargets(page, pg, fallbackScale) {
  return page.evaluate(({ selectors, maxLines, maxBars, queryList, fbScale }) => {
    const dpr = window.devicePixelRatio || fbScale || 1;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const qNorm = (queryList || []).map((q) => String(q).toLowerCase().trim()).filter(Boolean);

    const isVisible = (el) => {
      if (!el || el.nodeType !== 1) return false;
      const st = window.getComputedStyle(el);
      if (st.display === "none" || st.visibility === "hidden" || parseFloat(st.opacity || "1") < 0.15) return false;
      const r = el.getBoundingClientRect();
      return r.width > 2 && r.height > 2 && r.bottom > 2 && r.top < vh - 2 && r.right > 2 && r.left < vw - 2;
    };

    const clipToVp = (r) => {
      const x0 = Math.max(0, r.left);
      const y0 = Math.max(0, r.top);
      const x1 = Math.min(vw, r.right);
      const y1 = Math.min(vh, r.bottom);
      return { x0, y0, x1, y1, w: x1 - x0, h: y1 - y0 };
    };

    // 1) Individual text lines via Range.getClientRects() merged by Y-band
    const lineBuckets = [];
    const blockSel = "h1, h2, h3, h4, p, li, blockquote, th, td, figcaption, [data-highlight]";
    const blocks = [...document.querySelectorAll(blockSel)].filter((el) => {
      if (!isVisible(el)) return false;
      // Skip wrapper blocks that contain nested block children (avoid duplicate lines)
      if (el.matches("li, blockquote") && el.querySelector("p, li, h1, h2, h3, h4, td")) return false;
      return true;
    });

    for (const el of blocks) {
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        const txt = (node.nodeValue || "").replace(/\s+/g, " ");
        if (!txt.trim()) continue;
        const par = node.parentElement;
        if (!par || !isVisible(par)) continue;
        const range = document.createRange();
        range.selectNodeContents(node);
        for (const r of range.getClientRects()) {
          if (r.width < 12 || r.height < 7) continue;
          const c = clipToVp(r);
          if (c.w < 12 || c.h < 7) continue;
          const cy = (c.y0 + c.y1) * 0.5;
          let bucket = lineBuckets.find((b) => Math.abs(b.cy - cy) <= Math.max(6, Math.min(b.h, c.h) * 0.45));
          if (!bucket) {
            bucket = { x0: c.x0, y0: c.y0, x1: c.x1, y1: c.y1, cy, h: c.h, parts: [] };
            lineBuckets.push(bucket);
          } else {
            // Merge horizontal fragments only if reasonably close on same visual row (skip separate table columns)
            const gap = Math.max(c.x0 - bucket.x1, bucket.x0 - c.x1, 0);
            if (gap > 64) {
              bucket = { x0: c.x0, y0: c.y0, x1: c.x1, y1: c.y1, cy, h: c.h, parts: [] };
              lineBuckets.push(bucket);
            } else {
              bucket.x0 = Math.min(bucket.x0, c.x0);
              bucket.y0 = Math.min(bucket.y0, c.y0);
              bucket.x1 = Math.max(bucket.x1, c.x1);
              bucket.y1 = Math.max(bucket.y1, c.y1);
              bucket.cy = (bucket.y0 + bucket.y1) * 0.5;
              bucket.h = bucket.y1 - bucket.y0;
            }
          }
          bucket.parts.push({ x: c.x0, text: txt.trim() });
        }
      }
    }

    let lines = lineBuckets
      .map((b) => {
        const mergedText = b.parts
          .sort((a, z) => a.x - z.x)
          .map((p) => p.text)
          .join(" ")
          .replace(/\s+/g, " ")
          .trim()
          .slice(0, 96);
        return {
          kind: "line",
          x: Math.max(0, Math.round((b.x0 - 3) * dpr)),
          y: Math.max(0, Math.round((b.y0 - 2) * dpr)),
          w: Math.round((b.x1 - b.x0 + 6) * dpr),
          h: Math.round((b.y1 - b.y0 + 4) * dpr),
          text: mergedText,
        };
      })
      .filter((ln) => ln.w >= Math.round(30 * dpr) && ln.h >= Math.round(8 * dpr) && ln.text.length >= 2)
      .sort((a, b) => (a.y - b.y) || (a.x - b.x));

    // Deduplicate identical-box overlapping lines
    const dedupLines = [];
    for (const ln of lines) {
      const prev = dedupLines[dedupLines.length - 1];
      if (prev && Math.abs(prev.y - ln.y) <= 5 && Math.abs(prev.x - ln.x) <= 5 && prev.text === ln.text) continue;
      dedupLines.push(ln);
    }
    if (qNorm.length) {
      dedupLines.sort((a, b) => {
        const ah = qNorm.some((q) => a.text.toLowerCase().includes(q)) ? 0 : 1;
        const bh = qNorm.some((q) => b.text.toLowerCase().includes(q)) ? 0 : 1;
        return (ah - bh) || (a.y - b.y);
      });
    }
    lines = dedupLines.slice(0, maxLines);

    // 2) SVG / HTML chart bars (color- & dark-mode-agnostic!)
    const bars = [];
    for (const svg of document.querySelectorAll("svg")) {
      if (!isVisible(svg)) continue;
      const sr = svg.getBoundingClientRect();
      const sArea = sr.width * sr.height;
      for (const rect of svg.querySelectorAll("rect")) {
        if (!isVisible(rect)) continue;
        const st = window.getComputedStyle(rect);
        const fill = (st.fill || "").toLowerCase();
        if (fill === "none" || fill === "transparent" || fill === "rgba(0, 0, 0, 0)") continue;
        const c = clipToVp(rect.getBoundingClientRect());
        if (c.w < 6 || c.h < 8) continue;
        if (sArea > 0 && c.w * c.h > sArea * 0.55) continue; // skip chart background rects
        const lbl = (rect.getAttribute("aria-label") || rect.getAttribute("data-label") || rect.querySelector("title")?.textContent || "").trim().slice(0, 60);
        bars.push({
          kind: "bar",
          x: Math.round(c.x0 * dpr),
          y: Math.round(c.y0 * dpr),
          w: Math.round(c.w * dpr),
          h: Math.round(c.h * dpr),
          ...(lbl ? { label: lbl } : {}),
        });
        if (bars.length >= maxBars) break;
      }
      if (bars.length >= maxBars) break;
    }

    // 3) Optional explicit CSS selectors
    const custom = [];
    for (const sel of selectors || []) {
      try {
        for (const el of document.querySelectorAll(sel)) {
          if (!isVisible(el)) continue;
          const c = clipToVp(el.getBoundingClientRect());
          custom.push({
            kind: "selector",
            selector: sel,
            x: Math.round(c.x0 * dpr),
            y: Math.round(c.y0 * dpr),
            w: Math.round(c.w * dpr),
            h: Math.round(c.h * dpr),
            text: (el.innerText || "").replace(/\s+/g, " ").trim().slice(0, 96),
          });
        }
      } catch {
        // Ignore invalid selector cleanly
      }
    }

    return {
      dpr,
      image_size: [Math.round(vw * dpr), Math.round(vh * dpr)],
      lines,
      bars,
      selectors: custom,
    };
  }, {
    selectors: pg.selectors || [],
    maxLines: Number(pg.max_lines || 40),
    maxBars: Number(pg.max_bars || 30),
    queryList: pg.target_queries || [],
    fbScale: fallbackScale,
  });
}

const combinedPath = path.join(outDir, "targets.json");
let combined = {};
if (!noTargets && !noCombined && fs.existsSync(combinedPath)) {
  try { combined = JSON.parse(fs.readFileSync(combinedPath, "utf-8")); } catch { combined = {}; }
}

const hostLastHit = new Map();
async function gotoWithRetry(page, url, opts, retries = 3) {
  const host = new URL(url).hostname.toLowerCase();
  for (let attempt = 0; attempt < retries; attempt++) {
    const gap = 450 - (Date.now() - (hostLastHit.get(host) || 0));
    if (gap > 0) await new Promise((r) => setTimeout(r, gap));
    hostLastHit.set(host, Date.now());
    const resp = await page.goto(url, opts);
    const status = resp ? resp.status() : 200;
    if ([429, 502, 503, 504].includes(status) && attempt < retries - 1) {
      const ra = parseFloat(resp.headers()["retry-after"] || "");
      const waitMs = Number.isFinite(ra) && ra > 0 ? Math.min(12000, ra * 1000) : Math.min(12000, 1500 * (2 ** attempt));
      await new Promise((r) => setTimeout(r, waitMs));
      continue;
    }
    return resp;
  }
}

const browser = await launchHeadlessBrowser();
let failed = 0;
let targetsWritten = 0;
try {
  const ctx = await browser.newContext({
    viewport: { width: vp.width || 1280, height: vp.height || 800 },
    deviceScaleFactor: defaultScale,
  });
  for (const pg of cfg.pages || []) {
    const page = await ctx.newPage();
    try {
      if (!/^[a-zA-Z0-9_-]+$/.test(pg.id || "")) throw Error("Invalid source id");
      assertHttpUrl(pg.url);
      const resp = await gotoWithRetry(page, pg.url, { waitUntil: "domcontentloaded", timeout: 30000 });
      if (resp && resp.status() >= 400) {
        throw new Error(`HTTP ${resp.status()}`);
      }
      await page.waitForTimeout(pg.wait_ms || 1200);
      await page.addStyleTag({
        content: "#onetrust-consent-sdk, .fc-consent-root, .cookie-banner, #cookie-notice, [aria-label*='cookie' i][role='dialog'] { display: none !important; }",
      });
      const portalPresets = {
        wikipedia: ".vector-header-container, #vector-page-tools-pinned-container, .vector-column-start, .vector-column-end, .mw-footer, .mw-indicators, #siteNotice, .ambox { display: none !important; }",
        pib: ".header-wrapper, .top-bar, .footer-wrapper, .social-icons, .breadcrumb, #accessibility, .accessibility-bar { display: none !important; }",
        prs: ".navbar, .site-footer, .social-share, .breadcrumb, .cookie-bar, #back-to-top { display: none !important; }",
        rbi: ".header, #header, .footer, #footer, .left_menu, .breadcrumb, .accessibility { display: none !important; }",
        owid: ".site-header, .site-footer, .newsletter-subscription, .feedback-prompt, .cookie-notice { display: none !important; }",
        worldbank: ".header, .wb-header, .footer, .wb-footer, .lp__cookie_banner, .share-buttons { display: none !important; }",
        wayback: "#wm-ipp-base, #wm-ipp, #donato, #wm-ipp-print { display: none !important; }",
      };
      const lowerUrl = pg.url.toLowerCase();
      let preset = pg.preset || "";
      if (!preset) {
        if (lowerUrl.includes("web.archive.org")) preset = "wayback";
        else if (lowerUrl.includes("wikipedia.org") && pg.clean_wikipedia !== false) preset = "wikipedia";
        else if (lowerUrl.includes("pib.gov.in")) preset = "pib";
        else if (lowerUrl.includes("prsindia.org")) preset = "prs";
        else if (lowerUrl.includes("rbi.org.in")) preset = "rbi";
        else if (lowerUrl.includes("ourworldindata.org")) preset = "owid";
        else if (lowerUrl.includes("worldbank.org")) preset = "worldbank";
      }
      if (preset && portalPresets[preset]) {
        await page.addStyleTag({ content: portalPresets[preset] });
      }
      if (pg.scroll_y) {
        await page.evaluate((y) => window.scrollTo(0, y), pg.scroll_y);
        await page.waitForTimeout(300);
      }
      const txtLen = await page.evaluate(() => (document.body?.innerText || "").trim().length);
      if (txtLen < 25) throw new Error(`Blank/empty page text (${txtLen} chars)`);
      const dst = path.join(outDir, `${pg.id}.png`);
      const pixels = await page.screenshot({ path: dst, type: "png" });
      const entry = { id:pg.id, file:pg.id+".png", kind:"screenshot", source_page:pg.url,
        title:pg.title || await page.title(), artist:pg.artist || "", license:pg.license || "",
        license_url:pg.license_url || "", sha256:createHash("sha256").update(pixels).digest("hex") };
      fs.writeFileSync(path.join(outDir, pg.id+".receipt.json"), JSON.stringify({
        ...entry, method:"browser", viewport:vp,
        options:{scroll_y:pg.scroll_y, wait_ms:pg.wait_ms, clean_wikipedia:pg.clean_wikipedia}, final_url:page.url(), text:await page.locator("body").innerText()
      },null,2));
      if (pg.license) {
        const fp=path.join(outDir,pg.id+".asset.json");
        fs.writeFileSync(fp,JSON.stringify(entry,null,2));
      }

      if (!noTargets && pg.targets !== false) {
        const tgt = await extractDomTargets(page, pg, defaultScale);
        const rec = { id: pg.id, url: pg.url, image: `${pg.id}.png`, ...tgt };
        fs.writeFileSync(path.join(outDir, `${pg.id}.targets.json`), JSON.stringify(rec, null, 2), "utf-8");
        combined[pg.id] = rec;
        targetsWritten++;
        console.log(`[SS OK] ${pg.id}.png (${rec.image_size[0]}x${rec.image_size[1]}) | targets: ${rec.lines.length}L, ${rec.bars.length}B <- ${pg.url}`);
      } else {
        console.log(`[SS OK] ${pg.id}.png <- ${pg.url}`);
      }
    } catch (e) {
      failed++;
      console.error(`[SS ERR] ${pg.id}: ${e.message}`);
    } finally {
      await page.close();
    }
  }
} finally {
  await browser.close();
}

if (!noTargets && !noCombined && targetsWritten > 0) {
  fs.writeFileSync(combinedPath, JSON.stringify(combined, null, 2), "utf-8");
}
if (failed > 0) {
  console.error(`SCREENSHOTS FAILED: ${failed}`);
  process.exit(1);
}
