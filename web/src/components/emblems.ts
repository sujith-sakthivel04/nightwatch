/**
 * The five emblems on the Decisions pathway, drawn in code on the station pads (no images, no 3D library): an optical prism with a
 * scanning beam (detect), an extruded coordinate reticle that locks onto a fault node (localize), a dual-waveform phase comparator
 * (predict), twin interlocking chrome gears (replay) and a glass-and-chrome hourglass (decide). Each is drawn in design units (the
 * platform top is 60 units from its centre to its corner) around the pad centre, so the caller only translates and scales.
 * `ph` is that emblem's own clock (it only advances while the emblem is awake), `st` the run's state for the step, and `o` the
 * hourglass flip and the pulse. Everything here is decoration over the real state: it carries no measured figures.
 */
type St = "todo" | "now" | "done";
const TAU = Math.PI * 2;
const GREEN = "#10b981";
const AMBER = "#f5a524";
const smooth = (x: number) => x * x * (3 - 2 * x);

function chrome(g: CanvasRenderingContext2D, x0: number, x1: number) {
  const l = g.createLinearGradient(x0, 0, x1, 0);
  l.addColorStop(0, "#f6f7f9");
  l.addColorStop(0.35, "#b9bfc8");
  l.addColorStop(0.55, "#eef0f3");
  l.addColorStop(1, "#8d949f");
  return l;
}

function poly(g: CanvasRenderingContext2D, pts: [number, number][]) {
  g.beginPath();
  pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.closePath();
}

function shadow(g: CanvasRenderingContext2D, rx: number, x = 0) {
  g.fillStyle = "rgba(20,26,36,.16)";
  g.beginPath();
  g.ellipse(x, 2, rx, rx * 0.38, 0, 0, TAU);
  g.fill();
}

/** 1. detect: a glass prism on the pad. A beam sweeps in from the left; the prism splits it into three rays. */
function prism(g: CanvasRenderingContext2D, st: St, ph: number, a: number) {
  shadow(g, 26, 4);
  const sweep = st === "now" || a > 0.05 ? Math.sin(ph * 1.7) * 7 * Math.max(a, st === "now" ? 1 : 0) : 0;
  const by = -12 + sweep;
  const live = st !== "todo";
  // incoming beam (behind the glass)
  const bg = g.createLinearGradient(-48, 0, -8, 0);
  bg.addColorStop(0, "rgba(255,255,255,0)");
  bg.addColorStop(1, live ? "rgba(245,165,36,.95)" : "rgba(141,148,159,.6)");
  g.strokeStyle = bg;
  g.lineWidth = 2.2;
  g.lineCap = "round";
  g.beginPath();
  g.moveTo(-48, by - sweep * 0.2);
  g.lineTo(-8, -12);
  g.stroke();
  if (live) {
    const f = (ph * 0.9) % 1;
    g.fillStyle = "#fff";
    g.beginPath();
    g.arc(-48 + 40 * f, by - sweep * 0.2 + (-12 - by + sweep * 0.2) * f, 2, 0, TAU);
    g.fill();
  }
  // the prism: an extruded triangle (front face, shaded slope faces)
  const A: [number, number] = [-15, 0];
  const B: [number, number] = [15, 0];
  const C: [number, number] = [0, -30];
  const dx = 11;
  const dy = -6;
  poly(g, [A, C, [C[0] + dx, C[1] + dy], [B[0] + dx, B[1] + dy], B]);
  const side = g.createLinearGradient(-15, 0, 26, 0);
  side.addColorStop(0, "#cfd4db");
  side.addColorStop(1, "#7f8691");
  g.fillStyle = side;
  g.fill();
  poly(g, [C, B, [B[0] + dx, B[1] + dy], [C[0] + dx, C[1] + dy]]);
  g.fillStyle = "rgba(120,128,140,.55)";
  g.fill();
  poly(g, [A, B, C]);
  const fg = g.createLinearGradient(-15, -30, 15, 0);
  fg.addColorStop(0, "rgba(255,255,255,.96)");
  fg.addColorStop(0.55, "rgba(222,230,240,.86)");
  fg.addColorStop(1, "rgba(190,204,222,.8)");
  g.fillStyle = fg;
  g.fill();
  g.strokeStyle = "#111827";
  g.lineWidth = 1;
  g.stroke();
  g.strokeStyle = "rgba(255,255,255,.95)";
  g.lineWidth = 1.4;
  g.beginPath();
  g.moveTo(-11, -3);
  g.lineTo(-1, -24);
  g.stroke();
  // three rays leave the far face: warm, white, cool
  const spread = live ? 1 : 0.35;
  const wob = st === "now" ? Math.sin(ph * 1.7) * 2.5 : 0;
  (
    [
      ["rgba(245,165,36,.9)", -13],
      ["rgba(255,255,255,.95)", 0],
      ["rgba(100,150,200,.8)", 14],
    ] as const
  ).forEach(([col, ang], j) => {
    g.strokeStyle = col;
    g.lineWidth = 1.6;
    g.beginPath();
    g.moveTo(11, -14);
    const r = ((ang + wob * (j - 1)) * Math.PI) / 180;
    g.lineTo(11 + Math.cos(r) * 36 * spread, -14 + Math.sin(r) * 36 * spread * 0.6);
    g.stroke();
  });
}

