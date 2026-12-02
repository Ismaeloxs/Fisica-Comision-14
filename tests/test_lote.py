"""Filtros de calidad y agregacion del lote.

El criterio de que corrida sirve y cual no es lo que separa un numero
defendible de uno inventado. Se prueba con fichas armadas a mano, sin tocar
videos, porque lo que importa es la regla y no la medicion.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

import calidad
import lote


def ficha(**cambios) -> dict:
    """Una corrida medida, sana por defecto."""
    base = {
        "archivo": "Tapa 4Libros Video1.mp4",
        "objeto": "tapa",
        "condicion": "4libros",
        "repeticion": 1,
        "error": None,
        "n_puntos": 50,
        "recorrido_cm": 25.0,
        "cobertura": 1.0,
        "aceleracion": [2.3, 0.1],
    }
    base.update(cambios)
    return base


def lote_de(n: int, objeto: str = "tapa", condicion: str = "4libros",
            aceleraciones: list[float] | None = None) -> list[dict]:
    # valores levemente distintos: dispersion cero entre mediciones
    # independientes es el caso degenerado, que se prueba aparte.
    acs = aceleraciones or [2.3 + 0.05 * i for i in range(n)]
    filas = []
    for i, a in enumerate(acs[:n], 1):
        f = ficha(archivo=f"{objeto} {condicion} Video{i}.mp4", objeto=objeto,
                  condicion=condicion, repeticion=i, aceleracion=[a, 0.1])
        ok, motivo = calidad.descartar(f)
        f["confiable"] = ok
        f["motivo_descarte"] = motivo or None
        filas.append(f)
    return filas


# --------------------------------------------------------------------------
# VERDE
# --------------------------------------------------------------------------


@pytest.mark.verde
def test_una_corrida_sana_pasa_el_filtro() -> None:
    ok, motivo = calidad.descartar(ficha())
    assert ok and motivo == ""


@pytest.mark.verde
def test_la_media_y_la_dispersion_son_las_de_los_datos() -> None:
    import statistics

    acs = [2.1, 2.3, 2.5, 2.2, 2.4]
    g = lote.agregar(lote_de(5, aceleraciones=acs))
    c = next(c for c in g["condiciones"] if c["condicion"] == "4libros")
    assert c["aceleracion_media"] == pytest.approx(statistics.mean(acs))
    assert c["dispersion_entre_repeticiones"] == pytest.approx(statistics.stdev(acs))


@pytest.mark.verde
def test_el_error_de_la_media_es_la_dispersion_sobre_raiz_de_n() -> None:
    import math
    import statistics

    acs = [2.1, 2.3, 2.5, 2.2, 2.4]
    g = lote.agregar(lote_de(5, aceleraciones=acs))
    c = next(c for c in g["condiciones"] if c["condicion"] == "4libros")
    esperado = statistics.stdev(acs) / math.sqrt(5)
    assert c["error_de_la_media"] == pytest.approx(esperado)


@pytest.mark.verde
def test_el_agregado_calcula_mu() -> None:
    g = lote.agregar(lote_de(5), fuente_angulos="laboratorio")
    c = next(c for c in g["condiciones"] if c["condicion"] == "4libros")
    assert c["mu_d_si_desliza"][0] > 0
    # La rodadura esta descartada: el agregado no vuelve a derivar un momento
    # de inercia que no describe el movimiento.
    assert "factor_inercia_si_rueda" not in c
    # 34,3527 grados es el angulo manuscrito del Grupo 3 para 4 libros:
    # asin(23,7 / 42). Con fuente_angulos="laboratorio" el agregado tiene que
    # reproducirlo exactamente.
    assert c["angulo_grados"][0] == pytest.approx(34.3527, abs=1e-3)
    assert c["fuente_theta"].startswith("laboratorio")


@pytest.mark.verde
def test_el_angulo_del_agregado_es_el_de_la_fuente_pedida() -> None:
    """El bug que esto previene: el agregado calculaba mu con el angulo del
    laboratorio aunque las filas se hubieran medido con el del agente, asi que
    global.json contradecia a corridas.json. Las dos fuentes tienen que dar
    angulos distintos y cada una decir de donde salio."""
    lab = lote.agregar(lote_de(5), fuente_angulos="laboratorio")
    age = lote.agregar(lote_de(5), fuente_angulos="agente")
    c_lab = next(c for c in lab["condiciones"] if c["condicion"] == "4libros")
    c_age = next(c for c in age["condiciones"] if c["condicion"] == "4libros")
    assert lab["fuente_angulos"] == "laboratorio"
    assert age["fuente_angulos"] == "agente"
    assert c_lab["angulo_grados"][0] != pytest.approx(c_age["angulo_grados"][0], abs=1e-3)
    assert c_age["fuente_theta"].startswith("agente")


@pytest.mark.verde
def test_el_agregado_incluye_los_tres_objetos_con_su_mu_estatico() -> None:
    g = lote.agregar(lote_de(5))
    assert set(g["objetos"]) == {"tapa", "esponja", "jabon"}
    for o in g["objetos"].values():
        assert o["mu_estatico"][0] > 0 and o["mu_estatico"][1] > 0
    assert g["objetos"]["tapa"]["mu_d_regresion"] is None  # solo un angulo


@pytest.mark.verde
def test_el_agregado_calcula_regresion_de_mu_con_varios_angulos(tmp_path: Path) -> None:
    filas = (
        lote_de(4, objeto="tapa", condicion="4libros", aceleraciones=[2.1, 2.2, 2.3, 2.25])
        + lote_de(4, objeto="tapa", condicion="3libros", aceleraciones=[1.2, 1.3, 1.25, 1.35])
        + lote_de(4, objeto="tapa", condicion="2libros", aceleraciones=[0.4, 0.45, 0.5, 0.42])
    )
    g = lote.agregar(filas, fuente_angulos="agente")
    reg = g["objetos"]["tapa"]["mu_d_regresion"]
    assert reg is not None
    assert reg["n_angulos"] == 3
    assert 0.1 < reg["mu"][0] < 0.7 and reg["mu"][1] > 0
    assert reg["ordenada_libre"] is not None
    # tambien genera el grafico sin romper
    png = lote.graficar_regresion(g, tmp_path / "regresion_mu.png")
    assert png is not None and png.is_file() and png.stat().st_size > 1000


@pytest.mark.verde
def test_el_mu_estatico_del_agregado_respeta_la_fuente_de_angulos() -> None:
    """Antes global.json['objetos'] quedaba fijo con el mu_e del laboratorio
    incluso corriendo lote.py --angulos agente, contradiciendo el mu_e usado en
    cada fila de corridas.json."""
    import angulos_agente

    if angulos_agente.cargar() is None:
        pytest.skip("no hay datos/agente/angulos.json")

    lab = lote.agregar(lote_de(5), fuente_angulos="laboratorio")
    age = lote.agregar(lote_de(5), fuente_angulos="agente")
    for nombre in ("tapa", "esponja", "jabon"):
        assert lab["objetos"][nombre]["fuente_mu_estatico"].startswith("laboratorio")
        assert age["objetos"][nombre]["fuente_mu_estatico"].startswith("agente")
        assert lab["objetos"][nombre]["mu_estatico"][0] != pytest.approx(
            age["objetos"][nombre]["mu_estatico"][0], abs=1e-3
        )


# --------------------------------------------------------------------------
# ROJO
# --------------------------------------------------------------------------


@pytest.mark.rojo
@pytest.mark.parametrize(
    "cambio,fragmento",
    [
        ({"error": "ErrorMedicion: no se detecto el papel"}, "papel"),
        ({"n_puntos": 10}, "puntos"),
        ({"recorrido_cm": 1.5}, "recorrido"),
        ({"aceleracion": [-3.9, 2.5]}, "no positiva"),
        ({"aceleracion": [0.0, 0.1]}, "no positiva"),
        ({"cobertura": 0.6}, "tracker"),
    ],
)
def test_el_filtro_rechaza_y_dice_por_que(cambio: dict, fragmento: str) -> None:
    ok, motivo = calidad.descartar(ficha(**cambio))
    assert not ok
    assert fragmento in motivo, f"motivo poco claro: {motivo}"


@pytest.mark.rojo
def test_una_sola_corrida_buena_no_alcanza_para_dar_dispersion() -> None:
    """Con n=1 no hay dispersion posible: no puede inventar una incerteza."""
    g = lote.agregar(lote_de(1))
    c = next(c for c in g["condiciones"] if c["condicion"] == "4libros")
    assert c["aceleracion_media"] is None
    assert "nota" in c


@pytest.mark.rojo
def test_cero_corridas_buenas_no_rompe_el_agregado() -> None:
    filas = lote_de(3, aceleraciones=[-1.0, -2.0, -3.0])
    g = lote.agregar(filas)
    c = next(c for c in g["condiciones"] if c["condicion"] == "4libros")
    assert c["aceleracion_media"] is None
    assert c["n_confiables"] == 0
    assert len(c["archivos_descartados"]) == 3


@pytest.mark.rojo
def test_lista_vacia_no_rompe() -> None:
    g = lote.agregar([])
    assert g["condiciones"] == []
    assert g["totales"]["videos"] == 0


@pytest.mark.rojo
def test_el_agregado_es_json_serializable() -> None:
    """Se escribe a disco y lo leen las herramientas del chat."""
    g = lote.agregar(lote_de(5))
    assert json.loads(json.dumps(g, ensure_ascii=False))


# --------------------------------------------------------------------------
# AMARILLO
# --------------------------------------------------------------------------


@pytest.mark.amarillo
def test_el_angulo_critico_se_marca_no_aplica_y_no_como_falla() -> None:
    filas = lote_de(5, condicion="angulo critico", aceleraciones=[0.01] * 5)
    g = lote.agregar(filas)
    c = next(c for c in g["condiciones"] if c["condicion"] == "angulo critico")
    assert c["no_aplica"], "sin explicacion de por que no aplica"
    assert c["archivos_descartados"] == [], "no deberia reportar descartes"
    assert c["aceleracion_media"] is None


@pytest.mark.verde
def test_el_angulo_del_agregado_es_el_promedio_no_el_de_una_corrida() -> None:
    """Con la fuente "agente" el theta se mide por video, asi que las corridas
    de un mismo grupo tienen thetas distintos. El agregado tiene que usar el
    PROMEDIO de la condicion y no el de una fila cualquiera: elegir una
    arbitraria corre el mu del grupo del orden de su propia barra de error."""
    import angulos_agente

    ag = angulos_agente.cargar()
    if ag is None:
        pytest.skip("no hay datos/agente/angulos.json")

    g = lote.agregar(lote_de(5), fuente_angulos="agente")
    c = next(c for c in g["condiciones"] if c["condicion"] == "4libros")

    esperado = ag.angulo_condicion_rad("4libros")
    assert esperado is not None
    assert c["angulo_grados"][0] == pytest.approx(math.degrees(esperado.n), abs=1e-6)
    # y lo dice: la descripcion habla de promedio, no de "este video"
    assert "promedio" in c["fuente_theta"]
    assert "este video" not in c["fuente_theta"]


@pytest.mark.rojo
def test_las_filas_son_json_serializables_con_tipos_de_numpy() -> None:
    """EL bug que esto previene, y que los tests no veian porque las fichas de
    prueba usan floats de Python: en una corrida real recorrido_cm sale de una
    cuenta de numpy, asi que `recorrido < umbral` devuelve numpy.bool_ y no
    bool. json.dumps no lo acepta, y el lote cortaba al escribir corridas.json
    DESPUES de haber medido los 61 videos."""
    import numpy as np

    f = ficha(
        n_puntos=int(np.int64(50)),
        recorrido_cm=np.float64(25.0),
        cobertura=np.float64(1.0),
    )
    ok, _ = calidad.descartar(f)
    f["confiable"] = ok
    f["ventana_corta"] = calidad.ventana_corta(f["n_puntos"], f["recorrido_cm"])
    assert type(f["ventana_corta"]) is bool, "tiene que ser bool de Python, no numpy"
    json.dumps(f["ventana_corta"])


@pytest.mark.amarillo
def test_los_umbrales_son_explicitos_y_razonables() -> None:
    """Estan en calidad.py como constantes, no como numeros magicos sueltos.

    Y los dos niveles tienen que estar ORDENADOS: el umbral de "ventana
    corta" (aviso) no puede ser mas permisivo que el de descarte, porque
    entonces habria corridas descartadas que nunca se avisaron.
    """
    assert calidad.MIN_PUNTOS_AJUSTE >= 10, "menos de 10 puntos no sostiene un ajuste cuadratico"
    assert calidad.MIN_RECORRIDO_AJUSTE_CM >= 1.0
    assert calidad.MIN_PUNTOS_HOLGADO >= calidad.MIN_PUNTOS_AJUSTE
    assert calidad.MIN_RECORRIDO_HOLGADO_CM >= calidad.MIN_RECORRIDO_AJUSTE_CM


@pytest.mark.amarillo
def test_una_dispersion_enorme_igual_se_reporta_con_su_numero() -> None:
    """No se oculta ni se descarta: se informa para que se vea el problema."""
    g = lote.agregar(lote_de(4, aceleraciones=[0.2, 0.5, 0.9, 0.1]))
    c = next(c for c in g["condiciones"] if c["condicion"] == "4libros")
    assert c["dispersion_relativa"] > 0.5
    assert c["aceleracion_media"] is not None


@pytest.mark.amarillo
def test_los_totales_cuadran_con_las_filas() -> None:
    filas = lote_de(5) + lote_de(3, objeto="jabon", aceleraciones=[-1.0, -1.0, -1.0])
    g = lote.agregar(filas)
    assert g["totales"]["videos"] == 8
    assert g["totales"]["confiables"] == 5


@pytest.mark.amarillo
def test_el_cache_real_en_disco_es_coherente(exige_resultados, raiz: Path) -> None:  # noqa: ANN001
    """Guarda contra un global.json escrito por una version vieja del codigo."""
    corridas = json.loads((raiz / "resultados" / "corridas.json").read_text(encoding="utf-8"))
    glob = json.loads((raiz / "resultados" / "global.json").read_text(encoding="utf-8"))
    assert glob["totales"]["videos"] == len(corridas)
    confiables = sum(1 for c in corridas if c["confiable"])
    assert glob["totales"]["confiables"] == confiables
    for c in glob["condiciones"]:
        assert c["n_confiables"] <= c["n_videos"]


@pytest.mark.amarillo
def test_dispersion_cero_se_denuncia_como_sospechosa() -> None:
    """Entre mediciones independientes no puede dar exactamente lo mismo: suele
    ser un video duplicado o un cache sin invalidar. Avisarlo es mejor que
    emitir un mu con incerteza cero."""
    g = lote.agregar(lote_de(4, aceleraciones=[2.3, 2.3, 2.3, 2.3]))
    c = next(c for c in g["condiciones"] if c["condicion"] == "4libros")
    assert c.get("sospecha"), "no avisa que la dispersion dio cero"
    assert "duplicados" in c["sospecha"]
