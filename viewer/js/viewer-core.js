// CoinViewer shared 3D core.
// Used by BOTH the public viewer (viewer/js/app.js) and the admin preview (admin/ui/admin.js),
// so what you preview in the admin is exactly what visitors see.
//
// An "item" is one entry of collection.json:
//   { id, kind: 'coin'|'note', aspect, images: { front: {full, small, normal}, back: {...} }, render: {...} }

import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const PI = Math.PI;

export const METALS = {
  gold:        { label: 'Gold',          metalness: 0.85, roughness: 0.32 },
  silver:      { label: 'Silver',        metalness: 0.80, roughness: 0.30 },
  bronze:      { label: 'Bronze/copper', metalness: 0.70, roughness: 0.45 },
  brass:       { label: 'Brass',         metalness: 0.80, roughness: 0.38 },
  cupronickel: { label: 'Copper-nickel', metalness: 0.75, roughness: 0.38 },
  aluminium:   { label: 'Aluminium',     metalness: 0.60, roughness: 0.50 },
  bimetal:     { label: 'Bimetallic',    metalness: 0.80, roughness: 0.34 },
  matte:       { label: 'Matte/worn',    metalness: 0.40, roughness: 0.65 },
};
export const EDGES = { reeded: 'Reeded', plain: 'Plain', lettered: 'Lettered', segmented: 'Segmented reeding' };

export const DEFAULT_RENDER = {
  relief: 1, metal: 'silver', edge: 'reeded', thick: 0.14, align: 'medal',
  curl: 0.12, edgeColor: '#bdbdbd', exposure: 1,
};

/* ---------- shared resources ---------- */
const loader = new THREE.TextureLoader();
loader.setCrossOrigin('anonymous'); // needed for images on the Google Cloud bucket (bucket must allow CORS)
const texCache = new Map();
function loadTex(url, srgb) {
  if (!url) return null;
  const key = url + (srgb ? '|s' : '|l');
  if (!texCache.has(key)) {
    const t = loader.load(url);
    t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    t.anisotropy = 8;
    texCache.set(key, t);
  }
  return texCache.get(key);
}
export function forgetTextures(prefix = '') {
  for (const [k, t] of texCache) if (k.startsWith(prefix)) { t.dispose(); texCache.delete(k); }
}

function edgeCanvas(type, color) {
  const W = 1024, H = 48;
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const x = c.getContext('2d');
  // height map in grey
  x.fillStyle = 'rgb(150,150,150)'; x.fillRect(0, 0, W, H);
  if (type === 'reeded' || type === 'segmented') {
    const n = 200;
    for (let i = 0; i < n; i++) {
      if (type === 'segmented' && Math.floor(i / 25) % 2) continue;
      x.fillStyle = i % 2 ? 'rgb(205,205,205)' : 'rgb(95,95,95)';
      x.fillRect(i * W / n, 0, W / n, H);
    }
  }
  if (type === 'lettered') {
    x.fillStyle = 'rgb(215,215,215)'; x.font = '700 24px Georgia,serif'; x.textBaseline = 'middle';
    for (let i = 0; i < 4; i++) x.fillText('★  ★  ★  ★', i * 256 + 40, H / 2);
  }
  x.fillStyle = 'rgb(60,60,60)'; x.fillRect(0, 0, W, 3); x.fillRect(0, H - 3, W, 3);
  const hd = x.getImageData(0, 0, W, H);
  // normal map
  const nc = document.createElement('canvas'); nc.width = W; nc.height = H;
  const nx = nc.getContext('2d'), o = nx.createImageData(W, H), d = hd.data, k = 5;
  const at = (X, Y) => d[((Math.max(0, Math.min(H - 1, Y))) * W + ((X + W) % W)) * 4] / 255;
  for (let y = 0; y < H; y++) for (let X = 0; X < W; X++) {
    const a = -(at(X + 1, y) - at(X - 1, y)) * k, b = (at(X, y + 1) - at(X, y - 1)) * k, l = Math.hypot(a, b, 1), i = (y * W + X) * 4;
    o.data[i] = (a / l * .5 + .5) * 255; o.data[i + 1] = (b / l * .5 + .5) * 255; o.data[i + 2] = (1 / l * .5 + .5) * 255; o.data[i + 3] = 255;
  }
  nx.putImageData(o, 0, 0);
  // colour map: tint by edge colour, modulated by height
  const col = new THREE.Color(color || '#bdbdbd');
  const cc = document.createElement('canvas'); cc.width = W; cc.height = H;
  const cx = cc.getContext('2d'), co = cx.createImageData(W, H);
  for (let i = 0; i < d.length; i += 4) {
    const f = 0.55 + 0.6 * d[i] / 255;
    co.data[i] = Math.min(255, col.r * 255 * f); co.data[i + 1] = Math.min(255, col.g * 255 * f); co.data[i + 2] = Math.min(255, col.b * 255 * f); co.data[i + 3] = 255;
  }
  cx.putImageData(co, 0, 0);
  const map = new THREE.CanvasTexture(cc); map.colorSpace = THREE.SRGBColorSpace;
  const nrm = new THREE.CanvasTexture(nc);
  return { map, nrm };
}