/** 2. localize: a ring reticle with extruded crosshair bars hunts across the pad, then locks onto a fault node. */
function reticle(g: CanvasRenderingContext2D, st: St, ph: number) {
  const N: [number, number] = [11, -2];
  const lock = st === "done" ? 1 : st === "todo" ? 0.15 : smooth(0.5 + 0.5 * Math.sin(ph * 1.1 - 1));
  const hunt = st === "done" ? 0 : st === "todo" ? 0.6 : 1;
  const wx = Math.cos(ph * 0.9) * 22 * hunt * (1 - lock);
  const wy = Math.sin(ph * 1.3) * 9 * hunt * (1 - lock);
  const cx = N[0] + wx - (st === "todo" ? 15 : 0);
  const cy = N[1] + wy;
  // coordinate lines through the reticle, along the pad's two axes
  g.strokeStyle = "rgba(71,85,105,.35)";
  g.lineWidth = 0.8;
  g.setLineDash([2, 3]);
  g.beginPath();
  g.moveTo(cx - 36, cy - 18);
  g.lineTo(cx + 36, cy + 18);
  g.moveTo(cx - 36, cy + 18);
  g.lineTo(cx + 36, cy - 18);
  g.stroke();
  g.setLineDash([]);
  // the fault node: a brick sphere with a hot rim once the reticle has it
  const nr = g.createRadialGradient(N[0] - 2, N[1] - 4, 0.5, N[0], N[1] - 2, 7);
  nr.addColorStop(0, "#f3a79c");
  nr.addColorStop(0.5, "#c75a4b");
  nr.addColorStop(1, "#7a261c");
  shadow(g, 7, N[0]);
  g.fillStyle = nr;
  g.beginPath();
  g.arc(N[0], N[1] - 5, 6.2, 0, TAU);
  g.fill();
  if (lock > 0.85 && st !== "todo") {
    g.strokeStyle = `rgba(245,165,36,${0.35 + 0.3 * Math.sin(ph * 4)})`;
    g.lineWidth = 3;
    g.beginPath();
    g.arc(N[0], N[1] - 5, 9.5, 0, TAU);
    g.stroke();
  }
  // the extruded reticle: a dark underside, then the chrome ring and bars on top
  const ring = (dy: number, w: number, col: string | CanvasGradient) => {
    g.strokeStyle = col;
    g.lineWidth = w;
    g.beginPath();
    g.ellipse(cx, cy + dy, 17, 8.5, 0, 0, TAU);
    g.stroke();
    for (const s of [-1, 1]) {
      g.beginPath();
      g.moveTo(cx + s * 12, cy + dy);
      g.lineTo(cx + s * 24, cy + dy);
      g.moveTo(cx, cy + dy + s * 6);
      g.lineTo(cx, cy + dy + s * 12);
      g.stroke();
    }
  };
  g.lineCap = "butt";
  ring(4, 3.4, "#59616d");
  ring(2, 3.4, "#59616d");
  ring(0, 3.4, chrome(g, cx - 24, cx + 24));
  ring(-0.6, 1, "rgba(255,255,255,.95)");
  g.lineCap = "round";
}

