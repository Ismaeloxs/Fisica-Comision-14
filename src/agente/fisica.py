"""Modelos fisicos del plano inclinado y el diagnostico de una corrida.

El cuerpo DESLIZA. No es un supuesto de comodidad: la consigna pedia
verificarlo ("verificar si el cuerpo desliza o rueda, porque cambia la
ecuacion") y la verificacion ya se hizo, con los tres objetos medidos. Quedo
documentada en hallazgos.md (seccion 4) y se resume asi:

  - La rodadura sin deslizar predice a = g sen@ / (1 + I/(m R^2)), que para
    cualquier cuerpo rigido real da como MINIMO g sen@ / 2 (el aro, el caso mas
    lento). Para la tapa eso es 2,77 m/s^2 a 4 libros y 2,04 m/s^2 a 3 libros,
    y lo medido fue 2,29 y 1,28 m/s^2: la rodadura predice MAS aceleracion de
    la que se midio, asi que no puede explicar el movimiento.
  - El factor 1 + I/(m R^2) que haria falta para cerrarla no es constante entre
    angulos, y tendria que serlo: es geometria del cuerpo, no un parametro
    ajustable.
  - La anomalia que habia disparado la sospecha (mu_d > mu_e) aparece tambien
    en el jabon y en la esponja, que son prismas y no ruedan. O sea que el
    sintoma no distingue rodadura: su causa esta en el ensayo manual de angulo
    critico, en el angulo de 4 libros del Grupo 3 y en la escala px/cm.

Por eso el unico modelo de movimiento que vive aca es el de deslizamiento:

  Desliza:   a = g (sen@ - mu cos@)      ->   mu_d = (g sen@ - a) / (g cos@)

El control de consistencia que queda no es "desliza o rueda" sino la
desigualdad entre coeficientes: si el mu_dinamico despejado de la cinematica
sale MAYOR que el mu_estatico medido por angulo critico, el deslizamiento puro
no cierra, porque el rozamiento al moverse no puede superar al que hubo que
vencer para arrancar. Eso se denuncia, no se tapa.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from uncertainties import umath
from uncertainties.core import Variable

G = 9.81  # m/s^2, La Plata / Buenos Aires


def aceleracion_deslizando(theta: Variable, mu: float) -> Variable:
    return G * (umath.sin(theta) - mu * umath.cos(theta))


def mu_dinamico(a_medida: Variable, theta: Variable) -> Variable:
    """Despeja mu de a = g(sen@ - mu cos@). Vale porque el cuerpo desliza."""
    return (G * umath.sin(theta) - a_medida) / (G * umath.cos(theta))


def mu_estatico_de_angulo_critico(theta_critico: Variable) -> Variable:
    """mu_e = tan(@_c), del angulo al que arranca el movimiento."""
    return umath.tan(theta_critico)


@dataclass
class Fuerzas:
    """Las fuerzas del diagrama de cuerpo libre sobre el plano inclinado.

    Ejes: x a lo largo del plano (positivo pendiente abajo), y perpendicular.

        y:   N - m g cos(theta) = 0          -> N = m g cos(theta)
        x:   m g sen(theta) - f = m a        -> f = m (g sen(theta) - a)

    El cociente f/N no depende de la masa -- se simplifica -- asi que tiene que
    dar exactamente el mismo mu que se despeja de la cinematica. Que coincidan
    es el control de que las fuerzas estan bien planteadas; si alguna vez no
    coinciden, hay un error de signo en alguna parte.
    """

    masa: Variable
    peso: Variable
    normal: Variable
    paralela: Variable
    rozamiento: Variable
    mu_de_fuerzas: Variable

    @property
    def neta(self) -> Variable:
        """Resultante sobre el eje del plano: P sen@ - f = m a."""
        return self.paralela - self.rozamiento


def cuerpo_libre(masa: Variable, theta: Variable, a_medida: Variable) -> Fuerzas:
    """Fuerzas sobre el cuerpo, en newtons, con la incerteza de la masa incluida.

    La masa entra como factor comun en las tres fuerzas, asi que su incerteza
    (1 g sobre masas de 3 a 116 g) las domina. En mu no entra.
    """
    peso = masa * G
    normal = peso * umath.cos(theta)
    paralela = peso * umath.sin(theta)
    rozamiento = masa * (G * umath.sin(theta) - a_medida)
    return Fuerzas(
        masa=masa,
        peso=peso,
        normal=normal,
        paralela=paralela,
        rozamiento=rozamiento,
        mu_de_fuerzas=rozamiento / normal,
    )


def sigmas_entre(a: Variable, b: Variable) -> float:
    """Diferencia entre dos magnitudes, en unidades de sigma combinado."""
    sigma = math.hypot(a.s, b.s)
    return abs(a.n - b.n) / sigma if sigma > 0 else float("inf")


@dataclass
class Diagnostico:
    a_medida: Variable
    theta: Variable
    a_sin_rozamiento: Variable
    mu_d_si_desliza: Variable
    mu_e_referencia: Variable | None
    veredicto: str
    advertencias: list[str]
    fuerzas: Fuerzas | None = None


def diagnosticar(
    a_medida: Variable,
    theta: Variable,
    mu_estatico: Variable | None = None,
    masa: Variable | None = None,
) -> Diagnostico:
    """Contrasta la aceleracion medida con el modelo de deslizamiento.

    Dos controles: que la aceleracion no supere la caida libre sobre el plano
    (imposible con rozamiento) y que el mu_dinamico despejado no supere al
    mu_estatico de referencia (imposible por definicion de los coeficientes).
    """
    advertencias: list[str] = []

    a_libre = G * umath.sin(theta)
    mu_d = mu_dinamico(a_medida, theta)

    if a_medida.n > a_libre.n:
        advertencias.append(
            f"La aceleracion medida ({a_medida.n:.2f}) supera a g sen@ "
            f"({a_libre.n:.2f}): imposible con rozamiento. Revisar la escala "
            f"px/cm o el angulo."
        )

    veredicto = "deslizamiento compatible"
    if mu_estatico is not None and mu_d.n > mu_estatico.n:
        exceso = sigmas_entre(mu_d, mu_estatico)
        advertencias.append(
            f"mu_d = {mu_d.n:.3f} > mu_e = {mu_estatico.n:.3f} "
            f"({exceso:.1f} sigma). El rozamiento dinamico no puede superar "
            f"al estatico: la hipotesis de deslizamiento puro NO se sostiene."
        )
        # No hay un modelo alternativo que ofrecer: la rodadura esta descartada
        # (ver el encabezado del modulo). Lo que queda por revisar es el ensayo
        # de angulo critico, el angulo del plano y la escala px/cm, que es lo
        # que documenta hallazgos.md en su seccion 4.
        advertencias.append(
            "La causa no es rodadura (predice MAS aceleracion que la medida, y "
            "el sintoma aparece igual en el jabon y la esponja, que no ruedan): "
            "revisar el angulo critico medido a mano, el angulo del plano y la "
            "escala px/cm. Ver hallazgos.md seccion 4."
        )
        veredicto = "deslizamiento descartado"

    return Diagnostico(
        a_medida=a_medida,
        theta=theta,
        a_sin_rozamiento=a_libre,
        mu_d_si_desliza=mu_d,
        mu_e_referencia=mu_estatico,
        veredicto=veredicto,
        advertencias=advertencias,
        fuerzas=cuerpo_libre(masa, theta, a_medida) if masa is not None else None,
    )


def informe(d: Diagnostico) -> str:
    lineas = [
        f"  angulo del plano     = {math.degrees(d.theta.n):.2f} +/- "
        f"{math.degrees(d.theta.s):.2f} grados",
        f"  a medida             = {d.a_medida:.3f} m/s^2",
        f"  g sen@ (sin rozam.)  = {d.a_sin_rozamiento:.3f} m/s^2",
        "",
        "  DESLIZAMIENTO  (a = g (sen@ - mu cos@)):",
        f"    mu_dinamico        = {d.mu_d_si_desliza:.4f}",
    ]
    if d.mu_e_referencia is not None:
        lineas.append(
            f"    mu_estatico (ref.) = {d.mu_e_referencia:.4f}   "
            f"(debe cumplirse mu_d < mu_e)"
        )
    if d.fuerzas is not None:
        f = d.fuerzas
        lineas += [
            "",
            f"  CUERPO LIBRE (m = {1000 * f.masa.n:.0f} +/- {1000 * f.masa.s:.0f} g):",
            f"    peso        P = m g           = {1000 * f.peso.n:7.2f} +/- {1000 * f.peso.s:.2f} mN",
            f"    normal      N = P cos@        = {1000 * f.normal.n:7.2f} +/- {1000 * f.normal.s:.2f} mN",
            f"    paralela    P sen@            = {1000 * f.paralela.n:7.2f} +/- {1000 * f.paralela.s:.2f} mN",
            f"    rozamiento  f = m(g sen@ - a) = {1000 * f.rozamiento.n:7.2f} +/- {1000 * f.rozamiento.s:.2f} mN",
            f"    neta        P sen@ - f = m a  = {1000 * f.neta.n:7.2f} +/- {1000 * f.neta.s:.2f} mN",
            f"    control     f/N = {f.mu_de_fuerzas.n:.4f} (debe coincidir con mu_dinamico)",
        ]
    lineas += ["", f"  VEREDICTO: {d.veredicto}"]
    for adv in d.advertencias:
        lineas.append(f"  [!] {adv}")
    return "\n".join(lineas)
