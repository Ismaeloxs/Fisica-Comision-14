"""Diagrama de cuerpo libre dibujado ENCIMA de un cuadro del video.

El diagrama de cuerpo libre ya estaba en el proyecto, pero solo como numeros:
`fisica.cuerpo_libre()` devuelve P, N y f en newtons y el visor los listaba en
una tarjeta. El problema de esa forma es que no se puede auditar la geometria.
Un diagrama es, antes que una tabla, una afirmacion sobre direcciones: que la
normal sale perpendicular a ESTA rampa, que el rozamiento apunta pendiente
arriba sobre ESTE recorrido, y que la aceleracion va en el mismo sentido que la
fuerza neta. Dibujado sobre el cuadro real del video, cualquiera de esas cosas
se ve mal al instante si esta mal; en una lista de mN, no.

Que hay en el dibujo, anclado en el centroide del cuerpo:

  solidas (fuerzas reales)
    P = m g                  vertical hacia abajo, SIEMPRE (no depende del plano)
    N = P cos@               perpendicular al plano, saliendo de la superficie
    f = m(g sen@ - a)        a lo largo del plano, pendiente ARRIBA
  punteadas (auxiliares, no son fuerzas nuevas)
    P sen@ y P cos@          las componentes del peso en los ejes del plano
    F neta = P sen@ - f      la resultante, que es m a
  destacada
    a                        la aceleracion medida, con su incerteza

La aceleracion se dibuja aparte y resaltada porque es lo que este proyecto
mide: todo lo demas se deriva de ella. Va con ESCALA PROPIA -- m/s^2 no se
puede dibujar con la misma regla que los newtons -- y por eso se separa del
cuerpo y se rotula con las dos escalas al pie. Su sentido tiene que coincidir
con el de F neta: si alguna vez no coincide, hay un error de signo.

Los versores salen de la calibracion, no de suponer que la rampa baja hacia la
derecha: `cal.versor_rampa` es el eje sobre el que se proyecta s(t), o sea el
mismo eje con el que se midio la aceleracion. Dibujar las fuerzas sobre ese eje
y no sobre uno nuevo es lo que hace que el diagrama sea un control del calculo
y no un adorno al lado.

Coordenadas: las de la imagen, con y creciendo hacia ABAJO. Es la fuente de
casi todos los errores de signo de este modulo, asi que esta escrito una sola
vez, en versor_normal().
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

# La gravedad en coordenadas de imagen. Vertical de la escena, no del plano.
ABAJO = np.array([0.0, 1.0])

# La flecha mas larga (el peso) ocupa esta fraccion del lado menor del cuadro.
# Con 0.26 el diagrama se lee sin tapar el recorrido del cuerpo.
LARGO_RELATIVO = 0.26
# La aceleracion va un poco mas corta que el peso para que no parezca que
# comparten escala, que es justamente lo que no hacen.
LARGO_RELATIVO_A = 0.21

COLOR_PESO = "#e11d48"
COLOR_NORMAL = "#2563cb"
COLOR_ROZAMIENTO = "#7c3aed"
COLOR_COMPONENTE = "#94a3b8"
COLOR_NETA = "#0f766e"
COLOR_ACELERACION = "#f59e0b"


@dataclass
class Flecha:
    """Una flecha del diagrama, ya en pixeles de la imagen."""

    nombre: str
    formula: str
    valor: str
    origen: np.ndarray
    vector: np.ndarray
    color: str
    punteada: bool = False
    grosor: float = 2.2
    # Lo que se escribe junto a la punta. Por defecto la formula; la
    # aceleracion lleva ademas su valor, que es el numero que se vino a ver.
    rotulo: str = ""

    @property
    def punta(self) -> np.ndarray:
        return self.origen + self.vector

    @property
    def largo_px(self) -> float:
        return float(np.hypot(*self.vector))


@dataclass
class Escena:
    """El diagrama resuelto en geometria, antes de tocar matplotlib.

    Se separa del dibujo para poder testearlo: las direcciones y los sentidos
    se verifican con numeros, que es donde estan los errores que importan. Como
    se ve hay que mirarlo.
    """

    ancla: np.ndarray
    u: np.ndarray  # versor del plano, pendiente abajo
    n: np.ndarray  # versor normal, saliendo de la superficie
    theta_grados: float
    flechas: list[Flecha] = field(default_factory=list)
    aceleracion: Flecha | None = None
    px_por_newton: float = 0.0
    px_por_ms2: float = 0.0

    def por_nombre(self, nombre: str) -> Flecha:
        for f in self.flechas:
            if f.nombre == nombre:
                return f
        if self.aceleracion is not None and self.aceleracion.nombre == nombre:
            return self.aceleracion
        raise KeyError(nombre)


def indice_cuadro_medio(c) -> int:  # noqa: ANN001
    """Indice, dentro de las detecciones, del cuadro que se usa de fondo.

    El medio de la ventana analizada: ahi el cuerpo ya esta deslizando libre
    (no lo sostiene la mano) y todavia no llego al final del recorrido. El
    visor lee de aca para que el cuadro que muestra y el centroide donde ancla
    las flechas sean el MISMO cuadro; calcularlo en dos lugares era la forma
    segura de que un dia dejaran de serlo.
    """
    return (c.i0 + c.i1) // 2


def versor_normal(u: np.ndarray) -> np.ndarray:
    """Normal a la rampa que SALE de la superficie, en coordenadas de imagen.

    Con y hacia abajo, girar u = (ux, uy) noventa grados a (uy, -ux) da el
    sentido que se aleja del plano: para una rampa horizontal, u = (1, 0) y la
    normal queda (0, -1), que en la imagen es hacia arriba.
    """
    return np.array([u[1], -u[0]], dtype=float)


def anclaje(c) -> np.ndarray:  # noqa: ANN001
    """Centroide del cuerpo en el cuadro de fondo, en pixeles."""
    d = c.tray.detecciones[indice_cuadro_medio(c)]
    return np.array([d.x_px, d.y_px], dtype=float)


def _mN(variable) -> str:  # noqa: ANN001
    return f"{1000 * variable.n:.2f} ± {1000 * variable.s:.2f} mN"


def escena(c, forma: tuple[int, ...]) -> Escena:  # noqa: ANN001
    """Arma el diagrama de una corrida sobre un cuadro de tamanio `forma`.

    Args:
        c: la corrida medida, ya con diagnostico y fuerzas.
        forma: shape del cuadro, (alto, ancho, canales).

    Raises:
        ValueError: si la corrida no tiene fuerzas. Pasa en las corridas de
            angulo critico, donde el plano se levanta mientras se filma y no
            hay un theta fijo: sin theta no hay descomposicion que dibujar.
    """
    if c.diagnostico is None or c.diagnostico.fuerzas is None:
        raise ValueError(
            "la corrida no tiene fuerzas calculadas (angulo critico: el plano "
            "se mueve durante la toma, asi que no hay un theta con el que "
            "descomponer el peso)"
        )

    f = c.diagnostico.fuerzas
    u = np.asarray(c.cal.versor_rampa, dtype=float)
    u = u / np.hypot(*u)
    n = versor_normal(u)

    lado = float(min(forma[0], forma[1]))
    px_por_newton = LARGO_RELATIVO * lado / f.peso.n if f.peso.n > 0 else 0.0
    a = float(c.aceleracion.n)
    px_por_ms2 = LARGO_RELATIVO_A * lado / a if a > 0 else 0.0

    p0 = anclaje(c)

    def fuerza(nombre, formula, variable, direccion, color, punteada=False, grosor=2.4):  # noqa: ANN001, ANN202
        # El valor entra CON su signo: si el rozamiento diera negativo (solo
        # puede pasar con a > g sen@, que es fisicamente imposible y el
        # diagnostico ya denuncia), la flecha se da vuelta sola en vez de
        # mentir apuntando pendiente arriba.
        return Flecha(
            nombre=nombre,
            formula=formula,
            valor=_mN(variable),
            origen=p0.copy(),
            vector=direccion * variable.n * px_por_newton,
            color=color,
            punteada=punteada,
            grosor=grosor,
        )

    flechas = [
        fuerza("peso", "P = m g", f.peso, ABAJO, COLOR_PESO),
        fuerza("normal", "N = P cos θ", f.normal, n, COLOR_NORMAL),
        fuerza("rozamiento", "f = m (g sen θ − a)", f.rozamiento, -u, COLOR_ROZAMIENTO),
        fuerza("paralela", "P sen θ", f.paralela, u, COLOR_COMPONENTE, punteada=True, grosor=1.5),
        fuerza(
            "perpendicular", "P cos θ", f.normal, -n, COLOR_COMPONENTE, punteada=True, grosor=1.5
        ),
        fuerza("neta", "P sen θ − f = m a", f.neta, u, COLOR_NETA, punteada=True, grosor=2.0),
    ]

    # La aceleracion sale desplazada hacia afuera del plano: comparte direccion
    # con P sen@ y con la neta, y encimadas las tres no se distingue cual es
    # cual. Separarla ademas subraya que no es una fuerza.
    valor_a = f"{c.aceleracion.n:.3f} ± {c.aceleracion.s:.3f} m/s²"
    aceleracion = Flecha(
        nombre="aceleracion",
        formula="a (medida)",
        valor=valor_a,
        origen=p0 + n * 0.62 * LARGO_RELATIVO * lado,
        vector=u * a * px_por_ms2,
        color=COLOR_ACELERACION,
        grosor=3.6,
        rotulo=f"a = {valor_a}",
    )

    return Escena(
        ancla=p0,
        u=u,
        n=n,
        theta_grados=math.degrees(c.diagnostico.theta.n),
        flechas=flechas,
        aceleracion=aceleracion,
        px_por_newton=px_por_newton,
        px_por_ms2=px_por_ms2,
    )


def _flecha(eje, f: Flecha) -> None:  # noqa: ANN001
    if f.largo_px < 1.0:  # una fuerza nula no se dibuja, se lista
        return
    eje.annotate(
        "",
        xy=tuple(f.punta),
        xytext=tuple(f.origen),
        arrowprops={
            "arrowstyle": "-|>",
            "color": f.color,
            "linewidth": f.grosor,
            "linestyle": (0, (4, 3)) if f.punteada else "solid",
            "shrinkA": 0,
            "shrinkB": 0,
            "mutation_scale": 9 + 4 * f.grosor,
        },
    )
    # El rotulo va pasando la punta, corrido en la direccion de la flecha, para
    # que no quede encima de otra.
    direccion = f.vector / f.largo_px
    texto = f.punta + direccion * 26
    eje.text(
        texto[0],
        texto[1],
        f.rotulo or f.formula,
        color=f.color,
        fontsize=9,
        fontweight="bold" if not f.punteada else "normal",
        ha="center",
        va="center",
        bbox={"facecolor": "white", "alpha": 0.78, "edgecolor": "none", "pad": 1.6},
    )


def dibujar_cuerpo_libre(eje, c, cuadro_rgb) -> None:  # noqa: ANN001
    """Dibuja el diagrama sobre el cuadro, en un eje de matplotlib ya creado.

    Si no hay cuadro (el video no se pudo releer) dibuja igual, sobre fondo
    blanco: la geometria del diagrama no depende de la imagen, y perderla por
    un VideoCapture que fallo seria perder justo lo que se quiere mirar.
    """
    esc = escena(c, cuadro_rgb.shape if cuadro_rgb is not None else (1080, 1920, 3))

    if cuadro_rgb is not None:
        eje.imshow(cuadro_rgb)
    else:
        eje.set_xlim(0, 1920)
        eje.set_ylim(1080, 0)
        eje.set_facecolor("white")

    # La linea del plano, para que se vea respecto de que son perpendiculares
    # la normal y el peso descompuesto.
    lado = float(min(cuadro_rgb.shape[:2])) if cuadro_rgb is not None else 1080.0
    extremo = esc.u * 0.62 * lado
    eje.plot(
        [esc.ancla[0] - extremo[0], esc.ancla[0] + extremo[0]],
        [esc.ancla[1] - extremo[1], esc.ancla[1] + extremo[1]],
        "-",
        color="#fbbd23",
        linewidth=1.1,
        alpha=0.85,
    )
    # Horizontal de referencia y el angulo entre las dos.
    eje.plot(
        [esc.ancla[0], esc.ancla[0] + abs(extremo[0])],
        [esc.ancla[1], esc.ancla[1]],
        ":",
        color="#fbbd23",
        linewidth=1.0,
        alpha=0.7,
    )
    # El angulo rotulado es el theta con el que se hizo la FISICA (de la fuente
    # elegida: la regla del Grupo 3 o el canto de la rampa medido en video), y
    # la linea dibujada es el eje de proyeccion de s(t). No tienen por que
    # coincidir al decimal -- el de la imagen es una proyeccion 2D -- asi que se
    # muestran los dos en vez de dar a entender que son el mismo numero.
    angulo_imagen = math.degrees(math.atan2(abs(esc.u[1]), abs(esc.u[0])))
    eje.text(
        esc.ancla[0] + 0.50 * lado,
        esc.ancla[1] - 0.045 * lado,
        f"θ = {esc.theta_grados:.2f}°   (eje en imagen: {angulo_imagen:.2f}°)",
        color="#8a5a10",
        fontsize=9,
        fontweight="bold",
        bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none", "pad": 1.6},
    )

    for f in esc.flechas:
        _flecha(eje, f)
    if esc.aceleracion is not None:
        _flecha(eje, esc.aceleracion)

    eje.plot(*esc.ancla, "o", color="white", markersize=9, markeredgecolor="black", zorder=5)

    # Los numeros, que son el entregable. En el dibujo van las direcciones; el
    # valor con su incerteza se lee aca al lado.
    filas = [f"m = {1000 * c.masa_kg.n:.0f} ± {1000 * c.masa_kg.s:.0f} g"]
    filas += [f"{f.formula:<20s} {f.valor}" for f in esc.flechas]
    if esc.aceleracion is not None:
        filas.append(f"{esc.aceleracion.formula:<20s} {esc.aceleracion.valor}")
    filas.append(f"control  f/N = {c.diagnostico.fuerzas.mu_de_fuerzas.n:.4f}")
    # Abajo a la izquierda: en estos videos esa esquina es la mesa vacia,
    # mientras que arriba a la izquierda esta el papel rosa de calibracion y la
    # parte alta de la rampa, que son justo lo que conviene no tapar.
    eje.text(
        0.012,
        0.018,
        "\n".join(filas),
        transform=eje.transAxes,
        fontsize=8.5,
        family="monospace",
        va="bottom",
        ha="left",
        bbox={"facecolor": "white", "alpha": 0.88, "edgecolor": "#d6d6dc", "pad": 6},
    )

    eje.set_title(
        f"{c.ruta.stem}  —  diagrama de cuerpo libre sobre el cuadro "
        f"{c.tray.detecciones[indice_cuadro_medio(c)].frame}",
        fontsize=10,
    )
    eje.set_xlabel(
        f"escalas independientes: fuerzas {esc.px_por_newton:.0f} px/N   ·   "
        f"aceleracion {esc.px_por_ms2:.0f} px/(m/s²)   ·   "
        "punteadas: componentes y resultante, no fuerzas nuevas",
        fontsize=8,
        color="#6a6a76",
    )
    eje.set_xticks([])
    eje.set_yticks([])
