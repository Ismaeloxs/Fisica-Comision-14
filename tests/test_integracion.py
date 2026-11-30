"""Pipeline completo sobre videos reales.

Lento (segundos por video) y depende de archivos que no estan en el repo, asi
que se saltea solo si faltan. Estos son los unicos tests que verifican que la
cadena entera -- calibracion, seguimiento, ventana, ajuste -- da el numero que
esperamos sobre un video concreto.

    pytest -m video
"""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
import pytest

import calibracion
import tracking
from medir import ErrorMedicion, analizar_corrida, resumen_dict

pytestmark = pytest.mark.video

# Medido sobre "Tapa 4Libros Video1.mp4". Si cambia el pipeline y estos valores
# se mueven, hay que entender por que antes de actualizarlos.
ESCALA_PX_CM = 27.07
ACELERACION = 2.24


@pytest.fixture(scope="module")
def frame0(un_video: Path) -> np.ndarray:
    cap = cv2.VideoCapture(str(un_video))
    ok, frame = cap.read()
    cap.release()
    if not ok:
        pytest.skip("no se pudo leer el primer cuadro")
    return frame


@pytest.fixture(scope="module")
def corrida(un_video: Path):  # noqa: ANN201
    return analizar_corrida(un_video)


# --------------------------------------------------------------------------
# VERDE
# --------------------------------------------------------------------------


@pytest.mark.verde
def test_la_calibracion_encuentra_el_papel_y_da_la_escala(frame0: np.ndarray) -> None:
    cal = calibracion.calibrar(frame0)
    assert cal.px_por_cm.n == pytest.approx(ESCALA_PX_CM, rel=0.02)
    assert cal.px_por_cm.s > 0, "la escala salio sin incerteza"


@pytest.mark.verde
def test_el_eje_de_la_rampa_sale_del_papel_y_no_de_la_mesa(frame0: np.ndarray) -> None:
    """El borde de la mesa esta a ~13 grados. Si el eje da cerca de ese valor,
    volvio el bug de promediar rectas ajenas con Hough."""
    eje = math.degrees(calibracion.detectar_eje_rampa(frame0))
    assert 25.0 < eje < 40.0, f"eje en {eje:.1f} grados: no es la rampa"


@pytest.mark.verde
def test_el_tracker_sigue_la_tapita_en_todos_los_cuadros(un_video: Path) -> None:
    tray = tracking.seguir(un_video, tracking.perfil("tapa"))
    assert tray.cobertura > 0.95, f"cobertura {tray.cobertura:.0%}"


@pytest.mark.verde
def test_el_pipeline_completo_da_la_aceleracion_esperada(corrida) -> None:  # noqa: ANN001
    a = corrida.aceleracion
    assert a.n == pytest.approx(ACELERACION, rel=0.06), f"a = {a.n:.3f} +/- {a.s:.3f}"
    assert a.s > 0


@pytest.mark.verde
def test_el_ajuste_es_bueno(corrida) -> None:  # noqa: ANN001
    """Residuo chico quiere decir que el movimiento es uniformemente acelerado,
    que es la hipotesis del ajuste."""
    assert corrida.cin.residuo_rms < 0.005, f"{1000 * corrida.cin.residuo_rms:.1f} mm"


@pytest.mark.verde
def test_la_velocidad_inicial_es_casi_cero(corrida) -> None:  # noqa: ANN001
    """La ventana arranca al soltar el cuerpo: si v0 es grande, el recorte del
    tramo quieto fallo."""
    assert abs(corrida.cin.v_inicial.n) < 0.25, f"v0 = {corrida.cin.v_inicial.n:.3f} m/s"


@pytest.mark.verde
def test_el_resumen_serializa(corrida) -> None:  # noqa: ANN001
    import json

    assert json.loads(json.dumps(resumen_dict(corrida), ensure_ascii=False))


# --------------------------------------------------------------------------
# ROJO
# --------------------------------------------------------------------------


@pytest.mark.rojo
def test_un_cuadro_sin_papel_rosa_falla_claro() -> None:
    """Una imagen gris no tiene nada que calibrar: tiene que decirlo."""
    gris = np.full((1080, 1920, 3), 128, dtype=np.uint8)
    with pytest.raises(ValueError, match="papel"):
        calibracion.calibrar(gris)


