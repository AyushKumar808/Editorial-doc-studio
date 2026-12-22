/**
 * Editorial Doc Studio · Reusable Hybrid Documentary Rendering Engine (`doc_engine.js`)
 * Exact visual primitives behind Pilot v2:
 *   - Archival paper / ledger / slate / charcoal / blueprint / steel cached plates
 *   - Aspect-safe `drawCover`, framed `drawPhotoPrint`, `drawScreenshotSpotlight` (live yellow/red highlighter)
 *   - Diagonal torn-paper wipe, whip/flash cuts, impact micro-shake, 16fps film dust & amber light leaks
 *   - Official vector cartography (`drawWorldMap`, `drawGeoArc`, `drawCityPin`)
 *   - Editorial typography (`drawMarkerStrip`, `drawRubberStamp`, `drawArchivalTag`, `drawDocSubtitle`)
 *   - Pure deterministic functions of time `t` — ZERO Math.random() / Date.now().
 */

import { clamp, lerp, smoothstep, createRng, noise2D, withAlpha, Easing, TAU } from "../vendor/motion.js";

export const PAL = {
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

export function applyColorGrade(ctx, gradeName = "modern_india_data", t = 0, opts = {}) {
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
    const nx = noise2D(t * speed, 1.7, seed) * 2 - 1;
    const ny = noise2D(t * speed * 0.87, 4.3, seed + 7) * 2 - 1;
    const nt = noise2D(t * speed * 0.62, 7.1, seed + 19) * 2 - 1;
    state.x += nx * 5.0 * breath;
    state.y += ny * 3.5 * breath;
    state.tilt += nt * 0.0028 * breath;
    // Keep breathing zoom >= keyframe zoom so full-bleed shots never shrink below 1.0
    state.zoom *= 1 + noise2D(t * speed * 0.55, 9.2, seed + 31) * 0.010 * breath;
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
  display: '"Bahnschrift", "Arial Narrow", "Arial Black", sans-serif',
  heavy: '"Impact", "Arial Black", "Bahnschrift", sans-serif',
  serif: '"Georgia", "Cambria", "Times New Roman", serif',
  sans: '"Segoe UI", "Nirmala UI", "Arial", sans-serif',
  mono: '"Consolas", "Courier New", monospace',
};

export const prog = (t, s, e) => clamp((t - s) / Math.max(0.01, e - s), 0, 1);
export const eo = (x) => Easing.easeOutCubic(clamp(x, 0, 1));
export const eio = (x) => Easing.easeInOutCubic(clamp(x, 0, 1));

export function loadImages(map) {
  return Promise.all(
    Object.entries(map).map(
      ([k, src]) =>
        new Promise((res, rej) => {
          const im = new Image();
          im.onload = () => res([k, im]);
          im.onerror = () => rej(new Error(`Failed to load image: ${src}`));
          im.src = src;
        })
    )
  ).then(Object.fromEntries);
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

export function drawCover(ctx, img, x, y, w, h, opts = {}) {
  const { zoom = 1.0, panX = 0.5, panY = 0.5, filter = "none", alpha = 1, radius = 0 } = opts;
  if (!img) return;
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
  const { angle = 0, border = 16, zoom = 1.04, panX = 0.5, panY = 0.25, filter = "contrast(1.08) sepia(0.16)", tape = true, paper = "#F5EFE3", alpha = 1 } = opts;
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
    bgGrade = "modern_india_data",
  } = opts;
  const p = prog(t, start, end);
  const z = lerp(1.0, 1.065, eo(p));
  // Cached half-res blur backdrop (fast on CPU Chromium — zero per-frame blur!)
  const bgSrc = bgBlur > 0 ? getBlurredImage(img, bgBlur) : img;
  drawCover(ctx, bgSrc, 0, 0, W, H, { zoom: 1.0, filter: gradeFilter(bgGrade, "brightness(0.30) grayscale(0.45)") });

  const barH = 46, maxCw = 1580, maxImgH = 774;
  const [sx, sy, sw, sh] = cropRect;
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
  const ex = sx + (sw - effW) * 0.5, ey = sy + (sh - effH) * 0.5;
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

  for (const hl of highlights || []) {
    const hp = eo(prog(t, hl.t0, hl.t1));
    if (hp <= 0.01) continue;
    const hx = -cw * 0.5 + ((hl.x - ex) / effW) * cw;
    const hy = imgAreaY + ((hl.y - ey) / effH) * imgAreaH;
    const hw = (hl.w / effW) * cw * hp;
    const hh = (hl.h / effH) * imgAreaH;
    ctx.save(); ctx.globalCompositeOperation = "multiply";
    ctx.fillStyle = hl.color || "rgba(255, 224, 51, 0.88)"; ctx.fillRect(hx, hy, hw, hh); ctx.restore();
    if (hl.border) { ctx.strokeStyle = PAL.china; ctx.lineWidth = 5; ctx.strokeRect(hx, hy, hw, hh); }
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
  const tw = ctx.measureText(text).width + 44, th = size + 26;
  if (backing) { ctx.fillStyle = "rgba(245,239,227,0.92)"; ctx.shadowColor = "rgba(0,0,0,0.35)"; ctx.shadowBlur = 22; ctx.fillRect(-tw / 2 - 14, -th / 2 - 10, tw + 28, th + 20); ctx.shadowBlur = 0; }
  ctx.strokeStyle = color; ctx.lineWidth = 6; ctx.strokeRect(-tw / 2, -th / 2, tw, th);
  ctx.lineWidth = 2; ctx.strokeRect(-tw / 2 + 8, -th / 2 + 8, tw - 16, th - 16);
  ctx.restore();
  ctx.save(); ctx.translate(x, y); ctx.rotate(angle); ctx.scale(slam, slam);
  stage.drawText(text, 0, 2, { size, weight: 900, family: FONT.heavy, color, align: "center", baseline: "middle", alpha: clamp(p * 3.5, 0, 1) * 0.94, letterSpacing: 2, role: "stamp" });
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

export function drawDocSubtitle(stage, t, cues, opts = {}) {
  const active = (cues || []).find((c) => t >= c.start && t < c.end);
  if (!active || !active.text) return;
  const enter = eo((t - active.start) / 0.14), exit = eo((active.end - t) / 0.12);
  const alpha = Math.min(enter, exit);
  if (alpha <= 0.03) return;
  const ctx = stage.ctx, size = opts.size || 28, maxW = 1360, family = FONT.sans;
  ctx.save(); ctx.font = `600 ${size}px ${family}`;
  let lines = [active.text.trim()];
  if (ctx.measureText(lines[0]).width > maxW && lines[0].includes(" ")) {
    const w = lines[0].split(/\s+/);
    let best = Math.floor(w.length / 2), diff = Infinity;
    for (let i = 1; i < w.length; i++) {
      const d = Math.abs(ctx.measureText(w.slice(0, i).join(" ")).width - ctx.measureText(w.slice(i).join(" ")).width);
      if (d < diff) { diff = d; best = i; }
    }
    lines = [w.slice(0, best).join(" "), w.slice(best).join(" ")];
  }
  const lw = Math.max(...lines.map((l) => ctx.measureText(l).width));
  const bw = Math.min(maxW + 52, lw + 48), bh = lines.length * (size + 8) + 16;
  const cy = stage.H - 54 - (lines.length === 2 ? 14 : 0), lift = lerp(8, 0, enter);
  ctx.globalAlpha = alpha; ctx.fillStyle = "rgba(10,13,18,0.80)";
  ctx.beginPath(); ctx.roundRect(stage.W * 0.5 - bw * 0.5, cy - bh * 0.5 + lift, bw, bh, 8); ctx.fill(); ctx.restore();
  lines.forEach((ln, i) => {
    const ly = cy + lift + (lines.length === 1 ? 0 : (i === 0 ? -(size + 8) * 0.5 : (size + 8) * 0.5));
    stage.drawText(ln, stage.W * 0.5, ly, { size, weight: 600, family, color: "#FAF8F2", align: "center", baseline: "middle", alpha, maxWidth: maxW, decorative: true });
  });
}

export function makeGeoProj(lonC, latC, scale, cx, cy) {
  const cl = Math.cos((latC * Math.PI) / 180);
  return (lon, lat) => [cx + (lon - lonC) * scale * cl, cy - (lat - latC) * scale];
}

function traceRings(ctx, rings, proj) {
  ctx.beginPath();
  for (const r of rings) {
    if (!r.length) continue;
    const [x0, y0] = proj(r[0][0], r[0][1]); ctx.moveTo(x0, y0);
    for (let i = 1; i < r.length; i++) { const [x, y] = proj(r[i][0], r[i][1]); ctx.lineTo(x, y); }
    ctx.closePath();
  }
}

export function drawWorldMap(ctx, geoData, proj, opts = {}) {
  const { landFill = "#203647", landStroke = "rgba(255,255,255,0.12)", landAlpha = 0.72, chinaFill = PAL.china, chinaAlpha = 0.9, indiaFill = PAL.india, indiaAlpha = 0.9, highlight = {}, paperMode = false, graticule = true } = opts;
  ctx.save();
  if (graticule) {
    ctx.strokeStyle = paperMode ? "rgba(23,26,31,0.08)" : "rgba(180,210,228,0.06)"; ctx.lineWidth = 1;
    for (let lon = -180; lon <= 180; lon += 10) { const [a, b] = proj(lon, -60), [c, d] = proj(lon, 80); ctx.beginPath(); ctx.moveTo(a, b); ctx.lineTo(c, d); ctx.stroke(); }
    for (let lat = -60; lat <= 80; lat += 10) { const [a, b] = proj(-180, lat), [c, d] = proj(180, lat); ctx.beginPath(); ctx.moveTo(a, b); ctx.lineTo(c, d); ctx.stroke(); }
  }
  for (const [iso, polys] of Object.entries(geoData.countries || {})) {
    if (iso === "IND" || iso === "CHN") continue;
    const h = highlight[iso];
    traceRings(ctx, polys, proj);
    ctx.globalAlpha = h ? (h.alpha ?? 1) : landAlpha;
    ctx.fillStyle = h ? h.fill : landFill; ctx.fill();
    ctx.strokeStyle = h?.stroke || landStroke; ctx.lineWidth = h ? 1.8 : 0.9; ctx.stroke();
  }
  if (geoData.china && chinaAlpha > 0) {
    ctx.globalAlpha = chinaAlpha; traceRings(ctx, geoData.china, proj);
    ctx.fillStyle = chinaFill; ctx.fill(); ctx.strokeStyle = paperMode ? "#5D1210" : "#FFD5D2"; ctx.lineWidth = 2; ctx.stroke();
  }
  // Always draw official composite India silhouette cleanly ON TOP of neighbors!
  if (geoData.india && indiaAlpha > 0) {
    ctx.globalAlpha = indiaAlpha; traceRings(ctx, geoData.india, proj);
    ctx.fillStyle = indiaFill; ctx.fill(); ctx.strokeStyle = paperMode ? "#693502" : "#FFE7C2"; ctx.lineWidth = 2.2; ctx.stroke();
  }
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
    stage.drawText(label, x + dx, y + dy, { size, weight: 700, family: FONT.display, color: textColor, align, baseline: "middle", alpha, shadowBlur: 8, shadowColor: "rgba(0,0,0,0.7)", role: "pin" });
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
  const { dark = false, xMin = 0, xMax = 1, yMin = 0, yMax = 100, unitPrefix = "", unitSuffix = "" } = opts;
  const ctx = stage.ctx, p = clamp(progress, 0, 1);
  const gridCol = dark ? "rgba(255,255,255,0.10)" : "rgba(23,26,31,0.11)";
  const axisCol = dark ? "rgba(255,255,255,0.40)" : "rgba(23,26,31,0.45)";
  const textCol = dark ? "rgba(255,255,255,0.68)" : PAL.muted;
  const mapX = (vx) => rect.x + ((vx - xMin) / (xMax - xMin || 1)) * rect.w;
  const mapY = (vy) => rect.y + rect.h - ((vy - yMin) / (yMax - yMin || 1)) * rect.h;
  ctx.save(); ctx.strokeStyle = gridCol; ctx.lineWidth = 1.2;
  for (const yt of yTicks) {
    const py = mapY(yt); ctx.beginPath(); ctx.moveTo(rect.x, py); ctx.lineTo(rect.x + rect.w, py); ctx.stroke();
    stage.drawText(`${unitPrefix}${yt}${unitSuffix}`, rect.x - 16, py, { size: 18, weight: 600, family: FONT.mono, color: textCol, align: "right", baseline: "middle", decorative: true });
  }
  ctx.strokeStyle = axisCol; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(rect.x, rect.y + rect.h); ctx.lineTo(rect.x + rect.w, rect.y + rect.h); ctx.stroke();
  for (const xt of xTicks) stage.drawText(String(xt), mapX(xt), rect.y + rect.h + 18, { size: 19, weight: 700, family: FONT.mono, color: textCol, align: "center", baseline: "top", decorative: true });
  for (const ser of seriesList) {
    const pts = ser.points; if (!pts || pts.length < 2) continue;
    const drawEnd = xMin + (xMax - xMin) * p;
    if (ser.fill) {
      ctx.beginPath(); let st = false, lx = rect.x;
      for (let i = 0; i < pts.length; i++) {
        const [vx, vy] = pts[i];
        if (vx > drawEnd) { if (i > 0) { const [px0, py0] = pts[i - 1], f = (drawEnd - px0) / (vx - px0 || 1); lx = mapX(drawEnd); ctx.lineTo(lx, mapY(lerp(py0, vy, f))); } break; }
        const mx = mapX(vx), my = mapY(vy); if (!st) { ctx.moveTo(mx, rect.y + rect.h); ctx.lineTo(mx, my); st = true; } else ctx.lineTo(mx, my); lx = mx;
      }
      ctx.lineTo(lx, rect.y + rect.h); ctx.closePath(); ctx.fillStyle = withAlpha(ser.color, 0.16); ctx.fill();
    }
    ctx.beginPath(); ctx.strokeStyle = ser.color; ctx.lineWidth = ser.width || 6; ctx.lineCap = "round"; ctx.lineJoin = "round";
    let ex = rect.x, ey = rect.y + rect.h, ev = pts[0][1];
    for (let i = 0; i < pts.length; i++) {
      const [vx, vy] = pts[i];
      if (vx > drawEnd) { if (i > 0) { const [px0, py0] = pts[i - 1], f = (drawEnd - px0) / (vx - px0 || 1); ev = lerp(py0, vy, f); ex = mapX(drawEnd); ey = mapY(ev); ctx.lineTo(ex, ey); } break; }
      ex = mapX(vx); ey = mapY(vy); ev = vy; if (i === 0) ctx.moveTo(ex, ey); else ctx.lineTo(ex, ey);
    }
    ctx.stroke();
    if (p > 0.04) {
      ctx.fillStyle = dark ? "#141820" : "#FAF6EE"; ctx.beginPath(); ctx.arc(ex, ey, 9, 0, TAU); ctx.fill();
      ctx.fillStyle = ser.color; ctx.beginPath(); ctx.arc(ex, ey, 6, 0, TAU); ctx.fill();
      if (ser.name) {
        const lbl = `${ser.name} · ${ser.fmt ? ser.fmt(ev) : unitPrefix + ev.toFixed(1) + unitSuffix}`;
        stage.drawText(lbl, ex + 14 > rect.x + rect.w - 40 ? ex - 16 : ex + 14, ey + (ser.labelDy || -28), { size: 22, weight: 800, family: FONT.display, color: ser.color, align: ex + 14 > rect.x + rect.w - 40 ? "right" : "left", baseline: "middle" });
      }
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
  if (kicker) stage.drawText(kicker.toUpperCase(), x, y, { size: 17, weight: 700, family: FONT.mono, color: kickerColor, letterSpacing: 3, baseline: "top", alpha });
  if (title) stage.drawText(title, x, y + (kicker ? 28 : 0), { size: 54, weight: 800, family: FONT.display, color: dark ? PAL.white : PAL.ink, baseline: "top", maxWidth, alpha });
}
