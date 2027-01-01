/**
 * Editorial Doc Studio · Reusable Hybrid Documentary Rendering Engine (`doc_engine.js`)
 * Exact visual primitives behind Pilot v2:
 *   - Archival paper / ledger / slate / charcoal / blueprint / steel cached plates
 *   - Aspect-safe `drawCover`, framed `drawPhotoPrint`, `drawScreenshotSpotlight` (live yellow/red highlighter)
 *   - Diagonal torn-paper wipe, whip/flash cuts, impact micro-shake, 16fps film dust & amber light leaks
 *   - Official vector cartography (`drawWorldMap`, `drawGeoArc`, `drawCityPin`)
 *   - Bundled variable fonts (`loadEditorialFonts`: Oswald, Inter, JetBrains Mono, Noto Sans Devanagari)
 *   - Editorial typography (`drawMarkerStrip`, `drawRubberStamp`, `drawArchivalTag`, `drawDocSubtitle`)
 *   - Kinetic documentary widgets (`drawCounter`, `drawTimelineRail`, `drawCalloutCircle`, `drawCalloutArrow`, `drawLowerThird`, `drawCutoutParallax`)
 *   - Pure deterministic functions of time `t` — ZERO Math.random() / Date.now().
 */

import { clamp, lerp, smoothstep, createRng, noise2D, withAlpha, Easing, TAU } from "../vendor/motion.js";

export const PAL = {
  // Topic-neutral hero & editorial palette (preferred for all new documentaries)
  accentA: "#C8322D", accentADark: "#8F1F1B", accentAGlow: "#E85A4F",
  accentB: "#D97706", accentBDark: "#9A4F04", accentTeal: "#0E7C7B",
  // Legacy aliases kept for backward compatibility with older projects
  china: "#C8322D", chinaDark: "#8F1F1B", chinaGlow: "#E85A4F",
  india: "#D97706", indiaDark: "#9A4F04", indiaTeal: "#0E7C7B",
  gold: "#F2B705", goldBright: "#FFDA36", emerald: "#1B7A57",
  paper: "#F2ECE0", paperWarm: "#E8DEC9", ledger: "#F6F3EC",
  docWhite: "#F6F2E8",
  ink: "#141820", muted: "#5A6270", paperMuted: "#5B6068", white: "#FCFBF8",
};

// 4 cohesive documentary Mood Color Grades (use via `gradeFilter()` + `applyColorGrade()`)
export const COLOR_GRADES = {
  archival_history: {
    label: "Archival History (Warm Sepia + Faded Blacks)",
    filter: "sepia(0.28) contrast(0.95) saturate(0.76) brightness(0.96)",
    lift: "rgba(42, 32, 22, 0.16)",
    tint: "rgba(218, 178, 120, 0.11)",
    shadows: "rgba(38, 26, 16, 0.26)",
    highlights: "rgba(252, 238, 208, 0.12)",
    vignette: 0.44,
    grain: 0.11,
    leak: 0.14,
  },
  crisis_tension: {
    label: "Crisis / Tension (Teal Shadows + Amber Highlights)",
    filter: "contrast(1.16) saturate(0.74) brightness(0.90)",
    lift: "rgba(10, 28, 38, 0.14)",
    tint: "rgba(22, 92, 118, 0.15)",
    shadows: "rgba(6, 22, 34, 0.36)",
    highlights: "rgba(242, 166, 92, 0.13)",
    vignette: 0.58,
    grain: 0.09,
    leak: 0.06,
  },
  modern_india_data: {
    label: "Modern Data / Editorial Paper (Crisp & Balanced)",
    filter: "contrast(1.06) saturate(0.94) brightness(0.99)",
    lift: "rgba(246, 242, 232, 0.04)",
    tint: "rgba(246, 238, 218, 0.06)",
    shadows: "rgba(22, 28, 36, 0.14)",
    highlights: "rgba(255, 250, 238, 0.08)",
    vignette: 0.22,
    grain: 0.04,
    leak: 0.0,
  },
  editorial_night: {
    label: "Editorial Night (Deep Charcoal + Rich Contrast)",
    filter: "contrast(1.14) saturate(0.88) brightness(0.84)",
    lift: "rgba(12, 16, 24, 0.10)",
    tint: "rgba(18, 30, 52, 0.14)",
    shadows: "rgba(6, 8, 14, 0.44)",
    highlights: "rgba(255, 214, 130, 0.10)",
    vignette: 0.62,
    grain: 0.08,
    leak: 0.10,
  },
};
// Topic-neutral alias for `modern_india_data` (crisp warm editorial paper grade)
COLOR_GRADES.editorial_clean = COLOR_GRADES.modern_india_data;

export function gradeFilter(gradeName, extraFilter = "") {
  const g = typeof gradeName === "string" ? COLOR_GRADES[gradeName] : gradeName;
  const base = g?.filter || "";
  if (!base) return extraFilter || "none";
  if (!extraFilter || extraFilter === "none") return base;
  return `${base} ${extraFilter}`;
}

const _grainTiles = new Map();
function getGrainTile(size = 256) {
  if (!_grainTiles.has(size)) {
    const c = document.createElement("canvas");
    c.width = size; c.height = size;
    const g = c.getContext("2d");
    const imgd = g.createImageData(size, size);
    const rng = createRng(202612 + size);
    for (let i = 0; i < imgd.data.length; i += 4) {
      const v = Math.floor(108 + (rng() - 0.5) * 92);
      imgd.data[i] = v;
      imgd.data[i + 1] = v;
      imgd.data[i + 2] = v;
      imgd.data[i + 3] = 255;
    }
    g.putImageData(imgd, 0, 0);
    _grainTiles.set(size, c);
  }
  return _grainTiles.get(size);
}

export function drawFilmGrain(ctx, t, alpha = 0.07, W = 1920, H = 1080) {
  if (alpha <= 0.005) return;
  const tile = getGrainTile(256);
  const f = Math.floor(t * 16);
  const rng = createRng(f * 7919 + 41);
  const ox = Math.floor(rng() * 256);
  const oy = Math.floor(rng() * 256);
  ctx.save();
  ctx.globalCompositeOperation = "overlay";
  ctx.globalAlpha = clamp(alpha, 0, 0.35);
  const pat = ctx.createPattern(tile, "repeat");
  if (pat) {
    ctx.translate(-ox, -oy);
    ctx.fillStyle = pat;
    ctx.fillRect(ox, oy, W, H);
  }
  ctx.restore();
}

export function applyColorGrade(ctx, gradeName = "editorial_clean", t = 0, opts = {}) {
  const g = typeof gradeName === "string" ? COLOR_GRADES[gradeName] : gradeName;
  if (!g) return;
  const W = opts.W ?? 1920, H = opts.H ?? 1080;
  const k = clamp(opts.intensity ?? 1.0, 0, 1.5);
  const grain = opts.grain ?? g.grain;
  const leak = opts.leak ?? g.leak;
  const vignette = opts.vignette ?? g.vignette;

  // 1) Faded film shadow lift (authentic black-point instead of harsh digital #000)
  ctx.save();
  ctx.globalCompositeOperation = "lighten";
  ctx.globalAlpha = clamp(k, 0, 1);
  ctx.fillStyle = g.lift;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();

  // 2) Subtle overall color wash
  ctx.save();
  ctx.globalCompositeOperation = "soft-light";
  ctx.globalAlpha = clamp(k, 0, 1);
  ctx.fillStyle = g.tint;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();

  // 3) Split-tone highlight bloom (warm upper-left key) & shadow edge tone
  ctx.save();
  ctx.globalCompositeOperation = "screen";
  ctx.globalAlpha = clamp(k, 0, 1);
  const hg = ctx.createRadialGradient(W * 0.28, H * 0.24, W * 0.04, W * 0.28, H * 0.24, W * 0.62);
  hg.addColorStop(0, g.highlights);
  hg.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = hg;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();

  ctx.save();
  ctx.globalAlpha = clamp(k, 0, 1);
  const sg = ctx.createRadialGradient(W * 0.5, H * 0.5, W * 0.24, W * 0.5, H * 0.5, W * 0.72);
  sg.addColorStop(0, "rgba(0,0,0,0)");
  sg.addColorStop(1, g.shadows);
  ctx.fillStyle = sg;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();

  // 4) Optional calibrated vignette, amber leak & cached 16fps film grain
  if (vignette > 0.01) {
    ctx.save();
    const vg = ctx.createRadialGradient(W * 0.5, H * 0.5, W * 0.26, W * 0.5, H * 0.5, W * 0.70);
    vg.addColorStop(0, "rgba(0,0,0,0)");
    vg.addColorStop(1, `rgba(0,0,0,${clamp(vignette * k, 0, 0.82).toFixed(3)})`);
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }
  if (leak > 0.02) {
    const lg = ctx.createRadialGradient(W * 0.14, H * 0.18, 10, W * 0.14, H * 0.18, W * 0.65);
    lg.addColorStop(0, `rgba(255,148,54,${clamp(leak * k * 0.48, 0, 0.5).toFixed(3)})`);
    lg.addColorStop(0.5, `rgba(220,56,38,${clamp(leak * k * 0.20, 0, 0.25).toFixed(3)})`);
    lg.addColorStop(1, "rgba(0,0,0,0)");
    ctx.save(); ctx.globalCompositeOperation = "screen"; ctx.fillStyle = lg; ctx.fillRect(0, 0, W, H); ctx.restore();
  }
  if (grain > 0.005) drawFilmGrain(ctx, t, grain * k, W, H);
}

// Cached half-res blurred image store for silky zero-lag Rack Focus & backdrops!
const _blurCache = new WeakMap();
export function getBlurredImage(img, radius = 10) {
  if (!img) return null;
  const r = Math.max(1, Math.round(radius));
  let byRad = _blurCache.get(img);
  if (!byRad) { byRad = new Map(); _blurCache.set(img, byRad); }
  if (!byRad.has(r)) {
    const scale = r >= 6 ? 0.5 : 0.75;
    const iw = img.naturalWidth || img.width || 1;
    const ih = img.naturalHeight || img.height || 1;
    const c = document.createElement("canvas");
    c.width = Math.max(2, Math.round(iw * scale));
    c.height = Math.max(2, Math.round(ih * scale));
    const g = c.getContext("2d");
    g.filter = `blur(${(r * scale).toFixed(1)}px)`;
    g.drawImage(img, -r * scale, -r * scale, c.width + r * 2 * scale, c.height + r * 2 * scale);
    g.filter = "none";
    byRad.set(r, c);
  }
  return byRad.get(r);
}

export function drawRackFocus(ctx, img, x, y, w, h, focusAmount = 1, opts = {}) {
  const { blurRadius = 10, zoom = 1.0, panX = 0.5, panY = 0.5, filter = "none", alpha = 1, radius = 0 } = opts;
  const f = clamp(focusAmount, 0, 1);
  if (f >= 0.99) {
    drawCover(ctx, img, x, y, w, h, { zoom, panX, panY, filter, alpha, radius });
    return;
  }
  const blurred = getBlurredImage(img, blurRadius);
  if (f <= 0.01) {
    drawCover(ctx, blurred, x, y, w, h, { zoom, panX, panY, filter, alpha, radius });
    return;
  }
  drawCover(ctx, blurred, x, y, w, h, { zoom, panX, panY, filter, alpha, radius });
  drawCover(ctx, img, x, y, w, h, { zoom, panX, panY, filter, alpha: alpha * f, radius });
}

// Unified Camera2D Rig v2: keyframed pan/zoom/tilt/focus + `target: [tx, ty]` lookAt,
// rotation-safe edge clamping (`clamp: true`), handheld breathing, `kenBurns()`, `timeRamp()`,
// and integrated `hitTimes` shake inside `withCamera()`.
const _CAM_EASES = {
  linear: (x) => clamp(x, 0, 1),
  eo: (x) => Easing.easeOutCubic(clamp(x, 0, 1)),
  ei: (x) => Easing.easeInCubic(clamp(x, 0, 1)),
  eio: (x) => Easing.easeInOutCubic(clamp(x, 0, 1)),
  soft: (x) => smoothstep(0, 1, clamp(x, 0, 1)),
};

function _resolveCamOffset(k, W, H) {
  const zoom = k.zoom ?? 1;
  const tilt = k.tilt ?? 0;
  if (Array.isArray(k.target) && k.target.length >= 2) {
    const dx = k.target[0] - W * 0.5;
    const dy = k.target[1] - H * 0.5;
    const ct = Math.cos(tilt), st = Math.sin(tilt);
    return {
      x: -zoom * (ct * dx - st * dy),
      y: -zoom * (st * dx + ct * dy),
      zoom,
      tilt,
      focus: k.focus ?? 1,
    };
  }
  return { x: k.x ?? 0, y: k.y ?? 0, zoom, tilt, focus: k.focus ?? 1 };
}

export function clampCameraToFrame(cam, W = 1920, H = 1080) {
  const tilt = cam.tilt ?? 0;
  const ct = Math.abs(Math.cos(tilt)), st = Math.abs(Math.sin(tilt));
  const minZoom = Math.max((W * ct + H * st) / W, (H * ct + W * st) / H);
  const zoom = Math.max(cam.zoom ?? 1, minZoom);
  const needW = W * ct + H * st;
  const needH = H * ct + W * st;
  const maxX = Math.max(0, (zoom * W - needW) * 0.5);
  const maxY = Math.max(0, (zoom * H - needH) * 0.5);
  return {
    ...cam,
    zoom,
    x: clamp(cam.x ?? 0, -maxX, maxX),
    y: clamp(cam.y ?? 0, -maxY, maxY),
  };
}

export function evalCameraPath(t, keyframes, opts = {}) {
  const W = opts.W ?? 1920, H = opts.H ?? 1080;
  const list = (keyframes || []).slice().sort((a, b) => a.t - b.t);
  let state = { x: 0, y: 0, zoom: 1, tilt: 0, focus: 1 };
  if (list.length === 1) {
    state = _resolveCamOffset(list[0], W, H);
  } else if (list.length >= 2) {
    if (t <= list[0].t) {
      state = _resolveCamOffset(list[0], W, H);
    } else if (t >= list[list.length - 1].t) {
      state = _resolveCamOffset(list[list.length - 1], W, H);
    } else {
      for (let i = 0; i < list.length - 1; i++) {
        const a = list[i], b = list[i + 1];
        if (t >= a.t && t <= b.t) {
          const sa = _resolveCamOffset(a, W, H);
          const sb = _resolveCamOffset(b, W, H);
          const ef = _CAM_EASES[b.ease || a.ease || "eio"] || _CAM_EASES.eio;
          const u = ef((t - a.t) / Math.max(0.001, b.t - a.t));
          state = {
            x: lerp(sa.x, sb.x, u),
            y: lerp(sa.y, sb.y, u),
            zoom: lerp(sa.zoom, sb.zoom, u),
            tilt: lerp(sa.tilt, sb.tilt, u),
            focus: lerp(sa.focus, sb.focus, u),
          };
          break;
        }
      }
    }
  }
  const breath = opts.breath ?? 0;
  if (breath > 0.001) {
    const seed = opts.seed ?? 19;
    const speed = opts.breathSpeed ?? 0.38;
    // noise2D() already returns [-1, 1] (vendor/motion.js)
    const nx = noise2D(t * speed, 1.7, seed);
    const ny = noise2D(t * speed * 0.87, 4.3, seed + 7);
    const nt = noise2D(t * speed * 0.62, 7.1, seed + 19);
    state.x += nx * 5.0 * breath;
    state.y += ny * 3.5 * breath;
    state.tilt += nt * 0.0028 * breath;
    // Map noise2D [-1, 1] -> [0, 1] so breathing zoom stays >= keyframe zoom (never shrinks < 1.0)
    state.zoom *= 1 + (0.5 + 0.5 * noise2D(t * speed * 0.55, 9.2, seed + 31)) * 0.010 * breath;
  }
  return opts.clamp ? clampCameraToFrame(state, W, H) : state;
}

export function kenBurns(t, start, end, preset = "zoom_in", opts = {}) {
  const s = opts.strength ?? 1.0;
  const W = opts.W ?? 1920, H = opts.H ?? 1080;
  const pan = 68 * s, zHi = 1 + 0.14 * s, zMid = 1 + 0.10 * s;
  const maps = {
    zoom_in:   [{ t: start, x: 0, y: 0, zoom: 1.02 }, { t: end, x: 0, y: 0, zoom: zHi }],
    zoom_out:  [{ t: start, x: 0, y: 0, zoom: zHi }, { t: end, x: 0, y: 0, zoom: 1.02 }],
    pan_left:  [{ t: start, x: -pan, y: 0, zoom: zMid }, { t: end, x: pan, y: 0, zoom: zMid }],
    pan_right: [{ t: start, x: pan, y: 0, zoom: zMid }, { t: end, x: -pan, y: 0, zoom: zMid }],
    pan_up:    [{ t: start, x: 0, y: -pan * 0.6, zoom: zMid }, { t: end, x: 0, y: pan * 0.6, zoom: zMid }],
    pan_down:  [{ t: start, x: 0, y: pan * 0.6, zoom: zMid }, { t: end, x: 0, y: -pan * 0.6, zoom: zMid }],
    push_tl:   [{ t: start, x: 0, y: 0, zoom: 1.03 }, { t: end, x: pan * 0.9, y: pan * 0.55, zoom: zHi }],
    push_tr:   [{ t: start, x: 0, y: 0, zoom: 1.03 }, { t: end, x: -pan * 0.9, y: pan * 0.55, zoom: zHi }],
    push_bl:   [{ t: start, x: 0, y: 0, zoom: 1.03 }, { t: end, x: pan * 0.9, y: -pan * 0.55, zoom: zHi }],
    push_br:   [{ t: start, x: 0, y: 0, zoom: 1.03 }, { t: end, x: -pan * 0.9, y: -pan * 0.55, zoom: zHi }],
  };
  const kf = maps[preset] || maps.zoom_in;
  kf[1].ease = opts.ease || "soft";
  return evalCameraPath(t, kf, {
    W, H,
    breath: opts.breath ?? 0.35,
    seed: opts.seed ?? 19,
    clamp: opts.clamp !== false,
  });
}

// Deterministic slow-motion / speed-ramp progress curve in [0..1] (ready for B-roll & animations)
export function timeRamp(t, start, end, mode = "slow_mid") {
  const u = prog(t, start, end);
  if (Array.isArray(mode) && mode.length >= 2) {
    // Custom speed keyframes [{u:0..1, speed:0.2..4}] integrated numerically
    const pts = mode.slice().sort((a, b) => a.u - b.u);
    const spd = (x) => {
      if (x <= pts[0].u) return Math.max(0.05, pts[0].speed);
      if (x >= pts[pts.length - 1].u) return Math.max(0.05, pts[pts.length - 1].speed);
      for (let i = 0; i < pts.length - 1; i++) {
        if (x >= pts[i].u && x <= pts[i + 1].u) {
          const f = (x - pts[i].u) / Math.max(1e-4, pts[i + 1].u - pts[i].u);
          return Math.max(0.05, lerp(pts[i].speed, pts[i + 1].speed, f));
        }
      }
      return 1;
    };
    const steps = 64;
    let total = 0, part = 0;
    for (let i = 0; i < steps; i++) {
      const m = (i + 0.5) / steps;
      const v = spd(m);
      total += v;
      if (m <= u) part += v;
      else if (i / steps < u) part += v * ((u - i / steps) * steps);
    }
    return clamp(part / (total || 1), 0, 1);
  }
  if (mode === "linear") return u;
  if (mode === "fast_in") return Easing.easeOutCubic(u);
  if (mode === "fast_out") return Easing.easeInCubic(u);
  if (mode === "ease_hold") return smoothstep(0, 1, u);
  // "slow_mid": fast entry -> smooth slow-mo middle -> fast exit (classic documentary speed ramp)
  const k = u * 2 - 1;
  return clamp(0.5 + (0.68 * Math.pow(k, 3) + 0.32 * k) * 0.5, 0, 1);
}

