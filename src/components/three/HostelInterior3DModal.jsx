// HostelInterior3DModal — a walk-round 3D view of the MVSR hostels, modelled on the college's own hostel tour
// video (youtube.com/watch?v=N1sFEewXVF4): the four room types (single, double, 3-sharing, 5-sharing; AC or
// non-AC), the ground-floor reception with biometric doors, the 300-seat dining hall and the common washroom.
// Cream walls, black metal cots with blue patterned mattresses, dark wooden study tables with benches and
// black wall lamps, brown curtains over grilled windows, wooden numbered doors: as seen in the video.
import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { X, BedDouble, Snowflake, Fan, ShieldCheck, UtensilsCrossed, ShowerHead, DoorOpen } from 'lucide-react';

const HOSTELS = {
  boyshostel:  { name: 'Boys Hostel',  beds: 630, perFloor: 126, floors: 'Ground floor + 5 floors of rooms', color: '#3B82F6' },
  girlshostel: { name: 'Girls Hostel', beds: 415, perFloor: 83,  floors: 'Ground floor + 5 floors of rooms', color: '#EC4899',
                 extra: 'Same facilities as the Boys Hostel, with an extra compound wall for added security.' },
};

const SCENES = [
  { key: 'r1', label: 'Single', group: 'Rooms', beds: 1,
    facts: ['One student', 'Bed with under-bed storage, study table, study lamp', 'Single almirah and a mirror'] },
  { key: 'r2', label: 'Double', group: 'Rooms', beds: 2,
    facts: ['Two students', 'Two beds, two study tables with lamps, two wall shelves', 'Two-door almirah and a mirror'] },
  { key: 'r3', label: '3-sharing', group: 'Rooms', beds: 3,
    facts: ['Three students', 'Each bed has storage underneath; each student has a study table and lamp', 'A two-door almirah plus a single almirah: one door each'] },
  { key: 'r5', label: '5-sharing', group: 'Rooms', beds: 5,
    facts: ['Five students: the most affordable option', 'Five beds, five study tables and lamps', 'A three-door and a two-door almirah: one door each'] },
  { key: 'reception', label: 'Reception', group: 'Common areas', icon: ShieldCheck,
    facts: ['Every visitor is logged at reception', 'Biometric doors: students punch in and out, and parents get a message each time',
            '24/7 in-house warden; visitors’ lounge, sick room (AC, ambulance on call), gym, yoga room, laundry (about 10 machines), general store', 'Two lifts; CCTV in every common area and corridor'] },
  { key: 'dining', label: 'Dining hall', group: 'Common areas', icon: UtensilsCrossed,
    facts: ['Seats 300 students at a time', 'Weekly menu, revised every one to two months', 'Separate hand-wash area and RO water; plates provided and machine-washed', 'Kitchen with chapati and rice makers'] },
  { key: 'washroom', label: 'Washroom', group: 'Common areas', icon: ShowerHead,
    facts: ['Common washroom on each floor', 'Showers and toilets in separate cubicles, wash basins on their own', 'An accessible washroom, with ramps outside', 'Hot water piped round the clock from rooftop heat pumps'] },
];

// ── Materials and small builders ──────────────────────────────────────────────
const mat = (color, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.82, ...o });

function canvasTexture(w, h, draw, repeat) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(repeat[0], repeat[1]); }
  t.anisotropy = 4;
  return t;
}

/** Navy mattress with a white floral print, as in the video. */
const mattressTexture = () => canvasTexture(256, 256, (g, w, h) => {
  g.fillStyle = '#26337a'; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 26; i++) {
    const x = (i * 97) % w, y = (i * 53 + (i % 3) * 40) % h, r = 7 + (i % 4) * 2;
    g.strokeStyle = i % 2 ? 'rgba(235,240,255,0.85)' : 'rgba(150,175,235,0.8)';
    g.lineWidth = 2;
    for (let p = 0; p < 5; p++) {
      const a = (p / 5) * Math.PI * 2;
      g.beginPath(); g.ellipse(x + Math.cos(a) * r, y + Math.sin(a) * r, r * 0.7, r * 0.38, a, 0, Math.PI * 2); g.stroke();
    }
  }
}, [1, 2]);

const tileTexture = (base, line, n = 8) => canvasTexture(256, 256, (g, w, h) => {
  g.fillStyle = base; g.fillRect(0, 0, w, h);
  g.strokeStyle = line; g.lineWidth = 2;
  for (let i = 0; i <= n; i++) {
    const p = (i / n) * w;
    g.beginPath(); g.moveTo(p, 0); g.lineTo(p, h); g.stroke();
    g.beginPath(); g.moveTo(0, p); g.lineTo(w, p); g.stroke();
  }
});