function curlGeo(w, h, c, backSide) {
  const geo = new THREE.PlaneGeometry(w, h, 48, 1), p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const xn = p.getX(i) / (w / 2), z = c * xn * xn - c * 0.5;
    p.setZ(i, backSide ? -z + 0.003 : z + 0.003);
  }
  geo.computeVertexNormals();
  return geo;
}

/* Build a 3D object for an item. quality: 'full' (detail view) or 'small' (gallery). */
export function buildObject(item, quality = 'full') {
  const r = { ...DEFAULT_RENDER, ...(item.render || {}) };
  const img = item.images || {};
  const pick = side => img[side] && (img[side][quality] || img[side].full);
  const grp = new THREE.Group();
  if (item.kind === 'note') {
    const w = 2.2, h = w * (item.aspect || 0.48);
    const mat = side => new THREE.MeshStandardMaterial({ map: loadTex(pick(side), true), metalness: 0, roughness: 0.85, side: THREE.FrontSide });
    const front = new THREE.Mesh(curlGeo(w, h, r.curl, false), mat('front'));
    const back = new THREE.Mesh(curlGeo(w, h, r.curl, true), mat('back'));
    back.rotation.y = PI;
    grp.add(front, back);
    grp.userData = { kind: 'note', front, back, w, h };
  } else {
    const mat = side => new THREE.MeshStandardMaterial({
      map: loadTex(pick(side), true),
      normalMap: loadTex(img[side]?.normal, false),
      metalness: 0.8, roughness: 0.3,
    });
    const front = new THREE.Mesh(new THREE.CircleGeometry(1, 128), mat('front'));
    const back = new THREE.Mesh(new THREE.CircleGeometry(1, 128), mat('back'));
    const edgeMat = new THREE.MeshStandardMaterial({ metalness: 0.8, roughness: 0.35 });
    const edge = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, 0.1, 128, 1, true), edgeMat);
    edge.rotation.x = PI / 2;
    grp.add(front, back, edge);
    grp.userData = { kind: 'coin', front, back, edge };
  }
  applyRender(grp, r);
  return grp;
}

/* Apply look settings (relief, metal, edge, thickness, flip alignment, curl) to a built object. */
export function applyRender(grp, render) {
  const r = { ...DEFAULT_RENDER, ...render }, u = grp.userData, prev = u.render || {};
  if (u.kind === 'coin') {
    const m = METALS[r.metal] || METALS.silver;
    for (const mesh of [u.front, u.back, u.edge]) {
      mesh.material.metalness = m.metalness; mesh.material.roughness = m.roughness;
      mesh.material.envMapIntensity = r.exposure;
    }
    for (const mesh of [u.front, u.back]) if (mesh.material.normalScale) mesh.material.normalScale.set(r.relief, r.relief);
    if (prev.edge !== r.edge || prev.edgeColor !== r.edgeColor) {
      const { map, nrm } = edgeCanvas(r.edge, r.edgeColor);
      u.edge.material.map?.dispose(); u.edge.material.normalMap?.dispose();
      u.edge.material.map = map; u.edge.material.normalMap = nrm; u.edge.material.needsUpdate = true;
    }
    u.front.position.z = r.thick / 2; u.back.position.z = -r.thick / 2; u.edge.scale.y = r.thick / 0.1;
    if (r.align === 'coin') u.back.rotation.set(PI, 0, 0); else u.back.rotation.set(0, PI, 0);
  } else {
    if (prev.curl !== r.curl) {
      u.front.geometry.dispose(); u.back.geometry.dispose();
      u.front.geometry = curlGeo(u.w, u.h, r.curl, false); u.back.geometry = curlGeo(u.w, u.h, r.curl, true);
    }
    for (const mesh of [u.front, u.back]) mesh.material.envMapIntensity = r.exposure;
  }
  u.render = r;
}

