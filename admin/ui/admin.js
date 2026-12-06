// CoinViewer admin UI. The 3D preview uses the same viewer-core.js as the public site.
import { createStage, createThumbRenderer, METALS, EDGES } from '/viewer/js/viewer-core.js';

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clone = o => JSON.parse(JSON.stringify(o));

async function api(path, opts = {}) {
  const init = { ...opts };
  if (opts.json !== undefined) { init.body = JSON.stringify(opts.json); init.headers = { 'Content-Type': 'application/json' }; delete init.json; }
  const r = await fetch(path, init);
  let data = null; try { data = await r.json(); } catch { }
  if (!r.ok) throw new Error((data && (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail))) || r.statusText);
  return data;
}
function busy(btn, on, label) {
  if (!btn) return;
  if (on) { btn.dataset.l = btn.textContent; btn.textContent = label || btn.textContent; btn.classList.add('spin'); btn.disabled = true; }
  else { btn.textContent = btn.dataset.l || btn.textContent; btn.classList.remove('spin'); btn.disabled = false; }
}

let items = [], cur = null;
const edit = {}; // side -> crop spec being edited
const stage = createStage($('#dc'), {
  onSide: (side, it) => { $('#sideLbl').textContent = it.kind === 'coin' ? (side === 'front' ? 'Obverse' : 'Reverse') : (side === 'front' ? 'Front' : 'Back'); },
});

/* ---------- status pills ---------- */
async function loadStatus() {
  try {
    const s = await api('/api/status');
    $('#pills').innerHTML = [['AI', s.ollama], ['Numista', s.numista], ['Bucket', s.bucket], ['Git', s.git]]
      .map(([n, v]) => `<span class="pill ${v.ok ? 'ok' : ''}" title="${esc(v.msg)}">${esc(v.ok ? n : v.msg)}</span>`).join('');
  } catch { $('#pills').innerHTML = '<span class="pill">Server not reachable</span>'; }
}

/* ---------- item list ---------- */
function badge(i) {
  if (!i.public) return '<span class="badge">Draft</span>';
  if (!i.published_hash) return '<span class="badge chg">Not yet published</span>';
  return i.changed ? '<span class="badge chg">Changed</span>' : '<span class="badge live">On site</span>';
}
function renderList() {
  const q = $('#filter').value.trim().toLowerCase();
  const list = items.filter(i => !q || JSON.stringify(i.fields).toLowerCase().includes(q));
  $('#items').innerHTML = list.map(i => `<div class="it ${cur && cur.id === i.id ? 'on' : ''}" data-id="${esc(i.id)}" tabindex="0" role="button">
    ${i.urls.crops.front ? `<img src="${esc(i.urls.crops.front)}" alt="">` : '<img alt="">'}
    <div><b>${esc(i.fields.name || 'Untitled ' + (i.kind === 'note' ? 'banknote' : 'coin'))}</b><small>${esc([i.fields.country, i.fields.year].filter(Boolean).join(', ') || ' ')}</small>${badge(i)}</div></div>`).join('')
    || '<p class="help">No items yet.</p>';
}
$('#filter').addEventListener('input', renderList);
$('#items').addEventListener('click', e => { const el = e.target.closest('.it'); if (el) location.hash = 'item-' + el.dataset.id; });
$('#items').addEventListener('keydown', e => { const el = e.target.closest('.it'); if (el && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); location.hash = 'item-' + el.dataset.id; } });

function setCur(item, { full = true } = {}) {
  cur = item;
  const i = items.findIndex(x => x.id === item.id);
  if (i >= 0) items[i] = item; else items.unshift(item);
  renderList();
  if (full) renderEditor(); else renderState();
}
async function select(id) {
  await flush();
  const it = items.find(x => x.id === id);
  if (!it) { location.hash = ''; return; }
  setCur(it);
  // Coins made before the smoother relief maps: rebuild them once (soft detail, strength 1).
  if (it.kind === 'coin' && !it.render.reliefDetail && it.images && it.images.front) {
    try { const res = await api(`/api/items/${it.id}/relief`, { method: 'POST', json: { detail: 'soft', resetStrength: true } }); if (cur && cur.id === res.id) setCur(res); }
    catch (e) { /* keep the old map */ }
  }
}

/* ---------- autosave ---------- */
let pending = null, timer = 0;
function saveSoon(patch) {
  pending = pending || {};
  for (const [k, v] of Object.entries(patch)) pending[k] = (v && typeof v === 'object' && !Array.isArray(v)) ? { ...(pending[k] || {}), ...v } : v;
  clearTimeout(timer); timer = setTimeout(flush, 700);
  $('#savedF').textContent = 'Saving…';
}
async function flush() {
  clearTimeout(timer);
  if (!pending || !cur) return;
  const p = pending; pending = null;
  try { const res = await api(`/api/items/${cur.id}`, { method: 'PUT', json: p }); setCur(res, { full: false }); $('#savedF').textContent = 'Saved'; }
  catch (e) { $('#savedF').textContent = 'Not saved: ' + e.message; }
}
addEventListener('beforeunload', () => { if (pending) flush(); });

