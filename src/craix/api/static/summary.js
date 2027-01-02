// crAIX - Etapa 4: resumen sobre los videos y fotos completos, con el recuadro de cada animal y su especie
(() => {
  const PALETTE = ["#2fa866", "#3b82c4", "#e8833a", "#9b59b6", "#d64550", "#14a3a3", "#c9a227", "#5b6ee1",
    "#e05fa0", "#7a8b3a", "#8d6e63", "#0f7c9c"];
  const GRAY = "#8a9ba2";
  const STATE = { aceptado: "Verificado", corregido: "Corregido", pendiente: "Pendiente", sin_identificar: "Sin identificar" };
  const sm = { files: [], filtered: [], species: [], selected: null, spFilter: null, colors: new Map(), focus: null,
    showBoxes: store.get("craix.sm.boxes") !== "0", showLabels: store.get("craix.sm.labels") !== "0",
    rate: parseFloat(store.get("craix.sm.rate") || "1") || 1, vfc: null, raf: null };
  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const folder = () => $("folderInput").value.trim();
  const BLANK = "f1856211-cfb7-4a5b-9158-c0f72fd09ee6";
  const cap = (t) => (t ? t.charAt(0).toUpperCase() + t.slice(1) : t);
  const spName = (t) => (!t ? "Sin identificar" : t.uuid === BLANK ? "En blanco"
    : t.nivel === "ninguno" || t.nivel === "reino" ? "Animal sin identificar" : cap(t.nombre_comun) || t.nombre_cientifico);
  const sci = (t) => (t && t.nombre_cientifico && !["ninguno", "reino"].includes(t.nivel) ? t.nombre_cientifico : "");
  const key = (t) => (t ? t.etiqueta : "__sin__");
  const colorOf = (t) => sm.colors.get(key(t)) || GRAY;
  const num = (v, d = 1) => Number(v).toFixed(d).replace(".", ",");
  const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const when = (ts) => {
    if (!ts) return "";
    const d = new Date(ts);
    if (isNaN(d)) return ts;
    return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()} · ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  };
  const verified = (a) => a.status === "aceptado" || a.status === "corregido";

  // ------------------------------------------------------------ datos
  async function load(keep = true) {
    if (!folder()) return;
    $("smFolder").textContent = folder().length > 34 ? "…" + folder().slice(-33) : folder();
    $("smFolder").title = folder();
    const ask = folder(), seq = (sm.seq = (sm.seq || 0) + 1);
    let data;
    try { data = await api("/api/summary/items", { method: "POST", body: { data_folder: ask } }); }
    catch (e) { if (seq === sm.seq) toast(e.message, true); return; }
    if (seq !== sm.seq || ask !== folder()) return;   // llego una respuesta vieja: se ignora
    sm.files = data.files; sm.home = ask;
    sm.species = data.species;
    // Colores estables: la especie mas frecuente toma el primer color de la paleta.
    sm.colors = new Map();
    let k = 0;
    data.species.forEach((e) => {
      const unid = !e.species || ["ninguno", "reino"].includes(e.species.nivel) || e.species.uuid === BLANK;
      sm.colors.set(key(e.species), unid ? GRAY : PALETTE[k++ % PALETTE.length]);
    });
    const s = data.summary;
    $("smFiles").textContent = s.files;
    $("smAnimals").textContent = s.animals;
    $("smSpeciesN").textContent = data.species.filter((e) => e.species && !["ninguno", "reino"].includes(e.species.nivel)).length;
    $("smVerified").innerHTML = `${s.verified_files}<small>/${s.files}</small>`;
    if (sm.spFilter && !sm.species.some((e) => key(e.species) === sm.spFilter)) sm.spFilter = null;
    renderSpecies();
    const cams = [...new Set(sm.files.map((f) => f.camera))];
    const cf = $("smCameraFilter"), cur = cf.value;
    cf.innerHTML = `<option value="">Cámaras</option>` + cams.map((c) => `<option>${esc(c)}</option>`).join("");
    cf.value = cams.includes(cur) ? cur : "";
    applyFilters((keep ? sm.selected : null) || store.get(`craix.sm.sel:${folder()}`));
    if (window.refreshSteps) window.refreshSteps();
  }

  function renderSpecies() {
    const ul = $("smSpecies");
    if (!sm.species.length) { ul.innerHTML = `<li class="none">Sin especies todavía.</li>`; $("smClearSp").hidden = true; return; }
    ul.innerHTML = sm.species.map((e) => {
      const k = key(e.species);
      return `<li data-k="${esc(k)}" class="${sm.spFilter === k ? "on" : ""}" title="${e.verified} de ${e.individuals} verificados">
        <span class="sw" style="background:${colorOf(e.species)}"></span>
        <span class="nm">${esc(spName(e.species))}${sci(e.species) ? ` <i>${esc(sci(e.species))}</i>` : ""}</span>
        <span class="ct"><b>${e.individuals}</b> ind · ${e.files} arch</span></li>`;
    }).join("");
    ul.querySelectorAll("li[data-k]").forEach((li) => li.addEventListener("click", () => {
      if ($("viewSummary").classList.contains("impact-on")) showImpact(false);
      sm.spFilter = sm.spFilter === li.dataset.k ? null : li.dataset.k;
      renderSpecies();
      applyFilters(sm.selected);
    }));
    $("smClearSp").hidden = !sm.spFilter;
  }

  function applyFilters(preferId = null) {
    const st = $("smStateFilter").value, cam = $("smCameraFilter").value;
    sm.filtered = sm.files.filter((f) => (st === "todos" || (st === "comportamiento" ? window.craixComp.waiting(f.id) : st === "verificados" ? f.verified : !f.verified))
      && (!cam || f.camera === cam) && (!sm.spFilter || f.animals.some((a) => key(a.species) === sm.spFilter)));
    if (st === "comportamiento") sm.filtered.sort((a, b) => window.craixComp.rank(a.id) - window.craixComp.rank(b.id));
    const ul = $("smList");
    if (!sm.filtered.length) {
      ul.innerHTML = `<li class="rv-empty">${sm.files.length ? "No hay archivos con estos filtros."
        : "Aún no hay archivos con especies. Identifique y verifique en «Identificar especies»."}</li>`;
    } else {
      ul.innerHTML = sm.filtered.map((f) => {
        const seen = new Map();
        f.animals.forEach((a) => { const k = key(a.species); if (!seen.has(k)) seen.set(k, a.species); });
        const chips = [...seen.values()].slice(0, 3).map((t) =>
          `<span class="sm-chip"><span class="sw" style="background:${colorOf(t)}"></span>${esc(spName(t))}</span>`).join("")
          + (seen.size > 3 ? `<span class="sm-chip more">+${seen.size - 3}</span>` : "");
        const thumb = f.animals[0] && f.animals[0].crop ? `<img src="${fileUrl(f.animals[0].crop)}" alt="" loading="lazy">` : "";
        return `<li data-id="${encodeURIComponent(f.id)}">
          <span class="th">${thumb}<span class="kind">${f.kind === "video" ? "▶" : ""}</span></span>
          <span class="n">${esc(f.name)}<span class="k">${esc(f.camera)}${f.timestamp ? " · " + esc(when(f.timestamp)) : ""}</span>
            <span class="chips">${chips}</span></span>
          <span class="cnt ${f.verified ? "ok" : ""}" title="${f.verified ? "Todas las especies verificadas" : "Hay especies sin verificar"}">${f.count}<small>ind</small></span></li>`;
      }).join("");
      ul.querySelectorAll("li[data-id]").forEach((li) => li.addEventListener("click", () => {
        // desde «Impacto de la IA», un clic en un archivo vuelve directamente a verlo
        if ($("viewSummary").classList.contains("impact-on")) showImpact(false);
        select(decodeURIComponent(li.dataset.id), false, true);
      }));
    }
    const keep = sm.filtered.find((f) => f.id === preferId) ? preferId : (sm.filtered[0] || {}).id;
    if (keep !== sm.selected || sm.stageKey !== `${folder()}|${keep}`) select(keep || null, true);
    else { markList(true); const f = current(); if (f) { renderInfo(f); const v = $("smStage").querySelector("video"); renderAnimals(f, v ? v.duration : null); draw(); } }
  }

  // ------------------------------------------------------------ archivo seleccionado
  const current = () => sm.files.find((f) => f.id === sm.selected);
  $("smDownload").addEventListener("click", () => {
    const f = current();
    if (f) window.CraixBoxes.download(folder(), f.id, $("smShowBoxes").checked, $("smShowLabels").checked, toast);
  });

  function markList(scroll) {
    const ul = $("smList");
    ul.querySelectorAll("li[data-id]").forEach((li) => li.classList.toggle("sel", decodeURIComponent(li.dataset.id) === sm.selected));
    const li = ul.querySelector("li.sel");
    if (!li || !scroll) return;
    const top = li.offsetTop, h = li.offsetHeight, view = ul.clientHeight;
    if (top < ul.scrollTop) ul.scrollTop = top - 6;
    else if (top + h > ul.scrollTop + view) ul.scrollTop = top + h - view + 6;
  }

  function select(id, scroll = true, autoplay = false) {
    stopLoop();
    const f = sm.files.find((x) => x.id === id);
    sm.selected = f ? f.id : null;
    sm.focus = null;
    if (f) store.set(`craix.sm.sel:${folder()}`, f.id);
    markList(scroll);
    const stage = $("smStage");
    if (!f) {
      sm.stageKey = null;
      stage.innerHTML = window.heroHTML({
        title: "Resumen de la carpeta",
        lead: "Los videos y fotos completos, con el recuadro y la especie de cada animal.",
        steps: [["Elija un archivo", "O recórralos con las flechas del teclado."],
                ["Mira el recorrido", "El recuadro sigue a cada animal mientras el video corre."],
                ["Corrija si hace falta", "«Corregir» cambia la especie y «Quitar» elimina un individuo repetido."]],
      });
      $("smName").textContent = "Ningún archivo seleccionado"; $("smWhere").textContent = "";
      $("smKind").textContent = "—"; $("smKind").className = "chip"; $("smStatus").hidden = true;
      window.craixComp.card(null); $("smTrail").hidden = true;
      $("smAnimalList").innerHTML = ""; $("smNote").hidden = true; $("smTime").textContent = "";
      $("smAnimalsTitle").innerHTML = `<svg class="ic"><use href="#i-paw"/></svg>Individuos en el archivo`;
      updateNav();
      return;
    }
    renderInfo(f);
    sm.stageKey = `${folder()}|${f.id}`;

    const src = fileUrl(f.id);
    stage.innerHTML = f.kind === "video"
      ? `<video src="${src}" controls muted playsinline preload="auto"></video><canvas class="sm-overlay"></canvas>`
      : `<img src="${src}" alt="${esc(f.name)}"><canvas class="sm-overlay"></canvas>`;
    const media = stage.querySelector("video, img");
    if (f.kind === "video") {
      media.playbackRate = sm.rate;
      media.addEventListener("loadedmetadata", () => { media.playbackRate = sm.rate; const c = current(); if (c) renderAnimals(c, media.duration); draw(); });
      ["seeked", "pause", "loadeddata", "timeupdate"].forEach((ev) => media.addEventListener(ev, draw));
      media.addEventListener("play", startLoop);
      if (autoplay) media.addEventListener("loadeddata", () => media.play().catch(() => {}), { once: true });
    } else {
      media.addEventListener("load", draw);
    }
    renderAnimals(f, null);
    updateNav();
    draw();
    clearTimeout(sm.trackTimer);
    $("smTrackChip").hidden = true;
    if (f.kind === "video" && !f.detailed) ensureTrack(f);
  }

  // ------------------------------------------------------------ recorrido detallado (MegaDetector cada 2 cuadros)
  async function ensureTrack(f) {
    const idx = sm.filtered.findIndex((x) => x.id === f.id);
    const ahead = sm.filtered.slice(idx + 1).filter((x) => x.kind === "video" && !x.detailed).slice(0, 2).map((x) => x.id);
    try { await api("/api/tracks/request", { method: "POST", body: { data_folder: folder(), ids: [f.id, ...ahead] } }); }
    catch (e) { return; }
    pollTrack(f.id);
  }

  function pollTrack(id) {
    clearTimeout(sm.trackTimer);
    const chip = $("smTrackChip");
    const tick = async () => {
      if (sm.selected !== id) return;
      const st = await api(`/api/tracks/status?data_folder=${encodeURIComponent(folder())}&id=${encodeURIComponent(id)}`).catch(() => null);
      if (!st || sm.selected !== id) return;
      if (st.status === "listo") { chip.hidden = true; await load(true); return; }
      chip.hidden = false;
      chip.classList.toggle("err", st.status === "error");
      if (st.status === "error") {
        $("smTrackText").textContent = "No se pudo calcular el recorrido de este video.";
        sm.trackTimer = setTimeout(() => { chip.hidden = true; }, 5000);
        return;
      }
      $("smTrackText").textContent = st.status === "esperando"
        ? "El recorrido se calculará cuando termine el procesamiento…"
        : `Siguiendo a los animales con MegaDetector… ${Math.round((st.progress || 0) * 100)}%`;
      sm.trackTimer = setTimeout(tick, 600);
    };
    tick();
  }

  function renderInfo(f) {
    window.craixComp.card(f);
    $("smName").textContent = f.name;
    $("smWhere").innerHTML = window.metaChips(f.camera, f.timestamp);
    $("smKind").textContent = f.kind === "video" ? "Video" : "Foto";
    $("smKind").className = `chip ${f.kind === "video" ? "k-video" : "k-photo"}`;
    const st = $("smStatus");
    st.hidden = false;
    st.textContent = f.verified ? "Verificado" : "Con pendientes";
    st.className = `st ${f.verified ? "aprobado" : "pendiente"}`;
    $("smRate").hidden = f.kind !== "video";
    $("smAnimalsTitle").innerHTML = `<svg class="ic"><use href="#i-paw"/></svg><b>${f.animals.length}</b> ${f.animals.length === 1 ? "individuo" : "individuos"}`
      + `<span class="sub">· ${f.count} a la vez${f.removed && f.removed.length ? ` · ${f.removed.length} quitado${f.removed.length === 1 ? "" : "s"}` : ""}</span>`;
    $("smNote").hidden = true;
  }

  // Linea de aparicion: un carril por individuo, del color de su especie, con los momentos en que esta a la vista.
  function renderTrail(f, duration) {
    const box = $("smTrail"), fps = f && f.fps;
    const rows = !f || f.kind !== "video" || !fps || !duration ? [] : f.animals.map((a) => {
      const fr = a.trajectory.map((p) => p[0]), gap = Math.max(f.max_gap_frames || 0, fps), parts = [];
      if (!fr.length && a.first_frame != null) parts.push([a.first_frame, a.last_frame ?? a.first_frame]);
      fr.forEach((n, k) => { if (k && n - fr[k - 1] <= gap) parts[parts.length - 1][1] = n; else parts.push([n, n]); });
      return parts.length ? { a, parts } : null;
    }).filter(Boolean);
    box.hidden = !rows.length;
    const pc = (n) => Math.min(100, Math.max(0, (n - 1) / fps / duration * 100));
    box.innerHTML = rows.map(({ a, parts }) => `<div class="tr-row" style="--c:${colorOf(a.species)}">
      <button type="button" class="tr-name" data-tr="${a.animal}" title="Seguir a este individuo"><i></i>${esc(spName(a.species))}</button>
      <span class="tr-lane" title="Clic para ir a ese momento">${parts.map(([x, y]) => `<i style="left:${pc(x)}%;width:max(4px, ${pc(y) - pc(x)}%)"></i>`).join("")}</span></div>`).join("");
  }
  $("smTrail").addEventListener("click", (e) => {
    const name = e.target.closest("[data-tr]"), lane = e.target.closest(".tr-lane"), v = $("smStage").querySelector("video");
    if (name) focusAnimal(+name.dataset.tr);
    else if (lane && v && v.duration) { const r = lane.getBoundingClientRect(); v.currentTime = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * v.duration; }
  });

  function renderAnimals(f, duration) {
    const fps = f.fps || 0;
    renderTrail(f, duration);
    $("smAnimalList").innerHTML = f.animals.map((a) => {
      const t = a.species;
      const first = a.trajectory.length ? a.trajectory[0][0] : a.first_frame ?? a.frame_number;
      const last = a.trajectory.length ? a.trajectory[a.trajectory.length - 1][0] : a.last_frame ?? a.frame_number;
      let span = "";
      if (f.kind === "video" && fps && duration && first != null) {
        const l = Math.max(0, (first / fps) / duration * 100), w = Math.max(1.5, ((last - first) / fps) / duration * 100);
        span = `<span class="sm-span" title="Aparece de ${num(first / fps)} s a ${num(last / fps)} s"><span style="left:${l}%;width:${Math.min(w, 100 - l)}%;background:${colorOf(t)}"></span></span>`;
      }
      const changed = a.status === "corregido" && a.model_species ? `<span class="was">modelo: ${esc(spName(a.model_species))}</span>` : "";
      return `<li data-n="${a.animal}" class="${sm.focus === a.animal ? "focus" : ""}" title="Clic: reproducir siguiendo a este individuo">
        <span class="sm-acts">
          ${a.id && a.top5.length ? `<button type="button" class="sm-fix" data-fix="${a.animal}" title="Corregir la especie de este individuo">Corregir</button>` : ""}
          ${f.animals.length > 1 && a.id ? `<button type="button" class="sm-fix del" data-del="${a.animal}" title="Quitar este individuo: el modelo contó el mismo animal más de una vez">Quitar</button>` : ""}
        </span>
        <span class="th" style="--c:${colorOf(t)}">${a.crop ? `<img src="${fileUrl(a.crop)}" alt="" loading="lazy">` : ""}<b>${a.animal}</b></span>
        <span class="nm"><b>${esc(spName(t))}</b>${sci(t) ? ` <i>${esc(sci(t))}</i>` : ""}${changed}
          <span class="meta"><span class="state ${a.status}">${STATE[a.status] || a.status}</span>${a.score != null ? `SpeciesNet ${Math.round(a.score * 100)}%` : ""}${a.manual ? " · recuadro manual" : ""}</span>
          ${span}</span></li>`;
    }).join("") + (f.removed || []).map((r) => `<li class="removed" data-restore="${r.animal}">
        <span class="th">${r.crop ? `<img src="${fileUrl(r.crop)}" alt="" loading="lazy">` : ""}<b>${r.animal}</b></span>
        <span class="nm"><b>Individuo ${r.animal} quitado</b><i>${esc(spName(r.species))}${r.by ? ` · por ${esc(r.by)}` : ""}</i></span>
        <span class="sm-acts"><button type="button" class="sm-fix" data-res="${r.animal}" title="Devolver este individuo al archivo">Restaurar</button></span></li>`).join("");
    $("smAnimalList").querySelectorAll("li[data-n]").forEach((li) => li.addEventListener("click", () => focusAnimal(+li.dataset.n)));
    $("smAnimalList").querySelectorAll("button[data-del]").forEach((b) => b.addEventListener("click", (e) => {
      e.stopPropagation(); removeAnimal(+b.dataset.del);
    }));
    $("smAnimalList").querySelectorAll("button[data-res]").forEach((b) => b.addEventListener("click", (e) => {
      e.stopPropagation(); restoreAnimal(+b.dataset.res);
    }));
    $("smAnimalList").querySelectorAll("button[data-fix]").forEach((b) => b.addEventListener("click", (e) => {
      e.stopPropagation(); openEdit(+b.dataset.fix);
    }));
  }

  function focusAnimal(n) {
    const f = current();
    if (!f) return;
    sm.focus = sm.focus === n ? null : n;
    $("smAnimalList").querySelectorAll("li[data-n]").forEach((li) => li.classList.toggle("focus", +li.dataset.n === sm.focus));
    const a = f.animals.find((x) => x.animal === n);
    const v = $("smStage").querySelector("video");
    if (v && a && sm.focus !== null && f.fps) {
      if (window.CraixBoxes.onlyAtCrop(a)) {          // sin recorrido: se detiene en el cuadro del recorte
        v.pause();
        v.currentTime = Math.max(0, (a.frame_number - 1) / f.fps + 0.001);
      } else {
        const fr = a.trajectory.length ? a.trajectory[0][0] : (a.first_frame ?? a.frame_number ?? 1);
        v.currentTime = Math.max(0, (fr - 1) / f.fps - 0.4);
        v.play().catch(() => {});
      }
    }
    draw();
  }

  // ------------------------------------------------------------ recuadros
  // Recuadro del animal en el cuadro `fr`: interpolado entre los cuadros analizados de su trayectoria.
  function boxAt(a, fr, f) {
    // misma regla que Revisar e Identificar especies (overlay.js): trayectoria interpolada y, si no hay,
    // el recuadro del recorte alrededor del cuadro donde se tomo
    const b = window.CraixBoxes.at(a, fr, f.fps, f.max_gap_frames);
    return b ? { b } : null;
  }

  function contentRect(media, cw, ch) {
    const nw = media.videoWidth || media.naturalWidth, nh = media.videoHeight || media.naturalHeight;
    if (!nw || !nh) return null;
    const s = Math.min(cw / nw, ch / nh);
    return { x: (cw - nw * s) / 2, y: (ch - nh * s) / 2, w: nw * s, h: nh * s };
  }

  function draw() {
    const f = current();
    const stage = $("smStage");
    const cv = stage.querySelector("canvas"), media = stage.querySelector("video, img");
    if (!f || !cv || !media) return;
    const cw = stage.clientWidth, ch = stage.clientHeight;
    const isVideo = f.kind === "video";
    // El video deja abajo la franja de controles: el recuadro se calcula sobre el area de la imagen.
    const dpr = window.devicePixelRatio || 1;
    if (cv.width !== Math.round(cw * dpr) || cv.height !== Math.round(ch * dpr)) {
      cv.width = Math.round(cw * dpr); cv.height = Math.round(ch * dpr);
    }
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, cw, ch);
    const r = contentRect(media, media.clientWidth, media.clientHeight);
    let fr = 0;
    if (isVideo) {
      const t = media.paused || sm.mediaTime == null ? media.currentTime || 0 : sm.mediaTime;
      fr = Math.round(t * (f.fps || 20)) + 1;
      if (media.duration) $("smTrail").style.setProperty("--t", `${t / media.duration * 100}%`);
      $("smTime").textContent = `${num(t)} s${media.duration ? " / " + num(media.duration) + " s" : ""} · cuadro ${fr}`;
    } else {
      $("smTime").textContent = "";
    }
    const visible = new Set();
    if (r) {
      const ox = media.offsetLeft + r.x, oy = media.offsetTop + r.y;
      g.font = "600 13px Inter, 'Segoe UI', system-ui, sans-serif";
      g.textBaseline = "middle";
      const placed = [];
      const hits = (q) => placed.some((p) => q.x < p.x + p.w && p.x < q.x + q.w && q.y < p.y + p.h && p.y < q.y + q.h);
      f.animals.forEach((a) => {
        const hit = isVideo ? boxAt(a, fr, f) : (a.bbox ? { b: a.bbox } : null);
        if (!hit) return;
        visible.add(a.animal);
        if (!sm.showBoxes) return;
        const [bx, by, bw, bh] = hit.b;
        const x = ox + bx * r.w, y = oy + by * r.h, w = bw * r.w, h = bh * r.h;
        const col = colorOf(a.species);
        const dim = sm.focus !== null && sm.focus !== a.animal;
        g.globalAlpha = dim ? 0.28 : 1;
        g.lineWidth = sm.focus === a.animal ? 3.5 : 2.5;
        g.strokeStyle = col;
        g.setLineDash(verified(a) ? [] : [7, 5]);
        g.beginPath(); g.roundRect ? g.roundRect(x, y, w, h, 4) : g.rect(x, y, w, h); g.stroke();
        g.setLineDash([]);
        if (sm.showLabels) {
          const text = `${a.animal} · ${spName(a.species)}${verified(a) ? "  ✓" : ""}`;
          const tw = g.measureText(T(text)).width + 16, th = 22;
          const lx = Math.min(Math.max(x, ox), ox + r.w - tw);
          // Arriba del recuadro; si choca con otra etiqueta, dentro del recuadro, debajo, o apilada hacia arriba.
          const tries = [y - th - 3, y + 3, y + h + 3];
          for (let i = 1; i < 8; i++) tries.push(y - th - 3 - i * (th + 2));
          let ly = tries.find((t) => t >= oy && t + th <= oy + r.h && !hits({ x: lx, y: t, w: tw, h: th }));
          if (ly === undefined) ly = Math.max(oy, y - th - 3);
          placed.push({ x: lx, y: ly, w: tw, h: th });
          g.fillStyle = col;
          g.beginPath(); g.roundRect ? g.roundRect(lx, ly, tw, th, 6) : g.rect(lx, ly, tw, th); g.fill();
          g.fillStyle = "#fff";
          g.fillText(T(text), lx + 8, ly + th / 2 + 0.5);
        }
        g.globalAlpha = 1;
      });
    }
    $("smAnimalList").querySelectorAll("li[data-n]").forEach((li) => li.classList.toggle("live", visible.has(+li.dataset.n)));
  }

  function startLoop() {
    const v = $("smStage").querySelector("video");
    if (!v) return;
    stopLoop();
    if (v.requestVideoFrameCallback) {
      const tick = (now, meta) => { sm.mediaTime = meta ? meta.mediaTime : null; draw(); if (!v.paused && !v.ended) sm.vfc = v.requestVideoFrameCallback(tick); };
      sm.vfc = v.requestVideoFrameCallback(tick);
      sm.vfcVideo = v;
    } else {
      const tick = () => { draw(); if (!v.paused && !v.ended) sm.raf = requestAnimationFrame(tick); };
      sm.raf = requestAnimationFrame(tick);
    }
  }
  function stopLoop() {
    sm.mediaTime = null;
    if (sm.vfc && sm.vfcVideo && sm.vfcVideo.cancelVideoFrameCallback) sm.vfcVideo.cancelVideoFrameCallback(sm.vfc);
    if (sm.raf) cancelAnimationFrame(sm.raf);
    sm.vfc = sm.raf = null;
  }

  // ------------------------------------------------------------ quitar individuos repetidos
  function reviewerName() {
    let who = store.get("craix.reviewer") || "";
    if (!who) {
      who = (prompt("Su nombre de revisor (queda en la trazabilidad):") || "").trim();
      if (who) store.set("craix.reviewer", who);
    }
    return who;
  }

  async function removeAnimal(n) {
    const f = current();
    const a = f && f.animals.find((x) => x.animal === n);
    if (!a) return;
    if (!confirm(`¿Quitar el individuo ${n} (${spName(a.species)}) de ${f.name}?\n\n`
      + "Úselo cuando el modelo contó el mismo animal más de una vez. El recorte se aparta y puede restaurarlo.")) return;
    const who = reviewerName(); if (!who) return;
    try {
      await api("/api/species/remove-animal", { method: "POST", body: { data_folder: folder(), id: a.id, reviewer: who, reason: "individuo repetido", seen: { [a.id]: a.version } } });
      toast(`Individuo ${n} quitado de ${f.name}`);
      sm.focus = null;
      await load(true);
    } catch (e) { toast(e.message, true); }
  }

  async function restoreAnimal(n) {
    const f = current();
    if (!f) return;
    try {
      await api("/api/species/restore-animal", { method: "POST", body: { data_folder: folder(), video_id: f.id, animal: n, reviewer: store.get("craix.reviewer") || "" } });
      toast(`Individuo ${n} restaurado`);
      await load(true);
    } catch (e) { toast(e.message, true); }
  }

  // ------------------------------------------------------------ corregir la especie desde el resumen
  const ed = { f: null, a: null, chosen: null, origin: "", suggest: [], idx: 0, timer: null };
  const LEVEL = { especie: "especie", genero: "género", familia: "familia", orden: "orden", clase: "clase", reino: "reino", ninguno: "sin identificar" };

  function openEdit(n) {
    const f = current();
    const a = f && f.animals.find((x) => x.animal === n);
    if (!a) return;
    const v = $("smStage").querySelector("video"); if (v) v.pause();
    Object.assign(ed, { f, a, chosen: a.species, origin: "" });
    $("smEditImg").src = fileUrl(a.crop);
    $("smEditWhere").textContent = `${f.name} · individuo ${a.animal}`;
    $("smEditName").textContent = spName(a.species);
    $("smEditCur").innerHTML = `<span class="state ${a.status}">${STATE[a.status] || a.status}</span>`
      + (a.status === "corregido" && a.model_species ? ` el modelo dijo: ${esc(spName(a.model_species))}` : "")
      + (a.reviewer ? ` · por ${esc(a.reviewer)}` : "");
    $("smEditSearch").value = "";
    $("smEditSuggest").hidden = true;
    const same = f.animals.filter((x) => x.id && x.top5.length).length;
    $("smEditAllWrap").hidden = same < 2;
    $("smEditAll").checked = false;
    $("smEditAllWrap").classList.remove("on");
    $("smEditAllText").innerHTML = `Aplicar a los <b>${same}</b> individuos de este ${f.kind === "video" ? "video" : "archivo"}`;
    $("smEditWhoWrap").hidden = !!store.get("craix.reviewer");
    renderTop();
    renderChosen();
    $("smEditDlg").showModal();
  }

  function renderTop() {
    const a = ed.a;
    $("smEditTop").innerHTML = a.top5.map((t, k) => `<li data-k="${k}" class="${k === 0 ? "top" : ""} ${t.en_pais ? "" : "out"} ${ed.chosen && ed.chosen.etiqueta === t.etiqueta ? "chosen" : ""}">
      <span class="n">${k + 1}</span><span class="nm">${esc(spName(t))}${sci(t) ? ` <i>${esc(sci(t))}</i>` : ""}${t.en_pais ? "" : ` <span class="warn">· no esperada en el país</span>`}</span>
      <b>${Math.round(t.puntaje * 100)}%</b><span class="bar"><span style="width:${Math.max(2, Math.round(t.puntaje * 100))}%"></span></span></li>`).join("");
    $("smEditTop").querySelectorAll("li").forEach((li) => li.addEventListener("click", () => {
      ed.chosen = a.top5[+li.dataset.k]; ed.origin = "top5"; renderTop(); renderChosen();
    }));
  }

  function renderChosen() {
    const t = ed.chosen, a = ed.a;
    const isModel = t && a.model_species && t.etiqueta === a.model_species.etiqueta;
    $("smEditChosen").innerHTML = t
      ? `<span class="lbl">Especie elegida</span><b>${esc(spName(t))}</b>${sci(t) ? ` <i>${esc(sci(t))}</i>` : ""} <small>${LEVEL[t.nivel] || ""}</small>`
      : `<span class="muted">Elija una opción o busque la especie.</span>`;
    const btn = $("smEditSave");
    btn.disabled = !t || t.nivel === "ninguno";
    btn.querySelector("span").textContent = a.status === "pendiente" && isModel ? "Aceptar predicción"
      : t && a.species && t.etiqueta === a.species.etiqueta && a.status !== "pendiente" ? "Confirmar" : "Guardar corrección";
  }

  async function editSearch() {
    const q = $("smEditSearch").value.trim();
    const ul = $("smEditSuggest");
    if (q.length < 2) { ul.hidden = true; ed.suggest = []; return; }
    const res = await api(`/api/species/search?q=${encodeURIComponent(q)}&country=${encodeURIComponent(ed.a.country || "")}`).catch(() => []);
    ed.suggest = res; ed.idx = 0;
    ul.innerHTML = res.length ? res.map((t, i) => `<li data-i="${i}" class="${i === 0 ? "on" : ""} ${t.en_pais ? "" : "out"}">
        <b>${esc(spName(t))}</b> <i>${esc(t.nombre_cientifico || "")}</i> <small>${LEVEL[t.nivel] || ""}${t.en_pais ? "" : " · no esperada en el país"}</small></li>`).join("")
      : `<li class="none">No está en la taxonomía. Agréguela en <b>Identificar especies</b> → Configuración → Diccionario.</li>`;
    ul.hidden = false;
    ul.querySelectorAll("li[data-i]").forEach((li) => li.addEventListener("mousedown", (e) => { e.preventDefault(); pickEdit(+li.dataset.i); }));
  }
  function pickEdit(i) {
    const t = ed.suggest[i];
    if (!t) return;
    ed.chosen = t; ed.origin = "busqueda";
    $("smEditSearch").value = ""; $("smEditSuggest").hidden = true;
    renderTop(); renderChosen();
  }

  async function saveEdit(e) {
    if (e) e.preventDefault();
    const { f, a, chosen } = ed;
    if (!chosen || $("smEditSave").disabled) return;
    let who = store.get("craix.reviewer") || "";
    if (!who) {
      who = $("smEditWho").value.trim();
      if (!who) { $("smEditWho").focus(); toast("Escriba su nombre de revisor.", true); return; }
      store.set("craix.reviewer", who);
    }
    const isModel = a.model_species && chosen.etiqueta === a.model_species.etiqueta;
    const all = !$("smEditAllWrap").hidden && $("smEditAll").checked;
    $("smEditSave").disabled = true;
    try {
      const r = await api("/api/species/decision", { method: "POST", body: { data_folder: folder(), id: a.id,
        action: isModel ? "aceptar" : "corregir", reviewer: who, label: chosen.etiqueta,
        origin: isModel ? "modelo" : (ed.origin || "resumen"), comment: "", all_in_file: all, override: all,
        seen: Object.fromEntries((all ? f.animals : [a]).map((x) => [x.id, x.version])) } });
      $("smEditDlg").close();
      toast(all ? `${spName(chosen)} en ${r.applied} ${r.applied === 1 ? "individuo" : "individuos"} de ${f.name}`
        + (r.kept ? ` · ${r.kept} con otra especie verificada se dejó igual` : "")
        : `Individuo ${a.animal}: ${spName(chosen)}`);
      await load(true);
    } catch (err) { toast(err.message, true); $("smEditSave").disabled = false; }
  }

  $("smEditForm").addEventListener("submit", saveEdit);
  $("smEditCancel").addEventListener("click", () => $("smEditDlg").close());
  $("smEditClose").addEventListener("click", () => $("smEditDlg").close());
  $("smEditAll").addEventListener("change", () => $("smEditAllWrap").classList.toggle("on", $("smEditAll").checked));
  $("smEditSearch").addEventListener("input", () => { clearTimeout(ed.timer); ed.timer = setTimeout(editSearch, 180); });
  $("smEditSearch").addEventListener("blur", () => setTimeout(() => { $("smEditSuggest").hidden = true; }, 150));
  $("smEditSearch").addEventListener("keydown", (e) => {
    const ul = $("smEditSuggest");
    if (ul.hidden || !ed.suggest.length) { if (e.key === "Enter") e.preventDefault(); return; }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      ed.idx = Math.min(Math.max(ed.idx + (e.key === "ArrowDown" ? 1 : -1), 0), ed.suggest.length - 1);
      ul.querySelectorAll("li[data-i]").forEach((li) => li.classList.toggle("on", +li.dataset.i === ed.idx));
    } else if (e.key === "Enter") { e.preventDefault(); pickEdit(ed.idx); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); ul.hidden = true; }
  });

  // ------------------------------------------------------------ navegacion
  function updateNav() {
    const n = sm.filtered.length, idx = sm.filtered.findIndex((f) => f.id === sm.selected);
    $("smPos").textContent = idx >= 0 ? `Archivo ${idx + 1} de ${n}` : (n ? `— de ${n}` : "");
    $("smPrev").disabled = idx <= 0;
    $("smNext").disabled = idx < 0 || idx >= n - 1;
  }
  function step(d) {
    const idx = sm.filtered.findIndex((f) => f.id === sm.selected);
    const next = sm.filtered[idx + d];
    if (next) select(next.id, true, true);
  }

  // ------------------------------------------------------------ eventos
  $("smShowBoxes").checked = sm.showBoxes;
  $("smShowLabels").checked = sm.showLabels;
  document.querySelectorAll("#smRate button").forEach((b) => b.classList.toggle("on", parseFloat(b.dataset.r) === sm.rate));
  $("smShowBoxes").addEventListener("change", (e) => { sm.showBoxes = e.target.checked; store.set("craix.sm.boxes", sm.showBoxes ? "1" : "0"); draw(); });
  $("smShowLabels").addEventListener("change", (e) => { sm.showLabels = e.target.checked; store.set("craix.sm.labels", sm.showLabels ? "1" : "0"); draw(); });
  document.querySelectorAll("#smRate button").forEach((b) => b.addEventListener("click", () => {
    sm.rate = parseFloat(b.dataset.r);
    store.set("craix.sm.rate", String(sm.rate));
    document.querySelectorAll("#smRate button").forEach((x) => x.classList.toggle("on", x === b));
    const v = $("smStage").querySelector("video"); if (v) v.playbackRate = sm.rate;
    b.blur();
  }));
  $("smStateFilter").addEventListener("change", () => applyFilters(sm.selected));
  $("smCameraFilter").addEventListener("change", () => applyFilters(sm.selected));
  $("smClearSp").addEventListener("click", () => { sm.spFilter = null; renderSpecies(); applyFilters(sm.selected); });
  $("smRefresh").addEventListener("click", (e) => { spin(e.currentTarget); load(true); });
  $("smTable").addEventListener("click", () => window.openTable("identificacion"));
  $("smXlsx").addEventListener("click", () => window.downloadTable("identificacion", "xlsx"));
  $("smCsv").addEventListener("click", () => window.downloadTable("identificacion", "csv"));
  $("smPrev").addEventListener("click", (e) => { step(-1); e.currentTarget.blur(); });
  $("smNext").addEventListener("click", (e) => { step(1); e.currentTarget.blur(); });
  if (window.ResizeObserver) new ResizeObserver(() => draw()).observe($("smStage"));

  document.addEventListener("keydown", (e) => {
    if (currentView !== "viewSummary" || document.querySelector("dialog[open]")) return;
    const tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "select" || tag === "textarea") return;
    const k = e.key.toLowerCase();
    const v = $("smStage").querySelector("video");
    const onVideo = (e.target.tagName || "").toLowerCase() === "video";
    if (k === "arrowdown" || k === "j" || (k === "arrowright" && !onVideo)) { e.preventDefault(); step(1); }
    else if (k === "arrowup" || k === "k" || (k === "arrowleft" && !onVideo)) { e.preventDefault(); step(-1); }
    else if (k === " " && v && e.target !== v) { e.preventDefault(); v.paused ? v.play() : v.pause(); }
    else if (k === "b") { $("smShowBoxes").click(); }
    else if (k === "l") { $("smShowLabels").click(); }
    else if (/^[1-9]$/.test(k)) { e.preventDefault(); focusAnimal(+k); }
  });

  // ------------------------------------------------------------ impacto de la IA
  // Cuanto acerto la maquina y cuanto hubo que corregir en cada fase (review/impact.py).
  const pctTxt = (v) => (v === null || v === undefined ? "—" : `${String(Math.round(v * 10) / 10).replace(".", ",")} %`);
  const nTxt = (n) => Number(n || 0).toLocaleString("es-CO");
  let impactData = null;

  async function loadImpact() {
    if (!folder()) return null;
    try { impactData = await api("/api/summary/impact", { method: "POST", body: { data_folder: folder() } }); }
    catch (e) { impactData = null; }
    const o = impactData && impactData.overall;
    $("smImpactPct").textContent = o && o.decisions ? pctTxt(o.ok_pct) : "";
    $("smImpactLine").textContent = o && o.decisions ? "de las decisiones confirmadas sin cambios" : "Cuánto acertó en cada fase";
    return impactData;
  }

  function bar(ok, fix, pend, unit) {
    const total = ok + fix + pend;
    if (!total) return `<div class="im-bar empty"><span>Sin datos todavía</span></div>`;
    const seg = (n, cls, label) => n ? `<span class="${cls}" style="flex:${n}" title="${label}: ${nTxt(n)} ${unit} (${pctTxt((100 * n) / total)})"></span>` : "";
    return `<div class="im-bar" role="img" aria-label="${nTxt(ok)} acertó, ${nTxt(fix)} corregidos, ${nTxt(pend)} sin revisar">`
      + seg(ok, "ok", "La IA acertó") + seg(fix, "fix", "Hubo que corregir") + seg(pend, "pend", "Sin revisar") + `</div>`;
  }

  function phase(n, title, sub, ok, fix, pend, unit, details) {
    const done = ok + fix;
    return `<article class="im-phase">
      <header><span class="im-step">${n}</span><div><h3>${title}</h3><small>${sub}</small></div>
        <span class="im-pct"><b>${done ? pctTxt((100 * ok) / done) : "—"}</b><small>acertó</small></span></header>
      ${bar(ok, fix, pend, unit)}
      <div class="im-nums"><span><i class="ok"></i>${nTxt(ok)} acertó</span><span><i class="fix"></i>${nTxt(fix)} corregido${fix === 1 ? "" : "s"}</span>${pend ? `<span><i class="pend"></i>${nTxt(pend)} sin revisar</span>` : ""}</div>
      <ul class="im-details">${details.filter(Boolean).map((d) => `<li>${d}</li>`).join("")}</ul>
    </article>`;
  }

  // Fase 2: no basta con «acertó el conteo». Se mide como deteccion de individuos:
  //   precision     = de los que detecto, cuantos eran reales (los quitados por repetidos o falsos restan)
  //   exhaustividad = de los reales, cuantos detecto (los que una persona agrego a mano restan)
  function individualsCard(iv, co) {
    const fix = iv.removed + iv.manual;
    const pct = (v) => (v === null || v === undefined ? "—" : pctTxt(v));
    return `<article class="im-phase">
      <header><span class="im-step">2</span><div><h3>Detección de individuos</h3><small>Seguimiento de MegaDetector · archivos con animales</small></div></header>
      <div class="im-pr">
        <div><b>${pct(iv.precision)}</b><span>Precisión</span><small>de los ${nTxt(iv.detected)} que detectó, ${nTxt(iv.correct)} eran reales</small></div>
        <div><b>${pct(iv.recall)}</b><span>Exhaustividad</span><small>de los ${nTxt(iv.correct + iv.manual)} reales, detectó ${nTxt(iv.correct)}</small></div>
      </div>
      ${bar(iv.correct, fix, 0, "individuos")}
      <div class="im-nums"><span><i class="ok"></i>${nTxt(iv.correct)} correctos</span><span><i class="fix"></i>${nTxt(fix)} corregido${fix === 1 ? "" : "s"}</span></div>
      <ul class="im-details">
        <li>Quitados por repetidos o falsos (en <b>Revisar</b> o <b>Identificar especies</b>): <b>${nTxt(iv.removed)}</b></li>
        <li>Agregados a mano porque el modelo no los vio: <b>${nTxt(iv.manual)}</b></li>
        <li>Archivos donde hubo que corregir individuos: <b>${nTxt(iv.files_fixed)}</b> de ${nTxt(iv.files)}</li>
        ${co.files ? `<li>Conteo simultáneo ajustado a mano: <b>${nTxt(co.over + co.under)}</b> de ${nTxt(co.files)} archivos (${nTxt(co.over)} de más, ${nTxt(co.under)} de menos)</li>` : ""}
      </ul>
    </article>`;
  }

  function renderImpact(d) {
    const body = $("smImpactBody");
    if (!d) { body.innerHTML = `<p class="muted">No se pudo calcular el impacto de esta carpeta.</p>`; return; }
    const { detection: de, counting: co, individuals: iv, species: sp, overall: ov } = d;
    const kpi = ov.decisions
      ? `<div class="im-kpi"><b>${pctTxt(ov.ok_pct)}</b><div><span>de las decisiones de la IA se confirmaron sin cambios</span>
          <small>${nTxt(ov.confirmed)} de ${nTxt(ov.decisions)} decisiones revisadas por una persona (archivos, individuos y especies).</small></div></div>`
      : `<div class="im-kpi empty"><div><span>Todavía no hay decisiones revisadas.</span><small>Cuando revises archivos y especies, aquí verás cuánto acertó la IA.</small></div></div>`;
    const cards = [
      phase(1, "Detección de animales", "MegaDetector · archivos revisados en «Revisar»",
        de.ok, de.false_positive + de.false_negative, de.pending, "archivos", [
          `Vio un animal donde no había (falso positivo): <b>${nTxt(de.false_positive)}</b>`,
          `No vio un animal que sí estaba (falso negativo): <b>${nTxt(de.false_negative)}</b>`,
          de.total ? `Separó como vacíos <b>${nTxt(de.empty_by_model)}</b> de ${nTxt(de.total)} archivos (${pctTxt(de.empty_pct)})` : "",
        ]),
      individualsCard(iv, co),
      phase(3, "Identificación de especies", "SpeciesNet · individuos verificados",
        sp.accepted, sp.corrected, sp.pending, "individuos", [
          `Solo hubo que precisarla (mismo grupo, más específica): <b>${nTxt(sp.refined)}</b>`,
          `No la identificó y se eligió a mano: <b>${nTxt(sp.unidentified)}</b>`,
          `Era otra especie: <b>${nTxt(sp.wrong)}</b>`,
          sp.corrected ? `La correcta estaba entre sus 5 sugerencias: <b>${nTxt(sp.in_top5)}</b> de ${nTxt(sp.corrected)} correcciones` : "",
          sp.accepted ? `Aceptadas hasta nivel de especie: <b>${nTxt(sp.accepted_species_level)}</b> de ${nTxt(sp.accepted)}` : "",
        ]),
    ];
    body.innerHTML = kpi
      + `<div class="im-legend"><span><i class="ok"></i>La IA acertó</span><span><i class="fix"></i>Hubo que corregir</span><span><i class="pend"></i>Sin revisar</span></div>`
      + `<div class="im-phases">${cards.join("")}</div>`
      + `<p class="im-note">Cada porcentaje se calcula sobre lo que ya revisó una persona; lo que falta por revisar no cuenta. <b>Precisar</b> no es un error del modelo: cuando duda entre especies parecidas sube a género, familia u orden a propósito.</p>`;
  }

  async function showImpact(on) {
    $("viewSummary").classList.toggle("impact-on", on);
    $("smImpact").hidden = !on;
    if (on) {
      pause();
      $("smImpactBody").innerHTML = `<p class="muted">Calculando…</p>`;
      renderImpact(await loadImpact());
      if (window.analyticsView) window.analyticsView.refresh();
    }
  }
  $("smImpactBtn").addEventListener("click", () => showImpact(!$("viewSummary").classList.contains("impact-on")));
  $("smImpactBack").addEventListener("click", () => showImpact(false));

  async function open() { await window.craixComp.load(); await load(true); loadImpact(); if ($("viewSummary").classList.contains("impact-on")) showImpact(true); }
  async function refresh() { try { await load(true); } catch (e) { /* silencioso */ } }
  function pause() { stopLoop(); const v = $("smStage").querySelector("video"); if (v) v.pause(); }

  /* Enlace a un archivo o recorte cuyas especies ya están verificadas: se abre aquí, en pausa en el instante pedido. Falso si todavía no le toca
     (queda en «Identificar» o «Revisar») o si el enlace propone otra especie. */
  async function visit(d, fresh = true) {
    const id = String(d.recorte || d.id || "").replaceAll("\\", "/");
    if (!id || !(stepState && stepState.summary && stepState.summary.unlocked)) return false;
    const find = () => (sm.home === folder() ? sm.files.find((f) => f.verified && (f.id === id || f.animals.some((a) => a.crop === id))) : null);
    if (!find() && (fresh || sm.home !== folder())) await load(true);
    const f = find(), one = f && f.animals.find((a) => a.crop === id);
    if (!f || (d.especie && !f.animals.some((a) => (!one || a === one) && key(a.species) === key(d.especie)))) return false;
    if ($("viewSummary").classList.contains("impact-on")) showImpact(false);
    $("smStateFilter").value = "todos"; $("smCameraFilter").value = ""; sm.spFilter = null; renderSpecies();
    sm.selected = f.id;                                       // al entrar, la pestaña abre este y no el último que se miró
    if (currentView !== "viewSummary") showView("viewSummary", true);
    applyFilters(f.id);
    const frame = d.cuadro || (one && one.frame_number), second = d.segundo != null ? d.segundo : frame && f.fps ? (frame - 1) / f.fps : null;
    if (f.kind !== "video" || second == null) return true;
    for (let k = 0; k < 20 && sm.selected === f.id; k++) {       // se insiste hasta que el video quede en ese instante
      const v = $("smStage").querySelector("video");
      if (v && v.readyState) {
        if (v.paused && Math.abs(v.currentTime - Math.min(second, v.duration || second)) < 0.15 && k > 2) break;
        v.pause(); if (Math.abs(v.currentTime - second) > 0.1) v.currentTime = second;
      }
      await new Promise((r) => setTimeout(r, 150));
    }
    return true;
  }

  window.summaryView = { now: () => sm.selected, open, visit, refresh, pause, reviewer: reviewerName, go: (id) => applyFilters(id),
    after: (id) => { const i = sm.filtered.findIndex((f) => f.id === id); return (sm.filtered[i + 1] || sm.filtered[i - 1] || {}).id; } };
})();