function labelSprite(text, { size = 0.32, bg = 'rgba(15,23,42,0.86)', fg = '#ffffff' } = {}) {
  const pad = 18, font = 'bold 44px system-ui, sans-serif';
  const probe = document.createElement('canvas').getContext('2d');
  probe.font = font;
  const tw = Math.ceil(probe.measureText(text).width);
  const tex = canvasTexture(tw + pad * 2, 64, (g, w, h) => {
    g.fillStyle = bg; g.beginPath(); g.roundRect(0, 0, w, h, 14); g.fill();
    g.fillStyle = fg; g.font = font; g.textBaseline = 'middle'; g.fillText(text, pad, h / 2 + 2);
  });
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
  sp.scale.set(size * ((tw + pad * 2) / 64), size, 1);
  sp.renderOrder = 10;
  return sp;
}

function box(parent, w, h, d, material, x, y, z) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material);
  m.position.set(x, y, z);
  m.castShadow = true; m.receiveShadow = true;
  parent.add(m);
  return m;
}

function cyl(parent, rTop, rBot, h, material, x, y, z, seg = 16) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(rTop, rBot, h, seg), material);
  m.position.set(x, y, z);
  m.castShadow = true; m.receiveShadow = true;
  parent.add(m);
  return m;
}

// Shared palette (from the video)
function palette() {
  return {
    wall: mat(0xEFE8D8, { roughness: 0.95 }),
    floor: mat(0xffffff, { map: tileTexture('#d9d4c9', '#c5beb0'), roughness: 0.55 }),
    skirting: mat(0x8a8275),
    wood: mat(0x4a2e1c, { roughness: 0.7 }),
    woodLight: mat(0x7a5233, { roughness: 0.7 }),
    metal: mat(0x1d1d1f, { roughness: 0.45, metalness: 0.6 }),
    steel: mat(0xb8bec6, { roughness: 0.35, metalness: 0.8 }),
    mattress: mat(0xffffff, { map: mattressTexture(), roughness: 0.9 }),
    curtain: mat(0x5a3324, { roughness: 1 }),
    glass: mat(0xbfd8ea, { transparent: true, opacity: 0.35, roughness: 0.1, metalness: 0.1 }),
    sky: new THREE.MeshBasicMaterial({ color: 0xdcecf7 }),
    white: mat(0xf7f7f5),
    door: mat(0x5c3a22, { roughness: 0.6 }),
    lampShade: mat(0x111111, { roughness: 0.4, metalness: 0.5 }),
    bulb: new THREE.MeshBasicMaterial({ color: 0xfff1c4 }),
    mirror: mat(0xdfe7ee, { roughness: 0.05, metalness: 0.95 }),
  };
}

/** Floor plus back, left and right walls: a cut-away room seen from the open front. */
function shell(g, P, W, D, H = 3, { floorMat } = {}) {
  const t = 0.12;
  const f = box(g, W, 0.1, D, floorMat || P.floor, 0, -0.05, 0);
  if (f.material.map) f.material.map.repeat.set(W / 1.2, D / 1.2);
  box(g, W + t * 2, H, t, P.wall, 0, H / 2, -D / 2 - t / 2);          // back
  box(g, t, H, D, P.wall, -W / 2 - t / 2, H / 2, 0);                   // left
  box(g, t, H, D, P.wall, W / 2 + t / 2, H / 2, 0);                    // right
  box(g, W, 0.1, 0.02, P.skirting, 0, 0.05, -D / 2 + 0.01);
  box(g, 0.02, 0.1, D, P.skirting, -W / 2 + 0.01, 0.05, 0);
  box(g, 0.02, 0.1, D, P.skirting, W / 2 - 0.01, 0.05, 0);
}

/** A grilled window with brown curtains on the back wall. */
function backWindow(g, P, x, D, width = 1.3) {
  const z = -D / 2 + 0.02, y = 1.55, h = 1.25;
  box(g, width, h, 0.02, P.sky, x, y, z);
  box(g, width + 0.12, 0.08, 0.08, P.white, x, y + h / 2 + 0.04, z + 0.03);
  box(g, width + 0.12, 0.08, 0.12, P.white, x, y - h / 2 - 0.04, z + 0.05);
  for (let i = 1; i < 7; i++) box(g, 0.02, h, 0.02, P.metal, x - width / 2 + (i * width) / 7, y, z + 0.05);
  for (let i = 1; i < 4; i++) box(g, width, 0.02, 0.02, P.metal, x, y - h / 2 + (i * h) / 4, z + 0.05);
  // Curtains bunched at each side, with folds
  [-1, 1].forEach((s) => {
    for (let k = 0; k < 4; k++) box(g, 0.1, h + 0.5, 0.06, P.curtain, x + s * (width / 2 + 0.05 + k * 0.08), y + 0.1, z + 0.12 + (k % 2) * 0.03);
  });
  box(g, width + 0.9, 0.03, 0.03, P.metal, x, y + h / 2 + 0.36, z + 0.14);
}

