/* crAIX · recuadros sobre videos y fotos (Revisar, Identificar especies y Resumen).
   Un solo dibujo para las tres pantallas: mismo color por individuo, misma etiqueta tipo pastilla. */
(function () {
  "use strict";
  const PALETTE = ["#2fa866", "#3b82c4", "#e8833a", "#9b59b6", "#d64550", "#14a3a3", "#c9a227", "#5b6ee1",
    "#e05fa0", "#7a8b3a", "#8d6e63", "#0f7c9c"];
  const color = (n) => PALETTE[(Math.max(1, n || 1) - 1) % PALETTE.length];

  /* Recuadro del animal `a` en el cuadro `fr` de un video.
     a.trajectory: [[cuadro, x, y, w, h, conf], ...] (relativos 0-1). Entre dos cuadros analizados se interpola;
     un hueco mayor que maxGap significa que el animal no estaba.
     Si no hay trayectoria para ese momento (MegaDetector no lo siguio, o es un recuadro puesto a mano) se usa
     el recuadro del recorte durante ~0,6 s alrededor del cuadro donde se tomo: al menos se ve una vez. */
  function at(a, fr, fps, maxGap) {
    fps = fps || 20;
    const tr = a.trajectory;
    if (tr && tr.length) {
      const tol = Math.max(3, Math.round(fps * 0.15));
      if (fr >= tr[0][0] - tol && fr <= tr[tr.length - 1][0] + tol) {
        let lo = 0, hi = tr.length - 1;
        while (lo < hi) { const m = (lo + hi + 1) >> 1; if (tr[m][0] <= fr) lo = m; else hi = m - 1; }
        const p0 = tr[lo], p1 = tr[lo + 1];
        if (p0[0] > fr || !p1) return p0.slice(1, 5);
        const gap = p1[0] - p0[0];
        if (gap <= (maxGap || fps * 1.5)) {
          const t = (fr - p0[0]) / gap;
          return [1, 2, 3, 4].map((i) => p0[i] + (p1[i] - p0[i]) * t);
        }
        if (fr - p0[0] <= tol) return p0.slice(1, 5);
        if (p1[0] - fr <= tol) return p1.slice(1, 5);
      }
    }
    if (a.bbox && a.frame_number && Math.abs(fr - a.frame_number) <= Math.round(fps * 0.6)) return a.bbox;
    return null;
  }

  // Segundo donde conviene empezar a ver al animal (un poco antes de que aparezca).
  function startSecond(a, fps) {
    fps = fps || 20;
    if (a.trajectory && a.trajectory.length) return Math.max(0, (a.trajectory[0][0] - 1) / fps - 0.3);
    if (a.frame_number) return Math.max(0, (a.frame_number - 1) / fps - 0.3);
    return 0;
  }
  // Sin trayectoria, el unico momento con recuadro es el del recorte: se para justo ahi para verlo.
  const onlyAtCrop = (a) => !(a.trajectory && a.trajectory.length) && !!a.frame_number && !!a.bbox;

  // Frame actual del video (usa mediaTime de requestVideoFrameCallback si se tiene).
  function frameOf(video, fps, mediaTime) {
    const t = video.paused || mediaTime == null ? video.currentTime || 0 : mediaTime;
    return Math.round(t * (fps || 20)) + 1;
  }

  /* Dibuja en el <canvas> que cubre `box` las entradas sobre el area visible de `media`.
     entry: {b:[x,y,w,h], col, sel, dim, dashed, text, small} */
  function paint(cv, box, media, entries, { boxes = true, labels = true } = {}) {
    const cw = box.clientWidth, ch = box.clientHeight, dpr = window.devicePixelRatio || 1;
    if (cv.width !== Math.round(cw * dpr) || cv.height !== Math.round(ch * dpr)) {
      cv.width = Math.round(cw * dpr); cv.height = Math.round(ch * dpr);
    }
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, cw, ch);
    if (!boxes || !media) return;
    const nw = media.videoWidth || media.naturalWidth, nh = media.videoHeight || media.naturalHeight;
    if (!nw || !nh) return;
    const br = box.getBoundingClientRect(), mr = media.getBoundingClientRect();
    const k = box.currentCSSZoom || 1;          // con el panel del agente abierto la pantalla se reduce: se dibuja en px propios
    const mw = mr.width / k, mh = mr.height / k, s = Math.min(mw / nw, mh / nh);
    const r = { x: (mr.left - br.left) / k + (mw - nw * s) / 2, y: (mr.top - br.top) / k + (mh - nh * s) / 2, w: nw * s, h: nh * s };
    g.save();
    g.beginPath(); g.rect(r.x, r.y, r.w, r.h); g.clip();
    const shown = entries.filter((e) => e.b).map((e) => ({ ...e,
      x: r.x + e.b[0] * r.w, y: r.y + e.b[1] * r.h, w: e.b[2] * r.w, h: e.b[3] * r.h }));
    // los resaltados al final, encima
    shown.sort((a, b) => (a.sel ? 1 : 0) - (b.sel ? 1 : 0));
    shown.forEach((e) => {
      g.globalAlpha = e.dim ? 0.35 : 1;
      g.lineWidth = e.sel ? 3.4 : 2.4;
      g.strokeStyle = e.col;
      g.setLineDash(e.dashed ? [7, 5] : []);
      g.beginPath(); g.roundRect ? g.roundRect(e.x, e.y, e.w, e.h, 4) : g.rect(e.x, e.y, e.w, e.h); g.stroke();
      g.setLineDash([]);
    });
    if (labels) {
      const placed = [];
      const hits = (q) => placed.some((p) => q.x < p.x + p.w && p.x < q.x + q.w && q.y < p.y + p.h && p.y < q.y + q.h);
      g.textBaseline = "middle";
      [...shown].reverse().forEach((e) => {       // primero la etiqueta del resaltado
        if (!e.text) return;
        g.font = e.small ? "600 11px Inter, 'Segoe UI', system-ui, sans-serif" : "600 13px Inter, 'Segoe UI', system-ui, sans-serif";
        const tw = g.measureText(T(e.text)).width + (e.small ? 12 : 16), th = e.small ? 17 : 22;
        const lx = Math.min(Math.max(e.x, r.x), r.x + r.w - tw);
        const tries = [e.y - th - 3, e.y + 3, e.y + e.h + 3];
        for (let i = 1; i < 6; i++) tries.push(e.y - th - 3 - i * (th + 2));
        let ly = tries.find((q) => q >= r.y && q + th <= r.y + r.h && !hits({ x: lx, y: q, w: tw, h: th }));
        if (ly === undefined) {
          if (e.dim || e.small) return;            // las secundarias solo si hay espacio
          ly = Math.max(r.y, e.y - th - 3);
        }
        placed.push({ x: lx, y: ly, w: tw, h: th });
        g.globalAlpha = e.dim ? 0.55 : 1;
        g.fillStyle = e.col;
        g.beginPath(); g.roundRect ? g.roundRect(lx, ly, tw, th, e.small ? 5 : 6) : g.rect(lx, ly, tw, th); g.fill();
        g.fillStyle = "#fff";
        g.fillText(T(e.text), lx + (e.small ? 6 : 8), ly + th / 2 + 0.5);
      });
    }
    g.restore();
    g.globalAlpha = 1;
  }

  // Redibuja en cada cuadro del video; devuelve una funcion para detenerlo.
  function loop(video, cb) {
    let alive = true;
    const tick = (now, meta) => {
      if (!alive || !video.isConnected) return;
      cb(meta ? meta.mediaTime : null);
      if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(tick); else requestAnimationFrame(tick);
    };
    if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(tick); else requestAnimationFrame(tick);
    const still = () => alive && cb(null);
    ["seeked", "pause", "loadeddata"].forEach((ev) => video.addEventListener(ev, still));
    return () => { alive = false; };
  }

  // Preferencias de «Recuadros» y «Nombres» (las comparten Revisar e Identificar especies).
  const pref = {
    get(k) { try { return localStorage.getItem(`craix.ov.${k}`) !== "0"; } catch (e) { return true; } },
    set(k, v) { try { localStorage.setItem(`craix.ov.${k}`, v ? "1" : "0"); } catch (e) { /* sin almacenamiento */ } },
  };

  /* Descarga de una foto o un video con o sin recuadros y nombres de la especie (se arma en el servidor; el
     original no cambia). Un video tarda unos segundos: se avisa y se informa si algo falla. */
  async function download(folder, rel, boxes, labels, notify) {
    const say = notify || (() => {});
    if (!folder || !rel) return;
    const url = `/api/media/download?data_folder=${encodeURIComponent(folder)}&path=${encodeURIComponent(rel)}&cajas=${!!boxes}&nombres=${!!labels}`;
    if (boxes || labels) say("Preparando la descarga…");
    try {
      const r = await fetch(url);
      if (!r.ok) { let m = "No se pudo descargar."; try { m = (await r.json()).detail || m; } catch (e) { /* */ } throw new Error(m); }
      const cd = r.headers.get("Content-Disposition") || "";
      const name = decodeURIComponent((cd.match(/filename\*=UTF-8''([^;]+)/) || [])[1] || (cd.match(/filename="?([^";]+)"?/) || [])[1] || rel.split("/").pop());
      const blob = await r.blob();
      const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: name });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    } catch (e) { say(e.message, true); }
  }

  window.CraixBoxes = { PALETTE, color, at, startSecond, onlyAtCrop, frameOf, paint, loop, pref, download };
})();
