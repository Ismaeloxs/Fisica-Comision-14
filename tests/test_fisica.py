"""Modelos fisicos: deslizamiento, cuerpo libre y el diagnostico.

La rodadura sin deslizar no se modela mas: se verifico y quedo descartada (ver
el encabezado de fisica.py y hallazgos.md seccion 4). Lo que si se testea es
que no vuelva a entrar por la ventana -- que el modulo no exponga la formula --
y que la evidencia que la descarto siga siendo cierta con los numeros medidos.
"""

from __future__ import annotations

import math

import pytest
from uncertainties import ufloat

import fisica

G = fisica.G
THETA_4L = ufloat(math.radians(34.3527047), math.radians(0.19))
THETA_3L = ufloat(math.radians(24.6243183), math.radians(0.16))
MU_E_TAPA = ufloat(0.29274, 0.0028)


# --------------------------------------------------------------------------
# VERDE
# --------------------------------------------------------------------------


@pytest.mark.verde
def test_sin_rozamiento_la_aceleracion_es_g_sen_theta() -> None:
    a = fisica.aceleracion_deslizando(THETA_4L, mu=0.0)
    assert a.n == pytest.approx(G * math.sin(THETA_4L.n), rel=1e-9)


@pytest.mark.verde
def test_mu_dinamico_invierte_la_formula_de_deslizamiento() -> None:
    """Ida y vuelta: calcular a con un mu y despejarlo tiene que devolverlo."""
    for mu in (0.1, 0.25, 0.4, 0.6):
        a = fisica.aceleracion_deslizando(THETA_4L, mu)
        assert fisica.mu_dinamico(a, THETA_4L).n == pytest.approx(mu, rel=1e-9)


@pytest.mark.verde
def test_fisica_no_expone_el_modelo_de_rodadura() -> None:
    """Guarda contra una reintroduccion. El cuerpo desliza: si manana alguien
    vuelve a agregar aceleracion_rodando() o una tabla de inercias, el visor y
    el chat empiezan de nuevo a ofrecer una hipotesis ya descartada."""
    for nombre in (
        "aceleracion_rodando",
        "factor_inercia_si_rodara",
        "INERCIAS",
        "NOTACION_INERCIA",
    ):
        assert not hasattr(fisica, nombre), f"volvio {nombre} a fisica.py"
    assert "predicciones_rodando" not in fisica.Diagnostico.__annotations__


@pytest.mark.verde
def test_mu_estatico_de_angulo_critico() -> None:
    theta = ufloat(math.radians(16.317), math.radians(0.15))
    assert fisica.mu_estatico_de_angulo_critico(theta).n == pytest.approx(
        math.tan(theta.n), rel=1e-9
    )


@pytest.mark.verde
def test_sigmas_entre_mide_la_distancia_en_sigmas() -> None:
    a = ufloat(2.0, 0.1)
    b = ufloat(2.0, 0.1)
    assert fisica.sigmas_entre(a, b) == pytest.approx(0.0)
    c = ufloat(2.3, 0.1)
    # diferencia 0.3 sobre sigma combinado sqrt(0.01+0.01)=0.1414
    assert fisica.sigmas_entre(a, c) == pytest.approx(0.3 / math.hypot(0.1, 0.1), rel=1e-6)


@pytest.mark.verde
def test_diagnostico_acepta_deslizamiento_cuando_mu_es_coherente() -> None:
    """Con un mu_d claramente menor que el estatico, no hay contradiccion."""
    a = fisica.aceleracion_deslizando(THETA_4L, mu=0.15)
    d = fisica.diagnosticar(a, THETA_4L, MU_E_TAPA)
    assert d.veredicto != "deslizamiento descartado"
    assert not any("no puede superar" in s for s in d.advertencias)


# --------------------------------------------------------------------------
# ROJO
# --------------------------------------------------------------------------


@pytest.mark.rojo
def test_aceleracion_mayor_que_g_sen_theta_se_denuncia() -> None:
    """Imposible con rozamiento: solo puede ser error de escala o de angulo."""
    a = ufloat(G * math.sin(THETA_4L.n) * 1.3, 0.05)
    d = fisica.diagnosticar(a, THETA_4L, MU_E_TAPA)
    assert any("supera a g sen" in s for s in d.advertencias), d.advertencias


