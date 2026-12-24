// BlockRooms3DModal — an academic block's rooms in 3D (Mech & EEE, CSE). Two ways in: a room card's "3D View" in
// the twin's Floor Plan Layout opens that room; the "3D Floor Plan" button opens a floor-by-floor plan around the
// courtyard where every room can be clicked to go inside. Room data and sources live in mechEeeRooms.js and
// cseRooms.js; each room's facts say where they come from.
import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { X, ArrowLeft, Layers, Cog, Zap, Building2, Monitor } from 'lucide-react';
import { mat, tileTexture, labelSprite, box, cyl, createViewer } from './interiorKit.js';
import { FLOORS, SOURCE_LABEL } from './blockRooms.js';
import { MECH_EEE } from './mechEeeRooms.js';
import { CSE } from './cseRooms.js';

const BLOCKS = { mecheee: MECH_EEE, cse: CSE };

const roomSize = (area) => {
  const w = Math.min(26, Math.max(6, Math.sqrt(area * 1.45)));
  return [w, Math.min(18, Math.max(5, area / w))];
};

// ── Palette ───────────────────────────────────────────────────────────────────
function palette(dept) {
  return {
    wall: mat(dept === 'eee' ? 0xd9e7f2 : dept === 'cse' ? 0xf1f3f6 : 0xefeadf, { roughness: 0.95 }),
    floor: mat(0xffffff, { map: tileTexture('#d8d6cf', '#c2beb3'), roughness: 0.55 }),
    wood: mat(0x6b4426, { roughness: 0.7 }),
    woodLight: mat(0xa77b4f, { roughness: 0.7 }),
    laminate: mat(0xe9e2d0, { roughness: 0.6 }),
    steel: mat(0xb8bec6, { roughness: 0.35, metalness: 0.75 }),
    steelGrey: mat(0x8b939c, { roughness: 0.5, metalness: 0.4 }),
    dark: mat(0x1f2328, { roughness: 0.5, metalness: 0.4 }),
    machine: mat(0x5f7f6e, { roughness: 0.6, metalness: 0.3 }),
    machineBlue: mat(0x2f6fae, { roughness: 0.55, metalness: 0.2 }),
    red: mat(0xc0392b, { roughness: 0.6 }),
    yellow: mat(0xf2c12e, { roughness: 0.5 }),
    green: mat(0x3d7a4f, { roughness: 0.6, metalness: 0.2 }),
    white: mat(0xf5f5f2),
    glass: mat(0xbfd8ea, { transparent: true, opacity: 0.3, roughness: 0.1 }),
    screen: new THREE.MeshBasicMaterial({ color: 0x5aa7e8 }),
    screenGreen: new THREE.MeshBasicMaterial({ color: 0x48d17a }),
    curtain: mat(0x7a3b26, { roughness: 1 }),
    sky: new THREE.MeshBasicMaterial({ color: 0xdcecf7 }),
    chairRed: mat(0xb3262c, { roughness: 0.7 }),
    chairBlue: mat(0x2c4fa3, { roughness: 0.7 }),
    deskRed: mat(0xc8322f, { roughness: 0.5 }),
    navy: mat(0x1e2f5c, { roughness: 0.7 }),
    peach: mat(0xf2b38f, { roughness: 0.9 }),
    accentBlue: mat(0x3f6fb5, { roughness: 0.9 }),
    beige: mat(0xd9c3a0, { roughness: 0.8 }),
  };
}

