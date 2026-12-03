// Terse hero figure: a tape-reel machine.
// The reel is the context. Every turn winds one more layer onto it, and the read head
// has to pass the whole reel again (the dial reads tokens re-read per turn). At the
// threshold the cutter drops, a checkpoint card snaps into the clip, and the next
// session starts from a thin reel. Built with the anatomy kit; animated with pure CSS
// (no JS) so it plays inside a GitHub README.
//
//   node assets/hero/build.mjs            -> hero-dark.svg + hero-light.svg
//   ANATOMY_KIT=/path/to/anatomy/kit node assets/hero/build.mjs
import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import os from "node:os";

const HERE = dirname(fileURLToPath(import.meta.url));
const KIT = process.env.ANATOMY_KIT || join(os.homedir(), ".claude/skills/anatomy/kit");
const k = await import(pathToFileURL(join(KIT, "iso-kit.mjs")).href);

const WIDTH = 760, HEIGHT = 440;
const LOOP = 15; // seconds

// ---- truth: context per turn (k tokens) and what Terse restores to --------------------
const TURNS = [40, 95, 160, 230, 310]; // context re-read on turns 1..5 of one long session
const RESTORE = 6; // checkpoint + base after /clear
const FULL = 400; // dial full scale (k tokens) = 300 degrees of sweep
const R_OF = (kt) => 10 + 30 * Math.sqrt(kt / 310); // tape pack radius ∝ sqrt(length)
const STATES = [...TURNS.map((t) => ({ k: t, r: R_OF(t), cut: false })), { k: RESTORE, r: R_OF(RESTORE), cut: true }];
// timeline (fractions of LOOP)
const STEP = 0.12; // each turn
const CUT_AT = STEP * TURNS.length; // 0.60
const RESET_AT = CUT_AT + 0.06;

// ---- world -------------------------------------------------------------------------------
const PLATE = { x: -170, y: -70, w: 340, d: 140, r: 9 };
const PLATE_H = 12, FOOT_H = 5;
const REEL = [-100, -6];
const FLANGE_R = 44, HUB_R = 8, DECK = 4; // reel sits on a turntable boss
const TAPE_Y = 44, TAPE_Z0 = 13, TAPE_H = 7;
const ROLLER = [-52, TAPE_Y - 4];
const HEAD = { x: -18, y: TAPE_Y + 1.4, w: 26, d: 14, r: 2 };
const CUTTER_X = 34;
const TAKEUP_R = 15;
const TAKEUP = [122, TAPE_Y + 0.6 - TAKEUP_R]; // pack edge meets the tape tangentially
const DIAL = [6, -34], DIAL_R = 22, DIAL_Z = 52, DIAL_H = 9;
const DIAL_TOP = DIAL_Z + DIAL_H;
const CLIP = [70, -40];

const P = k.fitProjection(
  [...k.boxCorners(PLATE, -PLATE_H - FOOT_H, 0), [DIAL[0], DIAL[1] - DIAL_R, DIAL_TOP + 4], [CUTTER_X, TAPE_Y, 62], [CLIP[0], CLIP[1], 58]],
  WIDTH, HEIGHT - 70, { pad: 26, azimuth: 38 },
);
const at = (p) => k.iso(p, P);
const S = (paths, style) => k.solidSvg(paths, style);
const L = (d, style) => k.lineSvg(d, style);
const D = (pts, style) => k.dotsSvg(pts, style);
const depth = ([x, y]) => k.depthOf([x, y, 0], P);
const shift = (by) => k.translateAlong(P, by).match(/-?[\d.]+/g).map(Number); // [dx, dy] on screen

