/* Ajustes (dos modalidades separadas), historial, herramientas MCP, equipo y terminal de Claude Code. */
"use strict";
const MODE = {
  chatgpt: ["ChatGPT", "Su plan · chat aquí", "logo"],
  claude: ["Claude", "Su plan o API", "chat"],
  local: ["IA de este equipo", "Gratis · chat aquí", "pc"] };
const CLAUDE = { claude_app: ["Mi plan", "En la app de Claude"], api: ["API", "Chat aquí · pago por uso"], suscripcion: ["Claude Code", "Chat aquí · mi plan"] };
let claudeOpen = false;
let sub = null, subError = "", craixIn = true, term = null, fit = null, sock = null, termAlive = false, termSession = "", pcTimer = 0;

/* ---------------------------------------------------------------- pestañas del panel */
function showTab(t) { if (t) { $("tab-" + t).open = true; $("tab-" + t).scrollIntoView({ block: "nearest" }); } }
$("tab-mcp").ontoggle = e => { if (e.target === $("tab-mcp") && $("tab-mcp").open) loadMcp(false); };
$("tab-pc").ontoggle = () => { clearInterval(pcTimer); if ($("tab-pc").open) { machine(); pcTimer = setInterval(machine, 2000); } };      // solo se mide a la vista

/* ---------------------------------------------------------------- conexión */
const provider = () => state && state.proveedores.find(p => p.id === PROV[mode]);
function gptLogo() { const i = el("img", null, "logo"); i.src = "/static/logo_chatgpt.svg"; i.alt = ""; return i; }
function drawModes() {
  const group = claudeOpen || CLAUDE[mode] ? "claude" : mode;
  $("modes").replaceChildren(...Object.entries(MODE).flatMap(([k, [t, d, ic]]) => {
    const b = el("button"); b.type = "button"; b.setAttribute("role", "radio"); b.setAttribute("aria-checked", k === group);
    b.append(ic === "logo" ? gptLogo() : icon(ic), el("b", t), el("small", d)); b.onclick = () => { if (k === "claude") { claudeOpen = true; drawModes(); } else choose(k); };
    if (k !== "claude" || group !== "claude") return [b];
    const seg = el("div", null, "seg"); seg.setAttribute("role", "radiogroup"); seg.setAttribute("aria-label", "Cómo conectar Claude");
    seg.append(...Object.entries(CLAUDE).map(([m, [a, c]]) => { const x = el("button"); x.type = "button"; x.setAttribute("role", "radio"); x.setAttribute("aria-checked", m === mode); x.append(el("b", a), el("small", c)); x.onclick = () => choose(m); return x; }));
    return [b, seg];
  }));
}
/* Cambiar de modalidad es siempre una decisión de la persona; pasar a la que cobra pide confirmación. */
async function choose(k) {
  if (k === mode) return;
  if (k === "api" && !confirm("La clave de API cobra por uso, aparte de su plan. ¿Usarla?")) return;
  try { await api("modo", { modo: k }); if (started) await fresh(); setMode(k); if (k === "local" || k === "chatgpt") { await loadState(); showProvider(); } } catch (e) { say(e.message); }
}
function setMode(k) {
  mode = k; claudeOpen = false; if ($("next")) $("next").remove(); nextStep(); document.body.classList.toggle("sub", k === "suscripcion");
  document.body.classList.toggle("app", k === "claude_app"); drawModes();
  $("box-chatgpt").hidden = k !== "chatgpt"; $("box-claude_app").hidden = k !== "claude_app"; $("box-suscripcion").hidden = k !== "suscripcion"; $("box-api").hidden = k !== "api"; $("box-model").hidden = !PROV[k];
  $("down").hidden = true; if (k !== "suscripcion") showTerm(false);
  drawCost(); if (k === "suscripcion") { connect(); if (!sub) loadSub(false); } else showProvider();
  if (k === "chatgpt") loadGpt(); if (k === "claude_app") appCheck();
  drawChips(); badge(); drawConn();
}
const plan = () => sub.plan[0].toUpperCase() + sub.plan.slice(1);
/* El modelo que responde: el de la conversación abierta o, si aún no hay, el elegido en Ajustes. */
const nowModel = () => (started && convModel) || $("model").value;
/* Consumo: lo que dice el proveedor en cada respuesta. Lo que queda del plan solo lo sabe él. */
function drawCost() {
  const b = $("cost"), n = spent && (spent.entrada || 0) + (spent.salida || 0), here = !!PROV[mode] || mode === "suscripcion"; b.hidden = !here; if (!here) $("spend").hidden = true;
  b.textContent = [n && `${short(n)}${n >= 1e6 ? " de" : ""} tokens`, spent && spent.usd && `≈ US$ ${spent.usd.toFixed(2)}`].filter(Boolean).join(" · ") || "Consumo"; b.title = "Ver cuánto se ha usado"; if (!$("spend").hidden) drawSpend();
  drawShrink();
}
/* Resumir la conversación (/compact de Claude Code): todo lo hablado se reenvía en cada consulta, y lo viejo ya no sirve. */
const BIG = 120000, KEEP_THIS = "Conserve solo lo que sirve para seguir: la campaña abierta, la zona, lo que pidió la persona, sus correcciones y criterios de especies, y lo que falta. No repita listas de propuestas, mosaicos ni resultados: están guardados en crAIX y se consultan con sus herramientas.";
let shrinking = 0;
function drawShrink() {
  const b = $("shrink"), n = (spent && spent.tamano) || 0, on = mode === "suscripcion" && termAlive && started && termSession === convId;
  b.hidden = !shrinking && !(on && n >= BIG); b.disabled = !!shrinking;
  b.textContent = shrinking ? "Resumiendo…" : `Resumir para ahorrar (${short(n)})`; b.title = "Claude resume lo anterior y sigue con eso. Aquí se conserva todo lo que se ve.";
}
function shrunk() { clearTimeout(shrinking); shrinking = 0; drawShrink(); if ($("msg").textContent.startsWith("Claude está resumiendo")) say(""); }
$("shrink").onclick = async () => {
  if (!$("busy").hidden) return say("Claude está trabajando. Resuma cuando termine.");
  if (menuOpen) { showTerm("peek"); return say("Primero responda lo que Claude pregunta."); }
  shrinking = setTimeout(() => { shrunk(); say("Claude no avisó que terminó de resumir. Revise la terminal."); }, 180000); drawShrink(); say("");
  try { await api("terminal/mensaje", { texto: "/compact " + KEEP_THIS, sesion: convId }); } catch (e) { shrunk(); say(e.message); }
};
async function drawSpend() {
  const box = $("spend"); let d; try { d = await ask("consumo"); } catch (e) { box.replaceChildren(el("div", "No se pudo leer el consumo: " + e.message, "err")); return; }
  const top = el("div", null, "stop"), x = el("button", null, "ghost"), t = el("table"), row = (tag, cells, cls) => { const r = el("tr", null, cls); cells.forEach(c => r.append(el(tag, c))); t.append(r); };
  x.type = "button"; x.append(icon("x")); x.title = "Cerrar"; x.setAttribute("aria-label", "Cerrar"); x.onclick = () => { box.hidden = true; $("cost").setAttribute("aria-expanded", false); $("cost").focus(); };
  top.append(el("b", "Consumo de la IA"), x); row("th", ["", "Leídos", "Escritos", "Consultas"]);
  const line = (name, r, cls) => row("td", [name, short(r.entrada), short(r.salida), Math.round(r.consultas).toLocaleString("es-CO") + (r.usd ? ` · US$ ${r.usd.toFixed(2)}` : "")], cls);
  if (spent && spent.entrada) line("Esta conversación", { consultas: 0, salida: 0, ...spent }, "on");
  [["Hoy", d.hoy], ["Últimos 7 días", d.semana], ["Últimos 30 días", d.mes]].forEach(([n, rows]) => {
    if (!rows.length) return; const sum = rows.reduce((a, r) => ({ entrada: a.entrada + r.entrada, salida: a.salida + r.salida, consultas: a.consultas + r.consultas, usd: a.usd + r.usd }), { entrada: 0, salida: 0, consultas: 0, usd: 0 });
    line(n, sum, "sum"); rows.forEach(r => line(anyModel(r), r, "sub"));
  });
  const cached = spent && spent.entrada && spent.cache ? ` En esta conversación, ${Math.round(100 * spent.cache / spent.entrada)} % de lo leído era repetido.` : "", note = el("small", (d.desde ? "" : "Aún no hay consumo anotado. ") + "En tokens. «Leídos» incluye la conversación, que se vuelve a enviar en cada consulta." + cached + " Se cuenta desde esta versión, con el chat y la revisión del agente. De Claude Code se cuenta todo lo hecho dentro de crAIX, también lo anterior; lo que use por fuera y la app de Claude no salen aquí."); box.replaceChildren(top, t, note);
  const left = { chatgpt: "https://chatgpt.com/settings/usage", suscripcion: sub && !sub.por_uso && "https://claude.ai/settings/usage" }[mode];
  if (left) { const a = el("a", "Ver cuánto queda de su plan"); a.href = left; a.target = "_blank"; a.rel = "noopener"; box.append(a); }
}
const anyModel = r => {
  const p = state && state.proveedores.find(x => x.id === r.proveedor), m = p && p.modelos.find(x => x.id === r.modelo); if (m) return m.nombre;
  const c = r.proveedor === "claude_code" && /^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$/.exec(r.modelo);      // claude-opus-5-6 → Opus 5.6
  return c ? `Claude Code · ${c[1][0].toUpperCase() + c[1].slice(1)} ${c[2]}${c[3] ? "." + c[3] : ""}` : r.modelo;
};
$("cost").onclick = () => { const b = $("spend"); b.hidden = !b.hidden; $("cost").setAttribute("aria-expanded", !b.hidden); if (!b.hidden) drawSpend(); };
function badge() {
  const p = provider(), b = $("mode");
  b.className = "badge" + (mode === "api" || (mode === "suscripcion" && sub && sub.por_uso) ? " paid" : "");
  $("usage").hidden = mode !== "chatgpt" || !gptOn(); b.hidden = !mode;
  b.textContent = mode === "chatgpt" ? (gptOn() ? "Su plan de ChatGPT" + (nowModel() ? " · " + modelName(nowModel()) : "") : "ChatGPT") : mode === "claude_app" ? "App de Claude" : mode === "suscripcion" ? (sub && sub.por_uso ? "Claude · PAGO POR USO" : "Claude" + (sub && sub.plan ? " · plan " + plan() : ""))
    : mode === "api" ? "API · PAGO POR USO · " + modelName(nowModel()) : "Local · sin costo" + (p && p.modelos.length ? " · " + nowModel() : "");
  connPill();
}
function connPill() {
  const p = provider(), ok = mode === "chatgpt" ? gptOn() : mode === "claude_app" ? appOn() : mode === "suscripcion" ? sub && sub.sesion : mode === "api" ? p && p.clave : p && p.modelos.length;
  const wait = mode === "suscripcion" && !sub && !subError;
  $("pill").textContent = ok ? "Conectado" : wait ? "Conectando" : "Sin conectar"; $("pill").className = "pill" + (ok ? "" : wait ? " wait" : " bad"); drawConn();
}
$("mode").onclick = () => setup(true);
function showProvider() {
  const p = provider(); if (!p) { badge(); return; }
  const want = store.get("craix.chat.modelo." + p.id) || (p.modelos.find(m => m.preferido) || {}).id || state.modelo;
  $("model").replaceChildren(...p.modelos.map(m => { const o = el("option", m.nombre + (m.vision === false ? " · no ve imágenes" : "") ); o.value = m.id; return o; }));
  if (p.modelos.some(m => m.id === want)) $("model").value = want;
  $("keyInfo").textContent = p.clave === "guardada" ? "✓ Clave guardada."
    : p.clave === "entorno" ? "✓ Clave tomada de ANTHROPIC_API_KEY."
    : "Se crea en platform.claude.com.";
  $("provInfo").textContent = p.aviso || (p.local ? "" : p.id === "chatgpt" ? "Las imágenes que mire la IA se envían a OpenAI." : `Las imágenes que mire la IA se envían a Anthropic. Límite: US$ ${state.limite_usd || "—"} por conversación.`);
  $("subInfo").dataset.x = ""; badge();
}
async function loadState() { state = await ask("estado" + (mode === "local" ? "" : "?ollama=false")); if (state.problema) say(state.problema); }
$("model").onchange = async () => { store.set("craix.chat.modelo." + PROV[mode], $("model").value); if (started) await fresh().catch(e => say(e.message)); badge(); };
$("refresh").onclick = () => mode === "chatgpt" ? loadGpt() : loadState().then(showProvider).catch(e => say(e.message));
async function saveKey(value) {
  $("keySave").disabled = true;
  try { await api("clave", { clave: value }); $("key").value = ""; say(""); if (started) await fresh(); await loadState(); showProvider(); if (value) $("keyInfo").textContent = "Clave comprobada y guardada."; } catch (e) { say(e.message); }
  $("keySave").disabled = false;
}
$("keySave").onclick = () => $("key").value.trim() ? saveKey($("key").value) : $("key").focus();
$("keyDel").onclick = () => { if (confirm("¿Borrar la clave guardada en este equipo?")) saveKey(""); };

