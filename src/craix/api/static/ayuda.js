// crAIX - Ayuda «?»: la guía de funciones (ayuda.json), el botón que lleva a cada una y la pregunta al agente
(() => {
  let topics = null, ring = null;
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const flat = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const load = async () => (topics = topics || await (await fetch("/static/ayuda.json", { cache: "no-cache" })).json());
  const seen = (el) => !!el && el.getClientRects().length > 0;
  const find = (sel) => [...document.querySelectorAll(sel)].find(seen);

  const dlg = document.createElement("dialog");
  dlg.className = "detail confirm help-dlg"; dlg.setAttribute("aria-labelledby", "helpTitle");
  dlg.innerHTML = `<div class="detail-head"><h2 id="helpTitle">¿Cómo se usa crAIX?</h2><button class="btn ghost small" type="button" data-close title="Cerrar (Esc)">✕</button></div>
    <div class="detail-body"><input class="rv-input" id="helpSearch" type="search" placeholder="¿Qué quiere hacer? Ej.: ubicación de las cámaras" aria-label="Buscar en la ayuda" autocomplete="off">
      <div id="helpList"></div>
      <div class="help-ask"><p><b>¿No lo encuentra?</b> El agente le indica dónde está o lo hace por usted.</p><button type="button" class="btn ghost small" id="helpAsk">Preguntar al agente</button></div></div>`;
  document.body.append(dlg);

  function draw() {
    const words = flat($("helpSearch").value).split(/\s+/).filter((w) => w.length > 2).map((w) => w.slice(0, 6));
    const hits = topics.filter((t) => words.every((w) => flat(`${t.titulo} ${t.busca} ${t.pasos.join(" ")}`).includes(w)));
    const groups = [...new Set(hits.map((t) => t.grupo))];
    $("helpList").innerHTML = groups.map((g) => `<section><h3>${esc(g)}</h3>${hits.filter((t) => t.grupo === g).map((t) => `<details${hits.length <= 2 ? " open" : ""}><summary>${esc(t.titulo)}</summary>
      <ol>${t.pasos.map((p) => `<li>${esc(p)}</li>`).join("")}</ol><button type="button" class="btn ghost small" data-show="${t.id}">Mostrármelo</button></details>`).join("")}</section>`).join("")
      || `<p class="muted">No hay nada con esas palabras.</p>`;
  }
  async function open() {
    try { await load(); } catch (e) { toast("No se pudo abrir la ayuda.", true); return; }
    $("helpSearch").value = ""; draw(); dlg.showModal(); $("helpSearch").focus();
  }

  // Abre el lugar y señala el botón. No pulsa nada.
  async function show(id) {
    try { await load(); } catch (e) { return; }
    const t = topics.find((x) => x.id === id);
    if (!t) { toast("Esa función no está en la guía de crAIX.", true); return; }
    if (document.querySelector("dialog[open]") && !dlg.open) { toast("Cierre primero la ventana abierta."); return; }
    dlg.close();
    if (t.vista && currentView !== t.vista) { showView(t.vista); if (currentView !== t.vista) return; }      // etapa bloqueada: showView ya dijo por qué
    if (t.eco) window.ecoView.go(t.eco, t.sub);
    let el = null;
    for (let k = 0; k < (t.eco ? 40 : 14) && !(el = find(t.sel)); k++) await new Promise((r) => setTimeout(r, 150));
    if (!el) { toast(`${t.pasos.join(" ")} Ahora no está disponible en pantalla.`); return; }
    point(el, t);
  }
  function clear() { if (!ring) return; ring.box.remove(); clearInterval(ring.timer); clearTimeout(ring.end); document.removeEventListener("pointerdown", clear, true); document.removeEventListener("keydown", clear, true); ring = null; }
  function point(el, t) {
    clear(); el.scrollIntoView({ block: "center", inline: "nearest" });
    const box = document.createElement("div"); box.className = "help-ring"; box.setAttribute("role", "status");
    box.innerHTML = `<span><b>${esc(t.titulo)}</b>${esc(t.pasos[t.pasos.length - 1])}</span>`;
    document.body.append(box);
    const place = () => {
      if (!seen(el)) { const again = find(t.sel); if (!again) return clear(); el = again; }      // la pantalla se volvió a dibujar
      const r = el.getBoundingClientRect(), tip = box.firstChild;
      Object.assign(box.style, { left: `${r.left - 5}px`, top: `${r.top - 5}px`, width: `${r.width + 10}px`, height: `${r.height + 10}px` });
      const up = r.bottom + tip.offsetHeight + 20 > innerHeight && r.top > tip.offsetHeight + 20;
      tip.style.top = up ? "auto" : "calc(100% + 8px)"; tip.style.bottom = up ? "calc(100% + 8px)" : "auto";
      tip.style.left = `${Math.min(0, innerWidth - 12 - tip.offsetWidth - r.left)}px`;
    };
    ring = { box, timer: setInterval(place, 200), end: setTimeout(clear, 12000) }; place();
    setTimeout(() => { document.addEventListener("pointerdown", clear, true); document.addEventListener("keydown", clear, true); }, 0);
  }

  dlg.addEventListener("click", (e) => {
    if (e.target.closest("[data-close]")) return dlg.close();
    const b = e.target.closest("[data-show]"); if (b) return show(b.dataset.show);
    if (e.target.closest("#helpAsk")) { const q = $("helpSearch").value.trim(); dlg.close(); window.craixAgente.escribir(q ? `¿Cómo hago esto en crAIX?: ${q}` : "¿Dónde puedo "); }
  });
  $("helpSearch").addEventListener("input", draw);
  $("helpBtn").addEventListener("click", open);
  window.addEventListener("message", (e) => { if (e.origin === location.origin && e.data && e.data.craix === "ayuda") show(String(e.data.id)); });      // enlace del agente
  if (location.hash.startsWith("#ayuda=")) { const id = decodeURIComponent(location.hash.slice(7)); history.replaceState(null, "", "/"); setTimeout(() => show(id), 1800); }
})();