// ---- parts -------------------------------------------------------------------------------
function plate() {
  const out = [`<path class="iso-halo" d="${k.haloOf(PLATE, -PLATE_H - FOOT_H, PLATE_H, P)}"/>`];
  for (const [x, y] of [...k.corners(PLATE, 24)].sort((a, b) => depth(a) - depth(b))) {
    out.push(S(k.cylinder(x, y, 7.5, -PLATE_H - FOOT_H, 1.6, P, 28), { tone: "lo" }));
    out.push(S(k.cylinder(x, y, 5.8, -PLATE_H - FOOT_H + 1.6, FOOT_H - 1.6, P, 28), { tone: "mid" }));
  }
  out.push(S(k.slabOf(PLATE, -PLATE_H, PLATE_H, P, 8, 1.6), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan(PLATE, 5), 0, P), { tone: "lo" }));
  const screws = k.corners(PLATE, 11);
  out.push(L(screws.map(([x, y]) => k.ring(x, y, 2.3, 0, P, 16)).join(""), { tone: "lo" }));
  out.push(D(screws.map(([x, y]) => at([x, y, 0])), { size: 0.5 }));
  // ruler strip along the front edge: one tick per 10k tokens of context
  const strip = { x: -150, y: PLATE.y + PLATE.d - 15, w: 300, d: 7, r: 1 };
  out.push(S(k.slabOf(strip, 0, 0.6, P, 3), { tone: "lo", crease: "none" }));
  const t = k.topTicks(strip.x + 4, strip.x + strip.w - 4, 4, 5, strip.y + 0.8, 0.6, [2, 3.6], P);
  out.push(L(t.minor, { tone: "lo" }), L(t.major, { tone: "mid" }));
  out.push(D([at([strip.x + 2, strip.y + 3.5, 0.6]), at([strip.x + strip.w - 2, strip.y + 3.5, 0.6])], { size: 0.45 }));
  // label plate, engraved
  const label = { x: 112, y: -62, w: 38, d: 16, r: 1.5 };
  out.push(S(k.slabOf(label, 0, 0.8, P, 3, 0.3), { tone: "lo", crease: "none" }));
  out.push(k.faceTextSvg(k.topMatrix([label.x + 4, label.y + 7], 0.8, P, "x"), "TERSE", { size: 4.2, tone: "mid" }));
  out.push(L([0, 1].map((i) => k.lineOnTop([label.x + 4, label.y + 10.5 + i * 2.4], [label.x + label.w - 4 - i * 8, label.y + 10.5 + i * 2.4], 0.8, P)).join(""), { tone: "faint", free: "both" }));
  out.push(D([at([label.x + 2, label.y + 2, 0.8]), at([label.x + label.w - 2, label.y + label.d - 2, 0.8])], { size: 0.4 }));
  return out.join("");
}

function reelBase() {
  const [x, y] = REEL, out = [];
  out.push(S(k.cylinder(x, y, 16, 0, DECK, P, 48, 0.5), { tone: "mid" }));
  out.push(L(k.ring(x, y, 13, DECK, P, 48), { tone: "faint" }));
  out.push(S(k.cylinder(x, y, FLANGE_R, DECK, 1.6, P, 72, 0.4), { tone: "mid" }));
  out.push(L(k.ring(x, y, FLANGE_R - 3, DECK + 1.6, P, 72), { tone: "lo" }));
  return out.join("");
}

function reelTop(r) {
  const [x, y] = REEL, out = [];
  const z0 = DECK + 1.6, h = TAPE_Z0 + TAPE_H - z0 + 1;
  out.push(S(k.cylinder(x, y, r, z0, h, P, 72), { tone: "hi", crease: "lo", lit: true }));
  // tape winding lines on the pack top
  const rings = [];
  for (let rr = HUB_R + 3; rr < r - 1; rr += 3) rings.push(k.ring(x, y, rr, z0 + h, P, 64));
  out.push(L(rings.join(""), { tone: "faint" }));
  out.push(S(k.cylinder(x, y, HUB_R, z0 + h, 2.4, P, 32), { tone: "mid" }));
  out.push(L(k.knurl(x, y, HUB_R, z0 + h, z0 + h + 2.4, 28, P), { tone: "lo" }));
  out.push(D([0, 2.1, 4.2].map((a) => at([x + Math.cos(a) * 4.5, y + Math.sin(a) * 4.5, z0 + h + 2.4])), { size: 0.45 }));
  return out.join("");
}

