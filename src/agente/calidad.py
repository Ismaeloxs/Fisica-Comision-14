"""Criterios de calidad de una corrida, en un solo lugar.

Antes estos umbrales estaban repartidos en tres modulos con nombres que
chocaban: `MIN_RECORRIDO_CM` valia 3.0 en lote.py y 10.0 en visor.py, y
`MIN_PUNTOS` 15 en lote.py contra `MIN_PUNTOS_CONFIABLE` 25 en visor.py. Leido
asi parecia una contradiccion, pero no lo era: son DOS NIVELES distintos que
quedaron con nombres parecidos. Aca se separan explicitamente.

POR QUE HAY DOS NIVELES

La aceleracion sale del ajuste de s(t) = s0 + v0 t + a t^2 / 2. Para N puntos
igualmente espaciados que cubren un tiempo T, la incerteza del coeficiente
cuadratico vale aproximadamente

    sigma_a ~ sigma_s / (sqrt(N) * T^2)

o sea que no alcanza con "tener puntos": lo que manda es el BRAZO TEMPORAL, que
entra al cuadrado. Y a 120 fps los puntos y el tiempo no son independientes
(T = N / fps), asi que en terminos de N solo:

    sigma_a ~ sigma_s * fps^2 / N^(5/2)

El factor exacto se puede calcular sin ruido, invirtiendo la matriz normal del
ajuste (X^T X)^-1 con t = k/120. Da sigma_a / sigma_s = 390,6 para N = 15 y
114,4 para N = 25: bajar de 25 a 15 puntos empeora la incerteza 3,4 veces. El
exponente medido asi es 2,44, cerca del 2,5 del estimado de arriba (la
diferencia es la correccion por N finito).

Con el sigma_s de 0,4 mm que el proyecto mide con el cuerpo quieto, eso es
sigma_a = 0,156 m/s^2 con 15 puntos contra 0,046 con 25, sobre aceleraciones
del orden de 1 m/s^2. Por eso hay un piso donde el ajuste directamente no se
sostiene, y otro mas exigente por debajo del cual el numero existe pero no
merece entrar a un promedio sin aviso.

El otro criterio es el recorrido, y la razon es la misma vista en el espacio. Lo
que distingue un movimiento acelerado de uno uniforme es cuanto se APARTA s(t)
de una recta. Para un cuerpo que arranca del reposo y recorre L en un tiempo T,
esa separacion maxima (la sagita del tramo) vale

    sagita = a T^2 / 8 = L / 4

Con L = 3 cm la sagita es 7,5 mm, contra un residuo RMS medido de ~2 mm: la
senal de curvatura apenas cuadruplica al ruido. Con L = 10 cm la sagita es
25 mm y la relacion sube a ~12. De ahi los dos valores.
"""

from __future__ import annotations

# --------------------------------------------------------------------------
# NIVEL 1 - descarte duro: con menos que esto el ajuste no mide aceleracion
# --------------------------------------------------------------------------
MIN_PUNTOS_AJUSTE = 15
MIN_RECORRIDO_AJUSTE_CM = 3.0

# Cobertura del seguimiento: con menos cuadros detectados que esto, la ventana
# util se arma interpolando huecos y el sigma de posicion deja de representar
# al ruido real.
MIN_COBERTURA = 0.9

# --------------------------------------------------------------------------
# GUARDA ANTI-FONDO - no mide calidad del ajuste, mide A QUE se le siguio
# --------------------------------------------------------------------------
# Recorrido minimo del objeto EN TODO EL VIDEO, no en la ventana util. Es otra
# pregunta que las de arriba: no "alcanza este ajuste?" sino "el tracker siguio
# al cuerpo o se engancho al fondo?".
#
# Hace falta porque la cobertura NO lo detecta. El rango HSV del jabon tambien
# matchea la regla de madera y la pared, y corrido sobre un video de la tapa da
# 100% de cobertura siguiendo un objeto QUIETO del fondo. Lo que los separa es
# el recorrido: el cuerpo recorre 25-37 cm, un objeto del fondo 1 o 2 cm de
# ruido de centroide. El valor esta puesto bien por encima de ese ruido y bien
# por debajo del recorrido real.
MIN_RECORRIDO_TOTAL_CM = 5.0

# --------------------------------------------------------------------------
# NIVEL 2 - ventana corta: el numero existe, pero se marca en amarillo
# --------------------------------------------------------------------------
# Es el criterio que aparece como "Cortas" en la tabla de hallazgos.md.
MIN_PUNTOS_HOLGADO = 25
MIN_RECORRIDO_HOLGADO_CM = 10.0


def descartar(resumen: dict) -> tuple[bool, str]:
    """Nivel 1 sobre un resumen_dict(). Devuelve (confiable, motivo_si_no).

    Trabaja sobre el dict y no sobre la Corrida para que lote.py pueda evaluar
    tambien las filas que fallaron, que no tienen Corrida.
    """
    if resumen.get("error"):
        return False, resumen["error"]
    if resumen["n_puntos"] < MIN_PUNTOS_AJUSTE:
        return False, (
            f"solo {resumen['n_puntos']} puntos en el ajuste "
            f"(minimo {MIN_PUNTOS_AJUSTE})"
        )
    if resumen["recorrido_cm"] < MIN_RECORRIDO_AJUSTE_CM:
        return False, (
            f"recorrido de {resumen['recorrido_cm']:.1f} cm "
            f"(minimo {MIN_RECORRIDO_AJUSTE_CM})"
        )
    if resumen["aceleracion"][0] <= 0:
        return False, "aceleracion no positiva: el seguimiento fallo"
    if resumen["cobertura"] < MIN_COBERTURA:
        return False, (
            f"el tracker solo encontro el objeto en el "
            f"{resumen['cobertura']:.0%} de los cuadros"
        )
    return True, ""


def ventana_corta(n_puntos: int, recorrido_cm: float) -> bool:
    """Nivel 2: el ajuste cierra, pero con poco brazo temporal o poco recorrido.

    El bool() no es decorativo: recorrido_cm suele venir de una cuenta de numpy,
    asi que la comparacion devuelve un numpy.bool_ y no un bool de Python. Eso
    no es serializable a JSON, y el resultado de esta funcion se guarda en
    corridas.json. Sin el bool() el lote completo cortaba al escribir el archivo,
    despues de haber medido los 61 videos.
    """
    return bool(
        n_puntos < MIN_PUNTOS_HOLGADO or recorrido_cm < MIN_RECORRIDO_HOLGADO_CM
    )
