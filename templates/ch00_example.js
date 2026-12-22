/**
 * Starter Chapter Skeleton (`ch00_intro.js`)
 * Replace with topic-specific fast-cut scenes using prebuilt helpers from `doc_engine.js`.
 * Keep every frame 100% deterministic in time `t` (NO Math.random() / Date.now()).
 */
import { clamp, lerp } from "/skill/vendor/motion.js";
import {
  PAL, FONT, prog, eo, drawPlate, drawCover, drawPhotoPrint, drawPaperTearWipe,
  drawScreenshotSpotlight, drawArchivalTag, drawMarkerStrip, drawRubberStamp,
  drawCinemaOverlay, drawWorldMap, makeGeoProj, drawChapterCard,
} from "/skill/scripts/doc_engine.js";
import { GEO_DATA } from "/skill/assets/asia_geo.js";

const W = 1920, H = 1080;

export function drawCh0(st, t, IMG, dur = 12) {
  const ctx = st.ctx;
  const p = prog(t, 0, dur);
  drawPlate(ctx, "charcoal", W, H);
  drawWorldMap(ctx, GEO_DATA, makeGeoProj(86, 26, lerp(11.5, 13.5, eo(p)), W * 0.5, H * 0.52), {
    landFill: "#1E3240", landAlpha: 0.72, chinaFill: PAL.china, chinaAlpha: 0.72, indiaFill: PAL.india, indiaAlpha: 0.85,
  });
  drawArchivalTag(st, "EDITORIAL DOC STUDIO · READY", 96, 86, eo(prog(t, 0.1, 0.6)), PAL.goldBright);
  drawMarkerStrip(st, "REPLACE WITH STORYBOARD SCENES", W * 0.5, 480, eo(prog(t, 0.3, 1.0)), {
    size: 62, bg: PAL.goldBright, color: PAL.ink, align: "center", padX: 38, padY: 16,
  });
  drawCinemaOverlay(ctx, t, true, 0.14);
}
