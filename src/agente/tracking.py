"""Seguimiento del CENTRO DE MASA del cuerpo que desliza.

Que punto se sigue no es un detalle de implementacion: es el punto cuya
aceleracion despues se mete en a = g(sen@ - mu cos@). Esa ecuacion es la del
centro de masa, asi que el punto seguido tiene que ser el centro de masa.

El metodo anterior seguia el centroide de los pixeles que pasaban el umbral
HSV, y eso NO es el centro de masa. La diferencia esta medida en
hallazgos.md §4: dentro de la ventana util el area detectada caia de ~2200 a
~1300 px, con correlacion -0,65 contra la velocidad. La causa es el desenfoque
de movimiento: a 120 fps el cuerpo rapido se estira en el cuadro, el borde
pierde saturacion y esos pixeles dejan de pasar el umbral. Como el barrido no
es simetrico (el desenfoque arrastra el borde de atras), el centroide de lo que
sobrevive se corre respecto del centro real, y el corrimiento depende de la
velocidad. Un sesgo que depende de la velocidad entra directo en el ajuste de
s(t) y ensucia la aceleracion.

La correccion: reconstruir la SILUETA del cuerpo antes de sacar el centroide.

  1. cierre morfologico: vuelve a pegar el borde que el desenfoque desaturo.
  2. relleno de huecos: un brillo especular en el medio del objeto abre un
     agujero en la mascara y corre el centroide hacia el lado opuesto.
  3. casco convexo: los tres cuerpos (tapon, esponja, jabon) son convexos, asi
     que cualquier mordida concava del umbral es un artefacto, no la forma del
     objeto. El casco la devuelve.
  4. momentos de imagen de la silueta rellena: cx = M10/M00, cy = M01/M00. Eso
     es literalmente el centro de masa de la silueta, y para un cuerpo
     homogeneo y convexo es la proyeccion de su centro de masa.

Lo que esto NO arregla: si el umbral se come un tercio entero del cuerpo, el
casco tambien sale mas chico y su centro tambien se corre. Por eso cada
deteccion guarda TAMBIEN el centroide crudo del umbral, y
deriva_centro_de_masa() informa cuanto se separan y si esa separacion
correlaciona con la velocidad. El sesgo queda medido, no supuesto.

Los rangos HSV son dato del laboratorio y se cargan de
datos/referencia/hsv_grupo3.json, no se hardcodean aca.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from calidad import MIN_PUNTOS_AJUSTE
from rutas import ARCHIVO_PERFILES

# Un rango de tono mas ancho que esto ya no discrimina por color: sobre los
# 180 grados de H de OpenCV, 90 es media rueda.
H_SOSPECHOSO = 90


@dataclass(frozen=True)
class PerfilColor:
    """Rango HSV y tamano esperado de un objeto."""

    nombre: str
    hsv_min: tuple[int, int, int]
    hsv_max: tuple[int, int, int]
    area_min: int
    # Sin tope: los perfiles de angulo critico solo necesitan descartar manchas
    # chicas (ruido), porque ahi el objeto esta quieto y no se deforma al
    # moverse. En los perfiles de seguimiento el tope SI importa, porque separa
    # al cuerpo de un libro entero o de la pared.
    area_max: int = 10**9
    uso: str = "seguimiento"
    nota: str = ""
    sospechoso: bool = False

    @property
    def ancho_h(self) -> int:
        return self.hsv_max[0] - self.hsv_min[0]

    def problema(self) -> str | None:
        """Por que este perfil no deberia discriminar por color, si aplica."""
        if self.ancho_h > H_SOSPECHOSO:
            return (
                f"el rango de tono de '{self.nombre}' abarca H {self.hsv_min[0]}-"
                f"{self.hsv_max[0]} ({self.ancho_h} de 180): no discrimina por "
                f"color, el objeto queda separado solo por el area"
            )
        if self.hsv_min[1] < 40:
            return (
                f"la saturacion minima de '{self.nombre}' es {self.hsv_min[1]}: "
                f"entran grises y fondo claro"
            )
        return None


class ErrorPerfiles(RuntimeError):
    """El archivo de perfiles HSV falta o esta mal formado."""


@lru_cache(maxsize=4)
def cargar_perfiles(archivo: Path | None = None) -> dict[str, PerfilColor]:
    """Lee los rangos HSV del laboratorio. Cacheado: se abre una vez por corrida."""
    archivo = archivo or ARCHIVO_PERFILES
    if not archivo.is_file():
        raise ErrorPerfiles(f"Falta {archivo}: ahi viven los rangos HSV del Grupo 3")
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))["perfiles"]
    except (json.JSONDecodeError, KeyError) as e:
        raise ErrorPerfiles(f"{archivo.name} no tiene la forma esperada: {e}") from e

    perfiles: dict[str, PerfilColor] = {}
    for nombre, p in datos.items():
        perfiles[nombre] = PerfilColor(
            nombre=nombre,
            hsv_min=tuple(p["lower"]),
            hsv_max=tuple(p["upper"]),
            area_min=int(p["area_min"]),
            area_max=int(p["area_max"]) if "area_max" in p else 10**9,
            uso=p.get("uso", "seguimiento"),
            nota=p.get("nota", ""),
            sospechoso=bool(p.get("sospechoso", False)),
        )
    return perfiles


def perfil(nombre: str) -> PerfilColor:
    """El perfil de un objeto, con un error legible si no esta."""
    perfiles = cargar_perfiles()
    if nombre not in perfiles:
        raise ErrorPerfiles(
            f"no hay perfil de color para '{nombre}'. Hay: {sorted(perfiles)}"
        )
    return perfiles[nombre]


def verificar_perfiles() -> list[str]:
    """Los problemas de los perfiles cargados, para avisar en cada corrida."""
    return [p for p in (x.problema() for x in cargar_perfiles().values()) if p]


@dataclass
class Deteccion:
    """Donde esta el cuerpo en un cuadro.

    x_px/y_px son el CENTRO DE MASA (centroide de la silueta reconstruida) y
    son los que se usan para la fisica. x_umbral/y_umbral son el centroide
    crudo de los pixeles que pasaron el umbral, y estan solo para medir cuanto
    sesgo tenia el metodo anterior.
    """

    frame: int
    x_px: float
    y_px: float
    area_px: int
    x_umbral: float
    y_umbral: float
    area_umbral: int

    @property
    def deriva_px(self) -> float:
        """Cuanto se separa el centroide del umbral del centro de masa."""
        return float(np.hypot(self.x_px - self.x_umbral, self.y_px - self.y_umbral))


@dataclass
class Trayectoria:
    detecciones: list[Deteccion]
    n_frames: int
    perfil: str

    @property
    def cobertura(self) -> float:
        return len(self.detecciones) / self.n_frames if self.n_frames else 0.0


# El nucleo del cierre es mas grande que el de la apertura a proposito: la
# apertura tiene que borrar motas de pocos pixeles, el cierre tiene que tapar
# el hueco que deja un brillo especular, que es bastante mas ancho.
_NUCLEO_APERTURA = np.ones((5, 5), np.uint8)
_NUCLEO_CIERRE = np.ones((9, 9), np.uint8)


def silueta(mascara: np.ndarray) -> np.ndarray | None:
    """Reconstruye la silueta convexa y rellena de una mascara de un objeto.

    Devuelve una mascara nueva, o None si no quedo contorno. Los pasos son los
    del encabezado del modulo: cerrar, rellenar huecos, casco convexo.
    """
    cerrada = cv2.morphologyEx(mascara, cv2.MORPH_CLOSE, _NUCLEO_CIERRE)
    # RETR_EXTERNAL ignora los contornos interiores, que es exactamente lo que
    # significa "rellenar huecos": el agujero del brillo especular no aparece.
    contornos, _ = cv2.findContours(cerrada, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contornos:
        return None
    mayor = max(contornos, key=cv2.contourArea)
    rellena = np.zeros_like(mascara)
    cv2.drawContours(rellena, [cv2.convexHull(mayor)], -1, 255, thickness=cv2.FILLED)
    return rellena


def centro_de_masa(mascara: np.ndarray) -> tuple[float, float, int] | None:
    """Centro de masa de la silueta de un objeto. Devuelve (cx, cy, area).

    Es el centroide de los momentos de imagen de la silueta rellena, que para
    un cuerpo homogeneo y convexo es la proyeccion de su centro de masa.
    """
    rellena = silueta(mascara)
    if rellena is None:
        return None
    m = cv2.moments(rellena, binaryImage=True)
    if m["m00"] <= 0:
        return None
    return m["m10"] / m["m00"], m["m01"] / m["m00"], int(m["m00"])


def seguir(ruta, perfil: PerfilColor) -> Trayectoria:
    """Recorre el video y devuelve el centro de masa del objeto en cada cuadro.

    El filtro de area se aplica sobre la silueta RELLENA, no sobre los pixeles
    que pasaron el umbral: es el area del objeto, que no deberia cambiar con la
    velocidad, y por lo tanto es un criterio estable.
    """
    cap = cv2.VideoCapture(str(ruta))
    if not cap.isOpened():
        raise ValueError(f"No se pudo abrir {ruta}")

    detecciones: list[Deteccion] = []
    i = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            mascara = cv2.inRange(hsv, perfil.hsv_min, perfil.hsv_max)
            mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, _NUCLEO_APERTURA)

            n, etiquetas, stats, centros = cv2.connectedComponentsWithStats(mascara)
            # Se evalua cada componente por el area de su SILUETA, no por los
            # pixeles crudos: con desenfoque los crudos se caen por debajo de
            # area_min y el objeto desaparece justo cuando va mas rapido.
            mejor = None
            for j in range(1, n):
                if int(stats[j, cv2.CC_STAT_AREA]) < perfil.area_min // 4:
                    continue  # mota: no vale ni reconstruirle la silueta
                componente = np.where(etiquetas == j, 255, 0).astype(np.uint8)
                cm = centro_de_masa(componente)
                if cm is None:
                    continue
                cx, cy, area = cm
                if not (perfil.area_min <= area <= perfil.area_max):
                    continue
                if mejor is None or area > mejor[2]:
                    mejor = (cx, cy, area, j)

            if mejor is not None:
                cx, cy, area, j = mejor
                detecciones.append(
                    Deteccion(
                        frame=i,
                        x_px=cx,
                        y_px=cy,
                        area_px=area,
                        x_umbral=float(centros[j][0]),
                        y_umbral=float(centros[j][1]),
                        area_umbral=int(stats[j, cv2.CC_STAT_AREA]),
                    )
                )
            i += 1
    finally:
        cap.release()

    return Trayectoria(detecciones, i, perfil.nombre)


def proyectar(
    tray: Trayectoria, versor: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Reduce la trayectoria 2D del centro de masa a coordenadas del plano.

    Devuelve (frames, s, n): s a lo largo de la rampa y n perpendicular a ella.
    La perpendicular no se descarta: mientras el cuerpo esta sobre la rampa es
    practicamente constante, y en cuanto se despega cambia de golpe. Es el
    criterio mas limpio para saber donde termina el deslizamiento.
    """
    if not tray.detecciones:
        raise ValueError("Trayectoria vacia")
    frames = np.array([d.frame for d in tray.detecciones], dtype=float)
    x = np.array([d.x_px for d in tray.detecciones])
    y = np.array([d.y_px for d in tray.detecciones])
    s = (x - x[0]) * versor[0] + (y - y[0]) * versor[1]
    n = -(x - x[0]) * versor[1] + (y - y[0]) * versor[0]
    return frames, s, n


