/* Panel lateral del chat: abre /chat en un marco y le avisa qué campaña está en pantalla. */
"use strict";
(function () {
  const dock = document.getElementById("chatDock"), btn = document.getElementById("chatBtn"), input = document.getElementById("folderInput");
  let frame = null;
  let told = "";
  const tell = () => {
    const now = input.value.trim();
    if (!frame || dock.hidden || !now || now === told || document.activeElement === input) return;
    told = now;
    frame.contentWindow.postMessage({ craix: "carpeta", carpeta: now }, location.origin);
  };
  /* Ancho del panel (se arrastra el borde) y reducción proporcional del resto de la pantalla. */
  const grip = document.createElement("div"); let wide = +localStorage.getItem("craix.agente.ancho") || 0;
  grip.className = "dock-grip"; grip.tabIndex = 0; grip.title = "Arrastre para cambiar el ancho"; grip.setAttribute("role", "separator"); grip.setAttribute("aria-orientation", "vertical"); grip.setAttribute("aria-label", "Ancho del panel de INGA");
  dock.append(grip);
  const fit = () => {
    const full = window.innerWidth, side = (!dock.hidden || document.body.classList.contains("help-open")) && full >= 1100, w = Math.round(Math.max(360, Math.min(wide || (full >= 1700 ? 520 : 420), Math.max(360, full - 700))));
    document.body.classList.toggle("dock-side", side);
    document.body.style.setProperty("--dock", w + "px");
    document.body.style.setProperty("--z", "currentCSSZoom" in Element.prototype ? Math.max(.745, Math.min(1, (full - w) / 1360)).toFixed(3) : 1);
    return w;
  };
  const redraw = () => window.dispatchEvent(new Event("resize"));      // mapas y recuadros se vuelven a medir
  const size = (w) => { wide = w; wide = fit(); try { localStorage.setItem("craix.agente.ancho", wide); } catch (e) { /* sin almacenamiento */ } };
  grip.addEventListener("pointerdown", (e) => { grip.setPointerCapture(e.pointerId); e.preventDefault(); });
  grip.addEventListener("pointermove", (e) => { if (grip.hasPointerCapture(e.pointerId)) size(window.innerWidth - e.clientX); });
  grip.addEventListener("pointerup", redraw);
  grip.addEventListener("keydown", (e) => { const d = { ArrowLeft: 24, ArrowRight: -24 }[e.key]; if (d) { size(fit() + d); redraw(); e.preventDefault(); } });
  window.addEventListener("resize", fit);
  let asks = false;                   // INGA espera una respuesta y el panel está cerrado: se abre, porque sin ella el trabajo no sigue
  window.addEventListener("message", (e) => { if (e.origin !== location.origin || !e.data || e.data.craix !== "pregunta") return; const was = asks; asks = !!e.data.si; if (asks && !was && dock.hidden) toggle(false); });
  const toggle = (review, set) => {
    if (!frame) {
      told = input.value.trim();
      frame = document.createElement("iframe");
      frame.title = "INGA";
      frame.src = "/chat?carpeta=" + encodeURIComponent(input.value.trim()) + (review ? "&revisar=1" : "") + (set ? "&ajustes=1" : "");
      dock.append(frame);
    }
    dock.hidden = !dock.hidden;
    btn.setAttribute("aria-expanded", String(!dock.hidden));
    document.body.classList.toggle("chat-open", !dock.hidden);
    fit(); redraw();
    if (!dock.hidden) { tell(); frame.focus(); }
  };
  btn.addEventListener("click", () => toggle(false));
  /* Burbuja: la misma INGA, siempre a la mano abajo a la derecha. */
  const ball = document.createElement("button");
  ball.type = "button"; ball.className = "inga-ball"; ball.title = "Hablar con INGA"; ball.setAttribute("aria-label", "Hablar con INGA");
  ball.innerHTML = '<img src="/static/inga.svg" alt="">'; ball.onclick = () => toggle(false); document.body.append(ball);
  /* Abre el panel directamente en las decisiones pendientes. */
  window.craixAgente = { ajustes: () => { const had = !!frame; if (dock.hidden) toggle(false, true); if (had) frame.contentWindow.postMessage({ craix: "ajustes" }, location.origin); }, abierto: () => !dock.hidden, cerrar: () => { if (!dock.hidden) toggle(false); }, ajustar: () => { fit(); redraw(); },
    /* Deja un mensaje escrito en el chat, sin enviarlo. */
    escribir: (texto) => { const had = !!frame; if (dock.hidden) toggle(false); tell(); const put = () => frame.contentWindow.postMessage({ craix: "escribir", texto, carpeta: input.value.trim() }, location.origin);
      if (had && frame.contentDocument && frame.contentDocument.readyState === "complete") put(); else frame.addEventListener("load", put, { once: true }); }, revisar: () => { const had = !!frame; if (dock.hidden) toggle(true); if (had) frame.contentWindow.postMessage({ craix: "revisar" }, location.origin); } };
  window.addEventListener("message", (e) => {
    if (e.origin === location.origin && e.data && e.data.craix === "cerrar" && !dock.hidden) { toggle(false); btn.focus(); }
  });
  window.addEventListener("message", (e) => {          // la persona escribió en el chat la dirección de otra campaña
    if (e.origin !== location.origin || !e.data || e.data.craix !== "abrir" || !e.data.carpeta) return;
    if (String(e.data.carpeta) === input.value.trim()) { told = input.value.trim(); return; }      // ya está abierta: no se pierde lo que mira
    input.value = told = String(e.data.carpeta); showView("viewProcess", true); scan();
  });
  window.addEventListener("message", (e) => {          // un paso del recorrido abre su pestaña, si ya está habilitada
    const v = e.origin === location.origin && e.data && e.data.craix === "ver" && document.querySelector(`nav.tabs [data-view="${CSS.escape(String(e.data.vista))}"]`);
    if (v) v.click();
  });
  window.addEventListener("craix:theme", (e) => { if (frame) frame.contentWindow.postMessage({ craix: "tema", tema: e.detail }, location.origin); });
  setInterval(tell, 1500);            // la carpeta tambien cambia desde «Examinar» y las campañas recientes
})();
