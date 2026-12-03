// Full-screen cropper shown right after a photo is taken, before upload.
// The frame stays fixed; you pan (one finger) and pinch-zoom (two fingers) the photo under it.
// Coins get a square frame with a circle guide; banknotes a wide frame. Returns a JPEG Blob.
(() => {
  const MAX_OUT = 3000; // longest side of the uploaded crop, in pixels
  const ASPECTS = { coin: 1, note: 2.1 };

  function el(html) { const d = document.createElement('div'); d.innerHTML = html.trim(); return d.firstChild; }

  window.openCropper = function (file, kind, title) {
    return new Promise(resolve => {
      const ui = el(`<div class="cropper" role="dialog" aria-label="Crop photo">
        <div class="ctop"><b>${title}</b><span>Drag and pinch so the ${kind === 'coin' ? 'coin fills the circle' : 'note fills the frame'}</span></div>
        <canvas></canvas>
        <div class="cbot">
          <div class="zrow"><span>Zoom</span><input type="range" min="0" max="1" step="0.001" value="0" aria-label="Zoom"></div>
          <div class="crow3">
            <button class="btn" data-a="rot">Rotate</button>
            ${kind === 'note' ? '<button class="btn" data-a="asp">Square</button>' : '<button class="btn" data-a="full">Full photo</button>'}
            <button class="btn" data-a="cancel">Retake</button>
          </div>
          <button class="btn main big" data-a="ok">Use crop</button>
        </div></div>`);
      document.body.appendChild(ui);
      document.body.classList.add('noscroll');
      const cv = ui.querySelector('canvas'), ctx = cv.getContext('2d'), zoom = ui.querySelector('input');
      let src = null, iw = 0, ih = 0, s = 1, s0 = 1, tx = 0, ty = 0, W = 0, H = 0, F = null, aspect = ASPECTS[kind] || 1;
      const dpr = Math.min(devicePixelRatio || 1, 2);

      const url = URL.createObjectURL(file), img = new Image();
      img.onload = () => { src = img; iw = img.naturalWidth; ih = img.naturalHeight; layout(true); };
      img.onerror = () => { close(file); };
      img.src = url;

      function layout(reset) {
        const r = cv.getBoundingClientRect();
        W = r.width; H = r.height;
        cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
        const pad = 18, maxW = W - pad * 2, maxH = H - pad * 2;
        let fw = maxW, fh = fw / aspect;
        if (fh > maxH) { fh = maxH; fw = fh * aspect; }
        F = { x: (W - fw) / 2, y: (H - fh) / 2, w: fw, h: fh };
        s0 = Math.max(F.w / iw, F.h / ih); // smallest zoom: photo still covers the frame
        if (reset) { s = s0; tx = F.x + (F.w - iw * s) / 2; ty = F.y + (F.h - ih * s) / 2; }
        clamp(); draw();
      }
      function smax() { return s0 * 8; }
      function clamp() {
        s = Math.min(smax(), Math.max(s0, s));
        tx = Math.min(F.x, Math.max(F.x + F.w - iw * s, tx));
        ty = Math.min(F.y, Math.max(F.y + F.h - ih * s, ty));
        zoom.value = Math.log(s / s0) / Math.log(smax() / s0);
      }
      function zoomAt(ns, cx, cy) { const k = ns / s; tx = cx - (cx - tx) * k; ty = cy - (cy - ty) * k; s = ns; clamp(); draw(); }
      function draw() {
        if (!src) return;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H);
        ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(src, tx, ty, iw * s, ih * s);
        ctx.fillStyle = 'rgba(0,0,0,.62)';
        ctx.beginPath(); ctx.rect(0, 0, W, H); ctx.rect(F.x, F.y + F.h, F.w, -F.h); ctx.fill('evenodd');
        ctx.strokeStyle = '#ff8a65'; ctx.lineWidth = 2; ctx.strokeRect(F.x, F.y, F.w, F.h);
        ctx.strokeStyle = 'rgba(255,255,255,.35)'; ctx.lineWidth = 1;
        if (kind === 'coin') { ctx.beginPath(); ctx.arc(F.x + F.w / 2, F.y + F.h / 2, F.w / 2 - 4, 0, Math.PI * 2); ctx.stroke(); }
        else for (let i = 1; i < 3; i++) { ctx.beginPath(); ctx.moveTo(F.x + F.w * i / 3, F.y); ctx.lineTo(F.x + F.w * i / 3, F.y + F.h); ctx.moveTo(F.x, F.y + F.h * i / 3); ctx.lineTo(F.x + F.w, F.y + F.h * i / 3); ctx.stroke(); }
      }

      // gestures
      const ptrs = new Map(); let g = null;
      const local = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
      function startGesture() {
        const p = [...ptrs.values()];
        if (p.length === 1) g = { mode: 'pan', x: p[0][0], y: p[0][1], tx, ty };
        else if (p.length >= 2) g = { mode: 'pinch', d: Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]), s, mx: (p[0][0] + p[1][0]) / 2, my: (p[0][1] + p[1][1]) / 2, tx, ty };
      }
      cv.addEventListener('pointerdown', e => { cv.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, local(e)); startGesture(); e.preventDefault(); });
      cv.addEventListener('pointermove', e => {
        if (!ptrs.has(e.pointerId) || !g) return;
        ptrs.set(e.pointerId, local(e));
        const p = [...ptrs.values()];
        if (g.mode === 'pan' && p.length === 1) { tx = g.tx + p[0][0] - g.x; ty = g.ty + p[0][1] - g.y; clamp(); draw(); }
        else if (g.mode === 'pinch' && p.length >= 2) {
          const d = Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]), mx = (p[0][0] + p[1][0]) / 2, my = (p[0][1] + p[1][1]) / 2;
          const ns = Math.min(smax(), Math.max(s0, g.s * d / g.d)), k = ns / g.s;
          s = ns; tx = mx - (g.mx - g.tx) * k; ty = my - (g.my - g.ty) * k; clamp(); draw();
        }
      });
      const up = e => { ptrs.delete(e.pointerId); startGesture(); };
      cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
      cv.addEventListener('wheel', e => { e.preventDefault(); const [x, y] = local(e); zoomAt(s * Math.exp(-e.deltaY * 0.0015), x, y); }, { passive: false });
      zoom.addEventListener('input', () => zoomAt(s0 * Math.pow(smax() / s0, +zoom.value), F.x + F.w / 2, F.y + F.h / 2));
      const onResize = () => layout(false);
      addEventListener('resize', onResize);

      function rotate() { // rotate the photo itself 90° clockwise
        const c = document.createElement('canvas'); c.width = ih; c.height = iw;
        const x = c.getContext('2d'); x.translate(ih, 0); x.rotate(Math.PI / 2); x.drawImage(src, 0, 0);
        src = c; [iw, ih] = [ih, iw]; layout(true);
      }
      function output(all) {
        const sx = all ? 0 : (F.x - tx) / s, sy = all ? 0 : (F.y - ty) / s, sw = all ? iw : F.w / s, sh = all ? ih : F.h / s;
        const k = Math.min(1, MAX_OUT / Math.max(sw, sh));
        const c = document.createElement('canvas'); c.width = Math.round(sw * k); c.height = Math.round(sh * k);
        const x = c.getContext('2d'); x.imageSmoothingQuality = 'high';
        x.drawImage(src, sx, sy, sw, sh, 0, 0, c.width, c.height);
        c.toBlob(b => close(b ? new File([b], (file.name || 'photo').replace(/\.\w+$/, '') + '-crop.jpg', { type: 'image/jpeg' }) : file), 'image/jpeg', 0.92);
      }
      function close(result) {
        removeEventListener('resize', onResize);
        URL.revokeObjectURL(url); ui.remove(); document.body.classList.remove('noscroll');
        resolve(result);
      }
      ui.addEventListener('click', e => {
        const a = e.target.closest('[data-a]')?.dataset.a; if (!a || !src) { if (a === 'cancel') close(null); return; }
        if (a === 'ok') output(false);
        else if (a === 'full') output(true);
        else if (a === 'cancel') close(null);
        else if (a === 'rot') rotate();
        else if (a === 'asp') { aspect = aspect === 1 ? ASPECTS.note : 1; e.target.textContent = aspect === 1 ? 'Wide' : 'Square'; layout(true); }
      });
    });
  };
})();