// ── Generic room pieces ───────────────────────────────────────────────────────
function shell(g, P, Wd, D, H = 3.4) {
  const f = box(g, Wd, 0.1, D, P.floor, 0, -0.05, 0);
  f.material.map.repeat.set(Wd / 1.2, D / 1.2);
  box(g, Wd + 0.24, H, 0.12, P.wall, 0, H / 2, -D / 2 - 0.06);
  box(g, 0.12, H, D, P.wall, -Wd / 2 - 0.06, H / 2, 0);
  box(g, 0.12, H, D, P.wall, Wd / 2 + 0.06, H / 2, 0);
}
/** Windows with grills and brown curtains along the right wall. */
function rightWindows(g, P, Wd, D, n) {
  for (let i = 0; i < n; i++) {
    const z = -D / 2 + (i + 0.5) * (D / n), x = Wd / 2 - 0.01;
    box(g, 0.02, 1.4, 1.6, P.sky, x, 1.75, z);
    for (let k = 1; k < 6; k++) box(g, 0.03, 1.4, 0.02, P.dark, x - 0.03, 1.75, z - 0.8 + k * 0.27);
    box(g, 0.06, 1.7, 0.35, P.curtain, x - 0.08, 1.7, z - 0.95);
    box(g, 0.06, 1.7, 0.35, P.curtain, x - 0.08, 1.7, z + 0.95);
  }
}
function backBoard(g, P, D, x = 0, w = 3.6) {
  box(g, w, 1.2, 0.05, P.white, x, 1.6, -D / 2 + 0.04);
  box(g, w + 0.1, 0.06, 0.1, P.steelGrey, x, 0.97, -D / 2 + 0.08);
}
function tubeLights(g, P, Wd, D) {
  const t = new THREE.MeshBasicMaterial({ color: 0xfffdf3 });
  for (let x = -Wd / 2 + 2; x < Wd / 2 - 1; x += 4) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.05, 0.06), t);
    m.position.set(x, 3.0, -D / 2 + 0.08); g.add(m);
  }
}
let labelScale = 1;   // set per room so labels stay readable in big halls
function signLabel(g, text, x, y, z, size = 0.32) {
  const s = labelSprite(text, { size: size * labelScale }); s.position.set(x, y + (labelScale - 1) * 0.4, z); g.add(s); return s;
}
function chair(g, P, x, z, rotY = 0, seat = P.chairRed) {
  const c = new THREE.Group();
  box(c, 0.45, 0.06, 0.45, seat, 0, 0.46, 0);
  box(c, 0.45, 0.5, 0.06, seat, 0, 0.75, 0.2);
  [[-0.2, -0.2], [0.2, -0.2], [-0.2, 0.2], [0.2, 0.2]].forEach(([a, b]) => box(c, 0.03, 0.45, 0.03, P.dark, a, 0.225, b));
  c.position.set(x, 0, z); c.rotation.y = rotY; g.add(c);
}
function desk(g, P, x, z, w = 1.2, d = 0.6, top = P.laminate) {
  box(g, w, 0.05, d, top, x, 0.75, z);
  box(g, 0.05, 0.73, d, P.steelGrey, x - w / 2 + 0.05, 0.37, z);
  box(g, 0.05, 0.73, d, P.steelGrey, x + w / 2 - 0.05, 0.37, z);
}
function monitor(g, P, x, z, rotY = 0) {
  const m = new THREE.Group();
  box(m, 0.55, 0.34, 0.04, P.dark, 0, 1.05, 0);
  const sc = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.29, 0.01), P.screen); sc.position.set(0, 1.05, 0.025); m.add(sc);
  box(m, 0.06, 0.18, 0.06, P.dark, 0, 0.86, -0.02);
  m.position.set(x, 0, z); m.rotation.y = rotY; g.add(m);
}
function cabinet(g, P, x, z, w = 0.9, h = 1.9, d = 0.45, material = P.steelGrey, rotY = 0) {
  const c = new THREE.Group();
  box(c, w, h, d, material, 0, h / 2, 0);
  box(c, 0.01, h - 0.1, 0.01, P.dark, 0, h / 2, d / 2 + 0.005);
  c.position.set(x, 0, z); c.rotation.y = rotY; g.add(c);
}
function workbench(g, P, x, z, w = 2.4, d = 0.9, top = P.wood) {
  box(g, w, 0.08, d, top, x, 0.86, z);
  [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(([a, b]) => box(g, 0.08, 0.82, 0.08, P.steelGrey, x + a * (w / 2 - 0.1), 0.41, z + b * (d / 2 - 0.1)));
}
function rollerShutter(g, P, D, x, w = 4) {
  const m = mat(0x9aa1a8, { roughness: 0.6, metalness: 0.5 });
  for (let i = 0; i < 14; i++) box(g, w, 0.17, 0.04, m, x, 0.1 + i * 0.2, -D / 2 + 0.05);
}

// ── Equipment ─────────────────────────────────────────────────────────────────
/** Build `fn` at the origin of a sub-group, then scale and place it (big lab machinery). */
function scaled(g, k, x, z, fn) {
  const sub = new THREE.Group();
  fn(sub);
  sub.traverse((o) => { if (o.isSprite) o.scale.divideScalar(k); });   // labels keep their size
  sub.scale.setScalar(k); sub.position.set(x, 0, z);
  g.add(sub);
}
function lathe(g, P, x, z, rotY = 0) {
  const l = new THREE.Group();
  box(l, 0.5, 0.75, 0.55, P.machine, -0.85, 0.375, 0); box(l, 0.5, 0.75, 0.55, P.machine, 0.85, 0.375, 0);
  box(l, 2.2, 0.18, 0.45, P.machine, 0, 0.84, 0);
  box(l, 0.55, 0.55, 0.5, P.machine, -0.8, 1.2, 0);
  cyl(l, 0.16, 0.16, 0.12, P.steel, -0.48, 1.12, 0).rotation.z = Math.PI / 2;
  box(l, 0.25, 0.3, 0.3, P.machine, 0.85, 1.08, 0);
  box(l, 0.3, 0.12, 0.35, P.steelGrey, 0.1, 1.0, 0.05);
  l.position.set(x, 0, z); l.rotation.y = rotY; g.add(l);
}
function millingMachine(g, P, x, z, rotY = 0) {
  const m = new THREE.Group();
  box(m, 0.7, 1.7, 0.7, P.machine, 0, 0.85, -0.25);
  box(m, 1.2, 0.12, 0.45, P.steelGrey, 0, 0.95, 0.35);
  box(m, 0.5, 0.6, 0.5, P.machine, 0, 1.6, 0.25);
  cyl(m, 0.05, 0.05, 0.3, P.steel, 0, 1.2, 0.35);
  m.position.set(x, 0, z); m.rotation.y = rotY; g.add(m);
}
function drillPress(g, P, x, z) {
  box(g, 0.5, 0.08, 0.5, P.machine, x, 0.04, z);
  cyl(g, 0.05, 0.05, 1.7, P.steel, x, 0.85, z - 0.15);
  box(g, 0.35, 0.3, 0.45, P.machine, x, 1.6, z);
  box(g, 0.35, 0.04, 0.35, P.steelGrey, x, 0.85, z + 0.05);
}
function engineRig(g, P, x, z, label) {
  box(g, 2.2, 0.4, 0.9, P.dark, x, 0.2, z);
  box(g, 0.9, 0.7, 0.7, P.machineBlue, x - 0.4, 0.75, z);
  cyl(g, 0.38, 0.38, 0.12, P.steel, x + 0.35, 0.8, z).rotation.x = Math.PI / 2;
  box(g, 0.6, 1.1, 0.25, P.white, x + 0.9, 0.95, z - 0.25);
  for (let i = 0; i < 3; i++) { const d = cyl(g, 0.07, 0.07, 0.02, P.dark, x + 0.78 + (i % 2) * 0.22, 1.2 - Math.floor(i / 2) * 0.25, z - 0.12); d.rotation.x = Math.PI / 2; }
  if (label) signLabel(g, label, x, 2.1, z, 0.3);
}
function boilerTank(g, P, x, z) {
  const t = cyl(g, 0.75, 0.75, 3.6, P.green, x, 1.15, z, 24); t.rotation.z = Math.PI / 2;
  [-1.2, 1.2].forEach((dx) => box(g, 0.3, 0.4, 1.3, P.dark, x + dx, 0.2, z));
  cyl(g, 0.12, 0.12, 1.6, P.steelGrey, x + 1.0, 2.4, z);
  signLabel(g, 'Oil-fired steam boiler', x, 2.9, z, 0.32);
}
function turbineRig(g, P, x, z, name) {
  box(g, 1.6, 0.6, 1.0, P.machineBlue, x, 0.3, z + 0.4);
  const c = cyl(g, 0.55, 0.55, 0.35, P.steelGrey, x, 1.05, z - 0.1, 24); c.rotation.x = Math.PI / 2;
  const p = cyl(g, 0.09, 0.09, 1.8, P.machineBlue, x - 0.9, 1.4, z - 0.1); p.rotation.z = Math.PI / 2.6;
  box(g, 0.4, 0.5, 0.1, P.white, x + 0.7, 1.4, z - 0.35);
  signLabel(g, name, x, 2.1, z, 0.3);
}
function microscopeBench(g, P, x, z, n = 6) {
  workbench(g, P, x, z, n * 0.6, 0.7, P.laminate);
  for (let i = 0; i < n; i++) {
    const mx = x - (n * 0.6) / 2 + 0.3 + i * 0.6;
    box(g, 0.18, 0.04, 0.22, P.dark, mx, 0.92, z);
    cyl(g, 0.025, 0.025, 0.3, P.dark, mx, 1.08, z - 0.06);
    const e = cyl(g, 0.03, 0.04, 0.16, P.white, mx, 1.24, z - 0.02); e.rotation.x = -0.5;
  }
}
function computerRows(g, P, Wd, D, rows, perRow) {
  const span = Wd - 3, pitch = span / perRow;
  for (let r = 0; r < rows; r++) {
    const z = -D / 2 + 2.2 + r * ((D - 3.4) / Math.max(1, rows - 1 || 1));
    for (let c = 0; c < perRow; c++) {
      const x = -span / 2 + (c + 0.5) * pitch;
      desk(g, P, x, z, pitch - 0.05, 0.6);
      monitor(g, P, x, z - 0.1);
      chair(g, P, x, z + 0.55, Math.PI);
    }
  }
}
function robotArm(g, P, x, z) {
  cyl(g, 0.35, 0.4, 0.4, P.dark, x, 0.2, z);
  cyl(g, 0.2, 0.25, 0.3, P.yellow, x, 0.55, z);
  const a1 = box(g, 0.18, 0.9, 0.18, P.yellow, x + 0.15, 1.05, z); a1.rotation.z = -0.35;
  const a2 = box(g, 0.14, 0.75, 0.14, P.yellow, x + 0.55, 1.55, z); a2.rotation.z = -1.2;
  box(g, 0.12, 0.2, 0.18, P.dark, x + 0.92, 1.45, z);
  signLabel(g, 'Robot arm', x + 0.3, 2.3, z, 0.28);
}
function cncTrainer(g, P, x, z, name) {
  box(g, 1.5, 0.75, 0.9, P.dark, x, 0.375, z);
  box(g, 1.5, 0.9, 0.9, P.red, x, 1.2, z);
  box(g, 1.1, 0.6, 0.02, P.glass, x, 1.25, z + 0.46);
  box(g, 0.3, 0.4, 0.05, P.dark, x + 0.6, 1.35, z + 0.48);
  signLabel(g, name, x, 2.1, z, 0.28);
}
function utm(g, P, x, z) {
  box(g, 1.4, 0.6, 0.8, P.white, x, 0.3, z);
  cyl(g, 0.09, 0.09, 2.0, P.steel, x - 0.45, 1.6, z); cyl(g, 0.09, 0.09, 2.0, P.steel, x + 0.45, 1.6, z);
  box(g, 1.3, 0.3, 0.6, P.white, x, 1.6, z); box(g, 1.3, 0.25, 0.6, P.white, x, 2.55, z);
  box(g, 0.6, 1.2, 0.5, P.white, x + 1.2, 0.6, z);
  signLabel(g, 'Universal testing machine', x, 3.1, z, 0.3);
}
function gyroscope(g, P, x, z) {
  const fr = mat(0xd02b2b);
  [[-0.35, -0.3], [0.35, -0.3], [-0.35, 0.3], [0.35, 0.3]].forEach(([a, b]) => box(g, 0.03, 0.6, 0.03, fr, x + a, 1.2, z + b));
  box(g, 0.73, 0.03, 0.63, fr, x, 1.5, z);
  const d = cyl(g, 0.17, 0.17, 0.04, P.steel, x, 1.15, z, 24); d.rotation.z = Math.PI / 2;
  box(g, 0.8, 0.06, 0.7, P.machineBlue, x, 0.9, z);
}
function governor(g, P, x, z) {
  cyl(g, 0.03, 0.03, 0.7, P.steel, x, 1.25, z);
  [-1, 1].forEach((s) => { const b = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 8), P.steel); b.position.set(x + s * 0.18, 1.35, z); g.add(b); });
  box(g, 0.5, 0.3, 0.4, P.machineBlue, x, 0.95, z);
}
function truckChassis(g, P, x, z) {
  [-0.45, 0.45].forEach((dz) => box(g, 6.0, 0.22, 0.12, P.dark, x, 0.85, z + dz));
  for (let i = 0; i < 4; i++) box(g, 0.12, 0.18, 0.95, P.dark, x - 2.4 + i * 1.6, 0.85, z);
  [[-2.3, -0.75], [-2.3, 0.75], [1.6, -0.75], [1.6, 0.75], [2.5, -0.75], [2.5, 0.75]].forEach(([a, b]) => {
    const w = cyl(g, 0.5, 0.5, 0.3, mat(0x111111), x + a, 0.5, z + b, 20); w.rotation.x = Math.PI / 2;
  });
  box(g, 1.0, 0.7, 0.8, P.steelGrey, x - 2.0, 1.25, z);
  cyl(g, 0.05, 0.05, 3.5, P.steel, x - 0.1, 0.75, z).rotation.z = Math.PI / 2;
  signLabel(g, 'Truck chassis', x, 2.1, z, 0.36);
}
function motorGenSet(g, P, x, z) {
  box(g, 2.0, 0.5, 0.8, P.dark, x, 0.25, z);
  const m1 = cyl(g, 0.28, 0.28, 0.7, P.machineBlue, x - 0.45, 0.8, z, 20); m1.rotation.z = Math.PI / 2;
  const m2 = cyl(g, 0.28, 0.28, 0.7, P.machine, x + 0.45, 0.8, z, 20); m2.rotation.z = Math.PI / 2;
  box(g, 0.25, 0.65, 0.05, P.white, x + 0.9, 1.25, z - 0.3);
  const dial = cyl(g, 0.09, 0.09, 0.02, P.white, x + 0.9, 1.45, z - 0.27); dial.rotation.x = Math.PI / 2;
}
function meterPanelBench(g, P, x, z, w = 2.4) {
  workbench(g, P, x, z, w, 0.8, P.laminate);
  box(g, w - 0.2, 0.75, 0.06, P.machineBlue, x, 1.35, z - 0.35);
  for (let i = 0; i < 4; i++) { const d = cyl(g, 0.08, 0.08, 0.02, P.white, x - w / 2 + 0.4 + i * ((w - 0.6) / 3), 1.45, z - 0.31); d.rotation.x = Math.PI / 2; }
}
function trainerKitBench(g, P, x, z, n = 4) {
  workbench(g, P, x, z, n * 0.7, 0.75, P.laminate);
  for (let i = 0; i < n; i++) {
    const kx = x - (n * 0.7) / 2 + 0.35 + i * 0.7;
    box(g, 0.55, 0.1, 0.4, P.machineBlue, kx, 0.95, z);
    if (i % 2 === 0) { box(g, 0.32, 0.22, 0.25, P.dark, kx, 1.15, z - 0.12); const sc = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.13, 0.01), P.screenGreen); sc.position.set(kx, 1.16, z + 0.01); g.add(sc); }
  }
}
function patchBoard(g, P, x, z) {
  box(g, 3.2, 1.9, 0.12, mat(0x232a30), x, 1.35, z);
  const cols = [0xe74c3c, 0xf1c40f, 0x2ecc71, 0x3498db, 0xecf0f1];
  for (let i = 0; i < 26; i++) {
    const w = box(g, 0.02, 0.02, 0.02, mat(cols[i % 5]), 0, 0, 0);
    const len = 0.4 + ((i * 37) % 10) / 10;
    w.scale.set(len / 0.02, 1, 1);
    w.position.set(x - 1.3 + ((i * 53) % 26) / 10, 0.6 + ((i * 29) % 15) / 10, z + 0.08);
    w.rotation.z = (((i * 17) % 7) - 3) * 0.18;
  }
  const sign = labelSprite('MVSR · EEE Power Systems', { size: 0.22, bg: 'rgba(192,57,43,0.95)' }); sign.position.set(x, 2.45, z + 0.1); g.add(sign);
}
function meetingTable(g, P, x, z, len = 3.2) {
  box(g, len, 0.06, 1.2, P.laminate, x, 0.76, z);
  box(g, len - 0.4, 0.7, 0.08, P.steelGrey, x, 0.38, z);
  const n = Math.floor(len / 0.8);
  for (let i = 0; i < n; i++) {
    const cx = x - len / 2 + 0.4 + i * (len - 0.8) / Math.max(1, n - 1);
    chair(g, P, cx, z - 0.9, 0, P.beige); chair(g, P, cx, z + 0.9, Math.PI, P.beige);
  }
}
function photoWall(g, P, Wd, D) {
  const fr = mat(0x3b2a1e);
  for (let r = 0; r < 2; r++) for (let c = 0; c < 6; c++) {
    box(g, 0.04, 0.5, 0.7, fr, -Wd / 2 + 0.03, 1.7 + r * 0.65, -D / 2 + 1 + c * 0.85);
    box(g, 0.02, 0.42, 0.62, mat(0xdcd3c2), -Wd / 2 + 0.06, 1.7 + r * 0.65, -D / 2 + 1 + c * 0.85);
  }
  signLabel(g, 'Department photo wall', -Wd / 2 + 0.3, 3.0, -D / 2 + 3.1, 0.26);
}