/* ---------------------------------------------------------------- ChatGPT: la sesión se inicia en la página de OpenAI */
const MODE_OF = { claude: "api", ollama: "local", chatgpt: "chatgpt", claude_code: "suscripcion" };
let gptTimer = 0, gptError = "";
const gpt = () => state && state.proveedores.find(p => p.id === "chatgpt"), gptOn = () => !!(gpt() && gpt().sesion);
async function loadGpt() {
  clearTimeout(gptTimer); if (mode !== "chatgpt" || !gpt()) return;
  const was = gpt().esperando;
  try { Object.assign(gpt(), await ask("chatgpt")); gptError = ""; } catch (e) { gptError = e.message; try { Object.assign(gpt(), (await ask("estado?ollama=false")).proveedores.find(p => p.id === "chatgpt")); } catch (x) { /* se reintenta */ } }
  const g = gpt();
  $("gptInfo").textContent = g.esperando ? "Termine en su navegador" : g.sesion ? "✓ " + (g.correo || "Conectado") : g.problema || "";
  $("gptIn").hidden = g.sesion || g.esperando; $("gptOut").hidden = $("gptSwitch").hidden = !g.sesion;
  showProvider();
  if (g.esperando) gptTimer = setTimeout(loadGpt, 1500); else if (was) window.focus();
}
async function gptLogin(other) {
  if (mode !== "chatgpt") await choose("chatgpt");
  if (mode !== "chatgpt" || (other !== true && gptOn())) return;
  try { if (started) await fresh(); await api("chatgpt/entrar", { otra: other === true }); setup(false); } catch (e) { say(e.message); }
  loadGpt();
}
$("gptIn").onclick = () => gptLogin(); $("gptSwitch").onclick = () => gptLogin(true);
$("gptOut").onclick = async () => {
  if (!confirm("¿Cerrar la sesión de ChatGPT en crAIX?")) return;
  try { const r = await api("chatgpt/salir"); if (started) await fresh(); say(r.confirmado ? "" : "Sesión cerrada en este equipo. Para confirmarlo en su cuenta, desconecte crAIX en los ajustes de ChatGPT."); } catch (e) { say(e.message); }
  loadGpt();
};