// tape from the pack's tangent to the guide roller, then along the deck to the take-up reel
function tapeFrom(r) {
  const [cx, cy] = REEL, [rx, ry] = ROLLER, RR = 5;
  // outer tangent on the +y side
  const dx = rx - cx, dy = ry - cy, dist = Math.hypot(dx, dy);
  const ang = Math.atan2(dy, dx) + Math.acos((r - RR) / dist);
  const a = [cx + Math.cos(ang) * r, cy + Math.sin(ang) * r];
  const b = [rx + Math.cos(ang) * RR, ry + Math.sin(ang) * RR];
  const nx = -Math.sin(ang) * 0.4, ny = Math.cos(ang) * 0.4;
  const quad = [[a[0] - nx, a[1] - ny], [b[0] - nx, b[1] - ny], [b[0] + nx, b[1] + ny], [a[0] + nx, a[1] + ny]];
  return S(k.extrude(quad, TAPE_Z0, TAPE_H, P), { tone: "hi", crease: "none" });
}

function roller() {
  const [x, y] = ROLLER, out = [];
  out.push(S(k.cylinder(x, y, 7, 0, 3, P, 32), { tone: "mid" }));
  out.push(S(k.cylinder(x, y, 5, 3, TAPE_Z0 + TAPE_H + 2 - 3, P, 32), { tone: "mid", crease: "none" }));
  out.push(L(k.sideArc(x, y, 5, TAPE_Z0 - 1, P, 16) + k.sideArc(x, y, 5, TAPE_Z0 + TAPE_H + 1, P, 16), { tone: "faint" }));
  out.push(S(k.cylinder(x, y, 6.2, TAPE_Z0 + TAPE_H + 2, 1.6, P, 32), { tone: "mid" }));
  out.push(D([at([x, y, TAPE_Z0 + TAPE_H + 3.6])], { size: 0.5 }));
  return out.join("");
}

function deckTape() {
  // straight run from the roller to the take-up reel, at constant y
  const plan = { x: ROLLER[0], y: TAPE_Y + 0.6, w: TAKEUP[0] - ROLLER[0], d: 0.8, r: 0 };
  return S(k.slabOf(plan, TAPE_Z0, TAPE_H, P, 1), { tone: "hi", crease: "none" });
}

function head() {
  const out = [];
  const base = { x: HEAD.x - 4, y: HEAD.y - 1, w: HEAD.w + 8, d: HEAD.d + 4, r: 2 };
  out.push(S(k.slabOf(base, 0, 5, P, 4, 0.5), { tone: "mid" }));
  out.push(D(k.corners(base, 2.6).map(([x, y]) => at([x, y, 5])), { size: 0.45 }));
  out.push(S(k.slabOf(HEAD, 5, TAPE_Z0 + TAPE_H + 3 - 5, P, 4, 0.6), { tone: "mid" }));
  const top = TAPE_Z0 + TAPE_H + 3;
  // read gap on the face against the tape, and the cable gland on top
  out.push(L(k.lineOnTop([HEAD.x + HEAD.w / 2, HEAD.y], [HEAD.x + HEAD.w / 2, HEAD.y + HEAD.d], top, P), { tone: "lo" }));
  out.push(L(k.planOutline(k.insetPlan(HEAD, 2.5), top, P, 3), { tone: "faint" }));
  out.push(S(k.cylinder(HEAD.x + 6, HEAD.y + HEAD.d / 2, 2.6, top, 3, P, 20), { tone: "mid" }));
  // the read lamp: blinks once per turn (it is re-reading the whole reel)
  out.push(`<g class="t-lamp">${S(k.cylinder(HEAD.x + HEAD.w - 6, HEAD.y + HEAD.d / 2, 2.2, top, 1.4, P, 20), { tone: "hi", lit: true })}</g>`);
  return out.join("");
}

