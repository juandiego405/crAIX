// Animaciones de cierre de etapa (paujil): se muestran una vez, a pantalla completa, justo antes de la pantalla
// «¿Continuamos…?» de Procesar, Revisar e Identificar especies. Al terminar (o con «Saltar», Esc o un clic)
// se desvanecen y queda la pantalla de siempre, que ya está dibujada debajo.
(function () {
  const CLIPS = {
    proceso: { src: "/static/anim/proceso_finalizado.mp4", label: "Proceso finalizado", bg: "#EEF4F2" },
    revision: { src: "/static/anim/proceso_revisado.mp4", label: "Proceso revisado", bg: "#EFF4F2" },
    identificacion: { src: "/static/anim/identificacion_finalizada.mp4", label: "Identificación finalizada", bg: "#EDEEEB" },
  };
  const OFF = "craix.anim.off";
  const ls = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* sin almacenamiento */ } },
  };
  let playing = null;

  function folder() { const f = document.getElementById("folderInput"); return f ? f.value.trim().replace(/\//g, "\\").replace(/\\+$/, "").toLowerCase() : ""; }
  const open = new Set();                                // etapas que esta página vio con pendientes

  // Revisar e Identificar se celebran una vez por carpeta, y solo si se terminaron con esta página abierta: al abrir crAIX en una
  // campaña ya terminada, o al corregir algo después, no se repite. Un procesamiento nuevo permite celebrarlas otra vez (forget).
  // kind: proceso | revision | identificacion · key: solo en proceso, el trabajo que terminó
  // view: id de la pantalla en la que debe verse; si no está a la vista, se espera a la próxima vez.
  function celebrate(kind, key, view) {
    const clip = CLIPS[kind];
    if (!clip || playing) return false;
    const v = document.getElementById(view);
    if (!v || v.hidden) return false;
    const seenKey = `craix.anim.${kind}.${folder()}`;
    if (key ? ls.get(seenKey) === String(key) : ls.get(seenKey) || !open.has(seenKey)) return false;
    ls.set(seenKey, String(key || "1"));                 // una sola vez
    if (ls.get(OFF) === "1") return false;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
    play(clip);
    return true;
  }

  function play(clip) {
    const ov = document.createElement("div");
    ov.className = "craix-anim";
    ov.style.background = clip.bg;                       // mismo fondo que el video: sin bordes visibles
    ov.setAttribute("role", "dialog");
    ov.setAttribute("aria-label", clip.label);
    ov.innerHTML = `<video src="${clip.src}" playsinline preload="auto" style="background:${clip.bg}"></video>
      <div class="craix-anim-bar"><label><input type="checkbox"> No volver a mostrar animaciones</label>
      <button type="button" class="craix-anim-skip">Saltar ›</button></div>`;
    document.body.appendChild(ov);
    const video = ov.querySelector("video");
    playing = ov;
    let closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      if (ov.querySelector("input").checked) ls.set(OFF, "1");
      document.removeEventListener("keydown", onKey, true);
      ov.classList.add("out");
      setTimeout(() => { video.pause(); ov.remove(); playing = null; }, 450);
    };
    const onKey = (e) => { if (e.key === "Escape" || e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); close(); } };
    document.addEventListener("keydown", onKey, true);
    ov.querySelector(".craix-anim-skip").addEventListener("click", close);
    video.addEventListener("click", close);
    video.addEventListener("ended", () => setTimeout(close, 350));
    video.addEventListener("error", close);
    requestAnimationFrame(() => ov.classList.add("in"));
    // con sonido si el navegador lo permite (hubo un clic en la página); si no, sin sonido
    video.play().catch(() => { video.muted = true; video.play().catch(close); });
    setTimeout(close, 20000);                            // red de seguridad: nunca queda tapando la app
  }

  celebrate.pending = (kind) => { open.add(`craix.anim.${kind}.${folder()}`); };
  // Olvida qué animaciones ya se vieron en la carpeta actual (se llama cuando la carpeta vuelve a estar sin procesar).
  celebrate.forget = function () {
    Object.keys(CLIPS).forEach((k) => { try { localStorage.removeItem(`craix.anim.${k}.${folder()}`); } catch (e) { /* */ } });
  };
  window.craixCelebrate = celebrate;
})();