@pytest.mark.rojo
def test_el_perfil_equivocado_lo_rechaza_el_recorrido_no_la_cobertura(
    un_video: Path,
) -> None:
    """Buscar el jabon en el video de la tapa no puede devolver un numero.

    Este test cambio de criterio y vale la pena saber por que. Antes verificaba
    que la cobertura cayera por debajo del 90%. Con los rangos HSV del Grupo 3
    eso ya no alcanza: el rango del jabon (H 14-21, crema palido) tambien
    matchea la regla de madera del fondo, asi que corrido sobre el video de la
    tapa da **100% de cobertura** siguiendo un objeto QUIETO.

    O sea: la cobertura alta no prueba que el seguimiento sea del objeto
    correcto. Lo que si lo delata es el recorrido, porque un objeto del fondo
    no se mueve: 1,6 cm contra los 37 cm de la tapita. analizar_corrida() lo
    corta con ese criterio y dice que se engancho al fondo.
    """
    tray = tracking.seguir(un_video, tracking.perfil("jabon"))
    # se documenta el hecho incomodo: la cobertura NO lo detecta
    assert tray.cobertura > 0.9, "cambio la escena: este test asumia cobertura alta"

    with pytest.raises(ErrorMedicion, match="quieto del fondo"):
        analizar_corrida(un_video, objeto_forzado="jabon")


@pytest.mark.rojo
def test_video_inexistente_falla(tmp_path: Path) -> None:
    with pytest.raises((ValueError, ErrorMedicion, SystemExit)):
        analizar_corrida(tmp_path / "no-existe.mp4")


@pytest.mark.rojo
def test_trayectoria_sin_movimiento_no_inventa_una_ventana() -> None:
    frames = np.arange(60, dtype=float)
    quieto = np.zeros(60)
    with pytest.raises(ValueError):
        tracking.ventana_deslizamiento(frames, quieto, fps=120.0)


@pytest.mark.rojo
def test_trayectoria_muy_corta_falla() -> None:
    with pytest.raises(ValueError):
        tracking.ventana_deslizamiento(np.arange(5.0), np.zeros(5), fps=120.0)


# --------------------------------------------------------------------------
# AMARILLO
# --------------------------------------------------------------------------


@pytest.mark.amarillo
def test_el_sigma_de_posicion_se_mide_y_es_de_pocos_pixeles(corrida) -> None:  # noqa: ANN001
    """Sale de la dispersion del centroide con el cuerpo quieto. Si diera 0 se
    perdio la medicion; si diera mas de 10 px el tracker no sirve."""
    assert 0.0 < corrida.sigma_px < 10.0, f"sigma = {corrida.sigma_px:.2f} px"


@pytest.mark.amarillo
def test_el_chi2_delata_que_el_sigma_esta_subestimado(corrida) -> None:  # noqa: ANN001
    """Limitacion documentada: el sigma del cuerpo quieto no incluye el
    desenfoque de movimiento. Si este test empieza a fallar por chi2 cercano a
    1, quiere decir que se mejoro la estimacion y hay que actualizar
    hallazgos.md."""
    assert corrida.cin.chi2_reducido > 5, (
        "el chi2 bajo: revisar si se corrigio la estimacion de sigma"
    )


@pytest.mark.amarillo
def test_la_ventana_recorta_el_tramo_quieto_y_la_caida(corrida) -> None:  # noqa: ANN001
    """La ventana util tiene que ser bastante menor que el video entero."""
    usados = corrida.i1 - corrida.i0
    total = len(corrida.tray.detecciones)
    assert 15 < usados < total, f"ventana de {usados} sobre {total} cuadros"


@pytest.mark.amarillo
def test_el_control_de_escala_contra_la_rampa_queda_por_debajo(frame0: np.ndarray) -> None:
    """La regla de 42 cm es cota inferior: sus extremos quedan ocultos, asi que
    su px/cm sale chico. Que la discrepancia sea negativa es lo esperado; si se
    diera vuelta, algo cambio en la deteccion."""
    cal = calibracion.calibrar(frame0)
    chequeo = calibracion.verificar_escala(frame0, cal)
    if not chequeo.get("disponible"):
        pytest.skip("no se detecto la rampa para el control")
    assert chequeo["px_por_cm_rampa"] < cal.px_por_cm.n


@pytest.mark.verde
def test_el_centro_de_masa_queda_medido_contra_el_umbral(corrida) -> None:  # noqa: ANN001
    """Cada corrida reporta cuanto se separa el punto seguido del viejo.

    No se afirma que la diferencia sea grande: en la tapita NO lo es. Con los
    rangos del Grupo 3 el umbral agarra la tapita casi completa, asi que su
    centroide y el centro de masa de la silueta caen a menos de 1 px. Lo que
    importa es que la diferencia este MEDIDA en cada corrida en vez de
    supuesta, que es lo que no pasaba antes.
    """
    d = corrida.deriva_cm
    assert d["disponible"], d.get("motivo")
    for clave in (
        "offset_medio_px",
        "offset_rango_px",
        "correlacion_area_silueta_velocidad",
        "correlacion_area_umbral_velocidad",
    ):
        assert clave in d
    assert abs(d["offset_medio_px"]) < 100.0, "el umbral y la silueta no son el mismo objeto"