function bed(g, P, x, z, rotY = 0) {
  const b = new THREE.Group();
  const L = 1.95, Wd = 0.92;
  // Black metal frame
  [[-L / 2, -Wd / 2], [L / 2, -Wd / 2], [-L / 2, Wd / 2], [L / 2, Wd / 2]].forEach(([lx, lz]) => box(b, 0.04, 0.45, 0.04, P.metal, lx, 0.225, lz));
  box(b, L, 0.05, 0.04, P.metal, 0, 0.36, -Wd / 2); box(b, L, 0.05, 0.04, P.metal, 0, 0.36, Wd / 2);
  // Headboard (bars) at +x
  box(b, 0.04, 0.75, 0.04, P.metal, L / 2, 0.6, -Wd / 2); box(b, 0.04, 0.75, 0.04, P.metal, L / 2, 0.6, Wd / 2);
  box(b, 0.04, 0.04, Wd, P.metal, L / 2, 0.95, 0); box(b, 0.04, 0.04, Wd, P.metal, L / 2, 0.75, 0);
  for (let i = 1; i < 5; i++) box(b, 0.025, 0.2, 0.025, P.metal, L / 2, 0.85, -Wd / 2 + (i * Wd) / 5);
  // Under-bed storage
  box(b, L * 0.8, 0.26, Wd * 0.8, P.woodLight, 0, 0.17, 0);
  // Mattress
  box(b, L - 0.04, 0.15, Wd - 0.04, P.mattress, 0, 0.47, 0);
  b.position.set(x, 0, z);
  b.rotation.y = rotY;
  g.add(b);
}

function studyDesk(g, P, x, z, { rotY = 0, lamp = true, shelf = false } = {}) {
  const d = new THREE.Group();
  const w = 0.95, dp = 0.55;
  box(d, dp, 0.04, w, P.wood, 0, 0.76, 0);
  box(d, dp, 0.74, 0.03, P.wood, 0, 0.37, -w / 2 + 0.015);
  box(d, dp, 0.74, 0.03, P.wood, 0, 0.37, w / 2 - 0.015);
  box(d, 0.03, 0.35, w, P.wood, -dp / 2 + 0.03, 0.55, 0);
  // Wooden bench chair
  const c = new THREE.Group();
  box(c, 0.42, 0.04, 0.42, P.wood, 0, 0.45, 0);
  [[-0.18, -0.18], [0.18, -0.18], [-0.18, 0.18], [0.18, 0.18]].forEach(([a, b]) => box(c, 0.035, 0.45, 0.035, P.wood, a, 0.225, b));
  box(c, 0.035, 0.45, 0.42, P.wood, 0.19, 0.7, 0);
  box(c, 0.03, 0.08, 0.38, P.wood, 0.19, 0.82, 0);
  c.position.set(0.55, 0, 0.05);
  d.add(c);
  if (lamp) {  // Black wall lamp above the desk
    box(d, 0.08, 0.1, 0.08, P.lampShade, -dp / 2 + 0.02, 1.6, 0);
    box(d, 0.22, 0.02, 0.02, P.lampShade, -dp / 2 + 0.12, 1.6, 0);
    const shade = cyl(d, 0.05, 0.09, 0.14, P.lampShade, -dp / 2 + 0.24, 1.52, 0);
    shade.rotation.z = -0.3;
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.035, 10, 8), P.bulb);
    bulb.position.set(-dp / 2 + 0.26, 1.46, 0);
    d.add(bulb);
  }
  if (shelf) box(d, 0.25, 0.03, 0.8, P.woodLight, -dp / 2 + 0.13, 1.95, 0);
  d.position.set(x, 0, z);
  d.rotation.y = rotY;
  g.add(d);
}

/** Almirah with 1, 2 or 3 doors, against the back wall. Returns its width. */
function almirah(g, P, doors, x, D) {
  const w = doors === 1 ? 0.55 : doors === 2 ? 0.95 : 1.35, h = 1.95, dp = 0.5;
  const z = -D / 2 + dp / 2 + 0.02;
  box(g, w, h, dp, P.woodLight, x + w / 2, h / 2, z);
  for (let i = 1; i < doors; i++) box(g, 0.012, h - 0.1, 0.01, P.wood, x + (i * w) / doors, h / 2, z + dp / 2 + 0.005);
  for (let i = 0; i < doors; i++) box(g, 0.02, 0.16, 0.03, P.steel, x + ((i + 0.5) * w) / doors + (i % 2 ? -0.08 : 0.08) * (doors > 1 ? 1 : 0), 1.0, z + dp / 2 + 0.02);
  box(g, w + 0.02, 0.04, dp + 0.02, P.wood, x + w / 2, h, z);
  return w;
}