/* ---------- editor ---------- */
function renderEditor() {
  $('#work').hidden = !cur;
  if (!cur) return;
  renderSides(); renderClues(); renderFields(); renderHistory(); renderLook(); renderState();
  $('#public').checked = !!cur.public;
  stage.setItem(clone(cur.preview));
  $('#nq').value = [cur.fields.country, cur.fields.denom, cur.fields.year].filter(Boolean).join(' ');
}
function renderState() {
  const c = cur; if (!c) return;
  $('#state').textContent = !c.public ? 'Draft, not on the site' : !c.published_hash ? 'Appears on next publish' : c.changed ? 'On site, changed since publish' : 'On site, up to date';
}

/* ----- photos + crop ----- */
function renderSides() {
  const kind = cur.kind;
  $('#sides').innerHTML = ['front', 'back'].map(side => {
    const spec = cur.crop[side];
    const title = kind === 'coin' ? (side === 'front' ? 'Obverse (front)' : 'Reverse (back)') : (side === 'front' ? 'Front' : 'Back');
    if (!spec) {
      const other = Object.keys(cur.photos)[0];
      return `<div class="sidebox"><h3>${title}</h3><div class="missing">No ${side} found yet.<div class="sidebtns" style="justify-content:center">
        <span class="btn small file">Upload ${side} photo<input type="file" accept="image/*" data-up="${side}"></span>
        ${other ? `<button class="btn small ghost" data-mark="${side}" data-src="${other}">Mark it on the ${other} photo</button>` : ''}</div></div></div>`;
    }
    edit[side] = clone(spec);
    const ph = cur.photos[spec.source];
    return `<div class="sidebox"><h3>${title}</h3>
      <div class="photo"><img src="${esc(cur.urls.photos[spec.source])}" alt="">
      <svg viewBox="0 0 ${ph.w} ${ph.h}" preserveAspectRatio="none" data-side="${side}"></svg></div>
      ${kind === 'coin'
        ? `<div class="sidectl"><label for="rot-${side}">Angle</label><input type="range" id="rot-${side}" data-rot="${side}" min="-180" max="180" step="0.5" value="${spec.rotation || 0}"><output id="ro-${side}">${spec.rotation || 0}°</output></div>`
        : `<div class="sidebtns"><button class="btn small ghost" data-turn="${side}" data-d="-90">Turn left</button><button class="btn small ghost" data-turn="${side}" data-d="90">Turn right</button><span class="help" id="ro-${side}" style="margin:0">${spec.rotation || 0}°</span></div>`}
      <div class="sidebtns"><button class="btn small main" data-apply="${side}">Apply</button>
        <span class="btn small ghost file">Replace photo<input type="file" accept="image/*" data-up="${side}"></span></div>
      <div class="result">${cur.urls.crops[side] ? `<img src="${esc(cur.urls.crops[side])}" alt="Cropped ${side}">` : ''}<span>Detected by: ${esc(spec.method || 'you')}. Result shown left.</span></div>
      ${colourHTML(side)}</div>`;
  }).join('');
  document.querySelectorAll('#sides svg').forEach(svg => { drawOverlay(svg); hookOverlay(svg); });
  ['front', 'back'].forEach(side => { if (cur.crop[side]) initColour(side); });
}