// ── CSE pieces ────────────────────────────────────────────────────────────────
const LAB_STYLES = {
  partition: { desk: 0xf2f2ef, panel: 0x2f6fae, chair: 0x4b5563 },   // white desks, blue partitions
  green: { desk: 0xf2f2ef, panel: 0x9bd13b, chair: 0x374151 },       // lime-green partitions
  whiteblue: { desk: 0xf7f7f5, panel: null, strip: 0x2f6fae, chair: 0x2c4fa3 },
  wood: { desk: 0xd6b58a, panel: null, chair: 0x2c4fa3 },             // light-wood desks, blue chairs
};
function splitAC(g, P, x, z) {
  box(g, 0.22, 0.3, 0.95, P.white, x, 2.55, z);
  box(g, 0.02, 0.04, 0.85, mat(0xd7dade), x - 0.11, 2.45, z);
}

// ── People: seated students and a standing teacher (simple low-poly figures) ──
const SHIRTS = [0xf4f4f2, 0x9cc3e6, 0x2b3a67, 0x7a1f2b, 0xe9d48a, 0x5a8f6b, 0xd98fa8, 0x8d99ae, 0xc2703d, 0x3f6fb5];
const SKINS = [0x8d5a3b, 0xa86f4c, 0x6e4430, 0xb07d5a, 0x93603f];
const TROUSERS = [0x1f2a44, 0x2d2d2d, 0x4a4f57, 0x3b3328];
const personMats = new Map();
const pmat = (hex) => {      // shared per colour within one scene; disposed with the scene
  if (!personMats.has(hex)) personMats.set(hex, mat(hex, { roughness: 0.85 }));
  return personMats.get(hex);
};

/** A student seated on a bench at (x, zSeat), facing the front of the room (-z). `i` varies the look. */
function seatedStudent(g, x, zSeat, i) {
  const p = new THREE.Group();
  const shirt = pmat(SHIRTS[(i * 7) % SHIRTS.length]), skin = pmat(SKINS[(i * 3) % SKINS.length]);
  const legs = pmat(TROUSERS[(i * 5) % TROUSERS.length]), hair = pmat(0x161210), shoe = pmat(0x222222);
  const longHair = i % 3 === 1;
  box(p, 0.32, 0.13, 0.42, legs, 0, 0.55, -0.2);                 // thighs, under the desk
  box(p, 0.12, 0.46, 0.12, legs, -0.08, 0.25, -0.42); box(p, 0.12, 0.46, 0.12, legs, 0.08, 0.25, -0.42);
  box(p, 0.12, 0.06, 0.2, shoe, -0.08, 0.03, -0.47); box(p, 0.12, 0.06, 0.2, shoe, 0.08, 0.03, -0.47);
  const torso = box(p, 0.36, 0.5, 0.22, shirt, 0, 0.86, 0.02); torso.rotation.x = -0.12;   // leaning in a little
  const arm = (sx) => { const a = box(p, 0.09, 0.09, 0.46, shirt, sx * 0.21, 0.9, -0.17); a.rotation.x = 0.55; };
  arm(-1); arm(1);
  box(p, 0.08, 0.05, 0.1, skin, -0.21, 0.79, -0.38); box(p, 0.08, 0.05, 0.1, skin, 0.21, 0.79, -0.38);   // hands on the desk
  cyl(p, 0.05, 0.05, 0.08, skin, 0, 1.13, 0);
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.11, 14, 12), skin); head.position.set(0, 1.25, -0.01); p.add(head);
  const cap = new THREE.Mesh(new THREE.SphereGeometry(0.117, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.55), hair);
  cap.position.set(0, 1.27, 0.01); p.add(cap);
  if (longHair) box(p, 0.22, 0.32, 0.06, hair, 0, 1.05, 0.1);
  p.position.set(x, 0, zSeat);
  p.traverse((o) => { if (o.isMesh) o.castShadow = true; });
  g.add(p);
}

/** A teacher standing at (x, z), facing the class (+z). */
function standingTeacher(g, x, z) {
  const p = new THREE.Group();
  const shirt = pmat(0xdfe8f5), skin = pmat(SKINS[1]), legs = pmat(0x2d2d2d), hair = pmat(0x161210);
  box(p, 0.13, 0.82, 0.14, legs, -0.09, 0.41, 0); box(p, 0.13, 0.82, 0.14, legs, 0.09, 0.41, 0);
  box(p, 0.4, 0.6, 0.24, shirt, 0, 1.13, 0);
  const la = box(p, 0.1, 0.58, 0.1, shirt, -0.25, 1.12, 0); la.rotation.z = 0.08;
  const ra = box(p, 0.1, 0.5, 0.1, shirt, 0.27, 1.2, 0.12); ra.rotation.x = -0.9;   // pointing towards the board
  cyl(p, 0.05, 0.05, 0.08, skin, 0, 1.47, 0);
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.12, 14, 12), skin); head.position.set(0, 1.6, 0); p.add(head);
  const cap = new THREE.Mesh(new THREE.SphereGeometry(0.127, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.5), hair);
  cap.position.set(0, 1.62, -0.01); p.add(cap);
  p.position.set(x, 0, z);
  p.rotation.y = Math.PI;                // face the class
  p.traverse((o) => { if (o.isMesh) o.castShadow = true; });
  g.add(p);
}

// ── CSE ground-floor labs, modelled on the campus video (18:40–19:35) ────────
// Seen from inside at eye level, the way the video shows them. The front of the lab is the back wall (-z).
const CSE_LAB_LOOKS = {
  // CSG02A: white desks with low aqua partitions, black office chairs, two roll-down screens, white false ceiling
  aqua: { top: 0xf4f5f3, base: 0xe6e9ec, part: 0x7cc9d6, partKind: 'panels', chair: 0x1c1f24, ceiling: 'plain', screens: 2, boards: 0 },
  // long benches with pale lime-green tops on white bases, grey chairs, two screens, charts on the side wall
  green: { top: 0xc8d88f, base: 0xf1f2ef, part: null, partKind: 'none', chair: 0x3c424a, ceiling: 'plain', screens: 2, boards: 0, charts: true },
  // beige wood-laminate desks with raised front panels, padded royal-blue chairs, ceiling fans, grilled windows with blinds
  woodrows: { top: 0xd9bb8e, base: 0xcaa878, part: 0xcfae80, partKind: 'front', chair: 0x2638a8, ceiling: 'grid', fans: true, screens: 0, boards: 1, blinds: true, rack: true },
  // white workstations with tall white partition columns, grey chairs, dark-wood coffered ceiling, projector, three slate boards
  pods: { top: 0xf6f6f4, base: 0xeceef1, part: 0xf2f3f5, partKind: 'columns', chair: 0x6b7280, ceiling: 'coffers', screens: 0, boards: 3, projector: true },
};
const CEIL_H = 3.4;

function officeChair(g, x, z, color) {
  const c = new THREE.Group();
  const seatM = mat(color, { roughness: 0.75 }), dark = mat(0x1a1a1a, { roughness: 0.5, metalness: 0.4 });
  for (let i = 0; i < 5; i++) { const leg = box(c, 0.04, 0.03, 0.3, dark, 0, 0.05, 0); leg.geometry.translate(0, 0, 0.15); leg.rotation.y = (i / 5) * Math.PI * 2; }
  cyl(c, 0.025, 0.025, 0.36, dark, 0, 0.25, 0);
  box(c, 0.48, 0.08, 0.46, seatM, 0, 0.47, 0);
  box(c, 0.44, 0.52, 0.06, seatM, 0, 0.82, 0.23);
  c.position.set(x, 0, z);            // back at +z: the student faces the desk (-z)
  g.add(c);
}

function wideMonitor(g, x, z) {
  const m = new THREE.Group(), black = mat(0x111214, { roughness: 0.4 });
  box(m, 0.6, 0.36, 0.035, black, 0, 1.1, 0);
  const sc = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.32, 0.005), new THREE.MeshBasicMaterial({ color: 0x23324a }));
  sc.position.set(0, 1.1, 0.02); m.add(sc);
  box(m, 0.05, 0.16, 0.05, black, 0, 0.86, -0.02);
  box(m, 0.22, 0.015, 0.16, black, 0, 0.78, 0);
  box(m, 0.44, 0.02, 0.14, mat(0x202225), 0, 0.775, 0.3);   // keyboard
  m.position.set(x, 0, z);
  g.add(m);
}

function labCeiling(g, P, Wd, D, look) {
  const white = mat(0xf7f7f5, { roughness: 0.9 });
  const light = new THREE.MeshBasicMaterial({ color: 0xfdfcf3 });
  const ceil = box(g, Wd, 0.08, D, look.ceiling === 'grid' ? mat(0xffffff, { map: tileTexture('#f4f4f2', '#d9d9d4', 6), roughness: 0.9 }) : white, 0, CEIL_H, 0);
  ceil.castShadow = false; ceil.receiveShadow = false;
  if (ceil.material.map) ceil.material.map.repeat.set(Wd / 1.2, D / 1.2);
  // Grey bulkhead round the edge (the white false ceilings in the video have one)
  const bulk = mat(0xd5d8dc);
  [[Wd, 0.3, 0.5, 0, -D / 2 + 0.25], [Wd, 0.3, 0.5, 0, D / 2 - 0.25]].forEach(([w, h, d, x, z]) => { const b = box(g, w, h, d, bulk, x, CEIL_H - 0.15, z); b.castShadow = false; });
  if (look.ceiling === 'coffers') {
    const wood = mat(0x4a2c1a, { roughness: 0.6 });
    for (let x = -Wd / 2 + 2.4; x < Wd / 2 - 1.5; x += 3.6) for (let z = -D / 2 + 2; z < D / 2 - 1.5; z += 2.8) {
      const p = box(g, 2.6, 0.06, 1.6, wood, x, CEIL_H - 0.08, z); p.castShadow = false;
    }
  }
  // Recessed panel lights
  for (let x = -Wd / 2 + 1.6; x < Wd / 2 - 0.8; x += look.ceiling === 'coffers' ? 3.6 : 2.6) for (let z = -D / 2 + 1.4; z < D / 2 - 0.8; z += 2.4) {
    const l = new THREE.Mesh(new THREE.BoxGeometry(look.ceiling === 'coffers' ? 0.9 : 0.6, 0.02, 0.6), light);
    l.position.set(look.ceiling === 'coffers' ? x + 1.8 : x, CEIL_H - 0.05, z + (look.ceiling === 'coffers' ? 1.2 : 0)); g.add(l);
  }
  if (look.fans) {
    const dark = mat(0x2a2522, { roughness: 0.5 });
    for (let x = -Wd / 4; x <= Wd / 4 + 0.1; x += Wd / 2) for (let z = -D / 4; z <= D / 4 + 0.1; z += D / 2) {
      cyl(g, 0.02, 0.02, 0.45, dark, x, CEIL_H - 0.25, z);
      cyl(g, 0.12, 0.12, 0.1, dark, x, CEIL_H - 0.5, z);
      for (let i = 0; i < 3; i++) { const b = box(g, 0.6, 0.012, 0.11, dark, x, CEIL_H - 0.52, z); b.geometry.translate(0.35, 0, 0); b.rotation.y = (i / 3) * Math.PI * 2; }
    }
  }
  if (look.projector) {
    cyl(g, 0.025, 0.025, 0.5, mat(0xdddddd), 0, CEIL_H - 0.3, -D / 2 + 3.6);
    box(g, 0.38, 0.14, 0.32, mat(0xf2f2f2), 0, CEIL_H - 0.6, -D / 2 + 3.6);
  }
  // Interior light under the ceiling (the ceiling itself casts no shadow)
  // Bright, even office light like the video's labs
  g.add(new THREE.AmbientLight(0xffffff, 0.75));
  [[-Wd / 4, -D / 4], [Wd / 4, -D / 4], [-Wd / 4, D / 4], [Wd / 4, D / 4]].forEach(([x, z]) => { const pl = new THREE.PointLight(0xfff8ee, 1.1, Wd * 1.1); pl.position.set(x, CEIL_H - 0.4, z); g.add(pl); });
}