function cutterFrame(part) {
  // two posts and a crossbar straddling the tape; part: "back" | "front"
  const out = [], top = 58, x = CUTTER_X;
  const post = (y) => {
    const o = [];
    o.push(S(k.slabOf({ x: x - 5, y: y - 5, w: 10, d: 10, r: 1.5 }, 0, 4, P, 3, 0.4), { tone: "mid" }));
    o.push(S(k.slabOf({ x: x - 2.5, y: y - 2.5, w: 5, d: 5, r: 1 }, 4, top - 4, P, 3, 0.3), { tone: "mid", crease: "none" }));
    o.push(D([at([x - 3.4, y - 3.4, 4]), at([x + 3.4, y + 3.4, 4])], { size: 0.4 }));
    return o.join("");
  };
  if (part === "back") out.push(post(TAPE_Y - 13));
  if (part === "front") {
    out.push(post(TAPE_Y + 13));
    out.push(S(k.slabOf({ x: x - 3.5, y: TAPE_Y - 16, w: 7, d: 32, r: 1.5 }, top, 5, P, 3, 0.5), { tone: "mid" }));
    out.push(D([at([x, TAPE_Y - 13, top + 5]), at([x, TAPE_Y + 13, top + 5])], { size: 0.45 }));
    // knurled release knob on the crossbar
    out.push(S(k.cylinder(x, TAPE_Y, 4.2, top + 5, 4, P, 28), { tone: "mid" }));
    out.push(L(k.knurl(x, TAPE_Y, 4.2, top + 5, top + 9, 24, P), { tone: "lo" }));
  }
  return out.join("");
}

const BLADE_REST = 34, BLADE_DROP = TAPE_Z0 - 1 - BLADE_REST; // drops through the tape
function blade() {
  const out = [], x = CUTTER_X;
  out.push(S(k.slabOf({ x: x - 1, y: TAPE_Y - 9, w: 2, d: 18, r: 0.3 }, BLADE_REST, 14, P, 2), { tone: "hi", crease: "lo", lit: true }));
  out.push(S(k.slabOf({ x: x - 0.9, y: TAPE_Y - 1, w: 1.8, d: 2, r: 0.3 }, BLADE_REST + 14, 58 - BLADE_REST - 14, P, 2), { tone: "mid", crease: "none" }));
  return out.join("");
}

function takeup() {
  const [x, y] = TAKEUP, out = [];
  out.push(S(k.cylinder(x, y, 12, 0, DECK, P, 40, 0.5), { tone: "mid" }));
  out.push(S(k.cylinder(x, y, 26, DECK, 1.4, P, 64, 0.4), { tone: "mid" }));
  out.push(S(k.cylinder(x, y, TAKEUP_R, DECK + 1.4, TAPE_Z0 + TAPE_H - DECK, P, 56), { tone: "mid", crease: "lo" }));
  out.push(L([20, 22.5].map((r) => k.ring(x, y, r, DECK + 1.4, P, 56)).join(""), { tone: "faint" }));
  out.push(S(k.cylinder(x, y, 6, TAPE_Z0 + TAPE_H + 1.4, 2, P, 28), { tone: "mid" }));
  out.push(D([at([x, y, TAPE_Z0 + TAPE_H + 3.4])], { size: 0.5 }));
  return out.join("");
}

function dialBody() {
  const [x, y] = DIAL, out = [];
  const foot = { x: x - 9, y: y - 9, w: 18, d: 18, r: 3 };
  out.push(S(k.slabOf(foot, 0, 5, P, 4, 0.5), { tone: "mid" }));
  out.push(D(k.corners(foot, 3).map(([a, b]) => at([a, b, 5])), { size: 0.45 }));
  out.push(S(k.cylinder(x, y, 3, 5, DIAL_Z - 5, P, 20), { tone: "mid", crease: "none" }));
  out.push(L([20, 36].map((z) => k.sideArc(x, y, 3, z, P, 12)).join(""), { tone: "faint" }));
  out.push(S(k.cylinder(x, y, DIAL_R, DIAL_Z, DIAL_H, P, 72, 0.8), { tone: "hi", crease: "lo" }));
  out.push(L(k.knurl(x, y, DIAL_R, DIAL_TOP - 3.2, DIAL_TOP, 90, P, 0.3), { tone: "lo" }));
  out.push(L(k.ring(x, y, DIAL_R - 2.2, DIAL_TOP, P, 72), { tone: "lo" }));
  const span = (300 / 360) * Math.PI * 2, from = Math.PI - span / 2 + Math.PI / 2;
  const t = k.radialTicks(x, y, DIAL_R - 3, 40, 5, DIAL_TOP, [1.3, 2.8], P, from, span);
  out.push(L(t.minor, { tone: "lo" }), L(t.major, { tone: "mid" }));
  out.push(k.faceTextSvg(k.topMatrix([x, y + 9.5], DIAL_TOP, P, "x"), "k tok / turn", { size: 2.2, tone: "lo", anchor: "middle" }));
  out.push(L(k.ring(x, y, 1.6, DIAL_TOP, P, 16), { tone: "mid" }));
  return out.join("");
}