/* ----- colour correction (same maths as server/color.py) ----- */
const CDEF = { warmth: 0, tint: 0, exposure: 0, contrast: 0, saturation: 1 };
const CSL = [['warmth', 'Warmth', -1, 1], ['tint', 'Tint', -1, 1], ['exposure', 'Brightness', -1, 1], ['contrast', 'Contrast', -0.5, 1], ['saturation', 'Colour amount', 0, 2]];
const col = {}, colRaw = {}, colOpen = new Set();
const isDefault = a => Object.keys(CDEF).every(k => Math.abs((a[k] ?? CDEF[k]) - CDEF[k]) < 1e-4);
function colourHTML(side) {
  const a = col[side] = { ...CDEF, ...((cur.adjust || {})[side] || {}) }, adj = !isDefault(a);
  return `<details class="colour" data-cside="${side}"${adj || colOpen.has(side) ? ' open' : ''}><summary>Colour${adj ? ' (adjusted)' : ''}</summary>
    <div class="cwrap"><canvas class="cprev" id="cp-${side}" title="Press and hold to see the original"></canvas>
    <div class="csl">${CSL.map(([k, l, mn, mx]) => `<div class="crow"><label for="c-${side}-${k}">${l}</label><input type="range" id="c-${side}-${k}" data-col="${side}" data-ck="${k}" min="${mn}" max="${mx}" step="0.01" value="${a[k]}"><output id="co-${side}-${k}">${(+a[k]).toFixed(2)}</output></div>`).join('')}
    <p class="help">Warmth: left removes a yellow cast. Tint: right removes a green cast. Press and hold the picture to compare with the original.</p></div></div>
    <div class="sidebtns"><button class="btn small" data-cauto="${side}">Auto colour</button><button class="btn small" data-cmetal="${side}">Neutral metal</button><button class="btn small ghost" data-creset="${side}">Reset</button></div>
    <div class="sidebtns"><button class="btn small main" data-capply="${side}">Apply colour</button>${cur.crop.front && cur.crop.back ? `<label class="chk inl"><input type="checkbox" data-cboth="${side}" checked> Same for both sides</label>` : ''}</div>
  </details>`;
}
function initColour(side) {
  const url = cur.urls.raw && cur.urls.raw[side], cv = $('#cp-' + side);
  if (!url || !cv) return;
  const img = new Image();
  img.onload = () => {
    const k = Math.min(1, 360 / Math.max(img.width, img.height));
    cv.width = Math.round(img.width * k); cv.height = Math.round(img.height * k);
    const x = cv.getContext('2d'); x.drawImage(img, 0, 0, cv.width, cv.height);
    colRaw[side] = x.getImageData(0, 0, cv.width, cv.height);
    drawColour(side);
  };
  img.src = url;
}
function adjustPixels(src, a) {
  const L = [0.2126, 0.7152, 0.0722], g = [1 + 0.3 * a.warmth, 1 - 0.3 * a.tint, 1 - 0.3 * a.warmth];
  const n = g[0] * L[0] + g[1] * L[1] + g[2] * L[2], f = Math.pow(2, a.exposure), c = 1 + a.contrast, sat = a.saturation;
  const gr = g[0] / n * f, gg = g[1] / n * f, gb = g[2] / n * f;
  const out = new ImageData(src.width, src.height), d = src.data, o = out.data;
  for (let i = 0; i < d.length; i += 4) {
    let r = (d[i] / 255 * gr - 0.5) * c + 0.5, gn = (d[i + 1] / 255 * gg - 0.5) * c + 0.5, b = (d[i + 2] / 255 * gb - 0.5) * c + 0.5;
    const y = r * L[0] + gn * L[1] + b * L[2];
    r = y + (r - y) * sat; gn = y + (gn - y) * sat; b = y + (b - y) * sat;
    o[i] = Math.min(255, Math.max(0, r * 255)); o[i + 1] = Math.min(255, Math.max(0, gn * 255)); o[i + 2] = Math.min(255, Math.max(0, b * 255)); o[i + 3] = 255;
  }
  return out;
}
function drawColour(side, original) {
  const cv = $('#cp-' + side), raw = colRaw[side]; if (!cv || !raw) return;
  cv.getContext('2d').putImageData(original ? raw : adjustPixels(raw, col[side]), 0, 0);
}
function autoColour(side) { // grey-world, as server/color.py auto()
  const raw = colRaw[side]; if (!raw) return;
  const { width: w, height: h, data: d } = raw, circle = cur.kind === 'coin';
  let R = 0, G = 0, B = 0, n = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (circle && Math.hypot(x - w / 2, y - h / 2) >= 0.9 * Math.min(w, h) / 2) continue;
    const i = (y * w + x) * 4, r = d[i], g = d[i + 1], b = d[i + 2];
    if (Math.max(r, g, b) >= 250 || Math.min(r, g, b) <= 15) continue;
    R += r; G += g; B += b; n++;
  }
  if (n < 100) return;
  R /= n; G /= n; B /= n;
  const warmth = Math.max(-1, Math.min(1, (B - R) / (0.3 * (R + B))));
  const tint = Math.max(-1, Math.min(1, (1 - (1 + 0.3 * warmth) * R / G) / 0.3));
  setColour(side, { warmth, tint });
}
function setColour(side, vals) {
  Object.assign(col[side], vals);
  for (const k of Object.keys(vals)) { const r = $(`#c-${side}-${k}`); if (r) r.value = col[side][k]; const o = $(`#co-${side}-${k}`); if (o) o.textContent = (+col[side][k]).toFixed(2); }
  drawColour(side);
}
$('#sides').addEventListener('toggle', e => { const d = e.target.closest && e.target.closest('details.colour'); if (d) d.open ? colOpen.add(d.dataset.cside) : colOpen.delete(d.dataset.cside); }, true);
$('#sides').addEventListener('input', e => { const side = e.target.dataset.col; if (side) setColour(side, { [e.target.dataset.ck]: +e.target.value }); });
$('#sides').addEventListener('pointerdown', e => { if (e.target.classList.contains('cprev')) drawColour(e.target.id.slice(3), true); });
['pointerup', 'pointerleave', 'pointercancel'].forEach(t => $('#sides').addEventListener(t, e => { if (e.target.classList && e.target.classList.contains('cprev')) drawColour(e.target.id.slice(3)); }, true));
$('#sides').addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.cauto) autoColour(b.dataset.cauto);
  if (b.dataset.cmetal) { autoColour(b.dataset.cmetal); setColour(b.dataset.cmetal, { saturation: 0.15 }); }
  if (b.dataset.creset) setColour(b.dataset.creset, { ...CDEF });
  if (b.dataset.capply) {
    const side = b.dataset.capply, both = !!document.querySelector(`[data-cboth="${side}"]`)?.checked;
    await flush();
    busy(b, true, 'Applying');
    try { setCur(await api(`/api/items/${cur.id}/adjust/${side}`, { method: 'POST', json: { ...col[side], both } })); }
    catch (err) { alert(err.message); busy(b, false); }
  }
});
function drawOverlay(svg) {
  const side = svg.dataset.side, s = edit[side], ph = cur.photos[s.source];
  const hr = Math.max(ph.w, ph.h) * 0.013, sw = Math.max(ph.w, ph.h) * 0.004;
  if (s.shape === 'circle') {
    const t = (s.rotation || 0) * Math.PI / 180;
    svg.innerHTML = `<circle class="shape" data-role="move" cx="${s.cx}" cy="${s.cy}" r="${s.r}" stroke-width="${sw}"/>
      <circle class="mark" cx="${s.cx + s.r * 0.86 * Math.sin(t)}" cy="${s.cy - s.r * 0.86 * Math.cos(t)}" r="${hr * 1.1}" pointer-events="none"/>
      <circle class="hd" data-role="r" cx="${s.cx + s.r}" cy="${s.cy}" r="${hr}" stroke-width="${sw}"/>`;
  } else {
    svg.innerHTML = `<polygon class="shape" data-role="move" points="${s.pts.map(p => p.join(',')).join(' ')}" stroke-width="${sw}"/>` +
      `<circle class="mark" cx="${(s.pts[0][0] + s.pts[1][0]) / 2}" cy="${(s.pts[0][1] + s.pts[1][1]) / 2}" r="${hr}" pointer-events="none"/>` +
      s.pts.map((p, i) => `<circle class="hd" data-role="p${i}" cx="${p[0]}" cy="${p[1]}" r="${hr}" stroke-width="${sw}"/>`).join('');
  }
}
function hookOverlay(svg) {
  let drag = null;
  const pt = e => { const m = svg.getScreenCTM().inverse(); const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m); return [p.x, p.y]; };
  svg.addEventListener('pointerdown', e => {
    const role = e.target.dataset?.role; if (!role) return;
    svg.setPointerCapture(e.pointerId); drag = { role, start: pt(e), orig: clone(edit[svg.dataset.side]) }; e.preventDefault();
  });
  svg.addEventListener('pointermove', e => {
    if (!drag) return;
    const s = edit[svg.dataset.side], [x, y] = pt(e), dx = x - drag.start[0], dy = y - drag.start[1], o = drag.orig;
    if (drag.role === 'move') {
      if (s.shape === 'circle') { s.cx = o.cx + dx; s.cy = o.cy + dy; } else s.pts = o.pts.map(p => [p[0] + dx, p[1] + dy]);
    } else if (drag.role === 'r') s.r = Math.max(10, Math.hypot(x - s.cx, y - s.cy));
    else { const i = +drag.role.slice(1); s.pts[i] = [x, y]; }
    s.method = 'you';
    drawOverlay(svg);
  });
  svg.addEventListener('pointerup', () => { drag = null; });
}
$('#sides').addEventListener('input', e => {
  const side = e.target.dataset.rot; if (!side) return;
  edit[side].rotation = +e.target.value; $('#ro-' + side).textContent = e.target.value + '°';
  drawOverlay(document.querySelector(`#sides svg[data-side="${side}"]`));
});
$('#sides').addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.turn) {
    const s = edit[b.dataset.turn]; s.rotation = (((s.rotation || 0) + +b.dataset.d) % 360 + 360) % 360;
    $('#ro-' + b.dataset.turn).textContent = s.rotation + '°';
  }
  if (b.dataset.apply) {
    busy(b, true, 'Cropping');
    try { setCur(await api(`/api/items/${cur.id}/crop/${b.dataset.apply}`, { method: 'POST', json: edit[b.dataset.apply] })); }
    catch (err) { alert(err.message); busy(b, false); }
  }
  if (b.dataset.mark) {
    const src = b.dataset.src, ph = cur.photos[src], side = b.dataset.mark;
    const spec = cur.kind === 'coin'
      ? { shape: 'circle', cx: ph.w * 0.5, cy: ph.h * 0.5, r: Math.min(ph.w, ph.h) * 0.3, rotation: 0, source: src, method: 'you' }
      : { shape: 'quad', pts: [[ph.w * .2, ph.h * .2], [ph.w * .8, ph.h * .2], [ph.w * .8, ph.h * .8], [ph.w * .2, ph.h * .8]], rotation: 0, source: src, method: 'you' };
    busy(b, true);
    try { setCur(await api(`/api/items/${cur.id}/crop/${side}`, { method: 'POST', json: spec })); } catch (err) { alert(err.message); busy(b, false); }
  }
});
$('#sides').addEventListener('change', async e => {
  const side = e.target.dataset.up; if (!side || !e.target.files[0]) return;
  const fd = new FormData(); fd.append('photo', e.target.files[0]);
  e.target.parentElement.classList.add('spin');
  try { setCur(await api(`/api/items/${cur.id}/photo/${side}`, { method: 'POST', body: fd })); } catch (err) { alert(err.message); renderSides(); }
});
$('#swap').addEventListener('click', async e => {
  busy(e.target, true);
  try { setCur(await api(`/api/items/${cur.id}/swap`, { method: 'POST' })); } catch (err) { alert(err.message); }
  busy(e.target, false);
});