/** 3. predict: a standing glass panel with two waveforms. Their phase gap closes (the arcs close in with it) and they merge. */
function comparator(g: CanvasRenderingContext2D, st: St, ph: number) {
  shadow(g, 30);
  const delta = st === "done" ? 0 : st === "todo" ? 1.9 : Math.PI * (0.5 + 0.5 * Math.cos(ph * 0.75));
  const conv = 1 - delta / Math.PI;
  g.save();
  g.translate(0, -22);
  g.transform(1, -0.5, 0, 1, 0, 0); // the panel faces right: its x axis rises along the iso diagonal
  g.fillStyle = "#8d949f"; // the slab's thickness
  g.fillRect(-27 + 6, -17, 54, 34);
  g.fillStyle = chrome(g, -27, 27);
  g.fillRect(-29, -19, 58, 38);
  const pg = g.createLinearGradient(-27, -17, 27, 17);
  pg.addColorStop(0, "#ffffff");
  pg.addColorStop(1, "#e6eaf0");
  g.fillStyle = pg;
  g.fillRect(-26, -16, 52, 32);
  g.strokeStyle = "rgba(100,116,139,.2)";
  g.lineWidth = 0.6;
  g.beginPath();
  for (let x = -18; x <= 18; x += 12) {
    g.moveTo(x, -16);
    g.lineTo(x, 16);
  }
  g.moveTo(-26, 0);
  g.lineTo(26, 0);
  g.stroke();
  const wave = (off: number, col: string, w: number) => {
    g.strokeStyle = col;
    g.lineWidth = w;
    g.beginPath();
    for (let x = -24; x <= 24; x += 2) {
      const y = Math.sin(x * 0.24 + ph * 1.6 + off) * 8 * (0.55 + 0.45 * Math.sin(x * 0.05 + 1));
      if (x === -24) g.moveTo(x, y);
      else g.lineTo(x, y);
    }
    g.stroke();
  };
  if (conv > 0.93 && st !== "todo") {
    wave(0, st === "done" ? GREEN : "#111827", 2.2);
  } else {
    wave(0, "#475569", 1.7);
    wave(delta, AMBER, 1.7);
  }
  g.restore();
  // converging signal arcs either side of the panel
  g.strokeStyle = st === "done" ? GREEN : `rgba(71,85,105,${0.35 + conv * 0.4})`;
  g.lineWidth = 1.4;
  for (const s of [-1, 1]) {
    for (let r = 0; r < 2; r++) {
      const gap = 40 - conv * 9 + r * 6;
      g.beginPath();
      g.arc(s * (gap * 0.5 + 4), -22, 7 + r * 4, s > 0 ? -0.95 : Math.PI - 0.95, s > 0 ? 0.95 : Math.PI + 0.95);
      g.stroke();
    }
  }
}

/** 4. replay: two brushed-chrome gears lie on the pad and mesh. They turn while the step runs. */
function gears(g: CanvasRenderingContext2D, st: St, ph: number) {
  const n = 9;
  const R = 15.5;
  const rot = ph * 0.9;
  const gear = (cx: number, cy: number, th: number, tone: number) => {
    const path = () => {
      g.beginPath();
      for (let j = 0; j < n * 4; j++) {
        const ang = (j / (n * 4)) * TAU + th;
        const r = j % 4 < 2 ? R : R * 0.8;
        const x = cx + Math.cos(ang) * r;
        const y = cy + Math.sin(ang) * r * 0.5;
        if (j) g.lineTo(x, y);
        else g.moveTo(x, y);
      }
      g.closePath();
    };
    g.fillStyle = tone ? "#6c737e" : "#7a818c";
    for (let d = 5; d > 0; d -= 1) {
      g.save();
      g.translate(0, d);
      path();
      g.fill();
      g.restore();
    }
    path();
    const tg = g.createRadialGradient(cx - 5, cy - 3, 1, cx, cy, R);
    tg.addColorStop(0, "#fbfbfc");
    tg.addColorStop(0.55, "#c9ced6");
    tg.addColorStop(1, "#9aa1ab");
    g.fillStyle = tg;
    g.fill();
    g.strokeStyle = "rgba(60,68,80,.7)";
    g.lineWidth = 0.7;
    g.stroke();
    // brushed rings, the hub and the axle hole
    g.strokeStyle = "rgba(255,255,255,.7)";
    g.lineWidth = 0.8;
    g.beginPath();
    g.ellipse(cx, cy, R * 0.56, R * 0.28, 0, 0, TAU);
    g.stroke();
    g.fillStyle = "#3b4148";
    g.beginPath();
    g.ellipse(cx, cy, 3.4, 1.7, 0, 0, TAU);
    g.fill();
    // a mark on the rim so the turning reads
    const ma = th + 0.1;
    g.fillStyle = st === "now" ? AMBER : "#59616d";
    g.beginPath();
    g.arc(cx + Math.cos(ma) * R * 0.68, cy + Math.sin(ma) * R * 0.34, 1.5, 0, TAU);
    g.fill();
  };
  shadow(g, 32);
  gear(-14, -3, rot, 0);
  gear(14, -3, -rot + Math.PI / n, 1);
  if (st === "done") {
    g.strokeStyle = GREEN;
    g.lineWidth = 1.4;
    g.beginPath();
    g.ellipse(0, -2, 32, 15, 0, 0, TAU);
    g.stroke();
  }
}