function needle(kt) {
  const [x, y] = DIAL, span = (300 / 360) * Math.PI * 2, from = Math.PI - span / 2 + Math.PI / 2;
  const a = from + span * Math.min(kt / FULL, 1);
  const tip = [x + Math.cos(a) * (DIAL_R - 4), y + Math.sin(a) * (DIAL_R - 4)];
  const tail = [x - Math.cos(a) * 3.4, y - Math.sin(a) * 3.4];
  return `<path class="iso-line" data-tone="lit" data-free="start" d="${k.lineOnTop(tail, tip, DIAL_TOP + 0.2, P)}" style="stroke-width:1.2"/>`;
}

function clipStand() {
  const [x, y] = CLIP, out = [];
  const foot = { x: x - 14, y: y - 7, w: 28, d: 14, r: 2.5 };
  out.push(S(k.slabOf(foot, 0, 4, P, 4, 0.5), { tone: "mid" }));
  out.push(D([at([x - 10, y, 4]), at([x + 10, y, 4])], { size: 0.45 }));
  out.push(S(k.slabOf({ x: x - 12, y: y - 2, w: 24, d: 4, r: 1 }, 4, 6, P, 3, 0.4), { tone: "mid" }));
  out.push(L(k.coil([x - 8, y, 10], [x + 8, y, 10], [x, y, 10], 1.6, 6, "x", P), { tone: "lo" }));
  return out.join("");
}

function card() {
  // the checkpoint card standing in the clip: thin slab, rule lines like a filled form
  const [x, y] = CLIP, out = [];
  out.push(S(k.slabOf({ x: x - 11, y: y - 0.6, w: 22, d: 1.2, r: 0.2 }, 8, 34, P, 1), { tone: "hi", crease: "lo", lit: true }));
  const face = y + 0.6;
  const rows = [36, 31, 27, 23, 19, 15];
  out.push(rows.map((z, i) => `<path class="iso-line" data-tone="${i ? "lo" : "mid"}" data-free="both" d="M${at([x - 8, face, z]).join(" ")}L${at([x + 8 - (i % 3) * 4, face, z]).join(" ")}"/>`).join(""));
  return out.join("");
}

// ---- assemble with CSS keyframes ---------------------------------------------------------
const pct = (f) => `${(f * 100).toFixed(2)}%`;
let css = "";
const showBetween = (name, a, b) => {
  // visible from a to b (fractions), hidden otherwise; hard switches
  const e = 0.001;
  const frames = [];
  if (a > 0) frames.push(`0%,${pct(a - e)}{opacity:0}`);
  frames.push(`${pct(a)},${pct(b - e)}{opacity:1}`);
  if (b < 1) frames.push(`${pct(b)},100%{opacity:0}`);
  css += `@keyframes ${name}{${frames.join("")}}.${name}{animation:${name} ${LOOP}s infinite}`;
};

const stateWindows = STATES.map((s, i) => (s.cut ? [RESET_AT, 1] : [i * STEP, i === TURNS.length - 1 ? RESET_AT : (i + 1) * STEP]));
STATES.forEach((s, i) => showBetween(`t-s${i}`, ...stateWindows[i]));
showBetween("t-card", RESET_AT, 1);