/* ----- identify ----- */
function candHTML(list) {
  return list.map(c => `<div class="cand"><div class="pics">${c.obverse ? `<img src="${esc(c.obverse)}" alt="">` : '<span></span>'}${c.reverse ? `<img src="${esc(c.reverse)}" alt="">` : ''}</div>
    <b>${esc(c.title)}</b><small>${esc(c.issuer)}${c.min_year ? ', ' + esc(c.min_year) + (c.max_year && c.max_year !== c.min_year ? '–' + esc(c.max_year) : '') : ''}</small>
    <button class="btn small main" data-use="${esc(c.id)}">Use this</button></div>`).join('');
}
function renderClues() {
  const c = cur.ai?.clues;
  $('#clues').innerHTML = c ? `<dl class="clues">${[['Country', c.country], ['Value', c.denomination], ['Year', c.year], ['Front text', c.legend_front], ['Back text', c.legend_back], ['Material', c.material_guess], ['Design', c.description], ['Confidence', c.confidence !== undefined ? Math.round(c.confidence * 100) + '%' : '']]
    .filter(([, v]) => v).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl>` : '';
  $('#cands').innerHTML = cur.ai?.candidates?.length ? candHTML(cur.ai.candidates) : '';
}
$('#identify').addEventListener('click', async e => {
  await flush();
  busy(e.target, true, 'Identifying');
  $('#idStatus').className = 'help';
  $('#idStatus').textContent = 'The local AI is reading the coin. The first run loads the model and can take a minute or two.';
  try {
    const res = await api(`/api/items/${cur.id}/identify`, { method: 'POST' });
    setCur(res);
    const n = res.ai?.candidates?.length || 0;
    $('#idStatus').textContent = (n ? `Found ${n} possible match${n > 1 ? 'es' : ''} on Numista. Pick the right one, or search below.` : 'No Numista match. Search below or fill in the details yourself.') + (res.note ? ' ' + res.note : '');
  } catch (err) { $('#idStatus').className = 'help err'; $('#idStatus').textContent = err.message; }
  busy(e.target, false);
});
$('#nsearch').addEventListener('submit', async e => {
  e.preventDefault();
  const q = $('#nq').value.trim(); if (!q) return;
  $('#cands').innerHTML = '<p class="help spin">Searching Numista</p>';
  try {
    const list = await api(`/api/numista/search?kind=${cur.kind}&q=${encodeURIComponent(q)}`);
    $('#cands').innerHTML = list.length ? candHTML(list) : '<p class="help">Nothing found. Try fewer words, e.g. country and value.</p>';
  } catch (err) { $('#cands').innerHTML = `<p class="help err">${esc(err.message)}</p>`; }
});
$('#cands').addEventListener('click', async e => {
  const b = e.target.closest('[data-use]'); if (!b) return;
  await flush();
  busy(b, true, 'Loading');
  try { setCur(await api(`/api/items/${cur.id}/numista/${b.dataset.use}`, { method: 'POST' })); $('#idStatus').textContent = 'Details filled in from Numista. Check them below.'; }
  catch (err) { alert(err.message); busy(b, false); }
});