def deriva_centro_de_masa(
    tray: Trayectoria, versor: np.ndarray, i0: int, i1: int, fps: float
) -> dict:
    """Cuanto sesgo tenia seguir el umbral en vez del centro de masa.

    Proyecta las dos trayectorias (CM y umbral crudo) sobre el eje de la rampa
    y mide la diferencia y su correlacion contra la velocidad. Es el control de
    que la correccion sirvio: si el area de la silueta ya no correlaciona con
    la velocidad pero la del umbral si, el sesgo estaba donde deciamos.
    """
    if i1 - i0 < 6:
        return {"disponible": False, "motivo": "ventana demasiado corta"}

    dets = tray.detecciones[i0:i1]
    cm = np.array([[d.x_px, d.y_px] for d in dets])
    um = np.array([[d.x_umbral, d.y_umbral] for d in dets])
    s_cm = cm @ versor
    s_um = um @ versor
    offset = s_um - s_cm  # cuanto adelanta el umbral al centro de masa

    t = np.array([d.frame for d in dets]) / fps
    v = np.gradient(s_cm, t)
    area_silueta = np.array([float(d.area_px) for d in dets])
    area_umbral = np.array([float(d.area_umbral) for d in dets])

    def corr(a: np.ndarray) -> float | None:
        if np.std(a) == 0 or np.std(v) == 0:
            return None
        return float(np.corrcoef(a, np.abs(v))[0, 1])

    return {
        "disponible": True,
        "offset_medio_px": float(np.mean(offset)),
        "offset_rango_px": float(np.ptp(offset)),
        # Lo que importa: un offset constante no sesga la aceleracion (se va en
        # las diferencias). Uno que crece con la velocidad, si.
        "correlacion_offset_velocidad": corr(offset),
        "correlacion_area_silueta_velocidad": corr(area_silueta),
        "correlacion_area_umbral_velocidad": corr(area_umbral),
        "area_silueta_mediana_px": float(np.median(area_silueta)),
        "area_umbral_mediana_px": float(np.median(area_umbral)),
    }


