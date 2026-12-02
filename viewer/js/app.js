// CoinViewer public site: gallery + detail view. Reads data/collection.json
// (or ?data=<url>, which the admin uses for its "preview site" link).
import { createStage, createThumbRenderer, METALS, EDGES } from './viewer-core.js';

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const params = new URLSearchParams(location.search);
const DATA_URL = params.get('data') || 'data/collection.json';

let ITEMS = [], byId = {}, filt = 'all', cards = [], view = 'gallery';
const thumbs = createThumbRenderer(320);
const io = new IntersectionObserver(es => es.forEach(e => { e.target._vis = e.isIntersecting; }));
const stage = createStage($('#dc'), {
  onSide: (side, it) => { $('#sideLbl').textContent = it.kind === 'coin' ? (side === 'front' ? 'Obverse' : 'Reverse') : (side === 'front' ? 'Front' : 'Back'); },
});

function material(it) {
  if (it.kind === 'note') return 'Banknote';
  return it.comp || METALS[it.render?.metal]?.label || '';
}

function renderGrid() {
  const q = $('#q').value.trim().toLowerCase(), mode = $('#sort').value;
  const list = ITEMS.filter(i => (filt === 'all' || i.kind === filt) &&
      (!q || [i.name, i.country, i.comp, i.year, i.denom].join(' ').toLowerCase().includes(q)))
    .sort((a, b) => mode === 'country' ? String(a.country).localeCompare(b.country) || a.year - b.year
      : ((a.year || 0) - (b.year || 0)) * (mode === 'asc' ? 1 : -1));
  $('#grid').innerHTML = list.map(i => `<a class="card" href="#item-${esc(i.id)}"><div class="case"><canvas width="320" height="320" data-id="${esc(i.id)}"></canvas></div><div class="plac"><b>${esc(i.name)}</b><span>${esc(i.country)}${i.year ? ', ' + esc(i.year) : ''}</span><span>${esc(material(i))}</span></div></a>`).join('');
  const empty = $('#empty');
  empty.hidden = list.length > 0;
  empty.textContent = ITEMS.length ? 'No items match that search.' : 'The collection is being prepared. Check back soon.';
  $('#count').textContent = `${list.length} of ${ITEMS.length} pieces on display`;
  io.disconnect();
  cards = [...$('#grid').querySelectorAll('canvas')].map(c => { c._vis = true; io.observe(c); return { c, x: c.getContext('2d'), it: byId[c.dataset.id] }; });
}
document.querySelectorAll('.chip').forEach(b => b.addEventListener('click', () => {
  filt = b.dataset.f; document.querySelectorAll('.chip').forEach(o => o.setAttribute('aria-pressed', o === b)); renderGrid();
}));
$('#sort').addEventListener('change', renderGrid);
$('#q').addEventListener('input', renderGrid);

const fact = (k, v) => v ? `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>` : '';
function showItem(it) {
  stage.setItem(it);
  const coin = it.kind === 'coin';
  const src = (it.sources || []).filter(s => s && s.url);
  $('#placard').innerHTML = `<p class="ctry">${esc(it.country)}</p><h2>${esc(it.name)}</h2><p class="yr">${esc(it.year || '')}</p>
  <dl>${fact('Denomination', it.denom)}${fact('Material', it.comp)}${coin ? fact('Diameter', it.diam && it.diam + ' mm') + fact('Weight', it.weight && it.weight + ' g') + fact('Thickness', it.thickness && it.thickness + ' mm') + fact('Edge', it.edge || EDGES[it.render?.edge]) + fact('Mintage', it.mintage) : fact('Size', it.size) + fact('Serial', it.serial)}${fact('Issuer', it.issuer)}${fact('Catalogue', it.catalogue)}</dl>
  <div class="hist">${(it.history || []).map(p => `<p>${esc(p)}</p>`).join('')}</div>
  ${src.length ? `<div class="src">Sources<ul>${src.map(s => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title || s.url)}</a></li>`).join('')}</ul></div>` : ''}`;
  document.title = `${it.name}, ${it.country}`;
}
$('#flip').addEventListener('click', () => stage.flip());
$('#reset').addEventListener('click', () => stage.reset());
const step = d => { const cur = location.hash.slice(6), i = ITEMS.findIndex(x => x.id === cur); location.hash = 'item-' + ITEMS[(i + d + ITEMS.length) % ITEMS.length].id; };
$('#prev').addEventListener('click', () => step(-1));
$('#next').addEventListener('click', () => step(1));

function route() {
  const h = location.hash.slice(1), it = h.startsWith('item-') ? byId[h.slice(5)] : null;
  view = it ? 'detail' : 'gallery';
  $('#gallery').hidden = !!it; $('#detail').hidden = !it;
  stage.pause(!it);
  if (it) { showItem(it); scrollTo(0, 0); } else document.title = $('#siteTitle').textContent;
}

function loop(t) {
  requestAnimationFrame(loop);
  if (view !== 'gallery') return;
  for (const k of cards) {
    if (!k.c._vis || !k.it) continue;
    const ph = ITEMS.indexOf(k.it) * 1.3;
    thumbs.draw(k.it, k.x, reduce ? 0.5 : t * 0.0005 + ph);
  }
}

(async () => {
  try {
    const res = await fetch(DATA_URL, { cache: 'no-cache' });
    const data = await res.json();
    ITEMS = Array.isArray(data) ? data : (data.items || []);
    if (data.title) { $('#siteTitle').textContent = data.title; document.title = data.title; }
    if (data.subtitle) $('#siteSub').textContent = data.subtitle;
  } catch (e) {
    ITEMS = [];
    $('#count').textContent = 'The collection could not be loaded.';
  }
  byId = Object.fromEntries(ITEMS.map(i => [i.id, i]));
  renderGrid();
  addEventListener('hashchange', route); route();
  requestAnimationFrame(loop);
})();