function labFrontWall(g, P, Wd, D, look) {
  const z = -D / 2 + 0.03;
  // Split air-conditioners high on the front wall
  [-Wd / 3, Wd / 3].forEach((x) => { box(g, 1.0, 0.32, 0.24, P.white, x, CEIL_H - 0.75, z + 0.12); box(g, 0.9, 0.03, 0.02, mat(0xcfd3d8), x, CEIL_H - 0.88, z + 0.25); });
  // Roll-down projection screens
  for (let i = 0; i < look.screens; i++) {
    const x = look.screens === 1 ? 0 : (i ? 1 : -1) * Wd / 4;
    box(g, 2.3, 0.12, 0.14, mat(0x2b2b2b), x, CEIL_H - 1.15, z + 0.08);
    box(g, 2.1, 1.45, 0.02, mat(0xfbfbfb, { roughness: 0.95 }), x, CEIL_H - 1.95, z + 0.06);
  }
  // Slate-grey boards
  for (let i = 0; i < look.boards; i++) {
    const x = look.boards === 1 ? 0 : (i - (look.boards - 1) / 2) * (Wd / look.boards);
    box(g, 2.2, 1.3, 0.04, mat(0x5b6670, { roughness: 0.7 }), x, 1.75, z + 0.03);
  }
  // Instructor's desk in the front-left corner
  box(g, 1.4, 0.05, 0.7, P.wood, -Wd / 2 + 1.2, 0.76, -D / 2 + 1.1);
  box(g, 1.3, 0.7, 0.05, P.wood, -Wd / 2 + 1.2, 0.38, -D / 2 + 0.8);
  wideMonitor(g, -Wd / 2 + 1.2, -D / 2 + 1.0);
  officeChair(g, -Wd / 2 + 1.2, -D / 2 + 1.7, 0x1c1f24);
}

function labSideWalls(g, P, Wd, D, look, room) {
  // Door with a glass panel near the back of the left wall, the lab's sign above it and a biometric reader beside it
  const dz = D / 2 - 1.2;
  box(g, 0.06, 2.2, 1.0, P.wood, -Wd / 2 + 0.04, 1.1, dz);
  box(g, 0.07, 1.0, 0.5, P.glass, -Wd / 2 + 0.05, 1.45, dz);
  if (room.code) signLabel(g, `${room.code} LABORATORY`, -Wd / 2 + 0.2, 2.55, dz, 0.24);
  box(g, 0.05, 0.22, 0.16, mat(0x111111), -Wd / 2 + 0.04, 1.35, dz - 0.9);
  const scr = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.07, 0.09), new THREE.MeshBasicMaterial({ color: 0x3b82f6 }));
  scr.position.set(-Wd / 2 + 0.07, 1.39, dz - 0.9); g.add(scr);
  // Right wall: grilled windows with white blinds, or charts, or plain
  if (look.blinds) {
    for (let i = 0; i < 3; i++) {
      const z = -D / 2 + 1.8 + i * ((D - 3) / 2);
      box(g, 0.02, 1.4, 1.7, P.sky, Wd / 2 - 0.01, 1.8, z);
      for (let k = 0; k < 9; k++) box(g, 0.03, 1.4, 0.06, mat(0xf4f4f1), Wd / 2 - 0.05, 1.8, z - 0.8 + k * 0.2);
    }
  }
  if (look.charts) {
    for (let i = 0; i < 4; i++) {
      box(g, 0.02, 1.2, 0.9, mat(0xfafafa), Wd / 2 - 0.02, 1.9, -D / 2 + 1.5 + i * 1.3);
      for (let k = 0; k < 6; k++) box(g, 0.01, 0.03, 0.7, mat(0x6b7a99), Wd / 2 - 0.035, 2.3 - k * 0.15, -D / 2 + 1.5 + i * 1.3);
    }
  }
  if (look.rack) box(g, 0.35, 0.5, 0.6, mat(0x9aa0a6, { metalness: 0.4 }), -Wd / 2 + 0.2, 2.3, -D / 2 + 2.6);
}

function cseLab(g, P, Wd, D, room) {
  const look = CSE_LAB_LOOKS[room.style] || CSE_LAB_LOOKS.aqua;
  const topM = mat(look.top, { roughness: 0.5 }), baseM = mat(look.base, { roughness: 0.6 });
  const partM = look.part ? mat(look.part, { roughness: 0.6 }) : null;
  const seatW = 0.85, rowPitch = 1.5, frontGap = 2.6, center = 1.2, side = 0.8;
  const perBlock = Math.max(2, Math.floor((Wd - 2 * side - center) / 2 / seatW));
  const perRow = perBlock * 2;
  const maxRows = Math.max(1, Math.floor((D - frontGap - 0.9) / rowPitch));
  const rows = Math.min(maxRows, Math.ceil(room.systems / perRow));
  let left = room.systems;
  for (let r = 0; r < rows && left > 0; r++) {
    const z = -D / 2 + frontGap + 0.4 + r * rowPitch;
    [-1, 1].forEach((sgn) => {
      const n = Math.min(perBlock, left);
      if (n <= 0) return;
      left -= n;
      const span = perBlock * seatW, cx = sgn * (center / 2 + span / 2);
      box(g, span, 0.04, 0.7, topM, cx, 0.75, z);                       // desk top
      box(g, span, 0.72, 0.03, baseM, cx, 0.37, z - 0.33);              // modesty panel (front)
      box(g, 0.04, 0.72, 0.66, baseM, cx - span / 2, 0.37, z); box(g, 0.04, 0.72, 0.66, baseM, cx + span / 2, 0.37, z);
      if (look.partKind === 'panels') box(g, span, 0.4, 0.03, partM, cx, 0.97, z - 0.33);
      if (look.partKind === 'front') box(g, span, 0.32, 0.04, partM, cx, 0.93, z - 0.33);
      const x0 = cx - span / 2 + seatW / 2;
      for (let c = 0; c < perBlock; c++) {
        const x = x0 + c * seatW;
        if (look.partKind === 'panels' && c > 0) box(g, 0.03, 0.42, 0.66, partM, x - seatW / 2, 0.98, z);
        if (look.partKind === 'columns' && c % 2 === 1) box(g, 0.2, 0.62, 0.62, partM, x + seatW / 2, 1.08, z - 0.02);
        if (c >= n) continue;                                            // empty seat at the end of the last row
        wideMonitor(g, x, z - 0.12);
        officeChair(g, x, z + 0.62, look.chair);
      }
    });
  }
  labCeiling(g, P, Wd, D, look);
  labFrontWall(g, P, Wd, D, look);
  labSideWalls(g, P, Wd, D, look, room);
}