/* ---------------------------------------------------------------- app de Claude: la conversación ocurre en la app oficial */
let appWait = false, appTimer = 0;
const appOn = () => !!(state && state.claude_app && (state.claude_app_lista || store.get("craix.app.lista") === "si"));   // con Claude cerrado vale lo ya comprobado
async function appCheck() {
  clearTimeout(appTimer); if (mode !== "claude_app") return;
  try { const r = await ask("claude"); state.claude_app = r.instalada; state.claude_app_lista = r.conectada; if (r.conectada) { store.set("craix.app.lista", "si"); appWait = false; } } catch (e) { /* se reintenta */ }
  $("appAdd").hidden = appOn(); badge();
  if (!appOn()) appTimer = setTimeout(appCheck, 3000);
}
async function appAdd() { try { await api("claude/agregar"); appWait = true; setup(false); } catch (e) { say(e.message); } appCheck(); }
$("appAdd").onclick = appAdd; $("appShow").onclick = () => api("claude/abrir").catch(e => say(e.message));
/* ---------------------------------------------------------------- suscripción */
async function loadSub(again) {
  if (again) { sub = null; subError = ""; badge(); }
  try { sub = await ask("suscripcion" + (again ? "?actualizar=true" : "")); subError = ""; } catch (e) { subError = e.message; $("subInfo").textContent = e.message; badge(); return; }
  const s = sub, info = $("subInfo");
  info.textContent = s.terminal.problema ? s.terminal.problema
    : !s.instalado ? "Falta instalar Claude Code."
    : s.sesion ? "✓ Sesión iniciada" + (s.plan ? ` con su plan ${plan()}.` : ".") + (s.por_uso ? " Atención: esta sesión cobra por uso, no es la suscripción." : " crAIX no ve su contraseña.")
    : "No hay una sesión. Se inicia en la página oficial de Claude.";
  $("subIn").hidden = !s.instalado || s.sesion; $("subOut").hidden = $("subSwitch").hidden = !s.sesion;
  badge();
  if (s.sesion) ask("mcp").then(r => { craixIn = r.craix; drawConn(); }).catch(() => {});
}
const btn = (t, fn, cls = "ok") => { const b = el("button", t, cls); b.type = "button"; b.onclick = fn; return b; };
/* Una sola cosa por hacer a la vez: comprobar, instalar, iniciar sesión, enlazar crAIX o listo. */
function drawConn() {
  const c = $("conn"); if (!c) return;
  const step = (title, text, ...btns) => { const b = el("div", null, "step"), a = el("div", null, "acts"); a.append(...btns); b.append(el("b", title), el("div", text, "muted"), a); c.replaceChildren(b); };
  const other = btn("Usar otra IA", () => setup(true), "link"), again = btn("Comprobar de nuevo", () => loadSub(true));
  const sugs = document.querySelector("#log .sugs"), p = provider(); let ready = false; if (!(mode === "api" && p && !p.clave && $("keyHere"))) c.replaceChildren();
  const gptBtn = () => { const b = btn("Continuar con ChatGPT", gptLogin, "gpt"), i = el("img"); i.src = "/static/logo_chatgpt_blanco.svg"; i.alt = ""; b.prepend(i); b.setAttribute("data-oai-siwc-button", ""); return b; };
  if (!mode) {
    const cl = btn("Continuar con Claude", () => { claudeOpen = true; drawConn(); }, "big2"), box = el("div", null, "pick"); cl.prepend(icon("chat"));
    if (claudeOpen) step("¿Cómo quiere usar Claude?", "", btn("Con mi plan", () => choose("claude_app")), btn("Con clave de API", () => choose("api"), ""), btn("Volver", () => { claudeOpen = false; drawConn(); }, "link"));
    else { box.append(gptBtn(), cl, btn("Más opciones", () => setup(true), "link")); c.append(box); }
  } else if (mode === "chatgpt") {
    if (p && p.esperando) step("Termine en su navegador", "", btn("Cancelar", async () => { await api("chatgpt/cancelar"); loadGpt(); }, ""));
    else if (!gptOn()) step("Conecte ChatGPT", (p && p.problema) || "", gptBtn(), other);
    else { ready = true; if (store.get("craix.gpt.visto") !== "si") step("Está usando su plan de ChatGPT", "", btn("Entendido", () => { store.set("craix.gpt.visto", "si"); drawConn(); })); else if (gptError) step("ChatGPT", gptError, btn("Comprobar de nuevo", () => loadGpt())); }
  } else if (mode === "claude_app") {
    if (state && !state.claude_app) step("Instale la app de Claude", "", btn("Descargar", () => window.open("https://claude.com/download", "_blank", "noopener")), btn("Ya la instalé", () => loadState().then(showProvider), ""), other);
    else if (!appOn()) step("Conecte Claude con crAIX", appWait ? "Arrastre el archivo crAIX a la ventana de Claude y pulse «Instalar»." : "", btn(appWait ? "Mostrar el archivo" : "Conectar", appAdd), other);
    else step("Claude está conectado", "Pídale lo que necesite en su app. El trabajo se ve aquí.", btn("Abrir Claude", () => api("claude/abrir").catch(e => say(e.message))), btn("Conversar aquí", () => setup(true), ""));
  } else if (mode === "suscripcion") {
    if (subError) step("No se pudo comprobar su cuenta", subError, again, other);
    else if (!sub) c.append(el("div", "Comprobando su cuenta de Claude…", "load"));
    else if (sub.terminal.problema) step("Falta actualizar crAIX", sub.terminal.problema, again, other);
    else if (!sub.instalado) step("Falta instalar Claude Code", "Es el programa oficial que usa su cuenta de Claude. Instálelo y vuelva aquí.", btn("Ver cómo instalarlo", () => window.open("https://code.claude.com/docs/en/setup", "_blank", "noopener")), btn("Ya lo instalé", () => loadSub(true), ""), other);
    else if (!sub.sesion) step("Conecte su cuenta de Claude", "Se abre la página oficial en el navegador. Entre con su cuenta y vuelva aquí.", btn("Iniciar sesión", () => runTerm("entrar")), other);
    else {
      ready = true;
      if (!craixIn) step("Un último paso", "Permita que Claude use las herramientas de crAIX.", btn("Conectar", async e => { e.target.disabled = true; try { await api("mcp/agregar", { nombre: "crAIX" }); craixIn = true; } catch (x) { say(x.message); } drawConn(); }));
      else if (termAlive) c.append(btn("Volver a la conversación", () => { if (!termSession) return showTerm(true); showTerm(false); listen(termSession); }));
      else recent(c);
    }
  } else if (mode === "api" && p && !p.clave) {
    if ($("keyHere")) return;                       // no borrar lo que la persona está escribiendo
    const k = el("input"); k.id = "keyHere"; k.type = "password"; k.autocomplete = "off"; k.placeholder = "sk-ant-…"; k.setAttribute("aria-label", "Clave de API");
    step("Conecte la API de Claude", "Pago por uso, aparte de su plan.", btn("Conectar", async e => { if (!k.value.trim()) { k.focus(); return; } e.target.disabled = true; const v = k.value; await saveKey(v); if (provider().clave) k.remove(); e.target.disabled = false; drawConn(); }),
      btn("Crear una clave", () => window.open("https://platform.claude.com/settings/keys", "_blank", "noopener"), ""), other);
    c.querySelector(".acts").before(k);
  }
  else if (mode === "local" && p && !p.modelos.length) step("Falta abrir Ollama", p.aviso || "Ábralo en este equipo y compruebe de nuevo.", btn("Comprobar de nuevo", () => loadState().then(showProvider).catch(e => say(e.message))), other);
  else ready = true;
  if (sugs) sugs.classList.toggle("off", !ready);
  document.body.classList.toggle("notready", !ready);
}
$("subRefresh").onclick = () => loadSub(true);
$("subIn").onclick = () => runTerm("entrar"); $("subSwitch").onclick = () => runTerm("entrar");
$("subOut").onclick = () => { if (confirm("¿Cerrar la sesión de Claude Code en este equipo? También se cierra para las demás ventanas de Claude Code.")) runTerm("salir"); };
$("subModel").value = store.get("craix.claude.modelo"); $("subModel").onchange = () => store.set("craix.claude.modelo", $("subModel").value);

