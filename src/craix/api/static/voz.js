/* Dictado: el micrófono graba, crAIX lo pasa a texto en este equipo y el texto queda en el cuadro para revisarlo. Nunca se envía solo. */
"use strict";
(function () {
  const b = $("mic"), box = $("text"), hear = $("hear"), LIMIT = 300;
  let rec = null, stream = null, clock = 0, drop = false, busyNow = false;
  const paint = (state, label, note) => { b.className = "icon " + state; b.title = label; b.setAttribute("aria-label", label); b.setAttribute("aria-pressed", String(state === "rec")); hear.hidden = !note; if (hear.textContent !== (note || "")) hear.textContent = note || ""; };
  const idle = () => { busyNow = false; b.disabled = false; paint("", "Dictar con el micrófono"); };
  const mmss = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  const wait = ms => new Promise(r => setTimeout(r, ms));

  /* El modelo se baja una sola vez, si la persona acepta. */
  async function ready() {
    let s = await ask("voz");
    if (s.listo) return true;
    if (!s.bajando && !confirm(`Para dictar hace falta descargar una sola vez el reconocimiento de voz (${(s.mb / 1000).toFixed(1).replace(".", ",")} GB).\n\nDespués funciona sin internet y su voz no sale de este equipo. ¿Descargarlo ahora?`)) return false;
    s = await api("voz/descargar"); b.disabled = true;
    while (s.bajando) { paint("work", "Descargando el reconocimiento de voz", `Descargando la voz: ${Math.round(s.avance * 100)} %. Puede seguir escribiendo.`); await wait(1000); s = await ask("voz"); }
    if (!s.listo) throw new Error(s.error || "No se pudo descargar el reconocimiento de voz.");
    idle(); say("El dictado está listo. Pulse el micrófono y hable."); return false;
  }

  async function start() {
    if (busyNow) return;
    busyNow = true; say("");
    try {
      if (!await ready()) return idle();
      if (!navigator.mediaDevices || !window.MediaRecorder) throw new Error("Este navegador no permite grabar. Abra crAIX en Edge o Chrome.");
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (e) {
      idle();
      return say({ NotAllowedError: "El navegador tiene bloqueado el micrófono. Pulse el candado junto a la dirección y permita el micrófono.", NotFoundError: "No se encontró ningún micrófono en este equipo.", NotReadableError: "Otro programa está usando el micrófono." }[e.name] || e.message);
    }
    const parts = [], from = Date.now(), tick = () => { const s = Math.floor((Date.now() - from) / 1000); paint("rec", "Terminar de dictar", `Escuchando… ${mmss(s)}. Pulse otra vez para terminar (Esc cancela).`); if (s >= LIMIT) stop(); };
    api("voz/preparar").catch(() => { /* se dirá al pasar la voz a texto */ });      // carga mientras la persona habla
    drop = false; rec = new MediaRecorder(stream);
    rec.ondataavailable = e => { if (e.data.size) parts.push(e.data); };
    rec.onstop = () => { clearInterval(clock); stream.getTracks().forEach(t => t.stop()); const type = rec.mimeType; rec = null; if (drop) idle(); else write(new Blob(parts, { type })); };
    rec.start(); tick(); clock = setInterval(tick, 500);
  }
  const stop = cancel => { if (rec && rec.state !== "inactive") { drop = !!cancel; rec.stop(); } };

  async function write(audio) {
    b.disabled = true; paint("work", "Pasando la voz a texto", "Pasando la voz a texto…");
    try {
      const r = await fetch("/api/agent/chat/voz?carpeta=" + encodeURIComponent($("folder").value), { method: "POST", body: audio }), d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || "Error " + r.status);
      if (d.datos.texto) put(d.datos.texto); else say("No se oyó ninguna palabra. Revise el micrófono y vuelva a intentarlo.");
    } catch (e) { say(e.message); }
    idle();
  }
  /* Se agrega donde está el cursor, sin borrar lo ya escrito. */
  function put(t) {
    const a = box.selectionStart, z = box.selectionEnd, before = box.value.slice(0, a), after = box.value.slice(z);
    box.setRangeText((before && !/\s$/.test(before) ? " " : "") + t + (after && !/^\s/.test(after) ? " " : ""), a, z, "end");
    grow(); box.focus();
  }

  b.onclick = () => rec ? stop() : start();
  document.addEventListener("keydown", e => { if (e.key === "Escape" && rec) { e.preventDefault(); e.stopPropagation(); stop(true); } }, true);
  window.addEventListener("pagehide", () => stop(true));
  idle();
})();
