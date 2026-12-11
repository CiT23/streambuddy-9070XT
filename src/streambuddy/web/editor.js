// Bausteine für Layout-Editor (Seite Cutter) und Shorts-Editor (Seite Shorts).
// Alle Rechtecke sind Anteile [x, y, b, h] von 0 bis 1, genau wie in short.json und render.py.

const FARBKLASSEN = ['', 'b', 'c'];

// Verschiebbare und skalierbare Rahmen über einem Bild/Video oder der Hochformat-Vorschau.
class Rahmen {
  constructor(ebene, opts) {
    this.ebene = ebene;            // .rahmen-ebene über dem Medium
    this.holen = opts.holen;       // () => [{name, rect}]
    this.setzen = opts.setzen;     // (index, rect) => void
    this.seitenverhaeltnis = opts.seitenverhaeltnis || null; // () => Zahl oder null (Breite/Höhe in Pixeln des Mediums)
  }
  zeichnen() {
    this.ebene.innerHTML = '';
    this.holen().forEach((r, i) => {
      const d = document.createElement('div');
      d.className = 'rahmen ' + FARBKLASSEN[i % 3];
      d.innerHTML = `<span class="etikett"></span><i class="griff lo"></i><i class="griff ro"></i><i class="griff lu"></i><i class="griff ru"></i>`;
      d.querySelector('.etikett').textContent = r.name;
      this._lage(d, r.rect);
      d.addEventListener('pointerdown', ev => this._ziehen(ev, i, d));
      this.ebene.appendChild(d);
    });
  }
  _lage(d, [x, y, b, h]) {
    Object.assign(d.style, { left: x * 100 + '%', top: y * 100 + '%', width: b * 100 + '%', height: h * 100 + '%' });
  }
  _ziehen(ev, i, d) {
    ev.preventDefault();
    const griff = ev.target.classList.contains('griff') ? [...ev.target.classList].find(c => c !== 'griff') : null;
    const box = this.ebene.getBoundingClientRect();
    const start = [...this.holen()[i].rect];
    const x0 = ev.clientX, y0 = ev.clientY;
    const min = 0.03;
    d.setPointerCapture(ev.pointerId);
    const bewegen = e => {
      const dx = (e.clientX - x0) / box.width, dy = (e.clientY - y0) / box.height;
      let [x, y, b, h] = start;
      if (!griff) { x += dx; y += dy; }
      else {
        if (griff.includes('l')) { x += dx; b -= dx; }
        if (griff.includes('r')) { b += dx; }
        if (griff.includes('o')) { y += dy; h -= dy; }
        if (griff.includes('u')) { h += dy; }
        if (e.shiftKey && this.seitenverhaeltnis) {
          // mit Umschalt: Seitenverhältnis halten
          const sv = start[2] / start[3];
          h = b / sv;
        }
      }
      b = Math.max(min, Math.min(1, b)); h = Math.max(min, Math.min(1, h));
      x = Math.max(0, Math.min(1 - b, x)); y = Math.max(0, Math.min(1 - h, y));
      const r = [x, y, b, h].map(v => Math.round(v * 10000) / 10000);
      this._lage(d, r);
      this.setzen(i, r);
    };
    const ende = () => { d.removeEventListener('pointermove', bewegen); d.removeEventListener('pointerup', ende); };
    d.addEventListener('pointermove', bewegen);
    d.addEventListener('pointerup', ende);
  }
}

