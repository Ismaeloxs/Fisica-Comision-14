"""Mide una corrida de punta a punta: video -> aceleracion -> diagnostico.

    python src/agente/medir.py "Tapa 4Libros Video1.mp4"

El calculo esta en analizar_corrida(), que no imprime nada y devuelve TODO lo
que produjo (series incluidas). medir() le pone el resumen de texto encima y
el visor grafica lo mismo. Asi la ventana y la linea de comandos recorren
exactamente el mismo camino, en vez de tener dos orquestaciones que se van
separando con el tiempo.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from uncertainties import ufloat

from calibracion import calibrar, verificar_escala
from cinematica import analizar
from referencia import cargar as cargar_referencia
from tracking import (
    deriva_centro_de_masa,
    fin_de_ventana,
    perfil as perfil_color,
    proyectar,
    seguir,
    sigma_posicion,
    ventana_deslizamiento,
    verificar_perfiles,
)
import angulos_agente
import calidad
import fisica
from inventario import (
    CARPETA_VIDEOS,
    CONDICION_A_ANGULO,
    OBJETO_A_CLAVE,
    parsear_nombre,
)
from rutas import SERIES

# El framerate es un dato del laboratorio (esta en laboratorio.json y el
# inventario lo verifica video por video), no una constante del codigo. La
# aceleracion sale de un ajuste contra t = cuadro / fps, asi que entra al
# CUADRADO: un error del 1% en el fps se convierte en un 2% en la aceleracion,
# del mismo orden que las incertezas que reportamos. Por eso el numero vive en
# un solo lugar.
FPS = float(cargar_referencia().fps_declarado)

# De donde salen el angulo del plano y el mu estatico para la fisica:
#   "agente":      medidos en los videos (datos/agente/angulos.json, generado
#                  por angulos_agente.py). Lo que falte cae a laboratorio.
#   "laboratorio": los del Grupo 3 (datos/referencia/laboratorio.json).
FUENTE_ANGULOS_DEFAULT = "agente"


class ErrorMedicion(RuntimeError):
    """La corrida no se puede medir. Lleva un mensaje para mostrarle al usuario."""


@dataclass
class Corrida:
    """Todo lo que produjo una medicion, ya calculado.

    Existe para que nadie tenga que volver a abrir el video: el resumen de
    texto, los graficos y el overlay de la trayectoria salen todos de aca.
    """

    ruta: Path
    objeto: str
    condicion: str
    repeticion: int
    # calibracion
    cal: Any
    chequeo_escala: dict
    # seguimiento
    tray: Any
    frames: np.ndarray
    s_px: np.ndarray
    n_px: np.ndarray
    i0: int
    i1: int
    sigma_px: float
    sigma_s_m: float
    motivo_fin: str
    deriva_cm: dict
    chequeo_angulo: dict
    avisos_perfil: list[str]
    # cinematica
    t: np.ndarray
    s_m: np.ndarray
    cin: Any
    aceleracion: Any
    # fisica
    masa_kg: Any
    theta: Any | None
    mu_estatico: Any | None
    diagnostico: Any | None
    fuente_theta: str = ""
    fuente_mu_e: str = ""

    @property
    def recorrido_cm(self) -> float:
        return 100.0 * (self.s_m[-1] - self.s_m[0])

    @property
    def duracion_s(self) -> float:
        return float(self.t[-1] - self.t[0])

    @property
    def es_angulo_critico(self) -> bool:
        return self.condicion not in CONDICION_A_ANGULO


def angulos_para(
    ref,
    archivo: str | None,
    objeto: str,
    condicion: str,
    fuente: str = FUENTE_ANGULOS_DEFAULT,
) -> tuple[Any, str, Any, str]:
    """(theta, de donde salio, mu_e, de donde salio).

    Con fuente="agente" usa lo guardado por angulos_agente.py; lo que no este
    (archivo sin generar, angulo critico) cae a laboratorio.json y la
    descripcion lo dice.

    archivo = None pide el angulo PROMEDIO de la condicion en vez del de un
    video. Es lo que corresponde al agregar sobre repeticiones: con la fuente
    "agente" el theta se mide por video y los de un mismo grupo difieren de
    verdad (en tapa 4libros van de 31,70 a 33,28 grados), asi que tomar el de
    una corrida cualquiera como angulo del grupo corre su mu hasta 0,035, del
    orden de su propia barra de error.
    """
    lab_theta = (
        ref.angulo_rad(CONDICION_A_ANGULO[condicion]) if condicion in CONDICION_A_ANGULO else None
    )
    lab_mu = ref.mu_estatico(OBJETO_A_CLAVE[objeto])
    desc_lab_theta = "laboratorio: asin(h / 42 cm) con la altura anotada por el Grupo 3"
    desc_lab_mu = "laboratorio: tan(asin(h_c / 42 cm)) con la altura anotada por el Grupo 3"

    if fuente != "agente":
        return lab_theta, desc_lab_theta, lab_mu, desc_lab_mu

    ag = angulos_agente.cargar()
    if ag is None:
        aviso = " [no hay datos/agente/angulos.json: correr angulos_agente.py]"
        return lab_theta, desc_lab_theta + aviso, lab_mu, desc_lab_mu + aviso

    theta, desc_theta = lab_theta, desc_lab_theta
    if lab_theta is not None:
        if archivo is None:
            t_ag = ag.angulo_condicion_rad(condicion)
            d_ag = ag.descripcion_angulo_condicion
        else:
            t_ag = ag.angulo_rad(archivo, condicion)
            d_ag = None
        if t_ag is not None:
            theta = t_ag
            desc_theta = (
                d_ag(condicion) if d_ag else ag.descripcion_angulo(archivo, condicion)
            )
        else:
            desc_theta += " [el agente no tiene esta condicion]"

    mu, desc_mu = lab_mu, desc_lab_mu
    m_ag = ag.mu_estatico(objeto)
    if m_ag is not None:
        mu, desc_mu = m_ag, ag.descripcion_mu_e(objeto)
    else:
        motivo = ag.datos.get("criticos", {}).get(objeto, {}).get("motivo", "no medido")
        desc_mu += f" [el agente no lo mide: {motivo}]"
    return theta, desc_theta, mu, desc_mu


# Tolerancia del control de angulo. Es generosa a proposito: el angulo que se
# mide en la imagen solo coincide con la inclinacion real si la camara estaba
# derecha y mirando de costado. Una camara ladeada unos grados ya separa los
# dos numeros sin que haya ningun error en los datos. Mas de esto es otra cosa.
TOLERANCIA_ANGULO_GRADOS = 6.0

# Recorrido minimo del objeto seguido EN TODO EL VIDEO: la deteccion de que el
# tracker se engancho al fondo. Vive en calidad.py junto con los demas umbrales,
# que explica por que es una pregunta distinta de la de los filtros de calidad.
MIN_RECORRIDO_TOTAL_CM = calidad.MIN_RECORRIDO_TOTAL_CM


def _chequear_angulo(cal: Any, theta: Any | None) -> dict:
    """Contrasta el eje del papel rosa en la imagen contra el theta de la fisica.

    El eje de proyeccion sale por PCA del papel rosa (calibracion.detectar_eje_rampa),
    mientras que el theta que entra en las ecuaciones de Newton sale de la
    fuente elegida (`agente`: canto de madera corregido por giro de camara;
    `laboratorio`: asin(h/42 cm) del Grupo 3). Con `laboratorio` controla la
    imagen contra la regla; con `agente` controla la consistencia interna entre
    dos rasgos independientes del mismo cuadro (el papel y el canto de madera).
    Una diferencia > 6 grados avisa que la camara estaba muy ladeada o que el
    archivo esta mal etiquetado.
    """
    if theta is None:
        return {"disponible": False, "motivo": "corrida de angulo critico: no hay theta fijo"}
    imagen = abs(math.degrees(cal.angulo_rampa_rad))
    referencia = math.degrees(theta.n)
    diferencia = imagen - referencia
    return {
        "disponible": True,
        "angulo_imagen_grados": imagen,
        "angulo_referencia_grados": referencia,
        "diferencia_grados": diferencia,
        "coincide": abs(diferencia) <= TOLERANCIA_ANGULO_GRADOS,
        "nota": (
            "Contrasta el eje del papel rosa (proyeccion 2D) contra el theta "
            "usado para la fisica como control grueso de consistencia."
        ),
    }


@dataclass(frozen=True)
class Opciones:
    """Las perillas de analizar_corrida(), en un objeto en vez de en la firma.

    Existe por una razon de mantenimiento concreta: dos ramas del proyecto le
    agregaron un parametro a esta funcion a la vez (una `objeto_forzado`, la
    otra `fuente_angulos`) y el merge choco justo en la linea de la firma, en
    los cuatro lugares que la llaman. Con las perillas adentro de un dataclass,
    agregar una no toca la firma ni a quien ya llamaba a la funcion.

    fuente_angulos: de donde salen theta y mu_e (ver FUENTE_ANGULOS_DEFAULT).
    objeto_forzado: cambia el perfil de color, dejando el resto igual. El objeto
        normalmente sale del nombre del archivo; forzarlo sirve para contrastar
        un perfil contra un video que no le corresponde y comprobar que el
        pipeline lo rechaza en vez de devolver un numero.
    """

    fuente_angulos: str = FUENTE_ANGULOS_DEFAULT
    objeto_forzado: str | None = None


def analizar_corrida(
    ruta: Path,
    opciones: Opciones | None = None,
    *,
    fuente_angulos: str | None = None,
    objeto_forzado: str | None = None,
) -> Corrida:
    """Video -> aceleracion y diagnostico. No imprime: devuelve todo.

    Las perillas van en `opciones` (ver Opciones). Se aceptan tambien como
    argumentos por nombre para no romper a quien ya llamaba asi.
    """
    if opciones is None:
        opciones = Opciones()
    if fuente_angulos is not None or objeto_forzado is not None:
        opciones = replace(
            opciones,
            **{
                k: v
                for k, v in (
                    ("fuente_angulos", fuente_angulos),
                    ("objeto_forzado", objeto_forzado),
                )
                if v is not None
            },
        )

    partes = parsear_nombre(ruta)
    if partes is None:
        raise ErrorMedicion(f"Nombre no interpretable: {ruta.name}")
    objeto, condicion, repeticion = partes
    if opciones.objeto_forzado is not None:
        objeto = opciones.objeto_forzado

    ref = cargar_referencia()

    cap = cv2.VideoCapture(str(ruta))
    ok, frame0 = cap.read()
    cap.release()
    if not ok:
        raise ErrorMedicion(f"No se pudo leer el primer cuadro de {ruta.name}")

    # --- 1. calibracion ---
    try:
        cal = calibrar(frame0)
    except ValueError as e:
        raise ErrorMedicion(str(e)) from e
    chequeo = verificar_escala(frame0, cal)

    # --- 2. seguimiento ---
    perfil = perfil_color(objeto)
    tray = seguir(ruta, perfil)
    if tray.cobertura < 0.5:
        raise ErrorMedicion(
            f"Cobertura del tracker demasiado baja ({tray.cobertura:.0%}): "
            f"el perfil de color de '{objeto}' no sirve para este video"
        )

    frames, s_px, n_px = proyectar(tray, cal.versor_rampa)

    # Guarda contra el peor error de esta etapa: el tracker se engancha a un
    # objeto QUIETO del fondo y reporta 100% de cobertura. Pasa de verdad --
    # el rango HSV del jabon tambien matchea la regla de madera, y corrido
    # sobre un video de la tapa da cobertura perfecta sobre el fondo. La
    # cobertura no lo detecta; el recorrido si, porque un objeto del fondo no
    # se mueve. Sin esto el error que veia el usuario era "No se detecto el
    # arranque del deslizamiento", que no dice donde esta el problema.
    recorrido_total_cm = float(s_px.max() - s_px.min()) / cal.px_por_cm.n
    if recorrido_total_cm < MIN_RECORRIDO_TOTAL_CM:
        raise ErrorMedicion(
            f"El objeto seguido se movio {recorrido_total_cm:.1f} cm en todo el "
            f"video (minimo {MIN_RECORRIDO_TOTAL_CM}): el perfil de color de "
            f"'{objeto}' se engancho a algo quieto del fondo, no al cuerpo. "
            f"Cobertura {tray.cobertura:.0%}, que por si sola no lo delata."
        )

    sigma_px = sigma_posicion(tray, cal.versor_rampa)

    # --- 3. ventana util ---
    try:
        i0, i1 = ventana_deslizamiento(frames, s_px, FPS)
    except ValueError as e:
        raise ErrorMedicion(str(e)) from e
    areas = np.array([d.area_px for d in tray.detecciones], dtype=float)
    i1, motivo_fin = fin_de_ventana(n_px, areas, i0, i1, s=s_px)

    deriva = deriva_centro_de_masa(tray, cal.versor_rampa, i0, i1, FPS)

    t = frames[i0:i1] / FPS
    # La escala px/cm es un factor multiplicativo global, no un ruido punto a
    # punto: se ajusta con el valor central y su error relativo se suma al de
    # la aceleracion al final.
    s_central = (s_px[i0:i1] - s_px[i0]) / cal.px_por_cm.n / 100.0
    sigma_s_m = sigma_px / cal.px_por_cm.n / 100.0

    # --- 4. cinematica ---
    cin = analizar(t, s_central, sigma_s_m)

    rel_escala = cal.px_por_cm.s / cal.px_por_cm.n
    a = cin.aceleracion
    a_final = ufloat(a.n, math.hypot(a.s, abs(a.n) * rel_escala))

    # --- 5. fisica ---
    theta, fuente_theta, mu_e, fuente_mu_e = angulos_para(
        ref, ruta.name, objeto, condicion, opciones.fuente_angulos
    )
    masa = ref.objetos[OBJETO_A_CLAVE[objeto]].masa_kg
    diag = (
        fisica.diagnosticar(a_final, theta, mu_e, masa) if theta is not None else None
    )

    return Corrida(
        ruta=ruta,
        objeto=objeto,
        condicion=condicion,
        repeticion=repeticion,
        cal=cal,
        chequeo_escala=chequeo,
        tray=tray,
        frames=frames,
        s_px=s_px,
        n_px=n_px,
        i0=i0,
        i1=i1,
        sigma_px=sigma_px,
        sigma_s_m=sigma_s_m,
        motivo_fin=motivo_fin,
        deriva_cm=deriva,
        chequeo_angulo=_chequear_angulo(cal, theta),
        avisos_perfil=verificar_perfiles(),
        t=t,
        s_m=s_central,
        cin=cin,
        aceleracion=a_final,
        masa_kg=masa,
        theta=theta,
        mu_estatico=mu_e,
        diagnostico=diag,
        fuente_theta=fuente_theta,
        fuente_mu_e=fuente_mu_e,
    )


def _fmt(x: float | None) -> str:
    """Una correlacion que puede no existir (serie constante)."""
    return "n/d" if x is None else f"{x:+.2f}"


def _seccion_calibracion(c: Corrida) -> list[str]:
    cal = c.cal
    # El largo del papel NO se escribe como literal: es la medicion del
    # laboratorio (laboratorio.json). Antes decia "7.5 cm" fijo en pantalla
    # aunque el numero con el que se dividia viniera del JSON, asi que si
    # alguien recalibraba el patron la pantalla seguia informando el viejo.
    patron = cargar_referencia().patron_cm
    lineas = [
        "",
        "CALIBRACION",
        f"  eje de la rampa   = {math.degrees(cal.angulo_rampa_rad):.2f} grados",
        f"  papel rosa        = {cal.largo_papel_px:.1f} px para {patron.n:g} cm",
        f"  escala            = {cal.px_por_cm:.2f} px/cm",
    ]
    if c.chequeo_escala.get("disponible"):
        lineas.append(
            f"  control con rampa = {c.chequeo_escala['px_por_cm_rampa']:.2f} px/cm "
            f"(discrepancia {c.chequeo_escala['discrepancia_relativa']:+.1%}, cota inferior)"
        )
    if c.chequeo_angulo.get("disponible"):
        q = c.chequeo_angulo
        marca = "" if q["coincide"] else "  [!] REVISAR"
        lineas.append(
            f"  angulo en imagen  = {q['angulo_imagen_grados']:.2f} grados vs "
            f"{q['angulo_referencia_grados']:.2f} de referencia "
            f"({q['diferencia_grados']:+.2f}){marca}"
        )
    return lineas


def _seccion_seguimiento(c: Corrida) -> list[str]:
    tray = c.tray
    lineas = [
        "",
        "SEGUIMIENTO (centro de masa de la silueta)",
        f"  cobertura         = {tray.cobertura:.0%} ({len(tray.detecciones)}/{tray.n_frames})",
        f"  sigma de posicion = {c.sigma_px:.2f} px = {1000 * c.sigma_s_m:.2f} mm "
        f"(medido con el cuerpo quieto)",
        f"  ventana util      = cuadros {int(c.frames[c.i0])}-{int(c.frames[c.i1 - 1])} "
        f"({len(c.t)} puntos, {c.duracion_s:.2f} s)",
        f"  fin de la ventana = {c.motivo_fin}",
        f"  recorrido         = {c.recorrido_cm:.1f} cm",
    ]
    if calidad.ventana_corta(len(c.t), c.recorrido_cm):
        lineas.append(
            f"  [!] ventana corta: menos de {calidad.MIN_PUNTOS_HOLGADO} puntos o de "
            f"{calidad.MIN_RECORRIDO_HOLGADO_CM:g} cm. El numero sale, pero con "
            f"poco brazo temporal la incerteza del ajuste crece rapido."
        )
    if c.deriva_cm.get("disponible"):
        d = c.deriva_cm
        lineas += [
            f"  area de silueta   = {d['area_silueta_mediana_px']:.0f} px "
            f"(umbral crudo {d['area_umbral_mediana_px']:.0f} px)",
            f"  corr. area-vel.   = silueta {_fmt(d['correlacion_area_silueta_velocidad'])} "
            f"| umbral {_fmt(d['correlacion_area_umbral_velocidad'])}",
            f"  sesgo del umbral  = {d['offset_medio_px']:+.2f} px medio, "
            f"rango {d['offset_rango_px']:.2f} px, "
            f"corr. con v {_fmt(d['correlacion_offset_velocidad'])}",
        ]
    for aviso in c.avisos_perfil:
        if f"'{c.objeto}'" in aviso or "'post_it_rosa'" in aviso:
            lineas.append(f"  [!] perfil HSV: {aviso}")
    return lineas


def _seccion_cinematica(c: Corrida) -> list[str]:
    cin = c.cin
    rel_escala = c.cal.px_por_cm.s / c.cal.px_por_cm.n
    return [
        "",
        "CINEMATICA",
        f"  a (ajuste)        = {c.aceleracion:.3f} m/s^2",
        f"     del ajuste {cin.aceleracion.s:.3f} + de la escala "
        f"{abs(cin.aceleracion.n) * rel_escala:.3f}",
        f"  v inicial         = {cin.v_inicial:.3f} m/s",
        f"  residuo RMS       = {1000 * cin.residuo_rms:.2f} mm   "
        f"max {1000 * cin.residuo_max:.2f} mm",
        f"  chi2 reducido     = {cin.chi2_reducido:.2f}",
        f"  a por diferencias = {np.median(cin.a_filtrada):.3f} m/s^2 (mediana, filtrada)",
    ]


def _seccion_fisica(c: Corrida) -> list[str]:
    if c.diagnostico is None:
        return []
    return [
        "",
        "FISICA",
        f"  angulo del plano de: {c.fuente_theta}",
        f"  mu estatico de:      {c.fuente_mu_e}",
        fisica.informe(c.diagnostico),
    ]


# El informe se arma como una LISTA de secciones, no como un unico bloque de
# texto de cien lineas. Agregar un control nuevo es agregar una funcion y un
# renglon a esta lista, no insertar lineas en medio de lo que ya hay: dos
# personas pueden sumar secciones distintas sin pisarse.
SECCIONES = (
    _seccion_calibracion,
    _seccion_seguimiento,
    _seccion_cinematica,
    _seccion_fisica,
)


def informe_texto(c: Corrida) -> str:
    """El resumen que imprime la linea de comandos, como string."""
    lineas = [
        "",
        "=" * 68,
        c.ruta.name,
        "=" * 68,
        f"objeto={c.objeto}  condicion={c.condicion}  repeticion={c.repeticion}",
    ]
    for seccion in SECCIONES:
        lineas += seccion(c)
    return "\n".join(lineas)


def resumen_dict(c: Corrida) -> dict:
    """Los numeros de la corrida, serializables a JSON."""
    diag = c.diagnostico
    return {
        "archivo": c.ruta.name,
        "objeto": c.objeto,
        "condicion": c.condicion,
        "repeticion": c.repeticion,
        "px_por_cm": [c.cal.px_por_cm.n, c.cal.px_por_cm.s],
        "cobertura": c.tray.cobertura,
        "sigma_posicion_px": c.sigma_px,
        "n_puntos": len(c.t),
        "recorrido_cm": c.recorrido_cm,
        "aceleracion": [c.aceleracion.n, c.aceleracion.s],
        "residuo_rms_mm": 1000 * c.cin.residuo_rms,
        "chi2_reducido": c.cin.chi2_reducido,
        "theta_grados": [math.degrees(c.theta.n), math.degrees(c.theta.s)] if c.theta is not None else None,
        "fuente_theta": c.fuente_theta,
        "mu_estatico": [c.mu_estatico.n, c.mu_estatico.s] if c.mu_estatico is not None else None,
        "fuente_mu_estatico": c.fuente_mu_e,
        "mu_d_si_desliza": [diag.mu_d_si_desliza.n, diag.mu_d_si_desliza.s] if diag else None,
        "masa_kg": [c.masa_kg.n, c.masa_kg.s],
        "fuerzas_N": (
            {
                "peso": [diag.fuerzas.peso.n, diag.fuerzas.peso.s],
                "normal": [diag.fuerzas.normal.n, diag.fuerzas.normal.s],
                "paralela": [diag.fuerzas.paralela.n, diag.fuerzas.paralela.s],
                "rozamiento": [diag.fuerzas.rozamiento.n, diag.fuerzas.rozamiento.s],
            }
            if diag and diag.fuerzas
            else None
        ),
        "veredicto": diag.veredicto if diag else None,
        "advertencias": diag.advertencias if diag else [],
        # Control del punto seguido: el centro de masa de la silueta contra el
        # centroide crudo del umbral, que es lo que se usaba antes.
        "centro_de_masa": c.deriva_cm,
        "chequeo_angulo": c.chequeo_angulo,
        "avisos_perfil_color": c.avisos_perfil,
    }


SALIDA_SERIES = SERIES


def guardar_csv(c: Corrida, destino: Path | None = None) -> Path:
    """Guarda la serie temporal de la ventana util (Paso 4 y 5 de la consigna).

    Incluye (t, x, y, sigma_x, sigma_y) en pixeles y en metros, mas la
    posicion sobre la rampa s(t) y sus derivadas v(t) y a(t), crudas y
    filtradas.
    """
    if destino is None:
        SALIDA_SERIES.mkdir(parents=True, exist_ok=True)
        destino = SALIDA_SERIES / f"{c.ruta.stem.replace(' ', '_')}.csv"
    else:
        destino.parent.mkdir(parents=True, exist_ok=True)

    dets = c.tray.detecciones[c.i0 : c.i1]
    escala_m = c.cal.px_por_cm.n * 100.0
    x0, y0 = dets[0].x_px, dets[0].y_px

    with destino.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "frame",
                "t_s",
                "x_px",
                "y_px",
                "sigma_x_px",
                "sigma_y_px",
                "x_m",
                "y_m",
                "sigma_x_m",
                "sigma_y_m",
                "s_m",
                "sigma_s_m",
                "s_filtrada_m",
                "v_cruda_m_s",
                "v_filtrada_m_s",
                "a_cruda_m_s2",
                "a_filtrada_m_s2",
            ]
        )
        for k, d in enumerate(dets):
            xm = (d.x_px - x0) / escala_m
            ym = (d.y_px - y0) / escala_m
            w.writerow(
                [
                    d.frame,
                    f"{c.t[k]:.6f}",
                    f"{d.x_px:.2f}",
                    f"{d.y_px:.2f}",
                    f"{c.sigma_px:.3f}",
                    f"{c.sigma_px:.3f}",
                    f"{xm:.6f}",
                    f"{ym:.6f}",
                    f"{c.sigma_s_m:.6f}",
                    f"{c.sigma_s_m:.6f}",
                    f"{c.s_m[k]:.6f}",
                    f"{c.sigma_s_m:.6f}",
                    f"{c.cin.s_filtrada[k]:.6f}",
                    f"{c.cin.v_cruda[k]:.6f}",
                    f"{c.cin.v_filtrada[k]:.6f}",
                    f"{c.cin.a_cruda[k]:.6f}",
                    f"{c.cin.a_filtrada[k]:.6f}",
                ]
            )
    return destino


def medir(
    ruta: Path,
    verbose: bool = True,
    ruta_csv: Path | None = None,
    fuente_angulos: str = FUENTE_ANGULOS_DEFAULT,
) -> dict:
    corrida = analizar_corrida(ruta, Opciones(fuente_angulos=fuente_angulos))
    archivo_csv = guardar_csv(corrida, ruta_csv)
    if verbose:
        print(informe_texto(corrida))
        print(f"\n-> CSV serie temporal: {archivo_csv}")
    res = resumen_dict(corrida)
    res["archivo_csv"] = str(archivo_csv)
    return res


def main() -> None:
    p = argparse.ArgumentParser(description="Mide una corrida")
    p.add_argument("video", help="nombre del archivo dentro de la carpeta de videos")
    p.add_argument("--carpeta", type=Path, default=CARPETA_VIDEOS)
    p.add_argument("--json", type=Path, help="guardar el resultado en este archivo")
    p.add_argument(
        "--csv",
        type=Path,
        help="ruta donde guardar el CSV con la serie temporal (por defecto resultados/series/<video>.csv)",
    )
    p.add_argument(
        "--angulos",
        choices=["agente", "laboratorio"],
        default=FUENTE_ANGULOS_DEFAULT,
        help="de donde sacar el angulo del plano y el mu estatico (default: agente)",
    )
    args = p.parse_args()

    ruta = args.carpeta / args.video
    if not ruta.is_file():
        raise SystemExit(f"No existe: {ruta}")

    try:
        resultado = medir(ruta, ruta_csv=args.csv, fuente_angulos=args.angulos)
    except ErrorMedicion as e:
        raise SystemExit(str(e)) from e

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(resultado, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"-> JSON resumen:       {args.json}")


if __name__ == "__main__":
    main()
