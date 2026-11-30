"""El diagrama de cuerpo libre dibujado sobre el cuadro del video.

Lo que se testea es la GEOMETRIA, que es donde estan los errores que importan y
los unicos que un test puede atrapar: que la normal salga perpendicular al
plano y hacia afuera, que el rozamiento apunte pendiente arriba, y que la
aceleracion vaya en el mismo sentido que la fuerza neta. Como se ve el dibujo
hay que mirarlo; que las flechas apunten donde dice la fisica, no.

Por eso `diagrama.escena()` esta separada de `diagrama.dibujar_cuerpo_libre()`:
la primera resuelve el diagrama en numeros y se puede testear sin video, sin
ventana y sin backend grafico.
"""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from uncertainties import ufloat

import diagrama
import fisica

ALTO, ANCHO = 1080, 1920
FORMA = (ALTO, ANCHO, 3)
THETA = ufloat(math.radians(33.0), math.radians(0.2))


def corrida_falsa(
    angulo_rampa_grados: float = 31.0,
    a: float = 2.324,
    sigma_a: float = 0.108,
    con_fuerzas: bool = True,
):
    """Una corrida con lo justo para armar el diagrama.

    No hace falta el video: `escena()` solo mira la calibracion, el centroide
    de un cuadro y el diagnostico. Armarla a mano mantiene estos tests fuera de
    la marca `video`, asi que corren siempre.
    """
    aceleracion = ufloat(a, sigma_a)
    masa = ufloat(0.005, 0.001)
    rad = math.radians(angulo_rampa_grados)
    detecciones = [
        SimpleNamespace(frame=i, x_px=700.0 + i, y_px=300.0 + i, area_px=1800)
        for i in range(40)
    ]
    diagnostico = fisica.diagnosticar(
        aceleracion, THETA, masa=masa if con_fuerzas else None
    )
    return SimpleNamespace(
        ruta=Path("Tapa 4Libros Video1.mp4"),
        cal=SimpleNamespace(
            versor_rampa=np.array([math.cos(rad), math.sin(rad)]),
            angulo_rampa_rad=rad,
        ),
        tray=SimpleNamespace(detecciones=detecciones),
        frames=np.arange(40),
        i0=10,
        i1=30,
        aceleracion=aceleracion,
        masa_kg=masa,
        diagnostico=diagnostico if con_fuerzas else None,
    )


# --------------------------------------------------------------------------
# VERDE
# --------------------------------------------------------------------------


@pytest.mark.verde
@pytest.mark.parametrize("grados", [0.0, 15.0, 31.0, 45.0, 60.0])
def test_la_normal_es_perpendicular_al_plano_y_sale_de_la_superficie(grados: float) -> None:
    """En coordenadas de imagen y crece hacia abajo, asi que el sentido de la
    normal es exactamente el signo que es facil equivocar. Hacia afuera quiere
    decir componente y negativa, o sea hacia arriba en la pantalla."""
    rad = math.radians(grados)
    u = np.array([math.cos(rad), math.sin(rad)])
    n = diagrama.versor_normal(u)

    assert float(np.dot(u, n)) == pytest.approx(0.0, abs=1e-12)
    assert float(np.hypot(*n)) == pytest.approx(1.0, rel=1e-12)
    assert n[1] < 0, "la normal apunta hacia adentro del plano"


@pytest.mark.verde
def test_el_cuadro_de_fondo_es_el_medio_de_la_ventana_analizada() -> None:
    c = corrida_falsa()
    assert diagrama.indice_cuadro_medio(c) == 20
    assert c.i0 < diagrama.indice_cuadro_medio(c) < c.i1


@pytest.mark.verde
def test_las_flechas_apuntan_donde_dice_la_fisica() -> None:
    c = corrida_falsa()
    esc = diagrama.escena(c, FORMA)
    u, n = esc.u, esc.n

    def sentido(nombre: str, direccion: np.ndarray) -> float:
        f = esc.por_nombre(nombre)
        return float(np.dot(f.vector / f.largo_px, direccion))

    # El peso es vertical de la escena: no depende del plano.
    assert sentido("peso", diagrama.ABAJO) == pytest.approx(1.0, abs=1e-9)
    assert sentido("normal", n) == pytest.approx(1.0, abs=1e-9)
    # El rozamiento se opone al movimiento, que va pendiente abajo.
    assert sentido("rozamiento", -u) == pytest.approx(1.0, abs=1e-9)
    assert sentido("paralela", u) == pytest.approx(1.0, abs=1e-9)
    assert sentido("perpendicular", -n) == pytest.approx(1.0, abs=1e-9)


@pytest.mark.verde
def test_la_aceleracion_va_en_el_mismo_sentido_que_la_fuerza_neta() -> None:
    """El control que justifica dibujar las dos: la segunda ley dice que son
    paralelas. Si el diagrama las muestra cruzadas hay un error de signo en
    alguna parte, y en una tabla de mN eso no se ve."""
    esc = diagrama.escena(corrida_falsa(), FORMA)
    neta = esc.por_nombre("neta")
    a = esc.por_nombre("aceleracion")
    coseno = float(
        np.dot(neta.vector / neta.largo_px, a.vector / a.largo_px)
    )
    assert coseno == pytest.approx(1.0, abs=1e-9)