// Live-Vorschau des Hochkant-Shorts im Browser (zeichnet dasselbe wie render.py, nur ohne Rendern).
class Vorschau {
  constructor(canvas, medium, zustand) {
    this.c = canvas; this.ctx = canvas.getContext('2d');
    this.medium = medium;          // <video> oder <img>
    this.zustand = zustand;        // () => {ebenen, hintergrund, hook, captions, stil, woerter, start, ende, beispieltext}
    this.laeuft = true;
    const schleife = () => { if (this.laeuft) { this.zeichnen(); requestAnimationFrame(schleife); } };
    requestAnimationFrame(schleife);
  }
  _bereit() {
    const m = this.medium;
    return m.tagName === 'VIDEO' ? m.readyState >= 2 && m.videoWidth : m.complete && m.naturalWidth;
  }
  zeichnen() {
    const { ctx, c } = this, W = c.width, H = c.height, s = this.zustand();
    ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H);
    if (!s || !this._bereit()) return;
    const m = this.medium;
    const mw = m.videoWidth || m.naturalWidth, mh = m.videoHeight || m.naturalHeight;
    if (s.hintergrund !== 'schwarz') {
      const f = Math.max(W / mw, H / mh);
      ctx.save(); ctx.filter = 'blur(14px) brightness(0.85)';
      ctx.drawImage(m, (W - mw * f) / 2, (H - mh * f) / 2, mw * f, mh * f);
      ctx.restore();
    }
    for (const e of s.ebenen) {
      const [qx, qy, qb, qh] = e.quelle, [zx, zy, zb, zh] = e.ziel;
      ctx.drawImage(m, qx * mw, qy * mh, qb * mw, qh * mh, zx * W, zy * H, zb * W, zh * H);
    }
    const st = s.stil, k = W / 1080;
    const t = m.tagName === 'VIDEO' ? m.currentTime : null;
    if (s.hook && s.hook.an && s.hook.text && (t === null || t - s.start < 4)) {
      const gr = Math.round(st.groesse * 0.76 * k);
      ctx.font = `900 ${gr}px "${st.schrift}", "Arial Black", sans-serif`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      const zeilen = umbrechen(ctx, s.hook.text.toUpperCase(), W - 160 * k);
      const zh = gr * 1.2, y0 = st.hook_y * H - (zeilen.length - 1) * zh / 2;
      const bmax = Math.max(...zeilen.map(z => ctx.measureText(z).width));
      ctx.fillStyle = 'rgba(0,0,0,.75)';
      ctx.fillRect(W / 2 - bmax / 2 - 18 * k * 2, y0 - zh * 0.65, bmax + 36 * k * 2, zh * zeilen.length + zh * 0.3);
      ctx.fillStyle = '#fff';
      zeilen.forEach((z, i) => ctx.fillText(z, W / 2, y0 + i * zh));
    }
    if (s.captions && s.captions.an) {
      const gruppe = t === null ? null : aktuelleGruppe(s.woerter, t, st.woerter);
      const woerter = gruppe ? gruppe.woerter : (s.beispieltext || '').split(' ').map(x => ({ text: x }));
      const aktiv = gruppe ? gruppe.aktiv : 1;
      if (woerter.length && woerter[0].text) zeichneCaption(ctx, woerter.map(w => w.text.toUpperCase()), aktiv, st, W, H, k);
    }
  }
}

function umbrechen(ctx, text, max) {
  const zeilen = []; let z = '';
  for (const w of text.split(/\s+/)) {
    const neu = z ? z + ' ' + w : w;
    if (z && ctx.measureText(neu).width > max) { zeilen.push(z); z = w; } else z = neu;
  }
  if (z) zeilen.push(z);
  return zeilen;
}

function aktuelleGruppe(woerter, t, n) {
  const w = woerter.filter(x => x.text && x.text.trim());
  const gruppen = []; let cur = [];
  for (const x of w) {
    cur.push(x);
    if (cur.length >= n || /[.!?,]$/.test(x.text.trim())) { gruppen.push(cur); cur = []; }
  }
  if (cur.length) gruppen.push(cur);
  for (let gi = 0; gi < gruppen.length; gi++) {
    const g = gruppen[gi], naechste = gruppen[gi + 1];
    const a = g[0].start, e = naechste ? Math.min(naechste[0].start, Math.max(g[g.length - 1].ende, a + 0.25)) : g[g.length - 1].ende;
    if (t >= a && t < e) {
      let aktiv = 0;
      g.forEach((x, i) => { if (t >= x.start) aktiv = i; });
      return { woerter: g, aktiv };
    }
  }
  return null;
}