# Piso para el recorte de la ventana util: aunque los criterios de fin pidan
# cortar antes, no se baja de la cantidad de puntos con la que el ajuste todavia
# mide algo. Es el mismo numero con el que lote.py descarta una corrida (ver
# calidad.MIN_PUNTOS_AJUSTE): si el recorte dejara menos, la corrida se iba a
# descartar igual, y es mas util entregarla marcada que no entregarla.
MIN_PUNTOS_VENTANA = MIN_PUNTOS_AJUSTE


def _fin_por_perpendicular(
    n: np.ndarray,
    i0: int,
    i1: int,
    k_sigma: float = 6.0,
    n_base: int = 12,
    piso_px: float = 12.0,
    s: np.ndarray | None = None,
    max_desalineacion_deg: float = 5.0,
) -> tuple[int, str]:
    """Fin de ventana por despegue del eje de la rampa.

    Mientras desliza, el centro de masa sigue una recta en la imagen. Si se
    pasa `s`, se ajusta esa recta sobre el tramo inicial (acotando la pendiente
    a ±5 grados) para descontar la pequena desalineacion de 1-2 grados entre el
    papel rosa y la direccion real de bajada en proyeccion 2D; asi solo dispara
    cuando la trayectoria quiebra de verdad al dejar la rampa.

    Piso absoluto: con el cuerpo casi quieto la dispersion perpendicular es de
    decimas de pixel, y k_sigma veces eso dispara con cualquier deriva normal
    del centroide. Despegarse de la rampa significa varios pixeles.
    """
    fin_base = min(i0 + n_base, i1)
    if s is not None:
        # Si en los primeros n_base cuadros el cuerpo apenas se movio, extender
        # el tramo de ajuste hasta ~120 px de avance (con tope en 1/3 de ventana)
        # para que la pendiente n(s) este bien condicionada.
        tope_base = min(i1, i0 + max(n_base, (i1 - i0) // 3))
        while fin_base < tope_base and (s[fin_base - 1] - s[i0]) < 120.0:
            fin_base += 1

    tramo_n = n[i0:fin_base]
    if len(tramo_n) < 4:
        return i1, "sin datos para el control perpendicular"

    base = float(np.median(tramo_n[:n_base]))
    sigma_base = float(np.std(tramo_n[:n_base], ddof=1)) or 1.0
    umbral_base = max(k_sigma * sigma_base, piso_px)

    if s is not None and (s[fin_base - 1] - s[i0]) >= 40.0:
        tramo_s = s[i0:fin_base]
        m, b = np.polyfit(tramo_s, tramo_n, 1)
        lim_m = math.tan(math.radians(max_desalineacion_deg))
        if abs(m) > lim_m:
            m = math.copysign(lim_m, m)
            b = float(np.median(tramo_n - m * tramo_s))
        residuo_base = tramo_n - (m * tramo_s + b)
        sigma = float(np.std(residuo_base, ddof=1)) or 1.0
        umbral = max(k_sigma * sigma, piso_px)
        for k in range(fin_base, i1):
            if abs(n[k] - base) > umbral_base and abs(n[k] - (m * s[k] + b)) > umbral:
                return k - 2, f"se despega del eje de la rampa en el indice {k} ({umbral:.1f} px)"
        return i1, "no se despega del eje"

    for k in range(i0 + n_base, i1):
        if abs(n[k] - base) > umbral_base:
            return k - 2, f"se despega del eje de la rampa en el indice {k} ({umbral_base:.1f} px)"
    return i1, "no se despega del eje"


def _fin_por_area(
    areas: np.ndarray, i0: int, i1: int, tolerancia: float = 1.25, n_base: int = 15
) -> tuple[int, str]:
    """Fin de ventana por salto del area de la silueta.

    Mientras el cuerpo desliza sobre la rampa, su silueta es la misma: el area
    es practicamente constante. Cuando llega al borde se tumba y muestra otra
    cara (el area salta por arriba), o cae por el borde ocultandose de golpe
    (caida brusca y sostenida > 25% respecto de los cuadros previos). Es la
    senal mas limpia del final del deslizamiento.

    Este criterio ya existia en el proyecto pero estaba desconectado, y con
    razon: sobre el area CRUDA del umbral no servia, porque esa area variaba
    4,5 veces dentro de la ventana por el desenfoque de movimiento y cualquier
    tolerancia razonable disparaba en falso. Sobre el area de la silueta
    reconstruida, que varia ~5%, vuelve a ser utilizable. Es el beneficio
    concreto de seguir el centro de masa.
    """
    tramo = areas[i0 : min(i0 + n_base, i1)]
    if len(tramo) < 4:
        return i1, "sin datos para el control de area"
    base = float(np.median(tramo))
    if base <= 0:
        return i1, "area de base nula"
    sigma_area = float(np.std(tramo, ddof=1))
    for k in range(i0 + n_base, i1):
        if areas[k] > base * tolerancia:
            return k - 2, (
                f"el area de la silueta salta {areas[k] / base:.2f}x en el indice {k}: "
                f"el cuerpo se tumba al dejar la rampa"
            )
        if k + 3 <= i1:
            prev = float(np.median(areas[k - 12 : k - 2]))
            caida_min = max(prev * 0.25, 5.0 * sigma_area)
            if prev > 0 and np.all(areas[k : k + 3] < prev - caida_min):
                return k - 2, (
                    f"el area de la silueta cae bruscamente a {areas[k] / prev:.2f}x "
                    f"en el indice {k}: el cuerpo deja la rampa"
                )
    return i1, "el area de la silueta se mantiene"


def fin_de_ventana(
    n: np.ndarray, areas: np.ndarray, i0: int, i1: int, s: np.ndarray | None = None
) -> tuple[int, str]:
    """Donde termina de verdad el deslizamiento sobre la rampa.

    Dos senales independientes marcan el mismo evento (el cuerpo deja la
    rampa) y se toma la que dispara PRIMERO, porque a partir de ahi el
    movimiento ya no es el que modela a = g(sen@ - mu cos@): el cuerpo se
    tumba, toca la mesa y frena.

    Que esto importa esta medido: incluir los 12 cuadros posteriores a la
    salida en Tapa 4Libros Video1 baja la aceleracion ajustada de 2,24 a 1,30
    m/s^2 y multiplica por cuatro el residuo, porque el ajuste cuadratico
    promedia el tramo acelerado con el tramo frenado.
    """
    candidatos = [
        _fin_por_perpendicular(n, i0, i1, s=s),
        _fin_por_area(areas, i0, i1),
    ]
    k, motivo = min(candidatos, key=lambda c: c[0])
    piso = min(i0 + MIN_PUNTOS_VENTANA, i1)
    if k < piso:
        return piso, f"{motivo} (recortado al minimo de {MIN_PUNTOS_VENTANA} puntos)"
    return k, motivo


def sigma_posicion(tray: Trayectoria, versor: np.ndarray, n_quietos: int = 20) -> float:
    """Incerteza de localizacion, medida con el objeto QUIETO.

    Al principio del video el cuerpo esta sostenido por la mano y no se mueve.
    La dispersion del centro de masa en esos cuadros es el ruido del detector,
    que es lo que hay que propagar. No se inventa un numero.

    Sigue siendo una cota inferior: en reposo no hay desenfoque. Cuanto queda
    sin cubrir lo mide deriva_centro_de_masa().
    """
    if len(tray.detecciones) < n_quietos:
        raise ValueError("Muy pocas detecciones para estimar el ruido")
    _, s, _ = proyectar(tray, versor)
    return float(np.std(s[:n_quietos], ddof=1))


def ventana_deslizamiento(
    frames: np.ndarray,
    s: np.ndarray,
    fps: float,
    n_quietos: int = 20,
    k_sigma: float = 8.0,
    margen_final: int = 3,
    piso_px: float = 3.0,
) -> tuple[int, int]:
    """Indices entre los que el cuerpo esta deslizando sobre la rampa.

    Recorta dos tramos que no sirven:
      - el principio, donde la mano todavia sostiene el cuerpo;
      - el final, donde el cuerpo ya dejo la rampa.

    El arranque NO se detecta umbralizando la velocidad instantanea. A 120 fps
    un ruido de posicion de ~1 px se convierte en ~120 px/s de ruido en la
    derivada, que supera a la velocidad real de los primeros cuadros: el
    umbral dispara con el cuerpo todavia quieto. Se usa en cambio el
    DESPLAZAMIENTO acumulado respecto de la linea de base, que no amplifica el
    ruido, y se exige que el avance se sostenga en los cuadros siguientes para
    no arrancar en un pico aislado.
    """
    if len(s) < n_quietos + 10:
        raise ValueError("Muy pocos puntos para encontrar la ventana")

    base = float(np.median(s[:n_quietos]))
    sigma = float(np.std(s[:n_quietos], ddof=1)) or 1.0
    # Piso absoluto, por el mismo motivo que en el control perpendicular: el
    # centro de masa de la silueta es MAS estable que el centroide del umbral
    # (es lo que se buscaba), asi que sigma en reposo baja y k_sigma*sigma
    # puede quedar en menos de un pixel. Con un umbral asi la ventana arranca
    # con la mano todavia sosteniendo el cuerpo, y esos cuadros meten una
    # velocidad inicial espuria en el ajuste.
    umbral = base + max(k_sigma * sigma, piso_px)

    i0 = None
    for i in range(n_quietos, len(s) - 5):
        if s[i] > umbral and np.all(np.diff(s[i : i + 5]) > 0):
            i0 = i
            break
    if i0 is None:
        raise ValueError("No se detecto el arranque del deslizamiento")

    # el final: ultimo cuadro en que sigue avanzando de forma sostenida
    i1 = len(s)
    for i in range(i0 + 5, len(s) - 3):
        if np.all(np.diff(s[i : i + 4]) <= 0):
            i1 = i
            break

    i1 = max(i0 + 10, i1 - margen_final)
    return i0, min(i1, len(s))
