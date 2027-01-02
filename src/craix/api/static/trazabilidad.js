/* Trazabilidad: la línea de tiempo de la campaña. Quién hizo qué, sobre qué archivos, qué fue en bloque y qué se deshizo. Solo lee. */
"use strict";
(function () {
  const root = document.getElementById("viewTrace"); if (!root) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (n) => Number(n || 0).toLocaleString("es-CO"), many = (n, a, b) => `${num(n)} ${n === 1 ? a : b}`;
  const MON = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"], DAY = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
  const at = (s) => new Date(String(s).replace(" ", "T")), iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const short = (d) => `${d.getDate()} ${MON[d.getMonth()]}${d.getFullYear() === new Date().getFullYear() ? "" : " " + d.getFullYear()}`;
  const ICON = { aprobar: "i-check", corregir: "i-edit", deshacer: "i-undo", quitar: "i-x", agregar: "i-plus", propuesta: "i-tag", rechazar: "i-x", proceso: "i-gear", documento: "e-file", ajuste: "e-sliders", mirar: "e-eye", aviso: "e-warn" };
  const HOW = { deshace: "Deshace", deshecho_en: "Se deshizo", propuesta_en: "Viene de", decidida_en: "Se decidió" };
  const NONE = { persona: "", fase: "", camara: "", buscar: "", archivo: "", desde: "", hasta: "", bloque: "", deshecho: "", hecho: "" };
  const T = { f: { ...NONE }, folder: "", data: null, list: [], raw: "", open: new Map(), ask: 0 };
  const q = (s) => root.querySelector(s), folder = () => document.getElementById("folderInput").value.trim();
  const url = (path, more = {}) => "/api/agent/trazabilidad" + path + "?" + new URLSearchParams(Object.entries({ carpeta: T.folder, ...more }).filter(([, v]) => v !== "" && v != null));
  const mini = (id) => esc(url("/mini", { id })), ic = (n) => `<svg class="ic" aria-hidden="true"><use href="#${n}"/></svg>`;

  // ------------------------------------------------------------------ pedir
  async function load(more = false) {
    const mine = ++T.ask, now = folder();
    if (now !== T.folder) { T.folder = now; T.f = { ...NONE, ...(T.keep || {}) }; T.data = null; T.list = []; T.raw = ""; T.open.clear(); }
    T.keep = null;
    if (!now) return blank("Elija primero la carpeta de una campaña", "La línea de tiempo se arma sola con lo que se haga en ella.");
    if (!T.data) q("#tzList").innerHTML = '<p class="tz-wait">Armando la línea de tiempo…</p>';
    let d;
    try { d = await api(url("", { ...T.f, pos: more ? T.data.siguiente : 0, limite: more ? 40 : Math.max(40, T.list.length) })); }
    catch (e) { if (mine === T.ask) blank("No se pudo armar la línea de tiempo", e.message); return; }
    if (mine !== T.ask) return;
    const raw = more ? "" : JSON.stringify(d);
    if (raw && raw === T.raw) return;                     // nada cambió: se queda donde la persona iba leyendo
    T.raw = raw; T.data = d; T.list = more ? T.list.concat(d.hechos) : d.hechos;
    draw(more ? d.hechos : null);
  }
  function blank(title, text) { q("#tzSum").innerHTML = q("#tzChart").innerHTML = ""; q("#tzList").innerHTML = `<div class="tz-blank">${ic("e-clock")}<b>${esc(title)}</b><p>${esc(text)}</p></div>`; }

  // ------------------------------------------------------------------ dibujar
  const face = (e) => e.rol === "ia" ? '<span class="tz-face ia"><img src="/static/inga.svg" alt=""></span>' : e.rol === "craix" ? '<span class="tz-face craix"><img src="/static/craix_ave.png" alt=""></span>'
    : `<span class="tz-face" aria-hidden="true">${esc((e.quien || e.nombre).split(/\s+/).slice(0, 2).map((w) => w[0] || "").join("").toUpperCase())}</span>`;
  function draw(added) {
    const d = T.data, f = T.f, r = d.resumen;
    if (!added) {
      q("#tzWho").innerHTML = d.personas.map((p) => `<button type="button" data-who="${esc(p.nombre)}" aria-pressed="${f.persona === p.nombre}" title="Ver solo lo de ${esc(p.nombre)}">${face({ ...p, quien: p.nombre })}<span>${esc(p.nombre)}</span><small>${num(p.hechos)}</small></button>`).join("");
      const pick = (id, all, rows, val) => { q(id).innerHTML = `<option value="">${all}</option>` + rows.map(([k, v]) => `<option value="${esc(k)}"${k === val ? " selected" : ""}>${esc(v)}</option>`).join(""); };
      pick("#tzPhase", "Todo", Object.entries(d.fases), f.fase); pick("#tzCam", "Todas las cámaras", d.camaras.map((c) => [c, c]), f.camara);
      if (document.activeElement !== q("#tzFind")) q("#tzFind").value = f.buscar;
      q("#tzFrom").value = f.desde; q("#tzTo").value = f.hasta;
      q("#tzBulk").setAttribute("aria-pressed", String(!!f.bloque)); q("#tzUndone").setAttribute("aria-pressed", String(!!f.deshecho));
      const only = f.hecho ? "Un hecho y lo relacionado" : f.archivo ? `Historia de ${f.archivo.split("/").pop()}` : "";
      q("#tzOnly").hidden = !only; q("#tzOnly b").textContent = only;
      q("#tzClear").hidden = !Object.values(f).some(Boolean);
      q("#tzSum").innerHTML = `<div><b>${num(r.vigentes)}</b><span>${r.vigentes === 1 ? "decisión vigente" : "decisiones vigentes"}</span></div><div><b>${num(r.en_bloque)}</b><span>de ellas, en bloque</span></div><div><b>${num(r.deshechas)}</b><span>${r.deshechas === 1 ? "deshecha" : "deshechas"}</span></div>`;
      chart(d.horas);
    }
    const box = q("#tzList");
    if (!T.list.length) { box.innerHTML = `<div class="tz-blank">${ic("e-clock")}<b>${d.de ? "Nada coincide con esos filtros" : "Todavía no hay historia"}</b><p>${d.de ? "Pruebe con otra persona, otra fecha o quite los filtros." : "Aparece sola cuando se procese o se revise algo."}</p></div>`; q("#tzMore").hidden = true; return; }
    if (!added) box.innerHTML = "";
    let day = added ? box.dataset.day : "", html = "";
    (added || T.list).forEach((e) => {
      const d0 = at(e.fecha), k = iso(d0);
      if (k !== day) { day = k; const t = iso(new Date()), y = new Date(); y.setDate(y.getDate() - 1);
        html += `<h2 class="tz-day"><span>${k === t ? "Hoy" : k === iso(y) ? "Ayer" : DAY[d0.getDay()][0].toUpperCase() + DAY[d0.getDay()].slice(1)}</span> ${short(d0)}</h2>`; }
      html += card(e);
    });
    box.dataset.day = day; box.insertAdjacentHTML("beforeend", html);
    q("#tzMore").hidden = d.siguiente == null; q("#tzMore").textContent = `Mostrar más (${num(d.total - T.list.length)})`;
    for (const id of T.open.keys()) if (!added) { const c = find(id); if (c) expand(c, id, true); else T.open.delete(id); }
    if (f.hecho && !T.open.has(f.hecho)) { const c = find(f.hecho); if (c && c.querySelector(".tz-see")) expand(c, f.hecho); }
  }
  const find = (id) => root.querySelector(`.tz-item[data-id="${CSS.escape(id)}"]`);
  function card(e) {
    const gone = e.total > 0 && e.deshechos === e.total, here = e.coinciden !== e.total ? e.coinciden : 0, span = e.fin.slice(0, 16) !== e.fecha.slice(0, 16) ? "–" + e.fin.slice(11, 16) : "";
    const tags = [e.bloque ? `<span class="tz-tag bulk">${ic("e-layers")}En bloque</span>` : "", e.deshechos ? `<span class="tz-tag gone">${ic("i-undo")}${gone ? "Deshecho" : many(e.deshechos, "deshecho", "deshechos")}</span>` : "",
      e.cambiados ? `<span class="tz-tag">${many(e.cambiados, "cambió", "cambiaron")} después</span>` : ""].join("");
    const sp = Object.entries(e.especies), rest = (here || e.total) - e.minis.length;
    const see = e.total ? `<button type="button" class="btn outline small tz-see" data-see aria-expanded="false">${ic("i-image")}<span>${seeText(e)}</span></button>` : e.cambios.length ? `<button type="button" class="btn outline small tz-see" data-see aria-expanded="false"><span>Ver los ${e.cambios.length} cambios</span></button>` : "";
    return `<article class="tz-item ${e.rol} a-${e.accion}${gone ? " undone" : ""}" data-id="${esc(e.id)}"><span class="tz-dot">${ic(ICON[e.accion] || "i-check")}</span><div class="tz-card">
      <header>${face(e)}<b>${esc(e.quien)}</b>${e.modelo ? `<small>${esc(e.modelo)}</small>` : ""}<time datetime="${esc(e.fecha.replace(" ", "T"))}">${e.fecha.slice(11, 16)}${span}</time></header>
      <h3><span>${esc(e.titulo)}</span>${tags}</h3>
      ${e.nota ? `<p class="tz-note">${esc(e.nota)}</p>` : ""}
      ${here ? `<p class="tz-note"><b>${many(here, "coincide", "coinciden")}</b> con lo que busca, de ${num(e.total)}.</p>` : ""}
      ${sp.length > 1 || sp.length && e.accion === "aprobar" ? `<ul class="tz-sp">${sp.map(([n, c]) => `<li>${esc(n)} <b>${num(c)}</b></li>`).join("")}</ul>` : ""}
      ${e.minis.length ? `<div class="tz-strip">${e.minis.map((m) => `<button type="button" data-go-file="${esc(m.id)}" data-crop="${esc(m.recorte)}" title="Abrir ${esc(m.nombre)}"><img loading="lazy" src="${mini(m.mini)}" alt="${esc(m.especie || m.nombre)}"></button>`).join("")}${rest > 0 ? `<button type="button" class="more" data-see title="Ver el listado completo">+${num(rest)}</button>` : ""}</div>` : ""}
      ${e.relacionados.length ? `<div class="tz-rel">${e.relacionados.map((r) => `<button type="button" data-rel="${esc(r.id)}">${ic("i-right")}<span><b>${HOW[r.como]}:</b> ${esc(r.titulo)} · ${esc(r.quien)}, ${short(at(r.fecha))} ${r.fecha.slice(11, 16)}</span></button>`).join("")}</div>` : ""}
      <footer>${see}<button type="button" class="tz-ask" data-ask>${ic("i-chat")}Preguntar a INGA</button>${e.camaras.length ? `<span class="tz-cams" title="${esc(e.camaras.join(", "))}">${e.camaras.length > 3 ? many(e.camaras.length, "cámara", "cámaras") : esc(e.camaras.join(", "))}</span>` : ""}</footer>
      <div class="tz-full" hidden></div></div></article>`;
  }
  const seeText = (e) => { const n = e.coinciden !== e.total && e.coinciden ? e.coinciden : e.total, what = e.minis.length || e.fase !== "proceso" ? ["archivo", "archivos"] : ["cámara", "cámaras"]; return n === 1 ? `Ver ${what[0] === "cámara" ? "la cámara" : "el archivo"}` : `Ver ${what[0] === "cámara" ? "las" : "los"} ${num(n)} ${what[1]}`; };

  /* Cuántas acciones hubo en cada momento. Un solo día se ve por horas; muchos meses, por semanas o meses. */
  function chart(hours) {
    const box = q("#tzChart"); if (!hours.length) { box.innerHTML = ""; return; }
    const first = at(hours[0][0] + ":00"), last = at(hours[hours.length - 1][0] + ":00"), days = Math.round((new Date(iso(last)) - new Date(iso(first))) / 864e5) + 1;
    const unit = days <= 2 ? "h" : days <= 70 ? "d" : days <= 420 ? "w" : "m";
    const floor = (d) => { const x = new Date(d); x.setMinutes(0, 0, 0); if (unit !== "h") x.setHours(0); if (unit === "w") x.setDate(x.getDate() - (x.getDay() + 6) % 7); if (unit === "m") x.setDate(1); return x; };
    const next = (d) => { const x = new Date(d); if (unit === "h") x.setHours(x.getHours() + 1); else if (unit === "d") x.setDate(x.getDate() + 1); else if (unit === "w") x.setDate(x.getDate() + 7); else x.setMonth(x.getMonth() + 1); return x; };
    const sum = new Map(); for (const [h, ...v] of hours) { const k = +floor(at(h + ":00")), s = sum.get(k) || [0, 0, 0]; v.forEach((n, i) => s[i] += n); sum.set(k, s); }
    const cols = []; for (let d = floor(first), n = 0; d <= last && n < 400; d = next(d), n++) cols.push([d, sum.get(+d) || [0, 0, 0]]);
    const top = Math.max(...cols.map(([, v]) => v[0] + v[1] + v[2])), total = [0, 1, 2].map((i) => cols.reduce((a, [, v]) => a + v[i], 0)), names = ["Personas", "INGA", "crAIX"];
    const label = (d) => unit === "h" ? `${short(d)}, ${d.getHours()}:00` : unit === "w" ? `Semana del ${short(d)}` : unit === "m" ? `${MON[d.getMonth()]} ${d.getFullYear()}` : short(d);
    const bars = cols.length > 1;                         // con una sola columna no hay nada que comparar
    box.innerHTML = `<div class="tz-legend"><b>Actividad</b>${names.map((n, i) => total[i] ? `<span><i class="s${i}"></i>${n} ${num(total[i])}</span>` : "").join("")}</div>
      ${!bars ? "" : `<div class="tz-bars">${cols.map(([d, v]) => { const t = v[0] + v[1] + v[2], tip = `${label(d)}: ${t ? names.map((n, i) => v[i] ? `${n} ${v[i]}` : "").filter(Boolean).join(", ") : "sin acciones"}`;
        return `<button type="button" data-from="${iso(d)}" data-to="${iso(new Date(next(d) - 1))}" data-tip="${esc(tip)}" aria-label="${esc(tip)}"${t ? "" : " disabled"}>${[2, 1, 0].map((i) => v[i] ? `<i class="s${i}" style="height:${Math.max(6, v[i] / top * 100)}%"></i>` : "").join("")}</button>`; }).join("")}</div>
      <div class="tz-axis"><span>${label(cols[0][0])}</span><span>${label(cols[cols.length - 1][0])}</span></div><div class="tz-tip" hidden></div>`}`;
  }
  const tip = (b) => { const t = q(".tz-tip"); if (!t) return; t.hidden = !b; if (!b) return; t.textContent = b.dataset.tip; const w = q("#tzChart").clientWidth; t.style.left = Math.max(0, Math.min(w - t.offsetWidth, b.offsetLeft + b.offsetWidth / 2 - t.offsetWidth / 2)) + "px"; };

  // ------------------------------------------------------------------ el listado completo de un hecho
  async function expand(item, id, again) {
    const e = T.list.find((x) => x.id === id), box = item.querySelector(".tz-full"), b = item.querySelector(".tz-see");
    if (!box.hidden && !again) { box.hidden = true; T.open.delete(id); b.setAttribute("aria-expanded", "false"); b.querySelector("span").textContent = e.total ? seeText(e) : `Ver los ${e.cambios.length} cambios`; return; }
    box.hidden = false; if (!T.open.has(id)) T.open.set(id, ""); b.setAttribute("aria-expanded", "true"); b.querySelector("span").textContent = "Ocultar el listado";
    if (!e.total) { box.innerHTML = `<ol class="tz-changes">${e.cambios.map((c) => `<li>${esc(c)}</li>`).join("")}</ol>`; return; }
    box.innerHTML = `${e.total > 12 ? `<input type="search" class="rv-input tz-in" placeholder="Buscar en este listado: archivo, cámara o especie" aria-label="Buscar en este listado" value="${esc(T.open.get(id))}">` : ""}<p class="tz-count" role="status"></p><ul class="tz-grid"></ul><button type="button" class="btn ghost small tz-next" hidden>Mostrar más</button>`;
    await rows(item, id, 0);
  }
  async function rows(item, id, pos) {
    const box = item.querySelector(".tz-full"), own = T.open.get(id) || "", f = T.f, e = T.list.find((x) => x.id === id), part = e && e.coinciden && e.coinciden !== e.total;
    let d;
    try { d = await api(url("/hecho", { id, pos, buscar: own || (part ? f.buscar : ""), camara: part ? f.camara : "", archivo: part ? f.archivo : "" })); }
    catch (err) { box.querySelector(".tz-count").textContent = err.message; return; }
    if ((T.open.get(id) || "") !== own) return;
    const list = box.querySelector(".tz-grid"), html = d.items.map(row).join("");
    if (pos) list.insertAdjacentHTML("beforeend", html); else list.innerHTML = html;
    box.querySelector(".tz-count").textContent = d.total === d.de ? "" : `${num(d.total)} de ${num(d.de)}`;
    const more = box.querySelector(".tz-next"); more.hidden = d.siguiente == null; more.dataset.pos = d.siguiente; more.textContent = `Mostrar más (${num(d.total - (d.siguiente || 0))})`;
  }
  const STATE = { deshecho: "Deshecho", cambiado: "Cambió después" };
  function row(i) {
    const flip = i.antes && i.despues && i.antes !== i.despues, sure = i.confianza != null ? ` (${Math.round(i.confianza * 100)} %)` : "";       // la confianza es de lo que dijo el modelo
    const what = flip ? `${esc(i.antes)}${sure} → <b>${esc(i.despues)}</b>` : `<b>${esc(i.despues || i.especie || "")}</b>${sure}`;
    return `<li class="${esc(i.estado)}">${i.mini ? `<button type="button" class="pic" data-go-file="${esc(i.id)}" data-crop="${esc(i.recorte)}" title="Abrir ${esc(i.nombre)}"><img loading="lazy" src="${mini(i.mini)}" alt=""></button>` : ""}<div>
      <b class="name" title="${esc(i.nombre)}">${esc(i.nombre)}</b><span>${[i.mini ? esc(i.camara) : "", i.animal > 1 ? `individuo ${esc(i.animal)}` : "", i.hora ? i.hora.slice(11, 16) : ""].filter(Boolean).join(" · ")}</span>
      <span>${what}</span>${i.detalle ? `<span>${esc(i.detalle)}</span>` : ""}${i.comentario ? `<span class="why" title="${esc(i.comentario)}">${esc(i.comentario)}</span>` : ""}${STATE[i.estado] ? `<em>${STATE[i.estado]}</em>` : ""}
      ${i.mini ? `<p><button type="button" class="btn outline small" data-go-file="${esc(i.id)}" data-crop="${esc(i.recorte)}">${ic("i-right")}Abrir</button><button type="button" class="tz-hist" data-hist="${esc(i.id)}" title="Todo lo que ha pasado con este archivo">Su historia</button></p>` : ""}</div></li>`;
  }

  // ------------------------------------------------------------------ acciones
  const set = (more) => { Object.assign(T.f, more); T.open.clear(); load().then(() => { root.scrollTop = 0; }); };
  function ask(e) {
    const what = e ? `Explíqueme este punto de la trazabilidad (${e.id}): ${e.quien}, ${e.fecha.slice(0, 16)}, «${e.titulo}». ` : "Sobre la trazabilidad de esta campaña: ¿quién aprobó qué, qué fue en bloque y qué se deshizo?";
    window.craixAgente.escribir(what);
  }
  root.addEventListener("click", (ev) => {
    const t = ev.target.closest("button"); if (!t) return;
    const item = t.closest(".tz-item"), id = item && item.dataset.id, d = t.dataset;
    if (d.goFile) return void window.craixIr({ id: d.goFile, ...(d.crop ? { recorte: d.crop } : {}) });
    if (d.hist) return set({ ...NONE, archivo: d.hist });
    if (d.see !== undefined) return void expand(item, id);
    if (d.ask !== undefined) return ask(T.list.find((e) => e.id === id));
    if (d.rel) { const c = find(d.rel); if (!c) return set({ ...NONE, hecho: d.rel }); c.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); c.classList.remove("ping"); void c.offsetWidth; c.classList.add("ping"); return; }
    if (d.who) return set({ persona: T.f.persona === d.who ? "" : d.who, hecho: "" });
    if (d.from) return set(T.f.desde === d.from && T.f.hasta === d.to ? { desde: "", hasta: "" } : { desde: d.from, hasta: d.to, hecho: "" });
    if (d.table) return openTable(d.table);
    if (t.classList.contains("tz-next")) return void rows(item, id, +d.pos);
    if (t.id === "tzBulk") return set({ bloque: T.f.bloque ? "" : "1" });
    if (t.id === "tzUndone") return set({ deshecho: T.f.deshecho ? "" : "1" });
    if (t.id === "tzClear" || t.parentElement.id === "tzOnly") return set({ ...NONE });
    if (t.id === "tzMore") return void load(true);
    if (t.id === "tzInga") return ask(T.list.length === 1 ? T.list[0] : null);
  });
  let wait = 0; const later = (fn) => { clearTimeout(wait); wait = setTimeout(fn, 260); };
  root.addEventListener("input", (ev) => {
    const t = ev.target;
    if (t.id === "tzFind") later(() => set({ buscar: t.value.trim(), hecho: "" }));
    else if (t.classList.contains("tz-in")) { const item = t.closest(".tz-item"); later(() => { T.open.set(item.dataset.id, t.value.trim()); rows(item, item.dataset.id, 0); }); }
  });
  root.addEventListener("change", (ev) => { const k = { tzPhase: "fase", tzCam: "camara", tzFrom: "desde", tzTo: "hasta" }[ev.target.id]; if (k) set({ [k]: ev.target.value, hecho: "" }); });
  for (const [on, off] of [["pointerover", "pointerout"], ["focusin", "focusout"]]) { root.addEventListener(on, (e) => { const b = e.target.closest(".tz-bars button"); if (b) tip(b); }); root.addEventListener(off, (e) => { if (e.target.closest(".tz-bars button")) tip(null); }); }
  root.addEventListener("error", (e) => { if (e.target.tagName === "IMG" && e.target.closest(".tz-strip, .pic")) { e.target.parentElement.classList.add("no"); e.target.remove(); } }, true);      // el archivo ya no está

  window.traceView = { open: () => load(), refresh: () => load(),
    /* Con filtros ({fase}, {archivo}) o con un hecho ({hecho}), desde cualquier botón o enlace. */
    abrir: (f = {}) => { root.scrollTop = 0; T.keep = { ...NONE, ...f }; if (folder() === T.folder) { T.f = { ...T.keep }; T.open.clear(); } if (currentView === "viewTrace") load(); else showView("viewTrace", true); } };
  window.addEventListener("message", (e) => { if (e.origin === location.origin && e.data && e.data.craix === "trazabilidad") window.traceView.abrir({ hecho: String(e.data.id) }); });       // enlace de INGA
  if (location.hash.startsWith("#trazabilidad=")) { const id = decodeURIComponent(location.hash.slice(14)); history.replaceState(null, "", "/"); setTimeout(() => window.traceView.abrir({ hecho: id }), 1800); }
})();
