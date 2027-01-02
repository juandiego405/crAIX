/* Repaso a mano, sin IA: primero lo que la persona rechazó y sigue sin resolver; al terminar vuelve solo a la primera especie para
   recorrerlas todas rápido. Lo abre un botón del panel del agente. */
"use strict";
(function () {
  const bar = document.createElement("div"), txt = document.createElement("div"), next = document.createElement("button"), out = document.createElement("button");
  bar.className = "repaso"; bar.hidden = true; bar.setAttribute("role", "status");
  next.type = out.type = "button"; next.className = "go"; out.textContent = "Salir"; bar.append(txt, next, out);
  document.getElementById("viewProcess").before(bar);
  let phase = "", list = [], at = 0, home = "", moving = false;
  const here = () => $("folderInput").value.trim();
  const write = (title, hint, button) => { const b = document.createElement("b"), s = document.createElement("span"); b.textContent = title; s.textContent = hint; txt.replaceChildren(b, s); next.textContent = button; };
  const tellPanel = () => { const f = document.querySelector("#chatDock iframe"); if (f) f.contentWindow.postMessage({ craix: "siguiente" }, location.origin); };

  async function start(d = {}) {
    if (d.carpeta && d.carpeta.replaceAll("\\", "/").toLowerCase() !== here().replaceAll("\\", "/").toLowerCase()) { $("folderInput").value = d.carpeta; await scan(true); }
    home = here(); list = []; at = 0;
    if (!d.todo) {
      try { list = (await api("/api/agent/rechazados?carpeta=" + encodeURIComponent(home))).casos; }
      catch (e) { toast(e.message, true); return; }
    }
    phase = "rechazados"; bar.hidden = false; window.speciesView.all();
    await go();
  }
  async function go() {
    if (at >= list.length) return whole();
    const c = list[at];
    write(`Rechazados · ${at + 1} de ${list.length}`, c.fase === "especies" ? "Elija la especie y guárdela: pasa solo al siguiente." : "Decida este archivo: pasa solo al siguiente.", "Saltar");
    moving = true;
    try { await window.craixIr(c.fase === "especies" ? { recorte: c.id, repaso: true } : { id: c.id, fase: "deteccion" }); } finally { moving = false; }
  }
  async function whole() {
    const had = list.length; phase = "todo"; moving = true;
    try {
      if (!await window.speciesView.first()) { stop(had ? "Rechazados revisados." : "Todavía no hay especies para repasar."); return; }
    } finally { moving = false; }
    if (had) toast("✓ Rechazados revisados. Ahora el repaso rápido, desde la primera especie.");
    place();
  }
  function place() {
    if (phase !== "todo") return;
    const p = window.speciesView.place();
    write(p.n ? `Repaso rápido · ${p.i + 1} de ${p.n}` : "Repaso rápido", "A o Intro: está bien, siga. Si no, elija otra especie y guárdela.", "Terminar");
  }
  function stop(msg) {
    phase = ""; bar.hidden = true; list = [];
    if (msg) toast(msg);
    if (window.speciesView) window.speciesView.leave();
    tellPanel();
  }
  /* Tras cada decisión las listas se vuelven a cargar: si el caso abierto ya quedó decidido, sigue el próximo. */
  function check(view, items) {
    if (!phase) return;
    if (here() !== home) return stop();
    if (phase === "todo") return place();
    const c = list[at];
    if (moving || !c || (c.fase === "especies") !== (view === "especies")) return;
    const it = items.find((i) => i.id === c.id);
    if (it && (it.status === "pendiente" || (c.visto && it.reviewed_at === c.visto))) {
      if ((view === "especies" ? window.speciesView.place().id : rv.selected) !== c.id) go();      // la lista saltó a otro: vuelve al caso abierto
      return;
    }
    at++; go();
  }
  next.onclick = () => { if (phase === "todo") return stop("Repaso terminado."); at++; go(); };
  out.onclick = () => stop();
  window.craixRepaso = { start, check, place, end: () => stop("✓ Repaso terminado: llegó a la última especie."), get on() { return !!phase; }, get moving() { return moving; }, get todo() { return phase === "todo"; } };
  window.addEventListener("message", (e) => { if (e.origin === location.origin && e.data && e.data.craix === "repaso") start({ todo: !!e.data.todo }); });
  if (location.hash.startsWith("#repaso=")) {
    try { const d = JSON.parse(decodeURIComponent(location.hash.slice(8))); history.replaceState(null, "", "/"); setTimeout(() => start(d), 1500); } catch (e) { /* enlace dañado */ }
  }
})();