/* ---------------------------------------------------------------- terminal: Claude Code sin modificar, en una consola real */
/* La conversación se ve como chat (los eventos los arma transcript.py) y la consola sigue detrás. view: true, a la vista completa;
   "peek", un recuadro sobre el pie cuando Claude espera que se elija algo; false, detrás. */
let view = false, menuOpen = false, menuSkip = false, scanTimer = 0, echo = 0;
function showTerm(v) {
  view = v; const t = $("term"); t.hidden = !v && (!termAlive || mode !== "suscripcion"); t.classList.toggle("bg", !v); t.classList.toggle("peek", v === "peek"); document.body.classList.toggle("talking", v === true);
  $("termBack").textContent = v === "peek" ? "Ocultar" : "‹ Volver al chat"; if (v === "peek") $("termState").textContent = "Claude espera su respuesta";
  if (!t.hidden) startTerm();
  if (v) requestAnimationFrame(() => { size(); if (v === true) term.focus(); }); else drawConn();
  if (v === true) termState(termKind); drawSee();
}
function drawSee() { $("seeTerm").hidden = mode !== "suscripcion" || !termAlive; if (!termAlive && shrinking) shrunk(); else drawShrink(); }
/* Un permiso o una lista de Claude Code se responde en su propia consola: crAIX no interpreta las opciones ni elige. */
const MENU = /\b(enter to (confirm|select|submit|continue)|esc to (cancel|exit|reject|go back))\b/i;
function scan() {
  if (!term || mode !== "suscripcion") return;
  const b = term.buffer.active, rows = []; for (let i = 0; i < term.rows; i++) { const l = b.getLine(b.baseY + i), s = l && l.translateToString(true).trim(); if (s) rows.push(s); }
  const text = rows.join(" ").replace(/\s+/g, " "); menuOpen = termAlive && MENU.test(rows.slice(-8).join(" ").replace(/\s+/g, " "));
  $("trust").hidden = !menuOpen || !/trust/i.test(text);
  if (!menuOpen) { menuSkip = false; if (view === "peek") { showTerm(false); say(""); } }
  else if (!view && !menuSkip && ["claude", "continuar"].includes(termKind)) { clearTimeout(echo); echo = 0; showTerm("peek"); }
}
/* Lo enviado debe aparecer en la conversación; si no, se muestra la consola para que se vea qué pasó. */
function waitEcho(ms) { clearTimeout(echo); echo = setTimeout(() => { echo = 0; busy(false); if (!termAlive || view) return; showTerm(true); say("Claude no recibió el mensaje. Revise la terminal."); }, ms); }
function echoed() { clearTimeout(echo); echo = 0; }
const TERM = { claude: "Conversación con Claude", continuar: "Conversación con Claude", entrar: "Iniciar sesión", salir: "Cerrar sesión" };
let termKind = "claude";
function termState(kind) { termKind = kind; $("termState").textContent = TERM[kind] || TERM.claude; $("quick").hidden = !["claude", "continuar"].includes(kind); }
$("trustOk").onclick = () => { store.set("craix.claude.confianza", "si"); store.set("craix.claude.hubo", "si"); $("trust").hidden = true; size(); term.focus(); };
$("keys").append(...[["↑", "\x1b[A", "Subir"], ["↓", "\x1b[B", "Bajar"], ["Intro", "\r", "Elegir"], ["Esc", "\x1b", "Cancelar"]].map(([t, d, name]) => { const b = el("button", t); b.type = "button"; b.title = name; b.setAttribute("aria-label", name); b.onclick = () => { if (sock && sock.readyState === 1) sock.send(JSON.stringify({ t: "e", d })); }; return b; }));
$("seeTerm").onclick = () => showTerm(true);
let held = "";                       // lo que llegó antes de mostrar la terminal
function startTerm() {
  if (!term) {
    term = new Terminal({ fontFamily: "Consolas, monospace", fontSize: 13, cursorBlink: true, scrollback: 5000, theme: { background: "#0b1417", foreground: "#dfe9ec" } });
    fit = new FitAddon.FitAddon(); term.loadAddon(fit); term.open($("xterm"));
    let typed = false;               // Intro con algo escrito: una consulta. En los menús de Claude, no.
    term.onData(d => {
      if (d === "\r") { if (typed && !$("quick").hidden) sing(); typed = false; }
      else if (d === "\x03") typed = false;
      else if (d >= " " && d !== "\x7f" || d.startsWith("\x1b[200~")) typed = true;
    });
    term.onData(d => { if (sock && sock.readyState === 1) sock.send(JSON.stringify({ t: "e", d })); });
    // Ctrl+C copia si hay texto seleccionado; Ctrl+V pega (los archivos pegados se adjuntan por ruta).
    term.attachCustomKeyEventHandler(e => {
      if (e.type !== "keydown" || !e.ctrlKey || e.altKey) return true;
      if (e.key === "c" && term.hasSelection()) { navigator.clipboard.writeText(term.getSelection()); term.clearSelection(); return false; }
      return e.key !== "v";
    });
    term.onWriteParsed(() => { if (!scanTimer) scanTimer = setTimeout(() => { scanTimer = 0; scan(); }, 300); });
    new ResizeObserver(() => size()).observe($("xterm"));
    if (held) term.write(held); held = "";
  }
  connect(); size();
}
function size() {
  if (!fit || $("term").hidden || !$("xterm").clientHeight) return;
  fit.fit(); if (sock && sock.readyState === 1) sock.send(JSON.stringify({ t: "r", c: term.cols, f: term.rows }));
}
function connect() {
  if (sock && sock.readyState < 2) return;
  sock = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + withPase("/api/agent/terminal"));
  sock.onmessage = m => {
    const e = JSON.parse(m.data);
    const put = d => { if (term) term.write(d); else held += d; }, clear = () => { if (term) term.reset(); held = ""; };
    if (e.t === "s") put(e.d);
    else if (e.t === "nueva") { clear(); termAlive = true; menuOpen = menuSkip = false; size(); drawSee(); }
    else if (e.t === "estado") { clear(); termAlive = e.abierta; termSession = e.sesion || ""; if (e.abierta) { termState(e.modo); showTerm(["claude", "continuar"].includes(e.modo) ? view : true); size(); put(e.d); if (termSession && !source && mode === "suscripcion") listen(termSession); } else if (view) showTerm(false); drawConn(); drawSee(); }
    else if (e.t === "fin") {
      termAlive = false; put("\r\n\x1b[90mTerminó.\x1b[0m\r\n");
      if (e.modo === "entrar" || e.modo === "salir") { showTerm(false); setup(false); loadSub(true); }
      else if (echo) { echoed(); busy(false); showTerm(true); say("Claude se cerró antes de responder. Aquí se ve el motivo."); }
      else if (view === "peek") showTerm(false); else drawConn();
      drawSee();
    }
  };
  sock.onclose = () => { if (mode === "suscripcion") setTimeout(connect, 2000); };
}
/* Dónde íbamos: las últimas conversaciones con Claude Code, para retomarlas con un clic. */
async function recent(c) {
  const box = el("div", null, "recent"); c.append(box); let all = [];
  try { all = (await ask("conversaciones")).filter(x => x.proveedor === "claude_code"); } catch (e) { /* queda el botón general */ }
  if (!all.length) { if (store.get("craix.claude.hubo")) box.append(btn("Seguir la última conversación", () => runTerm("continuar"), "link")); return; }
  box.append(el("small", "Siga donde iba"));
  all.slice(0, 3).forEach(x => { const b = el("button"); b.type = "button"; b.append(icon("clock"), el("b", x.titulo), el("small", ago(x.actualizada))); b.onclick = () => resume(x); box.append(b); });
  if (all.length > 3) box.append(btn("Ver todas", () => history_(true), "link"));
}
function ago(t) { const d = new Date(t), m = (Date.now() - d) / 60000; return m < 2 ? "ahora" : m < 60 ? `hace ${Math.round(m)} min` : m < 1440 && d.getDate() === new Date().getDate() ? "hoy " + d.toTimeString().slice(0, 5) : d.toLocaleDateString("es-CO", { day: "numeric", month: "short" }); }
function resume(x) {
  if (x.carpeta) { $("folder").value = x.carpeta; header(x.carpeta); refreshPending(); }
  setup(false); showTerm(false); say(""); if (innerWidth < 821) history_(false);
  listen(x.id); if (window.histLoad) histLoad();            // se lee sin abrir Claude; al escribir, Claude la retoma
}
async function runTerm(kind, text = "", session = "") {
  if (termAlive && (!session || session !== termSession) && !confirm("Hay otra conversación abierta. ¿Cerrarla para seguir? Queda guardada en el historial.")) return false;
  const talk_ = kind === "claude" || kind === "continuar"; setup(false); say(""); termState(kind); $("term").hidden = false; startTerm(); showTerm(!talk_ || (kind === "continuar" && !session)); if ($("term").hidden) { $("term").hidden = false; size(); }
  try {
    const r = await api("terminal", { modo: kind, texto: text, sesion: session, carpeta: $("folder").value, modelo: $("subModel").value, sin_mcp: JSON.parse(store.get("craix.mcp.sin") || "[]"), columnas: term.cols, filas: term.rows });
    termSession = r.sesion || ""; termAlive = true; drawSee();
    if (talk_ && r.sesion) { if (r.sesion !== convId || !source) listen(r.sesion); if (r.enviado) { busy(true); waitEcho(45000); } else if (text) showTerm(true); }
    if (text && r.enviado) sing();
    if (text && !r.enviado) { await navigator.clipboard.writeText(text).catch(() => {}); say("Cuando Claude esté listo, pegue la instrucción con Ctrl+V y pulse Intro."); }
    if (kind === "claude" && store.get("craix.claude.confianza")) store.set("craix.claude.hubo", "si");
    if (window.histLoad) histLoad(); if (view === true) term.focus(); return true;
  } catch (e) {
    showTerm(false); say(e.message.replace("CARPETA_NO_AUTORIZADA: ", "")); $("allow").hidden = !e.message.includes("CARPETA_NO_AUTORIZADA");
    if (!$("allow").hidden) setup(true, "dir"); return false;
  }
}
/* Lo que la persona escribe abre Claude Code con esa instrucción o, si esta conversación ya está abierta, se teclea en él. */
async function talk(text) {
  if (shrinking) { say("Claude está resumiendo la conversación. Su mensaje queda aquí: envíelo en un momento."); return false; }
  if (!sub || !sub.sesion) { say(sub ? "Primero conecte su cuenta de Claude." : "Todavía se está comprobando su cuenta."); return false; }
  const paths = chips.map(a => `"${a.ruta}"`).join(" "), full = [text, paths].filter(Boolean).join(" ");
  if (chips.some(a => a.subiendo)) { say("Espere a que termine de copiarse el adjunto."); return false; }
  const done = () => { chips = []; drawChips(); return true; };
  const mine = started && convId.length === 36 ? convId : "";
  if (termAlive && mine && mine === termSession) {
    if (menuOpen) { menuSkip = false; showTerm("peek"); say("Primero responda lo que Claude pregunta."); return false; }
    const order = full.startsWith("/"); if (!order) busy(true); say("");
    try { await api("terminal/mensaje", { texto: full, sesion: mine }); } catch (e) { busy(false); say(e.message); return false; }
    if (order) { if (!view) showTerm("peek"); } else { sing(); waitEcho(15000); }
    return done();
  }
  return await runTerm(mine ? "continuar" : "claude", full, mine) && done();
}
function termPaste(text) { if (!termAlive || !term) return false; term.paste(text); term.focus(); say("Pulse Intro para enviarlo."); setTimeout(() => say(""), 5000); return true; }
/* Corregir un mensaje: Claude Code muestra los suyos y se elige a cuál volver; el texto queda listo para cambiarlo. */
async function rewind(text) {
  if (!$("busy").hidden) return say("Claude está trabajando. Pulse «Detener» antes de corregir un mensaje.");
  if (!termAlive || termSession !== convId) return say("Para corregir un mensaje, primero siga la conversación con Claude: escriba algo y envíelo.");
  try { await api("terminal/mensaje", { texto: "/rewind", sesion: convId }); } catch (e) { return say(e.message); }
  if (text) { $("text").value = text; grow(); } say("Elija en el recuadro el mensaje al que quiere volver. Su texto queda en el cuadro para corregirlo y enviarlo.");
}
async function newTalk() { if (termAlive) { if (!$("busy").hidden && !confirm("¿Cerrar esta conversación y empezar otra? Queda guardada en el historial.")) return; await api("terminal/cerrar").catch(e => say(e.message)); termAlive = false; } echoed(); showTerm(false); await fresh().catch(e => say(e.message)); $("text").focus(); }
$("termBack").onclick = () => { if (view === "peek") menuSkip = true; showTerm(false); };
$("termStop").onclick = () => api("terminal/cerrar").then(() => { termAlive = false; showTerm(false); }).catch(e => say(e.message));
$("quick").append((() => { const b = el("button", "Decisiones"); b.type = "button"; b.id = "trayBtn"; b.hidden = true; b.onclick = () => deck(true); return b; })(), ...SUGS.map(([ic, t, text]) => { const b = el("button", t); b.type = "button"; b.onclick = () => text ? termPaste(text) : directForm({}); return b; }),
  (() => { const b = el("button", "Corregir un mensaje"); b.type = "button"; b.title = "Claude Code le muestra sus mensajes para volver a uno y seguir desde ahí"; b.onclick = () => { if (termPaste("/rewind")) say("Pulse Intro, elija el mensaje con las flechas y vuelva a pulsar Intro."); }; return b; })(),
  (() => { const b = el("button", "Adjuntar"); b.type = "button"; b.onclick = () => $("attach").click(); return b; })());

