/* Visor de imágenes a pantalla completa y enlaces a los archivos de la campaña. Lo usan crAIX, el panel del agente y /agente. */
"use strict";
(function () {
  const inside = window.parent !== window, here = location.origin;
  const SAFE = /^\/api\/(agent|review)\//;                     // solo imágenes que sirve el propio crAIX
  const secs = (s) => `${Number(s).toLocaleString("es-CO", { maximumFractionDigits: 1 })} s`;
  const name = (id) => String(id).split("/").pop();
  let dlg = null;

  /* Ir a un archivo (y al instante exacto) en crAIX: «Resumen» si ya está verificado, «Identificar» si ya tiene especie, o «Revisar». */
  window.irA = (lugar, carpeta) => {
    if (inside) { window.parent.postMessage({ craix: "ir", lugar: { ...lugar, desde: carpeta } }, here); return; }
    if (window.craixIr) { window.craixIr(lugar); return; }
    window.open("/#ir=" + encodeURIComponent(JSON.stringify({ ...lugar, carpeta })), "_blank");
  };
  window.enlaceA = (texto, lugar, carpeta) => {
    const a = document.createElement("a"); a.href = "#"; a.className = "ir"; a.textContent = texto; a.title = "Ver en crAIX";
    a.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); if (dlg && dlg.open) dlg.close(); const said = a.closest("#log > *"); window.irA(said ? { ...lugar, mensaje: said.textContent.slice(0, 6000) } : lugar, carpeta); });
    return a;
  };
  function show(src, lugares, carpeta) {
    if (!dlg) {
      dlg = document.createElement("dialog"); dlg.className = "visor"; dlg.setAttribute("aria-label", "Imagen ampliada");
      dlg.innerHTML = '<div class="v-box"><img alt="Imagen ampliada"></div><div class="v-bar"><div class="v-links"></div><small>Clic en la imagen para acercar</small><button type="button">Cerrar</button></div>';
      document.body.append(dlg);
      const box = dlg.firstChild, img = box.firstChild;
      img.addEventListener("click", (e) => {
        const r = img.getBoundingClientRect(), fx = (e.clientX - r.left) / r.width, fy = (e.clientY - r.top) / r.height;
        const near = box.classList.toggle("near"); img.style.width = near ? `${r.width * 2.4}px` : "";
        if (near) { box.scrollLeft = fx * img.offsetWidth - box.clientWidth / 2; box.scrollTop = fy * img.offsetHeight - box.clientHeight / 2; }
      });
      box.addEventListener("click", (e) => { if (e.target === box) dlg.close(); });
      dlg.querySelector("button").addEventListener("click", () => dlg.close());
    }
    const box = dlg.firstChild, links = dlg.querySelector(".v-links"); box.classList.remove("near"); box.firstChild.style.width = ""; box.firstChild.src = src;
    links.replaceChildren(); let last = "";
    (lugares || []).slice(0, 25).forEach((l) => {
      const n = name(l.id); if (n !== last) links.append(window.enlaceA("Ir a " + n, l, carpeta)); last = n;
      if (l.segundo != null) links.append(window.enlaceA(secs(l.segundo), l, carpeta));
    });
    if (!dlg.open) dlg.showModal();
  }
  /* En el panel, la imagen se abre en la ventana completa de crAIX, no dentro del panel. */
  window.verImagen = (src, lugares, carpeta) => {
    const u = new URL(src, location.href);
    if (inside && SAFE.test(u.pathname)) window.parent.postMessage({ craix: "imagen", src: u.pathname + u.search, lugares }, here); else show(src, lugares, carpeta);
  };
  /* Documento (Excel, Word, PDF, web…) a pantalla completa. */
  let doc = null;
  const docUrl = (carpeta, nombre, ver) => `/api/agent/archivo${ver ? "/ver" : ""}?carpeta=${encodeURIComponent(carpeta)}&nombre=${encodeURIComponent(nombre)}`;
  function showDoc(carpeta, nombre) {
    if (!doc) {
      doc = document.createElement("dialog"); doc.className = "visor doc"; doc.setAttribute("aria-label", "Documento");
      doc.innerHTML = '<iframe title="Documento"></iframe><div class="v-bar"><b class="v-links"></b><a class="v-down" download>Descargar</a><button type="button">Cerrar</button></div>';
      document.body.append(doc); doc.querySelector("button").addEventListener("click", () => doc.close()); doc.addEventListener("close", () => { doc.firstChild.src = "about:blank"; });
    }
    doc.firstChild.src = docUrl(carpeta, nombre, true); doc.querySelector("b").textContent = nombre.split("/").pop(); doc.querySelector("a").href = docUrl(carpeta, nombre);
    if (!doc.open) doc.showModal();
  }
  window.urlDocumento = docUrl;
  window.verDocumento = (carpeta, nombre) => { if (inside) window.parent.postMessage({ craix: "documento", carpeta, nombre }, here); else showDoc(carpeta, nombre); };
  if (!inside) window.addEventListener("message", (e) => {
    if (e.origin !== here || !e.data) return;
    if (e.data.craix === "imagen" && SAFE.test(e.data.src)) show(e.data.src, Array.isArray(e.data.lugares) ? e.data.lugares : []);
    if (e.data.craix === "documento" && e.data.carpeta && e.data.nombre) showDoc(String(e.data.carpeta), String(e.data.nombre));
    if (e.data.craix === "ir" && e.data.lugar && window.craixIr) window.craixIr(e.data.lugar);
  });
})();