export function camLayer(cam, depth = 1.0) {
  const c = cam || { x: 0, y: 0, zoom: 1, tilt: 0, focus: 1 };
  return {
    x: c.x * depth,
    y: c.y * depth,
    zoom: 1 + (c.zoom - 1) * depth,
    tilt: c.tilt * depth,
    focus: c.focus,
  };
}

export function withCamera(ctx, cam, drawFn, opts = {}) {
  const W = opts.W ?? 1920, H = opts.H ?? 1080;
  const pivotX = opts.pivotX ?? W * 0.5, pivotY = opts.pivotY ?? H * 0.5;
  const c = opts.depth !== undefined ? camLayer(cam, opts.depth) : (cam || { x: 0, y: 0, zoom: 1, tilt: 0 });
  let shakeX = opts.shakeX ?? 0, shakeY = opts.shakeY ?? 0;
  if (opts.t !== undefined && Array.isArray(opts.hitTimes) && opts.hitTimes.length) {
    const [hx, hy] = impactShake(opts.t, opts.hitTimes, opts.shakeAmp ?? 14);
    shakeX += hx;
    shakeY += hy;
  }
  ctx.save();
  try {
    ctx.translate(pivotX + (c.x || 0) + shakeX, pivotY + (c.y || 0) + shakeY);
    if (c.tilt) ctx.rotate(c.tilt);
    if (c.zoom && c.zoom !== 1) ctx.scale(c.zoom, c.zoom);
    ctx.translate(-pivotX, -pivotY);
    drawFn(c);
  } finally {
    ctx.restore();
  }
}

export const FONT = {
  display: '"Oswald", "Noto Sans Devanagari", "Bahnschrift", "Arial Narrow", sans-serif',
  heavy: '"Oswald", "Noto Sans Devanagari", "Impact", "Arial Black", sans-serif',
  serif: '"Georgia", "Noto Sans Devanagari", "Cambria", "Times New Roman", serif',
  sans: '"Inter", "Noto Sans Devanagari", "Segoe UI", "Nirmala UI", "Arial", sans-serif',
  mono: '"JetBrains Mono", "Consolas", "Courier New", monospace',
};

const _FONT_SPECS = [
  { family: "Oswald", file: "Oswald-Variable.ttf", weight: "200 700" },
  { family: "Inter", file: "Inter-Variable.ttf", weight: "100 900" },
  { family: "JetBrains Mono", file: "JetBrainsMono-Variable.ttf", weight: "100 800" },
  { family: "Noto Sans Devanagari", file: "NotoSansDevanagari-Variable.ttf", weight: "100 900" },
];
const _DEVANAGARI_RE = /[\u0900-\u097F]/;
const _hasDevanagari = (s) => _DEVANAGARI_RE.test(String(s ?? ""));

let _fontsPromise = null;
export function loadEditorialFonts(opts = {}) {
  if (typeof document === "undefined" || typeof FontFace === "undefined" || !document.fonts) {
    return Promise.resolve([]);
  }
  if (_fontsPromise && !opts.force) return _fontsPromise;
  const baseUrl = opts.baseUrl || new URL("../vendor/fonts/", import.meta.url).href;
  const normalizedBase = baseUrl.endsWith("/") ? baseUrl : `${baseUrl}/`;
  _fontsPromise = Promise.all(
    _FONT_SPECS.map(async (spec) => {
      try {
        const url = new URL(spec.file, normalizedBase).href;
        const ff = new FontFace(spec.family, `url("${url}")`, {
          weight: spec.weight,
          style: "normal",
          display: "block",
        });
        const loaded = await ff.load();
        document.fonts.add(loaded);
        return { family: spec.family, status: "loaded" };
      } catch (err) {
        if (opts.strict) throw err;
        return { family: spec.family, status: "fallback", error: String(err) };
      }
    })
  ).then(async (res) => {
    await document.fonts.ready;
    return res;
  });
  return _fontsPromise;
}

export const prog = (t, s, e) => clamp((t - s) / Math.max(0.01, e - s), 0, 1);
export const eo = (x) => Easing.easeOutCubic(clamp(x, 0, 1));
export const eio = (x) => Easing.easeInOutCubic(clamp(x, 0, 1));

export function loadImages(map) {
  const fontsP = loadEditorialFonts();
  const imgsP = Promise.all(
    Object.entries(map || {}).map(
      ([k, src]) =>
        new Promise((res, rej) => {
          const im = new Image();
          im.onload = () => res([k, im]);
          im.onerror = () => rej(new Error(`Failed to load image: ${src}`));
          im.src = src;
        })
    )
  ).then(Object.fromEntries);
  return Promise.all([fontsP, imgsP]).then(([, imgs]) => imgs);
}

// Offscreen cached textured plates (built once per worker = fast render)
const _plates = new Map();
export function drawPlate(ctx, kind, W = 1920, H = 1080) {
  const key = `${kind}_${W}x${H}`;
  if (!_plates.has(key)) {
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const g = c.getContext("2d");
    const rng = createRng(kind.split("").reduce((a, ch) => a * 31 + ch.charCodeAt(0), 17));
    if (kind === "paper" || kind === "ledger") {
      const gr = g.createRadialGradient(W * 0.48, H * 0.42, W * 0.1, W * 0.5, H * 0.5, W * 0.72);
      gr.addColorStop(0, kind === "paper" ? PAL.paper : PAL.ledger);
      gr.addColorStop(1, kind === "paper" ? "#DDD2BA" : "#E5DFD2");
      g.fillStyle = gr; g.fillRect(0, 0, W, H);
      g.strokeStyle = kind === "ledger" ? "rgba(23,26,31,0.065)" : "rgba(23,26,31,0.032)";
      const step = kind === "ledger" ? 64 : 96;
      for (let x = 0; x < W; x += step) { g.beginPath(); g.moveTo(x + 0.5, 0); g.lineTo(x + 0.5, H); g.stroke(); }
      for (let y = 0; y < H; y += step) { g.beginPath(); g.moveTo(0, y + 0.5); g.lineTo(W, y + 0.5); g.stroke(); }
      if (kind === "paper") {
        const f = g.createLinearGradient(W * 0.485, 0, W * 0.525, 0);
        f.addColorStop(0, "rgba(70,55,30,0)"); f.addColorStop(0.5, "rgba(70,55,30,0.05)"); f.addColorStop(1, "rgba(70,55,30,0)");
        g.fillStyle = f; g.fillRect(W * 0.485, 0, W * 0.04, H);
      }
      for (let i = 0; i < 2400; i++) {
        g.fillStyle = `rgba(38,32,24,${(0.015 + rng() * 0.038).toFixed(3)})`;
        g.fillRect(rng() * W, rng() * H, 1 + rng() * 1.4, 1 + rng() * 1.4);
      }
    } else if (kind === "slate" || kind === "blueprint") {
      const gr = g.createRadialGradient(W * 0.55, H * 0.44, W * 0.08, W * 0.5, H * 0.5, W * 0.78);
      gr.addColorStop(0, kind === "slate" ? "#1B3648" : "#10283D");
      gr.addColorStop(1, kind === "slate" ? "#0A151E" : "#0A1A29");
      g.fillStyle = gr; g.fillRect(0, 0, W, H);
      g.strokeStyle = kind === "blueprint" ? "rgba(147,197,253,0.08)" : "rgba(180,210,228,0.055)";
      const step = kind === "blueprint" ? 40 : 80;
      for (let x = 0; x < W; x += step) { g.beginPath(); g.moveTo(x + 0.5, 0); g.lineTo(x + 0.5, H); g.stroke(); }
      for (let y = 0; y < H; y += step) { g.beginPath(); g.moveTo(0, y + 0.5); g.lineTo(W, y + 0.5); g.stroke(); }
    } else {
      const gr = g.createRadialGradient(W * 0.5, H * 0.4, W * 0.06, W * 0.5, H * 0.5, W * 0.78);
      gr.addColorStop(0, "#262B34"); gr.addColorStop(0.6, "#181B21"); gr.addColorStop(1, "#0E1014");
      g.fillStyle = gr; g.fillRect(0, 0, W, H);
      g.fillStyle = "rgba(255,255,255,0.02)";
      for (let x = 8; x < W; x += 18) for (let y = 8; y < H; y += 18) { g.beginPath(); g.arc(x, y, 1.0, 0, TAU); g.fill(); }
    }
    _plates.set(key, c);
  }
  ctx.drawImage(_plates.get(key), 0, 0);
}

export function impactShake(t, hitTimes, amp = 14) {
  let dx = 0, dy = 0;
  for (const ht of hitTimes) {
    const dt = t - ht;
    if (dt >= 0 && dt < 0.28) {
      const k = Math.pow(1 - dt / 0.28, 2.2) * amp;
      dx += Math.sin(dt * 95) * k;
      dy += Math.cos(dt * 117) * k * 0.65;
    }
  }
  return [dx, dy];
}

// Convert Jev 1.14 `subject_box` ({norm:{left,top,right,bottom}} or {x,y,w,h}) into safe panX/panY framing.
function _panFromSubjectBox(img, opts, defaultX, defaultY) {
  let panX = opts.panX ?? defaultX;
  let panY = opts.panY ?? defaultY;
  const sb = opts.subjectBox;
  if (!sb || !img || !img.width || !img.height) return [panX, panY];
  let cx, cy;
  if (sb.norm && typeof sb.norm.left === "number") {
    cx = (sb.norm.left + sb.norm.right) * 0.5;
    cy = (sb.norm.top + sb.norm.bottom) * 0.5;
  } else if (typeof sb.x === "number" && typeof sb.w === "number") {
    cx = (sb.x + sb.w * 0.5) / img.width;
    cy = (sb.y + sb.h * 0.5) / img.height;
  } else {
    return [panX, panY];
  }
  const headBias = opts.headBias ?? -0.04; // slight upward bias keeps foreheads safe!
  panX = opts.panX !== undefined ? opts.panX : clamp(cx, 0, 1);
  panY = opts.panY !== undefined ? opts.panY : clamp(cy + headBias, 0, 1);
  return [panX, panY];
}

export function drawCover(ctx, img, x, y, w, h, opts = {}) {
  const { zoom = 1.0, filter = "none", alpha = 1, radius = 0 } = opts;
  if (!img || !(img.width > 0 && img.height > 0)) return;
  const [panX, panY] = _panFromSubjectBox(img, opts, 0.5, 0.5);
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.beginPath();
  if (radius > 0) ctx.roundRect(x, y, w, h, radius); else ctx.rect(x, y, w, h);
  ctx.clip();
  if (filter !== "none") ctx.filter = filter;
  const ir = img.width / img.height, br = w / h;
  let sw, sh;
  if (ir > br) { sh = img.height / zoom; sw = sh * br; } else { sw = img.width / zoom; sh = sw / br; }
  const sx = clamp((img.width - sw) * panX, 0, img.width - sw);
  const sy = clamp((img.height - sh) * panY, 0, img.height - sh);
  ctx.drawImage(img, sx, sy, sw, sh, x, y, w, h);
  ctx.restore();
}

export function drawPhotoPrint(ctx, img, x, y, w, h, opts = {}) {
  const { angle = 0, border = 16, zoom = 1.04, filter = "contrast(1.08) sepia(0.16)", tape = true, paper = "#F5EFE3", alpha = 1 } = opts;
  const [panX, panY] = _panFromSubjectBox(img, opts, 0.5, 0.25);
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.translate(x + w * 0.5, y + h * 0.5);
  ctx.rotate(angle);
  ctx.shadowColor = "rgba(0,0,0,0.58)"; ctx.shadowBlur = 42; ctx.shadowOffsetY = 20;
  ctx.fillStyle = paper; ctx.fillRect(-w * 0.5 - border, -h * 0.5 - border, w + border * 2, h + border * 2);
  ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;
  drawCover(ctx, img, -w * 0.5, -h * 0.5, w, h, { zoom, panX, panY, filter });
  ctx.strokeStyle = "rgba(0,0,0,0.18)"; ctx.lineWidth = 1.5; ctx.strokeRect(-w * 0.5, -h * 0.5, w, h);
  if (tape) {
    ctx.fillStyle = "rgba(244,230,185,0.74)";
    ctx.save(); ctx.translate(0, -h * 0.5 - border + 2); ctx.rotate(-0.04); ctx.fillRect(-58, -12, 116, 24); ctx.restore();
  }
  ctx.restore();
}

export function drawPaperTearWipe(ctx, imgBefore, imgAfter, p, W = 1920, H = 1080, opts = {}) {
  const wipe = eio(clamp(p, 0, 1));
  drawCover(ctx, imgBefore, 0, 0, W, H, opts.before || { zoom: 1.12, filter: "sepia(0.55) brightness(0.68)" });
  const wipeX = lerp(-240, W + 320, wipe);
  ctx.save();
  ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(wipeX, 0);
  for (let y = 0; y <= H; y += 36) ctx.lineTo(wipeX - 180 * (y / H) + noise2D(y * 0.04, 1.3, 91) * 18, y);
  ctx.lineTo(0, H); ctx.closePath();
  ctx.save(); ctx.clip();
  drawCover(ctx, imgAfter, 0, 0, W, H, opts.after || { zoom: 1.06, filter: "contrast(1.14) saturate(1.16)" });
  ctx.restore();
  ctx.strokeStyle = "#F5F0E6"; ctx.lineWidth = 10; ctx.stroke();
  ctx.restore();
}

export function drawScreenshotSpotlight(ctx, stage, img, t, start, end, cropRect, highlights, opts = {}) {
  const W = stage.W, H = stage.H;
  const {
    urlLabel = "source.org",
    badge = "VERIFIED SOURCE",
    tilt = -0.01,
    paperTint = true,
    paperColor = PAL.docWhite,
    bgBlur = 8,
    bgGrade = "editorial_clean",
    dimOthers = 0,
  } = opts;
  const p = prog(t, start, end);
  const z = lerp(1.0, 1.065, eo(p));
  // Cached half-res blur backdrop (fast on CPU Chromium — zero per-frame blur!)
  const bgSrc = bgBlur > 0 ? getBlurredImage(img, bgBlur) : img;
  drawCover(ctx, bgSrc, 0, 0, W, H, { zoom: 1.0, filter: gradeFilter(bgGrade, "brightness(0.30) grayscale(0.45)") });

  const barH = 46, maxCw = 1580, maxImgH = 774;
  if (!img || !(img.width > 0 && img.height > 0)) return;
  const [rawSx, rawSy, rawSw, rawSh] = cropRect || [0, 0, img.width, img.height];
  const sx = clamp(rawSx, 0, img.width - 1);
  const sy = clamp(rawSy, 0, img.height - 1);
  const sw = clamp(rawSw, 1, img.width - sx);
  const sh = clamp(rawSh, 1, img.height - sy);
  const cropRatio = Math.max(0.25, sw / Math.max(1, sh));
  const boxRatio = maxCw / maxImgH;
  const cw = cropRatio >= boxRatio ? maxCw : Math.round(maxImgH * cropRatio);
  const imgAreaH = cropRatio >= boxRatio ? Math.round(maxCw / cropRatio) : maxImgH;
  const ch = imgAreaH + barH;
  const cy = 84 + Math.round((820 - ch) * 0.5);
  const urlBarW = Math.min(620, Math.max(200, cw - 360));
  ctx.save();
  ctx.translate(W * 0.5, cy + ch * 0.5);
  ctx.rotate(tilt * (1 - p * 0.35));
  ctx.shadowColor = "rgba(0,0,0,0.68)"; ctx.shadowBlur = 55; ctx.shadowOffsetY = 26;
  ctx.fillStyle = paperTint ? paperColor : "#FFFFFF";
  ctx.beginPath(); ctx.roundRect(-cw * 0.5, -ch * 0.5, cw, ch, 12); ctx.fill();
  ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;
  ctx.save(); ctx.beginPath(); ctx.roundRect(-cw * 0.5, -ch * 0.5, cw, ch, 12); ctx.clip();

  ctx.fillStyle = "#1E2430"; ctx.fillRect(-cw * 0.5, -ch * 0.5, cw, barH);
  ["#EF4444", "#F59E0B", "#10B981"].forEach((col, i) => {
    ctx.fillStyle = col; ctx.beginPath(); ctx.arc(-cw * 0.5 + 26 + i * 20, -ch * 0.5 + 23, 6, 0, TAU); ctx.fill();
  });
  ctx.fillStyle = "#334155"; ctx.beginPath(); ctx.roundRect(-cw * 0.5 + 100, -ch * 0.5 + 10, urlBarW, 26, 6); ctx.fill();

  const imgAreaY = -ch * 0.5 + barH;
  const effW = sw / z, effH = sh / z;
  // Anchor zoom smoothly toward the active highlight line (instead of always zooming dead-center!)
  let focusX = sx + sw * 0.5;
  let focusY = sy + sh * 0.5;
  const hlList = highlights || [];
  let focusHl = null;
  let focusW = 0;
  for (const hl of hlList) {
    if (t >= (hl.t0 - 0.3) && t <= hl.t1) {
      focusHl = hl;
      focusW = eo(prog(t, hl.t0 - 0.3, hl.t1));
      break;
    }
    if (t > hl.t1) {
      focusHl = hl;
      focusW = 1;
    }
  }
  if (focusHl) {
    const hcx = focusHl.x + focusHl.w * 0.5;
    const hcy = focusHl.y + focusHl.h * 0.5;
    focusX = lerp(focusX, hcx, focusW * 0.85);
    focusY = lerp(focusY, hcy, focusW * 0.85);
  }
  const ex = clamp(focusX - effW * 0.5, sx, sx + sw - effW);
  const ey = clamp(focusY - effH * 0.5, sy, sy + sh - effH);
  ctx.drawImage(img, ex, ey, effW, effH, -cw * 0.5, imgAreaY, cw, imgAreaH);

  // Off-white printed-document wash softens harsh #FFFFFF webpage glare while keeping ink crisp
  if (paperTint) {
    ctx.save();
    ctx.globalCompositeOperation = "multiply";
    ctx.fillStyle = "rgba(246, 239, 224, 0.85)";
    ctx.globalAlpha = 0.42;
    ctx.fillRect(-cw * 0.5, imgAreaY, cw, imgAreaH);
    ctx.restore();
  }

  const activeHls = [];
  for (const hl of highlights || []) {
    const hp = eo(prog(t, hl.t0, hl.t1));
    if (hp <= 0.01) continue;
    const hx = -cw * 0.5 + ((hl.x - ex) / effW) * cw;
    const hy = imgAreaY + ((hl.y - ey) / effH) * imgAreaH;
    const hw = (hl.w / effW) * cw * hp;
    const hh = (hl.h / effH) * imgAreaH;
    if (opts.urlLabel && hw>8 && hh>4 && hx<cw/2 && hx+hw>-cw/2 && hy<ch/2 && hy+hh>imgAreaY)
      globalThis.__studioTrace?.("proof",img);
    activeHls.push({ hl, hx, hy, hw, hh });
  }

  // Optional subtle spotlight dim outside highlighted line(s) (Nitish Rajput / Johnny Harris focus)
  if (dimOthers > 0.01 && activeHls.length) {
    ctx.save();
    ctx.beginPath();
    ctx.rect(-cw * 0.5, imgAreaY, cw, imgAreaH);
    for (const { hx, hy, hw, hh } of activeHls) {
      ctx.roundRect(hx - 4, hy - 2, hw + 8, hh + 4, 4);
    }
    ctx.fillStyle = `rgba(14, 18, 26, ${clamp(dimOthers, 0, 0.72).toFixed(3)})`;
    ctx.fill("evenodd");
    ctx.restore();
  }

  for (const { hl, hx, hy, hw, hh } of activeHls) {
    const rad = Math.min(hl.radius ?? 3, hh * 0.35, hw * 0.5);
    ctx.save();
    ctx.globalCompositeOperation = "multiply";
    ctx.fillStyle = hl.color || "rgba(255, 226, 82, 0.62)";
    ctx.beginPath();
    ctx.roundRect(hx, hy, hw, hh, rad);
    ctx.fill();
    ctx.restore();
    // Clean borderless highlighter by default (only draw thin border if caller explicitly passes a CSS color string)
    if (typeof hl.border === "string" && hl.border.trim()) {
      ctx.save();
      ctx.strokeStyle = hl.border;
      ctx.lineWidth = hl.borderWidth ?? 2.5;
      ctx.beginPath();
      ctx.roundRect(hx, hy, hw, hh, rad);
      ctx.stroke();
      ctx.restore();
    }
  }
  ctx.restore();
  stage.drawText(urlLabel, -cw * 0.5 + 114, -ch * 0.5 + 23, { size: 15, weight: 600, family: FONT.mono, color: "#CBD5E1", baseline: "middle", maxWidth: urlBarW - 24, decorative: true });
  drawMarkerStrip(stage, badge, cw * 0.5 - 20, -ch * 0.5 + 23, 1, { size: 16, bg: PAL.goldBright, color: PAL.ink, align: "right", padX: 16, padY: 5, maxWidth: Math.max(160, cw - urlBarW - 140) });
  ctx.restore();
}

