/* Idioma de la pantalla. crAIX está escrito en español: esta capa cambia lo que se lee, justo antes de que se vea, con el diccionario de idiomas/<código>.json.
   Nunca toca lo que escribe la persona ni lo que se guarda. La regla para traducir es la misma de idioma.py. */
(function () {
  const L = window.CRAIX_IDIOMA, lang = L.codigo, seen = new Map(), source = new WeakMap(), done = new WeakMap();
  const ATTRS = ["title", "placeholder", "aria-label", "alt", "data-tip"], SKIP = "script,style,textarea,code,pre,.ai,.me,[data-original]";
  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&"), letters = /\p{L}{2}/u;
  const exact = new Map([...Object.entries(L.textos).filter(([k]) => !k.includes("{")), ...Object.entries(L.especies)]);
  const folded = new Map([...exact].map(([k, v]) => [k.toLowerCase(), v]));
  // Un fragmento hecho solo de estas palabras («{1} de {2}») vale entre cifras o nombres conocidos, no dentro de una frase.
  const SMALL = new Set("a al ante antes ahora así con cada de del desde después e el ella en entre es ese esta este está hasta hay la las lo los más me menos mi muy no o para pero por porque que qué se según ser si sí sin sobre solo son su sus también tan un una uno usted y ya fue como cuando donde sea".split(" "));
  const ENDS = { es: "s", n: "" };                                  // archivo{s}, animal{es}, queda{n}
  const sure = (g) => !letters.test(g) || exact.has(g) || folded.has(g.toLowerCase());
  const shapes = Object.entries(L.textos).filter(([k]) => k.includes("{")).map(([k, v]) => {
    const p = k.split(/\{\d+\}/); return { core0: k, core: p.reduce((a, b) => (b.length > a.length ? b : a)), n: p.join("").length, rx: new RegExp(`^${p.map((x, n) => esc(x) + (n === p.length - 1 ? "" : /\p{L}{2}$/u.test(x) && !/^\p{L}/u.test(p[n + 1]) ? "([\\p{L}\\p{N}_]{0,3})" : "([\\s\\S]*?)")).join("")}$`, "u"), to: v, weak: (p.join(" ").match(/\p{L}+/gu) || []).every((w) => SMALL.has(w.toLowerCase())) };
  }).sort((a, b) => b.n - a.n);
  const PIECES = / [·•|] /;                                        // un dato no trae «a · b»: eso se corta antes
  const CUTS = [/( [·•|] | {3}\| {3}|\n+)/, /((?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡0-9]))/, /(: )/, /(, )/];
  function find(s, deep) {
    let hit = exact.get(s); if (hit !== undefined) return hit;
    hit = folded.get(s.toLowerCase());
    if (hit !== undefined) return s === s.toUpperCase() && s.length > 3 ? hit.toUpperCase() : s[0] !== s[0].toLowerCase() ? hit[0].toUpperCase() + hit.slice(1) : /^.\p{Lu}/u.test(hit) ? hit : hit[0].toLowerCase() + hit.slice(1);
    if (deep > 4 || !letters.test(s)) return s;
    for (const f of shapes) {
      if (!s.includes(f.core)) continue;
      const m = f.rx.exec(s); if (!m || (f.weak && !m.slice(1).every((g) => sure(g.trim()))) || (PIECES.test(m.slice(1).join("")) && !PIECES.test(f.core0))) continue;
      const got = m.slice(1).map((g) => { const c = g.trim(); if (/^\p{L}{1,2}$/u.test(g)) return ENDS[g] ?? g; return c ? g.replace(c, () => find(c, deep + 1)) : g; });
      return f.to.replace(/\{(\d+)\}/g, (_, n) => got[n - 1] ?? "");
    }
    for (const cut of CUTS) {
      const bits = s.split(cut);
      if (bits.length > 1) { const next = bits.map((b, n) => (n % 2 || !b ? b : find(b, deep + 1))); if (next.some((b, n) => b !== bits[n]) && (cut !== CUTS[2] || next[0] !== bits[0]) && (cut !== CUTS[3] || bits.every((b, n) => next[n] !== b || sure(b)))) return next.join(""); }
    }
    let m = /^([^\p{L}\p{N}_]*[\d.,]+(?:\s?%)?\s+(?:\/\s*[\d.,]+\s+)?)([\s\S]+)$/u.exec(s);
    if (m) return m[1] + find(m[2], deep + 1);
    m = /^([^\p{L}\p{N}_¿¡«(]+)([\s\S]+)$/u.exec(s) || /^([\s\S]+?)(\s?[(][^()]*[)]|[:.…✓✕→›]+)$/.exec(s);
    if (m) { const a = m[1].trimEnd(); return (a ? find(a, deep + 1) : "") + m[1].slice(a.length) + find(m[2], deep + 1); }
    return s;
  }
  // «3 mar» y «50,0 %», como se escriben en ese idioma.
  const local = (s) => { s = s.replace(/(?<=\d )(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\b/g, (m) => exact.get(m) ?? m); return lang === "en" ? s.replace(/(?<![\d,.])(\d+),(\d{1,2})(?![\d,])/g, "$1.$2") : s; };
  function T(text) {
    text = String(text ?? ""); if (lang === "es") return text; if (!letters.test(text)) return local(text);
    const core = text.trim().replace(/[^\S\n]*\n[^\S\n]*|\s+/g, (x) => (/\n\s*\n/.test(x) ? "\n\n" : " "));
    let to = seen.get(core);
    if (to === undefined) { if (seen.size > 20000) seen.clear(); to = find(local(core), 0); seen.set(core, to); }
    return to === core ? text : text.match(/^\s*/)[0] + to + text.match(/\s*$/)[0];
  }
  window.T = T;
  // Lo que decía en español: para el código que pregunta por el texto de un botón.
  window.craixOriginal = (el) => { let s = ""; const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); while (w.nextNode()) { const n = w.currentNode; s += done.get(n) === n.data ? source.get(n) : n.data; } return s; };
  const change = (value) => fetch("/api/idioma", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ idioma: value }) });
  window.craixIdioma = { codigo: lang, nombres: L.nombres, cambiar: async (v) => { const r = await change(v); if (r.ok) location.reload(); return r.ok; } };
  if (lang === "es") return;

  document.documentElement.lang = lang;
  const region = { en: "en-US", pt: "pt-BR", fr: "fr-FR" }[lang];
  for (const [P, f] of [[Number, "toLocaleString"], [Date, "toLocaleString"], [Date, "toLocaleDateString"], [Date, "toLocaleTimeString"]]) {
    const old = P.prototype[f]; P.prototype[f] = function (l, o) { return old.call(this, typeof l === "string" && l.startsWith("es") ? region : l, o); };
  }
  const Names = Intl.DisplayNames; Intl.DisplayNames = function (l, o) { return new Names([lang, ...[].concat(l)], o); };
  for (const f of ["confirm", "alert"]) { const old = window[f].bind(window); window[f] = (m) => old(T(m)); }

  function text(n) {
    if (done.get(n) === n.data) return;
    const to = T(n.data); if (to === n.data) return;
    source.set(n, n.data); done.set(n, to); n.data = to;
  }
  function attrs(el) { for (const a of ATTRS) { const v = el.getAttribute(a); if (v) { const to = T(v); if (to !== v) el.setAttribute(a, to); } } }
  function walk(root) {
    if (root.nodeType === 3) { if (root.parentElement && !root.parentElement.closest(SKIP)) text(root); return; }
    if (root.nodeType !== 1 || root.closest(SKIP)) return;
    attrs(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, { acceptNode: (n) => (n.nodeType === 1 && n.matches(SKIP) ? (n.localName === "textarea" && attrs(n), NodeFilter.FILTER_REJECT) : NodeFilter.FILTER_ACCEPT) });
    while (w.nextNode()) { const n = w.currentNode; if (n.nodeType === 3) text(n); else attrs(n); }
  }
  new MutationObserver((list) => {
    for (const m of list) {
      if (m.type === "childList") m.addedNodes.forEach(walk);
      else if (m.type === "characterData") walk(m.target);
      else if (!m.target.closest(SKIP)) { const v = m.target.getAttribute(m.attributeName); if (v) { const to = T(v); if (to !== v) m.target.setAttribute(m.attributeName, to); } }
    }
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  document.addEventListener("DOMContentLoaded", () => walk(document.body));
})();
