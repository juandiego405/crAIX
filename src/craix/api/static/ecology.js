// =============================================================== Analítica
// Cada página responde una pregunta en tres niveles: resultado principal → registros que lo sustentan →
// método de cálculo (bajo demanda). Toda cifra viene del servidor local; al pulsarla se abren sus registros.
(() => {
  const E = {
    v: "vista", a: null, proj: null, backups: [], busy: false, map: null, mapData: null, sel: null,
    listTab: "todas", listQ: "", placing: null, tempMk: null, base: null, spSel: null,
    sub: { actividad: "horario", reportes: "sib" },
    campSel: null, det: null, detSel: null,
    sib: { tipo: "registros", grano: "agregado", gen: "", formato: "sib", step: 1, preview: null, result: null },
    rateUnit: "camara", encMode: "conteos",
  };
  const LS = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch (e) { return d; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* */ } } };
  E.base = LS.get("craix.eco.base", "satelital");
  E.mapView = LS.get("craix.eco.mapview", "camaras");     // camaras | especie | riqueza
  E.mapSp = LS.get("craix.eco.mapsp", "");
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nf = (v, d = 0) => (v === null || v === undefined || v === "" ? "—" : Number(v).toLocaleString("es-CO", { maximumFractionDigits: d }));
  const ic = (id, cls = "") => `<svg class="eci ${cls}" aria-hidden="true"><use href="#e-${id}"/></svg>`;
  const folder = () => $("folderInput").value.trim();
  const author = () => ($("reviewerInput") && $("reviewerInput").value.trim()) || "";
  const body = () => $("ecoBody");
  const post = (path, extra = {}) => api(path, { method: "POST", body: { data_folder: folder(), autor: author(), ...extra } });
  const pointSeen = (c) => ({ punto: c.lat !== null ? [c.lat, c.lon] : [] });          // lo que se mostraba: si otra persona ya lo cambió, crAIX pregunta
  const RANK = { species: "especie", subspecies: "subespecie", genus: "género", family: "familia", order: "orden", class: "clase", kingdom: "reino", "sin rango": "sin rango" };
  const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const fdate = (iso, time = false) => { if (!iso) return "—"; const d = String(iso); const [y, m, dd] = d.slice(0, 10).split("-"); return `${Number(dd)} ${MONTHS[Number(m) - 1]} ${y}${time && d.length > 11 ? ` · ${d.slice(11, 16)}` : ""}`; };
  const pl = (n, one, many) => `${nf(n)} ${n === 1 ? one : many}`;
  // Coordenadas siempre con coma decimal, igual que en la plantilla y en Excel en español (7,602778).
  // Al escribir se aceptan coma o punto.
  const fc = (v) => (v === null || v === undefined || v === "" || isNaN(Number(v)) ? "" : Number(v).toFixed(6).replace(/\.?0+$/, "").replace(".", ","));
  const fpair = (lat, lon) => `${fc(lat)}; ${fc(lon)}`;
  const fobj = (o) => Object.entries(o || {}).filter(([, v]) => v && (!Array.isArray(v) || v.length));

  const PAGES = {
    campanas: ["Campañas", "Todas las campañas abiertas en este equipo, en qué va cada una y qué se ha entregado."],
    vista: ["Vista general", "Qué has encontrado y qué falta completar."],
    mapa: ["Mapa y cámaras", "Dónde están las cámaras y qué falta para ubicarlas."],
    especies: ["Especies y conservación", "Qué especies están confirmadas y qué se sabe de su conservación."],
    encuentros: ["Encuentros y esfuerzo", "Cuántos encuentros se registraron y con qué esfuerzo de muestreo."],
    actividad: ["Actividad registrada", "A qué hora se registraron los encuentros."],
    pendientes: ["Calidad y pendientes", "Qué debes completar para que los resultados sean utilizables."],
    reportes: ["Reportes y exportación", "Elija qué necesita entregar y revise los datos antes de descargar."],
    metodos: ["Métodos y fuentes", "Cómo se calcula cada cifra y de dónde salen los datos."],
    config: ["Datos de la campaña", "Nombre, institución, periodos e instalaciones de las cámaras. Se completan una vez y se reutilizan en informes y entregas."],
  };

  // ------------------------------------------------------------------ filtros (3 visibles + «Más filtros»)
  function filters() {
    const per = $("efPer").value === "custom";
    return {
      campana: $("efCamp").value || null, camaras: $("efCam").value ? [$("efCam").value] : null,
      desde: per ? $("efFrom").value || null : null, hasta: per ? $("efTo").value || null : null,
      estaciones: $("efSt").value ? [$("efSt").value] : null, despliegue: $("efDep").value || null,
      taxon: $("efTax").value || null, revision: $("efRev").value || null,
      identificacion: $("efWho").value || null,
    };
  }
  function fillSelect(id, items, all) {
    const el = $(id), cur = el.value;
    el.innerHTML = `<option value="">${all}</option>` + items.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join("");
    if ([...el.options].some((o) => o.value === cur)) el.value = cur;
  }
  function renderChips() {
    const o = E.a ? E.a.opciones : { estaciones: [], despliegues: [], taxones: [] };
    const label = { efSt: ["Estación", (v) => (o.estaciones.find((s) => s.id === v) || {}).nombre || v], efDep: ["Despliegue", (v) => v],
      efTax: ["Especie", (v) => (o.taxones.find((t) => t[0] === v) || [])[1] || v], efRev: ["Revisión", (v) => v], efWho: ["Especie confirmada por", () => "Solo personas"] };
    const act = Object.keys(label).filter((id) => $(id).value);
    $("efMoreN").textContent = act.length; $("efMoreN").hidden = !act.length;
    const chips = act.map((id) => `<button type="button" class="ef-chip" data-clear="${id}" title="Quitar filtro">${label[id][0]}: <b>${esc(label[id][1]($(id).value))}</b> ✕</button>`);
    if ($("efPer").value === "custom" && ($("efFrom").value || $("efTo").value)) chips.unshift(`<span class="ef-chip static">Periodo: <b>${esc(fdate($("efFrom").value))} – ${esc(fdate($("efTo").value))}</b></span>`);
    $("efChips").innerHTML = chips.length ? `<span class="muted">Filtros activos:</span>${chips.join("")}` : "";
  }

  // ------------------------------------------------------------------ carga
  async function load() {
    if (E.v === "campanas") return render();          // el registro no depende de la carpeta abierta
    if (!folder()) { body().innerHTML = `<p class="eco-empty">Elija una carpeta madre en <b>Procesar</b>.</p>`; return; }
    if (E.busy) return;
    E.busy = true;
    if (!E.a) body().innerHTML = `<p class="eco-empty">Calculando…</p>`;
    try {
      E.a = await post("/api/eco/analyze", { filtros: filters(), unidad: E.rateUnit });
      XP.tb = XP.ct = null;                                  // se prepararon con los datos o filtros anteriores
      const o = E.a.opciones;
      fillSelect("efCamp", o.campanas.map((c) => [c.id, c.nombre || c.id]), "Todas");
      $("efCampWrap").hidden = !o.campanas.length;          // la carpeta madre ya es la campaña
      fillSelect("efCam", (o.camaras || []).map((c) => [c, c]), "Todas");
      fillSelect("efSt", o.estaciones.map((s) => [s.id, s.nombre || s.id]), "Todas");
      fillSelect("efDep", o.despliegues.map((d) => [d.id, d.etiqueta || d.id]), "Todos");
      fillSelect("efTax", o.taxones.map(([k, n]) => [k, n]), "Todas");
      $("ecoProjName").textContent = E.a.proyecto.nombre || "Campaña sin nombre";
      const n = tasks().length;
      $("ecoPendN").textContent = n; $("ecoPendN").hidden = !n;
      renderChips();
      await render();
    } catch (e) { body().innerHTML = `<div class="eco-card"><p class="eco-err">${esc(e.message)}</p></div>`; }
    finally { E.busy = false; }
  }

  async function render() {
    document.querySelectorAll("#viewEco [data-v]").forEach((b) => b.classList.toggle("on", b.dataset.v === E.v));
    const [t, s] = PAGES[E.v];
    $("ecoTitle").textContent = t; $("ecoSub").textContent = s;
    $("ecoTitleChips").innerHTML = ""; $("ecoActions").innerHTML = "";
    $("ecoFilters").hidden = ["metodos", "config", "campanas"].includes(E.v);
    if (E.v !== "mapa" && E.map) { E.map.remove(); E.map = null; }
    if (E.v !== "vista" && E.mini) { E.mini.remove(); E.mini = null; }
    const fn = { campanas, vista, mapa, especies, encuentros, actividad, pendientes, reportes, metodos, config }[E.v];
    await fn();
    $("ecoMain").scrollTop = 0;
  }
  const go = (v) => { E.v = v; render(); };

  // ------------------------------------------------------------------ piezas comunes
  const chip = (txt, kind = "", icon = "") => `<span class="ec ${kind}">${icon ? ic(icon) : ""}${txt}</span>`;
  const card = (title, inner, extra = "", cls = "") => `<section class="eco-card ${cls}">${title ? `<header class="eco-ch"><h3>${title}</h3>${extra}</header>` : ""}${inner}</section>`;
  const banner = (kind, icon, html, action = "") => `<div class="eco-ban ${kind}">${ic(icon)}<div>${html}</div>${action}</div>`;
  const btn = (txt, attrs = "", kind = "ghost", icon = "") => `<button type="button" class="eb ${kind}" ${attrs}>${icon ? ic(icon) : ""}${txt}</button>`;
  const details = (summary, inner, side = "", open = false) => `<details class="eco-det" ${open ? "open" : ""}><summary><span>${summary}</span>${side ? `<span class="eco-det-side">${side}</span>` : ""}</summary><div class="eco-det-b">${inner}</div></details>`;
  const drillBtn = (ids, label, txt) => (ids && ids.length ? `<button type="button" class="eco-link" data-ids="${esc(ids.join(","))}" data-label="${esc(label)}">${txt ?? nf(ids.length)}</button>` : (txt ?? "0"));
  function table(cols, rows, cls = "") {
    if (!rows.length) return `<p class="muted">Sin registros.</p>`;
    return `<table class="eco-t ${cls}"><thead><tr>${cols.map((c) => `<th scope="col">${c}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((v) => `<td>${v}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  }
  function bars(rows, opts = {}) {
    if (!rows.length) return `<p class="muted">Sin encuentros con estos filtros.</p>`;
    const mx = Math.max(...rows.map((r) => r.value || 0)) || 1;
    return `<div class="eco-bars" role="list">${rows.map((r) => `
      <button type="button" class="eco-bar" role="listitem" ${r.ids && r.ids.length ? `data-ids="${esc(r.ids.join(","))}" data-label="${esc(r.plain || r.label)}"` : ""} aria-label="${esc(r.plain || r.label)}: ${nf(r.value, opts.d || 0)} ${esc(opts.unit || "")}">
        <span class="eb-l">${r.label}</span><span class="eb-t"><span class="eb-f" style="width:${Math.max(1.5, 100 * (r.value || 0) / mx)}%"></span></span>
        <span class="eb-v">${nf(r.value, opts.d || 0)}</span></button>`).join("")}</div>`;
  }
  const sci = (name, common) => `<i>${esc(name)}</i>${common && common !== name ? ` <small class="muted">${esc(common)}</small>` : ""}`;
  const provisional = () => !E.a.esfuerzo.calculable || !E.a.proyecto.zona_horaria;
  const groupEvents = () => {
    const m = {};
    E.a.episodios.lista.forEach((e) => { (m[e.taxon_clave] ||= { taxon: e.taxon, comun: e.nombre_comun, rango: e.rango, n: 0, ids: [] }); m[e.taxon_clave].n++; m[e.taxon_clave].ids.push(e.id); });
    return Object.entries(m).map(([k, v]) => ({ key: k, ...v })).sort((a, b) => b.n - a.n || a.taxon.localeCompare(b.taxon));
  };
  const criterion = () => { const p = E.a.episodios.politica; return `${nf(p.umbral_min)} min · misma especie y ${p.integrar_pareadas ? "estación" : "cámara"} · ${p.modo === "encadenado" ? "encadenada" : "anclada al primer registro"}`; };

  // tareas accionables: cada una dice qué se obtiene al completarla (nunca repetidas)
  // registros verificados cuya fecha no cae en ninguna instalación de su cámara: no cuentan como encuentros ni
  // salen en la entrega SiB. Se dice por qué y se ofrece corregir la instalación (no se cambian fechas solas).
  const dshort = (t) => t ? fdate(String(t).slice(0, 10)) : "";
  function outsideText(r) {
    const files = r.desde === r.hasta ? `del ${dshort(r.desde)}` : `del ${dshort(r.desde)} al ${dshort(r.hasta)}`;
    if (r.motivo === "sin_instalacion") return `<b>${esc(r.camara)}</b>: archivos ${files}, pero la cámara no tiene instalación registrada.`;
    if (r.motivo === "en_falla") return `<b>${esc(r.camara)}</b>: archivos ${files}, pero la cámara figura sin funcionar ${r.fallas.map((f) => `${btn(`${fdate(f.inicio, true)} → ${fdate(f.fin, true)}`, `data-edit="fallas" data-id="${esc(f.id)}"`, "link")}`).join("; ")}.`;
    const inst = r.instalaciones.map((d) => `${d.instalacion ? dshort(d.instalacion) : "sin fecha"} → ${d.retiro ? dshort(d.retiro) : "sin retiro"}`).join("; ");
    return `<b>${esc(r.camara)}</b>: archivos ${files}; instalación registrada ${esc(inst)}.`;
  }
  function outsideBanner() {
    const out = (E.a && E.a.fuera_de_fechas) || [];
    if (!out.length) return "";
    const n = out.reduce((t, r) => t + r.registros, 0);
    const fix = out.every((r) => r.motivo === "en_falla") ? (out.length === 1 && out[0].fallas.length === 1 ? btn("Corregir la falla", `data-edit="fallas" data-id="${esc(out[0].fallas[0].id)}"`, "dark") : "")
      : out.length === 1 && out[0].instalaciones.length === 1 ? btn("Corregir fechas", `data-edit="despliegues" data-id="${esc(out[0].instalaciones[0].id)}"`, "dark")
      : btn("Revisar instalaciones", 'data-task="fechas"', "dark");
    return banner("warn", "cal", `${pl(n, "registro verificado no cuenta", "registros verificados no cuentan")} como encuentro porque su fecha queda fuera de la instalación de la cámara o dentro de una falla:
      <ul class="eco-outl">${out.map((r) => `<li>${outsideText(r)}</li>`).join("")}</ul>
      <small>Por eso esas especies aparecen con 0 encuentros y no salen en la plantilla del SiB. Corrija las fechas de la instalación o de la falla (o la hora de la cámara).</small>`, fix);
  }
  function tasks() {
    const a = E.a, q = a.calidad, inv = a.inventario, out = [];
    const cov = a.cobertura || { camaras: 0, mapa: { faltan: [] }, esfuerzo: { faltan: [] } };
    const cams = a.opciones.camaras_estado || {};
    if (inv.sin_procesar) out.push({ id: "procesar", icon: "play", t: `Procesar ${pl(inv.sin_procesar, "archivo restante", "archivos restantes")}`, s: "Los incorpora a las especies, los encuentros y el mapa.", b: "Ir a Procesar" });
    if (q.pendientes_revision.length) out.push({ id: "revisar", icon: "eye", t: `Revisar ${pl(q.pendientes_revision.length, "archivo procesado", "archivos procesados")}`, s: "Confirme qué archivos tienen animales; solo así cuentan en los resultados.", b: "Ir a Revisar" });
    if (q.recortes_pendientes.length) out.push({ id: "recortes", icon: "paw", t: `Verificar ${pl(q.recortes_pendientes.length, "recorte", "recortes")}`, s: "Solo las especies verificadas entran al inventario y a los encuentros.", b: "Ir a Identificar" });
    if (q.solo_ia.length) out.push({ id: "soloia", icon: "eye", t: `${pl(q.solo_ia.length, "registro aceptado", "registros aceptados")} solo por la IA`, s: "Cuentan en los resultados y las entregas lo dicen. Puede dejar solo lo que confirmó una persona.", b: "Dejar solo personas" });
    const unplaced = cov.mapa.faltan.length - (cams.traslados || 0) - (cams.conflictos || 0);
    if (unplaced > 0) out.push({ id: "ubicar", icon: "pin", t: `Ubicar ${pl(unplaced, "cámara", "cámaras")}`, s: "Incorpora al mapa los registros de esas cámaras.", b: "Completar ubicaciones" });
    if (cams.traslados) out.push({ id: "traslados", icon: "pin", t: `Confirmar ${pl(cams.traslados, "traslado", "traslados")}`, s: "El GPS indica dos sitios: cada foto queda en el sitio donde se tomó.", b: "Revisar" });
    if (cams.conflictos) out.push({ id: "conflictos", icon: "warn", t: `Resolver ${pl(cams.conflictos, "ubicación en conflicto", "ubicaciones en conflicto")}`, s: "Deja una sola ubicación por sitio y periodo.", b: "Revisar" });
    if (cov.esfuerzo.faltan.length) out.push({ id: "fechas", icon: "cal", t: `Completar fechas de ${pl(cov.esfuerzo.faltan.length, "instalación", "instalaciones")}`, s: "Permite incluirlas en el cálculo de días‑trampa.", b: "Completar" });
    if (!a.proyecto.zona_horaria) out.push({ id: "zona", icon: "clock", t: "Definir la zona horaria", s: "Sin ella las horas son provisionales y no se calcula la actividad horaria.", b: "Configurar" });
    if (q.taxones_ambiguos.length) out.push({ id: "ambiguos", icon: "paw", t: `Resolver ${pl(q.taxones_ambiguos.length, "nombre ambiguo", "nombres ambiguos")}`, s: "Fija el nombre científico que irá al informe y a la entrega SiB.", b: "Resolver" });
    if (q.multiespecie_sin_conteo_por_taxon.length) out.push({ id: "multi", icon: "layers", t: "Conteo por especie pendiente", s: "En archivos con varias especies el conteo del archivo no se reparte entre ellas.", n: pl(q.multiespecie_sin_conteo_por_taxon.length, "observación", "observaciones"), b: "Ver registros", ids: q.multiespecie_sin_conteo_por_taxon });
    const open = a.esfuerzo.fallas_abiertas || [];
    if (open.length) out.push({ id: "falla", icon: "cal", t: `Completar las fechas de ${pl(open.length, "falla", "fallas")}`, s: "Sin inicio y fin no se descuenta: ese tiempo cuenta como si la cámara hubiera funcionado.", b: "Completar", dep: open[0] });
    const outd = a.fuera_de_fechas || [];
    if (outd.length && outd.every((r) => r.motivo === "en_falla")) out.unshift({ id: "falla", icon: "warn", t: `Registros con la cámara sin funcionar (${outd.map((r) => r.camara).join(", ")})`, s: "No entran en los cálculos hasta corregir las fechas de la falla.", n: pl(outd.reduce((t, r) => t + r.registros, 0), "registro", "registros"), b: "Corregir", dep: outd[0].fallas[0].id });
    else if (outd.length) out.unshift({ id: "fuera", icon: "warn", t: `Fechas que dejan registros por fuera (${outd.map((r) => r.camara).join(", ")})`, s: "Esos registros no cuentan como encuentros ni salen en la entrega SiB hasta corregir la instalación o la falla.", n: pl(outd.reduce((t, r) => t + r.registros, 0), "registro", "registros"), b: "Corregir", dep: outd[0].instalaciones.length === 1 && outd.length === 1 ? outd[0].instalaciones[0].id : "" });
    else if (q.fuera_de_despliegue.length && !cov.esfuerzo.faltan.length) out.push({ id: "fueraarch", icon: "cal", t: "Archivos fuera de una instalación", s: "Su fecha no cae en ningún periodo operativo: revise las fechas o corrija la hora de la cámara.", n: pl(q.fuera_de_despliegue.length, "archivo", "archivos"), b: "Ver registros", ids: q.fuera_de_despliegue });
    if ((q.reloj_dudoso || []).length) out.unshift({ id: "reloj", icon: "clock", t: `Revisar la hora de ${pl(q.reloj_dudoso.length, "cámara", "cámaras")}: ${q.reloj_dudoso.slice(0, 4).join(", ")}${q.reloj_dudoso.length > 4 ? "…" : ""}`, s: "Su fecha no va con las demás: el reloj pudo quedar sin poner.", b: "Corregir la hora" });
    if (q.fechas_estimadas.length) out.push({ id: "fechasest", icon: "cal", t: "Fechas estimadas", s: "Sin fecha en los metadatos: se usó la fecha de modificación del archivo.", n: pl(q.fechas_estimadas.length, "archivo", "archivos"), b: "Ver registros", ids: q.fechas_estimadas });
    return out;
  }
  async function doTask(id, ids, dep) {
    if (id === "fuera") return dep ? editEntity("despliegues", dep) : locFill("fechas");
    if (id === "zona") return go("config");
    if (id === "soloia") { $("efWho").value = "persona"; return $("efWho").dispatchEvent(new Event("change")); }
    if (id === "reloj") return clockDialog(E.a.calidad.reloj_dudoso);
    if (id === "reloj0") return clockDialog();
    if (id === "falla") return editEntity("fallas", dep);
    if (id === "despliegues" || id === "fechas" || id === "ubicar") return locFill(id === "ubicar" ? "ubicar" : "fechas");
    if (id === "procesar") return showView("viewProcess", true);
    if (id === "revisar") return showView("viewReview", true);
    if (id === "recortes") return showView("viewSpecies", true);
    if (id === "traslados" || id === "conflictos") { E.listTab = id; return go("mapa"); }
    if (id === "ambiguos") return go("especies");
    if (ids) return openRecords(ids, "Registros afectados");
  }
  // lo pendiente se ve en ámbar (icono, borde y botón); lo terminado o disponible, en verde
  const taskRow = (t) => `<li class="eco-task pend">${`<span class="et-ic">${ic(t.icon)}</span>`}<div><b>${esc(t.t)}</b><span>${esc(t.s)}</span></div>${t.n ? `<span class="ec warn">${esc(t.n)}</span>` : ""}${btn(t.b, `data-task="${t.id}" ${t.ids ? `data-ids="${esc(t.ids.join(","))}"` : ""} ${t.dep ? `data-dep="${esc(t.dep)}"` : ""}`, "pend")}</li>`;

  // ------------------------------------------------------------------ 1. vista general
  // Nombre de la campaña, periodo observado, especies verificadas, encuentros y mapa desde el primer momento.
  // Cada indicador dice cuántas cámaras cubre; la siguiente acción explica qué se obtiene al completarla.
  const periodText = (a, b) => (a ? `${fdate(a)} – ${fdate(b)}` : "Sin fechas");
  async function vista() {
    const a = E.a, inv = a.inventario, ep = a.episodios, q = a.calidad, p = a.proyecto;
    const cov = a.cobertura, per = a.periodos, obs = per.observado, N = cov.camaras;
    $("ecoTitle").textContent = p.nombre || "Vista general";
    $("ecoSub").textContent = `Vista general de la campaña${p.proyecto_red ? ` · ${p.proyecto_red}` : ""}`;
    $("ecoTitleChips").innerHTML = btn("Editar nombre", 'data-campname="1"', "link", "pencil");
    $("ecoActions").innerHTML = btn("Generar informe", 'data-go="reportes"', "primary", "file");
    const g = groupEvents();
    const higher = g.filter((x) => !["species", "subspecies"].includes(x.rango));
    const t = tasks();
    const effOk = cov.esfuerzo.ok, mapOk = cov.mapa.ok;
    const opDates = per.operativo.flatMap((o) => o.instalaciones).filter((d) => d.instalacion);
    const opRange = opDates.length ? `${fdate(opDates.map((d) => d.instalacion).sort()[0])} – ${opDates.every((d) => d.retiro) ? fdate(opDates.map((d) => d.retiro).sort().pop()) : "…"}` : "";
    const days = a.esfuerzo.dias_camara;
    const next = t.slice(0, 4).map(taskRow).join("") + `<li class="eco-task"><span class="et-ic">${ic("file")}</span><div><b>Generar informe</b><span>Produce el reporte con los datos disponibles e indica la cobertura de cada resultado.</span></div>${btn("Generar", 'data-go="reportes"', "outline")}</li>`;
    body().innerHTML = `
      ${inv.sin_procesar ? banner("pending", "warn", `<b>Resultados parciales</b> · ${nf(inv.sin_procesar)} archivos aún sin procesar`, btn("Continuar procesamiento", 'data-task="procesar"', "pend-solid", "play")) : ""}
      ${!inv.universo_completo ? banner("info", "info", "Datos de un CSV importado: solo se conocen los archivos con animales.") : ""}
      <div class="eco-periods">
        <div><span>Periodo observado en archivos</span><b>${periodText(obs.inicio, obs.fin)}</b><small>${obs.estimado ? "Incluye fechas estimadas (fecha de modificación del archivo)" : obs.fechas_estimadas ? `${pl(obs.fechas_estimadas, "fecha estimada", "fechas estimadas")} dentro del periodo` : "Primera y última captura de todas las cámaras"}</small></div>
        <div class="${effOk < N ? "pend" : ""}"><span>Periodo operativo de las cámaras</span><b>${effOk ? opRange || "—" : "Sin fechas de instalación"}</b><small>${effOk} de ${pl(N, "cámara", "cámaras")} con instalación y retiro ${effOk < N ? btn("Completar", 'data-task="fechas"', "link pend") : ""}</small></div>
        <div><span>Periodo declarado</span><b>${p.periodo_inicio ? periodText(p.periodo_inicio, p.periodo_fin) : "No declarado"}</b><small>Opcional: el periodo oficial del monitoreo ${btn(p.periodo_inicio ? "Editar" : "Agregar", 'data-go="config"', "link")}</small></div>
      </div>
      <div class="eco-kpis">
        <div class="eco-kpi"><b>${nf(inv.n_especies)}</b><span>Especies verificadas</span><small>${higher.length ? `y ${pl(higher.length, "registro", "registros")} a rango superior · ` : ""}${cov.especies.ok === N ? (N === 1 ? "de la cámara" : `de las ${N} cámaras`) : `de ${cov.especies.ok} de ${pl(N, "cámara", "cámaras")} con archivos`}</small></div>
        <div class="eco-kpi"><b>${nf(ep.lista.length)}</b><span>Encuentros independientes</span><small>Agrupación ${nf(ep.politica.umbral_min)} min · todas las cámaras</small></div>
        <div class="eco-kpi ${mapOk < N ? "pend" : ""}"><b>${mapOk} de ${N}</b><span>Cámaras en el mapa</span><small>${mapOk === N ? "Todas ubicadas" : `Faltan ${esc(cov.mapa.faltan.slice(0, 3).join(", "))}${cov.mapa.faltan.length > 3 ? "…" : ""}`}</small></div>
        <div class="eco-kpi ${effOk < N ? "pend" : ""}"><b>${days === null ? "—" : nf(days, 1)}</b><span>Días‑cámara de esfuerzo</span><small>${effOk ? `Esfuerzo calculado para ${effOk} de ${pl(N, "cámara", "cámaras")}` : "No calculable: faltan fechas de instalación y retiro"}</small></div>
      </div>
      <div class="eco-grid-2-1">
        ${card("Mapa de la campaña", `<div class="eco-mini" id="ecoMini" role="application" aria-label="Mapa de la campaña"><p class="eco-empty">Cargando mapa…</p></div>
          <p class="eco-note">${ic("info")}${mapOk < N ? `Mapa con ${mapOk} de ${pl(N, "cámara", "cámaras")}. Las que faltan siguen en las especies y los encuentros.` : "Clic en una cámara para ver sus archivos."}</p>`, btn("Abrir mapa", 'data-go="mapa"', "link"))}
        ${card("Siguientes pasos", `<ul class="eco-tasks compact">${next}</ul>${t.length > 4 ? `<button type="button" class="eco-link" data-go="pendientes">Ver los ${t.length} pendientes ${ic("arrow")}</button>` : ""}`)}
      </div>
      ${card(`Especies verificadas y encuentros ${provisional() ? chip("Provisional", "warn") : ""}`,
        bars(g.map((x) => ({ label: ["species", "subspecies"].includes(x.rango) ? sci(x.taxon, x.comun) : `${esc(x.taxon)} <small class="muted">(${esc(RANK[x.rango] || x.rango)})</small>`, plain: x.taxon, value: x.n, ids: x.ids })), { unit: "encuentros" }) +
        `<p class="eco-note">${ic("info")}Conteos de encuentros; no equivalen a individuos únicos. Cada barra abre los encuentros y, desde ellos, el video o la foto que los respalda.</p>` +
        details("Cómo se agrupan", `<p>Un encuentro reúne los registros de una misma especie en la misma ${ep.politica.integrar_pareadas ? "estación" : "cámara"} mientras no pasen ${nf(ep.politica.umbral_min)} minutos o más entre el fin de uno y el inicio del siguiente. Otra especie en medio no lo corta.</p><p class="muted">Criterio actual: ${esc(criterion())}. ${btn("Ver método completo", 'data-method="episodios"', "link")}</p>`),
        ep.lista.length ? `<button type="button" class="eco-link" data-ids="${esc(ep.lista.map((e) => e.id).join(","))}" data-label="Encuentros">Ver los ${nf(ep.lista.length)} encuentros ${ic("arrow")}</button>` : "")}
      ${card("", `<div class="eco-split"><div class="eco-big-ok ${inv.archivos_verificados < inv.archivos ? "pend" : ""}">${ic(inv.archivos_verificados < inv.archivos ? "warn" : "check", "lg")}<div><b>${nf(inv.archivos_verificados)} de ${nf(inv.archivos)} archivos verificados</b><span>${nf(inv.recortes_verificados)} recortes verificados · ${nf(q.aceptados)} aceptados · ${nf(q.corregidos)} corregidos${inv.recortes > inv.recortes_verificados ? ` · ${nf(inv.recortes - inv.recortes_verificados)} sin verificar` : ""}</span></div></div>
        <p class="eco-note">${ic("info")}Los recortes no son individuos únicos.</p><button type="button" class="eco-link" data-go="pendientes">Ver calidad</button></div>`, "", "slim")}
      ${details("Datos y metodología", `<dl class="eco-dl"><dt>Campaña</dt><dd>${esc(p.nombre)} <code>${esc(p.id)}</code></dd><dt>Fuente</dt><dd>${a.fuente === "csv" ? "CSV importado (solo lectura)" : `Carpeta madre «${esc(p.nombre_carpeta || "")}»`}</dd><dt>Versión de datos</dt><dd><code>${esc(a.version_datos)}</code></dd>
        <dt>Zona horaria</dt><dd>${esc(p.zona_horaria || "—")}${p.zona_horaria_predeterminada ? " (predeterminada)" : ""}</dd><dt>Encuentros</dt><dd>${esc(criterion())} · política v${ep.politica.version}</dd></dl>
        ${btn("Abrir métodos y fuentes", 'data-go="metodos"', "link")}`)}`;
    try { E.mapData = await post("/api/eco/map", { filtros: filters() }); } catch (e) { $("ecoMini").innerHTML = `<p class="eco-empty">${esc(e.message)}</p>`; return; }
    if (E.v === "vista") drawMini();
  }
  function drawMini() {
    const el = $("ecoMini"); if (!el) return;
    if (!window.L) { el.innerHTML = `<p class="eco-empty">No se pudo cargar el visor de mapas.</p>`; return; }
    el.innerHTML = "";
    if (E.mini) { E.mini.remove(); E.mini = null; }
    const cams = E.mapData.camaras.filter((c) => c.lat !== null);
    E.mini = L.map(el, { zoomControl: false, attributionControl: true });
    L.control.zoom({ position: "bottomright" }).addTo(E.mini);
    const b = baseDef(E.base) || baseDef("satelital");
    if (b) {
      const o = { attribution: b.atribucion, maxZoom: b.max_zoom || 18 };
      if (b.max_native_zoom) o.maxNativeZoom = b.max_native_zoom;
      (b.tipo === "wms" ? L.tileLayer.wms(b.url, { ...o, layers: b.capas, format: "image/png" }) : L.tileLayer(b.url, o)).addTo(E.mini);
    }
    cams.forEach((c) => {
      const m = L.marker([c.lat, c.lon], { icon: camIcon(c, false), title: c.camara, keyboard: true }).addTo(E.mini);
      m.bindTooltip(`<b>${esc(c.camara)}</b>${c.estacion && c.estacion !== c.camara ? ` · ${esc(c.estacion)}` : ""}<br><small>Clic para ver sus archivos</small>`, { direction: "top", offset: [0, -30] });
      m.on("click", () => openLocation(c.estacion_id, c.despliegue_id, c));
    });
    if (cams.length) E.mini.fitBounds(cams.map((c) => [c.lat, c.lon]), { padding: [40, 40], maxZoom: 14 });
    else { E.mini.setView([6.2, -75.3], 6); el.insertAdjacentHTML("beforeend", `<div class="eco-mini-empty">${ic("pin")}<span>Aún no hay cámaras ubicadas</span>${btn("Completar ubicaciones", 'data-task="ubicar"', "primary")}</div>`); }
  }

  // ------------------------------------------------------------------ 2. mapa y cámaras
  async function mapa() {
    $("ecoActions").innerHTML = `${btn("Completar ubicaciones", 'data-locfill="ubicar" title="Tabla con todas las cámaras: pegue desde Excel Cámara, Este y Norte"', "primary", "pin")}
      <label class="eb ghost eco-file" title="CSV, GPX, KML o GeoJSON">${ic("upload")}Importar archivo<input type="file" id="ecoGeoFile" accept=".xlsx,.csv,.txt,.gpx,.kml,.geojson,.json" hidden></label>
      ${btn("Configurar mapa", 'data-mapcfg="1"', "ghost", "gear")}`;
    body().innerHTML = `<p class="eco-empty">Cargando mapa…</p>`;
    let md;
    try { md = E.mapData = await post("/api/eco/map", { filtros: filters() }); const pj = await post("/api/eco/project"); E.proj = pj.proyecto; E.backups = pj.respaldos; }
    catch (e) { body().innerHTML = `<div class="eco-card"><p class="eco-err">${esc(e.message)}</p></div>`; return; }
    const cams = md.camaras, n = (s) => cams.filter((c) => c.estado === s).length;
    $("ecoTitleChips").innerHTML = "";
    E.det = null; E.detSel = null;
    $("ecoSub").textContent = { especie: "Dónde apareció cada especie y con qué frecuencia por día de monitoreo.", riqueza: "Cuántas especies verificadas se documentaron en cada cámara." }[E.mapView] || PAGES.mapa[1];
    if (E.mapView !== "camaras") { try { E.det = await post("/api/eco/map/detections", { filtros: filters() }); } catch (e) { E.mapView = "camaras"; } }
    body().innerHTML = `
      ${mapToolsHTML()}
      <div class="eco-sumchips" ${E.mapView !== "camaras" ? "hidden" : ""}>${chip(pl(cams.length, "cámara", "cámaras"), "soft", "cam")}${chip(pl(n("ubicada"), "ubicada", "ubicadas"), "ok", "check")}${n("pendiente") ? `<button type="button" class="ec warn" data-tab="pendientes">${ic("warn")}${pl(n("pendiente"), "pendiente", "pendientes")}</button>` : ""}${n("conflicto") ? `<button type="button" class="ec bad" data-tab="conflictos">${ic("warn")}${n("conflicto")} en conflicto</button>` : ""}${n("traslado") ? `<button type="button" class="ec warn" data-tab="traslados">${ic("pin")}${pl(n("traslado"), "traslado por confirmar", "traslados por confirmar")}</button>` : ""}</div>
      ${n("pendiente") && E.mapView === "camaras" ? banner("pending", "pin", `<b>${pl(n("pendiente"), "cámara sin ubicación", "cámaras sin ubicación")}</b> · sus archivos no traen GPS. Pegue desde Excel la cámara y sus coordenadas Este y Norte (CTM12 / Origen Nacional) en <b>Completar ubicaciones</b> y verá cada punto antes de guardarlo.`) : ""}
      <div class="eco-mapgrid">
        <div class="eco-mapbox"><div class="eco-map" id="ecoMap" role="application" aria-label="Mapa de cámaras"></div><div class="eco-map-msg" id="ecoMapMsg" hidden></div><button type="button" class="eco-map-hint" id="ecoMapHint" data-mapcfg="1" hidden></button></div>
        <aside class="eco-card eco-camlist" id="ecoCamList"></aside>
      </div>
`;
    drawMap(md);
    renderCamList();
    bindMapTools();
    const f = $("ecoGeoFile"); if (f) f.addEventListener("change", importGeo);
  }

  // ------------------------------------------------------------------ lecturas del mapa
  // Cámaras (ubicar) · Detecciones por especie (tasa por 100 días-trampa) · Especies registradas por cámara.
  // Cada cámara se pinta en su punto; nunca se interpola entre cámaras (eso sugeriría que se observó el espacio
  // intermedio). El color es una sola gama de claro a oscuro; vacío = sin detecciones con esfuerzo y revisión
  // completos; gris = sin dato (esfuerzo desconocido o revisión incompleta): ahí la ausencia no se puede afirmar.
  const MAP_VIEWS = [["camaras", "Cámaras"], ["especie", "Detecciones por especie"], ["riqueza", "Especies registradas por cámara"]];
  const RAMP = 5;
  function mapToolsHTML() {
    const sp = E.det ? E.det.especies : [];
    if (E.mapView === "especie" && sp.length && !sp.some((x) => x.taxon_clave === E.mapSp)) E.mapSp = (sp.find((x) => ["species", "subspecies"].includes(x.rango)) || sp[0]).taxon_clave;
    const spSel = E.mapView === "especie" ? (sp.length
      ? `<label class="eco-mapsp">Especie<select id="ecoMapSp">${[["Especies", sp.filter((x) => ["species", "subspecies"].includes(x.rango))], ["Identificadas a un rango superior", sp.filter((x) => !["species", "subspecies"].includes(x.rango))]].filter(([, l]) => l.length).map(([g, l]) => `<optgroup label="${g}">${l.map((x) => `<option value="${esc(x.taxon_clave)}" ${x.taxon_clave === E.mapSp ? "selected" : ""}>${esc(x.taxon)}${x.nombre_comun && x.nombre_comun !== x.taxon ? ` · ${esc(x.nombre_comun)}` : ""} (${nf(x.encuentros)})</option>`).join("")}</optgroup>`).join("")}</select></label>`
      : `<span class="muted">Aún no hay especies verificadas con estos filtros.</span>`) : "";
    return `<div class="eco-maptools"><div class="eco-seg eco-mapview" role="tablist" aria-label="Lectura del mapa">${MAP_VIEWS.map(([k, t]) => `<button type="button" role="tab" data-mapview="${k}" aria-selected="${E.mapView === k}" class="${E.mapView === k ? "on" : ""}">${t}</button>`).join("")}</div>${spSel}</div>`;
  }
  function bindMapTools() {
    const s = $("ecoMapSp"); if (s) s.onchange = () => { E.mapSp = s.value; LS.set("craix.eco.mapsp", E.mapSp); E.detSel = null; drawMarkers(); updateLegend(); renderCamList(); };
  }
  // estado de una cámara en la lectura activa
  function detState(c) {
    if (E.mapView === "riqueza") {
      const n = c.especies.length;
      if (n) return { k: "det", n, v: n };
      return c.revision_completa ? { k: "cero", n: 0 } : { k: "nodata", n: 0 };
    }
    const t = c.taxones[E.mapSp];
    if (t) return t.tasa !== null ? { k: "det", n: t.encuentros, v: t.tasa, t } : { k: "sintasa", n: t.encuentros, t };
    return c.esfuerzo_conocido && c.revision_completa ? { k: "cero", n: 0 } : { k: "nodata", n: 0 };
  }
  // clases de la gama: intervalos iguales entre 0 y el máximo (se muestran en la leyenda)
  function detBins() {
    const vals = E.det.camaras.map(detState).filter((s) => s.k === "det").map((s) => s.v);
    const mx = Math.max(0, ...vals);
    if (!vals.length || mx <= 0) return { mx: 0, cls: () => 3, edges: [] };
    const k = E.mapView === "riqueza" ? Math.min(RAMP, mx) : RAMP;
    const step = mx / k;
    return { mx, k, cls: (v) => Math.min(k, Math.max(1, Math.ceil(v / step - 1e-9))) + (RAMP - k), edges: Array.from({ length: k }, (_, i) => [i * step, (i + 1) * step]) };
  }
  const detIcon = (c, st, bins, sel) => L.divIcon({ className: "", iconSize: [34, 34], iconAnchor: [17, 17],
    html: `<div class="eco-dot ${st.k === "det" ? `r${bins.cls(st.v)}` : st.k} ${sel ? "sel" : ""}"><b>${st.k === "nodata" ? "–" : nf(st.n)}</b><span>${esc(c.camara)}</span></div>` });
  function drawDetMarkers() {
    const bins = detBins();
    E.det.camaras.filter((c) => c.ubicada).forEach((c) => {
      const st = detState(c);
      const m = L.marker([c.lat, c.lon], { icon: detIcon(c, st, bins, c.equipo_id === E.detSel), keyboard: true, title: c.camara, zIndexOffset: st.k === "det" || st.k === "sintasa" ? 500 : 0 });
      m.bindTooltip(detTip(c, st), { direction: "top", offset: [0, -18] });
      m.on("click", () => { E.detSel = c.equipo_id; drawMarkers(); renderCamList(); });
      m.addTo(E.markers);
    });
  }
  function detTip(c, st) {
    if (E.mapView === "riqueza") return st.k === "det" ? `<b>${esc(c.camara)}</b> · ${pl(st.n, "especie", "especies")}` : `<b>${esc(c.camara)}</b> · ${st.k === "cero" ? "sin especies verificadas" : "revisión incompleta"}`;
    if (st.k === "det") return `<b>${esc(c.camara)}</b><br>${pl(st.n, "encuentro", "encuentros")} en ${nf(c.dias_activos, 1)} días activos · <b>${nf(st.v, 1)}</b> por 100 días-trampa`;
    if (st.k === "sintasa") return `<b>${esc(c.camara)}</b><br>${pl(st.n, "encuentro", "encuentros")} · tasa no disponible (faltan fechas)`;
    if (st.k === "cero") return `<b>${esc(c.camara)}</b><br>Sin detecciones en ${nf(c.dias_activos, 1)} días activos`;
    return `<b>${esc(c.camara)}</b><br>Sin dato: ${!c.esfuerzo_conocido ? "faltan fechas de instalación o retiro" : "revisión incompleta"}`;
  }
  function detLegend() {
    const bins = detBins();
    const unit = E.mapView === "riqueza" ? "especies" : "encuentros / 100 días-trampa";
    const steps = bins.edges.length ? bins.edges.map(([a, b], i) => `<span><i class="lg dot r${i + 1 + (RAMP - bins.edges.length)}"></i>${E.mapView === "riqueza" ? (bins.edges.length === bins.mx ? nf(b) : `${nf(Math.floor(a) + 1)}–${nf(Math.floor(b))}`) : `${nf(a, 1)}–${nf(b, 1)}`}</span>`).join("") : "";
    const any = (k) => E.det.camaras.some((c) => c.ubicada && detState(c).k === k);
    return `${steps ? `<span class="lg-t">${unit}</span>${steps}` : ""}${any("sintasa") ? `<span><i class="lg dot sintasa"></i>Detectada · sin tasa (faltan fechas)</span>` : ""}<span><i class="lg dot cero"></i>${E.mapView === "riqueza" ? "Sin especies (revisión completa)" : "Sin detecciones (esfuerzo y revisión completos)"}</span><span><i class="lg dot nodata"></i>Sin dato</span>`;
  }
  function renderDetList() {
    const box = $("ecoCamList"); if (!box) return;
    const cams = E.det.camaras.map((c) => ({ c, st: detState(c) }));
    const order = { det: 0, sintasa: 1, cero: 2, nodata: 3 };
    cams.sort((a, b) => order[a.st.k] - order[b.st.k] || (b.st.v ?? b.st.n) - (a.st.v ?? a.st.n) || a.c.camara.localeCompare(b.c.camara));
    const sp = E.mapView === "especie" ? E.det.especies.find((x) => x.taxon_clave === E.mapSp) : null;
    const head = E.mapView === "riqueza"
      ? `<header class="eco-ch"><h3>Especies registradas por cámara</h3></header><p class="muted small">¿Dónde se documentó mayor variedad? Número de especies verificadas en cada cámara (no incluye identificaciones a familia u orden).</p>`
      : sp ? `<header class="eco-ch"><h3><i>${esc(sp.taxon)}</i></h3></header><p class="muted small">${esc(sp.nombre_comun || "")} · ${pl(sp.encuentros, "encuentro", "encuentros")} en ${pl(sp.camaras, "cámara", "cámaras")}. La tasa describe la frecuencia de detección en cada cámara, no cuántos individuos hay.</p>`
      : `<header class="eco-ch"><h3>Detecciones por especie</h3></header>`;
    const val = ({ c, st }) => E.mapView === "riqueza" ? (st.k === "det" ? nf(st.n) : st.k === "cero" ? "0" : "—")
      : st.k === "det" ? `<b>${nf(st.v, 1)}</b>` : st.k === "sintasa" ? `<span class="eco-pend-t">sin fechas</span>` : st.k === "cero" ? "0" : `<span class="muted">—</span>`;
    box.innerHTML = `${head}
      <div id="ecoDetDetail">${E.detSel ? detDetailHTML() : ""}</div>
      <table class="eco-t eco-detl"><thead><tr><th scope="col">Cámara</th>${E.mapView === "riqueza" ? `<th scope="col">Especies</th>` : `<th scope="col">Encuentros</th><th scope="col">Días activos</th><th scope="col" title="Encuentros por 100 días-trampa">Tasa</th>`}</tr></thead>
      <tbody>${cams.map((x) => `<tr data-detsel="${esc(x.c.equipo_id)}" tabindex="0" class="${x.c.equipo_id === E.detSel ? "on" : ""}"><td><span class="eco-dot-mini ${x.st.k === "det" ? `r${detBins().cls(x.st.v)}` : x.st.k}"></span>${esc(x.c.camara)}${x.c.ubicada ? "" : ` <small class="eco-pend-t">sin ubicación</small>`}</td>
        ${E.mapView === "riqueza" ? `<td>${val(x)}</td>` : `<td>${x.st.n ? nf(x.st.n) : x.st.k === "cero" ? "0" : "—"}</td><td>${x.c.esfuerzo_conocido ? nf(x.c.dias_activos, 1) : `<span class="eco-pend-t">por completar</span>`}</td><td>${val(x)}</td>`}</tr>`).join("")}</tbody></table>
      ${E.detSel ? "" : detDetailHTML()}`;
    if (E.detSel) box.scrollTop = 0;
  }
  function detDetailHTML() {
    const c = E.det.camaras.find((x) => x.equipo_id === E.detSel);
    if (!c) return `<p class="muted eco-pad small">${ic("info")}Pulse una cámara en el mapa o en la tabla para ver el dato completo y sus evidencias.</p>`;
    const st = detState(c);
    const dates = c.instalacion || c.retiro ? `Instalación ${c.instalacion ? fdate(c.instalacion, true) : "por completar"} · retiro ${c.retiro ? fdate(c.retiro, true) : "por completar"}` : `Sin fechas de instalación y retiro · archivos del ${fdate(c.archivos_desde)} al ${fdate(c.archivos_hasta)}`;
    const pend = [c.pendientes_revision ? pl(c.pendientes_revision, "archivo por revisar", "archivos por revisar") : "", c.pendientes_especie ? pl(c.pendientes_especie, "recorte por identificar", "recortes por identificar") : "", !c.esfuerzo_conocido ? "fechas de instalación o retiro" : ""].filter(Boolean);
    let main;
    if (E.mapView === "riqueza") {
      const list = Object.values(c.taxones).filter((t) => ["species", "subspecies"].includes(t.rango)).sort((a, b) => b.encuentros - a.encuentros);
      main = list.length ? `<p class="eco-big">${pl(list.length, "especie", "especies")}</p><ul class="eco-splist">${list.map((t) => `<li><button type="button" class="eco-link" data-ids="${esc(t.ids.join(","))}" data-label="${esc(t.taxon)} · ${esc(c.camara)}"><i>${esc(t.taxon)}</i></button> <small class="muted">${esc(t.nombre_comun || "")} · ${pl(t.encuentros, "encuentro", "encuentros")}</small></li>`).join("")}</ul>`
        : `<p class="eco-big">Sin especies verificadas</p>`;
    } else if (st.t) {
      main = `<p class="eco-big">${pl(st.n, "encuentro", "encuentros")}${c.esfuerzo_conocido ? ` en ${nf(c.dias_activos, 1)} días activos` : ""}</p>
        ${st.k === "det" ? `<p><b>${nf(st.v, 1)}</b> encuentros por 100 días-trampa</p>` : `<p class="eco-pend-t">La tasa se calcula cuando se completen las fechas de instalación y retiro.</p>`}
        ${btn(`Ver ${pl(st.n, "encuentro", "encuentros")}`, `data-ids="${esc(st.t.ids.join(","))}" data-label="${esc(st.t.taxon)} · ${esc(c.camara)}"`, "outline", "eye")}`;
    } else {
      main = st.k === "cero" ? `<p class="eco-big">Sin detecciones</p><p class="muted">en ${nf(c.dias_activos, 1)} días activos con la revisión completa.</p>` : `<p class="eco-big">Sin dato</p><p class="muted">No se puede afirmar que la especie no estuvo: falta información de esta cámara.</p>`;
    }
    return `<div class="eco-camdet"><div class="eco-camdet-h">${ic("cam")}<div><b>${esc(c.camara)}</b><small>${esc([c.localidad, c.estacion !== c.camara ? c.estacion : ""].filter(Boolean).join(" · ") || "Sin sitio")}</small></div></div>
      ${main}<p class="small muted">${ic("cal")}${dates}</p>
      ${pend.length ? `<p class="eco-pending small">${ic("warn")}<span>Pendiente: ${pend.join(" · ")}</span></p>` : ""}
      <div class="eco-row">${c.estacion_id ? btn("Fotos y videos de la cámara", `data-detopen="${esc(c.equipo_id)}"`, "ghost", "folder") : ""}${!c.esfuerzo_conocido ? btn("Completar fechas", 'data-locfill="fechas"', "ghost", "cal") : ""}</div></div>`;
  }

  function baseDef(id) { return (E.mapData.bases || []).find((b) => b.id === id); }
  function drawMap(md) {
    const el = $("ecoMap");
    if (!window.L) { el.innerHTML = `<p class="eco-empty">No se pudo cargar el visor de mapas.</p>`; return; }
    E.map = L.map(el, { zoomControl: false, attributionControl: true });
    L.control.zoom({ position: "bottomright" }).addTo(E.map);
    L.control.scale({ position: "bottomleft", imperial: false }).addTo(E.map);
    E.tiles = null;
    setBase(E.base);
    // selector de mapa base (abierto)
    const sw = L.control({ position: "topleft" });
    sw.onAdd = () => {
      const d = L.DomUtil.create("div", "eco-basesw");
      d.innerHTML = (md.bases || []).map((b) => `<button type="button" data-base="${b.id}" class="${b.id === E.base ? "on" : ""}">${esc(b.nombre)}</button>`).join("") + `<button type="button" data-base="ninguno" class="${E.base === "ninguno" ? "on" : ""}">Sin fondo</button>`;
      L.DomEvent.disableClickPropagation(d);
      d.addEventListener("click", (e) => { const b = e.target.closest("[data-base]"); if (b) { setBase(b.dataset.base); d.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); } });
      return d;
    };
    sw.addTo(E.map);
    const leg = L.control({ position: "bottomleft" });
    leg.onAdd = () => { const d = L.DomUtil.create("div", "eco-legend"); d.id = "ecoLegend"; return d; };
    leg.addTo(E.map);
    const fit = L.control({ position: "topright" });
    fit.onAdd = () => { const d = L.DomUtil.create("button", "eb ghost eco-fit"); d.type = "button"; d.innerHTML = `${ic("target")}Ajustar a cámaras`; L.DomEvent.disableClickPropagation(d); d.onclick = fitCams; return d; };
    fit.addTo(E.map);
    E.markers = L.layerGroup().addTo(E.map);
    drawMarkers();
    fitCams();
    E.map.on("click", (e) => { if (E.placing) setPlacingPoint(e.latlng.lat, e.latlng.lng, E.map.getZoom()); });
    E.map.on("zoomend", blurHint);
    blurHint();
    updateLegend();
  }
  function setBase(id) {
    E.base = id; LS.set("craix.eco.base", id);
    if (E.tiles) { E.map.removeLayer(E.tiles); E.tiles = null; }
    const b = baseDef(id);
    $("ecoMapMsg").hidden = true;
    if (!b) { $("ecoMapMsg").hidden = false; $("ecoMapMsg").innerHTML = `${ic("info")}Sin mapa base: las cámaras se muestran en su posición sobre fondo neutro.`; updateLegend(); return; }
    let ok = 0, bad = 0;
    const o = { attribution: b.atribucion, maxZoom: b.max_zoom || 18, crossOrigin: false };
    if (b.max_native_zoom) o.maxNativeZoom = b.max_native_zoom;      // más allá se amplía la última tesela real
    E.tiles = b.tipo === "wms" ? L.tileLayer.wms(b.url, { ...o, layers: b.capas, format: "image/png", transparent: false })
      : L.tileLayer(b.url, o);
    E.tiles.on("tileload", () => { ok++; if (!$("ecoMapMsg").hidden) { $("ecoMapMsg").hidden = true; blurHint(); } });
    E.tiles.on("tileerror", () => { bad++; if (!ok && bad >= 4) { $("ecoMapMsg").hidden = false; $("ecoMapMsg").innerHTML = `${ic("info")}Sin conexión: el mapa base no cargó. Las cámaras se muestran en su posición sobre fondo neutro.`; blurHint(); } });
    E.tiles.addTo(E.map);
    updateLegend(); blurHint();
  }
  // La imagen satelital abierta (Sentinel‑2) tiene 10 m por píxel: acercándose más se ve borrosa. Se avisa y
  // se ofrece cargar una ortofoto propia (dron, IGAC…).
  function blurHint() {
    const el = $("ecoMapHint"); if (!el || !E.map) return;
    const b = baseDef(E.base);
    const blur = b && b.max_native_zoom && E.map.getZoom() > b.max_native_zoom && $("ecoMapMsg").hidden;   // sin conexión no aplica
    el.hidden = !blur;
    if (blur) el.innerHTML = `${ic("info")}<span>Imagen de ${nf(b.resolucion_m)} m por píxel: de cerca se ve borrosa · <b>Usar ortofoto propia</b></span>`;
  }
  function updateLegend() {
    const el = $("ecoLegend"); if (!el) return;
    const b = baseDef(E.base);
    if (E.mapView !== "camaras" && E.det) { el.innerHTML = `${detLegend()}<span class="lg-img">${b ? `${esc(b.proveedor)} · ${esc(b.fecha_imagen)}` : "Sin mapa base"}</span>`; el.classList.add("det"); return; }
    el.classList.remove("det");
    el.innerHTML = `<span><i class="lg ok"></i>Ubicación confirmada</span><span><i class="lg bad"></i>En conflicto</span>${E.mapData.camaras.some((c) => c.estado === "traslado") ? `<span><i class="lg move"></i>Traslado por confirmar</span>` : ""}${E.mapData.camaras.some((c) => c.periodos.filter((p) => p.lat !== null).length > 1) ? `<span><i class="lg prev"></i>Sitio anterior</span>` : ""}<span class="lg-img">${b ? `${esc(b.proveedor)} · ${esc(b.fecha_imagen)}` : "Sin mapa base"}</span>`;
  }
  const camIcon = (c, sel) => L.divIcon({ className: "", iconSize: null, iconAnchor: [18, 31],
    html: `<div class="eco-mk ${c.estado} ${sel ? "sel" : ""}">${ic("cam")}<i>${c.estado === "ubicada" ? "✓" : "!"}</i>${esc(c.camara)}</div>` });
  function drawMarkers() {
    if (!E.markers) return;
    E.markers.clearLayers();
    if (E.mapView !== "camaras" && E.det) return drawDetMarkers();
    E.mapData.camaras.filter((c) => c.lat !== null).forEach((c) => {
      const m = L.marker([c.lat, c.lon], { icon: camIcon(c, c.equipo_id === E.sel), title: `${c.camara} · ${c.estacion}`, keyboard: true }); // Leaflet: [latitud, longitud]
      m.bindTooltip(`<b>${esc(c.camara)}</b>${c.estacion && c.estacion !== c.camara ? ` · ${esc(c.estacion)}` : ""}<br><small>Clic para ver sus archivos</small>`, { direction: "top", offset: [0, -30] });
      // clic en la cámara: se abren directamente sus archivos del periodo elegido
      m.on("click", () => { if (E.placing) return; selectCam(c.equipo_id, false); openLocation(c.estacion_id, c.despliegue_id, c); });
      if (c.incertidumbre_m) L.circle([c.lat, c.lon], { radius: Number(c.incertidumbre_m), weight: 1, color: "#21874F", fillOpacity: .08, interactive: false }).addTo(E.markers);
      m.addTo(E.markers);
    });
    // la ubicación pertenece a un sitio y un periodo: los sitios anteriores de una cámara trasladada se ven atenuados
    E.mapData.camaras.forEach((c) => c.periodos.filter((p) => p.lat !== null && p.despliegue_id !== c.despliegue_id).forEach((p) => {
      const m = L.marker([p.lat, p.lon], { icon: L.divIcon({ className: "", iconSize: null, iconAnchor: [18, 31], html: `<div class="eco-mk prev">${ic("cam")}${esc(c.camara)}</div>` }), title: `${c.camara} · ${p.estacion}` });
      m.bindTooltip(`<b>${esc(c.camara)}</b> · ${esc(p.estacion)}<br><small>${esc(periodText(p.instalacion, p.retiro).replace("—", "inicio"))} · sitio anterior</small>`, { direction: "top", offset: [0, -30] });
      const st = E.mapData.puntos.find((x) => x.despliegues.includes(p.despliegue_id));
      m.on("click", () => { if (st) openLocation(st.id, p.despliegue_id, { ...c, estacion: p.estacion }); });
      m.addTo(E.markers);
    }));
    // traslado por confirmar: los dos sitios que indica el GPS, con sus fechas
    E.mapData.camaras.filter((c) => c.estado === "traslado").forEach((c) => c.gps.sitios.forEach((g, i) => {
      const m = L.marker([g.lat, g.lon], { icon: L.divIcon({ className: "", iconSize: null, iconAnchor: [18, 31], html: `<div class="eco-mk traslado">${ic("cam")}<i>${i + 1}</i>${esc(c.camara)}</div>` }) });
      m.bindTooltip(`<b>${esc(c.camara)} · sitio ${i + 1}</b><br><small>${esc(periodText(g.desde, g.hasta))} · ${pl(g.archivos, "archivo", "archivos")}<br>Clic para confirmar el traslado</small>`, { direction: "top", offset: [0, -30] });
      m.on("click", () => moveDialog(c.equipo_id));
      m.addTo(E.markers);
    }));
  }
  function fitCams() {
    if (!E.mapData) return;
    const pts = E.mapData.camaras.flatMap((c) => [...(c.lat !== null ? [[c.lat, c.lon]] : []), ...(c.estado === "traslado" ? c.gps.sitios.map((g) => [g.lat, g.lon]) : [])]);
    // margen inferior mayor: la leyenda ocupa la esquina de abajo
    if (pts.length) E.map.fitBounds(pts, { paddingTopLeft: [60, 80], paddingBottomRight: [60, E.mapView === "camaras" ? 70 : 140], maxZoom: 15 }); else E.map.setView([4.6, -74.1], 5);
  }

  function renderCamList() {
    if (E.mapView !== "camaras" && E.det) return renderDetList();
    const box = $("ecoCamList"); if (!box) return;
    const cams = E.mapData.camaras;
    const tabs = { todas: cams, pendientes: cams.filter((c) => c.estado === "pendiente"), conflictos: cams.filter((c) => c.estado === "conflicto"), traslados: cams.filter((c) => c.estado === "traslado") };
    if (!tabs.traslados.length) delete tabs.traslados;
    if (!tabs[E.listTab]) E.listTab = "todas";
    const q = E.listQ.toLowerCase();
    const list = tabs[E.listTab].filter((c) => !q || `${c.camara} ${c.estacion}`.toLowerCase().includes(q));
    const st = (c) => c.estado === "ubicada" ? `<span class="ecs ok">${ic("check")}Ubicada</span>` : c.estado === "conflicto" ? `<span class="ecs bad">${ic("warn")}En conflicto</span>` : c.estado === "traslado" ? `<span class="ecs warn">${ic("pin")}Traslado</span>` : `<span class="ecs warn">${ic("warn")}Pendiente</span>`;
    box.innerHTML = `<header class="eco-ch"><h3>Cámaras y estaciones</h3></header>
      <label class="eco-search">${ic("search")}<input id="ecoCamQ" placeholder="Filtrar lista…" value="${esc(E.listQ)}" aria-label="Filtrar cámaras"></label>
      <div class="eco-seg" role="tablist">${Object.entries(tabs).map(([k, v]) => `<button type="button" role="tab" aria-selected="${k === E.listTab}" data-tab="${k}" class="${k === E.listTab ? "on" : ""}">${{ todas: "Todas", pendientes: "Pendientes", conflictos: "Conflictos", traslados: "Traslados" }[k]} <span>${v.length}</span></button>`).join("")}</div>
      <ul class="eco-cams">${list.map((c) => `<li><button type="button" class="eco-camrow ${c.equipo_id === E.sel ? "on" : ""}" data-selcam="${esc(c.equipo_id)}">${ic("cam")}<span><b>${esc(c.camara)}</b><small>${esc(c.estacion || "Sin estación asignada")}</small></span>${st(c)}</button></li>`).join("") || `<li class="muted eco-pad">Nada en esta lista.</li>`}</ul>
      <div id="ecoCamDetail"></div>`;
    $("ecoCamQ").addEventListener("input", (e) => { E.listQ = e.target.value; const pos = e.target.selectionStart; renderCamList(); const i = $("ecoCamQ"); i.focus(); i.setSelectionRange(pos, pos); });
    renderCamDetail();
  }
  function selectCam(id, fly = true) {
    E.sel = id; E.placing = null;
    if (E.tempMk) { E.tempMk.remove(); E.tempMk = null; }
    renderCamList(); drawMarkers();
    const c = E.mapData.camaras.find((x) => x.equipo_id === id);
    if (fly && c && c.lat !== null && E.map) E.map.setView([c.lat, c.lon], Math.max(E.map.getZoom(), 14));
  }
  // de dónde salió una ubicación, a qué fechas corresponde y qué archivo la respalda
  const SRC = { gps_archivos: "GPS de los archivos", exif: "GPS de los archivos", completar_ubicaciones: "Tabla «Completar ubicaciones»",
    "importación": "Archivo importado", "punto en el mapa": "Punto marcado en el mapa", "ingreso manual": "Escrita a mano", manual: "Escrita a mano" };
  function provHTML(o) {
    if (!o) return `<span class="muted">Sin ubicación todavía.</span>`;
    const ev = o.evidencia;
    let h = `<b>${esc(SRC[o.fuente] || o.fuente || "—")}</b>`;
    if (ev) h += ` · ${pl(ev.archivos, "archivo", "archivos")} entre ${esc(periodText(ev.desde, ev.hasta))}${ev.fechas_estimadas ? " (fechas estimadas)" : ""} · respaldo: <button type="button" class="eco-link" data-media="${esc(ev.media_id)}">${esc(ev.archivo)}</button>`;
    else h += `${o.autor ? ` · ${esc(o.autor)}` : ""}${o.fecha ? ` · ${esc(fdate(o.fecha, true))}` : ""}`;
    if (o.original && !ev && !/^-?\d/.test(String(o.original))) h += ` · original: ${esc(o.original)}`;
    return h;
  }
  function renderCamDetail() {
    const box = $("ecoCamDetail"); if (!box) return;
    const c = E.mapData.camaras.find((x) => x.equipo_id === E.sel);
    if (!c) { box.innerHTML = `<p class="muted eco-pad">Seleccione una cámara para ver su ubicación y sus archivos.</p>`; return; }
    if (E.placing && E.placing.equipo_id === c.equipo_id) { box.innerHTML = placingForm(c); bindPlacing(c); return; }
    const status = c.estado === "ubicada" ? chip("Ubicación confirmada", "ok", "check") : c.estado === "conflicto" ? chip("En conflicto", "bad", "warn") : c.estado === "traslado" ? chip("Traslado por confirmar", "warn", "pin") : chip("Sin ubicar", "warn", "warn");
    const per = c.periodos.length > 1 ? `<div class="eco-sites"><h4>Sitios y periodos</h4>${c.periodos.map((p) => `<p>${ic("pin")}<b>${esc(p.estacion || "Sin sitio")}</b> <span class="muted">${esc(periodText(p.instalacion, p.retiro).replace(/^— – /, "hasta "))}</span></p>`).join("")}</div>` : "";
    const gpsNote = c.gps.difiere_m && c.gps.difiere_m > 100 ? `<p class="eco-note">${ic("info")}El GPS de ${pl(c.gps.sitios[0].archivos, "archivo", "archivos")} indica un punto a ${nf(c.gps.difiere_m)} m de esta ubicación.</p>` : "";
    box.innerHTML = `<div class="eco-camdet">
      <div class="eco-camdet-h">${ic("pin")}<div><b>${esc(c.estacion || c.camara)}</b><small>Equipo ${esc(c.camara)}</small></div>${status}</div>
      ${c.estado === "traslado" ? `<div class="eco-ban warn small">${ic("pin")}<div>El GPS de sus archivos indica <b>dos sitios</b> en fechas distintas. Confirme qué ocurrió para que cada foto quede en su sitio.</div>${btn("Revisar traslado", `data-move2="${esc(c.equipo_id)}"`, "outline")}</div>` : ""}
      ${c.lat !== null ? `<div class="eco-coords"><label>Latitud<span>${fc(c.lat)}<button type="button" class="eb icon" data-copy="${fc(c.lat)}" title="Copiar">${ic("copy")}</button></span></label>
        <label>Longitud<span>${fc(c.lon)}<button type="button" class="eb icon" data-copy="${fc(c.lon)}" title="Copiar">${ic("copy")}</button></span></label>${chip("WGS84 · EPSG:4326", "soft")}</div>
        <p class="small eco-prov">${ic("info")}<span>Origen: ${provHTML(c.origen)}${c.incertidumbre_m ? ` · ±${nf(c.incertidumbre_m)} m` : ""}</span></p>${gpsNote}` : c.estado !== "traslado" ? `<p class="muted">Esta cámara todavía no tiene coordenadas y sus archivos no traen GPS.</p>` : ""}
      ${per}
      ${c.conflictos.length ? `<div class="eco-conflict">${c.conflictos.map((g) => `<p>${ic("warn")}Otra coordenada: <b>${fpair(g.lat, g.lon)}</b>${g.distancia_m ? ` (a ${nf(g.distancia_m)} m)` : ""} · ${esc(SRC[g.fuente] || g.fuente || "")}</p><div class="eco-row">${btn("Usar esta", `data-geo="${esc(g.id)}" data-act="confirmar"`, "outline")}${btn("Descartar", `data-geo="${esc(g.id)}" data-act="descartar"`)}</div>`).join("")}</div>` : ""}
      <div class="eco-row">${c.estado !== "traslado" ? btn(c.lat !== null ? "Editar ubicación" : "Ubicar en el mapa", `data-place="${esc(c.equipo_id)}"`, c.lat !== null ? "ghost" : "outline", c.lat !== null ? "pencil" : "pin") : ""}${btn("Instalaciones", `data-deps="${esc(c.equipo_id)}"`, "ghost", "layers")}</div>
      ${!c.periodo_completo ? `<div class="eco-ban warn small">${ic("cal")}<div>Instalación y retiro: por completar (sin ellas no entra al cálculo de días‑trampa)</div><button type="button" class="eco-link" data-locfill="fechas">Completar</button></div>` : ""}
      <p class="muted small">${ic("info")}${c.lat !== null ? "Haga clic en la cámara en el mapa para ver sus fotos y videos del periodo elegido." : "Ubique la cámara para ver sus fotos y videos desde el mapa."}</p></div>`;
  }
  function placingForm(c) {
    const p = E.placing;
    return `<div class="eco-camdet"><div class="eco-camdet-h">${ic("pin")}<div><b>${c.estacion_id ? "Editar ubicación" : "Ubicar cámara"}</b><small>Equipo ${esc(c.camara)}</small></div></div>
      <p class="eco-ban info small">${ic("target")}<span>Haga clic en el mapa o escriba las coordenadas.</span></p>
      <form id="ecoPlaceForm" class="eco-form1">
        ${c.estacion_id ? "" : `<label>Nombre de la estación<input name="nombre" required value="${esc(p.nombre || c.camara)}"></label>`}
        <div class="eco-2"><label>Latitud<input name="lat" value="${esc(p.lat ?? "")}" placeholder="7,6027 o 7°36'10&quot;N" inputmode="decimal"></label><label>Longitud<input name="lon" value="${esc(p.lon ?? "")}" placeholder="-74,8083 o 74°48'30&quot;O" inputmode="decimal"></label></div>
        <label>Incertidumbre (m)<input name="incertidumbre_m" type="number" step="any" value="${esc(p.unc ?? "")}"></label>
        ${p.unc > 1000 ? `<p class="eco-note">${ic("info")}Acerque el mapa antes de hacer clic para ubicar el punto con más precisión.</p>` : ""}
        <details class="eco-det mini"><summary><span>Otro formato (UTM, MAGNA-SIRGAS…)</span></summary><div class="eco-det-b">
          <div class="eco-2"><label>Este (x)<input name="x"></label><label>Norte (y)<input name="y"></label></div>
          <div class="eco-2"><label>EPSG<input name="epsg" placeholder="9377"></label><label>Zona UTM<input name="zona"></label></div>
          <div class="eco-2"><label>Hemisferio<select name="hemisferio"><option value="">—</option><option>N</option><option>S</option></select></label><label>Datum<select name="datum"><option value="">—</option><option>WGS84</option></select></label></div></div></details>
        <p class="eco-err" id="ecoPlaceErr" hidden></p>
        <div class="eco-row end">${btn("Cancelar", 'data-cancelplace="1"')}<button type="submit" class="eb primary">Guardar ubicación</button></div></form></div>`;
  }
  function bindPlacing(c) {
    $("ecoPlaceForm").onsubmit = async (ev) => {
      ev.preventDefault();
      const f = ev.target.elements, vals = { fuente: E.placing.fromMap && !f.x.value ? "punto en el mapa" : "ingreso manual" };
      ["lat", "lon", "x", "y", "epsg", "zona", "hemisferio", "datum"].forEach((k) => { if (f[k].value) vals[k] = f[k].value; });
      if (f.incertidumbre_m.value) vals.incertidumbre_m = Number(f.incertidumbre_m.value);
      try {
        const r = c.estacion_id ? await post("/api/eco/georef", { estacion_id: c.estacion_id, valores: { ...vals, reemplazar: true }, seen: pointSeen(c) })
          : await post("/api/eco/place", { id: c.equipo_id, nombre: f.nombre.value, valores: vals });
        if (r.avisos && r.avisos.length) toast(r.avisos.join(" "), true); else toast("Ubicación guardada.");
        E.placing = null; if (E.tempMk) { E.tempMk.remove(); E.tempMk = null; }
        E.a = null; await load();
      } catch (e) { $("ecoPlaceErr").textContent = e.message; $("ecoPlaceErr").hidden = false; }
    };
  }
  function setPlacingPoint(lat, lon, zoom) {
    const p = E.placing; if (!p) return;
    p.lat = fc(lat); p.lon = fc(lon); p.fromMap = true;
    p.unc = Math.round(156543.03 * Math.cos(lat * Math.PI / 180) / 2 ** zoom * 10);   // ~10 píxeles a este zoom
    if (E.tempMk) E.tempMk.setLatLng([lat, lon]); else E.tempMk = L.circleMarker([lat, lon], { radius: 9, color: "#103F49", weight: 3, fillColor: "#fff", fillOpacity: 1 }).addTo(E.map);
    const f = $("ecoPlaceForm");
    if (f) { const nm = f.elements.nombre ? f.elements.nombre.value : null; renderCamDetail(); if (nm !== null) $("ecoPlaceForm").elements.nombre.value = nm; }
  }

  // ------------------------------------------------------------------ 3. especies
  const evalOf = (sp, src) => sp.evaluaciones.find((x) => (x.fuente || "").startsWith(src));
  function evalChip(e) {
    if (!e || ["sin consultar", "fuente no configurada"].includes(e.estado)) return chip("Sin consultar", "soft");
    if (e.estado === "no aplica") return chip("No aplica", "soft");
    if (e.estado === "error") return chip("Consulta fallida", "warn");
    if ((e.estado || "").startsWith("no encontrada")) return chip("No figura en la lista", "soft");
    if (e.estado === "sin evaluación global") return chip("Sin evaluación", "soft");
    const v = e.categoria || e.apendice || e.estado;
    return chip(esc(v), e.amenazada ? "threat" : "neutral", e.amenazada ? "warn" : "");
  }
  const resChip = (r) => r === "resuelto" || r === "decidido" ? `<span class="ecs ok">${ic("check")}Resuelto</span>` : r === "ambiguo" ? `<span class="ecs warn">${ic("warn")}Por decidir</span>` : r === "error" ? `<span class="ecs warn">Consulta fallida</span>` : `<span class="ecs muted">Sin consultar</span>`;
  function especies() {
    const a = E.a, c = a.conservacion, f = a.fuentes;
    const ev = Object.fromEntries(groupEvents().map((g) => [g.key, g]));
    const sp = c.especies.filter((s) => ["species", "subspecies"].includes(s.rango));
    const higher = c.especies.filter((s) => !["species", "subspecies"].includes(s.rango));
    const consulted = c.especies.some((s) => s.evaluaciones.some((e) => e.estado === "vigente"));
    const noSource = !["instalada", "configurada"].includes(f.mads.estado) && !["instalada", "configurada"].includes(f.uicn.estado);
    $("ecoTitleChips").innerHTML = chip(`${sp.length} especies confirmadas`, "ok", "paw") + chip(consulted ? "Conservación consultada" : "Conservación sin consultar", "soft");
    $("ecoActions").innerHTML = btn("Fuentes", 'data-sources="1"', "ghost", "gear") + btn("Actualizar", 'data-refresh="1"', "ghost", "refresh");
    if (!E.spSel || !sp.some((s) => s.taxon_clave === E.spSel)) E.spSel = sp.length ? sp[0].taxon_clave : null;
    const comun = (k) => (a.episodios.lista.find((e) => e.taxon_clave === k) || {}).nombre_comun || "";
    const isOn = (k) => ["disponible", "instalada", "configurada"].includes(f[k].estado);
    // GBIF y la lista oficial de Colombia son abiertas; UICN y CITES (Species+) piden credencial y no permiten uso
    // comercial sin licencia: son opcionales y, sin configurar, no se muestran como «pendientes».
    const src = (k, label, icon, optional) => { const ok = isOn(k); return `<li>${ic(icon)}<span>${label}</span>${chip(ok ? "Disponible" : optional ? "No se usa" : "Pendiente", ok ? "ok" : optional ? "soft" : "warn")}</li>`; };
    const useIucn = isOn("uicn");
    const sel = sp.find((s) => s.taxon_clave === E.spSel);
    const outTaxa = new Set((a.fuera_de_fechas || []).flatMap((r) => r.taxones));
    body().innerHTML = `
      ${outsideBanner()}
      ${noSource || !consulted ? banner("warn", "warn", noSource ? "Configura una fuente para consultar el estado de conservación." : "Las fuentes están listas: actualice la consulta para ver el estado de conservación.", btn(noSource ? "Configurar fuentes" : "Consultar ahora", noSource ? 'data-sources="1"' : 'data-refresh="1"', "dark")) : ""}
      <div class="eco-grid-2-1">
        ${card("Especies registradas", sp.length ? `<table class="eco-t eco-sp"><thead><tr><th scope="col">Especie</th><th scope="col">Encuentros</th><th scope="col">Nombre taxonómico</th>${useIucn ? `<th scope="col">UICN global</th>` : ""}<th scope="col">Colombia</th><th></th></tr></thead><tbody>
          ${sp.map((s) => `<tr class="${s.taxon_clave === E.spSel ? "on" : ""}" data-sp="${esc(s.taxon_clave)}" tabindex="0"><td><span class="eco-spn">${ic("paw")}<span><b>${esc(comun(s.taxon_clave) || s.taxon)}</b><i>${esc(s.taxon)}</i></span></span></td>
            <td>${nf((ev[s.taxon_clave] || {}).n || 0)}${!(ev[s.taxon_clave] || {}).n && outTaxa.has(s.taxon) ? `<small class="eco-warn-t eco-sp-out">fuera de fechas</small>` : ""}</td><td>${resChip(s.resolucion)}</td>${useIucn ? `<td>${evalChip(evalOf(s, "UICN"))}</td>` : ""}<td>${evalChip(evalOf(s, "Lista nacional"))}</td><td>${ic("chev")}</td></tr>`).join("")}</tbody></table>`
          : `<p class="eco-empty">Aún no hay especies confirmadas con estos filtros.</p>`)}
        <div class="eco-col">
          ${card("Estado de las fuentes", `<ul class="eco-srcl">${src("gbif", "Nombres (GBIF)", "file")}${src("mads", "Lista oficial de Colombia (MADS)", "pin")}</ul>
            <p class="eco-note">Fuentes públicas: solo se envía el nombre científico. ${isOn("mads") ? "" : btn("Instalar la lista", 'data-sources="1"', "link")}</p>`)}
          ${sel ? card(esc(sel.taxon), `<div class="eco-row between"><span>${ic("paw")}${nf((ev[sel.taxon_clave] || {}).n || 0)} encuentro${((ev[sel.taxon_clave] || {}).n || 0) === 1 ? "" : "s"}</span>${btn("Ver archivos", `data-ids="${esc(((ev[sel.taxon_clave] || {}).ids || []).join(","))}" data-label="${esc(sel.taxon)}"`, "outline", "folder")}</div>
            ${details("Taxonomía y procedencia", provenanceHTML(sel))}`) : ""}
        </div>
      </div>
      ${details("Identificaciones por rango y registros sin resolver", higherHTML(higher, ev), `<button type="button" class="eco-link" data-method="conservacion">Qué significan las categorías</button>`)}`;
  }
  function provenanceHTML(s) {
    const rows = [["Identificación visual", "Revisada por una persona en «Identificar especies»"], ["Nombre en crAIX", s.taxon],
      ["Resolución del nombre", s.resolucion === "sin consultar" ? "Sin consultar" : `${s.resolucion}${s.nombre_aceptado ? ` · ${s.nombre_aceptado}` : ""}`],
      ["Caché de nombres", s.estado_cache]];
    const evs = s.evaluaciones.filter((e) => e.fuente !== "todas");
    return `<dl class="eco-dl">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
      ${evs.length ? `<ul class="eco-provl">${evs.map((e) => { const ver = e.version || e.fecha_publicacion || ""; const vshort = /^[0-9a-f-]{20,}\/?/i.test(ver) ? ver.replace(/^.*\//, "") : ver;
          return `<li><div class="eco-provh"><span><b>${esc(e.fuente)}</b>${e.alcance ? `<small>${esc(e.alcance)}</small>` : ""}</span>${evalChip(e)}</div>
            <small class="muted">${ver ? `Versión <span title="${esc(ver)}">${esc(vshort)}</span> · ` : ""}consultado ${esc(fdate(e.consultado, true))}</small></li>`; }).join("")}</ul>`
      : `<p class="muted">Aún no se consultaron evaluaciones de conservación.</p>`}
      <p class="eco-note">${ic("info")}Una caché de nombres vigente no demuestra que las evaluaciones de conservación estén vigentes.</p>`;
  }
  function higherHTML(higher, ev) {
    const inv = E.a.inventario;
    return `<p class="muted">Taxones únicos por rango: ${Object.entries(inv.taxones_por_rango).map(([r, n]) => `${n} a ${RANK[r] || r}`).join(" · ") || "—"} · observaciones (archivo × taxón): ${nf(inv.observaciones)}.</p>
      ${higher.length ? table(["Registro", "Rango alcanzado", "Encuentros"], higher.map((s) => [esc(s.taxon), esc(RANK[s.rango] || s.rango), drillBtn((ev[s.taxon_clave] || {}).ids, s.taxon)])) : `<p class="muted">Todos los registros verificados llegaron a especie.</p>`}
      <p class="eco-note">${ic("info")}Los registros a familia, género u orden no suman especies a la riqueza y no reciben una categoría de amenaza de especie.</p>`;
  }

  // ------------------------------------------------------------------ 4. encuentros y esfuerzo
  function encuentros() {
    const a = E.a, ep = a.episodios, es = a.esfuerzo, rt = a.tasas;
    if (provisional()) $("ecoTitleChips").innerHTML = chip("Resultados provisionales", "soft");
    const g = groupEvents();
    const sens = (ep.politica.sensibilidad || [15, 30, 60]).map((t) => [t, ep.sensibilidad.reduce((s, r) => s + (r[String(t)] || 0), 0)]);
    const same = sens.every(([, n]) => n === sens[0][1]);
    const miss = (k) => es.pendientes.filter((p) => p.faltan.includes(k)).length;
    const rates = rt.calculable && E.encMode === "tasas";
    const excl = ep.excluidas.sin_hora + ep.excluidas.sin_despliegue + ep.excluidas.en_falla;
    body().innerHTML = `
      ${outsideBanner()}
      ${banner("info plain", "layers", `<b>Agrupación:</b> ${esc(criterion())}`, `${btn("Cambiar criterio", 'data-policy="1"', "outline")}<button type="button" class="eco-link" data-method="episodios">${ic("info")}Cómo se calcula</button>`)}
      <div class="eco-grid-2-1">
        ${card("Encuentros por taxón", `<p class="muted">${pl(ep.lista.length, "encuentro", "encuentros")} · ${pl(g.length, "taxón", "taxones")}</p>
          ${rates ? `<div class="eco-row"><label class="eco-inl">Unidad <select id="ecoUnit"><option value="camara" ${E.rateUnit === "camara" ? "selected" : ""}>días-cámara</option><option value="estacion" ${E.rateUnit === "estacion" ? "selected" : ""}>días-estación</option></select></label><span class="muted">${nf(rt.dias, 1)} días de esfuerzo${rt.parcial ? " (parcial)" : ""}</span></div>` +
            bars(rt.filas.map((r) => ({ label: `<i>${esc(r.taxon)}</i>`, plain: r.taxon, value: r.tasa, ids: r.ids })), { d: 2 }) +
            `<p class="eco-note">${ic("info")}Encuentros por 100 ${E.rateUnit === "camara" ? "días-cámara" : "días-estación"}. Índice relativo: no es abundancia ni densidad.</p>`
          : bars(g.map((x) => ({ label: ["species", "subspecies"].includes(x.rango) ? `<i>${esc(x.taxon)}</i>` : `${esc(x.taxon)} <small class="muted">(${esc(RANK[x.rango] || x.rango)})</small>`, plain: x.taxon, value: x.n, ids: x.ids })))}
          <div class="eco-row between"><p class="eco-note">${ic("info")}${rt.calculable ? "Conteos y tasas usan el mismo alcance de filtros." : "Conteos provisionales; las tasas requieren esfuerzo."}</p>
          ${ep.lista.length ? `<button type="button" class="eco-link" data-ids="${esc(ep.lista.map((e) => e.id).join(","))}" data-label="Encuentros">Explorar encuentros ${ic("arrow")}</button>` : ""}</div>`,
          `<div class="eco-seg sm" role="tablist"><button type="button" role="tab" data-enc="conteos" class="${!rates ? "on" : ""}" aria-selected="${!rates}">Conteos</button><button type="button" role="tab" data-enc="tasas" class="${rates ? "on" : ""}" ${rt.calculable ? "" : 'disabled title="Requiere esfuerzo calculable"'} aria-selected="${rates}">Tasas</button></div>`)}
        ${es.pendientes.length ? card(`Complete el esfuerzo ${chip("Pendiente", "warn")}`, `<div class="eco-task-h">${ic("cal", "lg")}<div><b>${es.pendientes.length} despliegue${es.pendientes.length === 1 ? "" : "s"} pendiente${es.pendientes.length === 1 ? "" : "s"}</b><span>Añade estación, instalación y retiro para calcular tasas comparables.</span></div></div>
            <ul class="eco-check">${[["estación", "Asignar estación"], ["instalación", "Registrar instalación"], ["retiro", "Registrar retiro"]].map(([k, l]) => `<li class="${miss(k) ? "" : "done"}">${miss(k) ? "<i></i>" : ic("check")}${l}${miss(k) ? ` <small>(${miss(k)})</small>` : ""}</li>`).join("")}</ul>
            ${btn("Completar despliegues", 'data-task="despliegues"', "pend-solid block")}
            <div class="eco-ban warn small">${ic("info")}<div><b>Días-cámara: no calculable</b><br>Faltan datos en ${es.pendientes.length} despliegue${es.pendientes.length === 1 ? "" : "s"}.${Object.keys(es.horas_despliegue).length ? ` ${Object.keys(es.horas_despliegue).length} ya completo${Object.keys(es.horas_despliegue).length === 1 ? "" : "s"}.` : ""}</div></div>`)
          : card("Esfuerzo", `<div class="eco-kpis two"><div class="eco-kpi"><b>${nf(es.dias_camara, 1)}</b><span>días-cámara</span></div><div class="eco-kpi"><b>${nf(es.dias_estacion, 1)}</b><span>días-estación</span></div></div>
            <p class="eco-note">${ic("info")}Horas activas válidas (sin fallas) / 24. Las cámaras pareadas no duplican días-estación.</p>`)}
      </div>
      ${details(`Comparar criterios de agrupación · ${sens.map(([t]) => t).join(" / ")} min`, table(["Taxón", ...sens.map(([t]) => `${t} min`)], ep.sensibilidad.map((r) => [`<i>${esc(r.taxon)}</i>`, ...sens.map(([t]) => nf(r[String(t)] || 0))])),
        same ? `En los datos actuales, los ${sens.length} umbrales producen ${nf(sens[0][1])} encuentros.` : sens.map(([t, n]) => `${t} min: ${n}`).join(" · "))}
      ${details("Detalle de esfuerzo y exclusiones", effortDetailHTML(), `${nf(excl)} registro${excl === 1 ? "" : "s"} excluido${excl === 1 ? "" : "s"} por hora, despliegue o falla`)}
      ${details("Historia de detección y uso observado", historyHTML(), a.historia.ocasiones.length ? `${new Set(a.historia.celdas.map((c) => c.estacion_id)).size} estaciones × ${a.historia.ocasiones.length} ocasiones` : "Requiere despliegues completos")}
      ${details("Tamaño de grupo observado", table(["Taxón", "Encuentros", "Con conteo", "Máximo", "Distribución (tamaño: encuentros)"], a.grupos.map((g2) => [`<i>${esc(g2.taxon)}</i>`, drillBtn(g2.ids, g2.taxon), nf(g2.eventos_con_conteo), g2.maximo ?? "—", Object.entries(g2.distribucion).map(([k, v]) => `${k}: ${v}`).join(" · ") || "—"])) +
        `<p class="eco-note">${ic("info")}Máximo de animales vistos a la vez, por especie, en cada encuentro. No es tamaño poblacional.</p>`)}`;
    const u = $("ecoUnit"); if (u) u.onchange = () => { E.rateUnit = u.value; E.a = null; load(); };
  }
  function effortDetailHTML() {
    const a = E.a, es = a.esfuerzo, ep = a.episodios, rt = a.tasas;
    return `${table(["Despliegue", "Horas activas válidas", "Días"], Object.entries(es.horas_despliegue).map(([k, v]) => [esc(k), nf(v, 1), nf(v / 24, 2)]))}
      ${es.pendientes.length ? `<h4>Despliegues sin datos suficientes</h4>${table(["Despliegue", "Falta", ""], es.pendientes.map((p) => [`<code>${esc(p.despliegue_id)}</code>`, esc(p.faltan.join(", ")), btn("Completar", `data-edit="despliegues" data-id="${esc(p.despliegue_id)}"`, "link")]))}` : ""}
      <dl class="eco-dl"><dt>Sin hora</dt><dd>${nf(ep.excluidas.sin_hora)}</dd><dt>Fuera de un despliegue</dt><dd>${nf(ep.excluidas.sin_despliegue)}</dd><dt>Con la cámara sin funcionar</dt><dd>${nf(ep.excluidas.en_falla)}</dd>${rt.calculable ? `<dt>Fuera de periodos con esfuerzo</dt><dd>${nf(rt.eventos_fuera_de_esfuerzo)}</dd>` : ""}</dl>`;
  }
  function historyHTML() {
    const h = E.a.historia;
    if (!h.ocasiones.length) return `<p class="muted">Sin ocasiones: completa instalación, retiro y estación de los despliegues.</p>`;
    const names = Object.fromEntries(E.a.opciones.taxones), taxa = [...new Set(h.celdas.map((c) => c.taxon_clave))], sts = [...new Set(h.celdas.map((c) => c.estacion_id))];
    const stName = (id) => (E.a.opciones.estaciones.find((s) => s.id === id) || {}).nombre || id;
    const at = new Map(h.celdas.map((c) => [`${c.taxon_clave}|${c.estacion_id}|${c.ocasion}`, c])), cr = h.criterio;
    return `${banner("info plain", "cal", `<b>«No apareció» exige</b> al menos ${nf(cr.horas_minimas, 1)} h de cámara por día y todo revisado. Cada columna: ${pl(cr.dias, "día", "días")}.`, btn("Cambiar criterio", 'data-policy="ocasion"', "outline"))}
      <div class="eco-hscroll"><table class="eco-t eco-hist"><thead><tr><th scope="col">Especie</th><th scope="col">Estación</th>${h.ocasiones.map((o) => `<th scope="col" title="${esc(fdate(o.inicio))}">${o.n}</th>`).join("")}</tr></thead><tbody>
      ${taxa.flatMap((t) => sts.map((s) => `<tr><td><i>${esc(names[t] || t)}</i></td><td>${esc(stName(s))}</td>${h.ocasiones.map((o) => { const c = at.get(`${t}|${s}|${o.n}`); return c ? `<td class="h-${c.valor === null ? "na" : c.valor}" title="${c.valor === null ? "NA: " + esc(c.motivo_na) : c.valor} · ${nf(c.horas_esfuerzo, 1)} h">${c.valor === null ? "NA" : c.valor}</td>` : "<td></td>"; }).join("")}</tr>`)).join("")}</tbody></table></div>
      <p class="eco-note">${ic("info")}1 = detectado · 0 = la cámara funcionó, todo está revisado y no apareció (no prueba ausencia) · NA = no se sabe; pase el cursor para ver por qué.</p>
      ${h.pendientes_sin_ubicar ? `<p class="eco-note">${ic("warn")}${pl(h.pendientes_sin_ubicar, "archivo sin revisar no tiene", "archivos sin revisar no tienen")} fecha o sitio: no se sabe a qué día corresponden y podrían cambiar algún 0.</p>` : ""}
      ${table(["Especie", "Estaciones con detección", "Muestreadas", "Uso observado"], E.a.uso_observado.map((u) => [`<i>${esc(u.taxon)}</i>`, nf(u.estaciones_con_deteccion), nf(u.estaciones_muestreadas), u.uso_observado === null ? "No calculable" : nf(u.uso_observado, 2)]))}
      <p class="eco-note">${ic("info")}Uso observado (ocupación ingenua): no corrige por detectabilidad.</p>`;
  }

  // ------------------------------------------------------------------ 5. actividad
  function actividad() {
    const a = E.a, act = a.actividad, sub = E.sub.actividad;
    $("ecoActions").innerHTML = btn("Preparar reporte", 'data-go="reportes"', "outline", "file");
    const tabs = [["horario", "Horario", "chart"], ["calendario", "Calendario", "cal"], ["comunidad", "Comunidad", "people"]];
    const notes = [];
    if (act.sin_zona_horaria) notes.push("<b>Zona horaria pendiente:</b> las horas son provisionales.");
    if (act.n < act.minimo_orientativo) notes.push(`Muestra pequeña: ${act.seleccion === "eventos independientes" ? pl(act.n, "encuentro", "encuentros") : pl(act.n, "registro", "registros")}.`);
    const note = notes.length ? banner(act.sin_zona_horaria ? "warn" : "info", act.sin_zona_horaria ? "warn" : "info", notes.join(" "), act.sin_zona_horaria ? btn("Configurar", 'data-edit="proyecto"', "outline") : "") : "";
    const head = `<div class="eco-tabs" role="tablist">${tabs.map(([k, l, i]) => `<button type="button" role="tab" aria-selected="${k === sub}" data-sub="${k}" class="${k === sub ? "on" : ""}">${ic(i)}${l}</button>`).join("")}</div>`;
    let inner = "";
    if (sub === "horario") {
      const mx = Math.max(1, ...act.horas), W = 640, H = 230, L0 = 44, B = 40, bw = (W - L0 - 12) / 24;
      const y = (v) => H - B - v / mx * (H - B - 14);
      const ticks = [...new Set([0, Math.round(mx / 2), mx])];
      const svg = `<svg viewBox="0 0 ${W} ${H}" class="eco-hchart" role="img" aria-label="Encuentros por hora, n = ${act.n}">
        ${ticks.map((t) => `<line x1="${L0}" x2="${W - 8}" y1="${y(t)}" y2="${y(t)}" class="grid"/><text x="${L0 - 8}" y="${y(t) + 4}" text-anchor="end">${t}</text>`).join("")}
        ${act.horas.map((v, h) => v ? `<rect x="${L0 + h * bw + 2}" y="${y(v)}" width="${bw - 4}" height="${H - B - y(v)}" rx="3" class="hb" data-ids="${esc((act.ids_por_hora[h] || []).join(","))}" data-label="${h}:00–${h}:59" tabindex="0"><title>${h}:00–${h}:59 · ${v}</title></rect>` : "").join("")}
        ${act.horas.map((_, h) => `<text x="${L0 + h * bw + bw / 2}" y="${H - B + 16}" text-anchor="middle">${h}</text>`).join("")}
        <text x="${(W + L0) / 2}" y="${H - 6}" text-anchor="middle" class="ax">Hora</text>
        <text x="12" y="${(H - B) / 2}" text-anchor="middle" transform="rotate(-90 12 ${(H - B) / 2})" class="ax">Encuentros</text></svg>`;
      const phase = act.fase_pendiente === act.n || !act.n
        ? `<div class="eco-phase"><b>Fase solar: pendiente</b><span>Completa ${act.sin_coordenadas ? "la ubicación de las cámaras" : ""}${act.sin_coordenadas && act.sin_zona_horaria ? " y " : ""}${act.sin_zona_horaria ? "la zona horaria" : ""}.</span>${btn("Completar datos", act.sin_zona_horaria ? 'data-edit="proyecto"' : 'data-go="mapa"', "outline")}</div>`
        : `<div class="eco-phase"><b>Fase solar</b><span>${Object.entries(act.fases).map(([k, v]) => `${k}: <b>${v}</b>${act.porcentajes ? ` (${act.porcentajes[k]} %)` : ""}`).join(" · ")}${act.fase_pendiente ? ` · pendiente: ${act.fase_pendiente}` : ""}</span><span class="muted">${act.metodo_fase.includes("franjas") ? "Aproximación por franjas horarias (no astronómica)" : "Altura del sol en cada estación (NOAA)"}</span></div>`;
      inner = `${note}<div class="eco-grid-2-1">${card(`Encuentros por hora`, `<p class="muted">Hora ${esc(act.hora_tipo)} · n = ${nf(act.n)}</p>${act.n ? svg : `<p class="eco-empty">Sin encuentros con estos filtros.</p>`}`)}
        ${card("Registros que forman la gráfica", `<p class="muted">Horas ${act.sin_zona_horaria ? "registradas por la cámara" : "locales"}</p><ul class="eco-reclist">${act.registros.map((r) => `<li><button type="button" data-ids="${esc(r.id)}" data-label="${esc(r.taxon)}">${ic("cal")}<span>${esc(fdate(r.inicio))}</span><b>${esc(r.inicio.slice(11, 13))}h</b><i>${esc(r.taxon)}</i></button></li>`).join("") || "<li class='muted'>—</li>"}</ul>`)}</div>
        ${card("", phase, "", "slim")}
        ${details("Método y selección de registros", `<p>Se cuenta ${act.seleccion === "eventos independientes" ? "la hora de inicio de cada encuentro independiente" : "la hora de cada archivo con la especie"}. La fase del día usa la altura del sol en la estación (diurno &gt; −0,833°, crepuscular hasta −6°, crepúsculo civil, nocturno por debajo; límites configurables) y solo se calcula con coordenadas y zona horaria.</p>
          <p>Con menos de ${act.minimo_orientativo} registros se muestran conteos sin porcentajes ni curvas: es un criterio orientativo de crAIX, no una regla universal. ${btn("Ver método completo", 'data-method="actividad"', "link")}</p>`)}`;
    } else if (sub === "calendario") {
      const days = Object.keys(act.calendario);
      const mxc = Math.max(1, ...act.calor.map((x) => x.n));
      inner = `${note}${card("Encuentros por fecha y hora", days.length ? `<div class="eco-hscroll"><table class="eco-heat"><thead><tr><th></th>${[...Array(24).keys()].map((h) => `<th scope="col">${h}</th>`).join("")}<th scope="col">Total</th></tr></thead><tbody>
          ${days.map((d) => `<tr><th scope="row">${esc(fdate(d))}</th>${[...Array(24).keys()].map((h) => { const n = (act.calor.find((x) => x.fecha === d && x.hora === h) || {}).n || 0; return `<td class="${n ? "on" : ""}" style="${n ? `--a:${0.3 + 0.7 * n / mxc}` : ""}">${n || ""}</td>`; }).join("")}<td><b>${act.calendario[d]}</b></td></tr>`).join("")}</tbody></table></div>
          <p class="eco-note">${ic("info")}Cada celda es el número de encuentros que empezaron a esa hora ese día.</p>` : `<p class="eco-empty">Sin encuentros con estos filtros.</p>`)}`;
    } else {
      const c = a.comunidad;
      inner = c.calculable ? `${card("Comunidad (incidencia)", `<div class="eco-kpis three"><div class="eco-kpi"><b>${c.riqueza_observada}</b><span>Riqueza observada</span><small>en ${c.T} unidades de muestreo</small></div>
          <div class="eco-kpi"><b>${c.cobertura === null ? "—" : nf(100 * c.cobertura, 1) + " %"}</b><span>Cobertura de muestreo</span><small>Q₁ = ${c.Q1} · Q₂ = ${c.Q2}</small></div>
          <div class="eco-kpi"><b>${c.hill.q0} · ${nf(c.hill.q1, 2)} · ${nf(c.hill.q2, 2)}</b><span>Números de Hill (q = 0, 1, 2)</span><small>especies efectivas por incidencia</small></div></div>
          <div class="eco-grid-1-1">${curve(c.rarefaccion, "t", "S", "Rarefacción por unidades")}${curve(c.acumulacion, "ocasion", "S", "Acumulación por ocasión")}</div>
          ${c.Q2 === 0 && c.Q1 === c.riqueza_observada ? `<p class="eco-note">${ic("info")}Todas las especies aparecen en una sola unidad: la cobertura estimada es 0 y faltan unidades para que se estabilice.</p>` : ""}
          ${c.fuera_de_unidades.length ? `<p class="eco-note">${ic("info")}No suman aquí, porque solo salieron en días incompletos: <i>${esc(c.fuera_de_unidades.join(", "))}</i>.</p>` : ""}
          <p class="eco-note">${ic("info")}${esc(c.aviso)}</p>`)}${details("Método", `<p>${esc((a.formulas.find((f) => f.id === "comunidad") || {}).formula || "")}</p>`)}`
        : card("Comunidad", `<div class="eco-state">${ic("people", "xl")}<div><b>No calculable con los datos actuales</b>
            <p>Hay ${nf((c.especies_en_registros || []).length)} especies confirmadas en los registros, pero la riqueza por unidades de muestreo, la cobertura y los números de Hill necesitan unidades comparables y completas.</p>
            <ul class="eco-ul"><li>Al menos 2 unidades de muestreo (estación × ocasión)</li><li>Despliegues con estación, instalación y retiro</li><li>Cámara funcionando las horas mínimas, y archivos y especies de esas unidades revisados</li></ul>
            ${btn("Completar despliegues", 'data-task="despliegues"', "outline")}</div></div>`);
    }
    body().innerHTML = head + inner;
  }
  function curve(pts, xk, yk, lab) {
    if (!pts || !pts.length) return "";
    const W = 420, H = 190, mxx = Math.max(...pts.map((p) => p[xk])), mxy = Math.max(1, ...pts.map((p) => p[yk]));
    const X = (v) => 40 + (v - 1) / Math.max(1, mxx - 1) * (W - 56), Y = (v) => H - 30 - v / mxy * (H - 46);
    return `<figure class="eco-curve"><figcaption>${esc(lab)}</figcaption><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(lab)}"><line x1="40" y1="${H - 30}" x2="${W - 10}" y2="${H - 30}"/><line x1="40" y1="12" x2="40" y2="${H - 30}"/>
      <polyline points="${pts.map((p) => `${X(p[xk])},${Y(p[yk])}`).join(" ")}"/>${pts.map((p) => `<circle cx="${X(p[xk])}" cy="${Y(p[yk])}" r="3"><title>${p[xk]}: ${p[yk]}</title></circle>`).join("")}
      <text x="36" y="16" text-anchor="end">${nf(mxy, 1)}</text><text x="36" y="${H - 26}" text-anchor="end">0</text><text x="${W - 10}" y="${H - 10}" text-anchor="end">${nf(mxx)}</text></svg></figure>`;
  }

  // ------------------------------------------------------------------ 6. pendientes
  function pendientes() {
    const a = E.a, q = a.calidad, inv = a.inventario, t = tasks();
    const ver = inv.archivos_verificados, tot = inv.archivos;
    const all = [["Archivos pendientes de revisión", q.pendientes_revision], ["Archivos sin procesar", q.sin_procesar], ["Recortes sin verificar", q.recortes_pendientes],
      ["Verificados sin identificación", q.sin_identificacion], ["Identificados a rango superior", q.rango_superior], ["Fechas estimadas", q.fechas_estimadas],
      ["Sin zona horaria", q.sin_zona_horaria], ["Fuera de un despliegue", q.fuera_de_despliegue], ["Estaciones sin coordenadas", q.estaciones_sin_georreferencia],
      ["Nombres ambiguos", q.taxones_ambiguos], ["Archivos ilegibles", q.ilegibles], ["Errores de procesamiento", q.errores], ["Archivos con personas", q.personas],
      ["Duplicados", q.duplicados], ["Conteo por especie pendiente (multiespecie)", q.multiespecie_sin_conteo_por_taxon]];
    const active = all.filter(([, v]) => v.length), zero = all.filter(([, v]) => !v.length);
    body().innerHTML = `
      <div class="eco-grid-1-1">
        ${card("Archivos originales", `<p class="eco-frac"><b>${nf(ver)} de ${nf(tot)}</b> verificados</p><span class="eco-prog lg" role="progressbar" aria-valuemin="0" aria-valuemax="${tot}" aria-valuenow="${ver}"><i style="width:${tot ? 100 * ver / tot : 0}%"></i></span>
          <p class="muted">${inv.sin_procesar ? `${nf(inv.sin_procesar)} sin procesar · ` : ""}${nf(q.pendientes_revision.length)} por revisar</p>`)}
        ${card("Recortes de animales", `<div class="eco-frac-row">${inv.recortes && inv.recortes === inv.recortes_verificados ? ic("check", "lg ok") : ic("paw", "lg")}<div><p class="eco-frac"><b>${nf(inv.recortes_verificados)} de ${nf(inv.recortes)}</b> verificados</p>
          <p class="muted">${nf(q.aceptados)} aceptados sin cambios · ${nf(q.corregidos)} corregidos <button type="button" class="eco-tip" data-method="calidad" aria-label="Qué significa">${ic("info")}</button></p></div></div>`)}
      </div>
      ${card(`Pendientes que requieren acción ${t.length ? chip(`${t.length}`, "soft") : ""}`, t.length ? `<ul class="eco-tasks">${t.map(taskRow).join("")}</ul>` : `<p class="eco-ok">${ic("check")}No hay pendientes para estos filtros.</p>`)}
      ${details("Ver todas las comprobaciones", `${table(["Comprobación", "Registros"], [...active, ...zero].map(([k, v]) => [esc(k), drillBtn(v, k)]))}
        <p class="eco-note">${ic("info")}Un mismo archivo puede aparecer en varias comprobaciones: no se suman entre sí.</p>`,
        `${active.length} activas · ${zero.length} en cero`)}
      ${details("Cómo evaluar el modelo", `<p>${esc(q.aviso_ia)}</p><p class="muted">Los recortes corregidos ya están verificados: el porcentaje de aceptación describe cuánto hubo que corregir, no la exactitud del modelo.</p>`)}
      ${details("Historial de correcciones", `<div class="eco-row">${btn("Revisión de archivos", 'data-log="revision"', "outline", "eye")}${btn("Revisión de especies", 'data-log="revision_especies"', "outline", "paw")}</div><p class="eco-note">${ic("info")}Cada decisión queda con revisor, fecha y valor anterior.</p>`)}`;
  }

  // ------------------------------------------------------------------ 7. reportes
  async function reportes() {
    const sub = E.sub.reportes;
    const tabs = [["visual", "Reporte visual"], ["sib", "Plantillas SiB"], ["exportar", "Exportar y descargar"], ["historial", "Historial"]];
    let hist = { reportes: [], exportaciones: [] };
    try { [hist] = await Promise.all([post("/api/eco/history"), sub === "sib" ? cats() : null]); } catch (e) { /* sin historial */ }
    const last = hist.reportes[0];
    const head = `<div class="eco-tabs under" role="tablist">${tabs.map(([k, l]) => `<button type="button" role="tab" aria-selected="${k === sub}" data-rsub="${k}" class="${k === sub ? "on" : ""}">${l}</button>`).join("")}</div>`;
    const foot = `<div class="eco-foot">${details("Importar una entrega anterior (CSV)", `<p class="muted">Analiza un identificacion_especies.csv sin modificarlo. Solo trae archivos con animales: el esfuerzo queda no calculable.</p><div class="eco-row"><input class="eco-in grow" id="ecoCsv" placeholder="Ruta al archivo .csv" aria-label="Ruta al CSV">${btn("Analizar", 'id="ecoCsvGo"', "outline")}</div>`)}
      ${last ? `<button type="button" class="eco-link" data-openrep="${esc(last.carpeta)}">${ic("clock")}Último reporte: ${esc(fdate(last.fecha, true))}</button>` : ""}</div>`;
    let inner = "";
    if (sub === "visual") {
      inner = card("Reporte visual", `<p>Un informe imprimible con resumen, mapa, esfuerzo, especies, encuentros, actividad, conservación, calidad y limitaciones, calculado con los filtros actuales.</p>
        <dl class="eco-dl"><dt>Alcance</dt><dd>${scopeText()}</dd><dt>Datos</dt><dd>${nf(E.a.episodios.lista.length)} encuentros · ${nf(E.a.inventario.n_especies)} especies · ${nf(E.a.inventario.archivos)} archivos</dd><dt>Incluye</dt><dd>HTML imprimible, tablas en Excel y la procedencia de cada cifra</dd></dl>
        <div class="eco-row">${btn("Generar reporte", 'id="ecoRep"', "primary", "file")}${btn("Plantilla de informes", "data-plantilla")}<span class="muted">Un reporte emitido no cambia aunque luego se actualicen las fuentes.</span></div>`);
    } else if (sub === "historial") {
      inner = card("Reportes", hist.reportes.length ? `<ul class="eco-hist-l">${hist.reportes.map((r) => `<li>${ic("file")}<div><b>${esc(fdate(r.fecha, true))}</b><small>${fobj(r.filtros).length ? `Filtros: ${fobj(r.filtros).map(([k]) => k).join(", ")}` : "Todo el proyecto"}</small></div>${btn("Abrir", `data-openrep="${esc(r.carpeta)}"`, "outline")}<a class="eb ghost" href="${fileUrl(`reportes/${r.carpeta}/tablas.xlsx`)}">${ic("download")}Tablas</a></li>`).join("")}</ul>` : `<p class="muted">Aún no hay reportes.</p>`) +
        card("Entregas de datos", hist.exportaciones.length ? `<ul class="eco-hist-l">${hist.exportaciones.map((x) => `<li>${ic("download")}<div><b>${esc(fdate(x.fecha, true))} · ${esc({ sib: "Plantillas SiB", dwca: "Darwin Core Archive", camtrap: "Camtrap DP", timelapse: "Archivo para Timelapse", medios: "Fotos y videos (.zip)" }[x.tipo] || x.tipo)}</b><small>${x.tipo === "timelapse" || x.tipo === "medios" ? "" : x.grano === "archivo" ? "Taxón por archivo" : "Taxón por encuentro"}</small></div><span class="eco-row">${x.archivos.filter((f) => !f.endsWith(".json")).map((f) => `<a class="eco-link" href="${fileUrl(`exportaciones/${x.carpeta}/${f}`)}">${esc(f)}</a>`).join(" · ")}</span></li>`).join("")}</ul>` : `<p class="muted">Aún no hay entregas.</p>`);
    } else if (sub === "exportar") {
      inner = exportHTML();
    } else inner = await sibHTML();
    body().innerHTML = head + inner + foot;
    if (sub === "exportar") bindExport();
    if ($("ecoRep")) $("ecoRep").onclick = async (ev) => {
      ev.target.disabled = true;
      try { const r = await post("/api/eco/report", { filtros: filters(), unidad: E.rateUnit }); toast("Reporte generado."); window.open(fileUrl(rel(r.carpeta) + "/reporte.html", true), "_blank"); E.sub.reportes = "historial"; reportes(); }
      catch (e) { toast(e.message, true); ev.target.disabled = false; }
    };
    $("ecoCsvGo").onclick = async () => {
      const p = $("ecoCsv").value.trim(); if (!p) return;
      try { E.a = await post("/api/eco/analyze", { csv: p, filtros: {} }); toast("CSV analizado sin modificarlo."); go("vista"); } catch (e) { toast(e.message, true); }
    };
    bindSib();
  }
  const rel = (abs) => abs.split(/[\\/]_craix_analitica[\\/]/)[1].replace(/\\/g, "/");
  const fileUrl = (path, inline = false) => `/api/eco/file?data_folder=${encodeURIComponent(folder())}&path=${encodeURIComponent(path)}${inline ? "&inline=true" : ""}`;
  function scopeText() {
    const f = fobj(filters());
    return f.length ? f.map(([k, v]) => `${{ campana: "campaña", camaras: "cámara", estaciones: "estación", despliegue: "despliegue", taxon: "especie", revision: "revisión", desde: "desde", hasta: "hasta" }[k] || k}: ${esc(Array.isArray(v) ? v.join(", ") : v)}`).join(" · ") : "Todo el proyecto";
  }

  async function sibHTML() {
    const S = E.sib;
    if (!S.preview || S.preview.tipo !== S.tipo) {
      try { S.preview = await post("/api/eco/export/preview", { tipo: S.tipo, grano: S.grano, generalizar: S.gen ? Number(S.gen) : null, filtros: filters() }); }
      catch (e) { return card("", `<p class="eco-err">${esc(e.message)}</p>`); }
    }
    const p = S.preview, tpl = p.plantilla;
    const steps = [["1", "Elegir entrega"], ["2", "Revisar datos"], ["3", "Descargar"]];
    const cur = S.result ? 3 : (p.grupos.length ? 2 : 1);
    const stepper = `<ol class="eco-steps">${steps.map(([n, l], i) => `<li class="${i + 1 < cur ? "done" : i + 1 === cur ? "on" : ""}"><i>${i + 1 < cur ? "✓" : n}</i>${l}</li>`).join("")}</ol>`;
    const fixBtn = (g) => ({ zona: btn("Configurar", 'data-edit="proyecto"', "outline"), proyecto: btn("Completar", 'data-edit="proyecto"', "outline"), ubicacion: btn("Revisar", 'data-go="mapa"', "outline"),
      despliegues: btn("Completar", 'data-task="despliegues"', "outline"), conteo: btn("Ver registros", `data-ids="${esc(E.a.calidad.multiespecie_sin_conteo_por_taxon.join(","))}" data-label="Conteo por especie pendiente"`, "outline"),
      taxonomia: btn("Revisar", 'data-go="especies"', "outline") }[g.accion] || "");
    const fmtName = { sib: "XLSX (plantilla SiB)", dwca: "Darwin Core Archive (.zip)", camtrap: "Camtrap DP 1.0.2 (.zip)" }[S.formato];
    const empty = S.tipo === "registros" && !p.filas;
    const status = empty ? chip("Sin registros", "warn", "warn") : S.formato !== "sib" ? chip("Paquete estándar", "soft") : !tpl ? chip("Borrador", "soft") : p.bloqueantes ? chip(`${p.bloqueantes} con faltantes obligatorios`, "warn") : chip("Plantilla oficial cargada", "ok", "check");
    const left = card("Qué deseas exportar", `
      <div class="eco-radios" role="radiogroup">${[["registros", "Registros biológicos", "Observaciones de especies"], ["eventos", "Eventos de muestreo", "Muestreo y esfuerzo"]].map(([k, t, s]) => `<label class="eco-radio ${S.tipo === k ? "on" : ""}"><input type="radio" name="sibtipo" value="${k}" ${S.tipo === k ? "checked" : ""}><span><b>${t}</b><small>${s}</small></span></label>`).join("")}</div>
      ${sibCampHTML()}
      <h4>Estado de la plantilla</h4>
      ${tpl ? `<p>${chip("Plantilla oficial cargada", "ok", "check")} <span class="muted">${esc(tpl.archivo)} · hoja «${esc(tpl.hoja)}» · ${tpl.columnas} columnas</span></p>` : `<p>${chip("Plantilla oficial pendiente", "warn")}</p><p class="muted">Carga la plantilla oficial para comprobar hojas y campos.</p>`}
      <div class="eco-row"><a class="eb ${tpl ? "ghost" : "dark"}" href="https://biodiversidad.co/recursos/plantillas-dwc/" target="_blank" rel="noopener">${ic("download")}Obtener plantilla</a>
        <label class="eb outline eco-file">${ic("upload")}Cargar plantilla (.xlsx)<input type="file" id="ecoTpl" accept=".xlsx" hidden></label></div>
      <h4>Revisión previa ${p.grupos.length ? chip(`${p.grupos.length} por revisar`, "soft") : chip("Sin faltantes", "ok", "check")}</h4>
      ${p.grupos.length ? `<ul class="eco-fixes">${p.grupos.map((g) => `<li>${ic(g.nivel === "bloqueante" ? "warn" : "info")}<div><b>${esc(g.dato)}</b><small>${g.nivel === "bloqueante" ? "Obligatorio" : "Recomendado"} · ${nf(g.registros)} registro${g.registros === 1 ? "" : "s"} · ${esc(g.terminos.join(", "))}</small></div>${fixBtn(g)}</li>`).join("")}</ul>` : `<p class="muted">Los campos obligatorios y recomendados tienen datos.</p>`}
      ${details("Opciones avanzadas", `<div class="eco-2">
          <label>Agrupación de los registros<select id="sibGrano"><option value="agregado" ${S.grano === "agregado" ? "selected" : ""}>Taxón por encuentro</option><option value="archivo" ${S.grano === "archivo" ? "selected" : ""}>Taxón por archivo</option></select></label>
          <label>Coordenadas<select id="sibGen"><option value="">Uso interno (exactas)</option><option value="0.1" ${S.gen === "0.1" ? "selected" : ""}>Generalizadas a 0,1°</option><option value="0.01" ${S.gen === "0.01" ? "selected" : ""}>Generalizadas a 0,01°</option></select></label>
          <label>Formato<select id="sibFmt"><option value="sib" ${S.formato === "sib" ? "selected" : ""}>XLSX (plantilla SiB)</option><option value="dwca" ${S.formato === "dwca" ? "selected" : ""}>Darwin Core Archive</option><option value="camtrap" ${S.formato === "camtrap" ? "selected" : ""}>Camtrap DP 1.0.2</option></select></label></div>
          <p class="eco-note">${ic("info")}Evento de muestreo = despliegue. Registro = taxón en un encuentro (o en un archivo, si se elige). basisOfRecord = MachineObservation. Las rutas de los archivos no se publican: van en un manifiesto aparte.</p>`,
        `${S.grano === "agregado" ? "Taxón por encuentro" : "Taxón por archivo"} · Coordenadas: ${S.gen ? `generalizadas ${S.gen.replace(".", ",")}°` : "uso interno"} · ${S.formato === "sib" ? "XLSX" : S.formato === "dwca" ? "DwC-A" : "Camtrap DP"}`)}`);
    const right = S.result ? card("Descargar", resultHTML(S.result)) : card("Resumen de la entrega", `
      <dl class="eco-dl"><dt>Perfil</dt><dd><b>${S.tipo === "registros" ? "Registros biológicos" : "Eventos de muestreo"}</b></dd><dt>Alcance</dt><dd>${scopeText()}</dd>
      <dt>Datos</dt><dd><b>${S.tipo === "registros" ? `${nf(p.filas)} registros · ${nf(p.especies)} especies` : `${nf(p.filas)} eventos`}</b></dd><dt>Formato</dt><dd><b>${esc(fmtName)}</b></dd></dl>
      <div class="eco-status">${status}<p class="muted">${empty ? esc(p.motivo_vacio || "No hay registros con estos filtros.") : S.formato !== "sib" ? "Se verifica la estructura al reabrir el paquete." : tpl ? (p.bloqueantes ? "Hay registros sin campos obligatorios: se entregan marcados." : "Se llenará la plantilla oficial con su formato.") : "No validado con la plantilla oficial."}</p></div>
      ${S.tipo === "registros" && p.sin_persona ? `<p class="eco-note">${ic("info")}${pl(p.sin_persona, "registro no tiene", "registros no tienen")} confirmación de una persona: la entrega lo dice.</p>` : ""}
      ${btn(S.formato === "sib" && !tpl ? "Preparar borrador" : "Preparar entrega", `id="sibGo" ${empty ? "disabled" : ""}`, "primary block", "play")}
      <p class="muted center">No se publica automáticamente.</p>
      <button type="button" class="eco-link" id="sibPrev">${ic("file")}Ver contenido</button>`);
    return stepper + (S.tipo === "registros" ? outsideBanner() : "") + `<div class="eco-grid-2-1">${left}${right}</div>`;
  }
  // ------------------------------------------------------------------ Exportar y descargar
  // Camtrap DP (estándar para cámaras trampa), archivo para Timelapse (como AddaxAI) y fotos/videos en lote.
  const XP = { grupo: LS.get("craix.eco.zipgrp", "animales"), job: null, timer: null, tl: null, ct: null, busy: "" };
  function exportHTML() {
    const job = XP.job, run = job && job.estado === "procesando";
    const pct = job && job.total ? Math.round((job.hechos / job.total) * 100) : 0;
    const grp = [["animales", "Con animales"], ["personas", "Solo personas"], ["sin_animales", "Sin animales"], ["todos", "Todos los procesados"]];
    const ct = XP.ct, tl = XP.tl, tb = XP.tb;
    return `<div class="eco-grid-3">
      ${card("Tablas para R y Excel", `<p>Un solo Excel con los eventos independientes, el esfuerzo, el IAR (RAI), la matriz de detección para ocupación y la curva de especies.</p>
        <dl class="eco-dl"><dt>Alcance</dt><dd>${scopeText()}</dd><dt>Evento nuevo</dt><dd>desde ${nf(E.a.episodios.politica.umbral_min)} min ${btn("Cambiar", 'data-policy="episodio"', "link")}</dd></dl>
        ${tb ? `<p>${tb.esfuerzo ? chip("Tablas listas", "ok", "check") : chip("Sin esfuerzo", "warn", "warn")} <span class="muted">${pl(tb.registros, "registro", "registros")} · ${pl(tb.eventos, "evento", "eventos")}</span></p>
          ${tb.esfuerzo ? "" : `<p class="eco-note">${ic("warn")}El IAR y la matriz quedaron vacíos: faltan las fechas de instalación y retiro.</p>`}
          <a class="eb primary block" href="${fileUrl(rel(tb.carpeta) + "/tablas_analisis.xlsx")}">${ic("download")}Descargar tablas</a>`
          : btn(XP.busy === "tb" ? "Preparando…" : "Preparar tablas", `id="xpTb" ${XP.busy ? "disabled" : ""}`, "primary block", "play")}`)}
      ${card("Camtrap DP", `<p>Paquete estándar internacional para datos de cámaras trampa (despliegues, archivos y observaciones). Lo leen camtrapR, Agouti, Wildlife Insights y GBIF.</p>
        <dl class="eco-dl"><dt>Alcance</dt><dd>${scopeText()}</dd><dt>Formato</dt><dd>Camtrap DP 1.0.2 (.zip)</dd></dl>
        ${ct ? `<p>${ct.camtrap && !ct.camtrap.despliegues ? chip("Sin despliegues completos", "warn", "warn") : ct.verificacion && ct.verificacion.ok ? chip("Paquete verificado", "ok", "check") : chip("Revisar", "warn", "warn")} <span class="muted">${ct.camtrap ? `${ct.camtrap.despliegues} despliegues · ${ct.camtrap.medios} archivos · ${ct.camtrap.observaciones} observaciones` : ""}</span></p>
          ${ct.camtrap && ct.camtrap.bloqueantes && ct.camtrap.bloqueantes.length ? `<p class="eco-note">${ic("warn")}${ct.camtrap.bloqueantes.length} despliegues quedaron fuera por datos faltantes (ubicación o fechas).</p>` : ""}
          <a class="eb primary block" href="${fileUrl(rel(ct.carpeta) + "/camtrap-dp.zip")}">${ic("download")}Descargar camtrap-dp.zip</a>`
          : btn(XP.busy === "ct" ? "Preparando…" : "Preparar Camtrap DP", `id="xpCt" ${XP.busy ? "disabled" : ""}`, "primary block", "play")}`)}
      ${card("Timelapse", `<p>Archivo de reconocimiento que Timelapse importa (el mismo formato que genera AddaxAI): recuadros, especie y confianza de cada foto y video.</p>
        <ol class="eco-howto"><li>Abra en Timelapse la carpeta de la campaña (con su plantilla .tdb).</li><li>Menú <b>Recognitions › Import recognition data</b>.</li><li>Elija <code>timelapse_reconocimiento_crAIX.json</code>, que crAIX deja en esa carpeta.</li></ol>
        ${tl ? `<p>${chip("Archivo creado", "ok", "check")} <span class="muted">${nf(tl.archivos)} archivos · ${nf(tl.recuadros)} recuadros · ${nf(tl.especies)} especies</span></p>
          <a class="eb outline block" href="${fileUrl(`exportaciones/${tl.carpeta}/${tl.nombre}`)}">${ic("download")}Descargar copia del .json</a>`
          : btn(XP.busy === "tl" ? "Creando…" : "Crear archivo para Timelapse", `id="xpTl" ${XP.busy ? "disabled" : ""}`, "primary block", "play")}
        <p class="eco-note">${ic("info")}Incluye todas las cámaras de la campaña. Las especies verificadas por una persona van con confianza 100 %.</p>`)}
      ${card("Fotos y videos", `<p>Descarga en un .zip (una carpeta por cámara), con los filtros actuales de Analítica.</p>
        <dl class="eco-dl"><dt>Alcance</dt><dd>${scopeText()}</dd></dl>
        <label class="eco-lbl">Qué archivos<select id="xpGrp" ${run ? "disabled" : ""}>${grp.map(([k, t]) => `<option value="${k}" ${XP.grupo === k ? "selected" : ""}>${t}</option>`).join("")}</select></label>
        <div class="eco-dlrow"><label><input type="checkbox" id="xpBoxes" ${LS.get("craix.eco.dlboxes", "1") === "1" ? "checked" : ""} ${run ? "disabled" : ""}> Recuadros</label><label><input type="checkbox" id="xpNames" ${LS.get("craix.eco.dlnames", "1") === "1" ? "checked" : ""} ${run ? "disabled" : ""}> Nombres de la especie</label></div>
        ${run ? `<div class="eco-prog lg"><i style="width:${pct}%"></i></div><p class="muted small">${nf(job.hechos)} de ${nf(job.total)} · ${esc(job.actual || "")}</p>${btn("Cancelar", 'id="xpCancel"', "ghost")}`
          : job && job.estado === "terminado" ? `<a class="eb primary block" href="${fileUrl(`exportaciones/${job.carpeta}/${job.nombre}`)}" title="${esc(job.nombre)}">${ic("download")}Descargar .zip</a><p class="muted small center">${nf(job.total - (job.errores || []).length)} archivos · ${esc(job.nombre)}</p>${job.errores && job.errores.length ? `<p class="eco-note">${ic("warn")}${pl(job.errores.length, "archivo no se pudo preparar", "archivos no se pudieron preparar")} (lista dentro del .zip).</p>` : ""}${btn("Preparar otra descarga", 'id="xpZipAgain"', "ghost")}`
          : `${job && job.estado === "error" ? `<p class="eco-err">${esc(job.mensaje || "No se pudo preparar la descarga.")}</p>` : ""}${btn("Preparar descarga (.zip)", 'id="xpZip"', "primary block", "download")}`}
        <p class="eco-note">${ic("info")}Los originales no se modifican. Los videos con recuadros se vuelven a generar: tardan unos segundos cada uno.</p>`)}
    </div>`;
  }
  function bindExport() {
    const again = () => { if (E.v === "reportes" && E.sub.reportes === "exportar") reportes(); };
    if ($("xpTb")) $("xpTb").onclick = async () => {
      XP.busy = "tb"; again();
      try { XP.tb = await post("/api/eco/tables", { filtros: filters(), unidad: E.rateUnit }); toast("Tablas de análisis listas."); }
      catch (e) { toast(e.message, true); }
      XP.busy = ""; again();
    };
    if ($("xpCt")) $("xpCt").onclick = async () => {
      XP.busy = "ct"; again();
      try { XP.ct = await post("/api/eco/export", { tipo: "camtrap", grano: "agregado", filtros: filters() }); toast("Paquete Camtrap DP listo."); }
      catch (e) { toast(e.message, true); }
      XP.busy = ""; again();
    };
    if ($("xpTl")) $("xpTl").onclick = async () => {
      XP.busy = "tl"; again();
      try { XP.tl = await api("/api/export/timelapse", { method: "POST", body: { data_folder: folder() } }); toast("Archivo para Timelapse creado en la carpeta de la campaña."); }
      catch (e) { toast(e.message, true); }
      XP.busy = ""; again();
    };
    if ($("xpGrp")) $("xpGrp").onchange = (e) => { XP.grupo = e.target.value; LS.set("craix.eco.zipgrp", XP.grupo); };
    ["xpBoxes", "xpNames"].forEach((id) => { if ($(id)) $(id).onchange = (e) => LS.set(id === "xpBoxes" ? "craix.eco.dlboxes" : "craix.eco.dlnames", e.target.checked ? "1" : "0"); });
    if ($("xpZip")) $("xpZip").onclick = async () => {
      try {
        XP.job = await api("/api/media/zip", { method: "POST", body: { data_folder: folder(), filtros: filters(), grupo: XP.grupo,
          cajas: $("xpBoxes").checked, nombres: $("xpNames").checked } });
        pollZip();
      } catch (e) { toast(e.message, true); }
      again();
    };
    if ($("xpCancel")) $("xpCancel").onclick = async () => { try { await api("/api/media/zip/cancel", { method: "POST", body: { id: XP.job.id } }); } catch (e) { /* */ } };
    if ($("xpZipAgain")) $("xpZipAgain").onclick = () => { XP.job = null; again(); };
  }
  function pollZip() {
    clearTimeout(XP.timer);
    XP.timer = setTimeout(async () => {
      try { XP.job = await api(`/api/media/zip/status?id=${encodeURIComponent(XP.job.id)}`); } catch (e) { return; }
      if (XP.job.estado === "terminado") toast("Descarga lista.");
      if (XP.job.estado === "cancelado") { toast("Descarga cancelada."); XP.job = null; }
      if (E.v === "reportes" && E.sub.reportes === "exportar") reportes();
      if (XP.job && XP.job.estado === "procesando") pollZip();
    }, 1200);
  }

  // Para la entrega se reutiliza lo que ya se sabe de la campaña y solo se piden los datos que faltan.
  const SIB_NEED = [["institucion", "Institución", "pick:instituciones"], ["sigla_institucion", "Sigla de la institución", "text", "MINEROS"], ["nit_institucion", "NIT de la institución", "text", "890.000.000-0"], ["responsables_campo", "Responsables de campo", "picks:responsables"], ["metodologia", "Protocolo de muestreo", "pick:protocol"], ["licencia", "Licencia de los datos", "pick:license"], ["pais", "País", "pick:country"]];
  function sibCampHTML() {
    const pr = E.a.proyecto;
    const empty = (v) => (Array.isArray(v) ? !v.length : !v);
    const need = SIB_NEED.filter(([k]) => empty(pr[k]));
    const show = (k) => k === "pais" ? `${flag(pr[k])} ${esc(regionName(pr[k]))}` : esc(Array.isArray(pr[k]) ? pr[k].join("; ") : pr[k]);
    const known = [["nombre", "Campaña"], ["proyecto_red", "Proyecto o red"], ...SIB_NEED].filter(([k]) => !empty(pr[k]))
      .map(([k, l]) => `${esc(l)}: <b>${show(k)}</b>`).join(" · ");
    return `<h4>Datos de la campaña ${need.length ? chip(`Faltan ${need.length}`, "warn") : chip("Completos", "ok", "check")}</h4>
      ${known ? `<p class="muted small">Ya se conocen · ${known}</p>` : ""}
      ${need.length ? campFormHTML(need.map(([k, l, t, ph]) => [k, l, ph || "", t || "text"]), pr, "sibCampForm") : ""}`;
  }
  function resultHTML(r) {
    const base = rel(r.carpeta);
    const v = r.validacion, ver = r.verificacion, ct = r.camtrap;
    return `<ul class="eco-files">${r.archivos.filter((f) => !f.endsWith(".json")).map((f) => `<li><a class="eb outline block" href="${fileUrl(base + "/" + f)}">${ic("download")}${esc(f)}</a></li>`).join("")}</ul>
      ${v ? `<p>${v.registros.errores.length ? chip(`${v.registros.errores.length} registros con faltantes obligatorios`, "warn") : chip("Obligatorios completos", "ok", "check")} ${v.registros.advertencias.length ? chip(`${v.registros.advertencias.length} con recomendados vacíos`, "soft") : ""}</p>` : ""}
      ${ct ? `<p class="muted">${ct.despliegues} despliegues · ${ct.medios} archivos · ${ct.observaciones} observaciones${ct.bloqueantes.length ? ` · ${ct.bloqueantes.length} despliegues fuera por datos faltantes` : ""}</p>` : ""}
      ${ver ? `<p class="${ver.ok ? "" : "eco-err"}">${ver.ok ? ic("check") + "Paquete verificado al reabrirlo." : esc(ver.problemas.join(" · "))}</p>` : ""}
      <p class="eco-note">${ic("info")}La validación local no equivale a la aceptación oficial del SiB.</p>
      ${btn("Preparar otra entrega", 'id="sibAgain"', "ghost")}`;
  }
  function bindSib() {
    const S = E.sib;
    document.querySelectorAll("[name=sibtipo]").forEach((r) => r.onchange = () => { S.tipo = r.value; S.preview = null; S.result = null; reportes(); });
    const set = (id, k) => { const el = $(id); if (el) el.onchange = () => { S[k] = el.value; S.preview = null; S.result = null; reportes(); }; };
    set("sibGrano", "grano"); set("sibGen", "gen"); set("sibFmt", "formato");
    const t = $("ecoTpl"); if (t) t.onchange = async (ev) => {
      const file = ev.target.files[0]; if (!file) return;
      const b64 = await readB64(file);
      try { await post("/api/eco/template", { tipo: S.tipo, archivo_b64: b64, nombre: file.name }); toast("Plantilla cargada: se leyeron sus hojas y encabezados."); S.preview = null; reportes(); } catch (e) { toast(e.message, true); }
    };
    if ($("sibGo")) $("sibGo").onclick = async (ev) => {
      ev.target.disabled = true; ev.target.textContent = "Preparando…";
      try { S.result = await post("/api/eco/export", { tipo: S.formato, grano: S.grano, generalizar: S.gen ? Number(S.gen) : null, filtros: filters() }); reportes(); }
      catch (e) { toast(e.message, true); ev.target.disabled = false; }
    };
    if ($("sibAgain")) $("sibAgain").onclick = () => { S.result = null; reportes(); };
    const cf = $("sibCampForm"), shown = E.a && E.a.proyecto;
    if (cf) bindPickHints(cf);
    if (cf) cf.onsubmit = async (ev) => {
      ev.preventDefault();
      try { await post("/api/eco/entity", { tipo: "proyecto", seen: shown, valores: readCampForm(cf, SIB_NEED.map(([k, l, t]) => [k, l, "", t || "text"])) }); toast("Datos de la campaña guardados."); S.preview = null; E.a = null; load(); }
      catch (e) { $("sibCampFormErr").textContent = e.message; $("sibCampFormErr").hidden = false; }
    };
    if ($("sibPrev")) $("sibPrev").onclick = () => {
      const m = S.preview.muestra;
      $("ecoRecTitle").textContent = `Contenido · primeras ${m.filas.length} de ${S.preview.filas} filas`;
      $("ecoRecBody").innerHTML = `<div class="eco-hscroll">${table(m.columnas.map(esc), m.filas.map((r) => r.map((v) => esc(v))), "small")}</div>`;
      $("ecoRecDlg").showModal();
    };
  }
  const readB64 = (file) => new Promise((res) => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(file); });

  // ------------------------------------------------------------------ métodos y fuentes
  async function metodos() {
    const a = E.a;
    body().innerHTML = `
      ${card("Cómo se calcula cada cifra", `<div class="eco-formulas">${a.formulas.map((f) => `<details class="eco-det" id="m-${f.id}"><summary><span>${esc(f.nombre)}</span></summary><div class="eco-det-b"><p class="fx">${esc(f.formula)}</p>
        <dl class="eco-dl"><dt>Requisitos</dt><dd>${esc(f.requisitos)}</dd><dt>Denominador</dt><dd>${esc(f.denominador)}</dd><dt>Límites</dt><dd>${esc(f.limites)}</dd></dl></div></details>`).join("")}</div>`)}
      ${card("Datos de entrada", `<ul class="eco-ul"><li><b>Recorte</b>: una fila de identificacion_especies.csv. El número de «animal» separa recortes dentro del archivo; no es una identidad biológica.</li>
        <li><b>Conteo del archivo</b>: máximo de animales vistos a la vez (revisado si una persona lo corrigió). En archivos con varias especies no se reparte.</li>
        <li><b>Hora</b>: metadatos del archivo + desfase del reloj + zona horaria del proyecto. Sin metadatos se marca como estimada.</li>
        <li><b>Despliegue</b>: cámara + estación + periodo escrito por una persona.</li></ul>`)}
      ${card("Procedencia de este análisis", `<dl class="eco-dl"><dt>Fuente</dt><dd>${a.fuente === "csv" ? "CSV importado (solo lectura)" : "Carpeta madre"}</dd><dt>Versión de datos</dt><dd><code>${esc(a.version_datos)}</code></dd>
        <dt>Encuentros</dt><dd>${esc(criterion())} · política v${a.episodios.politica.version} · <code>${esc(a.episodios.politica.hash)}</code></dd></dl>`)}
      ${card("Fuentes externas", `<ul class="eco-ul"><li><b>Nombres</b>: GBIF, servicio de coincidencia de especies (v2). Solo se envía el nombre científico.</li>
        <li><b>Lista Colombia</b>: lista oficial de especies amenazadas (MADS, Resolución 0126 de 2024) publicada por el SiB. «No figura en la lista» no equivale a LC.</li>
        <li><b>UICN y CITES</b>: no se usan. Sus servicios exigen credencial y sus términos no permiten el uso comercial sin licencia; crAIX trabaja solo con fuentes públicas.</li>
        <li><b>Mapa</b>: Sentinel‑2 cloudless 2016 (EOX, CC BY 4.0; 10 m por píxel, borrosa de cerca), OpenStreetMap (ODbL) y, si se configura, una ortofoto propia. Al ver el mapa solo se pide el área visible; nunca se envían archivos ni registros.</li></ul>
        ${details("Configuración técnica (administrador)", `<p class="muted">Un proveedor de mapa propio se configura en <code>analitica.mapa</code>.</p>`)}`)}
      ${card("Referencias", `<ul class="eco-ul small"><li>Chao, A. et al. (2014). Ecological Monographs 84:45–67.</li><li>MacKenzie, D. I. et al. (2002). Ecology 83:2248–2255.</li><li>Sollmann, R. et al. (2013). J. Appl. Ecol. 50.</li><li>Iannarilli, F. et al. (2022). Ecology and Evolution e9408.</li><li>GBIF, guía de fototrampeo · TDWG, Camtrap DP 1.0.2 · SiB Colombia, plantillas Darwin Core · NOAA Solar Calculator.</li></ul>`)}`;
    if (E.methodFocus) { const d = $(`m-${E.methodFocus}`); if (d) { d.open = true; setTimeout(() => d.scrollIntoView({ block: "start" }), 50); } E.methodFocus = null; }
  }

  // ------------------------------------------------------------------ configuración del proyecto
  // ------------------------------------------------------------------ registro de campañas
  // Una fila por carpeta madre abierta en este equipo (config/campanas.json, fuera de las carpetas de datos):
  // su avance por etapas (leído de la carpeta), un resumen del último análisis completo y la línea de tiempo de
  // hitos (informes, entregas SiB, restablecer). Es la base para comparar campañas más adelante.
  const CAMP_STATE = { sin_iniciar: ["Sin procesar", "soft"], en_curso: ["En curso", "warn"], lista: ["Lista", "ok"], entregada: ["Entregada", "ok"] };
  const FOLDER_STATE = { no_encontrada: ["Carpeta no encontrada", "warn"], restablecida: ["Restablecida", "soft"], reemplazada: ["Reemplazada", "soft"], sin_analitica: ["Sin análisis", "soft"] };
  const EV_ICON = { registro: "folder", deteccion: "cam", revision: "check", identificacion: "paw", informe: "file", entrega: "download", exportacion: "download", restablecer: "refresh", reemplazo: "info", carpeta: "pin" };
  const STAGE_TXT = { al_dia: ["Al día", "ok"], pendiente: ["Pendiente", "warn"], sin_iniciar: ["Sin iniciar", "soft"] };
  async function campanas() {
    $("ecoActions").innerHTML = btn("Actualizar", 'data-camprefresh="1"', "ghost", "refresh");
    let list = [];
    try { list = (await api("/api/eco/campaigns")).campanas; } catch (e) { body().innerHTML = `<div class="eco-card"><p class="eco-err">${esc(e.message)}</p></div>`; return; }
    const cur = (window.craixCampaign && window.craixCampaign.get()) || {};
    const live = list.filter((c) => !["reemplazada", "restablecida"].includes(c.carpeta_estado));
    const old = list.filter((c) => !live.includes(c));
    if (!E.campSel || !list.some((c) => c.id === E.campSel)) E.campSel = (live.find((c) => c.id === cur.id) || live[0] || list[0] || {}).id || null;
    const sel = list.find((c) => c.id === E.campSel);
    $("ecoTitleChips").innerHTML = chip(`${live.length} ${live.length === 1 ? "campaña" : "campañas"}`, "soft", "folder");
    if (!list.length) {
      body().innerHTML = card("", `<div class="eco-empty-big">${ic("folder")}<b>Aún no hay campañas registradas</b>
        <p class="muted">Cada carpeta madre que abras en <b>Procesar</b> se registra aquí como una campaña, con su avance, sus informes y sus entregas.</p></div>`);
      return;
    }
    const n = (st) => live.filter((c) => c.estado === st).length;
    const period = (r) => r && r.periodo_desde ? `${fdate(r.periodo_desde)} – ${fdate(r.periodo_hasta)}` : "—";
    const row = (c) => {
      const r = c.resumen || {}, st = FOLDER_STATE[c.carpeta_estado] || CAMP_STATE[c.estado] || ["—", "soft"];
      const det = (c.etapas || {}).deteccion || {};
      return `<tr class="${c.id === E.campSel ? "on" : ""}" data-camp="${esc(c.id)}" tabindex="0">
        <td><span class="eco-campn"><b>${esc(c.nombre || c.nombre_carpeta)}</b>${c.id === cur.id ? chip("Abierta", "ok") : ""}<small>${esc(c.nombre_carpeta || "")}${c.proyecto_red ? ` · ${esc(c.proyecto_red)}` : ""}</small></span></td>
        <td>${period(r)}</td>
        <td>${det.camaras ? `${nf(det.camaras_procesadas)} de ${nf(det.camaras)}` : nf(c.camaras)}${r.camaras ? `<small class="muted eco-sub">${nf(r.camaras_ubicadas)} en el mapa</small>` : ""}</td>
        <td>${r.n_especies !== undefined ? nf(r.n_especies) : "—"}</td><td>${r.encuentros !== undefined ? nf(r.encuentros) : "—"}</td>
        <td>${nf(c.entregas || 0)} · ${nf(c.informes || 0)}</td>
        <td>${chip(st[0], st[1])}</td><td>${ic("chev")}</td></tr>`;
    };
    const head = `<thead><tr><th scope="col">Campaña</th><th scope="col">Periodo observado</th><th scope="col">Cámaras procesadas</th><th scope="col">Especies</th><th scope="col">Encuentros</th><th scope="col" title="Entregas SiB · informes">Entregas · informes</th><th scope="col">Estado</th><th></th></tr></thead>`;
    body().innerHTML = `
      <div class="eco-kpis three">
        <div class="eco-kpi"><b>${nf(live.length)}</b><span>Campañas registradas</span><small>en este equipo</small></div>
        <div class="eco-kpi"><b>${nf(n("en_curso") + n("sin_iniciar"))}</b><span>En curso</span><small>con etapas por terminar</small></div>
        <div class="eco-kpi"><b>${nf(n("lista") + n("entregada"))}</b><span>Procesadas</span><small>${nf(n("entregada"))} con entrega SiB</small></div>
      </div>
      ${card("Registro de campañas", `<table class="eco-t eco-camps">${head}<tbody>${live.map(row).join("")}</tbody></table>
        ${old.length ? details(`Restablecidas o reemplazadas (${old.length})`, `<p class="muted">Campañas cuya carpeta se restableció o se abrió de nuevo como otra campaña. Se conservan para la trazabilidad; puede quitarlas del registro.</p><table class="eco-t eco-camps">${head}<tbody>${old.map(row).join("")}</tbody></table>`) : ""}`)}
      ${sel ? campDetail(sel, cur) : ""}`;
  }
  function campDetail(c, cur) {
    const r = c.resumen || {}, et = c.etapas || {};
    const stage = (k, label, extra) => { const s = et[k] || {}; const t = STAGE_TXT[s.estado] || STAGE_TXT.sin_iniciar;
      return `<li><span class="eco-stage-n">${label}</span>${chip(t[0], t[1])}<small class="muted">${extra(s)}</small></li>`; };
    const stages = `<ol class="eco-stages">
      ${stage("deteccion", "Detección", (s) => s.procesados ? `${nf(s.procesados)} archivos · ${nf(s.camaras_procesadas)} de ${nf(s.camaras)} cámaras${s.pendientes ? ` · ${nf(s.pendientes)} por procesar` : ""}` : "Sin archivos procesados")}
      ${stage("revision", "Revisión", (s) => s.total ? (s.pendientes ? `${nf(s.pendientes)} de ${nf(s.total)} por revisar` : `${nf(s.total)} archivos revisados`) : "—")}
      ${stage("identificacion", "Identificación", (s) => s.pendientes ? `${nf(s.pendientes)} recortes por identificar` : s.estado === "al_dia" ? "Especies verificadas" : "—")}</ol>`;
    const res = r.actualizado ? `<dl class="eco-dl">
        <dt>Periodo observado</dt><dd>${r.periodo_desde ? `${fdate(r.periodo_desde)} – ${fdate(r.periodo_hasta)}` : "—"}</dd>
        <dt>Archivos</dt><dd>${nf(r.archivos)} · ${nf(r.archivos_con_animales)} con animales</dd>
        <dt>Cámaras</dt><dd>${nf(r.camaras)} · ${nf(r.camaras_ubicadas)} en el mapa · ${nf(r.camaras_con_fechas)} con fechas de instalación</dd>
        <dt>Especies</dt><dd>${r.n_especies ? (r.especies || []).map((x) => `<i>${esc(x)}</i>`).join(", ") : "Ninguna confirmada"}</dd>
        <dt>Encuentros</dt><dd>${nf(r.encuentros)}${r.registros_fuera_de_fechas ? ` <span class="eco-warn-t">· ${nf(r.registros_fuera_de_fechas)} registros fuera de fechas</span>` : ""}</dd>
        <dt>Días‑cámara</dt><dd>${r.dias_camara ? nf(r.dias_camara, 1) : "No calculable aún"}</dd></dl>
        <p class="eco-note">${ic("info")}Del último análisis de la campaña completa (${fdate(r.actualizado, true)}) · versión de datos <code>${esc(r.version_datos || "—")}</code>.</p>`
      : `<p class="muted">Aún no se ha abierto la Analítica de esta campaña.</p>`;
    const evs = (c.eventos || []).slice().reverse();
    const timeline = evs.length ? `<ol class="eco-tl">${evs.slice(0, 40).map((e) => `<li><span class="et-ic">${ic(EV_ICON[e.tipo] || "info")}</span><div><b>${esc(e.detalle)}</b><small class="muted">${fdate(e.fecha, true)}${e.carpeta ? ` · ${esc(e.carpeta)}` : ""}</small></div></li>`).join("")}</ol>${evs.length > 40 ? `<p class="muted">Y ${nf(evs.length - 40)} hitos anteriores.</p>` : ""}` : `<p class="muted">Sin hitos registrados.</p>`;
    const canOpen = c.carpeta_estado === "disponible" || c.carpeta_estado === "sin_analitica";
    const where = { no_encontrada: "No se encuentra la carpeta en esta ruta: puede haberse movido, renombrado o estar en otro equipo. Al abrirla desde «Procesar» en su nueva ubicación, se reconoce por su id.",
      restablecida: "La carpeta se restableció a su estructura original. Si se vuelve a procesar, se registrará como una campaña nueva.",
      reemplazada: `La carpeta se abrió después como otra campaña${c.reemplazada_por ? ` (<code>${esc(c.reemplazada_por)}</code>)` : ""}.` }[c.carpeta_estado];
    return `<div class="eco-grid-2-1">
      ${card(esc(c.nombre || c.nombre_carpeta), `${where ? banner("warn plain", "info", where) : ""}
        <dl class="eco-dl"><dt>Id permanente</dt><dd><code>${esc(c.id)}</code></dd><dt>Carpeta</dt><dd class="eco-path">${esc(c.carpeta)}</dd>
          ${c.proyecto_red ? `<dt>Proyecto o red</dt><dd>${esc(c.proyecto_red)}</dd>` : ""}${c.institucion ? `<dt>Institución</dt><dd>${esc(c.institucion)}</dd>` : ""}
          <dt>Registrada</dt><dd>${fdate(c.registrada, true)}</dd></dl>
        <h4 class="eco-h4">Avance</h4>${stages}
        <h4 class="eco-h4">Resultados</h4>${res}
        <div class="eco-row">${canOpen ? (c.id === cur.id ? btn("Ver vista general", 'data-go="vista"', "primary", "chart") : btn("Abrir esta campaña", `data-campopen="${esc(c.id)}"`, "primary", "folder")) : ""}
          ${c.id !== cur.id ? btn("Quitar del registro", `data-campdel="${esc(c.id)}"`, "ghost") : ""}</div>`, chip((CAMP_STATE[c.estado] || ["—", "soft"])[0], (CAMP_STATE[c.estado] || ["", "soft"])[1]))}
      ${card("Línea de tiempo", timeline)}</div>`;
  }
  async function openCampaign(id) {
    const list = (await api("/api/eco/campaigns")).campanas;
    const c = list.find((x) => x.id === id);
    if (!c) return;
    $("folderInput").value = c.carpeta;
    if (typeof scan === "function") await scan(true);
    E.a = null; E.proj = null; E.v = "vista";
    toast(`Campaña «${c.nombre || c.nombre_carpeta}» abierta.`);
    load();
  }

  async function config() {
    try { const [pj] = await Promise.all([post("/api/eco/project"), cats()]); E.proj = pj.proyecto; E.backups = pj.respaldos; } catch (e) { body().innerHTML = `<p class="eco-err">${esc(e.message)}</p>`; return; }
    body().innerHTML = sheetHTML();
    bindCampForm();
  }
  // ------------------------------------------------------------------ listas estándar (selector con búsqueda)
  // Para estandarizar los datos, los campos con un vocabulario conocido se eligen de una lista: país (con su
  // bandera y su código ISO), zona horaria IANA, licencia, protocolo, hábitat, cebo, causa de falla, marca,
  // departamento y municipio (DIVIPOLA). Institución, proyecto o red y responsables son listas del equipo: se
  // agregan una vez y se reutilizan sin variantes de escritura.
  let CAT = null;
  const cats = async () => { if (!CAT) CAT = await post("/api/eco/catalogs"); return CAT; };
  const regionName = (() => { try { const d = new Intl.DisplayNames(["es"], { type: "region" }); return (c) => { try { return d.of(c) || c; } catch (e) { return c; } }; } catch (e) { return (c) => c; } })();
  const flag = (c) => `<img class="eco-flag" src="/static/vendor/flags/${esc(String(c).toLowerCase())}.svg" alt="" loading="lazy">`;
  const LIST_KIND = { instituciones: 1, redes: 1, responsables: 1 };
  function pickOptions(kind, ctx = {}) {
    const C = CAT || {};
    const str = (arr) => (arr || []).map((x) => ({ v: x, html: esc(x), text: x }));
    if (kind === "country") {
      const all = (C.paises || []).map((c) => ({ v: c.codigo, html: `${flag(c.codigo)}<span>${esc(regionName(c.codigo))}</span>`, side: c.codigo, text: `${regionName(c.codigo)} ${c.codigo} ${c.nombre_en}` }))
        .sort((a, b) => a.text.localeCompare(b.text, "es"));
      const top = all.filter((o) => o.v === "CO");
      return [...top.map((o) => ({ ...o, group: "Frecuente" })), ...all.filter((o) => o.v !== "CO").map((o) => ({ ...o, group: "Todos los países" }))];
    }
    if (kind === "tz") {
      const z = (C.zonas || []).map((x) => ({ v: x.zona, html: `<span>${esc(x.zona.replace(/_/g, " "))}</span>`, side: x.utc, text: `${x.zona} ${x.utc} ${x.paises.map(regionName).join(" ")}`, paises: x.paises }));
      const cc = (ctx.country || "").toUpperCase();
      const mine = cc ? z.filter((o) => o.paises.includes(cc)) : [];
      const head = ctx.empty ? [{ v: "", html: `<span class="muted">${esc(ctx.empty)}</span>`, text: ctx.empty }] : [];
      return [...head, ...mine.map((o) => ({ ...o, group: `Zonas de ${regionName(cc)}` })), ...z.filter((o) => !mine.includes(o)).map((o) => ({ ...o, group: "Todas las zonas" }))];
    }
    if (kind === "license") return (C.licencias || []).map((l) => ({ v: l.valor, html: `<span><b>${esc(l.valor)}</b> <small>${esc(l.nota)}</small></span>`, text: `${l.nombre} ${l.nota}`, label: l.nombre }));
    if (kind === "protocol") return str(C.protocolos);
    if (kind === "habitat") return str(C.habitats);
    if (kind === "failure") return str(C.fallas);
    if (kind === "brand") return str(C.marcas);
    if (kind === "bait") return (C.cebos || []).map((b) => ({ v: b.valor, html: esc(b.nombre), text: b.nombre }));
    if (kind === "depto") return (C.departamentos || []).map((d) => ({ v: d.nombre, html: esc(d.nombre), side: d.codigo, text: `${d.nombre} ${d.codigo}` }));
    if (kind === "muni") return (C.municipios || []).filter((m) => !ctx.depto || m.departamento === ctx.depto).map((m) => ({ v: m.nombre, html: `<span>${esc(m.nombre)}</span>${ctx.depto ? "" : ` <small class="muted">${esc(m.departamento)}</small>`}`, side: m.codigo, text: `${m.nombre} ${m.departamento} ${m.codigo}`, depto: m.departamento }));
    if (LIST_KIND[kind]) return str(C[kind]);
    return [];
  }
  const PICK_PH = { country: "Elija el país", tz: "Elija la zona horaria", license: "Elija la licencia", protocol: "Elija el protocolo", habitat: "Elija el hábitat", failure: "Elija la causa", brand: "Elija la marca", bait: "Elija una opción", depto: "Elija el departamento", muni: "Elija el municipio", instituciones: "Elija o agregue la institución", redes: "Elija o agregue el proyecto o red", responsables: "Elija o agregue personas" };
  function pickDisplay(kind, value, multi, ctx) {
    const opts = pickOptions(kind, ctx);
    if (multi) {
      const vals = value || [];
      return vals.length ? vals.map((v) => `<span class="eco-pick-chip">${esc(v)}<span role="button" class="eco-unpick" data-unpick="${esc(v)}" title="Quitar ${esc(v)}">✕</span></span>`).join("") + `<span class="eco-pick-add">+ Agregar</span>` : `<span class="eco-pick-ph">${esc(PICK_PH[kind] || "Elija")}</span>`;
    }
    if (value === "" || value === null || value === undefined) {
      const e = opts.find((o) => o.v === "");
      return e ? e.html : `<span class="eco-pick-ph">${esc(PICK_PH[kind] || "Elija")}</span>`;
    }
    const o = opts.find((x) => x.v === value);
    if (o) return `${o.label ? esc(o.label) : o.html}${o.side ? `<small class="eco-pick-side">${esc(o.side)}</small>` : ""}`;
    if (kind === "bait" && (value === true || value === false)) return value ? "Sí (tipo sin especificar)" : "Sin cebo";
    return `<span>${esc(value)}</span><small class="eco-pick-side warn">fuera de la lista</small>`;
  }
  // un campo de lista: input oculto con el valor + botón que abre la lista
  function pickHTML(name, kind, value, { multi = false, ctx = {}, label = "" } = {}) {
    const v = multi ? JSON.stringify(value || []) : (value === true || value === false ? String(value) : value ?? "");
    return `<div class="eco-pick" data-kind="${kind}" data-multi="${multi ? 1 : 0}" ${ctx.empty ? `data-empty="${esc(ctx.empty)}"` : ""} ${ctx.countryFrom ? `data-country-from="${esc(ctx.countryFrom)}"` : ""} ${ctx.country ? `data-country="${esc(ctx.country)}"` : ""} ${ctx.deptoFrom ? `data-depto-from="${esc(ctx.deptoFrom)}"` : ""}>
      <input type="hidden" name="${name}" value="${esc(v)}">
      <button type="button" class="eco-pick-btn" aria-haspopup="listbox" ${label ? `aria-label="${esc(label)}"` : ""}><span class="eco-pick-val">${pickDisplay(kind, multi ? value || [] : value, multi, ctx)}</span><svg class="eci sm" aria-hidden="true"><use href="#e-chev"/></svg></button></div>`;
  }
  function pickCtx(el) {
    const form = el.closest("form"), ctx = {};
    if (el.dataset.empty) ctx.empty = el.dataset.empty;
    if (el.dataset.country) ctx.country = el.dataset.country;
    if (el.dataset.countryFrom) { const f = form && form.elements[el.dataset.countryFrom]; if (f) ctx.country = f.value; }
    if (el.dataset.deptoFrom) { const f = form && form.elements[el.dataset.deptoFrom]; ctx.depto = f ? f.value : ""; }
    return ctx;
  }
  function pickValue(el) { const h = el.querySelector("input[type=hidden]"); return el.dataset.multi === "1" ? JSON.parse(h.value || "[]") : h.value; }
  function pickSet(el, value) {
    const h = el.querySelector("input[type=hidden]");
    h.value = el.dataset.multi === "1" ? JSON.stringify(value) : value;
    el.querySelector(".eco-pick-val").innerHTML = pickDisplay(el.dataset.kind, value, el.dataset.multi === "1", pickCtx(el));
    h.dispatchEvent(new Event("change", { bubbles: true }));
  }
  let POP = null;
  function closePick() { if (POP) { POP.el.remove(); POP = null; } }
  function openPick(el) {
    closePick();
    const kind = el.dataset.kind, multi = el.dataset.multi === "1", canAdd = !!LIST_KIND[kind];
    const host = el.closest("dialog") || document.body;
    const pop = document.createElement("div");
    pop.className = "eco-pop";
    pop.innerHTML = `<label class="eco-pop-q">${ic("search")}<input type="search" placeholder="Buscar…" aria-label="Buscar" autocomplete="off"></label><ul role="listbox"></ul>
      ${kind === "muni" || kind === "depto" ? `<p class="eco-pop-foot">DIVIPOLA · DANE</p>` : kind === "license" ? `<p class="eco-pop-foot">Licencias que aceptan GBIF y el SiB Colombia</p>` : kind === "habitat" ? `<p class="eco-pop-foot">Clasificación de hábitats de la UICN, nivel 1</p>` : canAdd ? `<p class="eco-pop-foot">Lista del equipo: lo que agregue aquí queda disponible en todas las campañas</p>` : ""}`;
    host.appendChild(pop);
    const r = el.getBoundingClientRect();
    const below = window.innerHeight - r.bottom > 340 || r.top < 340;
    Object.assign(pop.style, { left: `${Math.max(8, Math.min(r.left, window.innerWidth - Math.max(r.width, 320) - 8))}px`, width: `${Math.max(r.width, 320)}px` });
    if (below) pop.style.top = `${r.bottom + 4}px`; else pop.style.bottom = `${window.innerHeight - r.top + 4}px`;
    POP = { el: pop, pick: el, i: 0, items: [] };
    const q = pop.querySelector("input"), ul = pop.querySelector("ul");
    const norm = (t) => String(t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
    const draw = () => {
      const nq = norm(q.value.trim()), cur = pickValue(el);
      let items = pickOptions(kind, pickCtx(el)).filter((o) => !nq || norm(o.text).includes(nq));
      if (multi) items = items.filter((o) => !cur.includes(o.v));
      const exact = items.some((o) => norm(o.v) === nq);
      if (canAdd && q.value.trim() && !exact) items.push({ add: q.value.trim().replace(/\s+/g, " "), html: `${ic("plus")}<span>Agregar «${esc(q.value.trim())}» a la lista</span>` });
      POP.items = items.slice(0, 400); POP.i = Math.min(POP.i, Math.max(0, POP.items.length - 1));
      let g = null;
      ul.innerHTML = POP.items.map((o, i) => { const head = o.group && o.group !== g ? `<li class="eco-pop-g" role="presentation">${esc(g = o.group)}</li>` : ""; return `${head}<li role="option" data-i="${i}" class="${i === POP.i ? "on" : ""} ${!multi && o.v === cur ? "sel" : ""}" aria-selected="${!multi && o.v === cur}">${o.html}${o.side ? `<small class="eco-pick-side">${esc(o.side)}</small>` : ""}</li>`; }).join("") || `<li class="eco-pop-empty">Sin resultados${canAdd ? "" : ". Revise la escritura."}</li>`;
      const on = ul.querySelector("li.on"); if (on) on.scrollIntoView({ block: "nearest" });
    };
    const choose = async (o) => {
      if (!o) return;
      let v = o.v;
      if (o.add) {
        try { const r2 = await post("/api/eco/catalogs/add", { tipo: kind, nombre: o.add }); v = r2.valor; if (!CAT[kind].includes(v)) CAT[kind].push(v); }
        catch (e) { toast(e.message, true); return; }
      }
      if (multi) { pickSet(el, [...pickValue(el), v]); q.value = ""; draw(); q.focus(); }
      else { pickSet(el, v); closePick(); el.querySelector(".eco-pick-btn").focus(); }
    };
    q.addEventListener("input", () => { POP.i = 0; draw(); });
    q.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); POP.i = Math.min(POP.items.length - 1, POP.i + 1); draw(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); POP.i = Math.max(0, POP.i - 1); draw(); }
      else if (e.key === "Enter") { e.preventDefault(); choose(POP.items[POP.i]); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePick(); el.querySelector(".eco-pick-btn").focus(); }
      else if (e.key === "Tab") closePick();
    });
    ul.addEventListener("mousedown", (e) => { const li = e.target.closest("li[data-i]"); if (li) { e.preventDefault(); choose(POP.items[+li.dataset.i]); } });
    const cur = pickValue(el);
    if (!multi) { const idx = pickOptions(kind, pickCtx(el)).findIndex((o) => o.v === cur); POP.i = Math.max(0, idx); }
    draw(); q.focus();
  }
  document.addEventListener("mousedown", (e) => { if (POP && !POP.el.contains(e.target) && !e.target.closest(".eco-pick")) closePick(); });
  // al desplazar la página la lista se cierra (está anclada a la ventana, no al campo)
  document.addEventListener("scroll", (e) => { if (POP && !POP.el.contains(e.target)) closePick(); }, true);
  window.addEventListener("resize", () => closePick());
  document.addEventListener("click", (e) => {
    const un = e.target.closest("[data-unpick]");
    if (un) { e.preventDefault(); e.stopPropagation(); const el = un.closest(".eco-pick"); pickSet(el, pickValue(el).filter((x) => x !== un.dataset.unpick)); return; }
    const b = e.target.closest(".eco-pick-btn");
    if (b) { e.preventDefault(); const el = b.closest(".eco-pick"); if (POP && POP.pick === el) closePick(); else openPick(el); }
  }, true);
  // dependencias: el país ordena las zonas horarias; el departamento filtra los municipios
  document.addEventListener("change", (e) => {
    const h = e.target; if (!h.matches || !h.matches(".eco-pick input[type=hidden]")) return;
    const form = h.closest("form"); if (!form) return;
    form.querySelectorAll(`.eco-pick[data-depto-from="${h.name}"]`).forEach((m) => { const v = pickValue(m); if (v && !pickOptions("muni", pickCtx(m)).some((o) => o.v === v)) pickSet(m, ""); });
    form.querySelectorAll(`.eco-pick[data-country-from="${h.name}"]`).forEach((m) => {
      const z = pickOptions("tz", pickCtx(m)).filter((o) => o.paises && o.paises.includes(h.value)), cur = pickValue(m);
      // país con una sola zona: se completa sola (si la actual no es de ese país)
      if (z.length === 1 && !z.some((o) => o.v === cur)) pickSet(m, z[0].v);
    });
  });

  // datos de la campaña: se completan una vez y se reutilizan en el informe y en las entregas
  const CAMP_FIELDS = [["nombre", "Nombre de la campaña", "", "text", true], ["proyecto_red", "Proyecto o red de monitoreo", "", "pick:redes"],
    ["institucion", "Institución", "", "pick:instituciones"], ["sigla_institucion", "Sigla de la institución", "MINEROS"],
    ["nit_institucion", "NIT de la institución", "890.000.000-0"], ["responsables_campo", "Responsables de campo", "", "picks:responsables"],
    ["pais", "País", "", "pick:country"], ["zona_horaria", "Zona horaria", "", "pick:tz"],
    ["licencia", "Licencia de los datos", "", "pick:license"], ["metodologia", "Protocolo de muestreo", "", "pick:protocol"],
    ["descripcion", "Objetivo", "", "area"], ["periodo_inicio", "Periodo declarado · inicio (opcional)", "", "date"], ["periodo_fin", "Periodo declarado · fin (opcional)", "", "date"]];
  // campo de lista estándar dentro de un formulario: pick:<lista> (uno) o picks:<lista> (varios)
  const isPick = (type) => /^picks?:/.test(type || "");
  function pickField(k, label, type, v, cur, wide = false) {
    const kind = type.split(":")[1], multi = type.startsWith("picks:");
    // un valor anterior escrito con otras mayúsculas, tildes o espacios se muestra como el de la lista
    const nz = (t) => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\s+/g, " ").trim().toLowerCase();
    const canon = (x) => { if (typeof x !== "string" || !x) return x; const o = pickOptions(kind).find((op) => nz(op.v) === nz(x)); return o ? o.v : x; };
    v = multi ? (v || []).map(canon) : canon(v);
    const projCountry = (E.proj && E.proj.proyecto.pais) || (E.a && E.a.proyecto.pais) || "CO";
    const ctx = kind === "tz" ? (cur.__dep ? { country: projCountry, empty: "La de la campaña" } : { countryFrom: "pais", country: projCountry }) : kind === "muni" ? { deptoFrom: "departamento" } : {};
    let hint = "";
    if (kind === "tz" && cur.zona_horaria_predeterminada && k === "zona_horaria" && !cur.__dep) hint = `<small class="muted">Predeterminada para Colombia; cámbiela si el muestreo fue en otra zona.</small>`;
    if (kind === "license") { const l = (CAT && CAT.licencias || []).find((x) => x.valor === v); if (l) hint = `<small class="muted"><a href="${esc(l.url)}" target="_blank" rel="noopener">Texto de la licencia</a></small>`; }
    if (kind === "country" && v) hint = `<small class="muted">Código ISO 3166‑1: <code>${esc(v)}</code></small>`;
    return `<div class="eco-field${wide || multi ? " wide" : ""}"><span class="eco-flabel">${label}</span>${pickHTML(k, kind, v, { multi, ctx, label })}${hint}</div>`;
  }
  function pickRead(el, type) {
    const kind = type.split(":")[1];
    if (type.startsWith("picks:")) { try { return JSON.parse(el.value || "[]"); } catch (e) { return []; } }
    if (kind === "bait" && (el.value === "true" || el.value === "false")) return el.value === "true";
    return el.value || (kind === "tz" ? null : "");
  }
  function campFormHTML(fields, cur, id = "ecoCampForm") {
    const field = ([k, label, ph = "", type = "text", req]) => {
      const v = cur[k];
      if (type === "area") return `<label class="wide">${label}<textarea name="${k}" rows="2" placeholder="${esc(ph)}">${esc(v || "")}</textarea></label>`;
      if (type === "list") return `<label>${label}<input name="${k}" value="${esc((v || []).join("; "))}" placeholder="${esc(ph)}"></label>`;
      if (isPick(type)) return pickField(k, label, type, v, cur);
      return `<label>${label}<input name="${k}" type="${type}" value="${esc(type === "date" ? String(v || "").slice(0, 10) : v || "")}" placeholder="${esc(ph)}" ${req ? "required" : ""}></label>`;
    };
    return `<form id="${id}" class="eco-campform">${fields.map(field).join("")}
      <p class="eco-err wide" id="${id}Err" hidden></p><div class="eco-row end wide"><button type="submit" class="eb primary">Guardar</button></div></form>`;
  }
  function readCampForm(form, fields) {
    const vals = {};
    fields.forEach(([k, , , type]) => { const el = form.elements[k]; if (!el) return; vals[k] = isPick(type) ? pickRead(el, type) : type === "list" ? el.value.split(";").map((x) => x.trim()).filter(Boolean) : el.value.trim() || (["date", "tz"].includes(type) ? null : ""); });
    return vals;
  }
  function bindCampForm() {
    const f = $("ecoCampForm"); if (!f) return;
    bindPickHints(f);
    const shown = E.proj ? E.proj.proyecto : null;
    f.onsubmit = async (ev) => {
      ev.preventDefault();
      try {
        await post("/api/eco/entity", { tipo: "proyecto", seen: shown, valores: readCampForm(f, CAMP_FIELDS) });
        toast("Datos de la campaña guardados. La versión anterior quedó respaldada.");
        if (window.craixCampaign) window.craixCampaign.reload();
        E.a = null; E.proj = null; load();
      } catch (e) { $("ecoCampFormErr").textContent = e.message; $("ecoCampFormErr").hidden = false; }
    };
  }
  // las notas bajo país y licencia se actualizan al elegir
  function bindPickHints(form) {
    form.addEventListener("change", (e) => {
      const h = e.target; if (!h.matches || !h.matches(".eco-pick input[type=hidden]")) return;
      const box = h.closest(".eco-field"); if (!box) return;
      let sm = box.querySelector(":scope > small"); const kind = h.closest(".eco-pick").dataset.kind;
      let html = "";
      if (kind === "country" && h.value) html = `Código ISO 3166‑1: <code>${esc(h.value)}</code>`;
      if (kind === "license") { const l = (CAT.licencias || []).find((x) => x.valor === h.value); if (l) html = `<a href="${esc(l.url)}" target="_blank" rel="noopener">Texto de la licencia</a>`; }
      if (kind === "country" || kind === "tz") tzCheck(form);
      if (kind === "tz") return;
      if (!html) return;
      if (!sm) { sm = document.createElement("small"); sm.className = "muted"; box.appendChild(sm); }
      sm.innerHTML = html;
    });
  }
  // la zona horaria elegida debe ser una de las del país; si no, se avisa (no se cambia sola si el país tiene varias)
  function tzCheck(form) {
    const tz = form.querySelector('.eco-pick[data-kind="tz"][data-country-from]'); if (!tz) return;
    const box = tz.closest(".eco-field"), cc = pickCtx(tz).country, v = pickValue(tz);
    let sm = box.querySelector(":scope > small");
    if (!sm) { sm = document.createElement("small"); box.appendChild(sm); }
    const zones = (CAT.zonas || []).filter((z) => z.paises.includes(cc));
    if (v && cc && zones.length && !zones.some((z) => z.zona === v)) {
      sm.className = "eco-warn-txt"; sm.textContent = `${v} no es una zona de ${regionName(cc)}: elija una de sus ${zones.length} zonas (aparecen primero en la lista).`;
    } else { sm.className = "muted"; sm.textContent = v && cc ? `Hora local de ${regionName(cc)}.` : ""; }
  }
  const offsetTxt = (sec) => {
    const v = Number(sec || 0); if (!v) return "Sin corrección";
    const a = Math.abs(v), d = Math.floor(a / 86400), h = Math.floor((a % 86400) / 3600), m = Math.floor((a % 3600) / 60), s = a % 60;
    return `${v > 0 ? "+" : "−"}${[d && `${nf(d)} d`, h && `${h} h`, m && `${m} min`, s && `${s} s`].filter(Boolean).join(" ")}`;
  };
  // +H:MM, y los segundos solo si los hay: así volver a guardar no los pierde
  const offsetVal = (sec) => { const v = Number(sec || 0), a = Math.abs(v); return v ? `${v < 0 ? "-" : "+"}${Math.floor(a / 3600)}:${String(Math.floor((a % 3600) / 60)).padStart(2, "0")}${a % 60 ? `:${String(a % 60).padStart(2, "0")}` : ""}` : ""; };
  function sheetHTML() {
    const p = E.proj, pr = p.proyecto, per = E.a ? E.a.periodos : null;
    const hist = (p.historial || []).slice(-15).reverse();
    return `
      ${card("Campaña", `<p class="muted small">Identificador permanente <code>${esc(pr.id)}</code> · carpeta «${esc(pr.nombre_carpeta || "")}». El nombre se puede cambiar sin renombrar la carpeta en disco.</p>${campFormHTML(CAMP_FIELDS, pr)}`)}
      ${per ? card("Periodos de la campaña", `
        <div class="eco-periods in">
          <div><span>Observado en archivos</span><b>${periodText(per.observado.inicio, per.observado.fin)}</b><small>Primera y última captura${per.observado.estimado ? " · incluye fechas estimadas" : ""}</small></div>
          <div><span>Operativo de las cámaras</span><b>${per.operativo.filter((o) => o.completo).length} de ${per.operativo.length} con fechas</b><small>Instalación y retiro escritos por una persona; se usan para días‑trampa</small></div>
          <div><span>Declarado</span><b>${pr.periodo_inicio ? periodText(pr.periodo_inicio, pr.periodo_fin) : "No declarado"}</b><small>Opcional · se edita arriba</small></div>
        </div>
        ${details("Periodo observado por cámara", table(["Cámara", "Primera captura", "Última captura", "Archivos", ""], per.observado.por_camara.map((c) => [esc(c.camara), esc(fdate(c.inicio, true)), esc(fdate(c.fin, true)), nf(c.archivos), c.estimado ? chip("Fecha estimada", "warn") : c.fechas_estimadas ? chip(`${c.fechas_estimadas} estimadas`, "soft") : ""])) + `<p class="eco-note">${ic("info")}Una fecha estimada sale de la fecha de modificación del archivo, no de los metadatos de la cámara.</p>`)}
        <h4>Periodo operativo por cámara</h4>
        ${table(["Cámara", "Sitio", "Instalación", "Retiro", "Corrección de hora", "Fallas", ""], per.operativo.flatMap((o) => (o.instalaciones.length ? o.instalaciones : [{}]).map((d, i) => [i ? "" : `<b>${esc(o.camara)}</b>`, esc(d.estacion || "—"), d.instalacion ? esc(fdate(d.instalacion, true)) : chip("Falta", "warn"), d.retiro ? esc(fdate(d.retiro, true)) : chip("Falta", "warn"), esc(offsetTxt(d.desfase_s)), p.fallas.filter((f) => f.despliegue_id === d.despliegue_id).map((f) => btn(`${f.inicio ? fdate(f.inicio) : "sin inicio"} → ${f.fin ? fdate(f.fin) : "sin fin"}`, `data-edit="fallas" data-id="${esc(f.id)}"`, "link")).join("<br>") || "0",
            d.despliegue_id ? `${btn(d.instalacion && d.retiro ? "Editar" : "Completar", `data-edit="despliegues" data-id="${esc(d.despliegue_id)}"`, "link")} ${btn("+ Falla", `data-edit="fallas" data-dep="${esc(d.despliegue_id)}"`, "link")}` : ""])))}
        <div class="eco-row">${btn("Completar fechas en tabla", 'data-locfill="fechas"', "outline", "cal")}${btn("Corregir la hora", 'data-task="reloj0"', "outline", "clock")}</div>
        <p class="eco-note">${ic("info")}Una cámara puede estar operativa varios días antes de su primera foto: por eso crAIX no deduce estas fechas de los archivos. Si el reloj de una cámara estaba mal, use «Corregir la hora»: se conserva la hora original y los análisis usan la corregida.</p>`) : ""}
      ${card("Sitios (estaciones)", table(["Sitio", "Localidad", "Coordenadas", "Origen", ""], p.estaciones.map((s) => { const g = p.georreferencias.filter((x) => x.estacion_id === s.id && x.estado === "confirmada").pop(); return [esc(s.nombre), esc([s.localidad, s.municipio, s.departamento].filter(Boolean).join(", ") || "—"), g ? fpair(g.lat, g.lon) : chip("Sin coordenadas", "warn"), g ? esc(SRC[g.fuente] || g.fuente || "") : "", btn("Editar", `data-edit="estaciones" data-id="${esc(s.id)}"`, "link")]; })) +
        `<div class="eco-row">${btn("Completar ubicaciones", 'data-locfill="ubicar"', "outline", "pin")}${btn("Agregar sitio", 'data-edit="estaciones"', "ghost", "plus")}</div>`)}
      ${card("Cámaras", `<div class="eco-row wrap">${p.equipos.map((e) => btn(esc(e.nombre) + (e.marca ? ` · ${esc(e.marca)}` : ""), `data-edit="equipos" data-id="${esc(e.id)}"`, "ghost", "cam")).join("")}</div>
        ${p.campanas.length ? `<p class="muted small">Subperiodos definidos antes: ${p.campanas.map((c) => btn(esc(c.nombre || c.id), `data-edit="campanas" data-id="${esc(c.id)}"`, "link")).join(" · ")}</p>` : ""}`)}
      ${details("Historial de cambios", hist.length ? `<ul class="eco-chlog">${hist.map((h) => `<li><span>${esc(fdate(h.fecha, true))}</span><b>${esc(h.autor || "—")}</b><span>${esc(h.cambio)}</span></li>`).join("")}</ul>` : `<p class="muted">Sin cambios registrados.</p>`, `${pl((p.historial || []).length, "cambio", "cambios")}`)}
      ${details("Copias de seguridad", `<div class="eco-row wrap">${(E.backups || []).slice(0, 8).map((b) => { const m = b.match(/(\d{8})_(\d{6})/); const d = m ? `${m[1].slice(0, 4)}-${m[1].slice(4, 6)}-${m[1].slice(6, 8)}T${m[2].slice(0, 2)}:${m[2].slice(2, 4)}` : b; return btn(esc(fdate(d, true)), `data-restore="${esc(b)}"`, "ghost", "clock"); }).join("") || '<span class="muted">Aún no hay copias.</span>'}</div><p class="eco-note">${ic("info")}Cada cambio guarda la versión anterior; restaurar también es reversible.</p>`)}`;
  }

  // ------------------------------------------------------------------ formularios
  const FIELDS = {
    proyecto: [["nombre", "Nombre de la campaña"], ["proyecto_red", "Proyecto o red de monitoreo", "", "pick:redes"], ["institucion", "Institución", "", "pick:instituciones"], ["sigla_institucion", "Sigla de la institución"], ["nit_institucion", "NIT de la institución"], ["pais", "País", "", "pick:country"], ["zona_horaria", "Zona horaria", "", "pick:tz"],
      ["responsables_campo", "Responsables de campo", "", "picks:responsables"], ["licencia", "Licencia de los datos", "", "pick:license"], ["metodologia", "Protocolo de muestreo", "", "pick:protocol"], ["descripcion", "Objetivo", "", "area"]],
    estaciones: [["nombre", "Nombre"], ["departamento", "Departamento", "", "pick:depto"], ["municipio", "Municipio", "", "pick:muni"], ["localidad", "Localidad o vereda"], ["integrar_pareadas", "Integrar cámaras pareadas en un mismo encuentro", "", "bool"], ["notas", "Notas", "", "area"]],
    campanas: [["nombre", "Nombre"], ["inicio", "Inicio", "", "date"], ["fin", "Fin", "", "date"], ["protocolo", "Protocolo", "", "area"]],
    equipos: [["nombre", "Nombre"], ["marca", "Marca", "", "pick:brand"], ["modelo", "Modelo"], ["serie", "Serie"], ["notas", "Notas", "", "area"]],
    despliegues: [["equipo_id", "Cámara", "", "equipo"], ["estacion_id", "Sitio (estación)", "", "estacion"], ["instalacion", "Instalación", "", "datetime"], ["retiro", "Retiro", "", "datetime"], ["campana_id", "Campaña", "", "campana"],
      ["zona_horaria", "Zona horaria", "", "pick:tz"], ["offset_reloj_s", "Corrección de la hora de la cámara", "", "offset"], ["altura_m", "Altura (m)", "", "number"],
      ["orientacion_grados", "Orientación (°)", "", "number"], ["cebo", "Cebo o atrayente", "", "pick:bait"], ["habitat", "Hábitat", "", "pick:habitat"], ["horario_activo", "Horario de actividad configurado"], ["configuracion", "Configuración de la cámara", "", "area"], ["observaciones", "Observaciones", "", "area"]],
    fallas: [["despliegue_id", "Despliegue", "", "despliegue"], ["inicio", "Inicio", "", "datetime"], ["fin", "Fin", "", "datetime"], ["tipo", "Causa de la falla", "", "pick:failure"], ["nota", "Nota", "", "area"]],
  };
  // en un sitio con coordenadas se ofrece sugerir el municipio (cabecera más cercana, DIVIPOLA)
  function muniSuggestHTML(st) {
    if (!st.id || !E.proj) return "";
    const g = E.proj.georreferencias.filter((x) => x.estacion_id === st.id && x.estado === "confirmada").pop();
    if (!g) return "";
    return `<p class="eco-note wide">${ic("pin")}<span>Este sitio tiene coordenadas.</span> <button type="button" class="eb link" id="ecoMuniSug" data-lat="${g.lat}" data-lon="${g.lon}">Sugerir departamento y municipio</button></p>`;
  }
  const TITLES = { proyecto: "campaña", estaciones: "sitio", campanas: "subperiodo", equipos: "cámara", despliegues: "instalación", fallas: "falla" };
  async function editEntity(kind, id, preset = {}) {
    if (!E.proj) { const pj = await post("/api/eco/project"); E.proj = pj.proyecto; E.backups = pj.respaldos; }
    const p = E.proj;
    await cats();
    const cur0 = kind === "proyecto" ? p.proyecto : (p[kind].find((x) => x.id === id) || { ...preset });
    const cur = kind === "despliegues" ? { ...cur0, __dep: true } : cur0;
    const opt = (list, lab, v) => `<option value="">—</option>` + list.map((x) => `<option value="${esc(x.id)}" ${x.id === v ? "selected" : ""}>${esc(lab(x))}</option>`).join("");
    const input = ([k, label, ph = "", type = "text"]) => {
      const v = cur[k];
      if (type === "bool") return `<label class="chk"><input type="checkbox" name="${k}" ${v ? "checked" : ""}> ${label}</label>`;
      if (type === "area") return `<label class="wide">${label}<textarea name="${k}" rows="2">${esc(v || "")}</textarea></label>`;
      if (type === "list") return `<label class="wide">${label}<input name="${k}" value="${esc((v || []).join("; "))}"></label>`;
      if (isPick(type)) return pickField(k, label, type, v, cur);
      if (type === "equipo") return `<label>${label}<select name="${k}">${opt(p.equipos, (e) => e.nombre, v)}</select></label>`;
      if (type === "estacion") return `<label>${label}<select name="${k}">${opt(p.estaciones, (s) => s.nombre || s.id, v)}</select></label>`;
      if (type === "campana") return `<label>${label}<select name="${k}">${opt(p.campanas, (c) => c.nombre || c.id, v)}</select></label>`;
      if (type === "offset") {
        return `<fieldset class="wide eco-offset"><legend>${label}</legend>
          <div class="eco-2"><label>Desfase (horas:minutos)<input name="${k}" value="${offsetVal(v)}" placeholder="+1:30 · vacío = sin corrección"></label>
          <p class="muted small">Se suma a la hora que grabó la cámara. crAIX conserva la hora original y usa la corregida en los análisis.</p></div>
          <details class="eco-det mini"><summary><span>Calcularlo con una foto de referencia</span></summary><div class="eco-det-b eco-2">
            <label>La cámara marcaba<input type="datetime-local" data-off="cam"></label><label>La hora real era<input type="datetime-local" data-off="real"></label></div></details></fieldset>`;
      }
      if (type === "despliegue") return `<label>${label}<select name="${k}">${opt(p.despliegues, (d) => `${(p.equipos.find((e) => e.id === d.equipo_id) || {}).nombre || d.id} · ${(p.estaciones.find((s) => s.id === d.estacion_id) || {}).nombre || "sin estación"}`, v)}</select></label>`;
      const t = type === "datetime" ? "datetime-local" : type;
      const val = type === "datetime" && v ? String(v).replace(" ", "T").slice(0, 16) : (v ?? "");
      return `<label>${label}<input type="${t}" name="${k}" placeholder="${esc(ph)}" value="${esc(val)}" ${type === "number" ? 'step="any"' : ""}></label>`;
    };
    $("ecoEditTitle").textContent = `${id || kind === "proyecto" ? "Editar" : "Agregar"} ${TITLES[kind]}`;
    $("ecoEditForm").innerHTML = (kind === "estaciones" ? muniSuggestHTML(cur) : "") + FIELDS[kind].filter((f) => f[3] !== "campana" || p.campanas.length).map(input).join("") +
      `<p class="eco-err wide" id="ecoEditErr" hidden></p><div class="eco-row end wide">${id && kind !== "proyecto" ? btn("Eliminar", 'id="ecoDel"', "danger") : ""}${btn("Cancelar", "data-close")}<button type="submit" class="eb primary">Guardar</button></div>`;
    $("ecoEditForm").onsubmit = async (ev) => {
      ev.preventDefault();
      const vals = { ...(id ? { id } : {}) };
      FIELDS[kind].forEach(([k, , , type]) => {
        const el = $("ecoEditForm").elements[k]; if (!el) return;
        if (isPick(type)) vals[k] = pickRead(el, type);
        else if (type === "bool") vals[k] = el.checked;
        else if (type === "list") vals[k] = el.value.split(";").map((s) => s.trim()).filter(Boolean);
        else if (type === "number") vals[k] = el.value === "" ? null : Number(el.value);
        else if (type === "offset") { const m = el.value.trim().replace("−", "-").match(/^([+-]?)(\d{1,6})(?::(\d{1,2}))?(?::(\d{1,2}))?$/); vals[k] = !el.value.trim() ? 0 : m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 3600 + Number(m[3] || 0) * 60 + Number(m[4] || 0)) : NaN; }
        else if (type === "datetime") vals[k] = el.value ? el.value.replace("T", " ") : null;
        else vals[k] = el.value === "" ? (["equipo", "estacion", "campana", "despliegue", "tz"].includes(type) ? null : "") : el.value;
      });
      if (Number.isNaN(vals.offset_reloj_s)) { $("ecoEditErr").textContent = "Escriba el desfase como +H:MM o -H:MM (por ejemplo +1:30)."; $("ecoEditErr").hidden = false; return; }
      try { await post("/api/eco/entity", { tipo: kind, valores: vals, seen: id || kind === "proyecto" ? cur0 : null }); $("ecoEditDlg").close(); toast("Guardado. La versión anterior quedó respaldada."); E.a = null; E.proj = null; await load(); }
      catch (e) { $("ecoEditErr").textContent = e.message; $("ecoEditErr").hidden = false; }
    };
    const del = $("ecoDel");
    if (del) del.onclick = async () => {
      if (!confirm("¿Eliminar este registro? La versión anterior queda respaldada.")) return;
      try { await post("/api/eco/entity/delete", { tipo: kind, id, seen: cur0 }); $("ecoEditDlg").close(); E.a = null; E.proj = null; await load(); }
      catch (e) { $("ecoEditErr").textContent = e.message; $("ecoEditErr").hidden = false; }
    };
    // desfase calculado con una foto de referencia: hora real − hora de la cámara
    $("ecoEditForm").querySelectorAll("[data-off]").forEach((x) => x.addEventListener("change", () => {
      const cam = $("ecoEditForm").querySelector('[data-off="cam"]').value, real = $("ecoEditForm").querySelector('[data-off="real"]').value;
      if (!cam || !real) return;
      $("ecoEditForm").elements.offset_reloj_s.value = offsetVal(clockGap(cam, real));
    }));
    bindPickHints($("ecoEditForm"));
    const sug = $("ecoMuniSug");
    if (sug) sug.onclick = async () => {
      try {
        const r = await post("/api/eco/municipality", { valores: { lat: Number(sug.dataset.lat), lon: Number(sug.dataset.lon) } });
        const m = r.municipio; if (!m) return;
        const f = $("ecoEditForm");
        pickSet(f.querySelector('.eco-pick[data-kind="depto"]'), m.departamento);
        pickSet(f.querySelector('.eco-pick[data-kind="muni"]'), m.nombre);
        sug.closest(".eco-note").innerHTML = `${ic("info")}Sugerido: <b>${esc(m.nombre)}, ${esc(m.departamento)}</b> (cabecera a ${nf(m.distancia_km)} km). Revíselo: los límites municipales no se calculan por distancia.`;
      } catch (e) { toast(e.message, true); }
    };
    $("ecoEditDlg").showModal();
    const first = $("ecoEditForm").querySelector("input,select,textarea"); if (first) first.focus();
  }
  async function deploymentsDialog(onlyMissing = false, equipo = null) {
    if (!E.proj) { const pj = await post("/api/eco/project"); E.proj = pj.proyecto; }
    const p = E.proj, pend = new Map((E.a.esfuerzo.pendientes || []).map((x) => [x.despliegue_id, x.faltan]));
    const list = p.despliegues.filter((d) => (!onlyMissing || pend.has(d.id)) && (!equipo || d.equipo_id === equipo));
    const eq = (id) => (p.equipos.find((e) => e.id === id) || {}).nombre || id, st = (id) => (p.estaciones.find((s) => s.id === id) || {}).nombre || "Sin estación";
    $("ecoRecTitle").textContent = onlyMissing ? "Despliegues por completar" : `Despliegues de ${eq(equipo)}`;
    $("ecoRecBody").innerHTML = `<ul class="eco-tasks">${list.map((d) => `<li class="eco-task ${pend.has(d.id) ? "pend" : ""}"><span class="et-ic">${ic("cam")}</span><div><b>${esc(eq(d.equipo_id))} · ${esc(st(d.estacion_id))}</b><span>${pend.has(d.id) ? `Falta: ${esc(pend.get(d.id).join(", "))}` : `${esc(fdate(d.instalacion, true))} → ${esc(fdate(d.retiro, true))}`}</span></div>${btn(pend.has(d.id) ? "Completar" : "Editar", `data-edit="despliegues" data-id="${esc(d.id)}"`, pend.has(d.id) ? "pend" : "outline")}</li>`).join("") || "<li class='muted'>Nada pendiente.</li>"}</ul>
      ${equipo ? btn("Mover esta cámara a otra estación", `data-move="${esc(equipo)}"`, "ghost", "pin") : ""}`;
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
  }
  function sourcesDialog() {
    const f = E.a.fuentes;
    const row = (icon, t, st, txt, act = "") => `<li class="eco-task"><span class="et-ic">${ic(icon)}</span><div><b>${t}</b><span>${txt}</span></div>${chip(st[0], st[1])}${act}</li>`;
    const ok = (k) => ["disponible", "instalada", "configurada"].includes(f[k].estado);
    $("ecoRecTitle").textContent = "Fuentes de nombres y conservación";
    $("ecoRecBody").innerHTML = `<ul class="eco-tasks">
      ${row("file", "Nombres (GBIF)", ["Disponible", "ok"], "Resuelve nombres científicos; solo envía el nombre.")}
      ${row("pin", "Lista Colombia (MADS)", ok("mads") ? [`Instalada${f.mads.version ? ` · v${esc(f.mads.version)}` : ""}`, "ok"] : ["Pendiente", "warn"], "Lista oficial de especies amenazadas, Resolución 0126 de 2024.", `<span class="eco-row">${btn("Descargar del SiB", 'data-mads="dl"', "outline", "download")}<label class="eb ghost eco-file">${ic("upload")}Cargar archivo<input type="file" id="ecoMadsFile" accept=".zip" hidden></label></span>`)}
</ul>
      <div class="eco-row end">${btn("Consultar ahora", 'data-refresh="1"', "primary", "refresh")}</div>
      <p class="eco-note">${ic("info")}Sin fuente configurada, el estado aparece como «Sin consultar»: nunca como cero especies amenazadas ni como LC.</p>`;
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
    const mf = $("ecoMadsFile"); if (mf) mf.onchange = async (ev) => { const file = ev.target.files[0]; if (!file) return; try { const r = await post("/api/eco/sources/mads", { archivo_b64: await readB64(file), nombre: file.name }); toast(`Lista instalada: ${r.taxones} especies.`); E.a = null; await load(); sourcesDialog(); } catch (e) { toast(e.message, true); } };
  }
  async function refreshSources() {
    try {
      await post("/api/eco/sources/refresh");
      toast("Consultando fuentes en segundo plano…");
      const poll = async () => { const s = await post("/api/eco/sources/status"); const j = s.trabajo || {}; if (j.estado === "en curso") return setTimeout(poll, 1500); toast(j.estado === "error" ? `La consulta falló: ${j.error}` : "Fuentes consultadas.", j.estado === "error"); E.a = null; load(); };
      setTimeout(poll, 1200);
    } catch (e) { toast(e.message, true); }
  }
  function policyDialog() {
    const pol = E.a.episodios.politica;
    $("ecoEditTitle").textContent = "Criterio de agrupación de encuentros";
    $("ecoEditForm").innerHTML = `
      <label>Tiempo entre registros (min)<input type="number" name="umbral_min" min="1" value="${pol.umbral_min}"></label>
      <label>Cómo se mide<select name="modo"><option value="encadenado" ${pol.modo === "encadenado" ? "selected" : ""}>Desde el fin del encuentro en curso (encadenado)</option><option value="anclado" ${pol.modo === "anclado" ? "selected" : ""}>Desde el primer registro (anclado)</option></select></label>
      <label class="chk wide"><input type="checkbox" name="integrar_pareadas" ${pol.integrar_pareadas ? "checked" : ""}> Integrar cámaras pareadas de una misma estación</label>
      <p class="eco-note wide">${ic("info")}Se guarda como versión ${pol.version + 1} del criterio. Los reportes ya emitidos conservan el criterio con que se hicieron.</p>
      <div class="eco-row end wide">${btn("Cancelar", "data-close")}<button type="submit" class="eb primary">Guardar criterio</button></div>`;
    $("ecoEditForm").onsubmit = async (ev) => {
      ev.preventDefault(); const f = ev.target.elements;
      try { await post("/api/eco/policy", { nombre: "episodio", seen: pol, valores: { umbral_min: Number(f.umbral_min.value), modo: f.modo.value, integrar_pareadas: f.integrar_pareadas.checked } }); $("ecoEditDlg").close(); toast("Criterio guardado como nueva versión."); E.a = null; load(); }
      catch (e) { toast(e.message, true); }
    };
    $("ecoEditDlg").showModal();
  }
  // hora real − hora de la cámara, en segundos. En UTC: si no, el horario de verano del computador movería una hora.
  const clockGap = (cam, real) => Math.round((Date.parse(`${real}Z`) - Date.parse(`${cam}Z`)) / 1000);
  // Corrige el reloj de varias cámaras de una vez, con lo que marcaba y la hora real. Los archivos no cambian.
  function clockDialog(only = []) {
    const per = E.a.periodos, seen = Object.fromEntries(per.observado.por_camara.map((c) => [c.camara, c]));
    const deps = per.operativo.flatMap((o) => o.instalaciones.map((d) => ({ ...d, camara: o.camara, one: o.instalaciones.length === 1 })));
    if (!deps.length) return toast("Aún no hay cámaras en esta campaña.", true);
    $("ecoEditTitle").textContent = "Corregir la hora de las cámaras";
    $("ecoEditForm").innerHTML = `
      <label>La cámara marcaba<input type="datetime-local" step="1" name="cam" required></label>
      <label>La hora real era<input type="datetime-local" step="1" name="real" required></label>
      <p class="muted small wide">Tome la hora de una foto en la que sepa la hora verdadera, por ejemplo la de la instalación.</p>
      <div class="wide eco-clock">${table([`<input type="checkbox" id="ecoClockAll" aria-label="Todas las cámaras">`, "Cámara", "Primera captura", "Quedaría", "Corrección actual"], deps.map((d) => [
        `<input type="checkbox" name="dep" value="${esc(d.despliegue_id)}" aria-label="${esc(d.camara)}" ${only.includes(d.camara) ? "checked" : ""}>`,
        `<b>${esc(d.camara)}</b>${d.one ? "" : `<br><small>${esc(d.estacion || fdate(d.instalacion))}</small>`}`,
        d.one && seen[d.camara] ? esc(fdate(seen[d.camara].inicio, true)) : "—", `<span data-new="${esc(d.despliegue_id)}">—</span>`, esc(offsetTxt(d.desfase_s))]))}</div>
      <p class="eco-note wide">${ic("info")}La hora original se conserva. Reemplaza la corrección que tuviera la cámara; para quitarla, escriba la misma hora en las dos casillas.</p>
      <div class="eco-row end wide">${btn("Cancelar", "data-close")}<button type="submit" class="eb primary" id="ecoClockGo" disabled>Corregir la hora</button></div>`;
    const f = $("ecoEditForm"), boxes = () => [...f.querySelectorAll('[name="dep"]')];
    const draw = () => {
      const cam = f.elements.cam.value, real = f.elements.real.value, gap = cam && real ? clockGap(cam, real) : null, on = boxes().filter((b) => b.checked);
      deps.forEach((d) => {
        const c = seen[d.camara], el = f.querySelector(`[data-new="${d.despliegue_id}"]`), yes = on.some((b) => b.value === d.despliegue_id);
        el.textContent = yes && gap !== null && d.one && c
          ? fdate(new Date(Date.parse(`${c.inicio.slice(0, 19)}Z`) + (gap - d.desfase_s) * 1000).toISOString(), true) : "—";
      });
      $("ecoClockAll").checked = on.length === deps.length;
      $("ecoClockGo").disabled = gap === null || !on.length;
      $("ecoClockGo").textContent = on.length ? `Corregir la hora de ${pl(on.length, "cámara", "cámaras")}` : "Corregir la hora";
    };
    f.oninput = draw;
    $("ecoClockAll").onchange = (e) => { boxes().forEach((b) => { b.checked = e.target.checked; }); draw(); };
    f.onsubmit = async (ev) => {
      ev.preventDefault();
      try {
        const r = await post("/api/eco/clock", { ids: boxes().filter((b) => b.checked).map((b) => b.value), valores: { camara: f.elements.cam.value.replace("T", " "), real: f.elements.real.value.replace("T", " ") } });
        $("ecoEditDlg").close(); toast(`Hora corregida: ${offsetTxt(r.desfase_s)}. La versión anterior quedó respaldada.`); E.a = null; E.proj = null; E.mapData = null; await load();
      } catch (e) { toast(e.message, true); }
    };
    draw();
    $("ecoEditDlg").showModal();
  }
  function occasionDialog() {
    const cr = E.a.historia.criterio;
    $("ecoEditTitle").textContent = "Cuándo cuenta como «no apareció»";
    $("ecoEditForm").innerHTML = `
      <label>Horas mínimas de cámara por día<input type="number" name="horas_minimas" min="0" max="24" step="0.5" required value="${cr.horas_minimas}"></label>
      <label>Días por ocasión<input type="number" name="dias" min="1" max="365" step="1" required value="${cr.dias}"></label>
      <p class="eco-note wide">${ic("info")}Si la cámara funcionó menos tiempo, el día queda sin dato (NA). Con ocasiones de varios días se exige el total: 7 días × 12 h = 84 h.</p>
      <div class="eco-row end wide">${btn("Cancelar", "data-close")}<button type="submit" class="eb primary">Guardar criterio</button></div>`;
    $("ecoEditForm").onsubmit = async (ev) => {
      ev.preventDefault(); const f = ev.target.elements;
      try { await post("/api/eco/policy", { nombre: "ocasion", seen: cr, valores: { horas_minimas: Number(f.horas_minimas.value), dias: Number(f.dias.value) } }); $("ecoEditDlg").close(); toast("Criterio guardado como nueva versión."); E.a = null; load(); }
      catch (e) { toast(e.message, true); }
    };
    $("ecoEditDlg").showModal();
  }
  function mapConfigDialog() {
    const bs = (E.mapData || {}).bases || [];
    const own = ((E.proj || {}).proyecto || {}).capa_propia || {};
    $("ecoRecTitle").textContent = "Mapa base";
    $("ecoRecBody").innerHTML = `<ul class="eco-tasks">${bs.map((b) => `<li class="eco-task"><span class="et-ic">${ic("layers")}</span><div><b>${esc(b.nombre)}${b.proveedor && b.proveedor !== b.nombre ? ` · ${esc(b.proveedor)}` : ""}</b><span>Licencia ${esc(b.licencia)} · imagen: ${esc(b.fecha_imagen)}${b.resolucion_m ? ` · ${nf(b.resolucion_m)} m por píxel` : ""}</span></div>${btn(E.base === b.id ? "En uso" : "Usar", `data-base="${b.id}"`, E.base === b.id ? "ghost" : "outline")}</li>`).join("")}
      <li class="eco-task"><span class="et-ic">${ic("info")}</span><div><b>Sin fondo</b><span>Sin conexión o para no pedir teselas: las cámaras quedan en su posición.</span></div>${btn(E.base === "ninguno" ? "En uso" : "Usar", 'data-base="ninguno"', "outline")}</li></ul>
      <p class="eco-note">${ic("info")}No hay imagen satelital abierta y mundial más nítida que Sentinel‑2 (10 m por píxel): de cerca (escala de 500 m o menos) se ve borrosa. Para ver el detalle del sitio cargue una ortofoto propia.</p>
      ${details("Ortofoto o capa propia (dron, IGAC, servicio de la empresa)", `<form id="ecoOwnForm" class="eco-form1" onsubmit="return false">
          <div class="eco-2"><label>Nombre<input name="nombre" value="${esc(own.nombre || "")}" placeholder="Ortofoto dron 2025"></label>
            <label>Tipo<select name="tipo"><option value="xyz" ${own.tipo !== "wms" ? "selected" : ""}>Teselas XYZ</option><option value="wms" ${own.tipo === "wms" ? "selected" : ""}>WMS</option></select></label></div>
          <label>Dirección del servicio<input name="url" value="${esc(own.url || "")}" placeholder="https://servidor/teselas/{z}/{x}/{y}.png  ·  WMS: https://servidor/wms"></label>
          <div class="eco-2"><label>Capas (solo WMS)<input name="capas" value="${esc(own.capas || "")}" placeholder="ortofoto"></label><label>Zoom máximo<input name="max_zoom" type="number" min="10" max="22" value="${esc(own.max_zoom || 20)}"></label></div>
          <div class="eco-2"><label>Fecha de la imagen<input name="fecha_imagen" value="${esc(own.fecha_imagen || "")}" placeholder="2025"></label><label>Licencia<input name="licencia" value="${esc(own.licencia || "")}" placeholder="Uso interno · CC BY 4.0"></label></div>
          <label>Atribución<input name="atribucion" value="${esc(own.atribucion || "")}" placeholder="© Mineros / IGAC"></label>
          <p class="eco-note">${ic("info")}Use solo servicios que tenga derecho a usar. Al ver el mapa solo se pide el área visible; no se envían archivos ni registros. Una ortofoto de dron suele publicarse como teselas XYZ (por ejemplo con QGIS o un servidor de mapas de la empresa).</p>
          <p class="eco-err" id="ecoOwnErr" hidden></p>
          <div class="eco-row end">${own.url ? btn("Quitar capa", 'data-ownlayer="quitar"') : ""}${btn("Guardar capa", 'data-ownlayer="guardar"', "primary")}</div></form>`, own.url ? chip("Configurada", "ok", "check") : "", !own.url && E.map && baseDef(E.base) && E.map.getZoom() > (baseDef(E.base).max_native_zoom || 99))}`;
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
  }
  // ---------------------------------------------------------------- completar ubicaciones (tabla con pegado)
  // Una fila por cámara, ya con su nombre. Se puede pegar desde Excel Cámara, Este y Norte (CTM12 / Origen
  // Nacional) y, si se tiene la planilla de campo, el sitio, la instalación y el retiro. Cada fila muestra el punto
  // resultante, que también se ve en el mapa de la derecha, antes de guardar.
  const CRS = [["9377", "CTM12 / Origen Nacional (EPSG:9377)", "Este (m)", "Norte (m)", "4930000", "2290000"],
    ["4326", "Latitud y longitud (WGS84)", "Latitud", "Longitud", "7,6027", "-74,8083"],
    ["32618", "UTM 18N, WGS84 (EPSG:32618)", "Este (m)", "Norte (m)", "", ""],
    ["3116", "MAGNA-SIRGAS / Bogotá (EPSG:3116)", "Este (m)", "Norte (m)", "", ""]];
  // Las mismas columnas, en el mismo orden y con los mismos nombres que la plantilla de Excel (loc_columns).
  const LOC_KEYS = ["sitio", "este", "norte", "instalacion", "retiro", "incertidumbre_m"];
  const locCols = (def) => ["Cámara", "Sitio", def[2], def[3], "Instalación", "Retiro", "Incertidumbre (m)"];
  const dtShow = (v) => { const t = normDate(v); const m = t.match(/^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}:\d{2}))?/); return m ? `${m[3]}/${m[2]}/${m[1]}${m[4] ? ` ${m[4]}` : " 00:00"}` : ""; };
  // instalación y retiro con calendario (datetime-local); el dato se guarda como «AAAA-MM-DD HH:MM».
  // Una fecha sin hora se muestra a las 00:00, que es como la interpreta crAIX.
  const LOC_DATE = (k) => k === "instalacion" || k === "retiro";
  const toDtInput = (v) => { const t = normDate(v); if (!/^\d{4}-\d{2}-\d{2}/.test(t)) return ""; return t.length > 10 ? t.slice(0, 16).replace(" ", "T") : `${t}T00:00`; };
  const fromDtInput = (v) => (v ? v.replace("T", " ").slice(0, 16) : "");
  const normTxt = (t) => String(t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
  function normDate(v) {
    const t = String(v || "").trim(); if (!t) return "";
    let m = t.match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:[ T]+(\d{1,2}):(\d{2}))?/);   // 30/04/2025 10:00 (día/mes/año)
    if (m) return `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}${m[4] ? ` ${m[4].padStart(2, "0")}:${m[5]}` : ""}`;
    m = t.match(/^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T]+(\d{1,2}):(\d{2}))?/);
    if (m) return `${m[1]}-${m[2].padStart(2, "0")}-${m[3].padStart(2, "0")}${m[4] ? ` ${m[4].padStart(2, "0")}:${m[5]}` : ""}`;
    return t;
  }
  async function locFill(focus = "ubicar") {
    if (!E.mapData) { try { E.mapData = await post("/api/eco/map", {}); } catch (e) { toast(e.message, true); return; } }
    const crs = LS.get("craix.eco.crs", "9377");
    E.loc = { crs, focus, rows: E.mapData.camaras.map((c) => {
      const last = c.periodos[c.periodos.length - 1] || {};
      const r = { camara: c.camara, equipo_id: c.equipo_id, cur: c.lat !== null ? [c.lat, c.lon] : null, este: "", norte: "",
        sitio: c.localidad || "", instalacion: (last.instalacion || "").slice(0, 16), retiro: (last.retiro || "").slice(0, 16),
        incertidumbre_m: c.incertidumbre_m !== null && c.incertidumbre_m !== undefined ? String(c.incertidumbre_m).replace(".", ",") : "", traslado: c.estado === "traslado" };
      r.orig = { ...r };
      return r;
    }) };
    $("ecoRecDlg").classList.add("wide");
    const camp = (window.craixCampaign && window.craixCampaign.get()) || {};
    // «Sitio» es la finca o localidad: por defecto, el nombre de la campaña (casilla marcada si ninguna cámara tiene otro)
    E.loc.camp = camp.nombre || "";
    E.loc.useCamp = !!E.loc.camp && E.loc.rows.every((r) => !r.sitio || normTxt(r.sitio) === normTxt(E.loc.camp));
    if (E.loc.useCamp) E.loc.rows.forEach((r) => { if (!r.sitio) r.sitio = E.loc.camp; });
    await locCurrent(E.loc);
    $("ecoRecTitle").textContent = `Completar ubicaciones${camp.nombre ? ` · ${camp.nombre}` : ""}`;
    renderLocFill();
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
    drawLocMap();
    const first = $("ecoRecBody").querySelector(focus === "fechas" ? '[data-dtopen]' : '[data-k="este"]');
    if (first) first.focus();
  }
  // la ubicación ya guardada se muestra en Este/Norte (o Latitud/Longitud), convertida al sistema elegido.
  // Solo se llenan las filas que el usuario no ha cambiado; así no se reenvían al guardar.
  async function locCurrent(L0) {
    const same = (r, k) => String(r[k] || "") === String(r.orig[k] || "");
    const rows = L0.rows.filter((r) => r.cur && same(r, "este") && same(r, "norte"));
    if (!rows.length) return;
    let res;
    try { res = await post("/api/eco/locations/project", { filas: rows.map((r) => ({ lat: r.cur[0], lon: r.cur[1] })), crs: L0.crs }); } catch (e) { return; }
    const f = (v) => String(v).replace(".", ",");
    rows.forEach((r, j) => { const p = res.puntos[j]; if (!p) return; r.este = r.orig.este = f(p[0]); r.norte = r.orig.norte = f(p[1]); });
  }
  function renderLocFill() {
    const L0 = E.loc, def = CRS.find((c) => c[0] === L0.crs) || CRS[0];
    const placed = L0.rows.filter((r) => r.cur).length;
    $("ecoRecBody").innerHTML = `
      <div class="eco-locbar"><label>Sistema de coordenadas <select id="ecoLocCrs">${CRS.map((c) => `<option value="${c[0]}" ${c[0] === L0.crs ? "selected" : ""}>${esc(c[1])}</option>`).join("")}</select></label>
        ${L0.camp ? `<label class="eco-chk" title="Escribe el nombre de la campaña en la columna Sitio de todas las cámaras. Puede cambiarlo a mano en cualquier fila."><input type="checkbox" id="ecoLocCamp" ${L0.useCamp ? "checked" : ""}> Sitio = nombre de la campaña</label>` : ""}
        <p class="muted">${ic("info")}Las columnas son las mismas de la plantilla de Excel y en el mismo orden: puede copiar desde Excel varias columnas y pegarlas desde cualquier celda (Ctrl+V).</p></div>
      <div class="eco-locgrid">
        <div class="eco-loctable"><table class="eco-t eco-grid"><thead><tr>${locCols(def).map((c) => `<th>${esc(c)}</th>`).join("")}<th class="eco-locrev" title="Lo que revisa crAIX antes de guardar (no es una columna de la plantilla)">Revisión</th></tr></thead>
          <tbody id="ecoLocBody">${L0.rows.map((r, i) => `<tr data-r="${i}" class="${r.err ? "bad" : ""}"><th scope="row">${esc(r.camara)}${r.traslado ? `<small class="ecs warn">Traslado</small>` : ""}</th>
            ${LOC_KEYS.map((k) => LOC_DATE(k)
              ? `<td class="eco-dtc"><button type="button" class="eco-dtbtn ${r[k] ? "" : "empty"}" data-dtopen="${i}:${k}" aria-label="${esc(r.camara)} · ${k === "instalacion" ? "instalación" : "retiro"}: ${esc(dtShow(r[k]) || "sin fecha")}">${ic("cal")}<span>${esc(dtShow(r[k]) || "Elegir")}</span></button><input type="datetime-local" class="eco-dthid" tabindex="-1" aria-hidden="true" data-r="${i}" data-k="${k}" value="${esc(toDtInput(r[k]))}"></td>`
              : `<td><input class="eco-in-${k}" data-r="${i}" data-k="${k}" value="${esc(r[k])}" aria-label="${esc(r.camara)} · ${k}" placeholder="${k === "sitio" ? "Finca o localidad" : k === "incertidumbre_m" ? "m" : ""}" ${k === "sitio" ? 'title="Finca o localidad donde se instaló la cámara. Varias cámaras pueden tener el mismo sitio; cada una conserva su coordenada."' : ""} ${["este", "norte", "incertidumbre_m"].includes(k) ? 'inputmode="decimal"' : ""} ${r.traslado && ["este", "norte"].includes(k) ? 'disabled title="Confirme primero el traslado en el mapa"' : ""}></td>`).join("")}
            <td class="eco-locres" id="ecoLocRes${i}">${locResHTML(r)}</td></tr>`).join("")}</tbody></table></div>
        <div class="eco-locmap" id="ecoLocMap" aria-label="Puntos resultantes"></div>
      </div>
      ${placed ? `<label class="eco-chk"><input type="checkbox" id="ecoLocRepl" checked> Si una cámara ya tiene ubicación y escribe otra, reemplazarla (la anterior queda en el historial)</label>` : ""}
      <div class="eco-locwarn" id="ecoLocWarn" hidden></div>
      <p class="eco-err" id="ecoLocErr" hidden></p>
      <div class="eco-row between"><span class="eco-xls"><span class="eco-xls-t">${ic("file")}¿Prefiere Excel?</span><a class="eb ghost" href="/api/eco/locations/template?data_folder=${encodeURIComponent(folder())}&crs=${encodeURIComponent(L0.crs)}" download title="Excel con la campaña, sus cámaras y lo que ya se sabe de cada una">${ic("download")}Descargar plantilla prellenada</a><label class="eb ghost eco-file" title="Llena la tabla con la plantilla diligenciada para revisarla antes de guardar">${ic("upload")}Importar plantilla<input type="file" id="ecoGeoFile4" accept=".xlsx,.csv,.txt" hidden></label></span>
        <span class="eco-row">${btn("Cancelar", 'data-locclose="1"')}${btn("Guardar", 'id="ecoLocSave"', "primary", "check")}</span></div>`;
    $("ecoGeoFile4").addEventListener("change", importLocFile);
    if ($("ecoLocCamp")) $("ecoLocCamp").onchange = (e) => {
      // marcada: llena el sitio de todas las cámaras con la campaña; desmarcada: borra solo lo que puso la casilla
      L0.useCamp = e.target.checked;
      L0.rows.forEach((r, i) => {
        if (L0.useCamp) r.sitio = L0.camp; else if (normTxt(r.sitio) === normTxt(L0.camp)) r.sitio = "";
        const el = $("ecoLocBody").querySelector(`input[data-r="${i}"][data-k="sitio"]`); if (el) el.value = r.sitio;
      });
      locPreviewSoon();
      if (!L0.useCamp) { const el = $("ecoLocBody").querySelector('input[data-k="sitio"]'); if (el) el.focus(); }
    };
    $("ecoLocCrs").onchange = async (e) => { L0.crs = e.target.value; LS.set("craix.eco.crs", L0.crs); L0.rows.forEach((r) => { r.res = null; }); await locCurrent(L0); renderLocFill(); drawLocMap(); locPreview(); };
    const tb = $("ecoLocBody");
    tb.addEventListener("input", (e) => { const el = e.target.closest("input[data-k]"); if (!el || LOC_DATE(el.dataset.k)) return; L0.rows[+el.dataset.r][el.dataset.k] = el.value; locPreviewSoon(); });
    // fecha: el botón muestra el valor compacto y abre el calendario del campo oculto
    tb.addEventListener("change", (e) => { const el = e.target.closest("input[data-k]"); if (el && LOC_DATE(el.dataset.k)) { L0.rows[+el.dataset.r][el.dataset.k] = fromDtInput(el.value); refreshDtCell(+el.dataset.r, el.dataset.k); locPreviewSoon(); } });
    tb.addEventListener("click", (e) => {
      const b = e.target.closest("[data-dtopen]"); if (!b) return;
      const inp = b.parentElement.querySelector("input.eco-dthid");
      try { inp.showPicker(); } catch (err) { inp.style.pointerEvents = "auto"; inp.focus(); inp.click(); }
    });
    tb.addEventListener("paste", locPaste);
    $("ecoLocSave").onclick = locSave;
    updateLocSave();
  }
  function refreshDtCell(i, k) {
    const r = E.loc.rows[i], b = $("ecoLocBody").querySelector(`[data-dtopen="${i}:${k}"]`), inp = $("ecoLocBody").querySelector(`input[data-r="${i}"][data-k="${k}"]`);
    if (inp) { const v = toDtInput(r[k]); if (inp.value !== v) inp.value = v; }
    if (b) { b.classList.toggle("empty", !r[k]); b.querySelector("span").textContent = dtShow(r[k]) || "Elegir"; }
  }
  function locResHTML(r) {
    if (r.saved) return `<span class="ecs ok">${ic("check")}Guardada</span>`;
    if (r.err) return `<span class="eco-locbad" title="${esc(r.err)}">${ic("warn")}${esc(r.err)}</span>`;
    const res = r.res;
    if (res && !res.ok) return `<span class="eco-locbad" title="${esc(res.error)}">${ic("warn")}${esc(res.error)}</span>`;
    const warn = res && res.avisos && res.avisos.length ? ` <span class="eco-locw" title="${esc(res.avisos.join(" "))}">${ic("warn")}${res.avisos.length}</span>` : "";
    if (res && res.ok && !res.vacia) return `<span class="eco-locok">${ic("check")}${fpair(res.lat, res.lon)}</span>${warn}`;
    if (res && res.ok) return `<span class="eco-locok">${ic("check")}Sin errores</span>${warn}`;
    return r.cur ? `<span class="muted" title="Ubicación guardada">${fpair(r.cur[0], r.cur[1])}</span>` : `<span class="muted">—</span>`;
  }
  const locChanged = (r) => LOC_KEYS.some((k) => String(r[k] || "").trim() !== String(r.orig[k] || "").trim());
  function updateLocSave() {
    const ch = E.loc.rows.filter((r) => !r.saved && locChanged(r)), n = ch.length;
    const bad = ch.filter((r) => r.res && !r.res.ok).length;
    const b = $("ecoLocSave"); if (!b) return;
    // con errores no se puede guardar: el botón dice cuántas filas corregir
    b.disabled = !n || !!bad;
    b.lastChild.textContent = bad ? `Corrija ${pl(bad, "fila", "filas")}` : n ? `Guardar ${pl(n, "cámara", "cámaras")}` : "Guardar";
  }
  // plantilla de Excel: se lee en el servidor y llena la tabla (nada se guarda hasta pulsar «Guardar»)
  async function importLocFile(ev) {
    const file = ev.target.files[0]; if (!file) return;
    ev.target.value = "";
    let r;
    try { r = await post("/api/eco/locations/parse", { archivo_b64: await readB64(file), nombre: file.name }); } catch (e) { toast(e.message, true); return; }
    const L0 = E.loc;
    if (r.crs && r.crs !== L0.crs) { L0.crs = r.crs; LS.set("craix.eco.crs", r.crs); toast(`La plantilla usa otro sistema de coordenadas: la tabla cambió a ${(CRS.find((c) => c[0] === r.crs) || [])[1] || r.crs}.`); }
    const known = new Map(L0.rows.map((x, i) => [normTxt(x.camara), i]));
    const unknown = [];
    let n = 0;
    r.filas.forEach((f) => {
      const i = known.get(normTxt(f.camara));
      if (i === undefined) { unknown.push(f.camara); return; }
      const row = L0.rows[i];
      const e = L0.crs === "4326" ? (f.lat || f.este) : f.este, nn = L0.crs === "4326" ? (f.lon || f.norte) : f.norte;
      if (e) row.este = String(e).replace(".", ",");
      if (nn) row.norte = String(nn).replace(".", ",");
      if (f.sitio) row.sitio = normTxt(f.sitio) === normTxt(row.camara) ? "" : f.sitio;
      if (f.instalacion) row.instalacion = normDate(f.instalacion);
      if (f.retiro) row.retiro = normDate(f.retiro);
      if (f.incertidumbre_m) row.incertidumbre_m = String(f.incertidumbre_m).replace(".", ",");
      row.err = null; row.saved = false; row.res = null; n++;
    });
    renderLocFill(); drawLocMap();
    const err = $("ecoLocErr");
    const msgs = [r.aviso, unknown.length ? `No hay carpeta de cámara con ${unknown.length === 1 ? "el nombre" : "los nombres"}: ${unknown.join(", ")}.` : ""].filter(Boolean);
    if (err) { err.hidden = !msgs.length; err.textContent = msgs.join(" "); }
    toast(`${pl(n, "cámara leída", "cámaras leídas")} de la plantilla: revise los puntos y pulse Guardar.`);
    locPreview();
  }
  // pegado desde Excel: por nombre de cámara (si la primera columna es la cámara o hay encabezados) o desde la celda
  function locPaste(e) {
    const txt = (e.clipboardData || window.clipboardData).getData("text");
    const one = e.target.closest("input[data-k]");
    if (!/[\t\n]/.test(txt.trim())) {                    // un solo valor: pegado normal (en una fecha, se interpreta)
      const db = e.target.closest("[data-dtopen]");
      if (db) { e.preventDefault(); const [ri, k] = db.dataset.dtopen.split(":"); E.loc.rows[+ri][k] = fromDtInput(toDtInput(txt)); refreshDtCell(+ri, k); locPreviewSoon(); }
      return;
    }
    e.preventDefault();
    const L0 = E.loc, rows = txt.replace(/\r/g, "").split("\n").filter((l) => l.trim() !== "").map((l) => l.split("\t"));
    const known = new Map(L0.rows.map((r, i) => [normTxt(r.camara), i]));
    const hdrKey = (h) => { const t = normTxt(h); return /camara|equipo/.test(t) ? "camara" : /^(este|x|easting)|este/.test(t) || /^lon/.test(t) && L0.crs === "4326" ? (/^lon/.test(t) ? "norte" : "este") : /norte|^y$|northing/.test(t) ? "norte" : /^lat/.test(t) ? "este" : /sitio|estacion|lugar/.test(t) ? "sitio" : /instal/.test(t) ? "instalacion" : /retiro|retir/.test(t) ? "retiro" : /incert|precis/.test(t) ? "incertidumbre_m" : /campa/.test(t) ? "campana" : null; };
    let cols = null;
    if (rows[0].some((h) => hdrKey(h))) cols = rows.shift().map(hdrKey);
    else if (known.has(normTxt(rows[0][0]))) cols = ["camara", ...LOC_KEYS];
    const el = e.target.closest("input[data-k]");
    let unknown = [];
    rows.forEach((cells, j) => {
      let i, keys;
      if (cols && cols.includes("camara")) {
        const name = cells[cols.indexOf("camara")];
        i = known.get(normTxt(name));
        if (i === undefined) { if (String(name || "").trim()) unknown.push(String(name).trim()); return; }
        keys = cols;
      } else {
        i = (el ? +el.dataset.r : 0) + j;
        const start = el ? LOC_KEYS.indexOf(el.dataset.k) : 0;
        keys = cols || LOC_KEYS.slice(start);
      }
      const r = L0.rows[i]; if (!r) return;
      keys.forEach((k, c) => { if (!k || k === "camara" || k === "campana" || cells[c] === undefined) return; let v = String(cells[c]).trim(); if (["instalacion", "retiro"].includes(k)) v = normDate(v); r[k] = v; });
      r.err = null; r.saved = false;
    });
    L0.rows.forEach((r, i) => LOC_KEYS.forEach((k) => { if (LOC_DATE(k)) return refreshDtCell(i, k); const inp = $("ecoLocBody").querySelector(`input[data-r="${i}"][data-k="${k}"]`); if (inp && inp.value !== r[k]) inp.value = r[k]; }));
    const err = $("ecoLocErr");
    err.hidden = !unknown.length;
    if (unknown.length) err.textContent = `No hay carpeta de cámara con ${unknown.length === 1 ? "el nombre" : "los nombres"}: ${unknown.join(", ")}. Revise que se llamen igual que las carpetas.`;
    locPreview();
  }
  let locTimer = null;
  const locPreviewSoon = () => { clearTimeout(locTimer); locTimer = setTimeout(locPreview, 350); updateLocSave(); };
  async function locPreview() {
    const L0 = E.loc; if (!L0) return;
    const has = (r) => !r.saved && LOC_KEYS.some((k) => k !== "sitio" && String(r[k] || "").trim() !== String(r.orig[k] || "").trim());
    const idx = L0.rows.map((r, i) => i).filter((i) => has(L0.rows[i]));
    L0.rows.forEach((r, i) => { if (!idx.includes(i)) r.res = null; });
    if (idx.length) {
      try {
        const res = await post("/api/eco/locations/preview", { filas: idx.map((i) => { const r = L0.rows[i]; return { camara: r.camara, sitio: r.sitio, este: L0.crs === "4326" ? "" : r.este, norte: L0.crs === "4326" ? "" : r.norte, lat: L0.crs === "4326" ? r.este : "", lon: L0.crs === "4326" ? r.norte : "", instalacion: r.instalacion, retiro: r.retiro, incertidumbre_m: r.incertidumbre_m }; }), crs: L0.crs });
        idx.forEach((i, j) => { L0.rows[i].res = res.filas[j]; });
      } catch (e) { /* se reintenta al escribir */ }
    }
    L0.rows.forEach((r, i) => { const c = $(`ecoLocRes${i}`); if (c) c.innerHTML = locResHTML(r); const tr = $("ecoLocBody").querySelector(`tr[data-r="${i}"]`); if (tr) tr.classList.toggle("bad", !!(r.err || (r.res && !r.res.ok))); });
    // avisos y errores juntos debajo de la tabla, completos (en la celda solo cabe el resumen)
    const lines = L0.rows.flatMap((r) => [...(r.res && !r.res.ok ? [[r.camara, r.res.error, true]] : []), ...((r.res && r.res.avisos) || []).map((a) => [r.camara, a, false])]);
    const w = $("ecoLocWarn");
    if (w) { w.hidden = !lines.length; w.innerHTML = lines.length ? `<b>${ic("warn")}Revise antes de guardar</b><ul>${lines.map(([c, t, bad]) => `<li class="${bad ? "bad" : ""}"><b>${esc(c)}</b>: ${esc(t)}</li>`).join("")}</ul>` : ""; }
    updateLocSave(); drawLocPoints();
  }
  function drawLocMap() {
    const el = $("ecoLocMap"); if (!el || !window.L) return;
    if (E.locMap) { E.locMap.remove(); E.locMap = null; }
    E.locMap = L.map(el, { zoomControl: true, attributionControl: true });
    const b = baseDef(E.base) || baseDef("satelital");
    if (b) { const o = { attribution: b.atribucion, maxZoom: b.max_zoom || 18 }; if (b.max_native_zoom) o.maxNativeZoom = b.max_native_zoom; (b.tipo === "wms" ? L.tileLayer.wms(b.url, { ...o, layers: b.capas }) : L.tileLayer(b.url, o)).addTo(E.locMap); }
    E.locPts = L.layerGroup().addTo(E.locMap);
    drawLocPoints(true);
  }
  function drawLocPoints(fit = true) {
    if (!E.locMap || !E.locPts) return;
    E.locPts.clearLayers();
    const pts = [];
    E.loc.rows.forEach((r) => {
      const nw = r.res && r.res.ok && !r.res.vacia ? [r.res.lat, r.res.lon] : null;
      if (r.cur && !nw) { L.circleMarker(r.cur, { radius: 6, color: "#536874", weight: 2, fillColor: "#fff", fillOpacity: 1 }).bindTooltip(`${esc(r.camara)} · actual`).addTo(E.locPts); pts.push(r.cur); }
      if (nw) { L.circleMarker(nw, { radius: 7, color: "#103F49", weight: 2, fillColor: "#21874F", fillOpacity: 1 }).bindTooltip(`<b>${esc(r.camara)}</b>`, { permanent: true, direction: "right", className: "eco-loclbl" }).addTo(E.locPts); pts.push(nw); }
    });
    if (fit) { if (pts.length) E.locMap.fitBounds(pts, { padding: [30, 30], maxZoom: 14 }); else E.locMap.setView([6.5, -74.8], 7); }
    setTimeout(() => E.locMap && E.locMap.invalidateSize(), 60);
  }
  async function locSave() {
    const L0 = E.loc, todo = L0.rows.filter((r) => !r.saved && locChanged(r));
    if (!todo.length) return;
    const bad = todo.filter((r) => r.res && !r.res.ok);
    if (bad.length) { $("ecoLocErr").textContent = `Corrija ${pl(bad.length, "fila", "filas")} con error antes de guardar: ${bad.map((r) => r.camara).join(", ")}.`; $("ecoLocErr").hidden = false; return; }
    const b = $("ecoLocSave"); b.disabled = true;
    const filas = todo.map((r) => {
      const geoChanged = String(r.este || "") !== String(r.orig.este || "") || String(r.norte || "") !== String(r.orig.norte || "");
      const f = { camara: r.camara, sitio: r.sitio !== r.orig.sitio ? r.sitio : "", instalacion: r.instalacion !== r.orig.instalacion ? r.instalacion : "", retiro: r.retiro !== r.orig.retiro ? r.retiro : "",
        incertidumbre_m: r.incertidumbre_m !== r.orig.incertidumbre_m ? r.incertidumbre_m : "" };
      if (geoChanged) { if (L0.crs === "4326") Object.assign(f, { lat: r.este, lon: r.norte }); else Object.assign(f, { este: r.este, norte: r.norte }); }
      return f;
    });
    try {
      const res = await post("/api/eco/locations/save", { filas, crs: L0.crs, reemplazar: $("ecoLocRepl") ? $("ecoLocRepl").checked : true,
        seen: Object.fromEntries(todo.map((r) => [r.camara, { sitio: r.orig.sitio, instalacion: r.orig.instalacion, retiro: r.orig.retiro, incertidumbre_m: r.orig.incertidumbre_m, punto: r.cur || [] }])) });
      res.filas.forEach((x, j) => { const r = todo[j]; if (x.ok) { r.saved = true; r.err = null; } else r.err = x.error; });
      L0.rows.forEach((r, i) => { const c = $(`ecoLocRes${i}`); if (c) c.innerHTML = locResHTML(r); const tr = $("ecoLocBody").querySelector(`tr[data-r="${i}"]`); if (tr) tr.classList.toggle("bad", !!r.err); });
      const bad = res.filas.filter((x) => !x.ok).length;
      toast(`${pl(res.guardadas, "cámara guardada", "cámaras guardadas")}${bad ? ` · ${pl(bad, "fila con error", "filas con error")}` : ""}.`, !!bad);
      E.a = null;
      if (!bad) { closeLoc(); load(); } else updateLocSave();
    } catch (e) { $("ecoLocErr").textContent = e.message; $("ecoLocErr").hidden = false; updateLocSave(); }
  }
  function closeLoc() { if (E.locMap) { E.locMap.remove(); E.locMap = null; } E.loc = null; $("ecoRecDlg").classList.remove("wide"); if ($("ecoRecDlg").open) $("ecoRecDlg").close(); }
  $("ecoRecDlg").addEventListener("close", () => { if (E.locMap) { E.locMap.remove(); E.locMap = null; } E.loc = null; $("ecoRecDlg").classList.remove("wide"); });

  // ---------------------------------------------------------------- traslado sugerido por el GPS
  // La ubicación pertenece al sitio donde estuvo la cámara durante un periodo. Si el GPS indica dos sitios, una
  // persona confirma qué pasó: traslado (dos periodos) o un solo sitio. La fecha del traslado la escribe ella.
  function moveDialog(eqId) {
    const c = E.mapData.camaras.find((x) => x.equipo_id === eqId); if (!c) return;
    const [a, b] = c.gps.sitios;
    const dist = Math.round(L.latLng(a.lat, a.lon).distanceTo([b.lat, b.lon]));
    const site = (g, i) => `<tr><th scope="row">Sitio ${i + 1}</th><td><input class="eco-in" data-mvname="${i}" value="${esc(i === 0 && c.estacion && c.estacion !== c.camara ? c.estacion : "")}" placeholder="${i === 0 ? "Quebrada…" : "Bosque…"}" aria-label="Nombre del sitio ${i + 1}"></td><td>${fpair(g.lat, g.lon)}</td><td>${esc(periodText(g.desde, g.hasta))}${g.fechas_estimadas ? " (estimadas)" : ""}</td><td>${pl(g.archivos, "archivo", "archivos")} · <button type="button" class="eco-link" data-media="${esc(g.media_id)}">${esc(g.archivo)}</button></td></tr>`;
    $("ecoRecTitle").textContent = `${c.camara}: ¿se trasladó la cámara?`;
    $("ecoRecBody").innerHTML = `<p>El GPS de los archivos de <b>${esc(c.camara)}</b> indica dos sitios separados por ${nf(dist)} m, en fechas distintas.</p>
      <table class="eco-t small"><thead><tr><th></th><th>Nombre del sitio</th><th>Ubicación</th><th>Fotos y videos entre</th><th>Respaldo</th></tr></thead><tbody>${site(a, 0)}${site(b, 1)}</tbody></table>
      <form id="ecoMoveForm" class="eco-form1">
        <label>Fecha y hora del traslado<input name="fecha" type="datetime-local" value="${esc((b.desde || "").slice(0, 16).replace(" ", "T"))}" required></label>
        <p class="eco-note">${ic("info")}Sugerida: la primera foto en el sitio 2. Si conoce la fecha real del traslado (planilla de campo), escríbala. Los archivos anteriores seguirán en el sitio 1.</p>
        <p class="eco-err" id="ecoMoveErr" hidden></p>
        <div class="eco-row end">${btn("Cancelar", 'data-locclose="1"')}<button type="submit" class="eb primary">Confirmar traslado</button></div>
      </form>
      ${details("No fue un traslado", `<p class="muted">Si la cámara estuvo siempre en un solo sitio (por ejemplo, una lectura GPS errónea), elija cuál usar.</p><div class="eco-row">${btn("Usar solo el sitio 1", 'data-mvone="0"', "outline")}${btn("Usar solo el sitio 2", 'data-mvone="1"', "outline")}</div>`)}`;
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
    const names = () => [0, 1].map((i) => $("ecoRecBody").querySelector(`[data-mvname="${i}"]`).value.trim());
    const ev = (g) => ({ archivos: g.archivos, archivo: g.archivo, media_id: g.media_id, desde: g.desde, hasta: g.hasta, fechas_estimadas: g.fechas_estimadas, lectura: g.fuente });
    $("ecoMoveForm").onsubmit = async (e) => {
      e.preventDefault();
      const n = names();
      try {
        await post("/api/eco/move", { id: eqId, fecha: normDate(e.target.elements.fecha.value), filas: [a, b].map((g, i) => ({ nombre: n[i], lat: g.lat, lon: g.lon, incertidumbre_m: Math.max(10, g.dispersion_m), evidencia: ev(g) })) });
        toast("Traslado confirmado: cada archivo queda en el sitio de su fecha."); $("ecoRecDlg").close(); E.a = null; load();
      } catch (err) { $("ecoMoveErr").textContent = err.message; $("ecoMoveErr").hidden = false; }
    };
    $("ecoRecBody").querySelectorAll("[data-mvone]").forEach((x) => x.onclick = async () => {
      const g = [a, b][+x.dataset.mvone], nm = names()[+x.dataset.mvone] || c.camara;
      const vals = { lat: String(g.lat), lon: String(g.lon), fuente: "gps_archivos", incertidumbre_m: Math.max(10, g.dispersion_m), evidencia: ev(g) };
      try {
        if (c.estacion_id) await post("/api/eco/georef", { estacion_id: c.estacion_id, valores: { ...vals, reemplazar: true }, seen: pointSeen(c) });
        else await post("/api/eco/place", { id: eqId, nombre: nm, valores: vals });
        toast("Ubicación guardada."); $("ecoRecDlg").close(); E.a = null; load();
      } catch (err) { toast(err.message, true); }
    });
  }

  // ---------------------------------------------------------------- plantilla de coordenadas
  // Se arma en el navegador con las cámaras que ya muestra el mapa: no depende de reiniciar el servidor.
  const TPL_COLS = [
    ["camara", "Nombre de la carpeta de la cámara (ya viene lleno).", "OTMIN046", "Sí"],
    ["estacion", "Nombre del sitio. Vacío: la estación toma el nombre de la cámara.", "Quebrada norte", "No"],
    ["latitud", "Grados decimales (coma o punto) o grados-minutos-segundos. Sur negativo o con S.", "7,6027 · 7°36'10\"N", "Sí"],
    ["longitud", "Grados decimales o grados-minutos-segundos. Oeste negativo o con O/W.", "-74,8083 · 74°48'30\"O", "Sí"],
    ["incertidumbre_m", "Precisión del GPS en metros.", "15", "Recomendada"],
    ["notas", "Texto libre; no se importa.", "Instalada junto al salado", "No"],
  ];
  function templateDialog() {
    const cams = ((E.mapData || {}).camaras || []);
    $("ecoRecTitle").textContent = "Plantilla de coordenadas de las cámaras";
    $("ecoRecBody").innerHTML = `<p>Un archivo CSV (se abre en Excel) con <b>una fila por cámara</b>. Complete la latitud y la longitud de cada una, guárdelo como CSV e impórtelo con «Importar coordenadas».</p>
      ${table(["Columna", "Qué poner", "Ejemplo", "Obligatoria"], TPL_COLS.map(([c, q, e, o]) => [`<code>${c}</code>`, esc(q), esc(e), esc(o)]), "small")}
      ${details("Coordenadas proyectadas (UTM o MAGNA-SIRGAS Origen Nacional)", `<p>Cambie las columnas <code>latitud</code> y <code>longitud</code> por <code>este</code>, <code>norte</code> y <code>epsg</code> (por ejemplo <code>9377</code> para Origen Nacional, <code>32618</code> para UTM 18N WGS84). Para UTM también puede usar <code>zona</code>, <code>hemisferio</code> y <code>datum</code> en lugar de <code>epsg</code>.</p>`)}
      <p class="eco-note">${ic("info")}Las coordenadas deben ser geográficas WGS84 (lo que da un GPS normal). Escriba los decimales con coma (7,6027), como los muestra crAIX: si escribe 7.6027 en un Excel en español, Excel puede convertirlo en 76027. Al importar verá cada fila ya convertida, con la coordenada actual al lado, antes de guardarla; las fechas de instalación y retiro se completan aparte, en «Completar despliegues».</p>
      <div class="eco-row end">${btn(`Descargar plantilla (${pl(cams.length, "cámara", "cámaras")})`, 'data-tpldl="1"', "primary", "download")}
        <label class="eb outline eco-file">${ic("upload")}Importar coordenadas<input type="file" id="ecoGeoFile3" accept=".csv,.txt,.gpx,.kml,.geojson,.json" hidden></label></div>`;
    $("ecoGeoFile3").addEventListener("change", importGeo);
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
  }
  function templateCSV(cams) {
    const dec = (v) => (v === null || v === undefined || v === "" ? "" : typeof v === "number" ? fc(v) : String(v).replace(".", ","));
    const q = (v) => (/[;"\r\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
    const rows = [TPL_COLS.map((c) => c[0]), ...cams.map((c) => [c.camara || "", c.estacion_id ? (c.estacion || "") : "", dec(c.lat), dec(c.lon), dec(c.incertidumbre_m), ""])];
    return "\ufeff" + rows.map((r) => r.map((x) => q(String(x))).join(";")).join("\r\n") + "\r\n";
  }
  function downloadTemplate() {
    const cams = ((E.mapData || {}).camaras || []);
    const url = URL.createObjectURL(new Blob([templateCSV(cams)], { type: "text/csv;charset=utf-8" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "plantilla_coordenadas_camaras.csv" });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    toast("Plantilla descargada: complete latitud y longitud y luego impórtela.");
  }
  async function saveOwnLayer(remove) {
    const f = $("ecoOwnForm");
    const v = remove ? null : Object.fromEntries(["nombre", "tipo", "url", "capas", "atribucion", "licencia", "fecha_imagen", "max_zoom"].map((k) => [k, f.elements[k].value.trim()]));
    try {
      await post("/api/eco/entity", { tipo: "proyecto", valores: { capa_propia: v }, seen: E.proj ? { capa_propia: E.proj.proyecto.capa_propia ?? null } : null });
      toast(remove ? "Capa propia quitada." : "Capa propia guardada.");
      if (!remove) { E.base = "propia"; LS.set("craix.eco.base", "propia"); } else if (E.base === "propia") E.base = "satelital";
      $("ecoRecDlg").close(); E.proj = null; E.a = null; load();
    } catch (e) { const er = $("ecoOwnErr"); er.textContent = e.message; er.hidden = false; }
  }
  async function importGeo(ev) {
    const file = ev.target.files[0]; if (!file) return;
    ev.target.value = "";
    // la plantilla de Excel de crAIX se abre en «Completar ubicaciones» (trae sitio, fechas y coordenadas)
    if (/\.xlsx$/i.test(file.name)) { await locFill("ubicar"); return importLocFile({ target: { files: [file], value: "" } }); }
    let r;
    try { r = await post("/api/eco/georef/import", { archivo_b64: await readB64(file), nombre: file.name }); } catch (e) { toast(e.message, true); return; }
    const pj = await post("/api/eco/project"); E.proj = pj.proyecto;
    const st = E.proj.estaciones;
    const rows = r.puntos.map((p, i) => ({ p, i, done: false }));
    const ready = rows.filter(({ p }) => p.ok && !p.sin_cambio);
    const repl = rows.filter(({ p }) => p.ok && !p.sin_cambio && (p.actual || p.conflictos_abiertos));
    $("ecoRecTitle").textContent = `Importar coordenadas · ${file.name}`;
    const status = ({ p }) => !p.ok ? `<span class="eco-warn-t">${esc(p.error)}</span>`
      : p.sin_cambio ? chip("Sin cambios", "soft") : p.actual || p.conflictos_abiertos ? chip("Cambia la coordenada", "warn") : chip("Nueva", "ok");
    $("ecoRecBody").innerHTML = `<p>${pl(ready.length, "fila lista para guardar", "filas listas para guardar")} de ${r.puntos.length}${rows.some(({ p }) => p.sin_cambio) ? ` · ${pl(rows.filter(({ p }) => p.sin_cambio).length, "ya tiene", "ya tienen")} esa misma coordenada` : ""}.</p>` +
      table(["Cámara", "Coordenada importada", "Coordenada actual", "Estación", "Estado"], rows.map(({ p, i }) => [
        `<b>${esc(p.camara || p.nombre || "")}</b>${p.camara && p.nombre ? `<br><small class="muted">${esc(p.nombre)}</small>` : ""}`,
        p.ok ? `${fpair(p.lat, p.lon)}${p.avisos && p.avisos.length ? `<br><small class="eco-warn-t">${esc(p.avisos.join(" "))}</small>` : ""}` : "—",
        p.actual ? fpair(p.actual.lat, p.actual.lon) + (p.conflictos_abiertos ? `<br><small class="muted">y ${pl(p.conflictos_abiertos, "coordenada en conflicto", "coordenadas en conflicto")}</small>` : "") : p.conflictos_abiertos ? `<small class="muted">${pl(p.conflictos_abiertos, "coordenada en conflicto", "coordenadas en conflicto")}</small>` : "—",
        p.ok && !p.sin_cambio ? `<select data-imp="${i}" aria-label="Estación"><option value="">—</option>${p.equipo_id ? `<option value="new:${esc(p.equipo_id)}" ${p.estacion_id ? "" : "selected"}>Nueva estación «${esc(p.estacion_nueva)}»</option>` : ""}${st.map((s) => `<option value="${esc(s.id)}" ${s.id === p.estacion_id ? "selected" : ""}>${esc(s.nombre)}</option>`).join("")}</select>` : esc((st.find((s) => s.id === p.estacion_id) || {}).nombre || "—"),
        `<span data-impst="${i}">${status({ p })}</span>`])) +
      (repl.length ? `<label class="eco-chk"><input type="checkbox" id="ecoImpRepl" checked> Reemplazar la coordenada actual de ${pl(repl.length, "cámara", "cámaras")} por la de la plantilla (la anterior queda en el historial)</label>` : "") +
      `<p class="eco-err" id="ecoImpErr" hidden></p>` +
      `<div class="eco-row end">${btn("Cerrar", 'data-close-imp="1"')}${ready.length ? btn(ready.length > 1 ? `Guardar ${pl(ready.length, "coordenada", "coordenadas")}` : "Guardar", 'id="ecoImpAll"', "primary") : ""}</div>`;
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
    $("ecoRecBody").querySelector("[data-close-imp]").onclick = () => { $("ecoRecDlg").close(); E.a = null; load(); };
    const all = $("ecoImpAll");
    if (!all) return;
    all.onclick = async () => {
      all.disabled = true;
      const replace = $("ecoImpRepl") ? $("ecoImpRepl").checked : false;
      const res = { ok: 0, conflicto: 0, err: [] };
      for (const row of ready) {
        if (row.done) continue;
        const { p, i } = row, cell = $("ecoRecBody").querySelector(`[data-impst="${i}"]`);
        const sid = $("ecoRecBody").querySelector(`[data-imp="${i}"]`).value;
        if (!sid) { res.err.push(`${p.camara || p.nombre}: elija la estación`); cell.innerHTML = chip("Elija la estación", "warn"); continue; }
        const vals = { lat: String(p.lat), lon: String(p.lon), fuente: "importación", reemplazar: replace };
        if (p.incertidumbre_m) vals.incertidumbre_m = Number(p.incertidumbre_m);
        try {
          const g = sid.startsWith("new:") ? await post("/api/eco/place", { id: sid.slice(4), nombre: p.estacion_nueva, valores: vals })
            : await post("/api/eco/georef", { estacion_id: sid, valores: vals, ...(replace && sid === p.estacion_id ? { seen: { punto: p.punto } } : {}) });
          row.done = true;
          if (g.estado === "conflicto") { res.conflicto++; cell.innerHTML = chip("Guardada en conflicto", "warn"); }
          else { res.ok++; cell.innerHTML = chip("Guardada", "ok", "check"); }
          const sel = $("ecoRecBody").querySelector(`[data-imp="${i}"]`); if (sel) sel.disabled = true;
        } catch (e) { res.err.push(`${p.camara || p.nombre}: ${e.message}`); cell.innerHTML = `<span class="eco-warn-t">${esc(e.message)}</span>`; }
      }
      E.a = null;
      const msg = [res.ok ? pl(res.ok, "coordenada guardada", "coordenadas guardadas") : "", res.conflicto ? `${pl(res.conflicto, "quedó", "quedaron")} en conflicto con la anterior` : "", res.err.length ? pl(res.err.length, "fila con error", "filas con error") : ""].filter(Boolean).join(" · ") || "No se guardó ninguna coordenada";
      toast(msg + ".", !!res.err.length || !res.ok);
      if (res.err.length) { $("ecoImpErr").innerHTML = res.err.map(esc).join("<br>"); $("ecoImpErr").hidden = false; all.disabled = false; all.textContent = "Reintentar las que faltan"; }
      else { $("ecoRecDlg").close(); load(); }
    };
  }

  // ------------------------------------------------------------------ registros y archivos
  async function openRecords(ids, label) {
    $("ecoRecTitle").textContent = `${label} · ${ids.length} registro${ids.length === 1 ? "" : "s"}`;
    $("ecoRecBody").innerHTML = `<p class="muted">Cargando…</p>`;
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
    try {
      const r = await post("/api/eco/records", { ids });
      const view = (id) => btn("Ver", `data-media="${esc(id)}"`, "outline", "eye");
      $("ecoRecBody").innerHTML = table(["Tipo", "Cámara / estación", "Archivo o especie", "Fecha", "Detalle", ""], r.registros.map((x) => {
        if (x.tipo_registro === "evento") return ["Encuentro", esc(x.estacion || x.camaras.join(", ")), `<i>${esc(x.taxon)}</i>`, esc(fdate(x.inicio, true)), `${x.n_archivos} archivo${x.n_archivos === 1 ? "" : "s"} · ${x.recortes} recortes · grupo máx. ${x.grupo_max_revisado ?? "—"}`, x.archivos.map(view).join(" ")];
        if (x.tipo_registro === "archivo") return ["Archivo", esc(x.camara), esc(x.archivo), esc(fdate(x.inicio || x.fecha_camara, true)), `${esc(x.resultado_etapa1)} · revisión ${esc(x.revision)}${x.fecha_estimada ? " · fecha estimada (modificación del archivo)" : ""}${x.fecha_corregida && x.fecha_camara && x.fecha_corregida.slice(0, 16) !== x.fecha_camara.slice(0, 16) ? ` · hora original ${esc(fdate(x.fecha_camara, true))}, corregida` : ""}`, view(x.id)];
        if (x.tipo_registro === "observacion") return ["Observación", esc(x.camara), `<i>${esc(x.taxon)}</i>`, esc(fdate(x.inicio, true)), `${x.recortes} recortes · conteo ${x.conteo_taxon ?? "pendiente"}`, view(x.media_id)];
        return ["Recorte", esc(x.camara), `${esc(x.archivo)} · <i>${esc(x.taxon)}</i>`, esc(fdate(x.fecha_camara, true)), `${esc(x.estado)} · animal ${x.animal}`, view(x.media_id)];
      })) + `<p class="eco-note">${ic("info")}Identificadores técnicos disponibles en la tabla exportada.</p>`;
    } catch (e) { $("ecoRecBody").innerHTML = `<p class="eco-err">${esc(e.message)}</p>`; }
  }
  // ---------------------------------------------------------------- visor de un archivo (encima del panel)
  // Se abre en un diálogo propio, encima de la lista o del panel de la cámara: al cerrarlo se vuelve a ese panel.
  // Los recuadros y el nombre de la especie se dibujan con overlay.js, igual que en Revisar e Identificar especies.
  const MV = { list: [], i: 0, stop: null, info: null, mt: null, seq: 0 };
  const mediaSrc = (id) => `/api/eco/media?data_folder=${encodeURIComponent(folder())}&id=${encodeURIComponent(id)}`;
  function openMedia(id, list) {
    MV.list = list && list.length ? list : [id];
    MV.i = Math.max(0, MV.list.indexOf(id));
    if (!$("ecoMediaDlg").open) $("ecoMediaDlg").showModal();
    return showMediaAt();
  }
  function stopMedia() {
    if (MV.stop) { MV.stop(); MV.stop = null; }
    const v = $("ecoMediaBox").querySelector("video");
    if (v) { v.pause(); v.removeAttribute("src"); v.load(); }
  }
  async function showMediaAt() {
    stopMedia();
    const id = MV.list[MV.i], seq = ++MV.seq;
    $("ecoMediaPrev").disabled = MV.i <= 0; $("ecoMediaNext").disabled = MV.i >= MV.list.length - 1;
    $("ecoMediaPrev").hidden = $("ecoMediaNext").hidden = MV.list.length < 2;
    $("ecoMediaPos").textContent = MV.list.length > 1 ? `${MV.i + 1} de ${MV.list.length}` : "";
    $("ecoMediaTitle").textContent = "Cargando…"; $("ecoMediaSub").textContent = ""; $("ecoMediaInfo").innerHTML = "";
    $("ecoMediaBox").innerHTML = "";
    let info = null;
    try { info = await api(`/api/eco/media/boxes?data_folder=${encodeURIComponent(folder())}&id=${encodeURIComponent(id)}`); } catch (e) { info = null; }
    if (seq !== MV.seq) return;                       // se pasó a otro archivo mientras cargaba
    MV.info = info; MV.mt = null;
    const box = $("ecoMediaBox"), isVid = info ? info.tipo === "video" : true;
    box.innerHTML = isVid ? `<video src="${mediaSrc(id)}" controls autoplay muted playsinline preload="auto"></video><canvas></canvas>`
      : `<img src="${mediaSrc(id)}" alt="${esc(info ? info.archivo : "Archivo")}"><canvas></canvas>`;
    const m = box.querySelector("video, img");
    if (isVid) {
      m.addEventListener("error", () => { if (!info) m.replaceWith(Object.assign(document.createElement("img"), { src: mediaSrc(id), alt: "Archivo original" })); });
      MV.stop = window.CraixBoxes.loop(m, (mt) => { MV.mt = mt; drawMV(); });
    } else m.addEventListener("load", drawMV, { once: true });
    $("ecoMediaTitle").textContent = info ? info.archivo : "Archivo original";
    $("ecoMediaSub").textContent = info ? `${info.camara}${info.fecha ? ` · ${fdate(info.fecha, true)}` : ""}` : "";
    const an = info ? info.animales : [];
    // una pastilla por especie (con sus individuos y su color), no una por recuadro
    const groups = [];
    an.forEach((a) => { const k = `${a.nombre}|${a.verificado}`; let g = groups.find((x) => x.k === k); if (!g) groups.push(g = { k, a, ids: [] }); g.ids.push(a.id); });
    const chips = groups.map(({ a, ids }) => `<span class="ec ${a.verificado ? "ok" : "soft"}" title="Individuos ${ids.join(", ")}">${ids.slice(0, 4).map((i) => `<i class="sw" style="background:${window.CraixBoxes.color(i)}"></i>`).join("")}${a.cientifico && a.cientifico !== a.nombre ? `${esc(a.nombre)} <i>${esc(a.cientifico)}</i>` : esc(a.nombre)}${ids.length > 1 ? ` ×${ids.length}` : ""} · ${a.verificado ? "verificada" : a.estado === "prediccion" ? "sin verificar" : "sin identificar"}</span>`).join("");
    const why = !info ? "No se pudieron leer los recuadros de este archivo."
      : info.resultado === "sin procesar" ? "Este archivo aún no se ha procesado: no tiene recuadros ni especie."
      : !an.length ? "MegaDetector no marcó animales en este archivo." : "";
    $("ecoMediaInfo").innerHTML = (an.length ? `<span class="muted">En el archivo:</span>${chips}<label><input type="checkbox" id="ecoMediaBoxes" ${window.CraixBoxes.pref.get("boxes") ? "checked" : ""}> Recuadros</label>` : "")
      + (why ? `<p class="eco-note">${ic("info")}${why}</p>` : "")
      + (an.some((a) => !a.verificado) ? `<p class="eco-note">${ic("info")}Línea discontinua: especie propuesta por el modelo, aún sin verificar en <b>Identificar especies</b>.</p>` : "")
      + (info && info.ruta ? `<div class="eco-dlrow"><span class="muted">Descargar:</span>${an.length ? `<label><input type="checkbox" id="ecoDlBoxes" ${LS.get("craix.eco.dlboxes", "1") === "1" ? "checked" : ""}> Recuadros</label><label><input type="checkbox" id="ecoDlNames" ${LS.get("craix.eco.dlnames", "1") === "1" ? "checked" : ""}> Nombres de la especie</label>` : ""}${btn(info.tipo === "video" ? "Descargar video" : "Descargar foto", 'id="ecoDlGo"', "outline", "download")}</div>` : "");
    if ($("ecoDlGo")) $("ecoDlGo").onclick = () => {
      const b = $("ecoDlBoxes"), n = $("ecoDlNames");
      if (b) LS.set("craix.eco.dlboxes", b.checked ? "1" : "0");
      if (n) LS.set("craix.eco.dlnames", n.checked ? "1" : "0");
      window.CraixBoxes.download(folder(), info.ruta, !!(b && b.checked), !!(n && n.checked), toast);
    };
    const cb = $("ecoMediaBoxes");
    if (cb) cb.onchange = () => { window.CraixBoxes.pref.set("boxes", cb.checked); drawMV(); };
  }
  function drawMV() {
    const box = $("ecoMediaBox"), cv = box.querySelector("canvas"), media = box.querySelector("video, img");
    const CB = window.CraixBoxes, info = MV.info;
    if (!cv) return;
    if (!info || !media || !info.animales.length) { CB.paint(cv, box, null, []); return; }
    const isVid = media.tagName === "VIDEO", fps = info.fps || 20;
    const fr = isVid ? CB.frameOf(media, fps, MV.mt) : 0;
    const many = info.animales.length > 1;
    const entries = info.animales.map((a) => ({
      b: isVid ? CB.at(a, fr, fps, info.max_gap_frames) : a.bbox, col: CB.color(a.id), sel: true, dashed: !a.verificado,
      text: `${many ? `${a.id} · ` : ""}${a.nombre}${a.verificado ? "  ✓" : ""}`,
    }));
    const cb = $("ecoMediaBoxes");
    CB.paint(cv, box, media, entries, { boxes: cb ? cb.checked : true, labels: true });
  }
  new ResizeObserver(() => { if ($("ecoMediaDlg").open) drawMV(); }).observe($("ecoMediaBox"));
  $("ecoMediaDlg").addEventListener("close", stopMedia);
  $("ecoMediaPrev").addEventListener("click", () => { if (MV.i > 0) { MV.i--; showMediaAt(); } });
  $("ecoMediaNext").addEventListener("click", () => { if (MV.i < MV.list.length - 1) { MV.i++; showMediaAt(); } });
  $("ecoMediaDlg").addEventListener("keydown", (e) => {
    if (e.target.matches("input, select, textarea")) return;
    if (e.key === "ArrowLeft" && MV.i > 0) { MV.i--; showMediaAt(); }
    if (e.key === "ArrowRight" && MV.i < MV.list.length - 1) { MV.i++; showMediaAt(); }
  });
  async function openLocation(stId, depId, cam) {
    if (!stId) return;
    $("ecoRecTitle").textContent = cam ? cam.camara : "Resumen de la ubicación";
    $("ecoRecBody").innerHTML = `<p class="muted">Cargando…</p>`;
    if (!$("ecoRecDlg").open) $("ecoRecDlg").showModal();
    try {
      const r = await post("/api/eco/location", { estacion_id: stId, despliegue_id: depId || null, filtros: filters() });
      $("ecoRecTitle").textContent = cam ? cam.camara : (r.estacion.nombre || "Estación");
      const dep = r.despliegues.find((d) => d.id === depId);
      const f = filters();
      const per = f.desde || f.hasta ? `${f.desde ? fdate(f.desde) : "inicio"} – ${f.hasta ? fdate(f.hasta) : "hoy"} (filtro)`
        : dep && dep.instalacion ? `${fdate(dep.instalacion)} – ${dep.retiro ? fdate(dep.retiro) : "sin retiro registrado"} (periodo operativo)`
        : r.medios.length ? `${fdate(r.medios[0].inicio || r.medios[0].fecha_camara)} – ${fdate(r.medios[r.medios.length - 1].inicio || r.medios[r.medios.length - 1].fecha_camara)} (periodo observado en archivos)` : "—";
      const geo = (cam && cam.origen && (!dep || cam.despliegue_id === depId)) ? `<p class="eco-locsub small">${ic("info")}<span>Ubicación: ${provHTML(cam.origen)}</span></p>` : "";
      $("ecoRecBody").innerHTML = `<p class="eco-locsub">${ic("pin")}${esc(r.estacion.nombre || "Sin estación")}<span>·</span>${ic("cal")}Periodo: <b>${esc(per)}</b></p>${geo}
        <div class="eco-kpis three"><div class="eco-kpi"><b>${r.esfuerzo.dias_camara === null ? "—" : nf(r.esfuerzo.dias_camara, 1)}</b><span>Días-cámara</span><small>${r.esfuerzo.dias_camara === null ? "Faltan fechas del despliegue" : "&nbsp;"}</small></div>
          <div class="eco-kpi"><b>${nf(r.eventos)}</b><span>Encuentros</span><small>${esc(r.especies.join(", ") || "—")}</small></div><div class="eco-kpi"><b>${nf(r.medios.length)}</b><span>Archivos de este despliegue</span><small>${nf(r.calidad.revisados_pct)} % revisados</small></div></div>
        ${mediaFilterHTML(r.medios)}<div class="eco-gallery" id="ecoLocGal"></div>
        <p class="eco-note">${ic("info")}Solo se muestran los archivos de este despliegue y su periodo; los de otra ubicación anterior de la cámara no se mezclan.</p>`;
      E.locMedia = r.medios;
      renderLocGallery();
    } catch (e) { $("ecoRecBody").innerHTML = `<p class="eco-err">${esc(e.message)}</p>`; }
  }
  // Archivos de una cámara: por defecto solo los que tienen animales (lo que importa es la fauna); los vacíos,
  // los que faltan por procesar y todos quedan a un clic. La carpeta (con / sin animales) refleja la revisión.
  const MEDIA_GROUPS = [["animales", "Con animales", (m) => m.estado_carpeta === "con_animales"],
    ["vacios", "Sin animales", (m) => m.estado_carpeta === "sin_animales" && !m.persona],
    ["personas", "Personas", (m) => m.estado_carpeta === "sin_animales" && m.persona],
    ["pendientes", "Sin procesar", (m) => m.estado_carpeta === "sin_procesar"],
    ["todos", "Todos", () => true]];
  function mediaGroup(medios) {
    const want = LS.get("craix.eco.locmedia") || "animales";
    const ok = (k) => medios.some(MEDIA_GROUPS.find((g) => g[0] === k)[2]);
    return ok(want) ? want : ok("animales") ? "animales" : "todos";
  }
  function mediaFilterHTML(medios) {
    if (!medios.length) return "";
    const cur = mediaGroup(medios);
    return `<div class="eco-seg eco-medseg" role="tablist" aria-label="Qué archivos ver">${MEDIA_GROUPS.map(([k, t, f]) => {
      const n = medios.filter(f).length;
      if (!n && (k === "pendientes" || k === "personas")) return "";
      return `<button type="button" role="tab" data-medgrp="${k}" class="${k === cur ? "on" : ""}" aria-selected="${k === cur}" ${n ? "" : "disabled"}>${t} <b>${nf(n)}</b></button>`;
    }).join("")}</div>`;
  }
  function renderLocGallery() {
    const box = $("ecoLocGal");
    if (!box) return;
    const medios = E.locMedia || [], cur = mediaGroup(medios);
    const list = medios.filter(MEDIA_GROUPS.find((g) => g[0] === cur)[2]);
    box.innerHTML = list.slice(0, 160).map((m) => `<button type="button" class="eco-thumb" data-media="${esc(m.id)}" title="${esc(m.archivo)} · ${esc(fdate(m.inicio || m.fecha_camara, true))}${m.especies && m.especies.length ? ` · ${esc(m.especies.join(", "))}` : ""}">
          ${m.tipo === "imagen" ? `<img loading="lazy" src="/api/eco/media?data_folder=${encodeURIComponent(folder())}&id=${encodeURIComponent(m.id)}" alt="">` : `<span>${ic("play")}</span>`}<small>${esc(m.archivo)}</small><i>${esc(m.especies && m.especies.length ? m.especies.join(", ") : ({ ANIMAL: "Animal", PERSONA: "Persona", "sin animales": "Vacío", "sin procesar": "Sin procesar", ERROR: "Error" }[m.resultado_etapa1] || m.resultado_etapa1))}</i></button>`).join("")
      + (list.length > 160 ? `<p class="muted eco-galmore">Se muestran 160 de ${nf(list.length)} archivos.</p>` : "")
      || "<p class='muted'>Sin archivos en este periodo.</p>";
    $("ecoRecBody").querySelectorAll("[data-medgrp]").forEach((b) => { b.classList.toggle("on", b.dataset.medgrp === cur); b.setAttribute("aria-selected", String(b.dataset.medgrp === cur)); });
  }
  $("ecoRecBody").addEventListener("click", (e) => {
    const b = e.target.closest("[data-medgrp]");
    if (!b || b.disabled) return;
    LS.set("craix.eco.locmedia", b.dataset.medgrp);
    renderLocGallery();
  });

  // ------------------------------------------------------------------ eventos de la interfaz
  ["efCamp", "efCam", "efFrom", "efTo", "efSt", "efDep", "efTax", "efRev", "efWho"].forEach((id) => $(id).addEventListener("change", () => { E.sib.preview = null; E.sib.result = null; load(); }));
  $("efPer").addEventListener("change", () => { $("efDates").hidden = $("efPer").value !== "custom"; if ($("efPer").value !== "custom") { $("efFrom").value = ""; $("efTo").value = ""; load(); } });
  $("efMore").addEventListener("click", () => { const p = $("efMorePanel"); p.hidden = !p.hidden; $("efMore").setAttribute("aria-expanded", String(!p.hidden)); });
  $("efClear").addEventListener("click", () => { ["efCamp", "efCam", "efSt", "efDep", "efTax", "efRev", "efWho", "efFrom", "efTo"].forEach((id) => ($(id).value = "")); $("efPer").value = ""; $("efDates").hidden = true; load(); });
  $("efChips").addEventListener("click", (e) => { const c = e.target.closest("[data-clear]"); if (c) { $(c.dataset.clear).value = ""; load(); } });
  $("ecoProj").addEventListener("click", () => go("config"));
  // «Ver analítica de la campaña» (Resumen) abre siempre la Vista general
  $("smEco").addEventListener("click", () => { E.v = "vista"; });
  window.addEventListener("craix:campaign", (e) => { $("ecoProjName").textContent = e.detail.nombre; if (E.a) E.a.proyecto.nombre = e.detail.nombre; });
  document.querySelectorAll("#ecoRecDlg [data-close], #ecoEditDlg [data-close], #ecoMediaDlg [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
  $("ecoEditForm").addEventListener("click", (e) => { if (e.target.closest("[data-close]")) $("ecoEditDlg").close(); });

  async function onAction(e) {
    const t = e.target.closest("[data-v],[data-go],[data-ids],[data-media],[data-task],[data-edit],[data-selcam],[data-place],[data-cancelplace],[data-deps],[data-locsum],[data-geo],[data-move],[data-restore],[data-tab],[data-sp],[data-sources],[data-refresh],[data-method],[data-policy],[data-enc],[data-sub],[data-rsub],[data-openrep],[data-mapcfg],[data-base],[data-log],[data-copy],[data-mads],[data-tpl],[data-tpldl],[data-ownlayer],[data-locfill],[data-locclose],[data-move2],[data-campname],[data-camp],[data-camprefresh],[data-campopen],[data-campdel],[data-mapview],[data-detsel],[data-detopen]");
    if (!t || t.disabled) return;
    const d = t.dataset;
    if (d.mapview) { E.mapView = d.mapview; LS.set("craix.eco.mapview", d.mapview); return mapa(); }
    if (d.detsel) { E.detSel = d.detsel; drawMarkers(); return renderCamList(); }
    if (d.detopen) { const c = E.det.camaras.find((x) => x.equipo_id === d.detopen); const mc = E.mapData.camaras.find((x) => x.equipo_id === d.detopen); if (c) return openLocation(c.estacion_id, c.despliegue_id, mc || c); return; }
    if (d.camp) { E.campSel = d.camp; return campanas(); }
    if (d.camprefresh) return campanas();
    if (d.campopen) return openCampaign(d.campopen);
    if (d.campdel) {
      if (!confirm("¿Quitar esta campaña del registro? Su carpeta no se borra ni se modifica; si se vuelve a abrir, se registra de nuevo.")) return;
      try { await api("/api/eco/campaigns/remove", { method: "POST", body: { data_folder: "", id: d.campdel } }); E.campSel = null; toast("Campaña quitada del registro."); } catch (err) { toast(err.message, true); }
      return campanas();
    }
    if (d.v && t.closest("#viewEco .eco-side")) { E.v = d.v; if (E.a || d.v === "campanas") render(); else load(); return; }
    if (d.go) return go(d.go);
    if (d.task) return doTask(d.task, d.ids ? d.ids.split(",") : null, d.dep || "");
    if (d.ids !== undefined && d.ids) return openRecords(d.ids.split(","), d.label || "Registros");
    if (d.media) {                       // los demás archivos del mismo panel quedan para «anterior / siguiente»
      const scope = t.closest("#ecoRecBody, #ecoBody") || document;
      return openMedia(d.media, [...new Set([...scope.querySelectorAll("[data-media]")].map((x) => x.dataset.media))]);
    }
    if (d.tpl) return templateDialog();
    if (d.locfill) return locFill(d.locfill);
    if (d.locclose) return closeLoc();
    if (d.move2) return moveDialog(d.move2);
    if (d.campname) return window.craixCampaign && window.craixCampaign.edit();
    if (d.edit) { if ($("ecoRecDlg").open) $("ecoRecDlg").close(); return editEntity(d.edit, d.id || null, d.dep ? { despliegue_id: d.dep } : {}); }
    if (d.move) { if ($("ecoRecDlg").open) $("ecoRecDlg").close(); return editEntity("despliegues", null, { equipo_id: d.move }); }
    if (d.selcam) { if (E.map) E.map.closePopup(); return selectCam(d.selcam); }
    if (d.place) {
      const c0 = ((E.mapData || {}).camaras || []).find((x) => x.equipo_id === d.place);
      E.sel = d.place; E.placing = { equipo_id: d.place, lat: c0 ? fc(c0.lat) : "", lon: c0 ? fc(c0.lon) : "", unc: c0 ? c0.incertidumbre_m : "" };
      renderCamList(); return;
    }
    if (d.cancelplace) { E.placing = null; if (E.tempMk) { E.tempMk.remove(); E.tempMk = null; } return renderCamDetail(); }
    if (d.deps) return deploymentsDialog(false, d.deps);
    if (d.locsum !== undefined && d.locsum) return openLocation(d.locsum, d.dep);
    if (d.geo) { try { await post("/api/eco/georef/resolve", { id: d.geo, accion: d.act, seen: pointSeen((((E.mapData || {}).camaras || []).find((c) => c.conflictos.some((g) => g.id === d.geo))) || { lat: null }) }); E.a = null; load(); } catch (err) { toast(err.message, true); } return; }
    if (d.restore) { if (confirm("¿Restaurar esta versión de la configuración? La actual queda respaldada.")) { try { await post("/api/eco/restore", { nombre: d.restore }); E.a = null; E.proj = null; load(); } catch (err) { toast(err.message, true); } } return; }
    if (d.tab) { E.listTab = d.tab; return renderCamList(); }
    if (d.sp) { E.spSel = d.sp; return especies(); }
    if (d.sources) return sourcesDialog();
    if (d.refresh) { if ($("ecoRecDlg").open) $("ecoRecDlg").close(); return refreshSources(); }
    if (d.method) { if ($("ecoRecDlg").open) $("ecoRecDlg").close(); E.methodFocus = d.method; return go("metodos"); }
    if (d.policy) return d.policy === "ocasion" ? occasionDialog() : policyDialog();
    if (d.enc) { E.encMode = d.enc; return encuentros(); }
    if (d.sub) { E.sub.actividad = d.sub; return actividad(); }
    if (d.rsub) { E.sub.reportes = d.rsub; return reportes(); }
    if (d.openrep) return window.open(fileUrl(`reportes/${d.openrep}/reporte.html`, true), "_blank");
    if (d.mapcfg) return mapConfigDialog();
    if (d.base) { if (E.map) { setBase(d.base); document.querySelectorAll(".eco-basesw button").forEach((x) => x.classList.toggle("on", x.dataset.base === d.base)); } if ($("ecoRecDlg").open) mapConfigDialog(); return; }
    if (d.log) return window.traceView.abrir({ fase: d.log === "revision" ? "deteccion" : "especies" });
    if (d.copy) { try { await navigator.clipboard.writeText(d.copy); toast("Copiado."); } catch (err) { /* sin portapapeles */ } return; }
    if (d.tpldl) return downloadTemplate();
    if (d.ownlayer) return saveOwnLayer(d.ownlayer === "quitar");
    if (d.mads) { try { const r = await post("/api/eco/sources/mads", { descargar: true }); toast(`Lista instalada: ${r.taxones} especies (v${r.version}).`); E.a = null; await load(); sourcesDialog(); } catch (err) { toast(err.message, true); } }
  }
  $("viewEco").addEventListener("click", onAction);
  $("ecoRecDlg").addEventListener("click", onAction);
  $("viewEco").addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.matches("tr[data-sp], tr[data-camp], tr[data-detsel], rect[data-ids]")) { e.preventDefault(); onAction(e); } });

  window.ecoView = { go(v, sub) { if (sub) E.sub[v] = sub; E.v = v; if (E.a || v === "campanas") render(); else load(); }, open() { E.a = null; E.proj = null; load(); }, changed() { E.a = null; E.proj = null; E.mapData = null; const d = document.querySelector("dialog[open]"); if (d) d.addEventListener("close", () => load(), { once: true }); else load(); }, refresh() { load(); } };
})();