// ── Room interiors ────────────────────────────────────────────────────────────
const INTERIORS = {
  cselab: cseLab,
  complab(g, P, Wd, D, room) {
    const st = LAB_STYLES[room.style] || LAB_STYLES.whiteblue;
    const deskM = mat(st.desk, { roughness: 0.5 }), chairM = mat(st.chair, { roughness: 0.7 });
    const panelM = st.panel ? mat(st.panel, { roughness: 0.6 }) : null, stripM = st.strip ? mat(st.strip) : null;
    const perRow = Math.max(4, Math.floor((Wd - 2.4) / 0.95));
    const maxRows = Math.max(1, Math.floor((D - 2.6) / 1.45));
    const rows = Math.min(maxRows, Math.ceil(Math.max(1, room.systems) / perRow));
    let left = Math.max(1, room.systems);
    for (let r = 0; r < rows; r++) {
      const z = -D / 2 + 2.3 + r * 1.45, n = Math.min(perRow, left); left -= n;
      const span = n * 0.95, x0 = -span / 2 + 0.475;
      box(g, span, 0.05, 0.7, deskM, 0, 0.75, z);
      box(g, span, 0.7, 0.04, stripM || deskM, 0, 0.38, z + 0.33);
      for (let c = 0; c < n; c++) {
        const x = x0 + c * 0.95;
        if (panelM && c > 0) box(g, 0.03, 0.45, 0.7, panelM, x - 0.475, 1.0, z);
        monitor(g, P, x, z - 0.12);
        chair(g, P, x, z + 0.62, Math.PI, chairM);
      }
      if (panelM) box(g, span, 0.45, 0.03, panelM, 0, 1.0, z - 0.34);
    }
    desk(g, P, -Wd / 2 + 1.6, -D / 2 + 0.9, 1.4, 0.7, P.wood); monitor(g, P, -Wd / 2 + 1.6, -D / 2 + 0.8);
    box(g, 2.8, 1.6, 0.04, P.white, 0.6, 1.9, -D / 2 + 0.04);
    for (let z = -D / 2 + 2; z < D / 2 - 1; z += 4) splitAC(g, P, Wd / 2 - 0.12, z);
    signLabel(g, `${room.code || room.name.split(' · ')[0]} · ${room.systems} systems`, 0, 2.9, -D / 2 + 0.3, 0.3);
    rightWindows(g, P, Wd, D, 2);
  },
  server(g, P, Wd, D) {
    const rack = mat(0x15181c, { roughness: 0.4, metalness: 0.5 });
    for (let i = 0; i < 6; i++) {
      const x = -Wd / 2 + 1 + i * 0.8;
      box(g, 0.6, 2.0, 0.9, rack, x, 1.0, -D / 2 + 0.6);
      for (let k = 0; k < 6; k++) { const led = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.02, 0.01), P.screenGreen); led.position.set(x - 0.2, 0.4 + k * 0.28, -D / 2 + 1.06); g.add(led); }
    }
    signLabel(g, 'Servers: HP, IBM AIX, Sun Solaris', -Wd / 2 + 3, 2.5, -D / 2 + 0.6, 0.28);
    desk(g, P, Wd / 2 - 1.6, -D / 2 + 1.2, 1.6, 0.7, P.wood); monitor(g, P, Wd / 2 - 1.8, -D / 2 + 1.1); monitor(g, P, Wd / 2 - 1.2, -D / 2 + 1.1);
    signLabel(g, 'Dell workstation', Wd / 2 - 1.6, 1.8, -D / 2 + 1.2, 0.24);
    for (let r = 0; r < 2; r++) for (let c = 0; c < Math.floor((Wd - 2) / 1.0); c++) {
      const x = -Wd / 2 + 1.2 + c * 1.0, z = -D / 2 + 3 + r * 1.5;
      desk(g, P, x, z, 0.9, 0.6); monitor(g, P, x, z - 0.1); chair(g, P, x, z + 0.55, Math.PI, P.dark);
    }
    splitAC(g, P, Wd / 2 - 0.12, 0);
  },
  tutorial(g, P, Wd, D) {
    box(g, 2.6, 0.05, 1.1, P.laminate, 0, 0.75, 0.2); box(g, 2.4, 0.7, 0.06, P.steelGrey, 0, 0.38, 0.2);
    for (let i = 0; i < 4; i++) { chair(g, P, -0.95 + i * 0.63, -0.65, 0, P.chairBlue); chair(g, P, -0.95 + i * 0.63, 1.05, Math.PI, P.chairBlue); }
    backBoard(g, P, D, 0, 2.6);
    rightWindows(g, P, Wd, D, 1);
  },
  hod(g, P, Wd, D, room) {
    box(g, 1.8, 0.06, 0.9, P.wood, 0, 0.76, -0.4); box(g, 1.7, 0.7, 0.06, P.wood, 0, 0.38, -0.8);
    monitor(g, P, 0.4, -0.55); chair(g, P, 0, -1.2, 0, P.dark);
    chair(g, P, -0.45, 0.5, Math.PI, P.chairRed); chair(g, P, 0.45, 0.5, Math.PI, P.chairRed);
    cabinet(g, P, -Wd / 2 + 0.6, -D / 2 + 0.3, 0.9, 1.9, 0.45, P.steelGrey);
    box(g, 0.06, 2.0, 1.6, P.curtain, Wd / 2 - 0.1, 1.2, 0);
    signLabel(g, room.code ? `${room.code} · ${room.name}` : room.name, 0, 2.5, -D / 2 + 0.3, 0.26);
  },
  meeting(g, P, Wd, D) {
    const red = mat(0x8e1b1b, { roughness: 0.8 });
    box(g, 3.0, 0.06, 1.2, red, 0, 0.76, 0); box(g, 2.8, 0.7, 0.08, P.steelGrey, 0, 0.38, 0);
    for (let i = 0; i < 4; i++) { chair(g, P, -1.1 + i * 0.73, -0.9, 0, P.chairRed); chair(g, P, -1.1 + i * 0.73, 0.9, Math.PI, P.chairRed); }
    box(g, 2.4, 1.2, 0.05, mat(0x7a1f1f), 0, 1.6, -D / 2 + 0.04); signLabel(g, 'Notice board', 0, 2.4, -D / 2 + 0.2, 0.24);
    rightWindows(g, P, Wd, D, 1);
  },
  office(g, P, Wd, D, room) {
    meetingTable(g, P, 0.3, 0.2, Math.min(4, Wd - 3));
    for (let i = 0; i < Math.floor((Wd - 1) / 1.0); i++) cabinet(g, P, -Wd / 2 + 0.7 + i * 1.0, -D / 2 + 0.3, 0.9, 1.9, 0.45, i % 2 ? P.steelGrey : P.woodLight);
    desk(g, P, Wd / 2 - 1.2, -D / 2 + 1.6, 1.5, 0.75, P.wood); monitor(g, P, Wd / 2 - 1.2, -D / 2 + 1.45); chair(g, P, Wd / 2 - 1.2, -D / 2 + 2.2, Math.PI, P.dark);
    if (room.dept === 'mech') photoWall(g, P, Wd, D);
    rightWindows(g, P, Wd, D, 2);
  },
  heatpower(g, P, Wd, D) {
    scaled(g, 1.35, -Wd / 2 + 4, -D / 2 + 2.4, (s) => boilerTank(s, P, 0, 0));
    const rigs = ['Diesel engine test rig', 'Engine test rig', 'Air compressor', 'Engine test rig', 'Heat transfer apparatus', 'Heat transfer apparatus'];
    rigs.forEach((n, i) => scaled(g, 1.5, -Wd / 2 + 9.5 + (i % 3) * ((Wd - 12) / 2.2), -D / 2 + 2.6 + Math.floor(i / 3) * 4.6, (s) => { engineRig(s, P, 0, 0, n); if (i >= 3) s.children.filter((o) => o.isSprite).forEach((o) => { o.position.y -= 0.55; }); }));
    // Glass-walled instructor cabin in the front-right corner
    box(g, 0.05, 2.4, 3, P.glass, Wd / 2 - 3.5, 1.2, D / 2 - 2.5); box(g, 3.4, 2.4, 0.05, P.glass, Wd / 2 - 1.8, 1.2, D / 2 - 4);
    desk(g, P, Wd / 2 - 1.8, D / 2 - 2.5, 1.4, 0.7, P.wood);
    for (let r = 0; r < 3; r++) box(g, 4.5, 0.08, 0.45, P.wood, -Wd / 2 + 4.5, 0.45, D / 2 - 2 - r * 1.1);
    rollerShutter(g, P, D, -1.2 - Wd * 0.1, 4);
    signLabel(g, 'Heat Power Laboratory', 0, 3.1, -D / 2 + 0.3, 0.42);
    rightWindows(g, P, Wd, D, 4);
  },
  hydraulics(g, P, Wd, D) {
    box(g, Wd - 3, 0.8, 1.4, P.machineBlue, 0, 0.4, -D / 2 + 1);
    signLabel(g, 'Sump tank', 0, 1.2, -D / 2 + 1, 0.28);
    [['Pelton wheel', -Wd / 4], ['Francis turbine', 0], ['Kaplan turbine', Wd / 4]].forEach(([n, x]) => scaled(g, 1.4, x, -D / 2 + 3.6, (s) => turbineRig(s, P, 0, 0, n)));
    [-Wd / 4, Wd / 4].forEach((x, i) => scaled(g, 1.4, x, 2.0, (s) => turbineRig(s, P, 0, 0, i ? 'Reciprocating pump' : 'Centrifugal pump')));
    const pipe = cyl(g, 0.1, 0.1, Wd - 2, P.machineBlue, 0, 2.8, -D / 2 + 2.4); pipe.rotation.z = Math.PI / 2;
    rightWindows(g, P, Wd, D, 3);
  },
  machineshop(g, P, Wd, D) {
    const lane = mat(0xf2c12e);
    box(g, Wd - 1, 0.012, 0.1, lane, 0, 0.006, -D / 2 + 5.8); box(g, Wd - 1, 0.012, 0.1, lane, 0, 0.006, -D / 2 + 7.4);
    for (let r = 0; r < 2; r++) for (let i = 0; i < 5; i++) lathe(g, P, -Wd / 2 + 2.2 + i * ((Wd - 4) / 4.5), -D / 2 + 1.8 + r * 2.6, r ? Math.PI : 0);
    for (let i = 0; i < 3; i++) millingMachine(g, P, -Wd / 2 + 2.5 + i * 3, D / 2 - 2.6);
    for (let i = 0; i < 2; i++) drillPress(g, P, Wd / 2 - 2 - i * 1.6, D / 2 - 2.4);
    for (let i = 0; i < 3; i++) workbench(g, P, -Wd / 2 + 3 + i * 4, -D / 2 + 9.2, 2.4, 0.8, P.woodLight);
    rollerShutter(g, P, D, Wd / 2 - 3, 3.5);
    signLabel(g, 'Lathes', -Wd / 4, 2.4, -D / 2 + 2, 0.32); signLabel(g, 'Milling machines', -Wd / 2 + 5, 2.6, D / 2 - 2.6, 0.32);
    rightWindows(g, P, Wd, D, 3);
  },
  workshop(g, P, Wd, D) {
    const zones = [['Carpentry', P.woodLight], ['Fitting', P.steelGrey], ['Sheet metal', P.steel], ['House wiring', P.laminate]];
    zones.forEach(([n, top], i) => {
      const x = -Wd / 2 + 2.5 + (i % 2) * (Wd / 2 - 2), z = -D / 2 + 2.5 + Math.floor(i / 2) * (D / 2 - 1.2);
      for (let k = 0; k < 2; k++) { workbench(g, P, x + k * 3, z, 2.6, 0.9, top); box(g, 0.2, 0.15, 0.15, P.dark, x + k * 3 - 1, 0.98, z - 0.3); }
      signLabel(g, n, x + 1.5, 2.2, z, 0.32);
    });
    // Welding booth with a curtain
    box(g, 2.4, 2.2, 0.05, mat(0x3a7a5a, { transparent: true, opacity: 0.75 }), Wd / 2 - 2, 1.1, D / 2 - 3.5);
    box(g, 0.05, 2.2, 2.4, P.steelGrey, Wd / 2 - 3.2, 1.1, D / 2 - 2.3);
    signLabel(g, 'Welding', Wd / 2 - 2, 2.6, D / 2 - 2.3, 0.32);
    rightWindows(g, P, Wd, D, 4);
  },
  auto(g, P, Wd, D) {
    scaled(g, 1.4, 0, 0.5, (s) => truckChassis(s, P, 0, 0));
    // Engine and gearbox cut-away models on stands, as teaching aids
    for (let i = 0; i < 4; i++) {
      const x = -Wd / 2 + 3 + i * ((Wd - 6) / 3), z = D / 2 - 4.2;
      box(g, 1.3, 0.8, 0.8, P.steelGrey, x, 0.4, z); box(g, 1.0, 0.7, 0.6, i % 2 ? P.machine : P.machineBlue, x, 1.15, z);
      signLabel(g, i % 2 ? 'Gearbox model' : 'Engine cut-away', x, 2.0, z, 0.3);
    }
    [['Ignition system', -Wd / 2 + 2], ['Fuel injection', -Wd / 2 + 4.5], ['Hydraulic brakes', Wd / 2 - 4.5], ['Gearbox', Wd / 2 - 2]].forEach(([n, x]) => {
      box(g, 1.6, 0.8, 0.9, P.steelGrey, x, 0.4, -D / 2 + 1.6);
      box(g, 0.9, 0.5, 0.6, P.machine, x, 1.05, -D / 2 + 1.6);
      signLabel(g, n, x, 1.9, -D / 2 + 1.6, 0.28);
    });
    for (let r = 0; r < 2; r++) box(g, 3.6, 0.45, 0.45, P.wood, -Wd / 4 + r * Wd / 2, 0.45, D / 2 - 2);
    rollerShutter(g, P, D, 0, 4);
    rightWindows(g, P, Wd, D, 4);
  },
  emlab(g, P, Wd, D) {
    const cols = Math.max(2, Math.floor((Wd - 2) / 3)), rows = Math.max(2, Math.floor((D - 3) / 2.6));
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) motorGenSet(g, P, -Wd / 2 + 2 + c * ((Wd - 4) / Math.max(1, cols - 1)), -D / 2 + 1.8 + r * 2.6);
    box(g, 2.5, 1.5, 0.15, mat(0x546170), -Wd / 2 + 2, 1.5, -D / 2 + 0.1);
    signLabel(g, 'Motor–generator sets', 0, 2.3, -D / 2 + 1.8, 0.34);
    rightWindows(g, P, Wd, D, 3);
  },
  cad(g, P, Wd, D) {
    computerRows(g, P, Wd, D, 5, Math.max(6, Math.floor((Wd - 3) / 1.0)));
    box(g, 3, 1.7, 0.04, P.white, 0, 1.9, -D / 2 + 0.04);
    signLabel(g, 'MC-4 · Mech CAD Center', 0, 3.05, -D / 2 + 0.3, 0.36);
    rightWindows(g, P, Wd, D, 3);
  },
  robotics(g, P, Wd, D) {
    robotArm(g, P, -Wd / 4, -0.5);
    cncTrainer(g, P, Wd / 4 - 0.5, -D / 2 + 1.6, 'CNC lathe');
    cncTrainer(g, P, Wd / 4 + 1.6, -D / 2 + 1.6, 'CNC milling');
    box(g, 4, 0.12, 0.5, P.dark, Wd / 6, 0.85, 1.3); box(g, 4, 0.8, 0.1, P.steelGrey, Wd / 6, 0.4, 1.3);
    signLabel(g, 'FMS conveyor', Wd / 6, 1.6, 1.3, 0.26);
    for (let i = 0; i < 3; i++) { desk(g, P, -Wd / 2 + 1.5 + i * 1.4, D / 2 - 1.2, 1.2, 0.6); monitor(g, P, -Wd / 2 + 1.5 + i * 1.4, D / 2 - 1.3); }
    rightWindows(g, P, Wd, D, 2);
  },
  metallurgy(g, P, Wd, D) {
    for (let r = 0; r < 3; r++) microscopeBench(g, P, -0.5, -D / 2 + 2 + r * ((D - 3.5) / 2), 6);
    for (let i = 0; i < 3; i++) cabinet(g, P, Wd / 2 - 0.4, -D / 2 + 1 + i * 1.1, 0.45, 1.8, 0.9, P.machineBlue);
    signLabel(g, '18 metallurgical microscopes', -0.5, 2.1, -D / 2 + 2, 0.3);
    box(g, 0.8, 0.9, 0.6, P.steelGrey, -Wd / 2 + 1, 0.45, D / 2 - 1.2); signLabel(g, 'Polishing machine', -Wd / 2 + 1.2, 1.5, D / 2 - 1.2, 0.24);
  },
  metrology(g, P, Wd, D) {
    for (let i = 0; i < 3; i++) { box(g, 1.4, 0.2, 1.0, mat(0x2b2f33, { roughness: 0.3 }), -Wd / 2 + 2 + i * 2.2, 0.85, -0.3); box(g, 1.2, 0.75, 0.8, P.steelGrey, -Wd / 2 + 2 + i * 2.2, 0.375, -0.3); }
    signLabel(g, 'Granite surface plates', 0, 1.7, -0.3, 0.28);
    for (let i = 0; i < 4; i++) cabinet(g, P, -Wd / 2 + 1 + i * 1.1, -D / 2 + 0.3, 1.0, 1.8, 0.45, P.woodLight);
    signLabel(g, 'Measuring instruments', -Wd / 2 + 2.6, 2.3, -D / 2 + 0.4, 0.26);
  },
  testing(g, P, Wd, D) {
    utm(g, P, -Wd / 4, -D / 2 + 1.8);
    box(g, 1.2, 1.4, 1.0, P.machine, Wd / 4, 0.7, -D / 2 + 1.6); signLabel(g, 'Hydraulic press', Wd / 4, 2.0, -D / 2 + 1.6, 0.28);
    box(g, 1.0, 1.0, 0.9, mat(0x8a4b2a), Wd / 4 + 2, 0.5, -D / 2 + 1.6); signLabel(g, 'Furnace', Wd / 4 + 2, 1.5, -D / 2 + 1.6, 0.26);
    for (let i = 0; i < 3; i++) workbench(g, P, -Wd / 2 + 2.5 + i * 3.2, D / 2 - 2, 2.6, 0.9, P.laminate);
    rightWindows(g, P, Wd, D, 3);
  },
  dynamics(g, P, Wd, D) {
    gyroscope(g, P, -Wd / 4, -D / 2 + 1.5); signLabel(g, 'Gyroscope', -Wd / 4, 2.0, -D / 2 + 1.5, 0.26);
    governor(g, P, 0.5, -D / 2 + 1.5); signLabel(g, 'Governor apparatus', 0.5, 2.0, -D / 2 + 1.5, 0.26);
    box(g, 2.8, 0.15, 0.4, P.machineBlue, Wd / 4 + 0.5, 0.9, 0.5); signLabel(g, 'Whirling of shafts', Wd / 4 + 0.5, 1.6, 0.5, 0.26);
    for (let i = 0; i < 3; i++) workbench(g, P, -Wd / 2 + 2.2 + i * 2.8, D / 2 - 1.6, 2.4, 0.8, P.laminate);
    rightWindows(g, P, Wd, D, 2);
  },
  staffroom(g, P, Wd, D) {
    const panel = mat(0x5a86c4, { roughness: 0.6 }), white = P.white;
    const cols = Math.floor((Wd - 1) / 2.2), rows = 2;
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const x = -Wd / 2 + 1.4 + c * 2.2, z = -D / 2 + 1.6 + r * 3;
      box(g, 2.0, 1.3, 0.05, r % 2 ? white : panel, x, 0.65, z - 0.65);
      box(g, 0.05, 1.3, 1.3, white, x - 1.0, 0.65, z);
      desk(g, P, x, z - 0.25, 1.6, 0.6); monitor(g, P, x, z - 0.35); chair(g, P, x, z + 0.4, Math.PI, P.dark);
    }
    for (let i = 0; i < 3; i++) cabinet(g, P, Wd / 2 - 0.4, D / 2 - 1 - i * 1.0, 0.45, 1.9, 0.9);
    rightWindows(g, P, Wd, D, 2);
  },
  classroom(g, P, Wd, D) {
    // Blue-and-peach accent panels on the left wall, as in the campus video
    box(g, 0.02, 2.2, D * 0.55, P.peach, -Wd / 2 + 0.02, 1.4, D * 0.18);
    box(g, 0.02, 2.2, D * 0.3, P.accentBlue, -Wd / 2 + 0.02, 1.4, -D * 0.27);
    backBoard(g, P, D, -1.2, 3.2);
    box(g, 1.8, 1.1, 0.04, P.dark, 1.8, 1.65, -D / 2 + 0.04); signLabel(g, 'Smart board', 1.8, 2.5, -D / 2 + 0.2, 0.24);
    desk(g, P, -Wd / 2 + 2, -D / 2 + 1.4, 1.4, 0.7, P.wood);
    const rows = Math.floor((D - 3) / 1.0), cols = 3;
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const x = -Wd / 2 + 1.8 + c * ((Wd - 3.2) / (cols - 1)), z = -D / 2 + 2.8 + r * 1.0;
      box(g, 1.5, 0.05, 0.45, P.deskRed, x, 0.76, z);
      box(g, 1.5, 0.7, 0.05, P.navy, x, 0.4, z + 0.2);
      box(g, 1.5, 0.05, 0.35, P.navy, x, 0.45, z + 0.55);
      // Two students to a bench, with the odd empty seat
      [-0.37, 0.37].forEach((dx, s) => { const i = r * 6 + c * 2 + s; if (i % 7 !== 5) seatedStudent(g, x + dx, z + 0.55, i); });
    }
    standingTeacher(g, -1.2 + 1.9, -D / 2 + 1.0);   // beside the whiteboard, facing the class
    tubeLights(g, P, Wd, D);
    rightWindows(g, P, Wd, D, 3);
  },
  seminar(g, P, Wd, D, room) {
    if (room.flat) {   // CSE seminar hall: flat floor, red chairs, wood-panelled walls
      const panel = mat(0x8a5a36, { roughness: 0.6 });
      for (let i = 0; i < Math.floor(D / 1.6); i++) box(g, 0.04, 2.4, 1.2, panel, -Wd / 2 + 0.03, 1.4, -D / 2 + 1 + i * 1.6);
      box(g, Wd - 2, 0.3, 2.0, P.wood, 0, 0.15, -D / 2 + 1.1);
      box(g, 4, 2.2, 0.04, P.white, 0, 2.0, -D / 2 + 0.04);
      box(g, 0.6, 1.1, 0.5, P.wood, Wd / 2 - 2, 0.85, -D / 2 + 1.3); signLabel(g, 'Stage & podium', Wd / 2 - 2, 1.9, -D / 2 + 1.3, 0.28);
      for (let z = -D / 2 + 3.2; z < D / 2 - 0.8; z += 1.0) for (let x = -Wd / 2 + 1.2; x < Wd / 2 - 1; x += 0.6) {
        if (Math.abs(x) < 0.6) continue;   // centre aisle
        box(g, 0.48, 0.06, 0.45, P.chairRed, x, 0.46, z); box(g, 0.48, 0.55, 0.06, P.chairRed, x, 0.75, z + 0.22);
      }
      rightWindows(g, P, Wd, D, 3);
      return;
    }
    box(g, Wd - 2, 0.35, 2.2, P.wood, 0, 0.175, -D / 2 + 1.2);
    box(g, 4, 2.2, 0.04, P.white, 0, 2.0, -D / 2 + 0.04);
    box(g, 0.6, 1.1, 0.5, P.wood, Wd / 2 - 2, 0.9, -D / 2 + 1.4); signLabel(g, 'Stage & podium', Wd / 2 - 2, 1.9, -D / 2 + 1.4, 0.28);
    const tiers = Math.floor((D - 3.5) / 1.1);
    for (let t = 0; t < tiers; t++) {
      const z = -D / 2 + 3.4 + t * 1.1, y = t * 0.22;
      box(g, Wd - 1, y + 0.02, 1.1, mat(0x9aa0a6), 0, (y + 0.02) / 2, z);
      for (let x = -Wd / 2 + 1; x < Wd / 2 - 0.8; x += 0.6) {
        const seat = t % 3 === 0 ? P.chairBlue : P.chairRed;
        box(g, 0.48, 0.06, 0.45, seat, x, y + 0.46, z); box(g, 0.48, 0.55, 0.06, seat, x, y + 0.75, z + 0.22);
      }
      box(g, Wd - 1, 0.04, 0.04, P.steel, 0, y + 1.1, z - 0.55);
    }
    rightWindows(g, P, Wd, D, 3);
  },
  kits(g, P, Wd, D) {
    const rows = Math.floor((D - 2.5) / 1.8);
    for (let r = 0; r < rows; r++) for (let c = 0; c < 2; c++) {
      const x = -Wd / 4 + c * (Wd / 2), z = -D / 2 + 1.8 + r * 1.8;
      trainerKitBench(g, P, x, z, 4);
      for (let s = 0; s < 3; s++) cyl(g, 0.18, 0.18, 0.05, P.dark, x - 0.8 + s * 0.8, 0.5, z + 0.65);
    }
    for (let i = 0; i < 3; i++) cabinet(g, P, -Wd / 2 + 0.6 + i * 1.0, D / 2 - 0.5, 0.9, 1.9, 0.45);
    signLabel(g, 'Trainer kits & oscilloscopes', 0, 2.2, -D / 2 + 1.8, 0.3);
    rightWindows(g, P, Wd, D, 3);
  },
  benches(g, P, Wd, D) {
    const rows = Math.floor((D - 2.5) / 2);
    for (let r = 0; r < rows; r++) for (let c = 0; c < 2; c++) meterPanelBench(g, P, -Wd / 4 + c * (Wd / 2), -D / 2 + 1.8 + r * 2, Math.min(3, Wd / 2 - 1));
    rightWindows(g, P, Wd, D, 3);
  },
  powersys(g, P, Wd, D) {
    patchBoard(g, P, -Wd / 4, -D / 2 + 0.3);
    box(g, 4.5, 1.1, 0.5, mat(0x546170), Wd / 4, 0.75, -D / 2 + 0.6); signLabel(g, 'Transmission-line models', Wd / 4, 1.8, -D / 2 + 0.6, 0.28);
    for (let i = 0; i < 2; i++) motorGenSet(g, P, -Wd / 4 + i * 3.4, 1.2);
    signLabel(g, 'Alternators', -Wd / 4 + 1.7, 2.0, 1.2, 0.28);
    for (let i = 0; i < 2; i++) meterPanelBench(g, P, -Wd / 4 + i * (Wd / 2), D / 2 - 1.6, 2.6);
    rightWindows(g, P, Wd, D, 3);
  },
  computers(g, P, Wd, D) {
    computerRows(g, P, Wd, D, 4, Math.max(5, Math.floor((Wd - 3) / 1.05)));
    box(g, 2.6, 1.5, 0.04, P.white, 0, 1.9, -D / 2 + 0.04);
    rightWindows(g, P, Wd, D, 2);
  },
  examcell(g, P, Wd, D) {
    box(g, Wd - 1, 1.05, 0.6, P.wood, 0, 0.525, 0.4);
    box(g, Wd - 1, 1.2, 0.04, P.glass, 0, 1.65, 0.4);
    for (let i = 0; i < Math.floor((Wd - 0.6) / 1.0); i++) cabinet(g, P, -Wd / 2 + 0.7 + i * 1.0, -D / 2 + 0.3, 0.9, 1.95, 0.45);
    desk(g, P, -1, -1, 1.4, 0.7, P.wood); monitor(g, P, -1, -1.1); chair(g, P, -1, -0.4, Math.PI, P.dark);
    signLabel(g, 'M-12A · Examination Cell', 0, 2.8, 0.45, 0.3);
    signLabel(g, 'Confidential Section', 0, 2.35, 0.45, 0.26);
  },
  cabins(g, P, Wd, D) {
    const n = Math.floor((Wd - 1) / 2.4), cur = mat(0xe9dcc2, { roughness: 1 });
    for (let i = 0; i < n; i++) {
      const x = -Wd / 2 + 1.5 + i * 2.4;
      box(g, 0.05, 2.3, 2.4, P.white, x - 1.2, 1.15, -D / 2 + 1.2);
      box(g, 2.3, 2.1, 0.04, cur, x, 1.05, -D / 2 + 2.45);
      desk(g, P, x, -D / 2 + 0.9, 1.4, 0.6); monitor(g, P, x, -D / 2 + 0.8); chair(g, P, x, -D / 2 + 1.5, Math.PI, P.dark);
      const plate = labelSprite(`Faculty ${i + 1}`, { size: 0.18, bg: 'rgba(30,64,175,0.92)' }); plate.position.set(x, 2.35, -D / 2 + 2.5); g.add(plate);
    }
    rightWindows(g, P, Wd, D, 2);
  },
  washroom(g, P, Wd, D) {
    const tile = mat(0xf4f4f2, { roughness: 0.3 }), band = mat(0x8a5a3a, { roughness: 0.6 });
    box(g, Wd, 2.0, 0.02, tile, 0, 1.0, -D / 2 + 0.01);
    box(g, Wd, 0.25, 0.03, band, 0, 1.5, -D / 2 + 0.02);
    for (let i = 0; i < 4; i++) {
      const x = -Wd / 2 + 1 + i * 1.3;
      box(g, 0.05, 2.0, 1.3, P.white, x + 0.6, 1.0, -D / 2 + 0.7);
      box(g, 1.2, 2.0, 0.04, mat(0x9a8f84), x, 1.0, -D / 2 + 1.35);
    }
    for (let i = 0; i < 3; i++) box(g, 0.5, 0.15, 0.4, P.white, Wd / 2 - 0.35, 0.85, -0.5 + i * 0.8);
    box(g, 0.02, 0.8, 2.2, mat(0xdfe7ee, { roughness: 0.05, metalness: 0.9 }), Wd / 2 - 0.02, 1.6, 0.3);
    signLabel(g, 'Washrooms', 0, 2.5, 0, 0.3);
  },
  commonroom(g, P, Wd, D) {
    const plastic = mat(0xe8e2d4);
    for (let i = 0; i < 6; i++) chair(g, P, -Wd / 2 + 1.2 + (i % 3) * 1.1, -0.5 + Math.floor(i / 3) * 1.4, 0, plastic);
    box(g, 1.4, 0.05, 0.7, P.white, Wd / 4, 0.75, 0); box(g, 1.3, 0.7, 0.05, P.steelGrey, Wd / 4, 0.37, 0);
    rightWindows(g, P, Wd, D, 1);
  },
};

