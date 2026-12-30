"""
Ventana de inicio: el ave de crAIX gira mientras el programa carga y se cierra cuando la pagina ya se ve.

Corre en un proceso aparte (importar los modelos detendria la animacion) y solo usa tkinter y Pillow, para salir enseguida.
El programa le escribe por su entrada: «texto …», «abrir URL», «fin». Si crAIX se cierra o falla, la tuberia se corta y la
ventana tambien se va: nunca queda sola en pantalla.
"""

from __future__ import annotations

import math
import subprocess
import sys
import time
from pathlib import Path

FLAG = "--inicio"
STATIC = Path(__file__).resolve().parent / "api" / "static"
SILENT = {"--no-browser", "--agente", "--reinicio", "--verificar", "-h", "--help"}      # arranques que nadie esta mirando
MIN_S, TURN_S, LIMIT_S = 2.4, 2.4, 90
W, H, FOOT, COIN = 380, 452, 72, 190
PAPER, DISC, RING, GREEN, INK, MUTED = "#ffffff", "#eaf4ef", "#dbe6e1", "#2b7254", "#0f3a42", "#5c6f75"

_proc: subprocess.Popen | None = None
_born = 0.0


# ------------------------------------------------------------------ lado de crAIX
def start(argv: list[str]) -> None:
    """Se llama antes de importar lo pesado. Si algo falla, crAIX abre igual, sin ventana de inicio."""
    global _proc, _born
    if _proc is not None or SILENT & set(argv):
        return
    cmd = [sys.executable, FLAG] if getattr(sys, "frozen", False) else [sys.executable, "-I", str(Path(__file__).resolve()), FLAG]
    try:
        _proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _born = time.monotonic()
    except OSError:
        _proc = None


def _tell(line: str) -> bool:
    global _proc
    if _proc is None or _proc.poll() is not None:
        return False
    try:
        _proc.stdin.write((line + "\n").encode("utf-8"))
        _proc.stdin.flush()
        return True
    except OSError:
        _proc = None
        return False


def step(text: str) -> None:
    _tell("texto " + text)


def show(url: str) -> None:
    """Abre la pagina. La abre la ventana de inicio, que esta al frente: asi Windows deja el navegador delante."""
    if _proc is not None and _proc.poll() is None:
        time.sleep(max(0.0, MIN_S - (time.monotonic() - _born)))
        step("Abriendo en su navegador…")
    if not _tell("abrir " + url):
        import webbrowser
        webbrowser.open(url)


def close() -> None:
    global _proc
    _tell("fin")
    if _proc is not None:
        try:
            _proc.stdin.close()
        except OSError:
            pass
    _proc = None