/** 5. decide: a glass hourglass in a chrome frame. Grains fall while the step runs; once the verdict is in, it turns over and seals. */
function hourglass(g: CanvasRenderingContext2D, st: St, ph: number, flip: number) {
  shadow(g, 20);
  const cy = -24;
  const done = st === "done";
  const prog = done ? 1 : st === "todo" ? 0 : (ph * 0.1) % 1;
  g.save();
  g.translate(0, cy);
  g.rotate(smooth(flip) * TAU);
  g.translate(0, -cy);
  const glass = () => {
    g.beginPath();
    g.moveTo(-11, -40);
    g.bezierCurveTo(-11, -31, -2.4, -28, -2, -24);
    g.bezierCurveTo(-2.4, -20, -11, -17, -11, -7);
    g.lineTo(11, -7);
    g.bezierCurveTo(11, -17, 2.4, -20, 2, -24);
    g.bezierCurveTo(2.4, -28, 11, -31, 11, -40);
    g.closePath();
  };
  // frame posts, behind the glass
  g.fillStyle = chrome(g, -15, 15);
  g.fillRect(-14.5, -41, 2.4, 36);
  g.fillRect(12.1, -41, 2.4, 36);
  glass();
  const gg = g.createLinearGradient(-11, 0, 11, 0);
  gg.addColorStop(0, "rgba(255,255,255,.9)");
  gg.addColorStop(0.5, done ? "rgba(188,240,217,.6)" : "rgba(214,224,238,.55)");
  gg.addColorStop(1, done ? "rgba(120,205,170,.7)" : "rgba(170,186,208,.7)");
  g.fillStyle = gg;
  g.fill();
  // sand, clipped to the glass
  g.save();
  glass();
  g.clip();
  const sand = done ? "#10b981" : "#f1b13f";
  const topY = -38 + prog * 14;
  if (prog < 1) {
    g.fillStyle = sand;
    g.beginPath();
    g.moveTo(-12, topY);
    g.lineTo(12, topY);
    g.lineTo(12, -30);
    g.lineTo(2.2, -24);
    g.lineTo(-2.2, -24);
    g.lineTo(-12, -30);
    g.closePath();
    g.fill();
  }
  const pile = prog * 12;
  if (pile > 0.5) {
    g.fillStyle = sand;
    g.beginPath();
    g.moveTo(-12, -7);
    g.quadraticCurveTo(0, -7 - pile * 1.5, 12, -7);
    g.closePath();
    g.fill();
  }
  g.restore();
  if (st === "now" && prog < 0.98) {
    // luminous grains falling through the neck
    for (let j = 0; j < 5; j++) {
      const f = (ph * 1.6 + j / 5) % 1;
      const y = -26 + f * (19 - pile * 1.3);
      g.fillStyle = `rgba(255,236,170,${0.95 - f * 0.4})`;
      g.beginPath();
      g.arc(Math.sin(j * 5 + ph) * 0.5, y, 1.1, 0, TAU);
      g.fill();
    }
    g.strokeStyle = "rgba(245,177,63,.4)";
    g.lineWidth = 0.9;
    g.beginPath();
    g.moveTo(0, -24);
    g.lineTo(0, -7 - pile * 1.3);
    g.stroke();
  }
  glass();
  g.strokeStyle = done ? GREEN : "rgba(71,85,105,.85)";
  g.lineWidth = 1;
  g.stroke();
  g.strokeStyle = "rgba(255,255,255,.95)"; // a specular streak down the left bulb
  g.lineWidth = 1.3;
  g.beginPath();
  g.moveTo(-8, -37);
  g.bezierCurveTo(-8.5, -31, -3, -29, -3.4, -26);
  g.stroke();
  // chrome caps: a lower plate and an upper plate, each an extruded ellipse
  for (const y of [-41, -6]) {
    g.fillStyle = "#7a818c";
    g.beginPath();
    g.ellipse(0, y + 2.4, 15, 5.2, 0, 0, TAU);
    g.fill();
    g.fillStyle = chrome(g, -15, 15);
    g.beginPath();
    g.ellipse(0, y, 15, 5.2, 0, 0, TAU);
    g.fill();
    g.strokeStyle = done ? GREEN : "rgba(60,68,80,.7)";
    g.lineWidth = 0.8;
    g.stroke();
  }
  g.restore();
}

export function drawEmblem(g: CanvasRenderingContext2D, i: number, st: St, ph: number, a: number, flip: number) {
  g.lineCap = "round";
  g.lineJoin = "round";
  if (i === 0) prism(g, st, ph, a);
  else if (i === 1) reticle(g, st, ph);
  else if (i === 2) comparator(g, st, ph);
  else if (i === 3) gears(g, st, ph);
  else hourglass(g, st, ph, flip);
}