function wallDoor(g, P, x, z, number, rotY = Math.PI / 2) {
  const d = new THREE.Group();
  box(d, 0.95, 2.15, 0.06, P.door, 0, 1.075, 0);
  box(d, 1.07, 0.08, 0.1, P.white, 0, 2.19, 0);
  box(d, 0.06, 2.15, 0.1, P.white, -0.5, 1.075, 0); box(d, 0.06, 2.15, 0.1, P.white, 0.5, 1.075, 0);
  box(d, 0.12, 0.03, 0.05, P.steel, 0.34, 1.0, 0.05);
  if (number) { const s = labelSprite(number, { size: 0.16, bg: 'rgba(240,236,226,0.95)', fg: '#3b2a1e' }); s.position.set(0, 1.8, 0.08); d.add(s); }
  d.position.set(x, 0, z);
  d.rotation.y = rotY;
  g.add(d);
}

function airConditioner(g, P, x, z, y = 2.45) {
  const a = new THREE.Group();
  box(a, 0.22, 0.3, 0.95, P.white, 0, 0, 0);
  box(a, 0.02, 0.04, 0.85, mat(0xd7dade), -0.11, -0.1, 0);
  const led = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.02, 0.06), new THREE.MeshBasicMaterial({ color: 0x38bdf8 }));
  led.position.set(-0.115, 0.08, 0.35);
  a.add(led);
  a.position.set(x, y, z);
  g.add(a);
}

function wallFan(g, P, x, z) {
  const f = new THREE.Group();
  cyl(f, 0.06, 0.06, 0.12, P.white, 0, 0, 0).rotation.z = Math.PI / 2;
  const blades = new THREE.Group();
  for (let i = 0; i < 3; i++) {
    const bl = box(blades, 0.01, 0.28, 0.09, mat(0xe9e5dc), 0, 0.14, 0);
    const pivot = new THREE.Group(); pivot.rotation.x = (i / 3) * Math.PI * 2; pivot.add(bl); blades.add(pivot);
  }
  blades.position.set(-0.08, 0, 0);
  f.add(blades);
  const guard = new THREE.Mesh(new THREE.TorusGeometry(0.32, 0.012, 6, 32), P.white);
  guard.rotation.y = Math.PI / 2; guard.position.set(-0.08, 0, 0);
  f.add(guard);
  f.position.set(x, 2.35, z);
  f.userData.spin = blades;
  g.add(f);
  return f;
}

function tubeLight(g, P, x, y, z, rotY = 0) {
  const t = new THREE.Group();
  box(t, 1.2, 0.05, 0.05, P.white, 0, 0, 0);
  const tube = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 1.15, 10), new THREE.MeshBasicMaterial({ color: 0xfffdf3 }));
  tube.rotation.z = Math.PI / 2; tube.position.set(0, -0.04, 0.02);
  t.add(tube);
  t.position.set(x, y, z); t.rotation.y = rotY;
  g.add(t);
}

// ── Scenes ────────────────────────────────────────────────────────────────────
function buildRoom(g, P, n, ac, roomNo) {
  const W = { 1: 3.4, 2: 4.0, 3: 4.6, 5: 5.2 }[n];
  const D = Math.max(3.6, 0.7 + (n - 1) * 1.25 + 0.45 + 1.0);
  shell(g, P, W, D);
  // Beds: heads against the right wall, in a row from the back
  for (let i = 0; i < n; i++) bed(g, P, W / 2 - 1.0, -D / 2 + 0.72 + i * 1.25);
  // Study desks along the left wall, each with a wall lamp
  for (let i = 0; i < n; i++) studyDesk(g, P, -W / 2 + 0.3, -D / 2 + 0.95 + i * 1.0, { shelf: n === 2 });
  // Almirahs on the back wall's left side
  const sets = { 1: [1], 2: [2], 3: [2, 1], 5: [3, 2] }[n];
  let ax = -W / 2 + 0.1;
  sets.forEach((doors) => { ax += almirah(g, P, doors, ax, D) + 0.04; });
  const winX = Math.min(W / 2 - 1.0, ax + 0.8);
  backWindow(g, P, winX, D, n >= 3 ? 1.4 : 1.1);
  // Door near the front of the left wall; mirror beside it
  wallDoor(g, P, -W / 2 + 0.07, D / 2 - 0.62, roomNo);
  if (n <= 2) box(g, 0.45, 0.75, 0.02, P.mirror, W / 2 - 0.6, 1.5, -D / 2 + 0.02);
  tubeLight(g, P, 0, 2.6, -D / 2 + 0.05);
  // AC rooms get a split unit; non-AC rooms a wall fan
  let fan = null;
  if (ac) airConditioner(g, P, W / 2 - 0.12, 0);
  else fan = wallFan(g, P, W / 2 - 0.08, 0);
  return { W, D, fan };
}