function buildInterior(g, room) {   // room interiors don't depend on the block
  personMats.clear();               // the previous scene's materials were disposed with it
  const P = palette(room.dept);
  const [Wd, D] = roomSize(room.area);
  labelScale = Math.max(1, Math.max(Wd, D) / 9);
  shell(g, P, Wd, D);
  (INTERIORS[room.kind] || INTERIORS.benches)(g, P, Wd, D, room);
  // CSE ground-floor labs have a ceiling and are seen from inside, as in the video
  return { span: Math.max(Wd, D), inside: room.kind === 'cselab' ? { Wd, D } : null };
}

// ── 3D block plan: one floor's rooms laid around the courtyard ───────────────
const BLOCK = { W: 64, D: 54, wing: 12, corridor: 3 };

function layoutFloor(block, floor) {
  const rooms = block.rooms.filter((r) => r.floor === floor);
  const { W: BW, D: BD, wing } = BLOCK;
  // Four wings walked clockwise from the front-left corner: front (+z), right (+x), back (-z), left (-x)
  const segs = [
    { len: BW, at: (s, l) => ({ x: -BW / 2 + s + l / 2, z: BD / 2 - wing / 2, w: l, d: wing }) },
    { len: BD - wing * 2, at: (s, l) => ({ x: BW / 2 - wing / 2, z: BD / 2 - wing - s - l / 2, w: wing, d: l }) },
    { len: BW, at: (s, l) => ({ x: BW / 2 - s - l / 2, z: -BD / 2 + wing / 2, w: l, d: wing }) },
    { len: BD - wing * 2, at: (s, l) => ({ x: -BW / 2 + wing / 2, z: -BD / 2 + wing + s + l / 2, w: wing, d: l }) },
  ];
  const total = segs.reduce((a, s) => a + s.len, 0) - 8;   // the first 8 m of the front wing is the lobby
  const want = rooms.map((r) => roomSize(r.area)[0]);
  const k = Math.min(1.25, (total * 0.8) / want.reduce((a, b) => a + b, 0));   // 0.8: slack for rooms that skip a corner
  const out = [];
  let si = 0, s = 8;
  rooms.forEach((r, i) => {
    const l = Math.max(4, want[i] * k);
    while (si < segs.length && s + l > segs[si].len + 0.01) { si += 1; s = 0; }
    if (si >= segs.length) { si = segs.length - 1; s = Math.max(0, segs[si].len - l); }   // never drop a room
    out.push({ room: r, ...segs[si].at(s + 0.15, l - 0.3) });
    s += l;
  });
  return out;
}

