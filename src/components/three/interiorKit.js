// interiorKit — small shared helpers for the room-interior 3D viewers (hostel rooms, Mech & EEE block):
// materials, canvas textures, text labels, box/cylinder builders and a renderer + orbit-camera setup
// that cleans up everything it created.
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export const mat = (color, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.82, ...o });

export function canvasTexture(w, h, draw, repeat) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(repeat[0], repeat[1]); }
  t.anisotropy = 4;
  return t;
}

export const tileTexture = (base, line, n = 8) => canvasTexture(256, 256, (g, w, h) => {
  g.fillStyle = base; g.fillRect(0, 0, w, h);
  g.strokeStyle = line; g.lineWidth = 2;
  for (let i = 0; i <= n; i++) {
    const p = (i / n) * w;
    g.beginPath(); g.moveTo(p, 0); g.lineTo(p, h); g.stroke();
    g.beginPath(); g.moveTo(0, p); g.lineTo(w, p); g.stroke();
  }
});

/** A text label that always faces the camera and draws on top. `size` is its height in world units. */
export function labelSprite(text, { size = 0.32, bg = 'rgba(15,23,42,0.86)', fg = '#ffffff' } = {}) {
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

export function box(parent, w, h, d, material, x, y, z) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material);
  m.position.set(x, y, z);
  m.castShadow = true; m.receiveShadow = true;
  parent.add(m);
  return m;
}

export function cyl(parent, rTop, rBot, h, material, x, y, z, seg = 16) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(rTop, rBot, h, seg), material);
  m.position.set(x, y, z);
  m.castShadow = true; m.receiveShadow = true;
  parent.add(m);
  return m;
}

/**
 * Renderer, lights and an orbit camera framed on a scene `span` metres across, mounted in `el`.
 * `onFrame` runs every frame. Returns { scene, camera, controls, renderer, dispose }.
 */
export function createViewer(el, { span, target = [0, 1, 0], distance = 1, onFrame } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(el.clientWidth, el.clientHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  el.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x10151d);
  scene.add(new THREE.HemisphereLight(0xfff8ee, 0x3a3530, 1.1));
  const sun = new THREE.DirectionalLight(0xfff4e0, 1.6);
  sun.position.set(span * 0.4, span * 1.1, span * 0.9);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span, near: 0.5, far: span * 4 });
  scene.add(sun);
  const warm = new THREE.PointLight(0xffe2b0, 0.6, span * 2);
  warm.position.set(0, 2.8, 0);
  scene.add(warm);

  const camera = new THREE.PerspectiveCamera(48, el.clientWidth / Math.max(1, el.clientHeight), 0.05, span * 10);
  const d = span * distance;
  camera.position.set(span * 0.12, d * 0.85, d);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(...target);
  controls.enableDamping = true;
  controls.maxPolarAngle = Math.PI * 0.47;
  controls.minDistance = 2;
  controls.maxDistance = span * 2.6;
  controls.update();

  let raf = 0;
  const tick = () => {
    onFrame?.();
    controls.update();
    renderer.render(scene, camera);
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

  const dispose = () => {
    cancelAnimationFrame(raf);
    ro.disconnect();
    controls.dispose();
    scene.traverse((o) => {
      o.geometry?.dispose?.();
      const ms = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
      ms.forEach((m) => { m.map?.dispose?.(); m.dispose?.(); });
    });
    renderer.dispose();
    renderer.domElement.remove();
  };
  return { scene, camera, controls, renderer, dispose };
}