/* ----- details ----- */
const FIELDS = [
  ['name', 'Name shown on the site', 'both', 'e.g. 10 Lei'], ['country', 'Country / issuer', 'both'], ['year', 'Year', 'both'],
  ['denom', 'Denomination', 'both'], ['comp', 'Material', 'both'], ['diam', 'Diameter (mm)', 'coin'], ['weight', 'Weight (g)', 'coin'],
  ['thickness', 'Thickness (mm)', 'coin'], ['edge', 'Edge', 'coin'], ['mintage', 'Mintage', 'coin'], ['size', 'Size', 'note', 'e.g. 150 × 72 mm'],
  ['serial', 'Serial number', 'note'], ['issuer', 'Ruler / issuing bank', 'both'], ['catalogue', 'Catalogue numbers', 'both', 'e.g. KM# 52'],
  ['numista_url', 'Numista link', 'both', '', true], ['notes', 'Private notes (never published)', 'both', 'Where and when bought, price, grade…', true],
];
function renderFields() {
  $('#fields').innerHTML = FIELDS.filter(f => f[2] === 'both' || f[2] === cur.kind).map(([k, l, , ph, wide]) =>
    `<div class="${wide ? 'wide' : ''}"><label for="f-${k}">${l}</label><input id="f-${k}" data-f="${k}" value="${esc(cur.fields[k])}" placeholder="${esc(ph || '')}"></div>`).join('');
  $('#savedF').textContent = '';
}
$('#fields').addEventListener('input', e => {
  const k = e.target.dataset.f; if (!k) return;
  cur.fields[k] = e.target.value; saveSoon({ fields: { [k]: e.target.value } });
  if (k === 'diam' && cur.kind === 'coin' && cur.render.thickMm != null) setThick(+cur.render.thickMm);
});