function makeRenderer(canvas) {
  const rd = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  rd.setClearColor(0, 0);
  rd.toneMapping = THREE.ACESFilmicToneMapping;
  rd.toneMappingExposure = 1.0;
  return rd;
}
function makeScene(rd) {
  const s = new THREE.Scene();
  const pm = new THREE.PMREMGenerator(rd);
  s.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture;
  pm.dispose();
  const key = new THREE.DirectionalLight(0xfff2e6, 2.2); key.position.set(-3, 4, 5); s.add(key);
  const rim = new THREE.DirectionalLight(0xffd8cc, 0.7); rim.position.set(4, -2, 3); s.add(rim);
  return s;
}
function fitZ(cam, kind, aspectNote = 0.48) {
  const t = Math.tan(cam.fov * PI / 360);
  const w = kind === 'note' ? 2.3 : 2, h = kind === 'note' ? 2.3 * aspectNote : 2;
  return Math.max(h / (2 * t * 0.78), w / (2 * t * 0.78 * cam.aspect)) + 0.15;
}

/* ---------- interactive stage (detail view, admin preview) ---------- */
export function createStage(canvas, { onSide, reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches } = {}) {
  const rd = makeRenderer(canvas);
  rd.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = makeScene(rd), cam = new THREE.PerspectiveCamera(30, 1, 0.1, 50);
  const V = { item: null, obj: null, rot: { x: 0, y: 0 }, tg: { x: 0, y: 0 }, vel: { x: 0, y: 0 }, zoom: 1, drag: false, last: 0, side: '' };
  const el = canvas.parentElement;
  const ro = new ResizeObserver(() => {
    const w = el.clientWidth, h = el.clientHeight; if (!w || !h) return;
    rd.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix();
  });
  ro.observe(el);

  const ptrs = new Map(); let pinch0 = 0, zoom0 = 1;
  const clampZ = z => Math.min(3, Math.max(0.7, z));
  el.addEventListener('pointerdown', e => {
    el.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
    V.drag = true; V.vel = { x: 0, y: 0 };
    if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch0 = Math.hypot(a.x - b.x, a.y - b.y); zoom0 = V.zoom; }
  });
  el.addEventListener('pointermove', e => {
    const p = ptrs.get(e.pointerId); if (!p) return;
    if (ptrs.size === 2) { p.x = e.clientX; p.y = e.clientY; const [a, b] = [...ptrs.values()]; V.zoom = clampZ(zoom0 * Math.hypot(a.x - b.x, a.y - b.y) / pinch0); return; }
    const dx = (e.clientX - p.x) * 0.009, dy = (e.clientY - p.y) * 0.009; p.x = e.clientX; p.y = e.clientY;
    V.tg.y += dx; V.tg.x += dy; V.rot.y += dx; V.rot.x += dy; V.vel = { x: dy, y: dx }; V.last = performance.now();
  });
  const up = e => { ptrs.delete(e.pointerId); if (!ptrs.size) V.drag = false; };
  el.addEventListener('pointerup', up); el.addEventListener('pointercancel', up);
  el.addEventListener('wheel', e => { e.preventDefault(); V.zoom = clampZ(V.zoom * Math.exp(-e.deltaY * 0.0015)); }, { passive: false });
  el.addEventListener('keydown', e => {
    const m = { ArrowLeft: ['y', -0.4], ArrowRight: ['y', 0.4], ArrowUp: ['x', -0.4], ArrowDown: ['x', 0.4] }[e.key];
    if (m) { V.tg[m[0]] += m[1]; e.preventDefault(); }
    else if (e.key === 'f' || e.key === 'F') api.flip();
    else if (e.key === '+' || e.key === '=') V.zoom = clampZ(V.zoom * 1.15);
    else if (e.key === '-') V.zoom = clampZ(V.zoom / 1.15);
    else return;
    V.last = performance.now();
  });

  let raf = 0, running = true;
  const normal = new THREE.Vector3();
  function frame(t) {
    raf = requestAnimationFrame(frame);
    if (!V.obj || !running) return;
    if (!V.drag) {
      V.tg.x += V.vel.x; V.tg.y += V.vel.y; V.vel.x *= 0.92; V.vel.y *= 0.92;
      if (!reduceMotion && t - V.last > 4000) V.tg.y += 0.0025;
    }
    V.rot.x += (V.tg.x - V.rot.x) * 0.12; V.rot.y += (V.tg.y - V.rot.y) * 0.12;
    V.obj.rotation.set(V.rot.x, V.rot.y, 0);
    normal.set(0, 0, 1).applyEuler(V.obj.rotation);
    const side = normal.z >= 0 ? 'front' : 'back';
    if (side !== V.side) { V.side = side; onSide && onSide(side, V.item); }
    cam.position.set(0, 0, fitZ(cam, V.item.kind, V.item.aspect) / V.zoom);
    rd.render(scene, cam);
  }
  raf = requestAnimationFrame(frame);
  const wrapA = a => Math.atan2(Math.sin(a), Math.cos(a));

  const api = {
    setItem(item) {
      if (V.obj) { scene.remove(V.obj); disposeObj(V.obj); }
      V.item = item; V.obj = buildObject(item, 'full'); scene.add(V.obj);
      V.rot = { x: 0, y: 0 }; V.tg = { x: 0, y: 0 }; V.vel = { x: 0, y: 0 }; V.zoom = 1; V.last = performance.now(); V.side = '';
    },
    setRender(render) { if (V.obj) { V.item.render = { ...V.item.render, ...render }; applyRender(V.obj, V.item.render); } },
    flip() {
      if (!V.item) return;
      const ax = V.item.kind === 'coin' && (V.item.render?.align === 'coin') ? 'x' : 'y';
      V.tg[ax] += PI; V.last = performance.now();
    },
    reset() { V.rot.x = wrapA(V.rot.x); V.rot.y = wrapA(V.rot.y); V.tg = { x: 0, y: 0 }; V.vel = { x: 0, y: 0 }; V.zoom = 1; },
    pause(p) { running = !p; },
    dispose() { cancelAnimationFrame(raf); ro.disconnect(); if (V.obj) disposeObj(V.obj); rd.dispose(); },
  };
  return api;
}