function buildReception(g, P) {
  const W = 11, D = 8;
  shell(g, P, W, D, 3.2, { floorMat: mat(0xffffff, { map: tileTexture('#e4dccb', '#cbbfa8', 6), roughness: 0.4 }) });
  // Wooden-panel ceiling strip along the back (the lobby in the video has one)
  for (let i = 0; i < 18; i++) box(g, 0.5, 0.04, 0.6, P.woodLight, -W / 2 + 0.3 + i * 0.6, 3.15, -D / 2 + 0.3);
  // Reception desk
  box(g, 2.6, 1.05, 0.7, P.wood, -2.6, 0.525, -D / 2 + 1.6);
  box(g, 2.7, 0.05, 0.8, P.white, -2.6, 1.07, -D / 2 + 1.6);
  box(g, 0.5, 0.35, 0.03, mat(0x0f172a), -2.9, 1.3, -D / 2 + 1.5);
  const rs = labelSprite('RECEPTION', { size: 0.54 }); rs.position.set(-2.6, 2.4, -D / 2 + 0.2); g.add(rs);
  // Automated glass entrance on the left wall, with a biometric reader each side (in and out)
  [-0.55, 0.55].forEach((dz) => box(g, 0.04, 2.3, 1.05, P.glass, -W / 2 + 0.05, 1.15, 1.2 + dz));
  box(g, 0.1, 0.1, 2.4, P.steel, -W / 2 + 0.06, 2.35, 1.2);
  [[-0.1, 'IN'], [2.5, 'OUT']].forEach(([zz, txt]) => {
    box(g, 0.12, 1.15, 0.12, P.steel, -W / 2 + 0.4, 0.575, zz);
    box(g, 0.05, 0.24, 0.16, mat(0x0b1220), -W / 2 + 0.47, 1.25, zz);
    const scr = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.1, 0.1), new THREE.MeshBasicMaterial({ color: 0x22c55e }));
    scr.position.set(-W / 2 + 0.5, 1.28, zz); g.add(scr);
    const l = labelSprite(`Biometric ${txt}`, { size: 0.32 }); l.position.set(-W / 2 + 0.45, 1.75, zz); g.add(l);
  });
  // Two lifts on the back wall
  [1.3, 3.0].forEach((lx, i) => {
    box(g, 1.25, 2.3, 0.08, P.steel, lx, 1.15, -D / 2 + 0.05);
    box(g, 0.01, 2.25, 0.09, mat(0x6b7280), lx, 1.15, -D / 2 + 0.06);
    const l = labelSprite(`LIFT ${i + 1}`, { size: 0.36 }); l.position.set(lx, 2.6, -D / 2 + 0.2); g.add(l);
  });
  // Corridor of facility doors along the right wall
  ['Warden (24/7)', 'Visitors’ lounge', 'Sick room', 'Gym', 'Yoga room', 'Laundry', 'General store'].forEach((name, i) => {
    const z = -D / 2 + 0.7 + i * 1.1;
    wallDoor(g, P, W / 2 - 0.07, z, null, -Math.PI / 2);
    const l = labelSprite(name, { size: 0.31 }); l.position.set(W / 2 - 0.35, 2.4 + (i % 2) * 0.42, z); g.add(l);   // staggered so neighbouring labels don't overlap
  });
  // Visitors' sofa and a CCTV dome
  box(g, 2.0, 0.42, 0.8, mat(0x334155), -1.0, 0.21, 2.6); box(g, 2.0, 0.45, 0.18, mat(0x334155), -1.0, 0.62, 2.95);
  const cam = new THREE.Mesh(new THREE.SphereGeometry(0.1, 12, 8, 0, Math.PI * 2, 0, Math.PI / 2), mat(0x111827));
  cam.rotation.x = Math.PI; cam.position.set(-W / 2 + 0.3, 3.0, -D / 2 + 0.3); g.add(cam);
  return { W, D };
}