export function drawArchivalTag(stage, text, x, y, alpha = 1, accent = PAL.china) {
  if (alpha <= 0.02) return;
  const ctx = stage.ctx;
  ctx.save(); ctx.globalAlpha = alpha;
  ctx.font = `700 18px ${FONT.mono}`;
  if ("letterSpacing" in ctx) ctx.letterSpacing = "2px";
  const tw = ctx.measureText(text).width + 46;
  ctx.fillStyle = "rgba(12,14,18,0.88)"; ctx.fillRect(x, y, tw, 40);
  ctx.fillStyle = accent; ctx.fillRect(x, y, 6, 40);
  ctx.restore();
  stage.drawText(text, x + 22, y + 21, { size: 18, weight: 700, family: FONT.mono, color: "#FAF8F2", baseline: "middle", alpha, letterSpacing: 2, decorative: true });
}

export function drawMarkerStrip(stage, text, x, y, progress, opts = {}) {
  const { size = 54, bg = PAL.goldBright, color = PAL.ink, family = FONT.display, weight = 800, align = "left", padX = 22, padY = 10, skew = -0.05, maxWidth = 1400, alpha = 1 } = opts;
  const p = eo(progress);
  if (p <= 0.01 || alpha <= 0.02) return;
  const ctx = stage.ctx;
  ctx.save(); ctx.globalAlpha = alpha; ctx.font = `${weight} ${size}px ${family}`;
  let s = size, tw = ctx.measureText(text).width;
  if (tw + padX * 2 > maxWidth) { s = Math.max(16, size * ((maxWidth - padX * 2) / tw)); ctx.font = `${weight} ${s}px ${family}`; tw = ctx.measureText(text).width; }
  const w = tw + padX * 2, h = s + padY * 2;
  const bx = align === "center" ? x - w * 0.5 : (align === "right" ? x - w : x);
  ctx.save(); ctx.translate(bx, y - h * 0.5); ctx.transform(1, 0, skew, 1, 0, 0);
  ctx.shadowColor = "rgba(0,0,0,0.22)"; ctx.shadowBlur = 12; ctx.shadowOffsetY = 5;
  ctx.fillStyle = bg; ctx.fillRect(0, 0, w * p, h); ctx.restore(); ctx.restore();
  const ta = alpha * smoothstep(0.18, 0.52, p);
  if (ta > 0.05) stage.drawText(text, bx + w * 0.5, y + 1, { size: s, weight, family, color, align: "center", baseline: "middle", alpha: ta, role: "title" });
}

export function drawRubberStamp(stage, text, x, y, hitProgress, opts = {}) {
  const { color = PAL.china, angle = -0.10, size = 48, backing = false } = opts;
  const p = clamp(hitProgress, 0, 1);
  if (p <= 0.01) return;
  const slam = p < 0.3 ? lerp(1.9, 0.94, Easing.easeInCubic(p / 0.3)) : lerp(0.94, 1.0, Easing.easeOutBack((p - 0.3) / 0.7));
  const ctx = stage.ctx;
  ctx.save(); ctx.translate(x, y); ctx.rotate(angle); ctx.scale(slam, slam);
  ctx.globalAlpha = clamp(p * 3.5, 0, 1) * 0.94;
  ctx.font = `900 ${size}px ${FONT.heavy}`;
  const ls = _hasDevanagari(text) ? 0 : 2;
  if ("letterSpacing" in ctx) ctx.letterSpacing = `${ls}px`;
  const tw = ctx.measureText(text).width + 44, th = size + 26;
  if (backing) { ctx.fillStyle = "rgba(245,239,227,0.92)"; ctx.shadowColor = "rgba(0,0,0,0.35)"; ctx.shadowBlur = 22; ctx.fillRect(-tw / 2 - 14, -th / 2 - 10, tw + 28, th + 20); ctx.shadowBlur = 0; }
  ctx.strokeStyle = color; ctx.lineWidth = 6; ctx.strokeRect(-tw / 2, -th / 2, tw, th);
  ctx.lineWidth = 2; ctx.strokeRect(-tw / 2 + 8, -th / 2 + 8, tw - 16, th - 16);
  ctx.restore();
  ctx.save(); ctx.translate(x, y); ctx.rotate(angle); ctx.scale(slam, slam);
  stage.drawText(text, 0, 2, { size, weight: 900, family: FONT.heavy, color, align: "center", baseline: "middle", alpha: clamp(p * 3.5, 0, 1) * 0.94, letterSpacing: ls, role: "stamp" });
  ctx.restore();
}

export function drawCinemaOverlay(ctx, t, dark = true, leak = 0, W = 1920, H = 1080) {
  const vg = ctx.createRadialGradient(W * 0.5, H * 0.5, W * 0.24, W * 0.5, H * 0.5, W * 0.68);
  vg.addColorStop(0, "rgba(0,0,0,0)"); vg.addColorStop(1, dark ? "rgba(0,0,0,0.56)" : "rgba(38,28,16,0.26)");
  ctx.fillStyle = vg; ctx.fillRect(0, 0, W, H);
  if (leak > 0.02) {
    const lg = ctx.createRadialGradient(W * 0.14, H * 0.18, 10, W * 0.14, H * 0.18, W * 0.65);
    lg.addColorStop(0, `rgba(255,148,54,${(leak * 0.55).toFixed(3)})`);
    lg.addColorStop(0.5, `rgba(220,56,38,${(leak * 0.22).toFixed(3)})`);
    lg.addColorStop(1, "rgba(0,0,0,0)");
    ctx.save(); ctx.globalCompositeOperation = "screen"; ctx.fillStyle = lg; ctx.fillRect(0, 0, W, H); ctx.restore();
  }
  const rng = createRng(Math.floor(t * 16) * 131 + 7);
  ctx.save(); ctx.fillStyle = "rgba(255,248,232,0.12)";
  for (let i = 0; i < 12; i++) { ctx.beginPath(); ctx.arc(rng() * W, rng() * H, 0.7 + rng() * 1.4, 0, TAU); ctx.fill(); }
  ctx.restore();
}

export function drawCutFX(ctx, t, cutTimes, W = 1920, H = 1080) {
  for (const ct of cutTimes) {
    const dt = t - ct;
    if (Math.abs(dt) < 0.14) {
      const k = Math.pow(1 - Math.abs(dt) / 0.14, 2.0);
      ctx.save(); ctx.globalCompositeOperation = "screen";
      ctx.fillStyle = `rgba(255,236,204,${(k * 0.42).toFixed(3)})`;
      ctx.fillRect(0, 0, W, H); ctx.restore();
    }
  }
}

function _wrapSubtitleLines(ctx, text, maxW, maxLines = 3) {
  const raw = String(text ?? "").trim();
  if (!raw) return [];
  if (ctx.measureText(raw).width <= maxW || !raw.includes(" ")) return [raw];
  const words = raw.split(/\s+/).filter(Boolean);
  // Prefer balanced 2 lines when it fits cleanly without shrinking
  if (words.length >= 2) {
    let best = 1, bestMax = Infinity;
    for (let i = 1; i < words.length; i++) {
      const w1 = ctx.measureText(words.slice(0, i).join(" ")).width;
      const w2 = ctx.measureText(words.slice(i).join(" ")).width;
      const mx = Math.max(w1, w2);
      const diff = Math.abs(w1 - w2);
      if (mx <= maxW && (mx < bestMax - 12 || (Math.abs(mx - bestMax) <= 12 && diff < Math.abs(bestMax - mx)))) {
        bestMax = mx;
        best = i;
      }
    }
    if (bestMax <= maxW) {
      return [words.slice(0, best).join(" "), words.slice(best).join(" ")];
    }
  }
  // Greedy wrap up to maxLines (keeps long Hindi/English sentences readable instead of squishing)
  const lines = [];
  let cur = words[0];
  for (let i = 1; i < words.length; i++) {
    const cand = `${cur} ${words[i]}`;
    if (ctx.measureText(cand).width <= maxW || lines.length >= maxLines - 1) {
      cur = cand;
    } else {
      lines.push(cur);
      cur = words[i];
    }
  }
  if (cur) lines.push(cur);
  return lines;
}

function _resolveActiveWordIndex(active, t, totalWords) {
  if (totalWords <= 0) return -1;
  if (Array.isArray(active.words) && active.words.length) {
    const wList = active.words;
    let lastStarted = -1;
    for (let i = 0; i < wList.length; i++) {
      const ws = Number(wList[i].start ?? active.start);
      const we = Number(wList[i].end ?? ws + 0.25);
      if (t >= ws && t < we) return Math.min(i, totalWords - 1);
      if (t >= ws) lastStarted = i;
    }
    return lastStarted >= 0 ? Math.min(lastStarted, totalWords - 1) : 0;
  }
  // Deterministic fallback when cues only provide { start, end, text }
  const words = String(active.text ?? "").trim().split(/\s+/).filter(Boolean);
  const weights = words.map((w) => Math.max(2, w.length));
  const wSum = weights.reduce((a, b) => a + b, 0) || 1;
  const u = clamp((t - active.start) / Math.max(0.05, active.end - active.start), 0, 0.9999);
  let acc = 0;
  for (let i = 0; i < weights.length; i++) {
    acc += weights[i] / wSum;
    if (u < acc) return i;
  }
  return Math.max(0, totalWords - 1);
}

export function drawDocSubtitle(stage, t, cues, opts = {}) {
  const active = (cues || []).find((c) => t >= c.start && t < c.end);
  if (!active || !active.text) return;
  const enter = eo((t - active.start) / 0.14), exit = eo((active.end - t) / 0.12);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.03) return;
  const ctx = stage.ctx;
  const size = opts.size || 28;
  const maxW = opts.maxWidth || 1360;
  const family = opts.family || FONT.sans;
  const wordHighlight = opts.wordHighlight !== false;
  const variant = opts.variant || "scrim"; // "scrim" (editorial cinema default) | "pill" (legacy)
  const dark = opts.dark !== false;
  const highlightColor = opts.highlightColor || (dark ? PAL.goldBright : PAL.accentA);
  const spokenColor = opts.spokenColor || (dark ? "#FAF8F2" : "#141820");
  const upcomingColor = opts.upcomingColor || (dark ? "rgba(250,248,242,0.72)" : "rgba(20,24,32,0.58)");
  const highlightBg = opts.highlightBg || null;
  const bg = opts.bg || "rgba(10,13,18,0.82)";

  ctx.save();
  ctx.font = `600 ${size}px ${family}`;
  if ("letterSpacing" in ctx) ctx.letterSpacing = "0px";
  const lines = _wrapSubtitleLines(ctx, active.text, maxW, opts.maxLines || 3);
  if (!lines.length) { ctx.restore(); return; }
  const lineH = size + (lines.length >= 3 ? 6 : 8);
  const rawLw = Math.max(...lines.map((l) => ctx.measureText(l).width));
  const scaleFit = rawLw > maxW ? Math.max(0.72, maxW / rawLw) : 1;
  const effSize = size * scaleFit;
  const effLineH = lineH * scaleFit;
  const lw = Math.min(maxW, rawLw * scaleFit);
  const bw = lw + 56;
  const bh = lines.length * effLineH + 16;
  const bottomEdge = stage.H - 22;
  const cy = bottomEdge - bh * 0.5;
  const lift = lerp(8, 0, enter);
  const boxX = stage.W * 0.5 - bw * 0.5;
  const boxY = cy - bh * 0.5 + lift;
  globalThis.__studioTrace?.("subtitle");
  if (boxY < 928 || boxX < 0 || rawLw * scaleFit > stage.W || boxY + bh > stage.H)
    globalThis.__studioTrace?.("subtitle-overflow");

  ctx.globalAlpha = alpha;
  if (variant === "pill") {
    ctx.fillStyle = bg;
    ctx.beginPath();
    ctx.roundRect(boxX, boxY, bw, bh, 10);
    ctx.fill();
  } else {
    // Subtle feathered cinema scrim (zero chunky rounded box!) — crisp on both B-roll and ivory paper
    const scH = Math.max(145, bh + 58);
    const sg = ctx.createLinearGradient(0, stage.H - scH, 0, stage.H);
    if (dark) {
      sg.addColorStop(0, "rgba(8,10,14,0)");
      sg.addColorStop(0.55, "rgba(8,10,14,0.48)");
      sg.addColorStop(1, "rgba(8,10,14,0.78)");
    } else {
      sg.addColorStop(0, "rgba(245,240,227,0)");
      sg.addColorStop(0.6, "rgba(245,240,227,0.72)");
      sg.addColorStop(1, "rgba(235,227,208,0.92)");
    }
    ctx.fillStyle = sg;
    ctx.fillRect(0, stage.H - scH, stage.W, scH);
  }
  ctx.restore();

  if (!wordHighlight) {
    lines.forEach((ln, i) => {
      const ly = cy + lift + (i - (lines.length - 1) * 0.5) * effLineH;
      stage.drawText(ln, stage.W * 0.5, ly, {
        size: effSize, weight: 600, family, color: spokenColor,
        align: "center", baseline: "middle", alpha, maxWidth: maxW,
        letterSpacing: 0, decorative: true,
      });
    });
    return;
  }

  const allWords = lines.flatMap((ln) => ln.split(/\s+/).filter(Boolean));
  const activeIdx = _resolveActiveWordIndex(active, t, allWords.length);
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.textBaseline = "middle";
  ctx.textAlign = "left";
  if ("letterSpacing" in ctx) ctx.letterSpacing = "0px";
  if (variant !== "pill" && dark) {
    ctx.shadowBlur = 12;
    ctx.shadowColor = "rgba(0,0,0,0.65)";
  }
  let wordCursor = 0;
  lines.forEach((ln, li) => {
    const words = ln.split(/\s+/).filter(Boolean);
    const ly = cy + lift + (li - (lines.length - 1) * 0.5) * effLineH;
    // Measure each word using its ACTUAL rendered weight (700 active / 600 rest) so bold never touches next word!
    ctx.font = `600 ${effSize.toFixed(1)}px ${family}`;
    const spaceW = ctx.measureText(" ").width;
    const widths = words.map((wd, wi) => {
      const isAct = (wordCursor + wi) === activeIdx;
      ctx.font = `${isAct ? 700 : 600} ${effSize.toFixed(1)}px ${family}`;
      return ctx.measureText(wd).width;
    });
    const rawLineW = widths.reduce((a, b) => a + b, 0) + spaceW * Math.max(0, words.length - 1);
    const lineFit = rawLineW > maxW ? (maxW / rawLineW) : 1;
    const renderSize = effSize * lineFit;
    const renderSpaceW = spaceW * lineFit;
    const totalW = rawLineW * lineFit;
    let wx = stage.W * 0.5 - totalW * 0.5;
    words.forEach((wd, wi) => {
      const idx = wordCursor++;
      const ww = widths[wi] * lineFit;
      const isAct = idx === activeIdx;
      const isSpoken = idx < activeIdx;
      if (isAct && highlightBg) {
        ctx.fillStyle = highlightBg;
        ctx.beginPath();
        ctx.roundRect(wx - 5, ly - renderSize * 0.56, ww + 10, renderSize * 1.12, 5);
        ctx.fill();
      }
      ctx.font = `${isAct ? 700 : 600} ${renderSize.toFixed(1)}px ${family}`;
      ctx.fillStyle = isAct ? highlightColor : (isSpoken ? spokenColor : upcomingColor);
      ctx.fillText(wd, wx, ly);
      wx += ww + renderSpaceW;
    });
  });
  ctx.restore();
}

export function makeGeoProj(lonC, latC, scale, cx, cy) {
  const cl = Math.cos((latC * Math.PI) / 180);
  const fn = (lon, lat) => [cx + (lon - lonC) * scale * cl, cy - (lat - latC) * scale];
  fn.lonC = lonC;
  return fn;
}

function traceRings(ctx, rings, proj, wrapLon = false) {
  const lonC = wrapLon && typeof proj.lonC === "number" ? proj.lonC : null;
  ctx.beginPath();
  for (const r of rings) {
    if (!r.length) continue;
    let shift = 0;
    if (lonC !== null) {
      const refLon = r[0][0];
      if (refLon - lonC > 180) shift = -360;
      else if (refLon - lonC < -180) shift = 360;
    }
    const [x0, y0] = proj(r[0][0] + shift, r[0][1]); ctx.moveTo(x0, y0);
    for (let i = 1; i < r.length; i++) { const [x, y] = proj(r[i][0] + shift, r[i][1]); ctx.lineTo(x, y); }
    ctx.closePath();
  }
}

export function drawWorldMap(ctx, geoData, proj, opts = {}) {
  globalThis.__studioTrace?.("map");
  const { landFill = "#203647", landStroke = "rgba(255,255,255,0.12)", landAlpha = 0.72, highlight = {}, paperMode = false, graticule = true, wrapLon = false } = opts;
  ctx.save();
  if (graticule) {
    ctx.strokeStyle = paperMode ? "rgba(23,26,31,0.08)" : "rgba(180,210,228,0.06)"; ctx.lineWidth = 1;
    const gLonC = wrapLon && typeof proj.lonC === "number" ? proj.lonC : 0;
    const gStart = wrapLon ? Math.floor((gLonC - 180) / 10) * 10 : -180;
    const gEnd = wrapLon ? Math.ceil((gLonC + 180) / 10) * 10 : 180;
    for (let lon = gStart; lon <= gEnd; lon += 10) { const [a, b] = proj(lon, -60), [c, d] = proj(lon, 80); ctx.beginPath(); ctx.moveTo(a, b); ctx.lineTo(c, d); ctx.stroke(); }
    for (let lat = -60; lat <= 80; lat += 10) { const [a, b] = proj(gStart, lat), [c, d] = proj(gEnd, lat); ctx.beginPath(); ctx.moveTo(a, b); ctx.lineTo(c, d); ctx.stroke(); }
  }
  for (const [iso, polys] of Object.entries(geoData.countries || {})) {
    if (iso === "IND" || iso === "CHN") continue;
    const h = highlight[iso];
    traceRings(ctx, polys, proj, wrapLon);
    ctx.globalAlpha = h ? (h.alpha ?? 1) : landAlpha;
    ctx.fillStyle = h ? h.fill : landFill; ctx.fill();
    ctx.strokeStyle = h?.stroke || landStroke; ctx.lineWidth = h ? 1.8 : 0.9; ctx.stroke();
  }
  const drawSpecial = (polys, iso, legFill, legAlpha, defStroke, lwHi) => {
    if (!polys) return;
    const h = highlight[iso];
    const hasLegacy = legAlpha !== undefined || legFill !== undefined;
    const a = h ? (h.alpha ?? 1) : (legAlpha !== undefined ? legAlpha : (hasLegacy ? 0.9 : landAlpha));
    if (a <= 0) return;
    traceRings(ctx, polys, proj, wrapLon);
    ctx.globalAlpha = a;
    if (h) {
      ctx.fillStyle = h.fill;
      ctx.strokeStyle = h.stroke || defStroke;
      ctx.lineWidth = lwHi;
    } else if (hasLegacy) {
      ctx.fillStyle = legFill ?? (iso === "CHN" ? PAL.accentA : PAL.accentB);
      ctx.strokeStyle = defStroke;
      ctx.lineWidth = lwHi;
    } else {
      ctx.fillStyle = landFill;
      ctx.strokeStyle = landStroke;
      ctx.lineWidth = 0.9;
    }
    ctx.fill();
    ctx.stroke();
  };
  drawSpecial(geoData.china, "CHN", opts.chinaFill, opts.chinaAlpha, paperMode ? "#5D1210" : "#FFD5D2", 2);
  // Always draw official composite India silhouette cleanly ON TOP of neighbors!
  drawSpecial(geoData.india, "IND", opts.indiaFill, opts.indiaAlpha, paperMode ? "#693502" : "#FFE7C2", 2.2);
  ctx.restore();
}

