"""Logo de la organizacion: se guarda limpio en este equipo, se ve en la cabecera y se puede quitar."""
import base64
import io

import pytest
from PIL import Image, ImageDraw

from craix import organizacion as org


def png(color, back=(0, 0, 0, 0), size=(400, 200), fmt="PNG"):
    img = Image.new("RGBA", size, back)
    ImageDraw.Draw(img).ellipse((100, 50, 300, 150), fill=color)
    out = io.BytesIO()
    (img.convert("RGB") if fmt == "JPEG" else img).save(out, fmt)
    return base64.b64encode(out.getvalue()).decode()


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(org, "resolve", lambda p: tmp_path / p)
    return tmp_path


def seen(home):
    """(color del centro, opacidad de la esquina) de lo que se muestra."""
    img = Image.open(home / "config/organizacion/logo.png")
    return img.getpixel((img.width // 2, img.height // 2)), img.getpixel((0, 0))[3]


def test_the_background_goes_and_what_is_dark_turns_readable(home):
    assert org.current()["propio"] is False and org.label() == "Mineros Colombia"
    for back, fmt in (((255, 255, 255, 255), "JPEG"), ((0, 0, 0, 255), "PNG")):                    # fondo blanco o negro
        o = org.save(png((230, 200, 20, 255), back, fmt=fmt), "  Corpo   Azul ")
        color, corner = seen(home)
        assert (o["nombre"], o["fondo"], corner, color[3]) == ("Corpo Azul", False, 0, 255) and max(abs(a - b) for a, b in zip(color, (230, 200, 20))) < 6
    org.save(png((60, 60, 60, 255)))
    assert seen(home) == ((255, 255, 255, 255), 0) and org.label() == ""                           # gris -> blanco; sin nombre no se inventa
    org.save(png((20, 40, 110, 255)))
    r, g, b, _ = seen(home)[0]
    assert b > 200 and b > g > r                                                                   # un azul oscuro sigue azul


def test_it_can_be_left_as_it_came_without_uploading_it_again(home):
    org.save(png((20, 40, 110, 255)), "Corpo")
    raw = org.change("Corpo", False)
    assert raw["fondo"] is True and seen(home)[0] == (20, 40, 110, 255)
    assert org.change("Corpo", True)["fondo"] is False and seen(home)[0] != (20, 40, 110, 255)
    assert org.remove()["propio"] is False and not list((home / "config/organizacion").iterdir())


def test_a_logo_uploaded_before_is_cleaned_once(home):
    d = home / "config/organizacion"
    d.mkdir(parents=True)
    (d / "logo.png").write_bytes(base64.b64decode(png((60, 60, 60, 255), (255, 255, 255, 255))))
    (d / "organizacion.json").write_text('{"nombre": "Corpo", "fondo": true}', encoding="utf-8")
    now = org.current()
    assert (now["nombre"], now["limpio"], now["fondo"]) == ("Corpo", True, False) and org.current() == now and seen(home) == ((255, 255, 255, 255), 0)


@pytest.mark.parametrize("bad", ["no es base64!", base64.b64encode(b"<svg onload='x'/>").decode(), png((0, 0, 0, 0))])
def test_what_is_not_a_logo_leaves_the_previous_one(home, bad):
    good = org.save(png((255, 255, 255, 255)), "Buena")
    with pytest.raises(org.LogoError):
        org.save(bad)
    assert org.current() == good


def test_the_page_already_comes_with_the_logo(home):
    from fastapi.testclient import TestClient

    from craix.api.server import create_app
    from craix.config import load_settings
    http = TestClient(create_app(load_settings()))
    assert "/static/mineros_logo.png" in http.get("/").text and http.get("/api/organizacion/logo.png").status_code == 404
    r = http.post("/api/organizacion", json={"imagen": png((20, 40, 110, 255)), "nombre": '<b>"Corpo"'}).json()
    page = http.get("/").text
    assert r["src"] in page and "company-logo plate" not in page and "&lt;b&gt;&quot;Corpo&quot;" in page and '<b>"Corpo"' not in page
    assert http.get(r["src"]).headers["content-type"] == "image/png"
    assert http.post("/api/organizacion", json={"imagen": "AAAA"}).status_code == 400
    assert http.post("/api/organizacion", json={"quitar": True}).json()["propio"] is False and "/static/mineros_logo.png" in http.get("/").text


def test_letters_that_touch_the_edge_do_not_hide_the_background(home):
    """Cerrejon: letras negras hasta las esquinas sobre blanco. Quedaban blancas sobre una placa blanca."""
    img = Image.new("RGB", (300, 120), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 100, 120, 119), fill="black")
    d.rectangle((180, 90, 299, 119), fill="black")
    d.ellipse((0, 0, 60, 60), fill=(230, 180, 50))
    out = io.BytesIO()
    img.save(out, "PNG")
    o = org.save(base64.b64encode(out.getvalue()).decode())
    logo = Image.open(home / "config/organizacion/logo.png")
    assert o["fondo"] is False and logo.getpixel((150, 50))[3] == 0 and logo.getpixel((60, 110)) == (255, 255, 255, 255)
    (home / "config/organizacion/organizacion.json").write_text('{"nombre": "C", "limpio": true, "fondo": true}', encoding="utf-8")
    assert org.current()["fondo"] is False                                                         # el ya subido se corrige solo


def test_a_photo_keeps_its_colors(home):
    img = Image.linear_gradient("L").resize((300, 120)).convert("RGB")
    out = io.BytesIO()
    img.save(out, "PNG")
    org.save(base64.b64encode(out.getvalue()).decode())
    a = Image.open(home / "config/organizacion/logo.png").convert("RGB")
    assert a.getpixel((150, 60)) == Image.open(home / "config/organizacion/original.png").convert("RGB").getpixel((150, 60))