@pytest.mark.verde
@pytest.mark.video
def test_el_centro_de_masa_arregla_el_seguimiento_de_la_esponja(
    carpeta_videos: Path,
) -> None:
    """Donde seguir el centro de masa cambia el resultado: la esponja.

    Es el caso que justifica la correccion, y los numeros son estos (medidos
    sobre Esponja 4Libros Video1, ventana util de 69 puntos):

        area del umbral crudo : 3964 - 10107 px  -> varia 2,55 veces
        area de la silueta    : 14230 - 14611 px -> varia 1,03 veces

    El umbral pierde y recupera DOS TERCIOS del cuerpo a lo largo de la
    ventana, asi que su centroide se pasea: el offset contra el centro de masa
    tiene un rango de ~37 px, que a 27 px/cm son casi 1,4 cm de corrimiento
    dentro de una ventana donde el cuerpo recorre 24 cm. Ese corrimiento
    entraba entero en s(t) y de ahi en la aceleracion.

    En la tapita, en cambio, la correccion es neutra (offset < 1 px): el
    beneficio no es uniforme y conviene no exagerarlo.
    """
    ruta = carpeta_videos / "Esponja 4Libros Video1.mp4"
    if not ruta.is_file():
        pytest.skip(f"falta {ruta.name}")
    c = analizar_corrida(ruta)
    d = c.deriva_cm
    assert d["disponible"]

    det = c.tray.detecciones[c.i0 : c.i1]
    silueta = np.array([x.area_px for x in det], dtype=float)
    umbral = np.array([x.area_umbral for x in det], dtype=float)
    var_silueta = silueta.max() / silueta.min()
    var_umbral = umbral.max() / umbral.min()

    assert var_umbral > 1.8, (
        f"el area del umbral solo varia {var_umbral:.2f}x: si bajo, cambio algo "
        "en la deteccion y este test ya no esta midiendo lo que dice"
    )
    assert var_silueta < 1.3, (
        f"el area de la silueta varia {var_silueta:.2f}x: la reconstruccion "
        "dejo de estabilizar al cuerpo"
    )
    assert d["offset_rango_px"] > 10.0, (
        f"el offset umbral-CM solo barre {d['offset_rango_px']:.1f} px: era el "
        "sesgo que esta correccion venia a sacar"
    )


@pytest.mark.amarillo
def test_el_area_todavia_depende_de_la_velocidad(corrida) -> None:  # noqa: ANN001
    """Limitacion que la correccion NO elimina, contra lo que podria parecer.

    El desenfoque de movimiento sigue ahi: en la tapita el area de la silueta
    todavia correlaciona ~-0,6 con la velocidad y varia ~1,2 veces dentro de la
    ventana. Reconstruir la silueta tapa huecos y mordidas concavas, pero si el
    umbral pierde un borde entero el casco convexo tambien sale mas chico.

    Por eso siguen valiendo las dos consecuencias documentadas en
    hallazgos.md §4:
      - el sigma medido con el cuerpo QUIETO subestima el error real, y de ahi
        el chi2 reducido alto;
      - del area NO se puede deducir cuanto aporta la perspectiva a la escala,
        porque area y velocidad estan confundidas.
    """
    d = corrida.deriva_cm
    assert d["disponible"]
    corr = d["correlacion_area_silueta_velocidad"]
    assert corr is not None
    assert corr < -0.2, (
        f"la correlacion area-velocidad dio {corr:+.2f}: si se fue a cero, se "
        "mitigo el desenfoque (buena noticia: actualizar hallazgos.md §4)"
    )


@pytest.mark.verde
def test_la_ventana_termina_antes_de_que_el_cuerpo_deje_la_rampa(corrida) -> None:  # noqa: ANN001
    """Incluir el tramo posterior a la salida arruina el ajuste.

    Medido sobre este mismo video: estirar la ventana 12 cuadros mas alla de la
    salida baja la aceleracion ajustada de 2,24 a 1,30 m/s^2 y multiplica por
    cuatro el residuo, porque el ajuste cuadratico promedia el tramo acelerado
    de la rampa con el tramo frenado de la mesa.

    El corte lo decide tracking.fin_de_ventana() combinando dos senales (el
    despegue del eje y el salto de area al tumbarse) y tomando la primera.
    """
    areas = np.array([d.area_px for d in corrida.tray.detecciones], dtype=float)
    base = float(np.median(areas[corrida.i0 : corrida.i0 + 15]))
    dentro = areas[corrida.i0 : corrida.i1]
    assert dentro.max() <= base * 1.35, (
        f"dentro de la ventana el area llega a {dentro.max() / base:.2f}x la de "
        "base: quedo adentro el cuadro en que el cuerpo se tumba"
    )