function buildDining(g, P) {
  const W = 22, D = 14, H = 3.6;
  shell(g, P, W, D, H, { floorMat: mat(0xffffff, { map: tileTexture('#d6d3cc', '#bdb8ad', 4), roughness: 0.45 }) });
  // Orange and yellow wall panels above a white dado, as in the video
  const orange = mat(0xf0892d), yellow = mat(0xf6c445);
  for (let i = 0; i < 8; i++) box(g, W / 8 - 0.05, 1.5, 0.02, i % 2 ? yellow : orange, -W / 2 + (i + 0.5) * (W / 8), 2.3, -D / 2 + 0.02);
  for (let i = 0; i < 5; i++) box(g, 0.02, 1.5, D / 5 - 0.05, i % 2 ? yellow : orange, -W / 2 + 0.02, 2.3, -D / 2 + (i + 0.5) * (D / 5));
  // White pillars
  for (let px = -1; px <= 1; px++) [-3.3, 1.1].forEach((pz) => box(g, 0.5, H, 0.5, P.white, px * 6.5, H / 2, pz));   // in the aisles between table rows
  // 50 white tables with 6 steel stools each = 300 seats (instanced)
  const tables = [], stools = [];
  for (let r = 0; r < 5; r++) for (let c = 0; c < 10; c++) {
    const x = -W / 2 + 2.0 + c * 1.95, z = -D / 2 + 2.6 + r * 2.2;
    tables.push([x, z]);
    [-0.55, 0, 0.55].forEach((dx) => { stools.push([x + dx, z - 0.6]); stools.push([x + dx, z + 0.6]); });
  }
  const tTop = new THREE.InstancedMesh(new THREE.BoxGeometry(1.7, 0.05, 0.8), P.white, tables.length);
  const tLeg = new THREE.InstancedMesh(new THREE.BoxGeometry(1.5, 0.7, 0.06), P.steel, tables.length);
  const sSeat = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.17, 0.17, 0.05, 14), P.steel, stools.length);
  const sLeg = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.03, 0.05, 0.43, 8), P.steel, stools.length);
  const m4 = new THREE.Matrix4();
  tables.forEach(([x, z], i) => { m4.makeTranslation(x, 0.75, z); tTop.setMatrixAt(i, m4); m4.makeTranslation(x, 0.38, z); tLeg.setMatrixAt(i, m4); });
  stools.forEach(([x, z], i) => { m4.makeTranslation(x, 0.46, z); sSeat.setMatrixAt(i, m4); m4.makeTranslation(x, 0.215, z); sLeg.setMatrixAt(i, m4); });
  [tTop, tLeg, sSeat, sLeg].forEach((im) => { im.castShadow = true; im.receiveShadow = true; g.add(im); });
  // Serving platform along the right wall, with steel food containers
  box(g, 0.8, 0.9, 9, mat(0x3f3f46, { roughness: 0.3 }), W / 2 - 0.5, 0.45, -1);
  for (let i = 0; i < 8; i++) cyl(g, 0.18, 0.18, 0.3, P.steel, W / 2 - 0.5, 1.05, -5 + i * 1.1);
  const sl = labelSprite('Serving counter', { size: 0.9 }); sl.position.set(W / 2 - 0.6, 2.2, -1); g.add(sl);
  // Hand-wash basins and RO water at the front-left
  for (let i = 0; i < 6; i++) { box(g, 0.5, 0.15, 0.45, P.white, -W / 2 + 0.35, 0.85, 3.0 + i * 0.6); box(g, 0.1, 0.8, 0.1, P.white, -W / 2 + 0.3, 0.4, 3.0 + i * 0.6); }
  const hw = labelSprite('Hand wash', { size: 0.78 }); hw.position.set(-W / 2 + 0.5, 1.9, 4.5); g.add(hw);
  [[-W / 2 + 0.4, 1.0], [-W / 2 + 0.4, 1.8]].forEach(([x, z], i) => {
    box(g, 0.45, 1.3, 0.45, mat(i ? 0xdc2626 : 0x2563eb), x, 0.65, z);
    const l = labelSprite(i ? 'RO · hot' : 'RO · cold', { size: 0.54 }); l.position.set(x + 0.1, 1.6, z); g.add(l);
  });
  const cap = labelSprite('300 seats', { size: 1.5 }); cap.position.set(0, 3.2, -D / 2 + 0.6); g.add(cap);
  return { W, D };
}