export function drawGeoArc(ctx, proj, a, b, p = 1, opts = {}) {
  const { color = PAL.goldBright, width = 4.5, bend = 0.22 } = opts;
  const k = clamp(p, 0, 1); if (k <= 0.01) return;
  const [x0, y0] = proj(a[0], a[1]), [x1, y1] = proj(b[0], b[1]);
  const dist = Math.hypot(x1 - x0, y1 - y0) || 1;
  const cx = (x0 + x1) * 0.5 - ((y1 - y0) / dist) * dist * bend;
  const cy = (y0 + y1) * 0.5 + ((x1 - x0) / dist) * dist * bend;
  ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineCap = "round"; ctx.beginPath();
  let hx = x0, hy = y0;
  for (let i = 0; i <= Math.max(1, Math.round(48 * k)); i++) {
    const u = i / 48, iu = 1 - u;
    hx = iu * iu * x0 + 2 * iu * u * cx + u * u * x1; hy = iu * iu * y0 + 2 * iu * u * cy + u * u * y1;
    if (i === 0) ctx.moveTo(hx, hy); else ctx.lineTo(hx, hy);
  }
  ctx.stroke(); ctx.fillStyle = "#FFF"; ctx.beginPath(); ctx.arc(hx, hy, width * 1.4, 0, TAU); ctx.fill(); ctx.restore();
}

export function drawCityPin(stage, proj, lon, lat, label, opts = {}) {
  const { color = PAL.goldBright, textColor = PAL.white, t = 0, pulse = true, align = "left", dx = 14, dy = -6, size = 20, alpha = 1, bg = null } = opts;
  if (alpha <= 0.02) return;
  const [x, y] = proj(lon, lat);
  const ctx = stage.ctx;
  ctx.save(); ctx.globalAlpha = alpha;
  if (pulse) {
    const pr = (t * 0.9) % 1;
    ctx.strokeStyle = withAlpha(color, (1 - pr) * 0.78); ctx.lineWidth = 2.2;
    ctx.beginPath(); ctx.arc(x, y, 7 + pr * 22, 0, TAU); ctx.stroke();
  }
  ctx.fillStyle = "#11151C"; ctx.beginPath(); ctx.arc(x, y, 7.5, 0, TAU); ctx.fill();
  ctx.fillStyle = color; ctx.beginPath(); ctx.arc(x, y, 4.8, 0, TAU); ctx.fill();
  ctx.restore();
  if (!label) return;
  if (bg) {
    ctx.save(); ctx.globalAlpha = alpha; ctx.font = `700 ${size}px ${FONT.display}`;
    const tw = ctx.measureText(label).width + 22, th = size + 12;
    const bx = align === "right" ? x + dx - tw : (align === "center" ? x - tw * 0.5 : x + dx);
    ctx.fillStyle = bg; ctx.fillRect(bx, y + dy - th * 0.5, tw, th); ctx.restore();
    stage.drawText(label, bx + tw * 0.5, y + dy, { size, weight: 700, family: FONT.display, color: textColor, align: "center", baseline: "middle", alpha, role: "pin" });
  } else {
    const isLightTxt = /^#?[fFeEdDcC]/.test(String(textColor).trim()) || String(textColor).includes("255");
    stage.drawText(label, x + dx, y + dy, { size, weight: 700, family: FONT.display, color: textColor, align, baseline: "middle", alpha, letterSpacing: _hasDevanagari(label) ? 0 : 1.2, shadowBlur: isLightTxt ? 8 : 0, shadowColor: "rgba(0,0,0,0.7)", role: "pin" });
  }
}

export function drawArchivalCard(ctx, x, y, w, h, opts = {}) {
  const { bg = "#FAF6EE", border = "rgba(23,26,31,0.16)", angle = 0, shadow = 0.34, tape = false, pin = null, alpha = 1 } = opts;
  ctx.save();
  ctx.translate(x + w * 0.5, y + h * 0.5); ctx.rotate(angle); ctx.globalAlpha *= alpha;
  ctx.shadowColor = `rgba(0,0,0,${shadow})`; ctx.shadowBlur = 32; ctx.shadowOffsetY = 16;
  ctx.fillStyle = bg; ctx.fillRect(-w * 0.5, -h * 0.5, w, h);
  ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;
  ctx.strokeStyle = border; ctx.lineWidth = 1.6; ctx.strokeRect(-w * 0.5, -h * 0.5, w, h);
  if (tape) { ctx.fillStyle = "rgba(244,232,190,0.72)"; ctx.save(); ctx.translate(0, -h * 0.5); ctx.rotate(-0.04); ctx.fillRect(-48, -11, 96, 22); ctx.restore(); }
  if (pin) { ctx.fillStyle = pin; ctx.beginPath(); ctx.arc(0, -h * 0.5 + 12, 8, 0, TAU); ctx.fill(); }
  ctx.restore();
}

export function drawIsoBar(stage, x, baseY, w, d, h, topCol, leftCol, rightCol, labelTop = null, labelBot = null, opts = {}) {
  globalThis.__studioTrace?.("chart");
  const ctx = stage.ctx, hh = Math.max(2, h);
  ctx.save(); ctx.globalAlpha = opts.alpha ?? 1;
  ctx.fillStyle = "rgba(0,0,0,0.18)";
  ctx.beginPath(); ctx.moveTo(x - w * 0.5, baseY); ctx.lineTo(x + w * 0.5 + d + 14, baseY + 6); ctx.lineTo(x + w * 0.5 + d * 0.6 + 18, baseY - d * 0.4); ctx.lineTo(x - w * 0.5 + d, baseY - d * 0.55); ctx.closePath(); ctx.fill();
  ctx.fillStyle = leftCol; ctx.fillRect(x - w * 0.5, baseY - hh, w, hh);
  ctx.fillStyle = rightCol; ctx.beginPath(); ctx.moveTo(x + w * 0.5, baseY - hh); ctx.lineTo(x + w * 0.5 + d, baseY - hh - d * 0.55); ctx.lineTo(x + w * 0.5 + d, baseY - d * 0.55); ctx.lineTo(x + w * 0.5, baseY); ctx.closePath(); ctx.fill();
  ctx.fillStyle = topCol; ctx.beginPath(); ctx.moveTo(x - w * 0.5, baseY - hh); ctx.lineTo(x - w * 0.5 + d, baseY - hh - d * 0.55); ctx.lineTo(x + w * 0.5 + d, baseY - hh - d * 0.55); ctx.lineTo(x + w * 0.5, baseY - hh); ctx.closePath(); ctx.fill();
  ctx.restore();
  if (labelTop) stage.drawText(labelTop, x + d * 0.35, baseY - hh - d * 0.55 - 14, { size: opts.topSize || 42, weight: 800, family: FONT.display, color: opts.textColor || PAL.ink, align: "center", baseline: "bottom", alpha: opts.alpha ?? 1 });
  if (labelBot) stage.drawText(labelBot, x + d * 0.25, baseY + 24, { size: opts.botSize || 20, weight: 700, family: FONT.mono, color: opts.botColor || PAL.muted, align: "center", baseline: "top", alpha: opts.alpha ?? 1 });
}

export function drawLineChart(stage, rect, seriesList, xTicks, yTicks, progress, opts = {}) {
  globalThis.__studioTrace?.("chart");
  const {
    dark = false,
    xMin = 0, xMax = 1, yMin = 0, yMax = 100,
    unitPrefix = "", unitSuffix = "",
    turningPoints = [],
    printStyle = true,
  } = opts;
  const ctx = stage.ctx, p = clamp(progress, 0, 1);
  const gridCol = dark ? "rgba(255,255,255,0.10)" : "rgba(20,24,32,0.11)";
  const axisCol = dark ? "rgba(255,255,255,0.44)" : "rgba(20,24,32,0.56)";
  const textCol = dark ? "rgba(255,255,255,0.68)" : "#574F43";
  const mapX = (vx) => rect.x + ((vx - xMin) / (xMax - xMin || 1)) * rect.w;
  const mapY = (vy) => rect.y + rect.h - ((vy - yMin) / (yMax - yMin || 1)) * rect.h;
  ctx.save();
  for (const yt of yTicks) {
    const py = Math.round(mapY(yt)) + 0.5;
    const isBase = yt === yMin;
    ctx.strokeStyle = isBase ? axisCol : gridCol;
    ctx.lineWidth = isBase ? 1.8 : (printStyle ? 1.0 : 1.2);
    ctx.beginPath(); ctx.moveTo(rect.x, py); ctx.lineTo(rect.x + rect.w, py); ctx.stroke();
    stage.drawText(`${unitPrefix}${yt}${unitSuffix}`, rect.x - 16, py, { size: 17, weight: 600, family: FONT.mono, color: textCol, align: "right", baseline: "middle", decorative: true });
  }
  ctx.strokeStyle = axisCol; ctx.lineWidth = 1.8;
  ctx.beginPath(); ctx.moveTo(rect.x, rect.y + rect.h); ctx.lineTo(rect.x + rect.w, rect.y + rect.h); ctx.stroke();
  for (const xt of xTicks) {
    const px = mapX(xt);
    ctx.strokeStyle = axisCol; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(px, rect.y + rect.h); ctx.lineTo(px, rect.y + rect.h + 7); ctx.stroke();
    stage.drawText(String(xt), px, rect.y + rect.h + 16, { size: 17, weight: 700, family: FONT.mono, color: textCol, align: "center", baseline: "top", decorative: true });
  }

  // Optional Economist/Vox turning-point annotation pins (e.g. 1978 Deng, 1991 Reforms, 2001 WTO)
  const drawEnd = xMin + (xMax - xMin) * p;
  for (const tp of turningPoints || []) {
    if (tp.x > drawEnd + 0.001) continue;
    const px = mapX(tp.x);
    const pyTop = rect.y + (tp.yOffset ?? 36);
    const col = tp.color || (dark ? PAL.goldBright : PAL.accentA);
    const tAlpha = smoothstep(tp.x - 0.5, tp.x + 2.5, drawEnd);
    ctx.save();
    ctx.globalAlpha = clamp(tAlpha, 0.2, 1);
    ctx.strokeStyle = dark ? "rgba(255,255,255,0.28)" : "rgba(20,24,32,0.28)";
    ctx.lineWidth = 1.2;
    ctx.setLineDash([4, 5]);
    ctx.beginPath(); ctx.moveTo(px, pyTop + 26); ctx.lineTo(px, rect.y + rect.h); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = col;
    ctx.beginPath(); ctx.arc(px, pyTop + 26, 4.2, 0, TAU); ctx.fill();
    ctx.restore();
    if (tp.label) {
      stage.drawText(tp.label, px + 8, pyTop, { size: 13, weight: 700, family: FONT.mono, color: col, baseline: "top", alpha: clamp(tAlpha, 0.2, 1), letterSpacing: 1.1 });
    }
    if (tp.sub) {
      stage.drawText(tp.sub, px + 8, pyTop + 17, { size: 13, style: "italic", family: FONT.serif, color: textCol, baseline: "top", alpha: clamp(tAlpha, 0.2, 1) });
    }
  }

  // First pass: curves & gradient area fills; collect endpoint labels for collision avoidance
  const endLabels = [];
  for (const ser of seriesList) {
    const pts = ser.points; if (!pts || pts.length < 2) continue;
    if (ser.fill) {
      ctx.beginPath();
      let st = false, lx = rect.x, minY = rect.y + rect.h;
      for (let i = 0; i < pts.length; i++) {
        const [vx, vy] = pts[i];
        if (vx > drawEnd) {
          if (i > 0) {
            const [px0, py0] = pts[i - 1], f = (drawEnd - px0) / (vx - px0 || 1);
            lx = mapX(drawEnd); const my = mapY(lerp(py0, vy, f));
            minY = Math.min(minY, my); ctx.lineTo(lx, my);
          }
          break;
        }
        const mx = mapX(vx), my = mapY(vy);
        minY = Math.min(minY, my);
        if (!st) { ctx.moveTo(mx, rect.y + rect.h); ctx.lineTo(mx, my); st = true; } else ctx.lineTo(mx, my);
        lx = mx;
      }
      if (st) {
        ctx.lineTo(lx, rect.y + rect.h); ctx.closePath();
        const ag = ctx.createLinearGradient(0, minY, 0, rect.y + rect.h);
        ag.addColorStop(0, withAlpha(ser.color, dark ? 0.24 : 0.18));
        ag.addColorStop(1, withAlpha(ser.color, 0.01));
        ctx.fillStyle = ag;
        ctx.fill();
      }
    }
    ctx.beginPath(); ctx.strokeStyle = ser.color; ctx.lineWidth = ser.width || (printStyle ? 4.5 : 5.5); ctx.lineCap = "round"; ctx.lineJoin = "round";
    let ex = rect.x, ey = rect.y + rect.h, ev = pts[0][1];
    for (let i = 0; i < pts.length; i++) {
      const [vx, vy] = pts[i];
      if (vx > drawEnd) {
        if (i > 0) {
          const [px0, py0] = pts[i - 1], f = (drawEnd - px0) / (vx - px0 || 1);
          ev = lerp(py0, vy, f); ex = mapX(drawEnd); ey = mapY(ev); ctx.lineTo(ex, ey);
        }
        break;
      }
      ex = mapX(vx); ey = mapY(vy); ev = vy; if (i === 0) ctx.moveTo(ex, ey); else ctx.lineTo(ex, ey);
    }
    ctx.stroke();
    if (p > 0.04) {
      ctx.fillStyle = dark ? "#121417" : "#F6F1E5"; ctx.beginPath(); ctx.arc(ex, ey, 8, 0, TAU); ctx.fill();
      ctx.fillStyle = ser.color; ctx.beginPath(); ctx.arc(ex, ey, 5.2, 0, TAU); ctx.fill();
      if (ser.name) {
        const valTxt = ser.fmt ? ser.fmt(ev) : `${unitPrefix}${ev.toFixed(1)}${unitSuffix}`;
        endLabels.push({
          ex,
          rawY: ey + (ser.labelDy ?? -4),
          name: ser.name,
          valTxt,
          color: ser.color,
          alignRight: (ex + 16) > (rect.x + rect.w + 20),
        });
      }
    }
  }
  // Smart vertical separation so converging curves never collide endpoint labels!
  endLabels.sort((a, b) => a.rawY - b.rawY);
  const minGap = 64;
  for (let i = 1; i < endLabels.length; i++) {
    if (endLabels[i].rawY - endLabels[i - 1].rawY < minGap && Math.abs(endLabels[i].ex - endLabels[i - 1].ex) < 180) {
      endLabels[i].rawY = endLabels[i - 1].rawY + minGap;
    }
  }
  for (const lb of endLabels) {
    const lx = lb.alignRight ? lb.ex - 16 : lb.ex + 16;
    const align = lb.alignRight ? "right" : "left";
    const ly = clamp(lb.rawY, rect.y + 8, rect.y + rect.h - 14);
    if (printStyle) {
      stage.drawText(String(lb.name).toUpperCase(), lx, ly - 16, { size: 13, weight: 700, family: FONT.mono, color: lb.color, align, baseline: "middle", letterSpacing: 1.6 });
      stage.drawText(lb.valTxt, lx, ly + 12, { size: 32, weight: 700, family: FONT.display, color: lb.color, align, baseline: "middle" });
    } else {
      stage.drawText(`${lb.name} · ${lb.valTxt}`, lx, ly, { size: 22, weight: 800, family: FONT.display, color: lb.color, align, baseline: "middle" });
    }
  }
  ctx.restore();
}

export function drawChapterCard(stage, kicker, title, sub, p, opts = {}) {
  const { dark = true, accent = PAL.goldBright, bgImg = null } = opts;
  const ctx = stage.ctx, W = stage.W, H = stage.H;
  if (bgImg) {
    drawCover(ctx, bgImg, 0, 0, W, H, { zoom: lerp(1.04, 1.14, clamp(p, 0, 1)), filter: dark ? "grayscale(0.9) brightness(0.28) contrast(1.2)" : "grayscale(0.8) brightness(0.9) opacity(0.18)" });
  } else {
    drawPlate(ctx, dark ? "charcoal" : "paper", W, H);
  }
  const fade = Math.min(eo(p / 0.22), eo((1 - p) / 0.22));
  ctx.save(); ctx.globalAlpha = fade; ctx.fillStyle = accent;
  const lw = 160 * eo(p / 0.35); ctx.fillRect(W * 0.5 - lw * 0.5, H * 0.405, lw, 5); ctx.restore();
  stage.drawText(kicker.toUpperCase(), W * 0.5, H * 0.355, { size: 21, weight: 700, family: FONT.mono, color: accent, letterSpacing: 6, align: "center", baseline: "middle", alpha: fade });
  stage.drawText(title, W * 0.5, H * 0.495, { size: 96, weight: 800, family: FONT.display, color: dark ? PAL.white : PAL.ink, align: "center", baseline: "middle", alpha: fade, maxWidth: W - 220, shadowBlur: dark ? 24 : 0, shadowColor: "rgba(0,0,0,0.65)" });
  if (sub) stage.drawText(sub, W * 0.5, H * 0.59, { size: 29, style: "italic", family: FONT.serif, color: dark ? "rgba(255,255,255,0.82)" : PAL.paperMuted, align: "center", baseline: "middle", alpha: fade, maxWidth: W - 300 });
}

export function drawFactoryIcon(ctx, x, y, sc, col, t = 0, active = true) {
  ctx.save(); ctx.translate(x, y); ctx.scale(sc, sc);
  ctx.fillStyle = col;
  ctx.beginPath(); ctx.moveTo(-60, 0); ctx.lineTo(-60, -34); ctx.lineTo(-34, -52); ctx.lineTo(-34, -34); ctx.lineTo(-8, -52); ctx.lineTo(-8, -34); ctx.lineTo(18, -52); ctx.lineTo(18, 0); ctx.closePath(); ctx.fill();
  ctx.fillRect(26, -82, 12, 82); ctx.fillRect(44, -68, 11, 68);
  ctx.fillStyle = active ? "#FFE082" : "rgba(255,255,255,0.2)";
  for (let wx = -50; wx <= 4; wx += 18) ctx.fillRect(wx, -24, 10, 12);
  if (active) for (let i = 0; i < 4; i++) { const p = (t * 0.45 + i * 0.25) % 1; ctx.fillStyle = `rgba(215,218,224,${((1 - p) * 0.42).toFixed(3)})`; ctx.beginPath(); ctx.arc(32 + p * 34, -88 - p * 44, 6 + p * 12, 0, TAU); ctx.fill(); }
  ctx.restore();
}

