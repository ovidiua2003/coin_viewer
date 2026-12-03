// Phone capture: photograph front and back (cropped on the phone right after each shot),
// then upload to the admin on the PC.
(() => {
  const $ = s => document.querySelector(s);
  const show = id => ['lock', 'shoot'].forEach(x => { $('#' + x).hidden = x !== id; });
  let kind = 'coin', files = {}, last = null, saved = 0;
  try { kind = localStorage.getItem('cv_kind') || 'coin'; } catch (e) { }

  async function api(path, opts) {
    const r = await fetch(path, opts);
    let d = null; try { d = await r.json(); } catch (e) { }
    if (r.status === 401) { show('lock'); throw new Error((d && d.detail) || 'PIN needed'); }
    if (!r.ok) throw new Error((d && d.detail) || r.statusText);
    return d;
  }

  /* ---------- shooting ---------- */
  function setKind(k) {
    kind = k;
    try { localStorage.setItem('cv_kind', k); } catch (e) { }
    document.querySelectorAll('.seg button').forEach(b => b.setAttribute('aria-pressed', b.dataset.kind === k));
    $('#slotF small').textContent = files.front ? 'Tap to retake' : 'Tap to photograph';
    $('#slotB small').textContent = files.back ? 'Tap to retake' : (k === 'coin' ? 'Tap to photograph' : 'Optional');
  }
  document.querySelectorAll('.seg button').forEach(b => b.addEventListener('click', () => setKind(b.dataset.kind)));

  function resetShots() {
    files = {};
    document.querySelectorAll('.slot').forEach(s => { s.classList.remove('has'); const i = s.querySelector('img'); if (i.src) URL.revokeObjectURL(i.src); i.removeAttribute('src'); s.querySelector('input').value = ''; });
    $('#save').disabled = true; $('#msg').textContent = '';
    setKind(kind);
  }
  document.querySelectorAll('.slot input').forEach(inp => inp.addEventListener('change', async () => {
    const raw = inp.files[0], slot = inp.closest('.slot'), img = slot.querySelector('img');
    inp.value = ''; // so the same slot can be used again
    if (!raw) return;
    const side = inp.dataset.side;
    const f = window.openCropper ? await window.openCropper(raw, kind, side === 'front' ? 'Crop the front' : 'Crop the back') : raw;
    if (!f) { inp.click(); return; } // "Retake": open the camera again
    files[side] = f;
    if (img.src) URL.revokeObjectURL(img.src);
    img.src = URL.createObjectURL(f);
    slot.classList.add('has');
    slot.querySelector('small').textContent = 'Tap to retake';
    $('#save').disabled = !files.front;
  }));

  $('#save').addEventListener('click', () => {
    if (!files.front) return;
    const fd = new FormData();
    fd.append('kind', kind); fd.append('front', files.front);
    if (files.back) fd.append('back', files.back);
    $('#save').disabled = true; $('#bar').hidden = false; $('#barFill').style.width = '0';
    $('#msg').textContent = 'Uploading…';
    const x = new XMLHttpRequest();
    x.open('POST', '/api/items');
    x.upload.onprogress = e => { if (e.lengthComputable) { $('#barFill').style.width = (e.loaded / e.total * 100).toFixed(0) + '%'; if (e.loaded >= e.total) $('#msg').textContent = 'Finding the piece and cropping…'; } };
    x.onerror = () => { $('#msg').textContent = 'Upload failed. Is the PC on and the admin running?'; $('#save').disabled = false; $('#bar').hidden = true; };
    x.onload = () => {
      $('#bar').hidden = true;
      let d = null; try { d = JSON.parse(x.responseText); } catch (e) { }
      if (x.status === 401) { show('lock'); return; }
      if (x.status >= 300 || !d) { $('#msg').textContent = 'Upload failed: ' + ((d && d.detail) || x.statusText); $('#save').disabled = false; return; }
      last = d; saved++; $('#count').textContent = saved + ' saved';
      resetShots();
      const noBack = d.kind === 'coin' && !(d.crop && d.crop.back);
      $('#msg').innerHTML = (noBack ? 'Saved, but the back was not found: add it on the PC. ' : 'Saved. Ready for the next piece. ') + '<button class="link" id="undo">Undo</button>';
      $('#undo').addEventListener('click', undo);
      loadRecent();
    };
    x.send(fd);
  });

  async function undo() {
    if (!last) return;
    try { await api('/api/items/' + encodeURIComponent(last.id), { method: 'DELETE' }); saved = Math.max(0, saved - 1); $('#count').textContent = saved ? saved + ' saved' : ''; $('#msg').textContent = 'Removed. Take the photos again.'; }
    catch (e) { $('#msg').textContent = 'Could not undo: ' + e.message; return; }
    last = null; loadRecent();
  }

  /* ---------- recent + PIN ---------- */
  async function loadRecent() {
    try {
      const list = await api('/api/phone/recent');
      $('#recentBox').hidden = !list.length;
      $('#recent').innerHTML = list.map(i => i.crops.front ? `<img src="${i.crops.front}" alt="">` : '').join('');
    } catch (e) { }
  }

  $('#pinForm').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      await api('/api/phone/unlock', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pin: $('#pin').value }) });
      $('#pin').value = ''; $('#pinMsg').textContent = ''; start();
    } catch (err) { $('#pinMsg').textContent = err.message; }
  });

  async function start() {
    const me = await api('/api/phone/me').catch(() => ({ unlocked: false }));
    if (!me.unlocked) { show('lock'); return; }
    resetShots(); show('shoot'); loadRecent();
  }
  start();
})();
