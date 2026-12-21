/**
 * Generates frontend/public/og-image.png (1200×630) — the night-mountain
 * scene from the landing hero, encoded as a real PNG with nothing but
 * node's zlib. Run inside the fe container (or any node >= 18):
 *
 *   node scripts/make-og.mjs
 */

import { deflateSync } from "node:zlib";
import { writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const W = 1200;
const H = 630;

/* ---------- tiny PNG encoder ---------- */
const CRC_TABLE = (() => {
  const table = new Int32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c;
  }
  return table;
})();

function crc32(buf) {
  let c = -1;
  for (const byte of buf) c = CRC_TABLE[(c ^ byte) & 0xff] ^ (c >>> 8);
  return (c ^ -1) >>> 0;
}

function chunk(type, data) {
  const out = Buffer.alloc(8 + data.length + 4);
  out.writeUInt32BE(data.length, 0);
  out.write(type, 4, "ascii");
  data.copy(out, 8);
  out.writeUInt32BE(crc32(Buffer.concat([Buffer.from(type, "ascii"), data])), 8 + data.length);
  return out;
}

/* ---------- scene ---------- */
const px = new Uint8Array(W * H * 3);
const set = (x, y, r, g, b) => {
  if (x < 0 || x >= W || y < 0 || y >= H) return;
  const i = (y * W + x) * 3;
  px[i] = r;
  px[i + 1] = g;
  px[i + 2] = b;
};

const lerp = (a, b, t) => a + (b - a) * t;

// Sky gradient (top → bottom)
const skyStops = [
  [0, [4, 8, 13]],
  [0.42, [8, 24, 30]],
  [0.7, [12, 44, 46]],
  [1, [5, 9, 14]],
];
function skyColor(t) {
  for (let s = 0; s < skyStops.length - 1; s++) {
    const [t0, c0] = skyStops[s];
    const [t1, c1] = skyStops[s + 1];
    if (t >= t0 && t <= t1) {
      const k = (t - t0) / (t1 - t0);
      return [lerp(c0[0], c1[0], k), lerp(c0[1], c1[1], k), lerp(c0[2], c1[2], k)];
    }
  }
  return skyStops[skyStops.length - 1][1];
}

for (let y = 0; y < H; y++) {
  const [r, g, b] = skyColor(y / H);
  for (let x = 0; x < W; x++) set(x, y, r, g, b);
}

// Aurora glows (additive)
function glow(cx, cy, radius, color, strength) {
  const x0 = Math.max(0, Math.floor(cx - radius));
  const x1 = Math.min(W - 1, Math.ceil(cx + radius));
  const y0 = Math.max(0, Math.floor(cy - radius));
  const y1 = Math.min(H - 1, Math.ceil(cy + radius));
  for (let y = y0; y <= y1; y++) {
    for (let x = x0; x <= x1; x++) {
      const d = Math.hypot(x - cx, (y - cy) * 1.15);
      if (d > radius) continue;
      const a = (1 - d / radius) ** 2 * strength;
      const i = (y * W + x) * 3;
      px[i] = Math.min(255, px[i] + color[0] * a);
      px[i + 1] = Math.min(255, px[i + 1] + color[1] * a);
      px[i + 2] = Math.min(255, px[i + 2] + color[2] * a);
    }
  }
}
glow(240, 40, 420, [45, 212, 191], 0.35);
glow(1020, 60, 340, [56, 189, 248], 0.22);
glow(640, 700, 520, [163, 230, 99], 0.10);

// Stars (deterministic pseudo-random)
let seed = 42;
const rand = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);
for (let s = 0; s < 150; s++) {
  const x = Math.floor(rand() * W);
  const y = Math.floor(rand() * H * 0.62);
  const bright = 90 + rand() * 150;
  const size = rand() > 0.85 ? 2 : 1;
  for (let dy = 0; dy < size; dy++)
    for (let dx = 0; dx < size; dx++) set(x + dx, y + dy, bright, bright, Math.min(255, bright + 20));
}

// Moon
const moonX = 960;
const moonY = 110;
glow(moonX, moonY, 130, [45, 212, 191], 0.18);
for (let y = -45; y <= 45; y++) {
  for (let x = -45; x <= 45; x++) {
    const d = Math.hypot(x, y);
    if (d <= 45) {
      const shade = 1 - d / 60;
      const r = lerp(185, 238, shade);
      set(moonX + x, moonY + y, r, r + 12, r + 22);
    }
  }
}