export function drawHeader(stage, kicker, title, opts = {}) {
  const { dark = true, alpha = 1, x = 96, y = 78, kickerColor = PAL.goldBright, maxWidth = 1400 } = opts;
  if (alpha <= 0.02) return;
  if (kicker) stage.drawText(kicker.toUpperCase(), x, y, { size: 17, weight: 700, family: FONT.mono, color: kickerColor, letterSpacing: _hasDevanagari(kicker) ? 0 : 3, baseline: "top", alpha });
  if (title) stage.drawText(title, x, y + (kicker ? 28 : 0), { size: 54, weight: 800, family: FONT.display, color: dark ? PAL.white : PAL.ink, baseline: "top", maxWidth, alpha });
}

// =====================================================================
// Kinetic Documentary Widgets (Deterministic — Vox × Johnny Harris pack)
// =====================================================================

export function drawCounter(stage, value, x, y, progress, opts = {}) {
  const {
    from = 0,
    prefix = "",
    suffix = "",
    decimals = 0,
    locale = "en-US",
    fmt = null,
    size = 118,
    weight = 700,
    family = FONT.display,
    color = PAL.white,
    align = "center",
    baseline = "middle",
    alpha = 1,
    maxWidth = 1400,
    ease = "eo",
    label = null,
    labelColor = PAL.goldBright,
    labelSize = 20,
    delta = null,
    deltaColor = null,
    deltaBg = null,
    source = null,
    dark = true,
    bar = false,
    barColor = PAL.accentA,
    barWidth = 220,
    role = "counter",
  } = opts;
  const effDeltaColor = deltaColor || (dark ? "#34D399" : PAL.emerald);
  const effDeltaBg = deltaBg || (dark ? "rgba(12,18,22,0.90)" : "rgba(255,255,255,0.92)");
  const p = clamp(progress, 0, 1);
  if (p <= 0.005 || alpha <= 0.02) return { current: from, formatted: "" };
  const ef = _CAM_EASES[ease] || _CAM_EASES.eo;
  const ep = ef(p);
  const current = lerp(Number(from), Number(value), ep);
  const formatted = fmt
    ? fmt(current)
    : `${prefix}${current.toLocaleString(locale, {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      })}${suffix}`;

  const ctx = stage.ctx;
  const labelAlpha = alpha * smoothstep(0.0, 0.25, p);
  const tailAlpha = alpha * smoothstep(0.42, 0.90, p);

  if (label) {
    const ly = y - size * 0.62 - labelSize * 0.7;
    stage.drawText(_hasDevanagari(label) ? label : label.toUpperCase(), x, ly, {
      size: labelSize, weight: 700, family: FONT.mono, color: labelColor,
      align, baseline: "bottom", alpha: labelAlpha,
      letterSpacing: _hasDevanagari(label) ? 0 : 2.5, maxWidth, role: "label",
    });
  }

  stage.drawText(formatted, x, y, {
    size, weight, family, color, align, baseline, alpha: alpha * smoothstep(0.0, 0.16, p),
    maxWidth, shadowBlur: dark ? 22 : 0, shadowColor: "rgba(0,0,0,0.45)", role,
  });

  let cursorY = y + size * 0.56;
  if (bar) {
    const bw = barWidth * ep;
    const bx = align === "center" ? x - bw * 0.5 : (align === "right" ? x - bw : x);
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.fillStyle = barColor;
    ctx.fillRect(bx, cursorY, bw, 5);
    ctx.restore();
    cursorY += 20;
  }

  if (delta && tailAlpha > 0.04) {
    ctx.save();
    ctx.globalAlpha = tailAlpha;
    ctx.font = `700 20px ${FONT.mono}`;
    const dw = ctx.measureText(delta).width + 28;
    const dh = 34;
    const dx = align === "center" ? x - dw * 0.5 : (align === "right" ? x - dw : x);
    ctx.fillStyle = effDeltaBg;
    ctx.beginPath();
    ctx.roundRect(dx, cursorY, dw, dh, 6);
    ctx.fill();
    ctx.strokeStyle = withAlpha(effDeltaColor, 0.78);
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.restore();
    stage.drawText(delta, dx + dw * 0.5, cursorY + dh * 0.5, {
      size: 20, weight: 700, family: FONT.mono, color: effDeltaColor,
      align: "center", baseline: "middle", alpha: tailAlpha, role: "badge",
    });
    cursorY += dh + 14;
  }

  if (source && tailAlpha > 0.04) {
    stage.drawText(source, x, cursorY + 4, {
      size: 16, weight: 500, family: FONT.mono,
      color: dark ? "rgba(252,251,248,0.62)" : PAL.paperMuted,
      align, baseline: "top", alpha: tailAlpha, maxWidth, decorative: true,
    });
  }
  return { current, formatted };
}

export function drawTimelineRail(stage, x, y, w, events, progress, opts = {}) {
  const list = events || [];
  if (!list.length) return;
  const {
    dark = true,
    trackColor = dark ? "rgba(255,255,255,0.20)" : "rgba(20,24,32,0.18)",
    activeColor = PAL.goldBright,
    textColor = dark ? PAL.white : PAL.ink,
    mutedColor = dark ? "rgba(252,251,248,0.72)" : PAL.paperMuted,
    lineWidth = 6,
    nodeRadius = 11,
    alternate = true,
    titleSize = 23,
    yearSize = 30,
    subSize = 17,
    alpha = 1,
    t = 0,
    pulseActive = true,
  } = opts;
  const p = clamp(progress, 0, 1);
  if (alpha <= 0.02) return;
  const ctx = stage.ctx;
  const n = list.length;
  const slotW = w / Math.max(1, n);
  const maxLabelW = opts.maxLabelWidth || Math.max(140, slotW * 1.45 - 16);

  // Rail track + animated active sweep
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.lineCap = "round";
  ctx.strokeStyle = trackColor;
  ctx.lineWidth = lineWidth;
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(x + w, y);
  ctx.stroke();

  if (p > 0.005) {
    ctx.strokeStyle = activeColor;
    ctx.lineWidth = lineWidth;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + w * eo(p), y);
    ctx.stroke();
  }
  ctx.restore();

  const fillFrac = eo(p);
  let latestActiveIdx = -1;
  const positions = list.map((ev, i) => {
    const u = ev.pos !== undefined ? clamp(ev.pos, 0, 1) : (n === 1 ? 0.5 : i / (n - 1));
    if (u <= fillFrac + 0.001) latestActiveIdx = i;
    return u;
  });

  list.forEach((ev, i) => {
    const u = positions[i];
    const nx = x + w * u;
    const isReached = u <= fillFrac + 0.001;
    const localP = isReached ? smoothstep(u - 0.04, Math.min(1, u + 0.14), Math.max(fillFrac, u + 0.001)) : 0;
    const col = ev.color || (ev.highlight ? PAL.accentA : activeColor);
    const above = alternate ? i % 2 === 0 : true;
    const stemDir = above ? -1 : 1;
    const stemLen = 42;

    if (pulseActive && i === latestActiveIdx && localP > 0.4) {
      const pr = (t * 0.85) % 1;
      ctx.save();
      ctx.globalAlpha = alpha * (1 - pr) * 0.72;
      ctx.strokeStyle = col;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.arc(nx, y, nodeRadius + 4 + pr * 22, 0, TAU);
      ctx.stroke();
      ctx.restore();
    }

    // Stem + Node
    ctx.save();
    ctx.globalAlpha = alpha * (isReached ? 1 : 0.38);
    if (isReached) {
      ctx.strokeStyle = withAlpha(col, 0.78);
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(nx, y + stemDir * nodeRadius);
      ctx.lineTo(nx, y + stemDir * (nodeRadius + stemLen * eo(localP)));
      ctx.stroke();
    }
    ctx.fillStyle = dark ? "#12161E" : PAL.paper;
    ctx.beginPath();
    ctx.arc(nx, y, nodeRadius + 2, 0, TAU);
    ctx.fill();
    ctx.fillStyle = isReached ? col : trackColor;
    ctx.beginPath();
    ctx.arc(nx, y, isReached ? nodeRadius * (0.65 + 0.35 * eo(localP)) : nodeRadius * 0.72, 0, TAU);
    ctx.fill();
    ctx.restore();

    if (!isReached || localP <= 0.05) return;
    const ta = alpha * eo(localP);
    const baseOff = nodeRadius + stemLen + 10;
    const drift = lerp(10 * -stemDir, 0, eo(localP));
    const yy = y + stemDir * baseOff + drift;

    if (above) {
      if (ev.sub) {
        stage.drawText(ev.sub, nx, yy, {
          size: subSize, weight: 500, family: FONT.sans, color: mutedColor,
          align: "center", baseline: "bottom", alpha: ta, maxWidth: maxLabelW, role: "timeline_sub",
        });
      }
      if (ev.title) {
        stage.drawText(ev.title, nx, yy - (ev.sub ? subSize + 8 : 0), {
          size: titleSize, weight: 700, family: FONT.sans, color: textColor,
          align: "center", baseline: "bottom", alpha: ta, maxWidth: maxLabelW, role: "timeline_title",
        });
      }
      if (ev.year !== undefined && ev.year !== null) {
        stage.drawText(String(ev.year), nx, yy - (ev.sub ? subSize + 8 : 0) - (ev.title ? titleSize + 10 : 0), {
          size: yearSize, weight: 700, family: FONT.display, color: col,
          align: "center", baseline: "bottom", alpha: ta, maxWidth: maxLabelW, role: "timeline_year",
        });
      }
    } else {
      let curY = yy;
      if (ev.year !== undefined && ev.year !== null) {
        stage.drawText(String(ev.year), nx, curY, {
          size: yearSize, weight: 700, family: FONT.display, color: col,
          align: "center", baseline: "top", alpha: ta, maxWidth: maxLabelW, role: "timeline_year",
        });
        curY += yearSize + 6;
      }
      if (ev.title) {
        stage.drawText(ev.title, nx, curY, {
          size: titleSize, weight: 700, family: FONT.sans, color: textColor,
          align: "center", baseline: "top", alpha: ta, maxWidth: maxLabelW, role: "timeline_title",
        });
        curY += titleSize + 6;
      }
      if (ev.sub) {
        stage.drawText(ev.sub, nx, curY, {
          size: subSize, weight: 500, family: FONT.sans, color: mutedColor,
          align: "center", baseline: "top", alpha: ta, maxWidth: maxLabelW, role: "timeline_sub",
        });
      }
    }
  });
}