# ------------------------------------------------------------------ dibujo
def coin(size: int):
    """El ave dentro de su medalla, al doble de tamaño para que los bordes queden suaves."""
    from PIL import Image, ImageDraw
    n = size * 2
    disc = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(disc).ellipse((0, 0, n - 1, n - 1), fill=DISC)
    bird = Image.open(STATIC / "icono_256.png").convert("RGBA")
    bird = bird.crop(bird.getbbox())
    h = round(n * .86)
    bird = bird.resize((round(bird.width * h / bird.height), h), Image.LANCZOS)
    art = disc.copy()
    art.alpha_composite(bird, ((n - bird.width) // 2, n - h))
    out = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    out.paste(art, (0, 0), disc.getchannel("A"))
    return out


def angle(t: float) -> float:
    """Vuelta completa cada TURN_S, rapida en la mitad y con una pausa de frente, como una moneda."""
    turns, x = divmod(t / TURN_S, 1.0)
    return 2 * math.pi * (turns + x * x * x * (x * (6 * x - 15) + 10))


def frame(art, size: int, t: float, spin: bool = True):
    """Un cuadro: la medalla girando sobre su eje vertical y un arco verde que da la vuelta."""
    from PIL import Image, ImageDraw, ImageOps
    n = size * 2
    img = Image.new("RGB", (n, n), PAPER)
    d, w = ImageDraw.Draw(img), max(4, n // 48)
    d.ellipse((1, 1, n - 2, n - 2), outline=RING, width=w)
    a = t / 1.1 * 360 - 90
    d.arc((1, 1, n - 2, n - 2), a, a + 100, fill=GREEN, width=w)
    c = math.cos(angle(t)) if spin else 1.0
    inner = n - 5 * w
    x = max(2, round(inner * abs(c)))
    face = (art if c >= 0 else ImageOps.mirror(art)).resize((x, inner), Image.BILINEAR)
    img.paste(face, ((n - x) // 2, (n - inner) // 2), face)
    return img.resize((size, size), Image.BOX)


# ------------------------------------------------------------------ ventana (proceso aparte)
def run() -> None:
    import ctypes
    import queue
    import threading
    import tkinter as tk
    from PIL import Image, ImageTk

    spin = True
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)      # «Efectos de animacion» de Windows
        spin = bool(on.value)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    root.withdraw()
    root.title("crAIX")
    root.overrideredirect(True)
    k = max(1.0, root.winfo_fpixels("1i") / 96)
    w, h, size = round(W * k), round(H * k), round(COIN * k)
    root.geometry(f"{w}x{h}+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 2}")
    root.configure(bg=PAPER)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.0)
    pic = tk.Label(root, bg=PAPER, bd=0)
    pic.place(relx=.5, y=round(44 * k), anchor="n")
    word = Image.open(STATIC / "craix_nombre.png").convert("RGBA")
    word = word.resize((round(150 * k), round(150 * k * word.height / word.width)), Image.LANCZOS)
    name = ImageTk.PhotoImage(word)
    tk.Label(root, image=name, bg=PAPER, bd=0).place(relx=.5, y=round(262 * k), anchor="n")
    text = tk.Label(root, text="Iniciando…", bg=PAPER, fg=MUTED, font=("Segoe UI", 11))
    text.place(relx=.5, y=round(334 * k), anchor="n")
    foot = tk.Frame(root, bg=INK, height=round(FOOT * k))        # franja oscura: el logo de Mineros lleva letras blancas
    foot.pack(side="bottom", fill="x")
    foot.pack_propagate(False)
    row = tk.Frame(foot, bg=INK)
    row.place(relx=.5, rely=.5, anchor="center")
    brand = Image.open(STATIC / "mineros_logo.png").convert("RGBA")
    brand = Image.alpha_composite(Image.new("RGBA", brand.size, INK), brand)
    brand = ImageTk.PhotoImage(brand.resize((round(50 * k * brand.width / brand.height), round(50 * k)), Image.LANCZOS))
    tk.Label(row, text="Powered by", bg=INK, fg="#c9dcd8", font=("Segoe UI", 10)).pack(side="left", padx=(0, round(10 * k)))
    tk.Label(row, image=brand, bg=INK, bd=0).pack(side="left")
    art, born, gone, keep = coin(size), time.monotonic(), [0.0], [None]
    inbox: queue.Queue = queue.Queue()

    def listen():
        try:
            for raw in sys.stdin.buffer:
                inbox.put(raw.decode("utf-8", "replace").strip())
        except (AttributeError, OSError, ValueError):
            pass
        inbox.put("fin")

    def tick():
        now = time.monotonic()
        t = now - born
        while not inbox.empty():
            verb, _, rest = inbox.get().partition(" ")
            if verb == "texto":
                text.configure(text=rest)
            elif verb == "abrir":
                import webbrowser
                webbrowser.open(rest)
            elif verb == "fin":
                gone[0] = gone[0] or now
        if t > LIMIT_S:
            gone[0] = gone[0] or now
        keep[0] = ImageTk.PhotoImage(frame(art, size, t, spin))
        pic.configure(image=keep[0])
        out = (now - gone[0]) / .3 if gone[0] else 0.0
        if out >= 1:
            root.destroy()
            return
        root.attributes("-alpha", min(1.0, t / .25) * (1 - out))
        root.after(max(1, 16 - round((time.monotonic() - now) * 1000)), tick)

    threading.Thread(target=listen, daemon=True).start()
    tick()
    root.deiconify()
    root.update_idletasks()
    try:                                                    # Windows 11: esquinas redondeadas y sombra
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
    except (AttributeError, OSError):
        pass
    root.lift()
    root.focus_force()
    root.mainloop()


if __name__ == "__main__":
    run()