/* ----- history ----- */
function renderHistory() {
  $('#hist').value = (cur.history.paragraphs || []).join('\n\n');
  $('#srcs').value = (cur.history.sources || []).map(s => `${s.title || ''} | ${s.url || ''}`).join('\n');
}
function readHistory() {
  return {
    paragraphs: $('#hist').value.split(/\n\s*\n/).map(s => s.trim()).filter(Boolean),
    sources: $('#srcs').value.split('\n').map(l => l.split('|').map(x => x.trim())).filter(p => p[0] || p[1]).map(([title, url]) => ({ title, url: url || '' })),
  };
}
$('#hist').addEventListener('input', () => saveSoon({ history: readHistory() }));
$('#srcs').addEventListener('input', () => saveSoon({ history: readHistory() }));
$('#draftHist').addEventListener('click', async e => {
  if ($('#hist').value.trim() && !confirm('Replace the current text with a new AI draft?')) return;
  await flush();
  busy(e.target, true, 'Writing');
  $('#histStatus').className = 'help'; $('#histStatus').textContent = 'Collecting sources and writing a draft with the local AI…';
  try {
    const res = await api(`/api/items/${cur.id}/history`, { method: 'POST' });
    setCur(res);
    const chk = res.history.check || [];
    $('#histStatus').className = chk.length ? 'help err' : 'help';
    $('#histStatus').textContent = chk.length ? 'Draft ready. Please check: ' + chk.join(' ') : 'Draft ready and fact-checked against its sources. Still read it through before publishing.';
  }
  catch (err) { $('#histStatus').className = 'help err'; $('#histStatus').textContent = err.message; }
  busy(e.target, false);
});

