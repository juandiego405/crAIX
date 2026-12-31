// crAIX - Centro de ayuda, la parte sin pantalla: lee los artículos, busca y agrupa eventos (también la usan las pruebas, con Node)
(function (root) {
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const flat = (t) => String(t).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const words = (t) => flat(t).match(/[a-z0-9]+/g) || [];

  function parse(text) {
    return text.replace(/\r/g, "").split(/^# (?=[\w-]+ \|)/m).slice(1).map((part) => {
      const [head, ...rest] = part.split("\n"), [id, titulo, seccion] = head.split("|").map((x) => x.trim()), a = { id, titulo, seccion, busca: "", vista: [], ver: [] };
      let k = 0;
      for (let m; (m = /^(busca|vista|ver): (.*)$/.exec(rest[k] || "")); k++) a[m[1]] = m[1] === "busca" ? m[2] : m[2].split(",").map((x) => x.trim());
      a.cuerpo = rest.slice(k).join("\n").trim();
      return a;
    });
  }

  // «Nombre» de algo de la pantalla: se ve en negrita, sin comillas, y si se sabe dónde está es un enlace que lleva allá
  let places = {};
  const setPlaces = (p) => { places = p; };
  const names = (t, links = true) => esc(t).replace(/«([^»]+)»/g, (_, n) => (links && places[n] ? `<button type="button" class="hp-ui" data-place="${n}" title="Mostrármelo en pantalla">${n}</button>` : `<b class="hp-ui">${n}</b>`));
  const inline = (t) => names(t).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\*(.+?)\*/g, "<i>$1</i>");
  function html(text) {
    return text.split(/\n{2,}/).map((block) => {
      const rows = block.split("\n"), items = (re) => rows.map((r) => `<li>${inline(r.replace(re, ""))}</li>`).join("");
      if (/^\{\{(\w+)\}\}$/.test(block)) return `<div class="hp-sim" data-sim="${block.slice(2, -2)}"></div>`;
      if (block.startsWith("```")) return `<pre>${esc(rows.slice(1, -1).join("\n"))}</pre>`;
      if (block.startsWith("> ")) return `<p class="hp-note">${inline(rows.map((r) => r.replace(/^> /, "")).join(" "))}</p>`;
      if (block.startsWith("- ")) return `<ul>${items(/^- /)}</ul>`;
      if (/^\d+\. /.test(block)) return `<ol>${items(/^\d+\. /)}</ol>`;
      if (/^`[^`]+`$/.test(block)) return `<p class="hp-formula">${esc(block.slice(1, -1))}</p>`;
      if (block.startsWith("|")) {
        const cells = (r, tag) => `<tr>${r.split("|").slice(1, -1).map((c) => `<${tag}>${inline(c.trim())}</${tag}>`).join("")}</tr>`;
        return `<div class="hp-table"><table><thead>${cells(rows[0], "th")}</thead><tbody>${rows.slice(2).map((r) => cells(r, "td")).join("")}</tbody></table></div>`;
      }
      return `<p>${inline(rows.join(" "))}</p>`;
    }).join("");
  }

  // ------------------------------------------------ buscador: palabras, sinónimos (campo «busca») y errores de escritura
  const SKIP = new Set("como donde cuando cual que quiero puedo puede hago hacer para por con sin los las del una uno unos mis sus esta este esto hay mas muy craix programa necesito favor ver son".split(" "));
  const WEAK = new Set("animal cambiar cambio agregar agrego poner usar buscar sacar".split(" "));      // solas no dicen de qué se trata
  function typo(a, b, max) {                     // distancia de edición, con las letras vecinas cambiadas como un solo error
    if (Math.abs(a.length - b.length) > max) return false;
    let old = null, prev = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const row = [i];
      for (let j = 1; j <= b.length; j++) {
        row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] !== b[j - 1]));
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) row[j] = Math.min(row[j], old[j - 2] + 1);
      }
      old = prev; prev = row;
    }
    return prev[b.length] <= max;
  }
  function like(q, w) {
    if (q === w) return 1;
    if (w.startsWith(q)) return .9;
    const n = Math.min(q.length, w.length);
    if (n >= 5 && q.slice(0, Math.max(5, n - 3)) === w.slice(0, Math.max(5, n - 3))) return .8;      // procesar, procesamiento
    return q.length >= 5 && typo(q, w, q.length >= 8 ? 2 : 1) ? .6 : 0;
  }
  const best = (q, list) => list.reduce((m, w) => (m === 1 ? 1 : Math.max(m, like(q, w))), 0);
  function search(docs, text) {
    const all = words(text).filter((w) => w.length > 1), ask = all.filter((w) => w.length > 2 && !SKIP.has(w)), firm = ask.filter((w) => !WEAK.has(w)), use = firm.length ? firm : ask.length ? ask : all, extra = ask.filter((w) => !use.includes(w));
    if (!use.length) return [];
    return docs.map((d) => {
      d._t = d._t || words(d.titulo); d._b = d._b || words(d.busca); d._c = d._c || new Set(words(d.cuerpo || (d.pasos || []).join(" ")));
      let score = 0, hit = 0;
      for (const q of use) {
        const s = 3 * best(q, d._t) + 2 * best(q, d._b) + (d._c.has(q) ? .5 : 0);
        if (s) hit++; score += s;
      }
      for (const q of extra) score += best(q, d._t) + best(q, d._b);      // «cambiar» desempata, pero no basta
      return { d, score: hit * 2 >= use.length ? score * hit / use.length : 0 };
    }).filter((x) => x.score > 0).sort((a, b) => b.score - a.score).filter((x, i, l) => x.score >= l[0].score * .3).slice(0, 12).map((x) => x.d);
  }

  // Misma regla que ecology/episodes.py, con registros sin duración
  function events(times, gap, chained) {
    const out = [];
    for (const t of times) { const g = out[out.length - 1]; if (g && t - (chained ? g[g.length - 1] : g[0]) < gap) g.push(t); else out.push([t]); }
    return out;
  }

  const lib = { esc, parse, html, search, events, names, setPlaces };
  if (typeof module !== "undefined") module.exports = lib; else root.ayudaTexto = lib;
})(this);