function zeichneCaption(ctx, woerter, aktiv, st, W, H, k) {
  const gr = Math.round(st.groesse * k);
  ctx.font = `900 ${gr}px "${st.schrift}", "Arial Black", sans-serif`;
  ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  const leer = ctx.measureText(' ').width, max = W - 120 * k;
  // in Zeilen aufteilen, wenn zu breit (wie libass beim Rendern)
  const zeilen = [[]]; let breite = 0;
  woerter.forEach((w, i) => {
    const b = ctx.measureText(w).width;
    if (zeilen[zeilen.length - 1].length && breite + leer + b > max) { zeilen.push([]); breite = 0; }
    zeilen[zeilen.length - 1].push({ w, i, b }); breite += (breite ? leer : 0) + b;
  });
  const zh = gr * 1.15, y0 = st.y * H - (zeilen.length - 1) * zh / 2;
  ctx.lineJoin = 'round'; ctx.lineWidth = st.rand * 2 * k; ctx.strokeStyle = '#000';
  zeilen.forEach((z, zi) => {
    const gesamt = z.reduce((a, x) => a + x.b, 0) + leer * (z.length - 1);
    let x = W / 2 - gesamt / 2; const y = y0 + zi * zh;
    z.forEach(({ w, i, b }) => {
      if (st.rand > 0) ctx.strokeText(w, x, y);
      ctx.fillStyle = i === aktiv ? st.akzent : st.farbe;
      ctx.fillText(w, x, y);
      x += b + leer;
    });
  });
}

// Zeitleiste zum Trimmen: Bereich verschieben, Anfang und Ende ziehen, klicken springt.
class Zeitleiste {
  constructor(el, bereich, kopf, video, opts) {
    this.el = el; this.bereich = bereich; this.kopf = kopf; this.video = video;
    this.holen = opts.holen; this.setzen = opts.setzen;   // () => [start, ende], (start, ende) => void
    bereich.addEventListener('pointerdown', ev => this._ziehen(ev));
    el.addEventListener('pointerdown', ev => {
      if (ev.target !== el) return;
      const d = this.video.duration || 1, r = el.getBoundingClientRect();
      this.video.currentTime = (ev.clientX - r.left) / r.width * d;
    });
    video.addEventListener('timeupdate', () => this.zeichnen());
  }
  zeichnen() {
    const d = this.video.duration || 1, [a, e] = this.holen();
    Object.assign(this.bereich.style, { left: a / d * 100 + '%', width: (e - a) / d * 100 + '%' });
    this.kopf.style.left = this.video.currentTime / d * 100 + '%';
  }
  _ziehen(ev) {
    ev.preventDefault();
    const d = this.video.duration || 1, r = this.el.getBoundingClientRect();
    const seite = ev.target.classList.contains('l') ? 'l' : ev.target.classList.contains('r') ? 'r' : 'm';
    const [a0, e0] = this.holen(), x0 = ev.clientX;
    this.bereich.setPointerCapture(ev.pointerId);
    const bewegen = e => {
      const dt = (e.clientX - x0) / r.width * d;
      let a = a0, b = e0;
      if (seite === 'l') a = Math.min(e0 - 3, Math.max(0, a0 + dt));
      else if (seite === 'r') b = Math.max(a0 + 3, Math.min(d, e0 + dt));
      else { const l = e0 - a0; a = Math.max(0, Math.min(d - l, a0 + dt)); b = a + l; }
      a = Math.round(a * 10) / 10; b = Math.round(b * 10) / 10;
      this.setzen(a, b);
      this.video.currentTime = seite === 'r' ? Math.max(a, b - 1.5) : a;
      this.zeichnen();
    };
    const ende = () => { this.bereich.removeEventListener('pointermove', bewegen); this.bereich.removeEventListener('pointerup', ende); };
    this.bereich.addEventListener('pointermove', bewegen);
    this.bereich.addEventListener('pointerup', ende);
  }
}