function buildPlan(g, block, floor, pickables) {
  const { W: BW, D: BD, wing, corridor } = BLOCK;
  const slab = mat(0x2a3139), corridorMat = mat(0x8c8f93), court = mat(0x4f7d4a);
  const iw = BW - wing * 2, id = BD - wing * 2;
  // Floor slab ring + courtyard with trees
  box(g, BW, 0.3, wing, slab, 0, -0.15, BD / 2 - wing / 2);
  box(g, BW, 0.3, wing, slab, 0, -0.15, -BD / 2 + wing / 2);
  box(g, wing, 0.3, id, slab, -BW / 2 + wing / 2, -0.15, 0);
  box(g, wing, 0.3, id, slab, BW / 2 - wing / 2, -0.15, 0);
  box(g, iw - corridor * 2, 0.1, id - corridor * 2, court, 0, -0.2, 0);
  for (let i = 0; i < 6; i++) {
    const t = new THREE.Group();
    cyl(t, 0.2, 0.25, 2, mat(0x5b3a22), 0, 1, 0);
    const c = new THREE.Mesh(new THREE.SphereGeometry(1.4, 10, 8), mat(0x3f7a3a)); c.position.y = 2.6; t.add(c);
    t.position.set(-iw / 2 + 6 + (i % 3) * ((iw - 12) / 2), 0, -id / 4 + Math.floor(i / 3) * (id / 2));
    g.add(t);
  }
  // Corridor ring
  box(g, iw, 0.05, corridor, corridorMat, 0, 0.03, id / 2 - corridor / 2);
  box(g, iw, 0.05, corridor, corridorMat, 0, 0.03, -id / 2 + corridor / 2);
  box(g, corridor, 0.05, id - corridor * 2, corridorMat, -iw / 2 + corridor / 2, 0.03, 0);
  box(g, corridor, 0.05, id - corridor * 2, corridorMat, iw / 2 - corridor / 2, 0.03, 0);
  // Entrance lobby + portico (front-left of the front wing)
  box(g, 7.6, 0.12, wing, mat(0xd8d2c4), -BW / 2 + 4, 0.06, BD / 2 - wing / 2);
  if (floor === 0) {
    for (let i = 0; i < 4; i++) cyl(g, 0.35, 0.35, 5, mat(0xd0d5db, { metalness: 0.4 }), -BW / 2 + 1.2 + i * 1.9, 2.5, BD / 2 + 1.6);
    const l = labelSprite('Main entrance (portico)', { size: 1.6 }); l.position.set(-BW / 2 + 4, 6.2, BD / 2 + 1.6); g.add(l);
  } else {
    const l = labelSprite('Stairs & lobby', { size: 1.3 }); l.position.set(-BW / 2 + 4, 2.5, BD / 2 - wing / 2); g.add(l);
  }
  const cl = labelSprite('Courtyard', { size: 1.8 }); cl.position.set(0, 4.5, 0); g.add(cl);

  // Rooms: coloured by department, with low walls and a label; click to go inside
  const wallM = mat(0xe6e0d2);
  layoutFloor(block, floor).forEach(({ room, x, z, w, d }) => {
    const base = new THREE.Color(block.depts[room.dept].hex);
    const tile = mat(base.clone().lerp(new THREE.Color(0x1f2937), 0.25).getHex(), { roughness: 0.6 });
    const m = box(g, w, 0.2, d, tile, x, 0.1, z);
    m.userData.roomId = room.id;
    pickables.push(m);
    box(g, w, 1.4, 0.15, wallM, x, 0.9, z - d / 2); box(g, w, 1.4, 0.15, wallM, x, 0.9, z + d / 2);
    box(g, 0.15, 1.4, d, wallM, x - w / 2, 0.9, z); box(g, 0.15, 1.4, d, wallM, x + w / 2, 0.9, z);
    const lab = labelSprite(room.code ? `${room.code} · ${room.name}` : room.name, { size: Math.min(1.9, Math.max(1.1, w / 9)) });
    lab.position.set(x, 3.2, z); g.add(lab);
  });
  return { span: Math.max(BW, BD) };
}

