/* Plantilla de informes: se cambia a la izquierda y la vista previa (datos de ejemplo) se actualiza sola. Nada se guarda hasta «Guardar». */
(function () {
  let draft = {}, wait = 0, turn = 0;
  const kinds = () => [...document.querySelectorAll('[name="tplKind"]')];
  function paint(r) {
    $("tplMain").value = r.usa.principal.toLowerCase(); $("tplAccent").value = r.usa.acento.toLowerCase();
    $("tplAuto").disabled = !r.principal && !r.acento;
    $("tplSw").hidden = !r.del_logo.length;
    $("tplSwList").replaceChildren(...r.del_logo.map((c) => {
      const b = document.createElement("button"); b.type = "button"; b.style.background = c; b.title = `Usar ${c} como color principal`; b.setAttribute("aria-label", b.title);
      b.onclick = () => { draft.principal = c; draft.acento = ""; show(); }; return b;
    }));
  }
  function fit() {
    const f = $("tplFrame"), z = f.currentCSSZoom || 1, w = 900 * z, h = 1500 * z, k = ($("tplView").clientWidth - 2) / w;      // crAIX reduce la página en pantallas pequeñas
    Object.assign(f.style, { width: `${w}px`, height: `${h}px`, transform: `scale(${k})`, marginBottom: `${-h * (1 - k)}px`, marginRight: `${-w * (1 - k)}px` });
  }
  async function show() {
    const mine = ++turn;
    try { const r = await api("/api/informe/vista", { method: "POST", body: draft }); if (mine !== turn) return; paint(r); $("tplFrame").srcdoc = r.html; fit(); } catch (e) { toast(e.message, true); }
  }
  const soon = () => { clearTimeout(wait); wait = setTimeout(show, 250); };
  async function open() {
    try {
      const r = await api("/api/informe/plantilla");
      draft = { estilo: r.estilo, principal: r.principal, acento: r.acento, lema: r.lema, pie: r.pie };
      kinds().forEach((k) => { k.checked = k.value === r.estilo; }); $("tplMotto").value = r.lema; $("tplFoot").value = r.pie;
      paint(r); if (!$("tplDlg").open) $("tplDlg").showModal(); show();
    } catch (e) { toast(e.message, true); }
  }
  kinds().forEach((k) => k.addEventListener("change", () => { draft.estilo = k.value; show(); }));
  $("tplMain").addEventListener("input", (e) => { draft.principal = e.target.value; soon(); });
  $("tplAccent").addEventListener("input", (e) => { draft.acento = e.target.value; soon(); });
  $("tplAuto").addEventListener("click", () => { draft.principal = draft.acento = ""; show(); });
  $("tplMotto").addEventListener("input", (e) => { draft.lema = e.target.value; soon(); });
  $("tplFoot").addEventListener("input", (e) => { draft.pie = e.target.value; soon(); });
  $("tplForm").addEventListener("submit", async (e) => {
    e.preventDefault(); $("tplSave").disabled = true;
    try { await api("/api/informe/plantilla", { method: "POST", body: draft }); $("tplDlg").close(); toast("Plantilla guardada. Los informes nuevos salen así."); } catch (err) { toast(err.message, true); }
    $("tplSave").disabled = false;
  });
  $("tplClose").addEventListener("click", () => $("tplDlg").close());
  $("tplOpen").addEventListener("click", open);
  window.addEventListener("resize", () => { if ($("tplDlg").open) fit(); });
  document.addEventListener("click", (e) => { if (e.target.closest && e.target.closest("[data-plantilla]")) open(); });
  window.craixPlantilla = { open, refresh: () => { if ($("tplDlg").open) open(); } };
})();