// blade drop: rest -> down through the tape at CUT_AT -> back up
const [bdx, bdy] = shift([0, 0, BLADE_DROP]);
css += `@keyframes t-blade{0%,${pct(CUT_AT)}{transform:translate(0,0)}${pct(CUT_AT + 0.025)}{transform:translate(${bdx}px,${bdy}px)}${pct(CUT_AT + 0.05)},100%{transform:translate(0,0)}}`;
css += `.t-blade{animation:t-blade ${LOOP}s infinite cubic-bezier(.5,0,.2,1)}`;
// lamp blink at each turn start
const blinks = TURNS.map((_, i) => `${pct(i * STEP)}{opacity:1}${pct(i * STEP + 0.03)}{opacity:.25}`).join("");
css += `@keyframes t-lamp{0%{opacity:.25}${blinks}${pct(RESET_AT)}{opacity:1}${pct(RESET_AT + 0.03)},100%{opacity:.25}}.t-lamp{animation:t-lamp ${LOOP}s infinite}`;
// card snaps in: slides down into the clip
const [cdx, cdy] = shift([0, 0, 18]);
css += `@keyframes t-snap{0%,${pct(RESET_AT)}{transform:translate(${cdx}px,${cdy}px)}${pct(RESET_AT + 0.03)},100%{transform:translate(0,0)}}.t-snap{animation:t-snap ${LOOP}s infinite cubic-bezier(.3,1.4,.5,1)}`;
css += `@media (prefers-reduced-motion:reduce){[class^="t-"],.t-snap,.t-blade{animation:none!important}.t-s${STATES.length - 1},.t-card{opacity:1}[class^="t-s"]:not(.t-s${STATES.length - 1}){opacity:0}}`;

const states = (fn) => STATES.map((s, i) => `<g class="t-s${i}">${fn(s, i)}</g>`).join("");

// painter's order: far -> near
const parts = [
  { at: CLIP, svg: () => clipStand() + `<g class="t-card"><g class="t-snap">${card()}</g></g>` },
  { at: DIAL, svg: () => dialBody() + states((s) => needle(s.k)) },
  { at: TAKEUP, svg: takeup },
  { at: REEL, svg: () => reelBase() + states((s) => tapeFrom(s.r) + reelTop(s.r)) },
  { at: [CUTTER_X, TAPE_Y - 13], svg: () => cutterFrame("back") },
  { at: ROLLER, svg: roller },
  { at: [10, TAPE_Y + 0.6], svg: deckTape },
  { at: [HEAD.x + HEAD.w / 2, HEAD.y + HEAD.d / 2], svg: head },
  { at: [CUTTER_X, TAPE_Y + 2], svg: () => `<g class="t-blade">${blade()}</g>` },
  { at: [CUTTER_X, TAPE_Y + 13], svg: () => cutterFrame("front") },
].sort((a, b) => depth(a.at) - depth(b.at));

// card frame drawn in the SVG itself (GitHub can't render the HTML plate)
const mono = `font-family:ui-monospace,'SF Mono',Menlo,Consolas,monospace;font-size:11px;letter-spacing:.04em`;
const corner = (x, y, anchor, text, cls = "") => `<text x="${x}" y="${y}" text-anchor="${anchor}" class="${cls}" style="${mono};fill:var(--anatomy-muted)">${text}</text>`;
const readouts = states((s, i) =>
  corner(WIDTH - 22, HEIGHT - 20, "end", s.cut ? `checkpoint → /clear · next turn re-reads ${s.k}k` : `turn ${i + 1} · re-reads ${s.k}k tokens`));
const frame = [
  `<rect x="0.5" y="0.5" width="${WIDTH - 1}" height="${HEIGHT - 1}" style="fill:var(--anatomy-card);stroke:var(--anatomy-mid);stroke-width:1"/>`,
  corner(22, 30, "start", "Fig 1"),
  corner(WIDTH - 22, 30, "end", "Terse · the context reel"),
  corner(22, HEIGHT - 20, "start", "every turn re-reads the whole reel"),
  readouts,
];

for (const theme of ["dark", "light"]) {
  const svg = k.figureSvg({
    width: WIDTH, height: HEIGHT, standalone: theme,
    label: "A tape-reel machine. The reel of tape is the conversation context; it grows one layer per turn and the read head re-reads the whole reel every turn, so the dial (tokens re-read per turn) climbs. At the threshold a cutter drops, a checkpoint card snaps into a clip, and the next session starts from a thin reel.",
    body: [`<style>${css}</style>`, ...frame, `<g transform="translate(0 36)">`, plate(), ...parts.map((p) => p.svg()), `</g>`],
  });
  writeFileSync(join(HERE, `hero-${theme}.svg`), svg);
  console.log("wrote", `hero-${theme}.svg`, (svg.length / 1024).toFixed(0) + " KB");
}