// ── Component ─────────────────────────────────────────────────────────────────
// roomId given: opened from a floor-plan card (back closes); no roomId: the 3D floor plan (back returns to it).
export default function BlockRooms3DModal({ blockId = 'mecheee', roomId: initialRoomId = null, onClose }) {
  const block = BLOCKS[blockId] || MECH_EEE;
  const ROOMS = block.rooms, DEPTS = block.depts;
  const mountRef = useRef(null);
  const fromCard = Boolean(initialRoomId);
  const [roomId, setRoomId] = useState(initialRoomId);
  const room = ROOMS.find((r) => r.id === roomId) || null;
  const [floor, setFloor] = useState(room ? room.floor : 0);
  const floorRooms = useMemo(() => ROOMS.filter((r) => r.floor === floor), [ROOMS, floor]);
  const back = () => (fromCard || !room ? onClose?.() : setRoomId(null));

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') back(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  useEffect(() => {
    const el = mountRef.current;
    if (!el) return undefined;
    const g = new THREE.Group();
    const pickables = [];
    const info = room ? buildInterior(g, room) : buildPlan(g, block, floor, pickables);
    const viewer = createViewer(el, room
      ? { span: info.span, target: [0, 0.9, 0], distance: 0.82 }
      : { span: info.span, target: [0, 0, 2], distance: 0.72 });
    viewer.scene.add(g);
    if (!room) viewer.controls.minDistance = 15;
    if (info.inside) {   // eye level at the back of the lab, looking at the front wall, like the campus video
      const { Wd, D } = info.inside, c = viewer.controls;
      viewer.camera.position.set(Wd * 0.3, 1.7, D / 2 - 0.5);
      c.target.set(-Wd * 0.05, 1.2, -D / 2 + 1);
      c.minDistance = 0.5; c.maxDistance = Math.max(Wd, D) * 0.95; c.maxPolarAngle = Math.PI * 0.62;
      c.update();
    }

    // On the plan, a click (not a drag) on a room goes inside it
    let down = null;
    const ray = new THREE.Raycaster(), v = new THREE.Vector2();
    const dom = viewer.renderer.domElement;
    const onDown = (e) => { down = [e.clientX, e.clientY]; };
    const onUp = (e) => {
      if (room || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
      const r = dom.getBoundingClientRect();
      v.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(v, viewer.camera);
      const hit = ray.intersectObjects(pickables, false)[0];
      if (hit) setRoomId(hit.object.userData.roomId);
    };
    dom.addEventListener('pointerdown', onDown);
    dom.addEventListener('pointerup', onUp);
    dom.style.cursor = room ? 'grab' : 'pointer';
    return () => { dom.removeEventListener('pointerdown', onDown); dom.removeEventListener('pointerup', onUp); viewer.dispose(); };
  }, [block, room, floor]);

  const title = room ? (room.code ? `${room.code} · ${room.name}` : room.name) : `${block.name} · ${FLOORS[floor]}`;
  const hint = room ? `${block.name} · ${FLOORS[room.floor]} · drag to look around, scroll to zoom` : 'Click a room to go inside · drag to look around';
  return (
    <div className="keep-dark fixed inset-0 z-[120] flex items-center justify-center bg-black/70 p-2 sm:p-5" role="dialog" aria-modal="true" aria-label={`${title} in 3D`}>
      <div className="flex h-full max-h-[900px] w-full max-w-7xl flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#0f141b] text-[#e8e6dd] lg:flex-row">
        <div className="relative h-[50%] min-h-[220px] shrink-0 lg:h-auto lg:min-h-0 lg:flex-1">
          <div ref={mountRef} className="absolute inset-0" />
          <div className="pointer-events-none absolute left-3 top-3 max-w-[60%] rounded-lg bg-black/55 px-3 py-2">
            <p className="text-sm font-bold text-white">{title}</p>
            <p className="text-[11px] text-slate-300">{hint}</p>
          </div>
          <div className="absolute right-3 top-3 flex gap-2">
            {room && (
              <button type="button" onClick={back} className="flex h-9 items-center gap-1.5 rounded-lg bg-black/55 px-3 text-xs font-semibold text-slate-100 transition hover:bg-black/75">
                <ArrowLeft size={15} /> Floor plan
              </button>
            )}
            <button type="button" onClick={onClose} aria-label="Close"
              className="grid h-9 w-9 place-items-center rounded-lg bg-black/55 text-slate-200 transition hover:bg-black/75 hover:text-white">
              <X size={18} />
            </button>
          </div>
        </div>

        <aside className="flex min-h-0 w-full flex-1 flex-col gap-4 overflow-y-auto overscroll-contain border-t border-white/10 p-4 lg:w-[22rem] lg:flex-none lg:border-l lg:border-t-0">
          {room ? (
            <div className="rounded-lg border border-white/10 p-3">
              <p className="flex items-center gap-2 text-sm font-bold text-white">
                <span className="h-2.5 w-2.5 rounded-full" style={{ background: DEPTS[room.dept].color }} />{room.name}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-400">{DEPTS[room.dept].label} · {FLOORS[room.floor]}{room.code ? ` · ${room.code}` : ''}</p>
              {room.facts.length > 0 && (
                <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate-300">
                  {room.facts.map(([src, f]) => (
                    <li key={f} className="flex gap-2">
                      <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-slate-400" />
                      <span>{f} <span className="text-[10px] text-slate-500">({SOURCE_LABEL[src]})</span></span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : (
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-400">Academic block</p>
              <h2 className="mt-1 flex items-center gap-2 text-lg font-bold text-white"><Building2 size={18} /> {block.name}</h2>
              <p className="mt-1 text-xs text-slate-300">{block.blurb}</p>
            </div>
          )}

          <div className="flex rounded-lg border border-white/10 p-1" role="group" aria-label="Floor">
            {FLOORS.map((f, i) => (
              <button key={f} type="button" onClick={() => { setFloor(i); if (!fromCard) setRoomId(null); }} aria-pressed={floor === i}
                className={`flex flex-1 items-center justify-center gap-1 rounded-md py-1.5 text-xs font-semibold transition ${floor === i ? 'bg-[#3563e9] text-white' : 'text-slate-300 hover:bg-white/5'}`}>
                <Layers size={12} />{['Ground', 'First', 'Second'][i]}
              </button>
            ))}
          </div>

          <div>
            <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-400">Rooms · {FLOORS[floor]}</p>
            <ul className="space-y-1">
              {floorRooms.map((r) => {
                const Icon = r.dept === 'eee' ? Zap : r.dept === 'mech' ? Cog : r.dept === 'cse' ? Monitor : Building2;
                const on = r.id === roomId;
                return (
                  <li key={r.id}>
                    <button type="button" onClick={() => setRoomId(r.id)} aria-pressed={on}
                      className={`flex w-full items-center gap-2 rounded-md py-1.5 pl-2.5 pr-2 text-left text-xs transition ${on ? 'bg-[#3563e9]/25 text-white' : 'text-slate-300 hover:bg-white/5'}`}
                      style={{ boxShadow: `inset 3px 0 0 ${DEPTS[r.dept].color}` }}>
                      <Icon size={13} className="shrink-0 text-slate-400" />
                      <span className="flex-1">{r.code ? <span className="font-mono text-[11px] text-slate-400">{r.code} · </span> : null}{r.name}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>

          <div className="flex flex-wrap gap-3 text-[11px] text-slate-400">
            {Object.values(DEPTS).map((d) => <span key={d.label} className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: d.color }} />{d.label}</span>)}
          </div>
          <p className="mt-auto text-[11px] leading-relaxed text-slate-500">
            {block.note}
          </p>
        </aside>
      </div>
    </div>
  );
}
