// crAIX - Centro de ayuda «?»: artículos, buscador local, recorrido, prácticas y el dibujo que señala cada botón. No necesita internet ni al agente.
(() => {
  const { esc, parse, html, search, events, names, setPlaces } = window.ayudaTexto;
  const PARTS = [["Aprender", ["Primeros pasos", "Conceptos de monitoreo"]], ["Consultar", ["Detección", "Revisión", "Especies", "Analítica", "Entregas", "INGA", "Acerca de"]], ["Resolver", ["Problemas"]]];
  const ASKED = ["carpetas", "eventos", "conteo", "umbral", "corregir-especie", "sib", "mover-campana"], BROKEN = ["lento", "gpu-no", "no-detecta", "no-camaras", "danados", "etapa-bloqueada"];
  const PLACE = { viewProcess: "Procesar", viewReview: "Revisar", viewSpecies: "Identificar especies", viewSummary: "Resumen", viewEco: "Analítica", viewTrace: "Trazabilidad" };
  let topics = null, articles = null, tour = null, places = {}, ring = null, trail = [], last = null;
  const text = async (f) => { const r = await fetch("/static/" + f, { cache: "no-cache" }); if (!r.ok) throw new Error(f); return r.text(); };
  const load = async () => { if (!articles) { const [a, b, p, c] = await Promise.all(["ayuda.json", "ayuda_recorrido.json", "ayuda_lugares.json", "ayuda_articulos.md"].map(text)); setPlaces(places = JSON.parse(p)); topics = JSON.parse(a); tour = JSON.parse(b); articles = parse(c); } };
  const seen = (el) => !!el && el.getClientRects().length > 0;
  const find = (sel) => [...document.querySelectorAll(sel)].find(seen);
  const get = (id) => articles.find((x) => x.id === id) || topics.find((x) => x.id === id);
  const link = (id) => { const t = get(id); return t ? `<li><button type="button" class="hp-link" data-go="${id}">${esc(t.titulo)}</button></li>` : ""; };
  const links = (ids) => `<ul class="hp-links">${ids.map(link).join("")}</ul>`;

  // ---------------------------------------------------------------- ventana: completa (dialog) o al lado del trabajo (aside)
  const box = document.createElement("div"), full = document.createElement("dialog"), side = document.createElement("aside");
  box.className = "hp"; full.className = "hp-full"; full.setAttribute("aria-label", "Centro de ayuda"); side.className = "hp-side"; side.setAttribute("aria-label", "Ayuda"); side.hidden = true;
  box.innerHTML = `<header class="hp-head"><button type="button" class="icon-btn" id="helpBack" title="Volver" aria-label="Volver"><svg class="ic"><use href="#i-left"/></svg></button><b class="hp-name">Ayuda</b>
      <label class="hp-search"><svg class="ic" aria-hidden="true"><use href="#i-search"/></svg><input id="helpSearch" type="search" placeholder="Busque una función, una pregunta o un problema" aria-label="Buscar en la ayuda" autocomplete="off"></label>
      <button type="button" class="btn ghost small" id="helpSize"></button><button type="button" class="icon-btn" id="helpClose" title="Cerrar (Esc)" aria-label="Cerrar la ayuda">✕</button></header>
    <div class="hp-body"><nav class="hp-nav" aria-label="Temas"></nav><div class="hp-main" tabindex="-1"></div></div>`;
  full.append(box); document.body.append(full, side);
  const nav = box.querySelector(".hp-nav"), main = box.querySelector(".hp-main");
  const isOpen = () => full.open || !side.hidden;
  function dock(on) { side.hidden = !on; document.body.classList.toggle("help-open", on); if (window.craixAgente) window.craixAgente.ajustar(); }
  function close() { if (full.open) full.close(); if (!side.hidden) dock(false); if (last && last.isConnected) last.focus(); last = null; }
  function mount(big) {
    if (!isOpen()) last = document.activeElement;
    big = big || !!document.querySelector("dialog[open]:not(.hp-full)") || innerWidth < 900;       // con otra ventana abierta, el panel quedaría debajo
    if (big) { if (!side.hidden) dock(false); full.append(box); if (!full.open) full.showModal(); }
    else { if (full.open) full.close(); if (window.craixAgente && window.craixAgente.abierto()) window.craixAgente.cerrar(); side.append(box); dock(true); }
    $("helpSize").textContent = big ? "Ver al lado" : "Ampliar";
    $("helpSize").title = big ? "Deja la ayuda a un lado para seguir trabajando" : "Abre el Centro de ayuda completo";
  }

  // ---------------------------------------------------------------- páginas
  const ask = `<div class="hp-ask"><span><b>¿No lo encontró?</b> INGA responde con esta misma guía.</span><button type="button" class="btn ghost small" data-act="ask">Preguntar a INGA</button></div>`;
  function menu(id) {
    const now = get(id), open = now && (now.seccion || "Cómo hacer cada cosa");
    const group = (name, list) => `<details${name === open ? " open" : ""}><summary>${esc(name)}</summary>${list.map((t) => `<button type="button" data-go="${t.id}"${t.id === id ? ' aria-current="page"' : ""}>${esc(t.titulo)}</button>`).join("")}</details>`;
    nav.innerHTML = `<button type="button" class="hp-home" data-go=""${id ? "" : ' aria-current="page"'}>Inicio</button>` + PARTS.map(([part, sections], k) => `<h3>${part}</h3>`
      + sections.map((s) => group(s, articles.filter((a) => a.seccion === s))).join("") + (k ? "" : group("Cómo hacer cada cosa", topics))).join("");
  }
  const pages = {
    home: () => { const at = +store.get("craix.recorrido"); return `<h1>¿En qué le ayudamos?</h1>
      <section class="hp-tour"><img src="/static/craix_ave.png" alt=""><div><b>${at > 0 ? "Siga el recorrido donde lo dejó" : "¿Primera vez en crAIX?"}</b><p>Un recorrido corto por la pantalla real, desde la carpeta hasta los resultados. No cambia nada.</p></div>
        <button type="button" class="btn primary" data-act="tour">${at > 0 ? `Seguir en el paso ${at + 1}` : "Comenzar recorrido"}</button></section>
      <div class="hp-cols"><section><h2>Preguntas frecuentes</h2>${links(ASKED)}</section><section><h2>¿Algo no funciona?</h2>${links(BROKEN)}<button type="button" class="btn ghost small" data-act="check">Comprobar mi equipo</button></section></div>
      <section><h2>Para practicar</h2><p>Mueva los controles y vea qué cambia. Son ejemplos inventados: no tocan sus datos.</p>${links(["umbral", "individuos", "eventos"])}</section>${ask}`; },
    here: () => { const sub = currentView === "viewEco" && (document.querySelector("#ecoNav .active[data-v]") || {}).dataset, on = (t) => t.vista === currentView;
      const how = topics.filter(on).sort((a, b) => (sub ? (b.eco === sub.v) - (a.eco === sub.v) : 0)), know = articles.filter((a) => a.vista.includes(currentView)), bad = (a) => a.seccion === "Problemas";
      return `<h1>${PLACE[currentView]}</h1><h2>Cómo hacer</h2>${links(how.map((t) => t.id))}<h2>Entender</h2>${links(know.filter((a) => !bad(a)).map((a) => a.id))}${know.some(bad) ? `<h2>¿Algo no funciona?</h2>${links(know.filter(bad).map((a) => a.id))}` : ""}${ask}`; },
    find: (q) => { const hits = search([...topics, ...articles], q);
      return `<h1>${hits.length ? "Resultados" : "No hay nada con esas palabras"}</h1>${hits.length ? `<ul class="hp-hits">${hits.map((t) => `<li><button type="button" data-go="${t.id}"><b>${esc(t.titulo)}</b><span>${esc(t.seccion || "Cómo hacer cada cosa")}</span></button></li>`).join("")}</ul>` : "<p>Pruebe con otra palabra o busque en los temas.</p>"}${ask}`; },
    page: (id) => { const t = get(id);
      if (!t) return `<h1>Ese tema no existe</h1>${ask}`;
      if (t.pasos) return `<p class="hp-crumb">Cómo hacer cada cosa</p><h1>${esc(t.titulo)}</h1>${t.pasos.length > 1 ? `<ol>${t.pasos.map((p) => `<li>${names(p)}</li>`).join("")}</ol>` : `<p>${names(t.pasos[0])}</p>`}
        <button type="button" class="btn primary" data-act="show" data-id="${id}">Mostrármelo en pantalla</button>${near(t)}`;
      return `<p class="hp-crumb">${esc(t.seccion)}</p><h1>${esc(t.titulo)}</h1>${html(t.cuerpo)}${t.ver.length ? `<h2>Relacionado</h2>${links(t.ver)}` : ""}`; },
  };
  const near = (t) => { const l = articles.filter((a) => a.ver.includes(t.id)).slice(0, 4); return l.length ? `<h2>Relacionado</h2>${links(l.map((a) => a.id))}` : ""; };
  function go(kind, arg, back) {
    if (!back) { if (kind === "find" && trail.length && trail[trail.length - 1][0] === "find") trail.pop(); trail.push([kind, arg]); }      // cada letra de la búsqueda no es una página
    if (kind !== "find") $("helpSearch").value = "";
    main.innerHTML = pages[kind](arg); menu(kind === "page" ? arg : ""); main.scrollTop = 0;
    $("helpBack").hidden = trail.length < 2;
    main.querySelectorAll("[data-sim]").forEach((el) => sims[el.dataset.sim](el));
    const cur = nav.querySelector("details [aria-current]"); if (cur) cur.scrollIntoView({ block: "nearest" });
  }
  async function open(kind, arg, big) {
    try { await load(); } catch (e) { toast("No se pudo abrir la ayuda.", true); return; }
    clear(); if (!isOpen()) trail = [];
    mount(big); go(kind, arg);
    if (kind === "home") $("helpSearch").focus(); else main.focus();
  }

  // ---------------------------------------------------------------- prácticas: datos inventados, sin tocar la campaña
  const num = (v) => v.toFixed(2).replace(".", ",");
  const sims = {
    estado(el) {
      el.className = "hp-state"; el.innerHTML = `<span>Este equipo ahora: <b></b></span><button type="button" class="btn ghost small" data-act="check">Comprobar mi equipo</button>`;
      const put = () => { el.querySelector("b").textContent = [...$("env").children].map((x) => x.textContent.trim()).filter(Boolean)[0] || $("env").textContent.trim(); };
      put(); const timer = setInterval(() => (el.isConnected ? put() : clearInterval(timer)), 1000);      // al abrir crAIX tarda en saberse
    },
    umbral(el) {
      const D = [[60, 74, 92, 70, .92, 1], [212, 92, 62, 48, .71, 1], [392, 66, 34, 26, .41, 1], [300, 104, 46, 46, .55, 0], [470, 88, 58, 58, .34, 0], [168, 28, 38, 32, .22, 0]];
      const paw = '<use href="#i-paw" fill="currentColor"/>', leaf = '<path fill="currentColor" d="M4 20C4 9 11 4 21 3c0 10-5 17-14 15z"/>';
      el.innerHTML = `<label>Umbral <b></b><input type="range" min="0.1" max="0.9" step="0.05" value="0.5"></label><div class="hp-scene"></div><p role="status"></p><small>Escena inventada. Huella: animal. Hoja: vegetación.</small>`;
      const run = () => { const v = +el.querySelector("input").value, ok = D.filter((d) => d[4] >= v - 1e-9), good = ok.filter((d) => d[5]).length, bad = ok.length - good, lost = 3 - good;
        el.querySelector("label b").textContent = num(v);
        el.querySelector(".hp-scene").innerHTML = `<svg viewBox="0 0 560 170" role="img" aria-label="Escena con tres animales y tres falsas alarmas"><path class="ground" d="M0 138q140-22 280-4t280-6v42H0z"/>${D.map(([x, y, w, h, c, a]) => { const on = c >= v - 1e-9, s = Math.min(w, h) * .62;
          return `<g class="${on ? (a ? "good" : "bad") : "off"}"><svg x="${x + (w - s) / 2}" y="${y + (h - s) / 2}" width="${s}" height="${s}" viewBox="0 0 24 24">${a ? paw : leaf}</svg><rect x="${x}" y="${y}" width="${w}" height="${h}" rx="3"/><text x="${x}" y="${y - 5}">${num(c)}</text></g>`; }).join("")}</svg>`;
        el.querySelector("p").innerHTML = `Animales encontrados: <b>${good} de 3</b> · Falsos positivos: <b>${bad}</b> · Animales omitidos: <b>${lost}</b>`; };
      el.querySelector("input").addEventListener("input", run); run();
    },
    conteo(el) {
      const T = [["Animal 1", 0, 62], ["Animal 2", 14, 88], ["Animal 3", 30, 52], ["Animal 1, al volver", 74, 100]], on = (t) => T.filter(([, a, b]) => t >= a && t <= b).length;
      el.innerHTML = `<label>Momento del video <b></b><input type="range" min="0" max="100" value="40"></label><div class="hp-lanes">${T.map(([n, a, b]) => `<span>${n}</span><i><u style="left:${a}%;width:${b - a}%"></u></i>`).join("")}</div><p role="status"></p><small>Video inventado de 30 segundos. Cada barra es un recorte.</small>`;
      const run = () => { const t = +el.querySelector("input").value, n = on(t); el.style.setProperty("--t", t / 100); el.querySelector("label b").textContent = `${Math.round(t * .3)} s`;
        el.querySelector("p").innerHTML = `En este momento se ${n === 1 ? "ve" : "ven"} <b>${n}</b> · Conteo del archivo: <b>3</b> (el máximo a la vez) · Recortes: <b>4</b>`; };
      el.querySelector("input").addEventListener("input", run); run();
    },
    /* Cómo usar crAIX desde cada IA: por dónde pasa el pedido y qué se pulsa. Los dibujos son esquemas, no capturas. */
    conexion(el) {
      const win = (title, body) => `<div class="hp-win"><i>${title}</i>${body}</div>`, b = (t, on) => `<span class="${on ? "on" : ""}">${t}</span>`, say = (t) => `<q>${t}</q>`, file = (t) => `<em>${t}</em>`;
      const PC = ["crAIX", "Sus fotos y videos"], settings = (on) => win("INGA · Ajustes", b("Usar crAIX desde otras IA") + (on === 1 ? b("Conectar", 1) : b("Copiar el comando", 1)));
      const reopen = (n) => win("Barra de Windows", b(`${n} · Salir`, 1) + b("Abrir de nuevo")), A = {
        claude: ["Claude", ["App de Claude", ...PC], [[win("INGA", b("Continuar con Claude") + b("Con mi plan", 1)), "Elija su plan. crAIX se agrega solo a Claude."], [reopen("Claude"), "Cierre Claude por completo y ábralo otra vez."],
          [win("Claude", say("¿Cómo va mi campaña en crAIX?")), "Pregunte en Claude. El trabajo se ve en crAIX."]], "Lo que cambie datos espera su aprobación en crAIX."],
        gpt: ["ChatGPT", ["App de ChatGPT", ...PC], [[settings(1), "En la fila de ChatGPT, pulse Conectar."], [reopen("ChatGPT"), "Cierre ChatGPT por completo y ábralo otra vez."],
          [win("ChatGPT", say("Con crAIX, ¿qué especies van en esta campaña?")), "Pida en una tarea de Codex."]], "¿Solo quiere usar ChatGPT dentro de crAIX? Pulse Continuar con ChatGPT en INGA y no hay que conectar nada más."],
        dot: ["Dot", ["Dot", "App de ChatGPT", ...PC], [[settings(1), "Conecte primero ChatGPT, como en la pestaña anterior."], [win("ChatGPT · Dot", b("Conectar este computador") + b("Permitir acceso", 1)), "En la app de ChatGPT, dele acceso a este computador."],
          [win("Dot", say("En mi computador, abre una tarea de Codex y usa crAIX para decirme qué falta por revisar.")), "Pídale que lo haga en su computador."]], "El computador y la app de ChatGPT deben estar abiertos. Este camino aún no está comprobado con crAIX: depende de OpenAI."],
        duet: ["Claude Duet", ["crAIX", "Un archivo", "Claude Duet"], [[win("INGA", say("Haga un Excel con los registros de esta campaña.")), "Pida a INGA el informe o la tabla."], [win("INGA", file("registros.xlsx") + b("Descargar", 1)), "Descargue el archivo."],
          [win("Claude Duet", file("registros.xlsx") + say("Resúmalo y prepare un correo para mi equipo.")), "Adjúntelo y pida lo que siga."]], "Duet trabaja en internet y desde Windows no ve su computador. Por eso recibe archivos y no maneja crAIX."],
        otra: ["Otra IA", ["Su programa de IA", ...PC], [[settings(0), "En la fila Otra IA de este computador, copie el comando."], [win("Su programa de IA", b("Servidores MCP") + b("Agregar · STDIO", 1)), "Agréguelo como servidor MCP local. Nombre: crAIX."],
          [win("Su programa de IA", say("Abre mi campaña en crAIX.")), "Ciérrelo, ábralo de nuevo y pregunte."]], "Sirve para programas instalados en este computador que acepten servidores MCP locales."] };
      el.innerHTML = `<div class="hp-seg" role="group" aria-label="Programa">${Object.entries(A).map(([k, v]) => `<button type="button" data-k="${k}">${v[0]}</button>`).join("")}</div><div class="hp-path"></div><ol class="hp-draw"></ol><p role="status"></p><small>Dibujos de guía: los nombres pueden cambiar un poco en cada programa.</small>`;
      const run = (k) => { const [, way, steps, note] = A[k];
        el.querySelectorAll(".hp-seg button").forEach((x) => x.setAttribute("aria-pressed", x.dataset.k === k));
        const away = k === "dot" ? 0 : k === "duet" ? 2 : -1;
        el.querySelector(".hp-path").innerHTML = way.map((n, i) => `<span class="${i === away ? "out" : ""}"><b>${n}</b><small>${i === away ? "en internet" : k === "duet" && i === 1 ? "lo lleva usted" : "en su computador"}</small></span>`).join("<i aria-hidden=\"true\">→</i>");
        el.querySelector(".hp-draw").innerHTML = steps.map(([d, t]) => `<li>${d}<p>${t}</p></li>`).join(""); el.querySelector("p[role]").textContent = note; };
      el.querySelector(".hp-seg").addEventListener("click", (e) => { const x = e.target.closest("button"); if (x) run(x.dataset.k); }); run("claude");
    },
    eventos(el) {
      const T = [0, 5, 12, 38, 61, 85, 160, 172], END = 180, clock = (m) => `${8 + Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`;
      el.innerHTML = `<label>Intervalo <b></b><input type="range" min="5" max="90" step="5" value="30"></label><div class="hp-seg" role="group" aria-label="Modo"><button type="button" data-m="1" aria-pressed="true">Encadenado</button><button type="button" data-m="" aria-pressed="false">Anclado</button></div>
        <div class="hp-time"></div><p role="status"></p><small>Ocho registros inventados de una misma especie en una cámara.</small>`;
      let chained = true;
      const run = () => { const v = +el.querySelector("input").value, E = events(T, v, chained); el.querySelector("label b").textContent = `${v} min`;
        el.querySelector(".hp-time").innerHTML = E.map((g, i) => `<span style="left:${g[0] / END * 100}%;width:${(g[g.length - 1] - g[0]) / END * 100}%"><em>${i + 1}</em></span>`).join("") + T.map((t) => `<i style="left:${t / END * 100}%" title="${clock(t)}"></i>`).join("") + [0, 60, 120, 180].map((t) => `<b style="left:${t / END * 100}%">${clock(t)}</b>`).join("");
        el.querySelector("p").innerHTML = `8 registros forman <b>${E.length} ${E.length === 1 ? "evento" : "eventos"}</b>`; };
      el.querySelector("input").addEventListener("input", run);
      el.querySelector(".hp-seg").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; chained = !!b.dataset.m; el.querySelectorAll(".hp-seg button").forEach((x) => x.setAttribute("aria-pressed", x === b)); run(); });
      run();
    },
  };

  // ---------------------------------------------------------------- señalar: marco, flecha y nota translúcidos, que no parecen parte de la interfaz
  // Abre el lugar y señala el botón. No pulsa nada.
  // Un nombre de la pantalla dentro de un artículo: lo abre, o lleva hasta él y lo señala.
  async function visit(name) {
    const p = places[name]; if (!p) return;
    if (p.abre) return openDiagnosis();
    if (!p.tema) return reach({ titulo: name, pasos: [`Aquí está «${name}».`], ...p });
    if (articles.some((a) => a.id === p.tema)) return go("page", p.tema);
    show(p.tema);
  }
  async function show(id) {
    try { await load(); } catch (e) { return; }
    if (articles.some((a) => a.id === id)) return open("page", id, !!(window.craixAgente && window.craixAgente.abierto()));
    const t = topics.find((x) => x.id === id);
    if (!t) { toast("Esa función no está en la guía de crAIX.", true); return; }
    reach(t);
  }
  async function reach(t) {
    if (document.querySelector("dialog[open]:not(.hp-full)")) { toast("Cierre primero la ventana abierta."); return; }
    if (full.open) close();
    let el = null, note = t.pasos[t.pasos.length - 1];
    if (t.vista && currentView !== t.vista) showView(t.vista);                            // etapa bloqueada: showView dice por qué
    if (!t.vista || currentView === t.vista) {
      if (t.eco) window.ecoView.go(t.eco, t.sub);
      for (let k = 0; k < (t.eco ? 40 : 14) && !(el = find(t.sel)); k++) await new Promise((r) => setTimeout(r, 150));
    }
    let sel = t.sel;
    if (!el) {                                                                               // no está a la vista: se señala por dónde se llega
      sel = t.eco ? `#ecoNav [data-v="${t.eco}"]` : t.vista ? `nav.tabs [data-view="${t.vista}"]` : "#helpBtn"; el = find(sel) || find(`nav.tabs [data-view="${t.vista}"]`);
      note = t.pasos.join(" ") + " Ahora mismo ese botón no está en pantalla.";
      if (!el) { toast(note); return; }
    } else if (el.disabled) note += " Ahora está desactivado.";
    point(el, sel, { titulo: t.titulo, texto: note });
  }
  function clear() { if (!ring) return; ring.el.remove(); clearInterval(ring.timer); clearTimeout(ring.end); document.removeEventListener("pointerdown", clear, true); document.removeEventListener("keydown", clear, true); ring = null; }

  const GAP = 62, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  function layout(r, w, h) {                     // la nota va donde tape menos controles
    const W = innerWidth, H = innerHeight, cx = r.left + r.width / 2, cy = r.top + r.height / 2, out = [];
    for (const d of [70, -70 - w]) out.push([cx + d, r.bottom + GAP], [cx + d, r.top - GAP - h]);
    for (const d of [30, -30 - h]) out.push([r.right + GAP, cy + d], [r.left - GAP - w, cy + d]);
    const busy = [...document.querySelectorAll("button, input, select, video, .tab, a")].filter((x) => seen(x) && !x.closest(".hp-ring")).map((x) => x.getBoundingClientRect());
    let pick = null;
    out.forEach(([x, y], k) => {
      x = clamp(x, 12, W - w - 12); y = clamp(y, 12, H - h - 12);
      const hits = (q, m) => x < q.right + m && x + w > q.left - m && y < q.bottom + m && y + h > q.top - m;
      const cost = (hits(r, 26) ? 1000 : 0) + busy.filter((q) => hits(q, 2)).length * 10 + k;
      if (!pick || cost < pick.cost) pick = { x, y, cost };
    });
    return pick;
  }
  function arrow(r, n) {
    const ax = clamp(r.left + r.width / 2, n.x + 22, n.x + n.w - 22), ay = clamp(r.top + r.height / 2, n.y + 16, n.y + n.h - 16);
    const out = (q, tx, ty, px, py) => (ty > q.b ? [px, q.b] : ty < q.t ? [px, q.t] : tx > q.r ? [q.r, py] : [q.l, py]);       // punto del borde que mira al otro
    const N = { l: n.x, t: n.y, r: n.x + n.w, b: n.y + n.h }, R = { l: r.left - 9, t: r.top - 9, r: r.right + 9, b: r.bottom + 9 };
    const [sx, sy] = out(N, r.left + r.width / 2, r.top + r.height / 2, ax, ay), [ex, ey] = out(R, sx, sy, clamp(sx, r.left + r.width * .3, r.right - r.width * .3), clamp(sy, r.top + r.height * .3, r.bottom - r.height * .3));
    const dx = ex - sx, dy = ey - sy, bend = .22 * (dx * dy >= 0 ? 1 : -1), qx = (sx + ex) / 2 + dy * bend, qy = (sy + ey) / 2 - dx * bend, a = Math.atan2(ey - qy, ex - qx), tip = (s) => `${ex - 13 * Math.cos(a + s)} ${ey - 13 * Math.sin(a + s)}`;
    return `M${sx} ${sy}Q${qx} ${qy} ${ex} ${ey}M${tip(.5)}L${ex} ${ey}L${tip(-.5)}`;
  }
  function point(el, sel, t, foot = "") {
    clear(); if (el.closest("main, .eco-side")) el.scrollIntoView({ block: "center", inline: "nearest" });
    const layer = document.createElement("div"); layer.className = "hp-ring" + (foot ? " tour" : "");
    layer.innerHTML = `${foot ? '<div class="hp-shield"></div>' : ""}<i class="hp-frame"></i><svg aria-hidden="true"><path/></svg><div class="hp-tip" role="${foot ? "dialog" : "status"}"${foot ? ' aria-label="Recorrido"' : ""}><small>${esc(t.paso || "Ayuda")}</small><b>${esc(t.titulo)}</b><p>${names(t.texto, false)}</p>${foot}</div>`;
    document.body.append(layer);
    const tip = layer.querySelector(".hp-tip"), frame = layer.querySelector(".hp-frame"); let was = "";
    const place = () => {
      if (!seen(el)) { const again = find(sel); if (!again) return clear(); el = again; }      // la pantalla se volvió a dibujar
      const q = el.getBoundingClientRect(), r = { left: q.left, top: q.top, right: q.right, bottom: q.bottom, width: q.width, height: q.height }, now = [r.left, r.top, r.width, r.height, innerWidth, innerHeight].map(Math.round).join();
      if (now === was) return; was = now;
      Object.assign(frame.style, { left: `${r.left - 6}px`, top: `${r.top - 6}px`, width: `${r.width + 12}px`, height: `${r.height + 12}px` });
      const w = tip.offsetWidth, h = tip.offsetHeight, p = layout(r, w, h);
      tip.style.left = `${p.x}px`; tip.style.top = `${p.y}px`; layer.querySelector("path").setAttribute("d", arrow(r, { x: p.x, y: p.y, w, h }));
    };
    ring = { el: layer, timer: setInterval(place, 200) }; place();
    if (!foot) { ring.end = setTimeout(clear, 20000); setTimeout(() => { if (ring) { document.addEventListener("pointerdown", clear, true); document.addEventListener("keydown", clear, true); } }, 0); }
    return layer;
  }

  // ---------------------------------------------------------------- recorrido por la pantalla real
  let at = -1;
  async function walk(k) {
    try { await load(); } catch (e) { toast("No se pudo abrir el recorrido.", true); return; }
    if (isOpen()) close();
    if (window.craixAgente && window.craixAgente.abierto()) window.craixAgente.cerrar();
    if (currentView !== "viewProcess") showView("viewProcess", true);
    let el = null;
    for (let n = 0; n < 10 && !(el = find(tour[k].sel)); n++) await new Promise((r) => setTimeout(r, 150));      // la pantalla puede estar cargando
    if (!el) {                                   // hoy no está en pantalla: se pasa al siguiente que sí, sin dar por terminado el recorrido
      const step = k < at ? -1 : 1; let n = k + step;
      while (tour[n] && !find(tour[n].sel)) n += step;
      return tour[n] ? walk(n) : stop(false);
    }
    const s = tour[k]; at = k; store.set("craix.recorrido", String(k));
    const end = k === tour.length - 1;
    const layer = point(el, s.sel, { titulo: s.titulo, texto: s.texto, paso: `Paso ${k + 1} de ${tour.length}` },
      `<div class="hp-steps"><button type="button" class="btn ghost small" data-t="stop">${end ? "Cerrar" : "Salir"}</button>${k ? '<button type="button" class="btn ghost small" data-t="back">Atrás</button>' : ""}<button type="button" class="btn primary small" data-t="next">${end ? "Terminar" : "Siguiente"}</button></div>`);
    layer.addEventListener("click", (e) => { const b = e.target.closest("[data-t]"); if (b) ({ stop: () => stop(end), back: () => walk(k - 1), next: () => (end ? stop(true) : walk(k + 1)) })[b.dataset.t](); });
    layer.querySelector('[data-t="next"]').focus();
  }
  function stop(done) { clear(); at = -1; if (done) store.set("craix.recorrido", "fin"); else toast("Puede seguir el recorrido desde «?»."); $("helpBtn").focus(); }
  document.addEventListener("keydown", (e) => {
    if (at >= 0 && ring) {                       // durante el recorrido los atajos de crAIX no actúan
      e.stopImmediatePropagation();
      if (e.key === "Escape") stop(false);
      else if (e.key === "ArrowRight" && at < tour.length - 1) walk(at + 1); else if (e.key === "ArrowLeft" && at > 0) walk(at - 1);
      else if (e.key === "Tab") { e.preventDefault(); const b = [...ring.el.querySelectorAll("button")], i = b.indexOf(document.activeElement); b[(i + (e.shiftKey ? b.length - 1 : 1)) % b.length].focus(); }
      else if (e.key !== "Enter" && e.key !== " ") e.preventDefault();
      return;
    }
    if (e.key === "F1") { e.preventDefault(); e.stopImmediatePropagation(); if (!side.hidden) close(); else if (!full.open) open("here"); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); e.stopImmediatePropagation(); if (isOpen()) $("helpSearch").focus(); else open("home", "", true); }
  }, true);

  // ---------------------------------------------------------------- botones
  box.addEventListener("keydown", (e) => { if (e.key === "Escape" && !side.hidden) { e.preventDefault(); close(); } e.stopPropagation(); });       // las letras no llegan a los atajos de la pantalla
  box.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.place) return visit(b.dataset.place);
    if ("go" in b.dataset) return b.dataset.go ? go("page", b.dataset.go) : go("home");
    if (b.id === "helpClose") return close();
    if (b.id === "helpBack") { trail.pop(); const [k, a] = trail[trail.length - 1]; go(k, a, true); if (k === "find") $("helpSearch").value = a; return; }
    if (b.id === "helpSize") { const [k, a] = trail[trail.length - 1], q = $("helpSearch").value; mount(!full.open); go(k, a, true); $("helpSearch").value = q; return; }
    const act = b.dataset.act;
    if (act === "show") show(b.dataset.id);
    else if (act === "tour") walk(+store.get("craix.recorrido") || 0);
    else if (act === "check") openDiagnosis();
    else if (act === "ask") { const q = $("helpSearch").value.trim(); close(); window.craixAgente.escribir(q ? `¿Cómo hago esto en crAIX?: ${q}` : "¿Dónde puedo "); }
  });
  $("helpSearch").addEventListener("input", (e) => { const q = e.target.value; if (q.trim()) go("find", q); else go("home"); });
  $("helpSearch").addEventListener("keydown", (e) => { if (e.key === "Enter") { const b = main.querySelector(".hp-hits button"); if (b) b.click(); } });
  $("helpBtn").addEventListener("click", () => open("home", "", true));
  document.addEventListener("click", (e) => { const b = e.target.closest("[data-ayuda]"); if (b) { e.preventDefault(); open("page", b.dataset.ayuda); } });
  window.addEventListener("message", (e) => { if (e.origin === location.origin && e.data && e.data.craix === "ayuda") show(String(e.data.id)); });      // enlace de INGA
  if (location.hash.startsWith("#ayuda=")) { const id = decodeURIComponent(location.hash.slice(7)); history.replaceState(null, "", "/"); setTimeout(() => show(id), 1800); }
  else if (!store.get("craix.recorrido") && !store.get("craix.reviewer")) setTimeout(() => {          // solo la primera vez en este equipo
    if ($("folderInput").value.trim() || document.querySelector("dialog[open]") || isOpen()) return;
    const c = document.createElement("div"); c.className = "hp-hello"; c.setAttribute("role", "status");
    c.innerHTML = `<b>Bienvenido a crAIX</b><p>Conozca la pantalla en un recorrido corto.</p><div><button type="button" class="btn ghost small">Explorar por mi cuenta</button><button type="button" class="btn primary small">Comenzar recorrido</button></div>`;
    document.body.append(c);
    const [no, yes] = c.querySelectorAll("button"); no.onclick = () => { c.remove(); store.set("craix.recorrido", "0"); }; yes.onclick = () => { c.remove(); walk(0); };
  }, 2500);
})();
