#!/usr/bin/env node
/**
 * Clean 1.5x DPI Playwright live screenshot capture for factual proof pages
 * (Wikipedia, IMF, World Bank, RBI, Our World in Data, Data.gov.in).
 * Strips sidebars/clutter cleanly so screenshots look broadcast-editorial ready.
 */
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
if (!cfgPath) {
  console.error("Usage: node capture_screenshots.mjs --config screenshots.json --out-dir assets/");
  process.exit(1);
}

const cfg = JSON.parse(fs.readFileSync(cfgPath, "utf-8"));
fs.mkdirSync(outDir, { recursive: true });
const vp = cfg.viewport || { width: 1280, height: 800, scale: 1.5 };

const browser = await launchHeadlessBrowser();
let failed = 0;
try {
  const ctx = await browser.newContext({
    viewport: { width: vp.width || 1280, height: vp.height || 800 },
    deviceScaleFactor: vp.scale || 1.5,
  });
  for (const pg of cfg.pages || []) {
    const page = await ctx.newPage();
    try {
      const resp = await page.goto(pg.url, { waitUntil: "domcontentloaded", timeout: 30000 });
      if (resp && resp.status() >= 400) {
        throw new Error(`HTTP ${resp.status()}`);
      }
      await page.waitForTimeout(pg.wait_ms || 1200);
      await page.addStyleTag({
        content: "#onetrust-consent-sdk, .fc-consent-root, .cookie-banner, #cookie-notice, [aria-label*='cookie' i][role='dialog'] { display: none !important; }",
      });
      if (pg.clean_wikipedia !== false && pg.url.includes("wikipedia.org")) {
        await page.addStyleTag({
          content: ".vector-header-container, #vector-page-tools-pinned-container, .vector-column-start, .vector-column-end, .mw-footer, .mw-indicators, #siteNotice, .ambox { display: none !important; }",
        });
      }
      if (pg.scroll_y) {
        await page.evaluate((y) => window.scrollTo(0, y), pg.scroll_y);
        await page.waitForTimeout(300);
      }
      const txtLen = await page.evaluate(() => (document.body?.innerText || "").trim().length);
      if (txtLen < 25) throw new Error(`Blank/empty page text (${txtLen} chars)`);
      const dst = path.join(outDir, `${pg.id}.png`);
      await page.screenshot({ path: dst, type: "png" });
      console.log(`[SS OK] ${pg.id}.png <- ${pg.url}`);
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
if (failed > 0) {
  console.error(`SCREENSHOTS FAILED: ${failed}`);
  process.exit(1);
}
