"""La ventana del visor.

Existe por un hueco real: visor.py es el archivo mas grande del proyecto (casi
mil lineas) y no tenia ni un test. Los errores que se le escapaban no eran
sutiles -- un import que falta, una pestania que no se monta -- pero solo
aparecian al abrir la ventana a mano, que es justo lo que nadie hace antes de
pushear.

No se prueba como se VE (eso hay que mirarlo), sino que la ventana se arme
entera y que las perillas de la interfaz lleguen al motor de medicion.
"""

from __future__ import annotations

import pytest

tk = pytest.importorskip("tkinter")


@pytest.fixture
def ventana():
    """Un visor armado, o salteado si no hay display donde dibujar."""
    import visor

    try:
        v = visor.Visor()
    except tk.TclError as e:  # sin servidor grafico (CI headless)
        pytest.skip(f"no hay display para tkinter: {e}")
    v.update_idletasks()
    yield v
    v.destroy()


# --------------------------------------------------------------------------
# VERDE
# --------------------------------------------------------------------------


@pytest.mark.verde
def test_la_ventana_se_arma_entera(ventana) -> None:
    import visor

    for atributo, _, _ in visor.Visor.PESTANIAS:
        assert hasattr(ventana, atributo), f"falta el marco {atributo}"
    assert ventana.resumen.winfo_exists(), "el marco scrollable de resumen no se monto"


@pytest.mark.verde
def test_las_pestanias_son_las_declaradas_y_en_orden(ventana) -> None:
    """Se arman desde Visor.PESTANIAS: la lista y la ventana no pueden
    desfasarse, que es lo que pasaba cuando cada pestania se agregaba a mano."""
    import visor

    titulos = [
        ventana.pestanias.tab(i, "text").strip()
        for i in range(ventana.pestanias.index("end"))
    ]
    assert titulos == [t for _, t, _ in visor.Visor.PESTANIAS]


@pytest.mark.verde
def test_el_chat_se_monta_siempre(ventana) -> None:
    """Haya o no clave de API: si no hay, el panel se muestra deshabilitado,
    pero el resto del visor tiene que seguir andando."""
    assert ventana.panel_chat.winfo_exists()


@pytest.mark.verde
def test_la_perilla_de_angulos_llega_al_motor(ventana) -> None:
    """El bug que esto previene: la ventana ofrecia elegir la fuente de angulos
    y la medicion la ignoraba, o al reves se le pasaba posicionalmente al
    parametro equivocado."""
    from medir import FUENTE_ANGULOS_DEFAULT

    assert ventana._opciones().fuente_angulos == FUENTE_ANGULOS_DEFAULT
    ventana.var_angulos.set("laboratorio")
    assert ventana._opciones().fuente_angulos == "laboratorio"
    ventana.var_angulos.set("agente")
    assert ventana._opciones().fuente_angulos == "agente"


# --------------------------------------------------------------------------
# AMARILLO
# --------------------------------------------------------------------------


@pytest.mark.amarillo
def test_la_lista_se_refresca_sin_videos_y_sin_romper(ventana, tmp_path) -> None:
    """Si la carpeta de videos no esta (es lo normal al clonar: pesan ~1 GB y
    no van al repo), la ventana tiene que abrir igual y mostrar una lista
    vacia, no una excepcion."""
    ventana.carpeta = tmp_path
    ventana._refrescar_lista()
    assert ventana.videos == []


@pytest.mark.verde
def test_el_cuerpo_libre_se_pinta_en_su_pestania(ventana) -> None:
    """La pestania nueva: un cuadro del video con las fuerzas dibujadas encima.
    Aca solo se controla que el visor la llene; las direcciones de las flechas
    las verifica test_diagrama.py."""
    from test_diagrama import corrida_falsa

    ventana._pintar_cuerpo_libre(corrida_falsa(), None)
    ejes = ventana.fig_dcl.axes
    assert ejes, "la figura del cuerpo libre quedo vacia"
    textos = " ".join(t.get_text() for t in ejes[0].texts)
    assert "P = m g" in textos and "a = " in textos


@pytest.mark.rojo
def test_sin_fuerzas_la_pestania_explica_por_que_y_no_rompe(ventana) -> None:
    """Corrida de angulo critico: no hay theta fijo, asi que no hay diagrama.
    Una pestania en blanco parece un error del programa; el motivo escrito, no."""
    from test_diagrama import corrida_falsa

    ventana._pintar_cuerpo_libre(corrida_falsa(con_fuerzas=False), None)
    textos = " ".join(t.get_text() for t in ventana.fig_dcl.axes[0].texts)
    assert "Sin diagrama de cuerpo libre" in textos
    assert "angulo critico" in textos