// Ridge helper: height (y) at x from a vertex list
function ridgeAt(verts, x) {
  const seg = (x / W) * (verts.length - 1);
  const i = Math.min(verts.length - 2, Math.floor(seg));
  return lerp(verts[i], verts[i + 1], seg - i);
}

const far = [460, 380, 415, 320, 370, 280, 340, 400, 330, 360, 300, 380, 340, 300];
const mid = [520, 460, 480, 420, 500, 440, 470, 430, 490, 450, 470, 500, 450];
const near = [600, 560, 590, 540, 570, 550, 580, 560, 590, 570, 600, 580, 605];

for (let x = 0; x < W; x++) {
  const yFar = ridgeAt(far, x);
  const yMid = ridgeAt(mid, x);
  const yNear = ridgeAt(near, x);
  for (let y = 0; y < H; y++) {
    if (y >= yNear) {
      set(x, y, 5, 8, 13);
    } else if (y >= yMid) {
      const k = (y - yMid) / Math.max(1, H - yMid);
      set(x, y, 6 * k + 3, 20 * k + 8, 22 * k + 9);
    } else if (y >= yFar) {
      const k = (y - yFar) / Math.max(1, H - yFar);
      set(x, y, 13 * k + 6, 90 * k + 30, 82 * k + 28);
    }
  }
}

// Snow caps near the far ridge peaks
for (let i = 2; i < far.length - 2; i++) {
  if (far[i] < far[i - 1] && far[i] < far[i + 1]) {
    const peakX = (i / (far.length - 1)) * W;
    for (let dy = 0; dy < 16; dy++) {
      for (let dx = -14 + dy; dx <= 14 - dy; dx++) {
        set(Math.round(peakX + dx), Math.round(far[i] + dy), 210, 235, 240);
      }
    }
  }
}

// The glowing trail from bottom-left toward the moon-side peak
const trailPts = [];
for (let t = 0; t <= 1.0001; t += 0.004) {
  const x = lerp(60, 1120, t);
  const y =
    570 -
    40 * Math.sin(t * Math.PI) -
    330 * (t * t * (3 - 2 * t)) +
    26 * Math.sin(t * 9);
  trailPts.push([x, y]);
}
function drawTrail(width, color, alpha) {
  for (const [tx, ty] of trailPts) {
    for (let dy = -width; dy <= width; dy++) {
      for (let dx = -width; dx <= width; dx++) {
        const d = Math.hypot(dx, dy);
        if (d > width) continue;
        const i = (Math.round(ty + dy) * W + Math.round(tx + dx)) * 3;
        if (i < 0 || i >= px.length) continue;
        const a = alpha * (1 - d / (width + 1));
        px[i] = Math.min(255, px[i] + color[0] * a);
        px[i + 1] = Math.min(255, px[i + 1] + color[1] * a);
        px[i + 2] = Math.min(255, px[i + 2] + color[2] * a);
      }
    }
  }
}
drawTrail(7, [45, 212, 191], 0.16);
drawTrail(2.5, [45, 212, 191], 0.85);

// Destination pin at the trail's end
const [endX, endY] = trailPts[trailPts.length - 1];
glow(endX, endY, 42, [45, 212, 191], 0.5);
for (let y = -6; y <= 6; y++)
  for (let x = -6; x <= 6; x++)
    if (Math.hypot(x, y) <= 6) set(Math.round(endX + x), Math.round(endY + y), 130, 250, 235);

/* ---------- encode ---------- */
const raw = Buffer.alloc((W * 3 + 1) * H);
for (let y = 0; y < H; y++) {
  raw[y * (W * 3 + 1)] = 0; // filter: none
  Buffer.from(px.buffer, y * W * 3, W * 3).copy(raw, y * (W * 3 + 1) + 1);
}

const ihdr = Buffer.alloc(13);
ihdr.writeUInt32BE(W, 0);
ihdr.writeUInt32BE(H, 4);
ihdr[8] = 8; // bit depth
ihdr[9] = 2; // truecolor

const png = Buffer.concat([
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
  chunk("IHDR", ihdr),
  chunk("IDAT", deflateSync(raw, { level: 9 })),
  chunk("IEND", Buffer.alloc(0)),
]);

const outPath = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "og-image.png");
mkdirSync(dirname(outPath), { recursive: true });
writeFileSync(outPath, png);
console.log(`wrote ${outPath} (${(png.length / 1024).toFixed(1)} kB, ${W}x${H})`);