function disposeObj(o) {
  o.traverse(m => {
    if (m.geometry) m.geometry.dispose();
    if (m.material) { // keep cached photo textures, drop generated edge textures
      if (m === o.userData.edge) { m.material.map?.dispose(); m.material.normalMap?.dispose(); }
      m.material.dispose();
    }
  });
}

/* ---------- gallery thumbnails: one hidden renderer draws every visible card ---------- */
export function createThumbRenderer(size = 320) {
  const canvas = document.createElement('canvas'); canvas.width = canvas.height = size;
  const rd = makeRenderer(canvas); rd.setPixelRatio(1); rd.setSize(size, size, false);
  const scene = makeScene(rd), cam = new THREE.PerspectiveCamera(30, 1, 0.1, 50);
  const objs = new Map();
  return {
    draw(item, ctx, angle) {
      let o = objs.get(item.id);
      if (!o) { o = buildObject(item, 'small'); objs.set(item.id, o); scene.add(o); }
      for (const v of objs.values()) v.visible = v === o;
      o.rotation.set(item.kind === 'coin' ? 0.25 : 0.15, angle, 0);
      cam.position.set(0, 0, fitZ(cam, item.kind, item.aspect) + (item.kind === 'note' ? 0.3 : 0));
      rd.render(scene, cam);
      ctx.clearRect(0, 0, size, size); ctx.drawImage(canvas, 0, 0);
    },
    refresh(item) { const o = objs.get(item.id); if (o) applyRender(o, item.render); },
    forget(id) { const o = objs.get(id); if (o) { scene.remove(o); disposeObj(o); objs.delete(id); } },
  };
}