@pytest.mark.verde
def test_el_peso_es_la_flecha_mas_larga_y_la_escala_es_la_declarada() -> None:
    """Las fuerzas comparten una escala en px/N: la mas grande (el peso) marca
    el largo de referencia y las demas salen proporcionales. Si alguna se
    dibujara con otra regla, el diagrama mentiria sobre los tamanios
    relativos."""
    c = corrida_falsa()
    esc = diagrama.escena(c, FORMA)
    peso = esc.por_nombre("peso")

    assert peso.largo_px == pytest.approx(diagrama.LARGO_RELATIVO * ALTO, rel=1e-9)
    assert peso.largo_px == max(f.largo_px for f in esc.flechas)

    f = c.diagnostico.fuerzas
    for nombre, variable in (
        ("normal", f.normal),
        ("rozamiento", f.rozamiento),
        ("paralela", f.paralela),
    ):
        esperado = variable.n * esc.px_por_newton
        assert esc.por_nombre(nombre).largo_px == pytest.approx(esperado, rel=1e-9)


@pytest.mark.verde
def test_la_aceleracion_tiene_escala_propia_y_lo_dice_en_el_rotulo() -> None:
    """m/s2 y N no se pueden dibujar con la misma regla. La aceleracion se
    rotula con su valor y su incerteza porque es el numero que el proyecto
    mide; todo lo demas se deriva de el."""
    c = corrida_falsa()
    esc = diagrama.escena(c, FORMA)
    a = esc.por_nombre("aceleracion")

    assert esc.px_por_ms2 != esc.px_por_newton
    assert a.largo_px == pytest.approx(c.aceleracion.n * esc.px_por_ms2, rel=1e-9)
    assert "2.324" in a.rotulo and "0.108" in a.rotulo
    assert "m/s" in a.rotulo


@pytest.mark.verde
def test_la_aceleracion_no_sale_del_mismo_punto_que_las_fuerzas() -> None:
    """Comparte direccion con P sen(theta) y con la neta: encimadas no se
    distingue cual es cual, y ademas no es una fuerza."""
    esc = diagrama.escena(corrida_falsa(), FORMA)
    a = esc.por_nombre("aceleracion")
    assert float(np.hypot(*(a.origen - esc.ancla))) > 50.0


# --------------------------------------------------------------------------
# ROJO
# --------------------------------------------------------------------------


@pytest.mark.rojo
def test_sin_fuerzas_no_hay_diagrama_pero_el_error_explica_por_que() -> None:
    """Es el caso de las corridas de angulo critico: el plano se levanta
    mientras se filma, asi que no hay un theta con el que descomponer el peso.
    El visor atrapa este ValueError y muestra el motivo en la pestania."""
    with pytest.raises(ValueError) as e:
        diagrama.escena(corrida_falsa(con_fuerzas=False), FORMA)
    assert "angulo critico" in str(e.value)


@pytest.mark.rojo
def test_dibuja_igual_sin_cuadro_de_fondo() -> None:
    """Si el VideoCapture no pudo releer el cuadro se pierde la foto, pero la
    geometria del diagrama no depende de ella: seria el peor momento para
    quedarse sin lo que se queria mirar."""
    from matplotlib.figure import Figure

    eje = Figure().add_subplot(111)
    diagrama.dibujar_cuerpo_libre(eje, corrida_falsa(), None)
    assert eje.texts, "no se dibujo ningun rotulo"


# --------------------------------------------------------------------------
# AMARILLO
# --------------------------------------------------------------------------


@pytest.mark.amarillo
def test_el_dibujo_completo_se_arma_sobre_un_cuadro() -> None:
    from matplotlib.figure import Figure

    cuadro = np.zeros(FORMA, dtype=np.uint8)
    eje = Figure().add_subplot(111)
    diagrama.dibujar_cuerpo_libre(eje, corrida_falsa(), cuadro)

    textos = " ".join(t.get_text() for t in eje.texts)
    for esperado in ("P = m g", "N = P cos", "a = 2.324"):
        assert esperado in textos, f"falta el rotulo {esperado!r}"
    assert "cuerpo libre" in eje.get_title()


@pytest.mark.amarillo
def test_una_fuerza_practicamente_nula_no_se_dibuja_pero_sigue_en_la_tabla() -> None:
    """Con la esponja a 3 libros la fuerza neta da 0,85 mN y su flecha mide 8
    px. Si fuera mas chica todavia, dibujar una punta de flecha de medio pixel
    es ruido; el numero igual tiene que seguir listado."""
    from matplotlib.figure import Figure

    # Con el cuerpo apenas corriendose, la neta (que es m a) se va a cero.
    c = corrida_falsa(a=0.0005, sigma_a=0.0002)
    esc = diagrama.escena(c, FORMA)
    assert esc.por_nombre("neta").largo_px < 1.0

    eje = Figure().add_subplot(111)
    diagrama.dibujar_cuerpo_libre(eje, c, None)
    tabla = [t.get_text() for t in eje.texts if "control" in t.get_text()]
    assert tabla and "m a" in tabla[0]