/* ---------------------------------------------------------------- MCP */
const MSTATE = { conectado: "● Conectado", requiere_sesion: "Falta iniciar sesión (/mcp en la terminal)", error: "No responde", por_aprobar: "Por aprobar", desactivado: "Desactivado", sin_comprobar: "Se comprueba al empezar la primera conversación" };
async function loadMcp(again) {
  $("mcpNote").textContent = "Consultando los servidores de Claude Code…";
  let r; try { r = await ask("mcp" + (again ? "?actualizar=true" : "")); } catch (e) { $("mcpNote").textContent = e.message; return; }
  const off = new Set(JSON.parse(store.get("craix.mcp.sin") || "[]"));
  $("mcpNote").textContent = "Apague los que no necesite: Claude gasta menos.";
  $("mcpList").replaceChildren(...r.servidores.map(s => {
    const li = el("li"), d = el("div"), c = el("input"), x = el("button", "Quitar", "no"); c.type = "checkbox"; c.style.width = "auto"; c.checked = !off.has(s.nombre); c.setAttribute("aria-label", "Usar " + s.nombre);
    c.onchange = () => { c.checked ? off.delete(s.nombre) : off.add(s.nombre); store.set("craix.mcp.sin", JSON.stringify([...off])); };
    d.append(el("b", s.nombre), el("div", `${MSTATE[s.estado] || s.estado} · ${s.destino}`, "muted")); x.hidden = !/^[\w-]+$/.test(s.nombre);
    x.onclick = async () => { if (!confirm(`¿Quitar «${s.nombre}» de Claude Code en este equipo?`)) return; try { await api("mcp/quitar", { nombre: s.nombre }); loadMcp(true); } catch (e) { say(e.message); } };
    li.append(c, d, x); return li;
  }));
  const again2 = el("li"), b = el("button", "Actualizar estado"); b.onclick = () => loadMcp(true); again2.append(b);
  if (!r.craix) { const add = el("button", "Conectar crAIX a Claude Code", "ok"); add.onclick = async () => { add.disabled = true; try { await api("mcp/agregar", { nombre: "crAIX" }); loadMcp(true); } catch (e) { say(e.message); add.disabled = false; } }; again2.append(add); }
  $("mcpList").append(again2);
  $("toolSum").textContent = `Qué puede hacer el agente en crAIX (${r.herramientas.length})`;
  $("toolList").replaceChildren(...r.herramientas.map(t => { const li = el("li"), d = el("div"); d.append(el("b", t.nombre), el("div", t.descripcion, "muted")); li.append(d); return li; }));
}
$("mcpAdd").onclick = async () => { try { await api("mcp/agregar", { nombre: $("mcpName").value, destino: $("mcpTarget").value }); $("mcpName").value = $("mcpTarget").value = ""; say(""); loadMcp(true); } catch (e) { say(e.message); } };