@pytest.mark.rojo
def test_angulo_cero_no_divide_por_cero() -> None:
    """A 0 grados cos(theta)=1, asi que mu_dinamico es finito; el que se indefine
    seria a angulo 90, que no existe en este experimento."""
    theta = ufloat(0.0, 0.001)
    mu = fisica.mu_dinamico(ufloat(0.0, 0.01), theta)
    assert math.isfinite(mu.n)


@pytest.mark.rojo
def test_sigmas_entre_con_incerteza_nula_no_rompe() -> None:
    a = ufloat(2.0, 0.0)
    b = ufloat(2.5, 0.0)
    assert fisica.sigmas_entre(a, b) == float("inf")


@pytest.mark.rojo
def test_informe_funciona_sin_mu_estatico_de_referencia() -> None:
    """En angulo critico no hay mu_e con que comparar; no puede romper."""
    a = ufloat(2.3, 0.1)
    d = fisica.diagnosticar(a, THETA_4L, None)
    texto = fisica.informe(d)
    assert "mu_dinamico" in texto
    assert "mu_estatico (ref.)" not in texto


# --------------------------------------------------------------------------
# AMARILLO
# --------------------------------------------------------------------------


@pytest.mark.amarillo
def test_descarta_deslizamiento_cuando_mu_d_supera_al_estatico() -> None:
    """El hallazgo central del proyecto: con la a medida de la tapa a 4 libros,
    el deslizamiento puro es insostenible."""
    a = ufloat(2.324, 0.108)  # medido, 4 corridas confiables
    d = fisica.diagnosticar(a, THETA_4L, MU_E_TAPA)
    assert d.mu_d_si_desliza.n > MU_E_TAPA.n
    assert d.veredicto == "deslizamiento descartado"
    assert any("no puede superar" in s for s in d.advertencias)


@pytest.mark.amarillo
@pytest.mark.parametrize(
    "theta,a_medida",
    [
        (THETA_4L, 2.324),  # tapa, 4 libros, 4 corridas confiables
        (THETA_3L, 1.280),  # tapa, 3 libros
    ],
)
def test_la_rodadura_predice_mas_aceleracion_que_la_medida(theta, a_medida: float) -> None:  # noqa: ANN001
    """La evidencia que descarta la rodadura, escrita como test.

    Rodando sin deslizar, a = g sen@ / (1 + I/mR2). El caso mas lento posible
    para un cuerpo rigido es el aro (I = mR2), o sea g sen@ / 2: cualquier otra
    geometria rueda MAS rapido. Si ese minimo ya supera la aceleracion medida,
    ninguna rodadura explica el movimiento. La formula va escrita aca a
    proposito y no importada de fisica.py: el modulo no la tiene mas, y este
    test es justamente el que justifica que no la tenga.
    """
    minimo_rodando = G * math.sin(theta.n) / 2.0
    assert minimo_rodando > a_medida, (
        f"el minimo rodando ({minimo_rodando:.3f}) ya no supera la a medida "
        f"({a_medida:.3f}): si la medicion cambio, hay que rehacer la "
        "verificacion de hallazgos.md seccion 4 antes de dar por descartada la "
        "rodadura"
    )


@pytest.mark.amarillo
def test_el_factor_de_inercia_medido_no_es_constante_entre_angulos() -> None:
    """La segunda pata de la verificacion: 1+I/mR2 es geometria del cuerpo, no
    un parametro ajustable, asi que si la tapa rodara sin deslizar tendria que
    dar el MISMO numero a 4 y a 3 libros. No da. Igual que el test de arriba,
    la formula va inline porque fisica.py ya no la tiene."""
    a4, a3 = ufloat(2.324, 0.108), ufloat(1.280, 0.057)
    f4 = (G * __import__("uncertainties").umath.sin(THETA_4L) / a4).n
    f3 = (G * __import__("uncertainties").umath.sin(THETA_3L) / a3).n
    assert abs(f4 - f3) > 0.3, (
        f"los factores se volvieron parecidos ({f4:.2f} vs {f3:.2f}): "
        "revisar si cambio la medicion"
    )