/* ----- 3D look ----- */
function diamMm() {
  const d = parseFloat(String(cur.fields.diam || '').replace(',', '.'));
  return d > 0 ? d : 25;
}
function thickMm() {
  const r = cur.render;
  return r.thickMm != null ? +r.thickMm : Math.round((r.thick || 0.14) * diamMm() / 2 * 100) / 100;
}
function renderLook() {
  const r = cur.render;
  const rng = (k, l, mn, mx, st) => `<div class="r"><label for="l-${k}">${l}</label><input type="range" id="l-${k}" data-k="${k}" min="${mn}" max="${mx}" step="${st}" value="${r[k]}"><output id="lo-${k}">${(+r[k]).toFixed(2)}</output></div>`;
  const sel = (k, l, opts) => `<div class="r"><label for="l-${k}">${l}</label><select id="l-${k}" data-k="${k}">${Object.entries(opts).map(([v, t]) => `<option value="${v}"${v === r[k] ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select><span></span></div>`;
  $('#look').className = 'look';
  $('#look').innerHTML = cur.kind === 'coin'
    ? rng('relief', 'Relief (minus = invert)', -2.5, 2.5, 0.05) + sel('metal', 'Metal', Object.fromEntries(Object.entries(METALS).map(([k, v]) => [k, v.label]))) +
      sel('reliefDetail', 'Relief detail', { soft: 'Soft (smoothest)', medium: 'Medium', fine: 'Fine (most detail)' }) +
      sel('edge', 'Edge', EDGES) +
      `<div class="r"><label for="l-thickMm">Thickness (mm)</label><input type="range" id="l-thickMm" data-k="thickMm" min="0.1" max="5" step="0.01" value="${thickMm()}"><input type="number" class="num" id="n-thickMm" data-k="thickMm" min="0.1" max="5" step="0.01" value="${thickMm().toFixed(2)}" aria-label="Thickness in millimetres"></div>` +
      sel('align', 'Flip style', { medal: 'Medal (side to side)', coin: 'Coin (top to bottom)' }) + rng('exposure', 'Shine', 0.3, 2, 0.05)
    : rng('curl', 'Paper curl', 0, 0.4, 0.01) + rng('exposure', 'Brightness', 0.3, 2, 0.05);
}
function setThick(v) {
  v = Math.min(5, Math.max(0.1, Math.round(v * 100) / 100));
  const thick = Math.round(2 * v / diamMm() * 10000) / 10000;
  cur.render.thickMm = v; cur.render.thick = thick;
  stage.setRender({ thick });
  saveSoon({ render: { thickMm: v, thick } });
  return v;
}
$('#look').addEventListener('change', async e => {
  if (e.target.dataset.k !== 'reliefDetail') return;
  const sel = e.target; sel.disabled = true;
  try { setCur(await api(`/api/items/${cur.id}/relief`, { method: 'POST', json: { detail: sel.value } })); }
  catch (err) { alert(err.message); sel.disabled = false; }
});
$('#look').addEventListener('input', e => {
  const k = e.target.dataset.k; if (!k || k === 'reliefDetail') return;
  if (k === 'thickMm') {
    if (e.target.type === 'number' && (e.target.value === '' || isNaN(+e.target.value))) return;
    const v = setThick(+e.target.value);
    if (e.target.type === 'number') $('#l-thickMm').value = v; else $('#n-thickMm').value = v.toFixed(2);
    return;
  }
  const v = e.target.type === 'range' ? +e.target.value : e.target.value;
  cur.render[k] = v;
  const o = $('#lo-' + k); if (o) o.textContent = v.toFixed(2);
  stage.setRender({ [k]: v });
  saveSoon({ render: { [k]: v } });
});
$('#flip').addEventListener('click', () => stage.flip());
$('#reset').addEventListener('click', () => stage.reset());
$('#public').addEventListener('change', e => saveSoon({ public: e.target.checked }));
$('#del').addEventListener('click', async () => {
  if (!confirm('Delete this item? It moves to admin\\data\\trash and leaves the site on the next publish.')) return;
  pending = null;
  await api(`/api/items/${cur.id}`, { method: 'DELETE' });
  thumbs.forget(cur.id);
  items = items.filter(i => i.id !== cur.id); cur = null;
  renderList(); location.hash = '';
});

/* ---------- add item ---------- */
const dlg = $('#addDlg');
document.querySelectorAll('[data-add]').forEach(b => b.addEventListener('click', () => {
  const k = b.dataset.add;
  $('#addKind').value = k; $('#addTitle').textContent = k === 'coin' ? 'Add a coin' : 'Add a banknote';
  $('#addForm').reset(); $('#addKind').value = k; $('#addMsg').textContent = '';
  document.querySelectorAll('.drop').forEach(d => d.classList.remove('has'));
  dlg.showModal();
}));
document.querySelectorAll('.drop').forEach(d => {
  const inp = d.querySelector('input');
  inp.addEventListener('change', () => d.classList.toggle('has', !!inp.files.length));
  d.addEventListener('dragover', e => { e.preventDefault(); d.classList.add('has'); });
  d.addEventListener('drop', e => { e.preventDefault(); const dt = new DataTransfer(); dt.items.add(e.dataTransfer.files[0]); inp.files = dt.files; d.classList.add('has'); });
});
$('#addForm').addEventListener('submit', async e => {
  if (e.submitter?.value !== 'ok') return;
  e.preventDefault();
  const fd = new FormData($('#addForm'));
  if (!fd.get('back')?.size) fd.delete('back');
  busy($('#addGo'), true, 'Working');
  $('#addMsg').textContent = 'Uploading, finding the piece and cropping. This takes a few seconds.';
  try { const it = await api('/api/items', { method: 'POST', body: fd }); dlg.close(); await flush(); items.unshift(it); location.hash = 'item-' + it.id; }
  catch (err) { $('#addMsg').textContent = 'Failed: ' + err.message; }
  busy($('#addGo'), false);
});

/* ---------- phone ---------- */
$('#phoneBtn').addEventListener('click', async () => {
  try {
    const p = await api('/api/phone/info');
    $('#phoneUrl').textContent = p.url; $('#phonePin').textContent = p.pin;
    $('#qr').innerHTML = '';
    if (window.QRCode) new QRCode($('#qr'), { text: p.url, width: 220, height: 220 });
    $('#phoneDlg').showModal();
  } catch (err) { alert(err.message); }
});

/* ---------- publish ---------- */
$('#publishBtn').addEventListener('click', async e => {
  await flush();
  $('#pubLog').textContent = 'Uploading images to the bucket and updating the site…';
  $('#pubDlg').showModal();
  busy(e.target, true, 'Publishing');
  try { const r = await api('/api/publish', { method: 'POST' }); $('#pubLog').textContent = r.log.join('\n'); items = await api('/api/items'); if (cur && !$('#work').hidden) setCur(items.find(i => i.id === cur.id) || items[0]); else { renderList(); renderHome(); } }
  catch (err) { $('#pubLog').textContent = 'Publishing failed:\n' + err.message; }
  busy(e.target, false);
});

/* ---------- collection page (home) ---------- */
const thumbs = createThumbRenderer(320);
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const hio = new IntersectionObserver(es => es.forEach(e => { e.target._vis = e.isIntersecting; }));
let hfilt = 'all', hcards = [];
function material(i) { return i.kind === 'note' ? 'Banknote' : (i.fields.comp || METALS[i.render.metal]?.label || 'Coin'); }
function stateOf(i) { return !i.public ? 'draft' : !i.published_hash || i.changed ? 'changed' : 'live'; }
function renderHome() {
  const q = $('#hq').value.trim().toLowerCase(), st = $('#hstate').value, sort = $('#hsort').value;
  const yr = i => parseInt(i.fields.year) || 0;
  const list = items.filter(i => (hfilt === 'all' || i.kind === hfilt) && (st === 'all' || stateOf(i) === st) &&
      (!q || JSON.stringify(i.fields).toLowerCase().includes(q)))
    .sort((a, b) => sort === 'added' ? (b.created || 0) - (a.created || 0) : sort === 'old' ? yr(a) - yr(b) : sort === 'new' ? yr(b) - yr(a)
      : String(a.fields.name || '').localeCompare(String(b.fields.name || '')));
  const n = { draft: 0, changed: 0, live: 0 }; items.forEach(i => n[stateOf(i)]++);
  $('#hcount').textContent = items.length ? `${items.length} pieces: ${n.live} on the site, ${n.changed} waiting to publish, ${n.draft} drafts` : '';
  $('#hwelcome').hidden = items.length > 0; $('#htools').hidden = !items.length;
  $('#hgrid').innerHTML = list.map(i => `<a class="hcard" href="#item-${esc(i.id)}"><div class="case"><canvas width="320" height="320" data-id="${esc(i.id)}"></canvas>${badge(i)}</div>
    <div class="plac"><b>${esc(i.fields.name || 'Untitled ' + (i.kind === 'note' ? 'banknote' : 'coin'))}</b><span>${esc([i.fields.country, i.fields.year].filter(Boolean).join(', ') || 'Not identified yet')}</span><span>${esc(material(i))}</span></div></a>`).join('');
  $('#hnone').hidden = !items.length || list.length > 0;
  hio.disconnect();
  hcards = [...$('#hgrid').querySelectorAll('canvas')].map(c => { c._vis = true; hio.observe(c); return { c, x: c.getContext('2d'), it: items.find(i => i.id === c.dataset.id) }; });
}
document.querySelectorAll('[data-hk]').forEach(b => b.addEventListener('click', () => { hfilt = b.dataset.hk; document.querySelectorAll('[data-hk]').forEach(o => o.setAttribute('aria-pressed', o === b)); renderHome(); }));
['#hq', '#hstate', '#hsort'].forEach(id => $(id).addEventListener('input', renderHome));
function homeLoop(t) {
  requestAnimationFrame(homeLoop);
  if ($('#home').hidden) return;
  hcards.forEach((k, n) => { if (k.c._vis && k.it && k.it.preview) thumbs.draw(k.it.preview, k.x, reduce ? 0.5 : t * 0.0005 + n * 1.3); });
}

async function route() {
  const h = location.hash.slice(1), id = h.startsWith('item-') ? h.slice(5) : '';
  if (id) {
    document.body.classList.remove('athome'); $('#home').hidden = true; stage.pause(false);
    await select(id);
  } else {
    await flush();
    document.body.classList.add('athome'); $('#home').hidden = false; $('#work').hidden = true; stage.pause(true);
    cur = null; renderList();
    items.forEach(i => thumbs.forget(i.id)); // rebuild cards so edits show
    renderHome();
  }
}

/* ---------- start ---------- */
(async () => {
  loadStatus(); setInterval(loadStatus, 30000);
  items = await api('/api/items');
  renderList();
  addEventListener('hashchange', route);
  await route();
  requestAnimationFrame(homeLoop);
})();