function buildWashroom(g, P) {
  const W = 6.4, D = 10, H = 3;
  shell(g, P, W, D, H, { floorMat: mat(0xffffff, { map: tileTexture('#9ca3af', '#7b8390', 10), roughness: 0.7 }) });
  const panel = mat(0x3a3f45, { roughness: 0.45 }), door = mat(0x4a5058, { roughness: 0.4 });
  const tile = mat(0xf2f3f4, { roughness: 0.3 });
  box(g, 0.02, 2.1, D, tile, -W / 2 + 0.01, 1.05, 0); box(g, 0.02, 2.1, D, tile, W / 2 - 0.01, 1.05, 0);
  // Five shower cubicles on the left, five toilets on the right (separate, as in the video)
  [[-1, 'Shower'], [1, 'WC']].forEach(([side, kind]) => {
    for (let i = 0; i < 5; i++) {
      const z = -D / 2 + 2.6 + i * 1.3, x = side * (W / 2 - 0.75);
      box(g, 1.5, 2.1, 0.04, panel, x, 1.15, z - 0.65);
      box(g, 0.04, 2.0, 1.2, door, x - side * 0.75, 1.1, z);
      box(g, 0.02, 0.12, 0.03, P.steel, x - side * 0.73, 1.05, z + 0.4);
      if (kind === 'Shower') { cyl(g, 0.1, 0.1, 0.02, P.steel, side * (W / 2 - 0.25), 2.1, z); }
      else { box(g, 0.45, 0.4, 0.6, P.white, side * (W / 2 - 0.45), 0.2, z); }
    }
    box(g, 1.5, 2.1, 0.04, panel, side * (W / 2 - 0.75), 1.15, -D / 2 + 2.6 + 4 * 1.3 + 0.65);
    const l = labelSprite(kind === 'Shower' ? 'Showers' : 'Toilets', { size: 0.44 }); l.position.set(side * (W / 2 - 0.8), 2.6, 0); g.add(l);
  });
  // Wash basins with mirrors along the back wall
  for (let i = 0; i < 4; i++) {
    const x = -1.5 + i * 1.0;
    box(g, 0.7, 0.12, 0.5, P.white, x, 0.85, -D / 2 + 0.3);
    box(g, 0.6, 0.8, 0.02, P.mirror, x, 1.6, -D / 2 + 0.02);
  }
  const bl = labelSprite('Wash basins', { size: 0.41 }); bl.position.set(0, 2.4, -D / 2 + 0.3); g.add(bl);
  // Accessible washroom at the front left, wider, with a toilet and a grab bar
  box(g, 0.04, 2.0, 1.4, door, -W / 2 + 1.5, 1.1, D / 2 - 0.85);
  box(g, 0.45, 0.4, 0.6, P.white, -W / 2 + 0.45, 0.2, D / 2 - 0.9);
  box(g, 0.04, 0.04, 0.8, P.steel, -W / 2 + 0.06, 0.85, D / 2 - 0.9);
  const al = labelSprite('♿ Accessible', { size: 0.37, bg: 'rgba(30,64,175,0.92)' }); al.position.set(-W / 2 + 0.8, 2.4, D / 2 - 0.85); g.add(al);
  return { W, D };
}

