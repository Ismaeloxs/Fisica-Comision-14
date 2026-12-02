"""Angulos medidos por el agente: calculo, validacion y cache en disco.

    python src/agente/angulos_agente.py --ver            # muestra lo guardado
    python src/agente/angulos_agente.py                  # recalcula todo y guarda
    python src/agente/angulos_agente.py --solo-libros    # rapido (~1 min)
    python src/agente/angulos_agente.py --solo-criticos  # lento (~5 min)
    python src/agente/angulos_agente.py --validar        # control imagen vs regla
    python src/agente/angulos_agente.py --video "Tapa Angulo Critico Video1.mp4"

Resultado principal: datos/agente/angulos.json (y los .csv/.png de cada corrida
critica en resultados/angulo_critico/). medir.py y visor.py leen ese JSON via
cargar() sin tener que procesar todos los videos cada vez.

QUE MIDE
  - Angulo del plano en las corridas con libros (2, 3 y 4 libros): el canto de
    madera de la rampa en los primeros cuadros de CADA video, cuando el objeto
    todavia esta sostenido y la rampa se ve entera (recta_rampa, corregido por
    el giro de la camara medido sobre los bordes verticales del termo).
      - Para la fisica de una corrida se usa el angulo de ESE video.
      - Su incerteza es la dispersion entre los videos de la misma condicion.
  - Angulo critico de cada objeto (-> mu_e = tan theta_c): en esos videos la
    rampa se levanta a mano hasta que el objeto arranca. Cuadro a cuadro se
    mide el angulo de la rampa y d(t) = distancia objeto-papel a lo largo del
    plano. El arranque se toma por deslizamiento (> 1 cm/s sostenido) o, si el
    objeto solo se corre despacio (creep, como la esponja), cuando supera 0,3 cm
    desde su posicion inicial. La incerteza de mu_e usa dispersion / sqrt(n).

LIMITACIONES QUE HAY QUE REPORTAR
  - El angulo en la imagen es una PROYECCION 2D. --validar cuantifica cuanto
    difiere del angulo de la regla en los videos con libros (-1,8, -0,9 y +0,6
    grados para 4, 3 y 2 libros).
  - theta_c se mide levantando la rampa a pulso: las microvibraciones de la
    mano destraban los cuerpos antes de tiempo (sobre todo la esponja, de 3 g),
    asi que mu_e sale subestimado. Es la causa principal de que despues el
    mu_dinamico salga por encima del estatico.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from uncertainties import ufloat, umath
from uncertainties.core import Variable

from inventario import CARPETA_VIDEOS, CONDICION_A_ANGULO, OBJETOS, parsear_nombre
from referencia import cargar as cargar_referencia
from rutas import ANGULO_CRITICO as SALIDA_CRITICOS
from rutas import ARCHIVO_ANGULOS as ARCHIVO
from tracking import perfil as perfil_color

VERSION = 1

# El framerate y el largo del papel son MEDICIONES del laboratorio, no
# constantes del codigo: salen de datos/referencia/laboratorio.json igual que
# los angulos y las masas. Antes estaban escritos aca otra vez (FPS = 120.0 y
# LARGO_PAPEL_CM = 7.5), o sea el mismo numero en dos lugares que podian
# separarse sin que nada avisara.
_REF = cargar_referencia()
FPS = float(_REF.fps_declarado)
LARGO_PAPEL_CM = _REF.patron_cm.n

ESCALA = 0.5  # se procesa a 960x540: sobra para el angulo y es 4 veces mas rapido

# Las condiciones con angulo fijo y los objetos salen de inventario.py, que es
# el modulo que sabe como se llaman los videos.
CONDICIONES = tuple(CONDICION_A_ANGULO)
OBJETOS_CRITICO = OBJETOS
CUADROS_LIBROS = 30  # primeros cuadros de cada video (el objeto todavia quieto)

# --- colores ---
# Los rangos HSV viven en datos/referencia/hsv_grupo3.json con
# uso="angulo_critico", no aca. Son dato del experimento: recalibrar tiene que
# ser editar un JSON, no tocar Python. Que no coincidan con los perfiles de
# seguimiento del mismo objeto es correcto y esta explicado en ese archivo: la
# escena de los videos de angulo critico es otra.
_MADERA = perfil_color("rampa_madera")
_ROSA = perfil_color("papel_rosa_critico")
MADERA_MIN, MADERA_MAX = _MADERA.hsv_min, _MADERA.hsv_max
ROSA_MIN, ROSA_MAX = _ROSA.hsv_min, _ROSA.hsv_max
OBJETOS_HSV = {
    nombre: (perfil_color(f"{nombre}_critico").hsv_min, perfil_color(f"{nombre}_critico").hsv_max)
    for nombre in OBJETOS
}
AREA_MIN = {
    "madera": _MADERA.area_min,
    "rosa": _ROSA.area_min,
    "objeto": perfil_color("tapa_critico").area_min,
}
BANDA_OBJETO_PX = 90

# Criterios de arranque para angulo critico
V_DESLIZA_CM_S = 1.0
SOSTENER_S = 0.25
CORRIMIENTO_CM = 0.3
VENTANA_V_S = 0.25  # suavizado (Savitzky-Golay) para derivar d(t)

PATRON_CRITICO = re.compile(
    r"^(?P<objeto>Tapa|Esponja|Jabon) Angulo Critico Video(?P<rep>\d+)(?P<dup>\(\d+\))?\.mp4$",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- lectura cache


@dataclass
class AngulosAgente:
    datos: dict

    @property
    def generado(self) -> str:
        return self.datos.get("_generado", "?")

    def angulo_rad(self, archivo: str, condicion: str) -> Variable | None:
        """Angulo del plano para esa corrida, o None si no esta medido."""
        cond = self.datos.get("condiciones", {}).get(condicion)
        if not cond:
            return None
        sigma = math.radians(cond["sigma_grados"])
        propio = cond.get("por_video", {}).get(archivo)
        valor = propio if propio is not None else cond["theta_grados"]
        return ufloat(math.radians(valor), sigma)

    def angulo_condicion_rad(self, condicion: str) -> Variable | None:
        """Angulo del plano PROMEDIO de una condicion, sin mirar ningun video.

        Es el que corresponde cuando se agrega sobre repeticiones. El de
        angulo_rad() es el de UN video, y con la fuente "agente" esos difieren
        de verdad: en tapa 4libros van de 31,70 a 33,28 grados. Usar el de una
        corrida cualquiera como angulo del grupo corre el mu del grupo hasta
        0,035, que es del orden de su propia barra de error.
        """
        cond = self.datos.get("condiciones", {}).get(condicion)
        if not cond:
            return None
        return ufloat(
            math.radians(cond["theta_grados"]), math.radians(cond["sigma_grados"])
        )

    def descripcion_angulo(self, archivo: str, condicion: str) -> str:
        cond = self.datos["condiciones"][condicion]
        if archivo in cond.get("por_video", {}):
            return (
                f"agente: canto de la rampa en este video "
                f"(sigma = dispersion entre {cond['n']} videos de {condicion})"
            )
        return f"agente: promedio de {cond['n']} videos de {condicion} (este video no se midio)"

    def descripcion_angulo_condicion(self, condicion: str) -> str:
        cond = self.datos["condiciones"][condicion]
        return (
            f"agente: canto de la rampa, promedio de los {cond['n']} videos de "
            f"{condicion} (sigma = dispersion entre ellos)"
        )

    def angulo_critico_rad(self, objeto: str) -> Variable | None:
        """theta_c en radianes medido por el agente, o None si no lo mide."""
        c = self.datos.get("criticos", {}).get(objeto)
        if not c or c.get("fuente") != "agente":
            return None
        return ufloat(math.radians(c["theta_c_grados"]), math.radians(c["sigma_grados"]))

    def mu_estatico(self, objeto: str) -> Variable | None:
        """mu_e = tan(theta_c) medido por el agente, o None si no lo mide."""
        th = self.angulo_critico_rad(objeto)
        return umath.tan(th) if th is not None else None

    def descripcion_mu_e(self, objeto: str) -> str:
        c = self.datos["criticos"][objeto]
        crit = f", {c['criterio']}" if c.get("criterio") else ""
        return (
            f"agente: angulo critico{crit}, promedio de {c['n']} videos "
            f"(sigma = dispersion / raiz de n)"
        )


_cache: tuple[float, AngulosAgente | None] | None = None


def cargar(archivo: Path = ARCHIVO) -> AngulosAgente | None:
    """Lee el archivo guardado. None si no existe (hay que correr este script).

    Se recuerda en memoria y se relee solo si el archivo cambio.
    """
    global _cache
    if not archivo.is_file():
        return None
    mtime = archivo.stat().st_mtime
    if _cache is not None and _cache[0] == mtime:
        return _cache[1]
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    if datos.get("_version") != VERSION:
        return None
    obj = AngulosAgente(datos)
    _cache = (mtime, obj)
    return obj


# ---------------------------------------------------------------- deteccion


def _componentes(mascara: np.ndarray, area_min: int):
    n, etiquetas, stats, centros = cv2.connectedComponentsWithStats(mascara)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= area_min:
            yield i, etiquetas, int(stats[i, cv2.CC_STAT_AREA]), centros[i]


def recta_rampa(hsv: np.ndarray) -> tuple[float, np.ndarray, np.ndarray, float] | None:
    """(angulo_imagen_rad, punto, versor, largo_px) del canto de madera, o None.

    El versor apunta hacia abajo de la rampa (hacia la derecha en estos
    videos). angulo > 0 significa que el extremo izquierdo esta mas alto.
    """
    m = cv2.inRange(hsv, MADERA_MIN, MADERA_MAX)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mejor = None
    for i, et, _, _ in _componentes(m, AREA_MIN["madera"]):
        ys, xs = np.where(et == i)
        pts = np.column_stack([xs, ys]).astype(np.float64)
        centro = pts.mean(axis=0)
        _, sv, vt = np.linalg.svd(pts - centro, full_matrices=False)
        u = vt[0]
        if u[0] < 0:
            u = -u
        proy = (pts - centro) @ u
        largo = float(proy.max() - proy.min())
        elongacion = sv[0] / max(sv[1], 1e-9)
        ang = math.atan2(u[1], u[0])
        if elongacion < 6 or abs(math.degrees(ang)) > 60:
            continue
        if mejor is None or largo > mejor[3]:
            mejor = (ang, centro, u, largo)
    return mejor


def mancha(hsv: np.ndarray, hsv_min, hsv_max, area_min: int, filtro=None):
    """Centroide de la mancha mas grande que pasa el filtro, o None."""
    m = cv2.inRange(hsv, hsv_min, hsv_max)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mejor, mejor_area = None, 0
    for _, _, area, c in _componentes(m, area_min):
        if filtro is not None and not filtro(c):
            continue
        if area > mejor_area:
            mejor, mejor_area = np.array(c, dtype=np.float64), area
    return mejor


def largo_papel(hsv: np.ndarray, u: np.ndarray, centro: np.ndarray) -> float:
    """Largo del papel rosa proyectado sobre el eje de la rampa, en pixeles."""
    m = cv2.inRange(hsv, ROSA_MIN, ROSA_MAX)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, et, _, cs = cv2.connectedComponentsWithStats(m)
    if n <= 1:
        return float("nan")
    j = 1 + int(np.argmin(np.linalg.norm(cs[1:] - centro, axis=1)))
    ys, xs = np.where(et == j)
    proy = xs * u[0] + ys * u[1]
    return float(proy.max() - proy.min())


def giro_camara(frame_bgr: np.ndarray) -> float | None:
    """Giro de la camara en radianes (0 si esta derecha), medido sobre el termo."""
    gris = cv2.GaussianBlur(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    bordes = cv2.Canny(gris, 30, 90)
    alto, ancho = gris.shape
    bordes[:, : int(0.55 * ancho)] = 0
    bordes[:, int(0.85 * ancho) :] = 0
    lineas = cv2.HoughLinesP(
        bordes, 1, np.pi / 720, threshold=50, minLineLength=int(0.12 * alto), maxLineGap=10
    )
    if lineas is None:
        return None
    angs, pesos = [], []
    for x1, y1, x2, y2 in lineas.reshape(-1, 4):
        if y2 < y1:
            x1, y1, x2, y2 = x2, y2, x1, y1
        a = math.atan2(y2 - y1, x2 - x1) - math.pi / 2
        if abs(math.degrees(a)) < 4:
            angs.append(a)
            pesos.append(math.hypot(x2 - x1, y2 - y1))
    if len(angs) < 2:
        return None
    return float(np.average(angs, weights=pesos))


# ------------------------------------------------------- videos angulo critico


@dataclass
class SerieCritica:
    frames: np.ndarray
    theta_img: np.ndarray
    d_px: np.ndarray
    perp_px: np.ndarray
    papel_px: np.ndarray
    giro: float
    giro_detectado: bool


def recorrer_critico(ruta: Path, objeto: str, paso: int = 2) -> SerieCritica:
    cap = cv2.VideoCapture(str(ruta))
    if not cap.isOpened():
        raise ValueError(f"No se pudo abrir {ruta}")
    hsv_obj = OBJETOS_HSV[objeto]
    frames, thetas, ds, perps, papeles = [], [], [], [], []
    giro = None
    giro_ok = False
    i = 0
    try:
        while True:
            ok = cap.grab()
            if not ok:
                break
            if i % paso:
                i += 1
                continue
            ok, fr = cap.retrieve()
            if not ok:
                break
            fr = cv2.resize(fr, None, fx=ESCALA, fy=ESCALA, interpolation=cv2.INTER_AREA)
            if giro is None:
                g = giro_camara(fr)
                giro_ok = g is not None
                giro = g if g is not None else 0.0
            hsv = cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)

            th, d, pp, lp = np.nan, np.nan, np.nan, np.nan
            r = recta_rampa(hsv)
            if r is not None:
                ang, p0, u, largo = r
                th = ang
                nrm = np.array([-u[1], u[0]])

                def cerca(c, p0=p0, u=u, nrm=nrm, largo=largo):
                    v = np.asarray(c) - p0
                    return abs(v @ nrm) < BANDA_OBJETO_PX and abs(v @ u) < 0.75 * largo

                papel = mancha(hsv, ROSA_MIN, ROSA_MAX, AREA_MIN["rosa"], cerca)
                if papel is not None:
                    lp = largo_papel(hsv, u, papel)
                obj = mancha(hsv, *hsv_obj, AREA_MIN["objeto"], cerca)
                if papel is not None and obj is not None:
                    d = float((obj - papel) @ u)
                    pp = float((obj - p0) @ nrm)
            frames.append(i)
            thetas.append(th)
            ds.append(d)
            perps.append(pp)
            papeles.append(lp)
            i += 1
    finally:
        cap.release()
    return SerieCritica(
        np.array(frames, dtype=float),
        np.array(thetas),
        np.array(ds) / ESCALA,
        np.array(perps) / ESCALA,
        np.array(papeles) / ESCALA,
        float(giro or 0.0),
        bool(giro_ok) if frames else False,
    )


def _rellenar(x: np.ndarray, max_hueco: int) -> np.ndarray:
    """Interpola linealmente huecos (NaN) cortos; deja NaN los largos."""
    y = x.copy()
    idx = np.arange(len(y))
    ok = ~np.isnan(y)
    if ok.sum() < 2:
        return y
    interp = np.interp(idx, idx[ok], y[ok])
    j = 0
    while j < len(y):
        if np.isnan(y[j]):
            k = j
            while k < len(y) and np.isnan(y[k]):
                k += 1
            if k - j <= max_hueco and j > 0 and k < len(y):
                y[j:k] = interp[j:k]
            j = k
        else:
            j += 1
    return y


def detectar_por_velocidad(t: np.ndarray, d_cm: np.ndarray) -> dict:
    """Arranque por velocidad (deslizamiento) y por corrimiento acumulado."""
    from scipy.signal import savgol_filter

    dt = float(np.median(np.diff(t)))
    d = _rellenar(d_cm, max_hueco=int(0.1 / dt))
    w = int(round(VENTANA_V_S / dt)) | 1
    v = np.full_like(d, np.nan)
    ok = ~np.isnan(d)
    j = 0
    while j < len(d):
        if not ok[j]:
            j += 1
            continue
        k = j
        while k < len(d) and ok[k]:
            k += 1
        if k - j > w:
            v[j:k] = savgol_filter(d[j:k], w, 2, deriv=1, delta=dt)
        j = k

    n_sost = max(2, int(round(SOSTENER_S / dt)))
    i_desliza = None
    for j in range(len(v) - n_sost):
        if np.all(v[j : j + n_sost] > V_DESLIZA_CM_S):
            i_desliza = j
            break

    n_base = max(3, int(round(0.3 / dt)))
    base = np.nanmedian(d[:n_base]) if np.any(~np.isnan(d[:n_base])) else np.nan
    i_corr = None
    n_conf = max(3, int(round(0.1 / dt)))
    if not np.isnan(base):
        for j in range(n_base, len(d) - n_conf):
            if np.all(d[j : j + n_conf] - base > CORRIMIENTO_CM):
                i_corr = j
                break
    return {"i_desliza": i_desliza, "i_corrimiento": i_corr, "v_cm_s": v, "d_cm": d}


def _angulo_en(theta: np.ndarray, k: int, paso: int) -> tuple[float, float] | None:
    """(theta, sigma) de la rampa en el indice k, en radianes."""
    ventana = max(3, int(0.05 * FPS / paso))
    w = theta[max(0, k - ventana) : k + 1]
    w = w[~np.isnan(w)]
    if len(w) == 0:
        return None
    th = float(np.median(w))
    w_larga = theta[max(0, k - int(FPS / paso)) : k + 1]
    x = np.arange(len(w_larga))
    ok = ~np.isnan(w_larga)
    if ok.sum() > 5:
        coef = np.polyfit(x[ok], w_larga[ok], 1)
        ruido = float(np.std(w_larga[ok] - np.polyval(coef, x[ok]), ddof=2))
        subida = abs(coef[0]) * 2
    else:
        ruido, subida = (float(np.std(w)) if len(w) > 1 else 0.0), 0.0
    return th, math.hypot(ruido, subida)


@dataclass
class ResultadoVideo:
    archivo: str
    objeto: str
    repeticion: int
    duplicado: bool
    n_cuadros: int
    cobertura_rampa: float
    cobertura_objeto: float
    giro_camara_grados: float
    giro_detectado: bool
    cuadro_arranque: int | None = None
    t_arranque_s: float | None = None
    theta_c_grados: float | None = None
    sigma_theta_c_grados: float | None = None
    mu_e: float | None = None
    sigma_mu_e: float | None = None
    px_por_cm: float | None = None
    theta_max_grados: float | None = None
    theta_corrimiento_grados: float | None = None
    t_corrimiento_s: float | None = None
    error: str | None = None
    avisos: list[str] = field(default_factory=list)


def medir_video_critico(
    ruta: Path, objeto: str, paso: int = 2, graficar: bool = True
) -> ResultadoVideo:
    m = PATRON_CRITICO.match(ruta.name)
    rep = int(m.group("rep")) if m else 0
    dup = bool(m and m.group("dup"))
    s = recorrer_critico(ruta, objeto, paso)
    theta = s.theta_img - s.giro
    res = ResultadoVideo(
        archivo=ruta.name,
        objeto=objeto,
        repeticion=rep,
        duplicado=dup,
        n_cuadros=int(s.frames[-1]) + 1 if len(s.frames) else 0,
        cobertura_rampa=float(np.mean(~np.isnan(theta))) if len(theta) else 0.0,
        cobertura_objeto=float(np.mean(~np.isnan(s.d_px))) if len(theta) else 0.0,
        giro_camara_grados=math.degrees(s.giro),
        giro_detectado=s.giro_detectado,
    )
    if not s.giro_detectado:
        res.avisos.append("no se pudo medir el giro de camara (termo): angulo sin corregir")
    if res.cobertura_objeto < 0.3:
        res.error = f"el objeto se detecto solo en el {res.cobertura_objeto:.0%} de los cuadros"
        _guardar_serie_critica(ruta, s, theta, None, res, graficar)
        return res
    lp = s.papel_px[~np.isnan(s.papel_px)]
    if len(lp) < 10:
        res.error = "no se pudo medir el papel rosa para la escala"
        _guardar_serie_critica(ruta, s, theta, None, res, graficar)
        return res
    px_cm = float(np.median(lp)) / LARGO_PAPEL_CM
    res.px_por_cm = px_cm
    t = s.frames / FPS
    det = detectar_por_velocidad(t, s.d_px / px_cm)
    s.v_cm_s = det["v_cm_s"]
    th_ok = theta[~np.isnan(theta)]
    res.theta_max_grados = float(np.degrees(np.percentile(th_ok, 99))) if len(th_ok) else None

    kc = det["i_corrimiento"]
    if kc is not None:
        r = _angulo_en(theta, kc, paso)
        if r is not None:
            res.theta_corrimiento_grados = math.degrees(r[0])
            res.t_corrimiento_s = float(t[kc])
    s.k_corr = kc

    k = det["i_desliza"]
    if k is None:
        res.error = (
            f"el objeto nunca supera {V_DESLIZA_CM_S:.1f} cm/s sostenido: no desliza en la toma "
            f"(rampa hasta {res.theta_max_grados:.1f} grados)"
        )
        _guardar_serie_critica(ruta, s, theta, None, res, graficar)
        return res
    r = _angulo_en(theta, k, paso)
    if r is None:
        res.error = "no hay angulo de rampa medido en el cuadro de arranque"
        _guardar_serie_critica(ruta, s, theta, k, res, graficar)
        return res
    th, sigma = r
    th_u = ufloat(th, sigma)
    mu = umath.tan(th_u)

    res.cuadro_arranque = int(s.frames[k])
    res.t_arranque_s = float(s.frames[k] / FPS)
    res.theta_c_grados = math.degrees(th)
    res.sigma_theta_c_grados = math.degrees(sigma)
    res.mu_e = mu.n
    res.sigma_mu_e = mu.s
    if res.cobertura_objeto < 0.7:
        res.avisos.append(f"objeto detectado en solo {res.cobertura_objeto:.0%} de los cuadros")
    _guardar_serie_critica(ruta, s, theta, k, res, graficar)
    return res


def _guardar_serie_critica(
    ruta: Path, s: SerieCritica, theta, k, res: ResultadoVideo, graficar: bool
) -> None:
    SALIDA_CRITICOS.mkdir(parents=True, exist_ok=True)
    base = SALIDA_CRITICOS / ruta.stem.replace(" ", "_")
    with base.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cuadro", "t_s", "theta_grados", "d_px", "perp_px"])
        for fr, th, d, p in zip(s.frames, theta, s.d_px, s.perp_px):
            w.writerow([int(fr), f"{fr / FPS:.4f}", f"{math.degrees(th):.4f}", f"{d:.2f}", f"{p:.2f}"])
    if not graficar:
        return
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    t = s.frames / FPS
    fig, (a1, a2, a3) = plt.subplots(3, 1, figsize=(9, 8), sharex=True)
    a1.plot(t, np.degrees(theta), ".", ms=2, color="#2563cb")
    a1.set_ylabel("angulo rampa [grados]")
    escala = res.px_por_cm or 1.0
    unidad = "cm" if res.px_por_cm else "px"
    a2.plot(t, s.d_px / escala, ".", ms=2, color="#7b5ea7")
    a2.set_ylabel(f"objeto-papel [{unidad}]")
    v = getattr(s, "v_cm_s", None)
    if v is not None:
        a3.plot(t, v, "-", lw=1, color="#2a9d8f")
        a3.axhline(
            V_DESLIZA_CM_S, color="#d1495b", lw=1, ls=":", label=f"umbral {V_DESLIZA_CM_S} cm/s"
        )
        a3.legend(fontsize=8)
    a3.set_ylabel("v sobre la rampa [cm/s]")
    a3.set_xlabel("t [s]")
    kc = getattr(s, "k_corr", None)
    if kc is not None:
        for a in (a1, a2, a3):
            a.axvline(t[kc], color="#c08a2b", lw=1, ls="--")
    if res.theta_corrimiento_grados is not None:
        a1.axhline(res.theta_corrimiento_grados, color="#c08a2b", lw=0.8, ls="--")
    if res.theta_max_grados is not None:
        a1.axhline(res.theta_max_grados, color="#888888", lw=0.8, ls=":")
    if k is not None and res.theta_c_grados is not None:
        for a in (a1, a2, a3):
            a.axvline(t[k], color="#d1495b", lw=1.2)
        a1.axhline(res.theta_c_grados, color="#d1495b", lw=1, ls="--")
        a1.set_title(
            f"{ruta.stem}:  theta_c = {res.theta_c_grados:.2f} +/- {res.sigma_theta_c_grados:.2f} grados"
            f"  ->  mu_e = {res.mu_e:.3f}",
            fontsize=10,
        )
    else:
        a1.set_title(f"{ruta.stem}: {res.error}", fontsize=10)
    for a in (a1, a2, a3):
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(base.with_suffix(".png"), dpi=110)
    plt.close(fig)


# ------------------------------------------------------- calculo de lotes


def angulo_video_libros(ruta: Path, n_cuadros: int = CUADROS_LIBROS) -> float | None:
    """Angulo aparente del canto de la rampa (grados) en un video con libros."""
    cap = cv2.VideoCapture(str(ruta))
    angs, giro = [], None
    try:
        for _ in range(n_cuadros):
            ok, fr = cap.read()
            if not ok:
                break
            fr = cv2.resize(fr, None, fx=ESCALA, fy=ESCALA, interpolation=cv2.INTER_AREA)
            if giro is None:
                giro = giro_camara(fr)
            r = recta_rampa(cv2.cvtColor(fr, cv2.COLOR_BGR2HSV))
            if r is not None:
                angs.append(r[0])
    finally:
        cap.release()
    if len(angs) < 5:
        return None
    return math.degrees(float(np.median(angs)) - (giro or 0.0))


def calcular_libros(carpeta: Path) -> dict:
    from referencia import cargar as cargar_referencia

    ref = cargar_referencia()
    clave_lab = {"4libros": "angulo_1", "3libros": "angulo_2", "2libros": "angulo_3"}
    salida = {}
    for cond in CONDICIONES:
        por_video = {}
        for ruta in sorted(carpeta.glob("*.mp4")):
            partes = parsear_nombre(ruta)
            if partes is None or partes[1] != cond:
                continue
            a = angulo_video_libros(ruta)
            print(f"  {ruta.name:32s} {'-' if a is None else f'{a:6.2f} grados'}", flush=True)
            if a is not None:
                por_video[ruta.name] = round(a, 4)
        if not por_video:
            print(f"  [!] {cond}: ningun video medido")
            continue
        vals = np.array(list(por_video.values()))
        regla = math.degrees(ref.angulo_rad(clave_lab[cond]).n)
        salida[cond] = {
            "theta_grados": float(vals.mean()),
            "sigma_grados": float(vals.std(ddof=1)) if len(vals) > 1 else 0.5,
            "n": len(vals),
            "regla_grupo3_grados": regla,
            "por_video": por_video,
        }
        print(
            f"  => {cond}: {vals.mean():.2f} +/- {salida[cond]['sigma_grados']:.2f} grados "
            f"({len(vals)} videos)   regla Grupo 3: {regla:.2f}\n",
            flush=True,
        )
    return salida


def calcular_criticos(
    carpeta: Path, paso: int = 2, filtro_objeto: str | None = None, graficar: bool = True
) -> dict:
    from referencia import cargar as cargar_referencia

    ref = cargar_referencia()
    previo = cargar()
    salida = dict(previo.datos.get("criticos", {})) if previo else {}

    for objeto in OBJETOS_CRITICO:
        if filtro_objeto and objeto != filtro_objeto:
            continue
        o = next(x for x in ref.objetos.values() if x.nombre == objeto)
        th_lab = o.angulo_critico(ref.hipotenusa_cm)
        base = {
            "theta_c_grupo3_grados": math.degrees(th_lab.n),
            "sigma_grupo3_grados": math.degrees(th_lab.s),
        }
        if objeto not in OBJETOS_CRITICO:
            salida[objeto] = {
                **base,
                "fuente": "laboratorio",
                "motivo": "excluido del calculo automatico",
            }
            print(f"  {objeto}: se usa el dato del Grupo 3 (excluido del agente)")
            continue

        por_video, criterios, fallas = {}, set(), {}
        for ruta in sorted(carpeta.glob(f"{objeto.capitalize()} Angulo Critico Video*.mp4")):
            m = PATRON_CRITICO.match(ruta.name)
            if not m or m.group("dup"):
                continue
            print(f"  midiendo {ruta.name} ...", flush=True)
            r = medir_video_critico(ruta, objeto, paso, graficar=graficar)
            if r.theta_c_grados is not None:
                por_video[ruta.name] = round(r.theta_c_grados, 4)
                criterios.add("deslizamiento (> 1 cm/s)")
                print(f"     theta_c = {r.theta_c_grados:.2f} grados (deslizamiento)")
            elif r.theta_corrimiento_grados is not None:
                por_video[ruta.name] = round(r.theta_corrimiento_grados, 4)
                criterios.add("corrimiento (> 0.3 cm)")
                print(f"     theta_c = {r.theta_corrimiento_grados:.2f} grados (corrimiento lento)")
            else:
                fallas[ruta.name] = r.error
                print(f"     sin movimiento: {r.error}")
        if not por_video:
            salida[objeto] = {
                **base,
                "fuente": "laboratorio",
                "motivo": "ningun video se movio",
                "fallas": fallas,
            }
            continue
        vals = np.array(list(por_video.values()))
        n = len(vals)
        disp = float(vals.std(ddof=1)) if n > 1 else 0.5
        salida[objeto] = {
            **base,
            "fuente": "agente",
            "criterio": " + ".join(sorted(criterios)),
            "theta_c_grados": float(vals.mean()),
            "sigma_grados": disp / math.sqrt(n),
            "dispersion_grados": disp,
            "n": n,
            "mu_e": math.tan(math.radians(vals.mean())),
            "por_video": por_video,
            "fallas": fallas,
        }
        print(
            f"  => {objeto}: theta_c = {vals.mean():.2f} +/- {disp / math.sqrt(n):.2f} grados "
            f"({n} videos, dispersion {disp:.2f})   Grupo 3: {math.degrees(th_lab.n):.2f}\n",
            flush=True,
        )
    return salida


def validar(carpeta: Path) -> None:
    """Angulo aparente del canto de madera vs asin(h/42) en los videos con libros."""
    from referencia import cargar as cargar_referencia

    ref = cargar_referencia()
    claves = {"4Libros": "angulo_1", "3Libros": "angulo_2", "2Libros": "angulo_3"}
    print(f"\n{'=' * 78}\nVALIDACION: angulo en imagen vs angulo de la regla (rampa fija)\n{'=' * 78}")
    filas = []
    for cond, clave in claves.items():
        real = math.degrees(ref.angulo_rad(clave).n)
        medidos = []
        for ruta in sorted(carpeta.glob(f"* {cond} Video*.mp4")):
            a = angulo_video_libros(ruta, n_cuadros=15)
            if a is not None:
                medidos.append(a)
        if not medidos:
            print(f"  {cond}: no se pudo medir")
            continue
        m = np.array(medidos)
        filas.append((real, m.mean()))
        print(
            f"  {cond}: regla {real:6.2f}   imagen {m.mean():6.2f} +/- {m.std(ddof=1) if len(m) > 1 else 0:.2f} "
            f"grados ({len(m)} videos)   diferencia {m.mean() - real:+.2f}"
        )
    if len(filas) >= 2:
        r, im = np.array(filas).T
        pend, ord0 = np.polyfit(r, im, 1)
        print(f"\n  Recta imagen = {pend:.3f} * regla {ord0:+.2f} grados")
        print(
            "  Si la pendiente es ~1 y la ordenada ~0, el angulo aparente es confiable.\n"
            "  Si no, hay perspectiva (o la altura de algun angulo esta mal anotada)."
        )


def guardar(libros: dict | None, criticos: dict | None, archivo: Path = ARCHIVO) -> None:
    """Escribe el archivo. Si solo se recalculo una parte, conserva la otra."""
    previo = {}
    if archivo.is_file():
        try:
            previo = json.loads(archivo.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previo = {}
    datos = {
        "_version": VERSION,
        "_generado": datetime.now().isoformat(timespec="seconds"),
        "_nota": (
            "Generado por src/agente/angulos_agente.py. NO editar a mano: volver a "
            "correr el script. Angulos aparentes en la imagen, en grados."
        ),
        "condiciones": libros if libros is not None else previo.get("condiciones", {}),
        "criticos": criticos if criticos is not None else previo.get("criticos", {}),
    }
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")


def mostrar(a: AngulosAgente | None) -> None:
    if a is None:
        print(f"No hay angulos guardados en {ARCHIVO}. Correr este script.")
        return
    print(f"Angulos del agente (generado {a.generado})\n")
    print(f"{'condicion':10s} {'agente':>16s} {'regla G3':>9s} {'dif':>7s}")
    for cond, c in a.datos.get("condiciones", {}).items():
        dif = c["theta_grados"] - c["regla_grupo3_grados"]
        print(
            f"{cond:10s} {c['theta_grados']:7.2f} +/- {c['sigma_grados']:.2f} "
            f"{c['regla_grupo3_grados']:9.2f} {dif:+7.2f}   ({c['n']} videos)"
        )
    print(f"\n{'objeto':10s} {'theta_c agente':>18s} {'mu_e':>7s} {'theta_c G3':>11s}  fuente")
    for obj, c in a.datos.get("criticos", {}).items():
        if c.get("fuente") == "agente":
            print(
                f"{obj:10s} {c['theta_c_grados']:9.2f} +/- {c['sigma_grados']:.2f} "
                f"{c['mu_e']:7.4f} {c['theta_c_grupo3_grados']:11.2f}  agente ({c['n']} videos)"
            )
        else:
            print(
                f"{obj:10s} {'-':>18s} {'-':>7s} {c['theta_c_grupo3_grados']:11.2f}  "
                f"laboratorio ({c.get('motivo', '')})"
            )


def _medir_un_video(ruta: Path, paso: int, graficar: bool) -> None:
    m = PATRON_CRITICO.match(ruta.name)
    if m:
        objeto = m.group("objeto").lower()
        print(f"midiendo {ruta.name} (angulo critico) ...", flush=True)
        r = medir_video_critico(ruta, objeto, paso, graficar=graficar)
        if r.theta_c_grados is not None:
            print(
                f"  theta_c = {r.theta_c_grados:.2f} +/- {r.sigma_theta_c_grados:.2f} grados  "
                f"mu_e = {r.mu_e:.4f}  (t = {r.t_arranque_s:.2f} s)"
            )
        else:
            print(f"  sin deslizamiento: {r.error}")
        if r.theta_corrimiento_grados is not None:
            print(
                f"  empieza a correrse a {r.theta_corrimiento_grados:.2f} grados "
                f"(t = {r.t_corrimiento_s:.2f} s)"
            )
        if r.theta_max_grados is not None:
            print(f"  rampa maxima: {r.theta_max_grados:.2f} grados")
        for a in r.avisos:
            print(f"  [!] {a}")
        return

    a = angulo_video_libros(ruta)
    if a is None:
        raise SystemExit(f"No se pudo medir el angulo en {ruta.name}")
    print(f"{ruta.name}: {a:.2f} grados")


def main() -> None:
    p = argparse.ArgumentParser(description="Calcula, valida y guarda los angulos del agente")
    p.add_argument("--carpeta", type=Path, default=CARPETA_VIDEOS)
    p.add_argument("--ver", action="store_true", help="solo mostrar lo guardado en angulos.json")
    p.add_argument("--validar", action="store_true", help="control imagen vs regla en 2/3/4 libros")
    p.add_argument("--solo-libros", action="store_true")
    p.add_argument("--solo-criticos", action="store_true")
    p.add_argument("--objeto", choices=list(OBJETOS_CRITICO), help="filtrar objeto en criticos")
    p.add_argument("--video", help="medir un solo archivo dentro de la carpeta (sin pisar angulos.json)")
    p.add_argument("--paso", type=int, default=2, help="angulo critico: 1 de cada N cuadros")
    p.add_argument("--sin-graficos", action="store_true")
    args = p.parse_args()

    if args.ver:
        mostrar(cargar())
        return
    if args.validar:
        validar(args.carpeta)
        return
    if args.video:
        ruta = args.carpeta / args.video
        if not ruta.is_file():
            raise SystemExit(f"No existe: {ruta}")
        _medir_un_video(ruta, args.paso, not args.sin_graficos)
        return

    libros = criticos = None
    if not args.solo_criticos and not args.objeto:
        print("ANGULO DEL PLANO EN LAS CORRIDAS CON LIBROS")
        libros = calcular_libros(args.carpeta)
    if not args.solo_libros:
        print("ANGULO CRITICO")
        criticos = calcular_criticos(args.carpeta, args.paso, args.objeto, not args.sin_graficos)
    guardar(libros, criticos)
    print(f"\n-> {ARCHIVO}\n")
    mostrar(cargar())


if __name__ == "__main__":
    main()