@pytest.mark.amarillo
def test_cuerpo_libre_cierra_la_segunda_ley() -> None:
    """La suma de fuerzas sobre el eje del plano tiene que dar masa por
    aceleracion, si no el diagrama esta mal armado."""
    masa = ufloat(0.005, 0.001)
    a = ufloat(2.324, 0.108)
    f = fisica.cuerpo_libre(masa, THETA_4L, a)
    neta = f.paralela.n - f.rozamiento.n
    assert neta == pytest.approx(masa.n * a.n, rel=1e-6), (
        f"F_paralela - F_roz = {neta:.6f} pero m*a = {masa.n * a.n:.6f}"
    )
    # La propiedad .neta es la que dibuja el diagrama de cuerpo libre sobre el
    # cuadro del video: tiene que ser la misma resta, no una reimplementacion.
    assert f.neta.n == pytest.approx(neta, rel=1e-12)


@pytest.mark.amarillo
def test_la_normal_es_el_peso_por_coseno() -> None:
    masa = ufloat(0.116, 0.001)
    f = fisica.cuerpo_libre(masa, THETA_4L, ufloat(2.0, 0.1))
    assert f.normal.n == pytest.approx(masa.n * G * math.cos(THETA_4L.n), rel=1e-6)
    assert f.peso.n == pytest.approx(masa.n * G, rel=1e-9)


# --------------------------------------------------------------------------
# REGRESION GLOBAL DE MU SOBRE VARIOS ANGULOS
# --------------------------------------------------------------------------


@pytest.mark.verde
def test_regresion_mu_recupera_el_mu_exacto_sin_ruido() -> None:
    """Con aceleraciones generadas por el modelo de deslizamiento, la pendiente
    de Y = g sen(theta) - a vs X = g cos(theta) tiene que recuperar mu."""
    angulos = [ufloat(math.radians(g), math.radians(0.2)) for g in (20.8, 23.7, 32.6)]
    for mu_real in (0.18, 0.35, 0.52):
        puntos = [(th, ufloat(fisica.aceleracion_deslizando(th, mu_real).n, 0.05)) for th in angulos]
        reg = fisica.regresion_mu(puntos)
        assert reg.mu.n == pytest.approx(mu_real, rel=1e-9)
        assert reg.mu.s > 0
        assert reg.n_angulos == 3
        assert reg.chi2_reducido == pytest.approx(0.0, abs=1e-12)
        assert reg.ordenada_libre is not None
        assert reg.ordenada_libre.n == pytest.approx(0.0, abs=1e-9)


@pytest.mark.rojo
def test_regresion_mu_rechaza_menos_de_dos_angulos_distintos() -> None:
    """Consigna: un mu obtenido de una sola medicion no sirve."""
    with pytest.raises(ValueError, match="al menos 2 angulos"):
        fisica.regresion_mu([(THETA_4L, ufloat(2.2, 0.1))])
    with pytest.raises(ValueError, match="identicos"):
        fisica.regresion_mu([(THETA_4L, ufloat(2.2, 0.1)), (THETA_4L, ufloat(2.1, 0.1))])


@pytest.mark.amarillo
def test_regresion_mu_escala_la_incerteza_cuando_hay_inconsistencia_entre_angulos() -> None:
    """Si los puntos de distintos angulos no caen en una misma recta, chi2_red
    sube y la incerteza de mu se agranda en vez de quedar falsamente chica."""
    angulos = [ufloat(math.radians(g), math.radians(0.1)) for g in (20.8, 23.7, 32.6)]
    consistentes = [
        (th, ufloat(fisica.aceleracion_deslizando(th, 0.35).n, 0.02)) for th in angulos
    ]
    inconsistentes = [
        (angulos[0], ufloat(fisica.aceleracion_deslizando(angulos[0], 0.30).n, 0.02)),
        (angulos[1], ufloat(fisica.aceleracion_deslizando(angulos[1], 0.35).n, 0.02)),
        (angulos[2], ufloat(fisica.aceleracion_deslizando(angulos[2], 0.45).n, 0.02)),
    ]
    r_ok = fisica.regresion_mu(consistentes)
    r_mal = fisica.regresion_mu(inconsistentes)
    assert r_mal.chi2_reducido > 5.0
    assert r_mal.mu.s > r_ok.mu.s * 2.0