// ── Component ─────────────────────────────────────────────────────────────────
export default function HostelInterior3DModal({ hostelId = 'boyshostel', onClose }) {
  const hostel = HOSTELS[hostelId] || HOSTELS.boyshostel;
  const mountRef = useRef(null);
  const [sceneKey, setSceneKey] = useState('r3');
  const [ac, setAc] = useState(false);
  const scene = SCENES.find((s) => s.key === sceneKey);
  const isRoom = Boolean(scene.beds);

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose?.(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  useEffect(() => {
    const el = mountRef.current;
    if (!el) return undefined;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(el.clientWidth, el.clientHeight);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    el.appendChild(renderer.domElement);

    const s = new THREE.Scene();
    s.background = new THREE.Color(0x10151d);
    const P = palette();
    const g = new THREE.Group();
    s.add(g);

    let info;
    const roomNo = hostelId === 'girlshostel' ? 'G-214' : 'B-125';
    if (scene.beds) info = buildRoom(g, P, scene.beds, ac, roomNo);
    else if (sceneKey === 'reception') info = buildReception(g, P);
    else if (sceneKey === 'dining') info = buildDining(g, P);
    else info = buildWashroom(g, P);

    s.add(new THREE.HemisphereLight(0xfff8ee, 0x3a3530, 1.1));
    const sun = new THREE.DirectionalLight(0xfff4e0, 1.6);
    const span = Math.max(info.W, info.D);
    sun.position.set(span * 0.4, span * 1.1, span * 0.9);
    sun.castShadow = true;
    sun.shadow.mapSize.set(1024, 1024);
    Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span, near: 0.5, far: span * 4 });
    s.add(sun);
    const warm = new THREE.PointLight(0xffe2b0, 0.8, span * 2);
    warm.position.set(0, 2.6, 0);
    s.add(warm);

    const camera = new THREE.PerspectiveCamera(48, el.clientWidth / el.clientHeight, 0.05, 200);
    const dist = span * (isRoom ? 1.05 : 0.95);
    camera.position.set(span * 0.12, dist * 0.85, dist * 1.0);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(0, isRoom ? 0.8 : 1.0, 0);
    controls.enableDamping = true;
    controls.maxPolarAngle = Math.PI * 0.47;
    controls.minDistance = 2;
    controls.maxDistance = span * 2.4;
    controls.update();

    let raf = 0;
    const tick = () => {
      if (info.fan) info.fan.userData.spin.rotation.x += 0.35;
      controls.update();
      renderer.render(s, camera);
      raf = requestAnimationFrame(tick);
    };
    tick();

    const ro = new ResizeObserver(() => {
      if (!el.clientWidth || !el.clientHeight) return;
      camera.aspect = el.clientWidth / el.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(el.clientWidth, el.clientHeight);
    });
    ro.observe(el);

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      s.traverse((o) => {
        o.geometry?.dispose?.();
        const ms = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
        ms.forEach((m) => { m.map?.dispose?.(); m.dispose?.(); });
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [sceneKey, ac, hostelId, isRoom, scene.beds]);

  const groups = ['Rooms', 'Common areas'];
  return (
    <div className="keep-dark fixed inset-0 z-[80] flex items-center justify-center bg-black/70 p-2 sm:p-5" role="dialog" aria-modal="true" aria-label={`${hostel.name} in 3D`}>
      <div className="flex h-full max-h-[860px] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#0f141b] text-[#e8e6dd] lg:flex-row">
        {/* 3D view */}
        {/* Stacked (narrow): the view takes ~half the height and the panel below scrolls; side by side (lg): view fills */}
        <div className="relative h-[48%] min-h-[220px] shrink-0 lg:h-auto lg:min-h-0 lg:flex-1">
          <div ref={mountRef} className="absolute inset-0" />
          <div className="pointer-events-none absolute left-3 top-3 rounded-lg bg-black/55 px-3 py-2">
            <p className="text-sm font-bold text-white">{hostel.name} · {scene.label}{isRoom ? ` · ${ac ? 'AC' : 'non-AC'}` : ''}</p>
            <p className="text-[11px] text-slate-300">Drag to look around · scroll to zoom</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close the hostel view"
            className="absolute right-3 top-3 grid h-9 w-9 place-items-center rounded-lg bg-black/55 text-slate-200 transition hover:bg-black/75 hover:text-white">
            <X size={18} />
          </button>
        </div>

        {/* Side panel */}
        <aside className="flex min-h-0 w-full flex-1 flex-col gap-4 overflow-y-auto overscroll-contain border-t border-white/10 p-4 lg:w-80 lg:flex-none lg:border-l lg:border-t-0">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-400">MVSR hostels</p>
            <h2 className="mt-1 flex items-center gap-2 text-lg font-bold text-white">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: hostel.color }} />{hostel.name}
            </h2>
            <p className="mt-1 text-xs text-slate-300">{hostel.floors} · {hostel.beds} beds ({hostel.perFloor} per floor)</p>
            {hostel.extra && <p className="mt-1 text-xs text-slate-400">{hostel.extra}</p>}
          </div>

          {groups.map((grp) => (
            <div key={grp}>
              <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-400">{grp}</p>
              <div className="grid grid-cols-2 gap-1.5">
                {SCENES.filter((x) => x.group === grp).map((x) => {
                  const Icon = x.icon || BedDouble;
                  const on = x.key === sceneKey;
                  return (
                    <button key={x.key} type="button" onClick={() => setSceneKey(x.key)} aria-pressed={on}
                      className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-left text-xs font-semibold transition ${on ? 'border-[#3563e9] bg-[#3563e9]/20 text-white' : 'border-white/10 text-slate-300 hover:bg-white/5'}`}>
                      <Icon size={14} className="shrink-0" />{x.label}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}

          {isRoom && (
            <div className="flex rounded-lg border border-white/10 p-1" role="group" aria-label="Room cooling">
              {[[false, 'Non-AC', Fan], [true, 'AC', Snowflake]].map(([val, txt, Icon]) => (
                <button key={txt} type="button" onClick={() => setAc(val)} aria-pressed={ac === val}
                  className={`flex flex-1 items-center justify-center gap-1.5 rounded-md py-1.5 text-xs font-semibold transition ${ac === val ? 'bg-[#3563e9] text-white' : 'text-slate-300 hover:bg-white/5'}`}>
                  <Icon size={13} />{txt}
                </button>
              ))}
            </div>
          )}

          <div className="rounded-lg border border-white/10 p-3">
            <p className="mb-2 flex items-center gap-1.5 text-xs font-bold text-white"><DoorOpen size={14} />{scene.label}</p>
            <ul className="space-y-1.5 text-xs leading-relaxed text-slate-300">
              {scene.facts.map((f) => <li key={f} className="flex gap-2"><span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-slate-400" />{f}</li>)}
            </ul>
            {isRoom && <p className="mt-2 text-[11px] text-slate-400">Rooms come in four sizes (1, 2, 3 and 5 beds), each with or without AC. Wi-Fi throughout; a common study room and RO water (hot and cold) on every floor.</p>}
          </div>

          <p className="mt-auto text-[11px] text-slate-500">Modelled on MVSR’s hostel tour video. Layouts are approximate.</p>
        </aside>
      </div>
    </div>
  );
}