/* ---------------------------------------------------------------- equipo */
const mins = s => s == null ? "—" : s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`;
async function machine() {
  if ($("setup").hidden || !$("tab-pc").open) { clearInterval(pcTimer); return; }
  if (document.hidden) return;
  let d; try { d = await ask("equipo"); } catch (e) { return; }
  const meter = (name, value, pct) => { const m = el("div", null, "meter"), i = el("i"), u = el("u"); u.style.width = Math.min(100, pct || 0) + "%"; if (pct > 88) u.className = "hot"; i.append(u); m.append(el("div", name, "muted"), el("b", value), i); return m; };
  const g = d.gpu, gb = x => (x / 1024).toFixed(1), out = [meter("CPU", `${Math.round(d.cpu)} %`, d.cpu), meter("Memoria", `${d.ram_gb} de ${d.ram_total_gb} GB`, d.ram_pct)];
  if (g) out.push(meter("GPU · " + g.nombre.replace("NVIDIA GeForce ", ""), `${g.uso ?? "—"} %`, g.uso), meter("Memoria de la GPU", `${gb(g.vram_mb)} de ${gb(g.vram_total_mb)} GB`, 100 * g.vram_mb / g.vram_total_mb), meter("Temperatura de la GPU", `${g.temperatura ?? "—"} °C`, g.temperatura));
  d.tareas.forEach(t => { const m = meter(t.nombre, `${Math.round(t.avance * 100)} %`, t.avance * 100); m.className = "meter task"; m.querySelectorAll(".hot").forEach(x => { x.className = ""; }); m.append(el("div", `${t.detalle} · lleva ${mins(t.transcurrido_s)} · falta ${mins(t.falta_s)}`, "muted")); out.push(m); });
  if (!d.tareas.length) out.push(el("div", "Sin trabajos en curso.", "muted task"));
  $("pc").replaceChildren(...out);
}

/* ---------------------------------------------------------------- historial */
let hist = [];
async function histLoad() { if (!$("side").classList.contains("open")) return; try { hist = await ask("conversaciones"); drawHist(); } catch (e) { say(e.message); } }
function drawHist() {
  const q = $("histFind").value.trim().toLowerCase(), rows = hist.filter(c => !q || (c.titulo + " " + c.carpeta).toLowerCase().includes(q));
  $("histList").replaceChildren(...rows.map(c => {
    const cc = c.proveedor === "claude_code", li = el("li", null, c.id === convId || (cc && c.en_curso) ? "on" : ""), o = el("button", null, "open"), ren = el("button", "✎", "mini"), del = el("button", "🗑", "mini");
    o.append(el("b", c.titulo || "Sin título"), el("small", `${c.en_curso ? (cc ? "● abierta · " : "● trabajando · ") : ""}${cc ? "Claude Code · " : ""}${c.carpeta ? base(c.carpeta) + " · " : ""}${c.actualizada.slice(0, 16).replace("T", " ")}`));
    o.onclick = async () => {
      const k = MODE_OF[c.proveedor];
      try { if (mode !== k) { await choose(k); if (mode !== k) return; } if (cc) { if (innerWidth <= 820) history_(false); return await resume(c); } if (c.modelo) store.set("craix.chat.modelo." + c.proveedor, c.modelo); showProvider(); await openConv(c.id); if (innerWidth <= 820) history_(false); } catch (e) { say(e.message); }
    };
    ren.title = "Cambiar el nombre"; ren.setAttribute("aria-label", "Cambiar el nombre de " + c.titulo); ren.onclick = async () => { const t = prompt("Nombre de la conversación", c.titulo); if (t) { try { await api("renombrar", { id: c.id, titulo: t }); } catch (e) { say(e.message); } histLoad(); } };
    del.title = "Borrar"; del.setAttribute("aria-label", "Borrar " + c.titulo); del.onclick = async () => { if (!confirm(cc ? `¿Quitar «${c.titulo}» de esta lista? Claude Code conserva la conversación.` : `¿Borrar la conversación «${c.titulo}»? Las propuestas y archivos de la campaña se conservan.`)) return; try { await api("borrar", { id: c.id }); if (c.id === convId) await fresh(); } catch (e) { say(e.message); } histLoad(); };
    li.append(o, ren, del); return li;
  }), ...(rows.length ? [] : [el("li", "No hay conversaciones.", "muted")]));
}
function history_(open) { $("side").classList.toggle("open", open); $("histBtn").setAttribute("aria-expanded", open); if (open) histLoad(); }
$("histBtn").onclick = () => history_(!$("side").classList.contains("open"));
$("histFind").oninput = drawHist;

$("decOpen").onclick = () => deck(true);
$("closeDock").onclick = () => window.parent.postMessage({ craix: "cerrar" }, location.origin);

/* ---------------------------------------------------------------- inicio */
(async () => {
  $("wide").hidden = $("closeDock").hidden = window.top === window; welcome();
  $("who").value = store.get("craix.agente.quien") || store.get("craix.reviewer");
  try {
    const [s, last, st] = await Promise.all([post("/api/agent/persona/estado", {}), fetch("/api/agent/ultima").then(r => r.json()), ask("estado?ollama=false")]);
    state = st; if (state.problema) say(state.problema);
    s.carpetas.forEach(f => { const o = el("option"); o.value = f; $("known").append(o); });
    $("folder").value = new URLSearchParams(location.search).get("carpeta") || last.carpeta || s.carpetas[0] || "";
    header($("folder").value);
    const c = state.conversacion;
    // Sin elección previa, la persona escoge la IA en el inicio. La API nunca se activa sola.
    setMode(state.modo || (c && MODE_OF[c.proveedor]) || "");
    if (mode === "local") { await loadState(); showProvider(); }
    if (c && PROV[mode] === c.proveedor) { $("folder").value = c.carpeta; if (c.modelo) store.set("craix.chat.modelo." + c.proveedor, c.modelo); showProvider(); listen(c.id); }
  } catch (e) { say(e.message); }
  askZone(); pollDirect(); refreshPending(); jobs().catch(() => {}); if (new URLSearchParams(location.search).get("revisar")) deck(true); if (new URLSearchParams(location.search).get("ajustes")) setup(true);
  setInterval(() => { jobs().catch(() => {}); if (!document.hidden) refreshPending(); }, 5000);
  setInterval(() => fetch("/api/agent/ping").catch(() => {}), 60000);     // crAIX no se cierra mientras el chat esté abierto
})();