export function drawCalloutCircle(ctx, cx, cy, rx, ry, progress, opts = {}) {
  const {
    color = PAL.accentA,
    width = 6,
    seed = 17,
    wobble = 6,
    passes = 1,
    angle = -0.05,
    alpha = 1,
    glow = false,
    mode = "circle",
  } = opts;
  const p = clamp(progress, 0, 1);
  if (p <= 0.01 || alpha <= 0.02) return;
  const steps = mode === "underline" ? 36 : 72;
  const ep = eo(p);

  ctx.save();
  ctx.translate(cx, cy);
  if (angle) ctx.rotate(angle);
  ctx.globalAlpha *= alpha;
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  if (glow) {
    ctx.shadowColor = withAlpha(color, 0.55);
    ctx.shadowBlur = 14;
  }

  for (let pass = 0; pass < passes; pass++) {
    const pSeed = seed + pass * 31;
    const drawSteps = Math.max(1, Math.round(steps * ep));
    ctx.beginPath();
    if (mode === "underline") {
      for (let i = 0; i <= drawSteps; i++) {
        const u = i / steps;
        const px = lerp(-rx, rx, u);
        const py = pass * 6 + noise2D(u * 5.2, 1.4, pSeed) * wobble * 0.65 - Math.sin(u * Math.PI) * 3.0;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
    } else {
      const startAng = -Math.PI * 0.62 + pass * 0.18;
      const totalArc = TAU * 1.09;
      for (let i = 0; i <= drawSteps; i++) {
        const u = i / steps;
        const a = startAng + u * totalArc;
        const n = noise2D(Math.cos(a) * 1.7 + pass, Math.sin(a) * 1.7 + u, pSeed);
        const rMod = 1 + (n * wobble) / Math.max(24, Math.min(rx, ry));
        const px = Math.cos(a) * rx * rMod;
        const py = Math.sin(a) * ry * rMod;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
    }
    ctx.stroke();
  }
  ctx.restore();
}

export function drawCalloutArrow(ctx, x0, y0, x1, y1, progress, opts = {}) {
  const {
    color = PAL.goldBright,
    width = 5,
    bend = 0.22,
    headSize = 18,
    seed = 23,
    wobble = 3.5,
    dashed = false,
    alpha = 1,
    stage = null,
    label = null,
    labelBg = "rgba(12,14,18,0.88)",
    labelColor = PAL.white,
    labelSize = 20,
  } = opts;
  const p = clamp(progress, 0, 1);
  if (p <= 0.01 || alpha <= 0.02) return;
  const ep = eo(p);
  const dist = Math.hypot(x1 - x0, y1 - y0) || 1;
  const cpx = (x0 + x1) * 0.5 - ((y1 - y0) / dist) * dist * bend;
  const cpy = (y0 + y1) * 0.5 + ((x1 - x0) / dist) * dist * bend;
  const steps = 40;
  const drawSteps = Math.max(1, Math.round(steps * ep));

  const sample = (u) => {
    const iu = 1 - u;
    const bx = iu * iu * x0 + 2 * iu * u * cpx + u * u * x1;
    const by = iu * iu * y0 + 2 * iu * u * cpy + u * u * y1;
    const w = noise2D(u * 4.5, 2.1, seed) * wobble * Math.sin(u * Math.PI);
    const tx = 2 * iu * (cpx - x0) + 2 * u * (x1 - cpx);
    const ty = 2 * iu * (cpy - y0) + 2 * u * (y1 - cpy);
    const tlen = Math.hypot(tx, ty) || 1;
    return [bx - (ty / tlen) * w, by + (tx / tlen) * w, tx / tlen, ty / tlen];
  };

  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  if (dashed) ctx.setLineDash([12, 10]);
  ctx.beginPath();
  let hx = x0, hy = y0, dx = 1, dy = 0;
  for (let i = 0; i <= drawSteps; i++) {
    const [px, py, tx, ty] = sample(i / steps);
    if (i === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
    hx = px; hy = py; dx = tx; dy = ty;
  }
  ctx.stroke();

  // Hand-drawn arrowhead reveals cleanly as tip arrives
  const headP = smoothstep(0.68, 1.0, p);
  if (headP > 0.05) {
    ctx.setLineDash([]);
    const ang = Math.atan2(dy, dx);
    const hs = headSize * eo(headP);
    const spread = 0.52;
    ctx.beginPath();
    ctx.moveTo(hx - Math.cos(ang - spread) * hs, hy - Math.sin(ang - spread) * hs);
    ctx.lineTo(hx, hy);
    ctx.lineTo(hx - Math.cos(ang + spread) * hs, hy - Math.sin(ang + spread) * hs);
    ctx.stroke();
  }
  ctx.restore();

  if (stage && label) {
    const la = alpha * smoothstep(0.0, 0.25, p);
    const c = stage.ctx;
    c.save();
    c.globalAlpha = la;
    c.font = `700 ${labelSize}px ${FONT.sans}`;
    const tw = c.measureText(label).width + 24;
    const th = labelSize + 14;
    const lx = x0 - tw * 0.5;
    const ly = y0 - th - 12;
    if (labelBg) {
      c.fillStyle = labelBg;
      c.beginPath();
      c.roundRect(lx, ly, tw, th, 6);
      c.fill();
      c.fillStyle = color;
      c.fillRect(lx, ly, 4, th);
    }
    c.restore();
    stage.drawText(label, x0 + 2, ly + th * 0.5, {
      size: labelSize, weight: 700, family: FONT.sans, color: labelColor,
      align: "center", baseline: "middle", alpha: la, letterSpacing: 0, role: "callout",
    });
  }
}

export function drawLowerThird(stage, name, roleTitle, progress, opts = {}) {
  const {
    x = 96,
    y = 786,
    accent = PAL.accentA,
    dark = true,
    kicker = null,
    nameSize = 36,
    roleSize = 20,
    maxWidth = 760,
    alpha = 1,
    outP = 0,
  } = opts;
  const pIn = eo(clamp(progress, 0, 1));
  const pOut = eo(clamp(outP, 0, 1));
  const vis = pIn * (1 - pOut);
  if (vis <= 0.01 || alpha <= 0.02) return;

  const ctx = stage.ctx;
  const padL = 26, padR = 30;
  const textMaxW = Math.max(180, maxWidth - padL - padR);
  ctx.save();
  ctx.font = `700 ${nameSize}px ${FONT.display}`;
  const nw = Math.min(textMaxW, ctx.measureText(name || "").width);
  ctx.font = `600 ${roleSize}px ${FONT.sans}`;
  const rw = Math.min(textMaxW, ctx.measureText(roleTitle || "").width);
  let kw = 0;
  if (kicker) {
    ctx.font = `700 13px ${FONT.mono}`;
    if ("letterSpacing" in ctx) ctx.letterSpacing = _hasDevanagari(kicker) ? "0px" : "2px";
    kw = Math.min(textMaxW, ctx.measureText(kicker).width);
  }
  ctx.restore();

  const cardW = Math.min(maxWidth, Math.max(240, Math.max(nw, rw, kw) + padL + padR));
  const hasKicker = Boolean(kicker);
  const cardH = (hasKicker ? 22 : 0) + nameSize + (roleTitle ? roleSize + 10 : 0) + 28;
  const barH = cardH * smoothstep(0.0, 0.42, vis);
  const wipeW = cardW * smoothstep(0.18, 0.86, vis);
  const slideX = lerp(-24, 0, pIn) + lerp(0, -32, pOut);

  ctx.save();
  ctx.globalAlpha = alpha;
  if (wipeW > 2) {
    ctx.save();
    ctx.shadowColor = "rgba(0,0,0,0.42)";
    ctx.shadowBlur = 24;
    ctx.shadowOffsetY = 10;
    ctx.fillStyle = dark ? "rgba(14,18,26,0.90)" : "rgba(250,246,238,0.95)";
    ctx.beginPath();
    ctx.roundRect(x + slideX, y, wipeW, cardH, 6);
    ctx.fill();
    ctx.restore();

    ctx.save();
    ctx.beginPath();
    ctx.rect(x + slideX, y, wipeW, cardH);
    ctx.clip();
    const ta = alpha * smoothstep(0.32, 0.92, vis);
    let cy = y + 14;
    if (hasKicker) {
      stage.drawText(_hasDevanagari(kicker) ? kicker : kicker.toUpperCase(), x + slideX + padL, cy, {
        size: 13, weight: 700, family: FONT.mono, color: accent,
        letterSpacing: _hasDevanagari(kicker) ? 0 : 2, baseline: "top",
        maxWidth: textMaxW, alpha: ta, role: "lower_third_kicker",
      });
      cy += 22;
    }
    stage.drawText(name, x + slideX + padL, cy, {
      size: nameSize, weight: 700, family: FONT.display,
      color: dark ? PAL.white : PAL.ink, baseline: "top",
      maxWidth: textMaxW, letterSpacing: 0, alpha: ta, role: "lower_third_name",
    });
    cy += nameSize + 8;
    if (roleTitle) {
      stage.drawText(roleTitle, x + slideX + padL, cy, {
        size: roleSize, weight: 500, family: FONT.sans,
        color: dark ? "rgba(252,251,248,0.78)" : PAL.paperMuted, baseline: "top",
        maxWidth: textMaxW, letterSpacing: 0, alpha: ta, role: "lower_third_role",
      });
    }
    ctx.restore();
  }

  // Left accent anchor bar
  ctx.fillStyle = accent;
  ctx.fillRect(x + slideX, y + (cardH - barH) * 0.5, 6, barH);
  ctx.restore();
}

export function drawCutoutParallax(ctx, stage, bgImg, cutoutImg, opts = {}) {
  const W = stage.W, H = stage.H;
  const {
    t = 0,
    start = 0,
    end = 6,
    preset = "zoom_in",
    strength = 0.85,
    bgDepth = 0.28,
    textDepth = 0.58,
    fgDepth = 1.12,
    bgBlur = 6,
    bgScrim = "rgba(10,14,20,0.44)",
    bgPlate = "charcoal",
    headline = null,
    headlineColor = PAL.white,
    headlineSize = 230,
    headlineY = H * 0.36,
    headlineAlpha = 0.92,
    subHeadline = null,
    subHeadlineColor = PAL.goldBright,
    fgHeight = H * 0.88,
    fgOffsetX = 0,
    fgOffsetY = 0,
    fgShadow = true,
    fgFilter = "contrast(1.06) saturate(1.04)",
    grade = "editorial_night",
    gradeIntensity = 0.55,
    kicker = null,
    kickerColor = PAL.goldBright,
  } = opts;

  const baseCam = opts.cam || kenBurns(t, start, end, preset, { W, H, strength, breath: 0.35, clamp: true });

  // Layer 1: Far Background (softly blurred & overscaled so parallax never exposes edges)
  withCamera(ctx, baseCam, () => {
    if (bgImg) {
      const bgSrc = bgBlur > 0 ? getBlurredImage(bgImg, bgBlur) : bgImg;
      drawCover(ctx, bgSrc, 0, 0, W, H, { zoom: 1.12, panX: 0.5, panY: 0.5 });
      if (bgScrim) {
        ctx.save();
        ctx.fillStyle = bgScrim;
        ctx.fillRect(0, 0, W, H);
        ctx.restore();
      }
    } else {
      drawPlate(ctx, bgPlate, W, H);
    }
  }, { W, H, depth: bgDepth });

  // Layer 2: Oversized Midground Headline / Year BEHIND the cutout subject
  if (headline) {
    withCamera(ctx, baseCam, () => {
      if (subHeadline) {
        stage.drawText(_hasDevanagari(subHeadline) ? subHeadline : subHeadline.toUpperCase(), W * 0.5, headlineY - headlineSize * 0.58, {
          size: 28, weight: 700, family: FONT.mono, color: subHeadlineColor,
          align: "center", baseline: "bottom", alpha: headlineAlpha,
          letterSpacing: _hasDevanagari(subHeadline) ? 0 : 5, maxWidth: W - 220, role: "parallax_sub",
        });
      }
      stage.drawText(String(headline), W * 0.5, headlineY, {
        size: headlineSize, weight: 700, family: FONT.heavy, color: headlineColor,
        align: "center", baseline: "middle", alpha: headlineAlpha,
        maxWidth: W - 140, shadowBlur: 36, shadowColor: "rgba(0,0,0,0.48)",
        letterSpacing: _hasDevanagari(headline) ? 0 : 4, role: "parallax_headline",
      });
    }, { W, H, depth: textDepth });
  }

  // Layer 3: Foreground Cutout Subject PNG (pops in front of headline!)
  if (cutoutImg) {
    const iw = cutoutImg.naturalWidth || cutoutImg.width || 1;
    const ih = cutoutImg.naturalHeight || cutoutImg.height || 1;
    const dh = fgHeight;
    const dw = dh * (iw / ih);
    const dx = W * 0.5 - dw * 0.5 + fgOffsetX;
    const dy = H - dh + fgOffsetY;
    withCamera(ctx, baseCam, () => {
      ctx.save();
      if (fgFilter && fgFilter !== "none") ctx.filter = fgFilter;
      if (fgShadow) {
        ctx.shadowColor = "rgba(0,0,0,0.62)";
        ctx.shadowBlur = 44;
        ctx.shadowOffsetY = 12;
      }
      ctx.drawImage(cutoutImg, dx, dy, dw, dh);
      ctx.restore();
    }, { W, H, depth: fgDepth });
  }

  if (grade) {
    applyColorGrade(ctx, grade, t, { W, H, intensity: gradeIntensity });
  }
  if (kicker) {
    drawArchivalTag(stage, kicker, 96, 78, 1, kickerColor);
  }
}

// Deterministic frame-sequence video drawer for short 2-4s Polaroid / split-screen clips
// (pre-extracted via `fetch_licensed_video.py --extract-frames` or live streamed by render_native/render_parallel).
export function drawVideoCover(ctx, frames, t, shotStart, x, y, w, h, opts = {}) {
  let img = null;
  let meta = null;
  if (typeof frames === "string") {
    img = globalThis.__STUDIO_VIDEO_FRAMES__?.[frames] || null;
    meta = globalThis.__STUDIO_VIDEO_META__?.[frames] || null;
  } else if (Array.isArray(frames)) {
    if (frames.length === 0) return null;
    const fps = opts.fps ?? 24;
    const rawIdx = Math.max(0, Math.floor((t - shotStart) * fps));
    const idx = opts.loop ? (rawIdx % frames.length) : clamp(rawIdx, 0, frames.length - 1);
    img = frames[idx];
  } else {
    img = frames;
  }
  if (!img || !(img.width > 0 && img.height > 0)) return null;
  const vintage = opts.vintageFrame !== undefined
    ? Boolean(opts.vintageFrame)
    : ((opts.framing || meta?.framing) === "vintage_frame");
  if (vintage) {
    ctx.save();
    const pad = opts.pad ?? 14;
    ctx.shadowColor = "rgba(0,0,0,0.48)";
    ctx.shadowBlur = 24;
    ctx.shadowOffsetY = 12;
    ctx.fillStyle = opts.matteColor || "#EDE5CE";
    ctx.fillRect(x - pad, y - pad, w + pad * 2, h + pad * 2);
    ctx.restore();
  }
  drawCover(ctx, img, x, y, w, h, {
    zoom: opts.zoom ?? 1,
    panX: opts.panX ?? 0.5,
    panY: opts.panY ?? 0.5,
    subjectBox: opts.subjectBox,
    headBias: opts.headBias,
    radius: opts.radius ?? 0,
    filter: opts.filter || "none",
  });
  return img;
}

// =====================================================================
// PHASE 5 CINEMA POLISH: Motion Blur, Whip-Pan, Zoom-Through,
// Continuous Multi-Stop Map Flight & Declassified Document Desk Card
// =====================================================================

// Shared scratch canvases for true uniform-exposure additive shutter accumulation (zero 68% ghosting!).
let _mbAccumCvs = null;
let _mbTapCvs = null;
let _mbDepth = 0;
function _ensureShutterBuffers(w, h) {
  if (!_mbAccumCvs || _mbAccumCvs.width !== w || _mbAccumCvs.height !== h) {
    _mbAccumCvs = document.createElement("canvas");
    _mbAccumCvs.width = w; _mbAccumCvs.height = h;
    _mbTapCvs = document.createElement("canvas");
    _mbTapCvs.width = w; _mbTapCvs.height = h;
  }
  return [_mbAccumCvs, _mbTapCvs];
}

// Deterministic N-tap shutter blur ONLY inside [start, end] active slam/entry window.
// Uses additive premultiplied accumulation (`globalAlpha = 1/taps`, `"lighter"`) so opaque
// moving objects stay 100% solid with zero background bleed-through or asymmetric bias!
// Works identically for BOTH 1-arg `drawFn(t)` (closing over `st`/`ctx`) and 2-arg `drawFn(t, c)`.
// Settled frames draw ONCE at full sharpness and zero extra CPU cost.
export function withMotionBlur(ctx, t, start, end, drawFn, opts = {}) {
  if (t < start || t > end || _mbDepth > 0 || typeof document === "undefined") {
    drawFn(t, ctx);
    return;
  }
  const taps = Math.max(3, opts.taps ?? 5);
  const shutter = opts.shutter ?? 0.022;
  const cw = ctx.canvas?.width || 1920;
  const ch = ctx.canvas?.height || 1080;
  const [accCvs, bgCvs] = _ensureShutterBuffers(cw, ch);
  const accCtx = accCvs.getContext("2d");
  const bgCtx = bgCvs.getContext("2d");
  const origTransform = ctx.getTransform();
  const baseAlpha = ctx.globalAlpha;

  // Snapshot existing background frame so only the moving drawFn payload gets shutter-accumulated
  bgCtx.save();
  bgCtx.setTransform(1, 0, 0, 1, 0, 0);
  bgCtx.globalAlpha = 1;
  bgCtx.globalCompositeOperation = "source-over";
  bgCtx.clearRect(0, 0, cw, ch);
  bgCtx.drawImage(ctx.canvas, 0, 0);
  bgCtx.restore();

  accCtx.save();
  accCtx.setTransform(1, 0, 0, 1, 0, 0);
  accCtx.clearRect(0, 0, cw, ch);
  accCtx.globalCompositeOperation = "lighter";
  accCtx.globalAlpha = 1 / taps;

  _mbDepth++;
  try {
    for (let i = 0; i < taps; i++) {
      const off = ((i / (taps - 1)) - 0.5) * shutter;
      const sampleT = clamp(t + off, start, end);
      ctx.save();
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
      ctx.filter = "none";
      ctx.shadowBlur = 0;
      ctx.shadowOffsetX = 0;
      ctx.shadowOffsetY = 0;
      ctx.clearRect(0, 0, cw, ch);
      ctx.setTransform(origTransform);
      drawFn(sampleT, ctx);
      ctx.restore();
      accCtx.drawImage(ctx.canvas, 0, 0);
    }
  } finally {
    _mbDepth--;
    accCtx.restore();
    // Always restore original background first, then composite the solid averaged motion pass ON TOP
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
    ctx.filter = "none";
    ctx.clearRect(0, 0, cw, ch);
    ctx.drawImage(bgCvs, 0, 0);
    ctx.globalAlpha = baseAlpha;
    ctx.drawImage(accCvs, 0, 0);
    ctx.restore();
  }
}

// Directional whip-pan transition between drawA(ctx) and drawB(ctx) with true solid shutter accumulation.
export function drawWhipTransition(ctx, drawA, drawB, p, opts = {}) {
  const W = opts.W ?? 1920, H = opts.H ?? 1080;
  const dir = opts.dir || "left";
  const u = eio(clamp(p, 0, 1));
  const vx = dir === "left" ? -1 : (dir === "right" ? 1 : 0);
  const vy = dir === "up" ? -1 : (dir === "down" ? 1 : 0);
  const speed = Math.sin(u * Math.PI);
  const taps = speed > 0.12 ? Math.max(2, opts.taps ?? 4) : 1;
  const smear = (opts.smear ?? 96) * speed;

  if (taps === 1 || typeof document === "undefined" || _mbDepth > 0) {
    const dx = vx * u * W;
    const dy = vy * u * H;
    ctx.save(); ctx.translate(dx, dy); drawA(ctx); ctx.restore();
    ctx.save(); ctx.translate(dx - vx * W, dy - vy * H); drawB(ctx); ctx.restore();
    return;
  }

  const cw = ctx.canvas?.width || W;
  const ch = ctx.canvas?.height || H;
  const [accCvs, tapCvs] = _ensureShutterBuffers(cw, ch);
  const accCtx = accCvs.getContext("2d");
  const tapCtx = tapCvs.getContext("2d");
  const origTransform = ctx.getTransform();
  const baseAlpha = ctx.globalAlpha;

  accCtx.save();
  accCtx.setTransform(1, 0, 0, 1, 0, 0);
  accCtx.clearRect(0, 0, cw, ch);
  accCtx.globalCompositeOperation = "lighter";
  accCtx.globalAlpha = 1 / taps;

  _mbDepth++;
  try {
    for (let i = 0; i < taps; i++) {
      const k = ((i / (taps - 1)) - 0.5);
      const dx = vx * (u * W + k * smear);
      const dy = vy * (u * H + k * smear);
      tapCtx.save();
      tapCtx.setTransform(1, 0, 0, 1, 0, 0);
      tapCtx.clearRect(0, 0, cw, ch);
      tapCtx.globalAlpha = 1;
      tapCtx.globalCompositeOperation = "source-over";
      tapCtx.setTransform(origTransform);
      tapCtx.save(); tapCtx.translate(dx, dy); drawA(tapCtx); tapCtx.restore();
      tapCtx.save(); tapCtx.translate(dx - vx * W, dy - vy * H); drawB(tapCtx); tapCtx.restore();
      tapCtx.restore();
      accCtx.drawImage(tapCvs, 0, 0);
    }
  } finally {
    _mbDepth--;
    accCtx.restore();
  }

  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = baseAlpha;
  ctx.globalCompositeOperation = "source-over";
  ctx.drawImage(accCvs, 0, 0);
  ctx.restore();
}

// Camera dive match-cut: zooms into [focusX, focusY] on A while B resolves from behind.
export function drawZoomThrough(ctx, drawA, drawB, p, opts = {}) {
  const W = opts.W ?? 1920, H = opts.H ?? 1080;
  const fx = opts.focusX ?? W * 0.5;
  const fy = opts.focusY ?? H * 0.5;
  const u = eio(clamp(p, 0, 1));
  const scaleA = lerp(1.0, opts.maxScale ?? 2.6, Easing.easeInCubic(u));
  const scaleB = lerp(opts.startScale ?? 0.65, 1.0, Easing.easeOutCubic(u));
  ctx.save();
  ctx.translate(fx, fy);
  ctx.scale(scaleB, scaleB);
  ctx.translate(-fx, -fy);
  ctx.globalAlpha *= smoothstep(0.18, 0.92, u);
  drawB(ctx);
  ctx.restore();

  if (u < 0.96) {
    ctx.save();
    ctx.translate(fx, fy);
    ctx.scale(scaleA, scaleA);
    ctx.translate(-fx, -fy);
    ctx.globalAlpha *= 1 - smoothstep(0.28, 0.94, u);
    drawA(ctx);
    ctx.restore();
  }
}

// Single smooth multi-country map camera flight (zero choppy map cuts!).
// stops: [{ t, lon, lat, scale, label?, iso?, color?, arcFrom?: [lon,lat], pinColor? }]
export function drawContinuousMapShot(ctx, stage, geoData, stops, t, opts = {}) {
  const list = (stops || []).slice().sort((a, b) => a.t - b.t);
  if (!list.length) return null;
  const W = stage.W ?? 1920, H = stage.H ?? 1080;
  let lon = list[0].lon, lat = list[0].lat, sc = list[0].scale ?? 22;
  for (let i = 0; i < list.length - 1; i++) {
    const a = list[i], b = list[i + 1];
    if (t >= a.t && t <= b.t) {
      const u = eio(prog(t, a.t, b.t));
      // Shortest-path anti-meridian wrap (e.g. Japan 139° -> US -77° crosses Pacific, not Europe!)
      let dLon = b.lon - a.lon;
      if (dLon > 180) dLon -= 360;
      if (dLon < -180) dLon += 360;
      lon = a.lon + dLon * u;
      lat = lerp(a.lat, b.lat, u);
      // Logarithmic zoom interpolation gives smooth Google-Earth camera acceleration
      const sa = Math.max(0.5, a.scale ?? 22);
      const sb = Math.max(0.5, b.scale ?? 22);
      sc = Math.exp(lerp(Math.log(sa), Math.log(sb), u));
      break;
    }
    if (t > b.t) {
      lon = b.lon; lat = b.lat; sc = b.scale ?? 22;
    }
  }
  const proj = makeGeoProj(lon, lat, sc, W * 0.5, H * 0.5);
  const hl = Object.assign({}, opts.highlight || {});
  for (const s of list) {
    if (s.iso && t >= s.t - 0.6) {
      const a = smoothstep(s.t - 0.6, s.t + 0.3, t);
      hl[s.iso] = { fill: s.color || PAL.accentA, alpha: a * (s.isoAlpha ?? 0.86) };
    }
  }
  const theme = opts.theme || "parchment"; // "parchment" (atlas default) | "editorial_dark" | "slate" (legacy)
  const isParchment = theme === "parchment";
  const isDarkAtlas = theme === "editorial_dark";
  if (isParchment) {
    const oc = ctx.createRadialGradient(W * 0.52, H * 0.48, 120, W * 0.5, H * 0.5, W * 0.72);
    oc.addColorStop(0, "#D3DFE5");
    oc.addColorStop(1, "#BAC9D1");
    ctx.fillStyle = oc;
    ctx.fillRect(0, 0, W, H);
  } else if (isDarkAtlas) {
    const dg = ctx.createRadialGradient(W * 0.5, H * 0.45, 80, W * 0.5, H * 0.5, W * 0.74);
    dg.addColorStop(0, "#1A1F26");
    dg.addColorStop(1, "#0E1115");
    ctx.fillStyle = dg;
    ctx.fillRect(0, 0, W, H);
  } else {
    drawPlate(ctx, opts.plate || "slate", W, H);
  }
  drawWorldMap(ctx, geoData, proj, {
    landFill: opts.landFill || (isParchment ? "#E8DEC8" : (isDarkAtlas ? "#262B33" : "#203647")),
    landStroke: opts.landStroke || (isParchment ? "rgba(84,74,58,0.42)" : (isDarkAtlas ? "rgba(255,255,255,0.14)" : undefined)),
    landAlpha: opts.landAlpha ?? (isParchment ? 1.0 : 0.86),
    paperMode: opts.paperMode !== undefined ? Boolean(opts.paperMode) : isParchment,
    wrapLon: opts.wrapLon !== false,
    highlight: hl,
    graticule: opts.graticule ?? true,
  });
  if (isParchment) {
    const mv = ctx.createRadialGradient(W * 0.5, H * 0.5, W * 0.28, W * 0.5, H * 0.5, W * 0.72);
    mv.addColorStop(0, "rgba(0,0,0,0)");
    mv.addColorStop(1, "rgba(44,38,28,0.20)");
    ctx.fillStyle = mv;
    ctx.fillRect(0, 0, W, H);
  }
  const wrapCoord = (val) => {
    let v = val;
    while (v - lon > 180) v -= 360;
    while (v - lon < -180) v += 360;
    return v;
  };
  for (const s of list) {
    const sLon = opts.wrapLon !== false ? wrapCoord(s.lon) : s.lon;
    if (s.arcFrom && t >= s.t - 0.9) {
      const ap = eo(prog(t, s.t - 0.9, s.t + 0.2));
      const aLon = opts.wrapLon !== false ? wrapCoord(s.arcFrom[0]) : s.arcFrom[0];
      const arcCol = s.arcColor || (isParchment ? "#141820" : (s.pinColor || PAL.goldBright));
      drawGeoArc(ctx, proj, [aLon, s.arcFrom[1]], [sLon, s.lat], ap, { color: arcCol, width: isParchment ? 2.8 : 4.2 });
    }
    if (s.label && t >= s.t - 0.25) {
      const alpha = smoothstep(s.t - 0.25, s.t + 0.2, t);
      const pinBg = opts.pinBg !== undefined ? opts.pinBg : null; // ZERO floating black boxes by default!
      const textCol = s.textColor || (isParchment ? "#141820" : PAL.white);
      const [px, py] = proj(sLon, s.lat);
      const ldx = s.leaderDx ?? 0;
      const ldy = s.leaderDy ?? 0;
      if (ldx || ldy) {
        ctx.save();
        ctx.globalAlpha = alpha;
        ctx.strokeStyle = isParchment ? "rgba(20,24,32,0.68)" : "rgba(245,242,235,0.65)";
        ctx.lineWidth = 1.3;
        ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(px + ldx, py + ldy); ctx.stroke();
        ctx.restore();
      }
      drawCityPin(stage, proj, sLon, s.lat, s.label, {
        color: s.pinColor || (isParchment ? PAL.accentA : PAL.goldBright),
        textColor: textCol,
        t, alpha, pulse: true,
        bg: pinBg,
        align: s.align || (ldx < 0 ? "right" : "left"),
        dx: ldx ? ldx + (ldx < 0 ? -10 : 10) : 14,
        dy: ldy || -6,
        size: s.size || 20,
      });
    }
  }
  return proj;
}

// Investigative documentary desk card for declassified PDFs / memos / newspaper proof scans.
export function drawDeclassifiedDoc(ctx, stage, img, t, start, end, cropRect, highlights, opts = {}) {
  if (!img || !(img.width > 0 && img.height > 0)) return;
  const W = stage.W ?? 1920, H = stage.H ?? 1080;
  const {
    stamp = "OFFICIAL RECORD",
    sourceLabel = "PUBLIC ARCHIVE",
    tilt = -0.022,
    paper = "#EFE5CE",
    bgBlur = 10,
    redactionBars = [],
  } = opts;
  const bgSrc = bgBlur > 0 ? getBlurredImage(img, bgBlur) : img;
  drawCover(ctx, bgSrc, 0, 0, W, H, { zoom: 1.05, filter: gradeFilter("archival_history", "brightness(0.24) grayscale(0.65)") });
  const p = prog(t, start, end);
  const entry = eo(prog(t, start, start + 0.35));
  const [rawSx, rawSy, rawSw, rawSh] = cropRect || [0, 0, img.width, img.height];
  const sx = clamp(rawSx, 0, img.width - 1);
  const sy = clamp(rawSy, 0, img.height - 1);
  const sw = clamp(rawSw, 1, img.width - sx);
  const sh = clamp(rawSh, 1, img.height - sy);
  const ratio = Math.max(0.45, sw / Math.max(1, sh));
  const maxW = 1280, maxH = 740;
  const cw = ratio >= maxW / maxH ? maxW : Math.round(maxH * ratio);
  const ch = ratio >= maxW / maxH ? Math.round(maxW / ratio) : maxH;
  const cx = W * 0.5, cy = H * 0.465;

  ctx.save();
  ctx.translate(cx, cy + lerp(48, 0, entry));
  ctx.rotate(tilt + lerp(-0.025, 0, entry));
  ctx.scale(lerp(0.95, 1.03, eo(p)), lerp(0.95, 1.03, eo(p)));

  // Soft 3D desk shadow + aged manila backing folder
  ctx.shadowColor = "rgba(0,0,0,0.68)";
  ctx.shadowBlur = 54;
  ctx.shadowOffsetY = 26;
  ctx.fillStyle = "#C6B28B";
  ctx.fillRect(-cw * 0.5 - 30, -ch * 0.5 - 32, cw + 60, ch + 64);
  ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;

  // Inner aged document sheet
  ctx.fillStyle = paper;
  ctx.fillRect(-cw * 0.5 - 12, -ch * 0.5 - 12, cw + 24, ch + 24);
  ctx.save();
  ctx.beginPath();
  ctx.rect(-cw * 0.5, -ch * 0.5, cw, ch);
  ctx.clip();
  ctx.drawImage(img, sx, sy, sw, sh, -cw * 0.5, -ch * 0.5, cw, ch);

  // Soft-yellow multiply highlighter sweeps mapped into cropRect coords
  const scX = cw / Math.max(1, sw), scY = ch / Math.max(1, sh);
  for (const hl of highlights || []) {
    const hp = eo(prog(t, hl.t0 ?? start, hl.t1 ?? (start + 0.8)));
    if (hp <= 0.01) continue;
    globalThis.__studioTrace?.("proof", img);
    const hx = -cw * 0.5 + (hl.x - sx) * scX;
    const hy = -ch * 0.5 + (hl.y - sy) * scY;
    const hw = hl.w * scX * hp;
    const hh = hl.h * scY;
    ctx.save();
    ctx.globalCompositeOperation = "multiply";
    ctx.fillStyle = hl.color || "rgba(255, 226, 82, 0.62)";
    ctx.beginPath();
    ctx.roundRect(hx, hy, Math.max(1, hw), Math.max(2, hh), 3);
    ctx.fill();
    ctx.restore();
  }

  // Optional animated black redaction bars peeling away
  for (const rb of redactionBars) {
    const rev = eo(prog(t, rb.revealT0 ?? (end + 1), rb.revealT1 ?? (end + 2)));
    if (rev >= 0.99) continue;
    const rx = -cw * 0.5 + (rb.x - sx) * scX;
    const ry = -ch * 0.5 + (rb.y - sy) * scY;
    const rw = rb.w * scX * (1 - rev);
    const rh = rb.h * scY;
    ctx.fillStyle = "#111318";
    ctx.fillRect(rx + rb.w * scX * rev, ry, Math.max(0, rw), Math.max(2, rh));
  }
  ctx.restore();

  // Masking tape strips at top corners
  ctx.fillStyle = "rgba(244,230,185,0.78)";
  ctx.save(); ctx.translate(-cw * 0.34, -ch * 0.5 - 12); ctx.rotate(-0.08); ctx.fillRect(-52, -12, 104, 24); ctx.restore();
  ctx.save(); ctx.translate(cw * 0.34, -ch * 0.5 - 12); ctx.rotate(0.06); ctx.fillRect(-52, -12, 104, 24); ctx.restore();
  ctx.restore();

  if (sourceLabel) drawArchivalTag(stage, sourceLabel, 96, 72, entry, PAL.goldBright);
  if (stamp) {
    const sp = prog(t, start + 0.32, start + 0.58);
    if (sp > 0) drawRubberStamp(stage, stamp, W - 290, 150, sp, { color: PAL.accentA, angle: -0.11, size: 34, backing: true });
  }
}

// =====================================================================
// ZERO-BOX EDITORIAL CINEMA KIT (Dhruv Rathee × Nitish Rajput × Vox ×
// Johnny Harris × The Economist standard — ZERO browser bars / box spam!)
// =====================================================================

// Warm textured archival ivory paper backdrop (cached once per worker — zero blue grid!).
const _ivoryCache = new Map();
export function drawIvoryBackdrop(ctx, opts = {}) {
  const W = opts.W ?? 1920, H = opts.H ?? 1080;
  const warmTint = opts.warmTint || "#F5F0E3";
  const edgeTint = opts.edgeTint || "#E7DEC8";
  const key = `${W}x${H}_${warmTint}_${edgeTint}`;
  if (!_ivoryCache.has(key)) {
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const g = c.getContext("2d");
    const gr = g.createRadialGradient(W * 0.45, H * 0.40, 120, W * 0.5, H * 0.5, W * 0.72);
    gr.addColorStop(0, warmTint);
    gr.addColorStop(1, edgeTint);
    g.fillStyle = gr;
    g.fillRect(0, 0, W, H);
    const rng = createRng(40921);
    for (let i = 0; i < 3800; i++) {
      const a = 0.012 + rng() * 0.024;
      g.fillStyle = rng() > 0.35
        ? `rgba(48,38,24,${a.toFixed(3)})`
        : `rgba(255,252,245,${(a * 1.4).toFixed(3)})`;
      const s = 1 + rng() * 1.8;
      g.fillRect(rng() * W, rng() * H, s, rng() > 0.85 ? s * 0.5 : s);
    }
    _ivoryCache.set(key, c);
  }
  ctx.drawImage(_ivoryCache.get(key), 0, 0);
  if ((opts.grain ?? 0.03) > 0.005) {
    drawFilmGrain(ctx, opts.t ?? 0, opts.grain ?? 0.03, W, H);
  }
}

// Minimalist uppercase corner citation (ZERO black box, ZERO colored side stripe).
// Never pass vendor/license tokens like PIXABAY or CC0 — keep credits in CREDITS.txt!
export function drawCornerCitation(stage, text, opts = {}) {
  const {
    x = 96,
    y = 900,
    alpha = 1,
    dark = false,
    align = "left",
    size = 13,
    maxWidth = 1100,
    color = null,
    scrim = false,
  } = opts;
  if (!text || alpha <= 0.02) return;
  const ctx = stage.ctx;
  const col = color || (dark ? "rgba(245,242,235,0.62)" : "#6E6557");
  if (scrim) {
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.font = `600 ${size}px ${FONT.mono}`;
    if ("letterSpacing" in ctx) ctx.letterSpacing = _hasDevanagari(text) ? "0px" : "2px";
    const tw = Math.min(maxWidth, ctx.measureText(String(text).toUpperCase()).width);
    const padX = 56, padY = 26;
    const cx = align === "right" ? x - tw * 0.5 : (align === "center" ? x : x + tw * 0.5);
    const rx = Math.max(120, tw * 0.5 + padX);
    const ry = Math.max(36, size * 0.6 + padY);
    // Elliptical gradient reaching 0 alpha STRICTLY inside draw bounds (zero hard box clip!)
    ctx.translate(cx, y);
    ctx.scale(1, ry / rx);
    const g = ctx.createRadialGradient(0, 0, rx * 0.25, 0, 0, rx);
    g.addColorStop(0, dark ? "rgba(10,12,16,0.56)" : "rgba(245,240,227,0.82)");
    g.addColorStop(0.65, dark ? "rgba(10,12,16,0.28)" : "rgba(245,240,227,0.42)");
    g.addColorStop(1, dark ? "rgba(10,12,16,0)" : "rgba(245,240,227,0)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, rx, 0, TAU);
    ctx.fill();
    ctx.restore();
  }
  stage.drawText(String(text).toUpperCase(), x, y, {
    size, weight: 600, family: FONT.mono, color: col, align,
    baseline: "middle", alpha, maxWidth,
    letterSpacing: _hasDevanagari(text) ? 0 : 2,
    shadowBlur: dark ? 10 : 0, shadowColor: "rgba(0,0,0,0.65)",
    decorative: true,
  });
}

// Minimalist Zero-Box Lower Third (hairline vertical accent + crisp bare text — NO dark card box!).
export function drawMinimalLowerThird(stage, name, roleTitle, progress, opts = {}) {
  const {
    x = 96,
    y = 790,
    accent = PAL.accentA,
    dark = true,
    kicker = null,
    nameSize = 40,
    roleSize = 21,
    maxWidth = 760,
    alpha = 1,
    outP = 0,
    scrim = true,
  } = opts;
  const pIn = eo(clamp(progress, 0, 1));
  const pOut = eo(clamp(outP, 0, 1));
  const vis = pIn * (1 - pOut);
  if (vis <= 0.01 || alpha <= 0.02 || !name) return;

  const ctx = stage.ctx;
  const totalH = (kicker ? 22 : 0) + nameSize + (roleTitle ? roleSize + 10 : 0);
  const slideX = lerp(-18, 0, pIn) + lerp(0, -18, pOut);
  const ta = alpha * vis;

  if (scrim && dark) {
    ctx.save();
    ctx.globalAlpha = vis * alpha;
    const g = ctx.createRadialGradient(x + 220, y + totalH * 0.5, 20, x + 220, y + totalH * 0.5, 420);
    g.addColorStop(0, "rgba(8,10,14,0.58)");
    g.addColorStop(1, "rgba(8,10,14,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, Math.max(0, y - 60), 900, Math.min(260, stage.H - y + 60));
    ctx.restore();
  }

  // Razor-thin 2.5px vertical accent rule
  ctx.save();
  ctx.globalAlpha = ta;
  ctx.fillStyle = accent;
  ctx.fillRect(x + slideX, y + 2, 3, Math.max(2, (totalH - 2) * pIn));
  ctx.restore();

  let cy = y;
  if (kicker) {
    stage.drawText(_hasDevanagari(kicker) ? kicker : String(kicker).toUpperCase(), x + slideX + 18, cy, {
      size: 13, weight: 700, family: FONT.mono, color: accent,
      letterSpacing: _hasDevanagari(kicker) ? 0 : 2.2, baseline: "top",
      maxWidth, alpha: ta, role: "lower_third_kicker",
      shadowBlur: dark ? 10 : 0, shadowColor: "rgba(0,0,0,0.65)",
    });
    cy += 22;
  }
  stage.drawText(String(name), x + slideX + 18, cy, {
    size: nameSize, weight: 700, family: FONT.display,
    color: dark ? "#F5F2EB" : "#141820", baseline: "top",
    maxWidth, letterSpacing: 0, alpha: ta, role: "lower_third_name",
    shadowBlur: dark ? 16 : 0, shadowColor: "rgba(0,0,0,0.72)",
  });
  cy += nameSize + 6;
  if (roleTitle) {
    stage.drawText(String(roleTitle), x + slideX + 18, cy, {
      size: roleSize, weight: 500, family: FONT.sans,
      color: dark ? "rgba(245,242,235,0.84)" : "#4D4538", baseline: "top",
      maxWidth, letterSpacing: 0, alpha: ta, role: "lower_third_role",
      shadowBlur: dark ? 12 : 0, shadowColor: "rgba(0,0,0,0.68)",
    });
  }
}

// Dhruv Rathee / Nitish Rajput Hero Title — FULL-BLEED MEDIA FIRST, Zero Box-UI!
// Pass `opts.videoId` or `opts.bgImg` (90% of real scenes!). Plain matte `#121417` is strictly
// reserved for rare silence/chapter-break cards (`opts.silenceCard: true` or no media passed).
export function drawBareTitle(ctx, stage, kicker, headline, progress, opts = {}) {
  const W = stage.W ?? 1920, H = stage.H ?? 1080;
  const {
    dark = true,
    accent = PAL.accentA,
    sub = "",
    t = 0,
    start = 0,
    bgImg = null,
    videoId = null,
    subjectBox = null,
    headlineSize = 132,
    kickerColor = null,
    align = "center",
    y = H * 0.46,
    citation = "",
    zoomStart = 1.03,
    zoomEnd = 1.11,
    silenceCard = false,
  } = opts;
  const p = clamp(progress, 0, 1);
  const enter = eo(clamp(p / 0.35, 0, 1));
  const z = lerp(zoomStart, zoomEnd, p);

  let drewMedia = false;
  if (videoId && !silenceCard) {
    const filter = dark
      ? "brightness(0.46) contrast(1.16) saturate(0.76)"
      : "brightness(1.06) saturate(0.28) opacity(0.20)";
    if (!dark) drawIvoryBackdrop(ctx, { W, H, t, grain: 0.025 });
    drewMedia = Boolean(drawVideoCover(ctx, videoId, t, start, 0, 0, W, H, { zoom: z, filter, subjectBox }));
  } else if (bgImg && !silenceCard) {
    const filter = dark
      ? "grayscale(0.45) brightness(0.44) contrast(1.16)"
      : "grayscale(0.85) brightness(1.08) contrast(0.92) opacity(0.18)";
    if (!dark) drawIvoryBackdrop(ctx, { W, H, t, grain: 0.025 });
    drawCover(ctx, bgImg, 0, 0, W, H, { zoom: z, filter, subjectBox });
    drewMedia = true;
  }
  if (!drewMedia) {
    if (dark) {
      const bg = ctx.createRadialGradient(W * 0.50, H * 0.44, 60, W * 0.50, H * 0.50, W * 0.68);
      bg.addColorStop(0, "#1C1E22");
      bg.addColorStop(0.55, "#121417");
      bg.addColorStop(1, "#0B0C0E");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, W, H);
      const leak = ctx.createRadialGradient(W * 0.22, H * 0.16, 10, W * 0.22, H * 0.16, W * 0.52);
      leak.addColorStop(0, withAlpha(PAL.accentB, 0.09));
      leak.addColorStop(0.6, withAlpha(accent, 0.03));
      leak.addColorStop(1, "rgba(0,0,0,0)");
      ctx.save(); ctx.globalCompositeOperation = "screen"; ctx.fillStyle = leak; ctx.fillRect(0, 0, W, H); ctx.restore();
    } else if (!videoId && !bgImg) {
      drawIvoryBackdrop(ctx, { W, H, t, grain: 0.032 });
    } else if (silenceCard) {
      drawIvoryBackdrop(ctx, { W, H, t, grain: 0.032 });
    }
  }

  // Atmospheric vignette + subtle center scrim for guaranteed phone legibility
  if (dark) {
    const vg = ctx.createRadialGradient(W * 0.5, H * 0.48, W * 0.14, W * 0.5, H * 0.5, W * 0.76);
    vg.addColorStop(0, "rgba(0,0,0,0.34)");
    vg.addColorStop(0.65, "rgba(0,0,0,0.48)");
    vg.addColorStop(1, "rgba(0,0,0,0.72)");
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, W, H);
    drawFilmGrain(ctx, t, 0.05, W, H);
  }

  const tx = align === "left" ? 116 : (align === "right" ? W - 116 : W * 0.5);
  const driftY = lerp(18, 0, enter);
  const fade = enter;

  if (kicker) {
    stage.drawText(_hasDevanagari(kicker) ? kicker : String(kicker).toUpperCase(), tx, y - headlineSize * 0.86 + driftY, {
      size: 18, weight: 700, family: FONT.mono,
      color: kickerColor || (dark ? PAL.accentAGlow : accent),
      align, baseline: "middle", alpha: fade,
      letterSpacing: _hasDevanagari(kicker) ? 0 : 5.5,
      maxWidth: W - 260,
      shadowBlur: dark ? 14 : 0, shadowColor: "rgba(0,0,0,0.65)",
      role: "kicker",
    });
  }
  if (headline) {
    stage.drawText(String(headline), tx, y + driftY, {
      size: headlineSize, weight: 700, family: FONT.display,
      color: dark ? "#F5F2EB" : "#141820",
      align, baseline: "middle", alpha: fade,
      letterSpacing: _hasDevanagari(headline) ? 0 : 2.5,
      maxWidth: W - 220,
      shadowBlur: dark ? 42 : 0, shadowColor: "rgba(0,0,0,0.58)",
      role: "title",
    });
  }

  // Razor-thin hairline accent rule
  const ruleW = 128 * enter;
  const rx = align === "left" ? tx : (align === "right" ? tx - ruleW : tx - ruleW * 0.5);
  ctx.save();
  ctx.globalAlpha = fade;
  ctx.fillStyle = accent;
  ctx.fillRect(rx, y + headlineSize * 0.62 + driftY, ruleW, 2.5);
  ctx.restore();

  if (sub) {
    stage.drawText(String(sub), tx, y + headlineSize * 0.62 + 52 + driftY, {
      size: 32, weight: 400, style: _hasDevanagari(sub) ? "normal" : "italic",
      family: _hasDevanagari(sub) ? FONT.sans : FONT.serif,
      color: dark ? "rgba(245,242,235,0.82)" : "#4A4336",
      align, baseline: "middle", alpha: fade * smoothstep(0.18, 0.72, p),
      maxWidth: W - 300,
      shadowBlur: dark ? 18 : 0, shadowColor: "rgba(0,0,0,0.62)",
      role: "subtitle_line",
    });
  }
  if (citation) drawCornerCitation(stage, citation, { x: 96, y: 896, dark, alpha: fade, scrim: dark });
}

// Flat 2D print-style bar chart (The Economist / Financial Times — replaces 3D drawIsoBar clip-art!).
// bars: [{ label, value, display?, color? }]
export function drawFlatBarChart(stage, rect, bars, progress, opts = {}) {
  globalThis.__studioTrace?.("chart");
  const list = bars || [];
  if (!list.length) return;
  const {
    orientation = "horizontal", // "horizontal" | "vertical"
    dark = false,
    maxValue = null,
    unitPrefix = "",
    unitSuffix = "",
    title = "",
    ratioBadge = "",
    ratioSub = "",
    valueColor = null,
  } = opts;
  const ctx = stage.ctx;
  const p = eo(clamp(progress, 0, 1));
  const ink = dark ? "#F5F2EB" : "#141820";
  const muted = dark ? "rgba(245,242,235,0.65)" : "#574F43";
  const rule = dark ? "rgba(255,255,255,0.22)" : "rgba(20,24,32,0.32)";
  const hiVal = maxValue ?? Math.max(...list.map((b) => Math.abs(Number(b.value) || 0)), 1);

  let topY = rect.y;
  if (title) {
    stage.drawText(String(title).toUpperCase(), rect.x, topY, {
      size: 13, weight: 700, family: FONT.mono, color: muted,
      baseline: "top", letterSpacing: _hasDevanagari(title) ? 0 : 2,
    });
    topY += 28;
  }
  if (ratioBadge) {
    stage.drawText(String(ratioBadge), rect.x, topY, {
      size: 68, weight: 700, family: FONT.display, color: ink, baseline: "top",
    });
    topY += 74;
    if (ratioSub) {
      stage.drawText(String(ratioSub), rect.x, topY, {
        size: 15, style: _hasDevanagari(ratioSub) ? "normal" : "italic",
        family: _hasDevanagari(ratioSub) ? FONT.sans : FONT.serif, color: muted, baseline: "top",
      });
      topY += 32;
    }
    topY += 12;
  }

  const areaH = Math.max(80, rect.y + rect.h - topY);
  if (orientation === "vertical") {
    const gap = Math.max(20, Math.min(54, rect.w * 0.08));
    const bw = Math.max(24, (rect.w - gap * (list.length - 1)) / list.length);
    const baseLineY = topY + areaH - 42;
    const maxBarH = Math.max(40, areaH - 96);
    ctx.save();
    ctx.strokeStyle = rule; ctx.lineWidth = 1.6;
    ctx.beginPath(); ctx.moveTo(rect.x, baseLineY); ctx.lineTo(rect.x + rect.w, baseLineY); ctx.stroke();
    ctx.restore();
    list.forEach((b, i) => {
      const val = Math.max(0, Number(b.value) || 0);
      const bh = Math.max(2, (val / hiVal) * maxBarH * p);
      const bx = rect.x + i * (bw + gap);
      const col = b.color || (i === 0 ? PAL.accentA : PAL.accentTeal);
      ctx.save();
      ctx.fillStyle = col;
      ctx.fillRect(bx, baseLineY - bh, bw, bh);
      ctx.restore();
      const disp = b.display || `${unitPrefix}${val.toFixed(val % 1 ? 1 : 0)}${unitSuffix}`;
      stage.drawText(disp, bx + bw * 0.5, baseLineY - bh - 12, {
        size: 30, weight: 700, family: FONT.display, color: valueColor || col,
        align: "center", baseline: "bottom", alpha: smoothstep(0.18, 0.72, p),
      });
      stage.drawText(String(b.label || "").toUpperCase(), bx + bw * 0.5, baseLineY + 14, {
        size: 14, weight: 700, family: FONT.mono, color: ink,
        align: "center", baseline: "top", letterSpacing: _hasDevanagari(b.label) ? 0 : 1.5,
      });
    });
    return;
  }

  // Horizontal flat 2D print bars (razor-sharp on mobile!)
  const slotH = areaH / list.length;
  const barH = Math.min(38, Math.max(18, slotH * 0.42));
  ctx.save();
  ctx.strokeStyle = rule; ctx.lineWidth = 1.4;
  ctx.beginPath(); ctx.moveTo(rect.x, topY); ctx.lineTo(rect.x, topY + areaH - 6); ctx.stroke();
  ctx.restore();
  list.forEach((b, i) => {
    const val = Math.max(0, Number(b.value) || 0);
    const by = topY + i * slotH;
    const col = b.color || (i === 0 ? PAL.accentA : PAL.accentTeal);
    const lblText = String(b.label || "").toUpperCase();
    const disp = b.display || `${unitPrefix}${val.toFixed(val % 1 ? 1 : 0)}${unitSuffix}`;
    stage.drawText(lblText, rect.x + 2, by + 2, {
      size: 13, weight: 700, family: FONT.mono, color: ink,
      baseline: "top", letterSpacing: _hasDevanagari(lblText) ? 0 : 1.8,
    });
    const maxW = Math.max(40, rect.w - 110);
    const bw = Math.max(3, (val / hiVal) * maxW * p);
    ctx.save();
    ctx.fillStyle = col;
    ctx.fillRect(rect.x + 1, by + 24, bw, barH);
    ctx.restore();
    stage.drawText(disp, rect.x + bw + 14, by + 24 + barH * 0.5, {
      size: 24, weight: 700, family: FONT.display, color: valueColor || col,
      baseline: "middle", alpha: smoothstep(0.15, 0.72, p),
    });
  });
}

// ZERO-BOX Macro-Zoom Editorial Proof (NO fake browser bar, NO macOS dots, NO URL pill!).
// Keeps real screenshot pixels crisp at foreground visibility -> 100% V2 `>= 6%` evidence compliant!
export function drawEditorialProof(ctx, stage, img, t, start, end, cropRect, highlights, opts = {}) {
  if (!img || !(img.width > 0 && img.height > 0)) return;
  const W = stage.W ?? 1920, H = stage.H ?? 1080;
  const {
    dark = false,
    sourceLabel = "PUBLIC RECORD",
    kicker = "PRIMARY EVIDENCE",
    paperColor = "#FCF9F1",
    dimContext = true,
    accent = PAL.accentA,
  } = opts;
  if (dark) {
    const bgSrc = getBlurredImage(img, 10);
    drawCover(ctx, bgSrc, 0, 0, W, H, { zoom: 1.05, filter: "brightness(0.24) grayscale(0.7)" });
  } else {
    drawIvoryBackdrop(ctx, { W, H, t, grain: 0.028 });
  }

  const p = prog(t, start, end);
  const entry = eo(prog(t, start, start + 0.35));
  const [rawSx, rawSy, rawSw, rawSh] = cropRect || [0, 0, img.width, img.height];
  const sx = clamp(rawSx, 0, img.width - 1);
  const sy = clamp(rawSy, 0, img.height - 1);
  const sw = clamp(rawSw, 1, img.width - sx);
  const sh = clamp(rawSh, 1, img.height - sy);

  // Smooth macro push-in locked onto active highlight line (0.35s slight wide -> crisp close-up!)
  const z = lerp(1.0, opts.maxZoom ?? 1.24, eo(clamp((t - start - 0.12) / Math.max(0.4, (end - start) * 0.65), 0, 1)));
  const effW = sw / z, effH = sh / z;
  let fx = sx + sw * 0.5, fy = sy + sh * 0.5;
  const hlList = highlights || [];
  let focusHl = null;
  for (const hl of hlList) {
    if (t >= (hl.t0 ?? start) - 0.25 && t <= (hl.t1 ?? end)) { focusHl = hl; break; }
    if (t > (hl.t1 ?? end)) focusHl = hl;
  }
  if (focusHl) {
    fx = lerp(fx, focusHl.x + focusHl.w * 0.5, 0.85 * entry);
    fy = lerp(fy, focusHl.y + focusHl.h * 0.5, 0.85 * entry);
  }
  const ex = clamp(fx - effW * 0.5, sx, sx + sw - effW);
  const ey = clamp(fy - effH * 0.5, sy, sy + sh - effH);

  // Bare header above proof sheet (strictly inside safe.top = 72 -> ZERO SAFE_MARGIN warns!)
  ctx.save();
  ctx.fillStyle = accent;
  ctx.fillRect(96, 82, 52, 4);
  ctx.restore();
  stage.drawText(String(kicker).toUpperCase(), 162, 84, {
    size: 13, weight: 700, family: FONT.mono, color: dark ? "rgba(245,242,235,0.72)" : "#5C5447",
    baseline: "middle", letterSpacing: 2.5, alpha: entry,
  });

  // Clean frameless paper excerpt card (thin left rule ONLY, soft drop shadow, ZERO browser chrome!)
  const maxCw = 1660, maxCh = 670;
  const cropRatio = Math.max(0.55, effW / Math.max(1, effH));
  const cw = cropRatio >= maxCw / maxCh ? maxCw : Math.round(maxCh * cropRatio);
  const ch = cropRatio >= maxCw / maxCh ? Math.round(maxCw / cropRatio) : maxCh;
  const cx = W * 0.5 - cw * 0.5;
  const cy = 128 + Math.round((690 - ch) * 0.5) + lerp(26, 0, entry);

  ctx.save();
  ctx.shadowColor = dark ? "rgba(0,0,0,0.62)" : "rgba(38,30,18,0.14)";
  ctx.shadowBlur = 34;
  ctx.shadowOffsetY = 16;
  ctx.fillStyle = paperColor;
  ctx.fillRect(cx, cy, cw, ch);
  ctx.restore();

  ctx.save();
  ctx.beginPath();
  ctx.rect(cx, cy, cw, ch);
  ctx.clip();
  ctx.drawImage(img, ex, ey, effW, effH, cx, cy, cw, ch);

  if (!dark) {
    ctx.save();
    ctx.globalCompositeOperation = "multiply";
    ctx.fillStyle = "rgba(246, 239, 224, 0.85)";
    ctx.globalAlpha = 0.28;
    ctx.fillRect(cx, cy, cw, ch);
    ctx.restore();
  }

  const activeHls = [];
  for (const hl of hlList) {
    const hp = eo(prog(t, hl.t0 ?? start, hl.t1 ?? (start + 0.7)));
    if (hp <= 0.01) continue;
    const hx = cx + ((hl.x - ex) / effW) * cw;
    const hy = cy + ((hl.y - ey) / effH) * ch;
    const hw = (hl.w / effW) * cw * hp;
    const hh = (hl.h / effH) * ch;
    if (hw > 8 && hh > 4 && hx < cx + cw && hx + hw > cx && hy < cy + ch && hy + hh > cy) {
      globalThis.__studioTrace?.("proof", img);
    }
    activeHls.push({ hl, hx, hy, hw, hh });
  }
  if (dimContext && activeHls.length) {
    ctx.save();
    ctx.beginPath();
    ctx.rect(cx, cy, cw, ch);
    for (const { hx, hy, hw, hh } of activeHls) {
      ctx.roundRect(hx - 6, hy - 3, hw + 12, hh + 6, 4);
    }
    ctx.fillStyle = dark ? "rgba(10,12,16,0.44)" : "rgba(245,240,227,0.52)";
    ctx.fill("evenodd");
    ctx.restore();
  }
  for (const { hl, hx, hy, hw, hh } of activeHls) {
    ctx.save();
    ctx.globalCompositeOperation = "multiply";
    ctx.fillStyle = hl.color || "rgba(255, 224, 72, 0.68)";
    ctx.beginPath();
    ctx.roundRect(hx, hy, hw, hh, Math.min(3, hh * 0.3));
    ctx.fill();
    ctx.restore();
  }
  // Soft inner paper edge fade when zoomed past top/bottom crop (prevents hard-sliced glyph halves!)
  if (ey > sy + 2) {
    const tf = ctx.createLinearGradient(0, cy, 0, cy + 34);
    tf.addColorStop(0, paperColor);
    tf.addColorStop(1, withAlpha(paperColor, 0));
    ctx.fillStyle = tf;
    ctx.fillRect(cx, cy, cw, 34);
  }
  if (ey + effH < sy + sh - 2) {
    const bf = ctx.createLinearGradient(0, cy + ch - 34, 0, cy + ch);
    bf.addColorStop(0, withAlpha(paperColor, 0));
    bf.addColorStop(1, paperColor);
    ctx.fillStyle = bf;
    ctx.fillRect(cx, cy + ch - 34, cw, 34);
  }
  ctx.restore();

  // Thin 3px editorial left margin bar only (NO box border!)
  ctx.save();
  ctx.fillStyle = accent;
  ctx.fillRect(cx, cy, 4, ch);
  ctx.restore();

  if (sourceLabel) {
    drawCornerCitation(stage, sourceLabel, { x: 96, y: 896, dark, alpha: entry, scrim: dark });
  }
}

// Style 4 Editorial Split Dossier (Warm Ivory Paper + B&W Portrait/Video + Zero-Box Proof Strip + Big Stats).
// 100% V2 `screen_probe.mjs` compliant: keeps BOTH real `photoImg`/`videoId` AND macro `proofImg` crisp!
export function drawSplitDossier(ctx, stage, photoImg, proofImg, t, start, end, opts = {}) {
  const W = stage.W ?? 1920, H = stage.H ?? 1080;
  const {
    masthead = "HISTORICAL RECORD",
    kicker = "PRIMARY EVIDENCE",
    headline = "",
    quote = "",
    photoCaption = "",
    sourceLabel = "",
    accent = PAL.accentA,
    subjectBox = null,
    videoId = null,
    proofCrop = null,
    proofHighlights = [],
    stats = [], // [{ value: "15–46M", label: "ESTIMATED DEATHS", color? }]
    photoFilter = "grayscale(1) contrast(1.16) sepia(0.10)",
  } = opts;
  drawIvoryBackdrop(ctx, { W, H, t, grain: 0.03 });
  const p = prog(t, start, end);
  const entry = eo(prog(t, start, start + 0.38));

  // Minimal masthead rule (NO dark top bar!)
  ctx.save();
  ctx.fillStyle = accent;
  ctx.fillRect(96, 48, 72, 5);
  ctx.strokeStyle = "rgba(24,27,33,0.16)";
  ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(96, 86.5); ctx.lineTo(W - 96, 86.5); ctx.stroke();
  ctx.restore();
  stage.drawText(String(masthead).toUpperCase(), 184, 51, {
    size: 13, weight: 700, family: FONT.mono, color: "#5C5447",
    baseline: "middle", letterSpacing: 2.6,
  });

  // Left Column: Crisp B&W Archival Photo (or Video) with Jev subjectBox face-safe framing
  const lx = 96, ly = 128, lw = 640, lh = 700;
  ctx.save();
  ctx.globalAlpha = entry;
  if (videoId) {
    drawVideoCover(ctx, videoId, t, start, lx, ly, lw, lh, {
      zoom: lerp(1.02, 1.09, p), filter: photoFilter, subjectBox,
    });
  } else if (photoImg && photoImg.width > 0) {
    drawCover(ctx, photoImg, lx, ly, lw, lh, {
      zoom: lerp(1.02, 1.09, p), filter: photoFilter, subjectBox,
    });
  }
  ctx.strokeStyle = "rgba(24,27,33,0.22)";
  ctx.lineWidth = 1;
  ctx.strokeRect(lx + 0.5, ly + 0.5, lw - 1, lh - 1);
  ctx.restore();
  if (photoCaption) {
    stage.drawText(photoCaption, lx, ly + lh + 22, {
      size: 14, style: _hasDevanagari(photoCaption) ? "normal" : "italic",
      family: _hasDevanagari(photoCaption) ? FONT.sans : FONT.serif, color: "#5C5447",
      baseline: "middle", maxWidth: lw, alpha: entry,
    });
  }

  // Vertical 1px editorial rule divider
  ctx.save();
  ctx.strokeStyle = "rgba(24,27,33,0.16)";
  ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(790.5, 128); ctx.lineTo(790.5, 868); ctx.stroke();
  ctx.restore();

  // Right Column: Kicker -> Headline -> Accent Hairline -> Quote -> Macro Proof Strip -> Bare Stats
  const rx = 846, rw = W - 96 - rx;
  let ry = 148 + lerp(16, 0, entry);
  if (kicker) {
    stage.drawText(String(kicker).toUpperCase(), rx, ry, {
      size: 14, weight: 700, family: FONT.mono, color: accent,
      baseline: "top", letterSpacing: 2.6, maxWidth: rw, alpha: entry,
    });
    ry += 30;
  }
  if (headline) {
    const hLines = String(headline).split("\n").slice(0, 2);
    const hs = hLines.length > 1 ? 74 : 80;
    hLines.forEach((ln) => {
      stage.drawText(ln, rx, ry, {
        size: hs, weight: 700, family: FONT.display, color: "#141820",
        baseline: "top", maxWidth: rw, alpha: entry,
      });
      ry += hs + 4;
    });
    ry += 12;
  }
  ctx.save();
  ctx.fillStyle = accent;
  ctx.fillRect(rx, ry, 92 * entry, 3);
  ctx.restore();
  ry += 26;

  if (quote) {
    ry += stage.drawParagraph(quote, rx, ry, rw, 34, {
      size: 23, style: _hasDevanagari(quote) ? "normal" : "italic", weight: 400,
      family: _hasDevanagari(quote) ? FONT.sans : FONT.serif, color: "#433E36",
      alpha: entry,
    });
    ry += 18;
  }

  // Zero-Box Macro Proof Excerpt (keeps authentic screenshot pixels crisp & highlighted!)
  if (proofImg && proofImg.width > 0) {
    const ph = Math.min(220, Math.max(150, 686 - ry));
    const [rawSx, rawSy, rawSw, rawSh] = proofCrop || [0, 0, proofImg.width, proofImg.height];
    const sx = clamp(rawSx, 0, proofImg.width - 1);
    const sy = clamp(rawSy, 0, proofImg.height - 1);
    const sw = clamp(rawSw, 1, proofImg.width - sx);
    const sh = clamp(rawSh, 1, proofImg.height - sy);

    ctx.save();
    ctx.shadowColor = "rgba(38,30,18,0.12)";
    ctx.shadowBlur = 26;
    ctx.shadowOffsetY = 12;
    ctx.fillStyle = "#FCF9F1";
    ctx.fillRect(rx, ry, rw, ph);
    ctx.restore();

    ctx.save();
    ctx.beginPath(); ctx.rect(rx, ry, rw, ph); ctx.clip();
    // Cover-fit horizontally so proof lines fill width cleanly without stretching
    const targetH = Math.min(sh, sw * (ph / rw));
    const focusY = proofHighlights?.length
      ? clamp((proofHighlights[0].y + proofHighlights[0].h * 0.5) - targetH * 0.5, sy, sy + sh - targetH)
      : sy + (sh - targetH) * 0.5;
    ctx.drawImage(proofImg, sx, focusY, sw, targetH, rx, ry, rw, ph);
    const scX = rw / Math.max(1, sw), scY = ph / Math.max(1, targetH);
    for (const hl of proofHighlights || []) {
      const hp = eo(prog(t, hl.t0 ?? start, hl.t1 ?? (start + 0.7)));
      if (hp <= 0.01) continue;
      globalThis.__studioTrace?.("proof", proofImg);
      const hx = rx + (hl.x - sx) * scX;
      const hy = ry + (hl.y - focusY) * scY;
      const hw = hl.w * scX * hp;
      const hh = hl.h * scY;
      ctx.save();
      ctx.globalCompositeOperation = "multiply";
      ctx.fillStyle = hl.color || "rgba(255, 224, 72, 0.68)";
      ctx.beginPath(); ctx.roundRect(hx, hy, Math.max(1, hw), Math.max(2, hh), 3); ctx.fill();
      ctx.restore();
    }
    ctx.restore();
    ctx.fillStyle = "#CFC5AD";
    ctx.fillRect(rx, ry, 3, ph);
    ry += ph + 28;
  }

  // Bare big stats strip (ZERO pills/boxes!)
  if (stats && stats.length) {
    const syLine = Math.max(ry, 704);
    ctx.save();
    ctx.strokeStyle = "rgba(24,27,33,0.16)";
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(rx, syLine); ctx.lineTo(W - 96, syLine); ctx.stroke();
    ctx.restore();
    const colW = rw / Math.min(3, stats.length);
    stats.slice(0, 3).forEach((stItem, i) => {
      const sxItem = rx + i * colW + (i > 0 ? 28 : 0);
      if (i > 0) {
        ctx.save();
        ctx.strokeStyle = "rgba(24,27,33,0.16)";
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(rx + i * colW, syLine + 24); ctx.lineTo(rx + i * colW, syLine + 132); ctx.stroke();
        ctx.restore();
      }
      stage.drawText(String(stItem.value ?? ""), sxItem, syLine + 26, {
        size: 70, weight: 700, family: FONT.display,
        color: stItem.color || (i === 0 ? accent : "#141820"),
        baseline: "top", maxWidth: colW - 36, alpha: entry,
      });
      if (stItem.label) {
        stage.drawText(String(stItem.label).toUpperCase(), sxItem, syLine + 108, {
          size: 13, weight: 700, family: FONT.mono, color: "#5C5447",
          baseline: "top", letterSpacing: 1.8, maxWidth: colW - 36, alpha: entry,
        });
      }
    });
  }

  if (sourceLabel) drawCornerCitation(stage, sourceLabel, { x: 96, y: 896, dark: false, alpha: entry });
}
