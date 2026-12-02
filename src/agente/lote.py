"""Mide todas las corridas una vez y deja los resultados en disco.

    python src/agente/lote.py

Existe por dos razones:

  - El chat no puede medir videos en vivo: cada corrida tarda unos segundos y
    una pregunta puede tocar las 61. Con el cache, responder es leer un JSON.
  - La dispersion entre repeticiones, que es la incerteza honesta del
    experimento, solo se puede calcular mirando todas las repeticiones juntas.

Salidas:
  resultados/corridas.json  una entrada por video medido (o por el que fallo)
  resultados/global.json    agregado por objeto y condicion
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any

from uncertainties import ufloat

import calidad
import angulos_agente
import fisica
from inventario import CARPETA_VIDEOS, CONDICION_A_ANGULO, parsear_nombre
from medir import FUENTE_ANGULOS_DEFAULT, analizar_corrida, angulos_para, resumen_dict
from referencia import cargar as cargar_referencia
from rutas import RESULTADOS

SALIDA = RESULTADOS


def medir_todo(carpeta: Path, fuente_angulos: str = FUENTE_ANGULOS_DEFAULT) -> list[dict]:
    archivos = sorted(carpeta.glob("*.mp4"))
    filas: list[dict] = []
    for i, ruta in enumerate(archivos, 1):
        if parsear_nombre(ruta) is None:
            continue
        print(f"  [{i:>2}/{len(archivos)}] {ruta.name}", flush=True)
        try:
            fila = resumen_dict(analizar_corrida(ruta, fuente_angulos=fuente_angulos))
            fila["error"] = None
        except Exception as e:  # noqa: BLE001 - queremos registrar cualquier falla
            objeto, condicion, repeticion = parsear_nombre(ruta)
            fila = {
                "archivo": ruta.name,
                "objeto": objeto,
                "condicion": condicion,
                "repeticion": repeticion,
                "error": f"{type(e).__name__}: {e}",
                "n_puntos": 0,
                "recorrido_cm": 0.0,
                "cobertura": 0.0,
                "aceleracion": [0.0, 0.0],
            }
        ok, motivo = calidad.descartar(fila)
        fila["confiable"] = ok
        fila["motivo_descarte"] = motivo or None
        fila["ventana_corta"] = calidad.ventana_corta(
            fila["n_puntos"], fila["recorrido_cm"]
        )
        filas.append(fila)
    return filas


def agregar(
    filas: list[dict], fuente_angulos: str = FUENTE_ANGULOS_DEFAULT
) -> dict[str, Any]:
    """Agrupa por objeto y condicion y calcula la dispersion entre repeticiones.

    fuente_angulos tiene que ser la MISMA con la que se midieron las filas. Si
    no, el agregado contradice a sus propias filas: cada fila trae el theta con
    el que se calculo su mu, y si aca se usara otro, global.json reportaria un
    mu que no se deriva de los datos que tiene al lado.
    """
    ref = cargar_referencia()
    grupos: dict[tuple[str, str], list[dict]] = {}
    for f in filas:
        grupos.setdefault((f["objeto"], f["condicion"]), []).append(f)

    condiciones = []
    for (objeto, condicion), fs in sorted(grupos.items()):
        buenas = [f for f in fs if f["confiable"]]
        entrada: dict[str, Any] = {
            "objeto": objeto,
            "condicion": condicion,
            "n_videos": len(fs),
            "n_confiables": len(buenas),
            "archivos_descartados": [
                {"archivo": f["archivo"], "motivo": f["motivo_descarte"]}
                for f in fs
                if not f["confiable"]
            ],
        }

        # El angulo critico no se mide por aceleracion: en esos videos se
        # inclina el plano hasta que el cuerpo apenas arranca, asi que no hay
        # tramo de movimiento uniformemente acelerado para ajustar. El mu
        # estatico sale de la altura de inicio que midio el Grupo 3, no del
        # seguimiento. Marcarlo como "sin datos confiables" seria reportar una
        # falla que no existe.
        if condicion == "angulo critico":
            entrada["aceleracion_media"] = None
            entrada["no_aplica"] = (
                "El angulo critico no se analiza por aceleracion en medir.py: la rampa "
                "se levanta a mano hasta que el cuerpo apenas arranca y no hay tramo "
                "uniformemente acelerado para ajustar. El mu estatico y theta_c de cada "
                "objeto estan en global.json['objetos'] (medidos en video por "
                "angulos_agente.py si fuente_angulos='agente', o derivados de la altura "
                "del Grupo 3 si fuente_angulos='laboratorio')."
            )
            entrada["archivos_descartados"] = []
            condiciones.append(entrada)
            continue

        if len(buenas) >= 2:
            acs = [f["aceleracion"][0] for f in buenas]
            media = statistics.mean(acs)
            desvio = statistics.stdev(acs)

            # Dispersion exactamente cero entre mediciones independientes no es
            # precision: es senal de que algo esta repetido (el mismo video dos
            # veces, o un cache que no se invalido). Se avisa en vez de emitir
            # un mu con incerteza cero, que contradice la regla del proyecto.
            if desvio == 0.0:
                entrada["sospecha"] = (
                    f"Las {len(buenas)} corridas dieron exactamente la misma "
                    f"aceleracion ({media:.6f} m/s^2). Entre mediciones "
                    f"independientes eso no pasa: revisar si hay videos "
                    f"duplicados o un cache viejo."
                )
            entrada["aceleracion_media"] = media
            # error de la media = dispersion / sqrt(n). La dispersion entre
            # repeticiones, no el error de cada ajuste, es la incerteza real.
            entrada["dispersion_entre_repeticiones"] = desvio
            entrada["error_de_la_media"] = desvio / math.sqrt(len(buenas))
            entrada["dispersion_relativa"] = desvio / media if media else None

            if condicion in CONDICION_A_ANGULO:
                # El theta tiene que salir de la MISMA fuente con la que se
                # midio cada fila: si no, el mu del agregado no se deriva de los
                # datos que estan a su lado.
                #
                # Y se pide con archivo=None, o sea el angulo promedio de la
                # condicion, no el de una corrida. Con la fuente "agente" el
                # theta se mide por video y los de un grupo difieren de verdad
                # (en tapa 4libros van de 31,70 a 33,28 grados): tomar el de la
                # primera fila como angulo del grupo seria elegir uno arbitrario
                # y correr el mu del grupo hasta 0,035, del orden de su barra de
                # error. Con "laboratorio" da lo mismo, porque ahi todas las
                # corridas de una condicion comparten el angulo.
                theta, fuente_theta, _, _ = angulos_para(
                    ref, None, objeto, condicion, fuente_angulos
                )
                a = ufloat(media, desvio / math.sqrt(len(buenas)))

                # Las formulas NO se reescriben aca: son las de fisica.py, que
                # es el unico lugar del proyecto donde vive un modelo fisico y
                # donde esta el valor de g. Antes este bloque tenia su propio
                # `g = 9.81` y su propio despeje de mu, o sea una segunda
                # implementacion de la misma fisica que podia separarse de la
                # original sin que nada avisara.
                mu = fisica.mu_dinamico(a, theta)

                entrada["angulo_grados"] = [math.degrees(theta.n), math.degrees(theta.s)]
                entrada["fuente_theta"] = fuente_theta
                entrada["mu_d_si_desliza"] = [mu.n, mu.s]
        else:
            entrada["aceleracion_media"] = None
            entrada["nota"] = "menos de 2 corridas confiables: no se puede dar dispersion"

        condiciones.append(entrada)

    ag = angulos_agente.cargar() if fuente_angulos == "agente" else None
    objetos = {}
    for clave, obj in ref.objetos.items():
        _, _, mu_e, fuente_mu_e = angulos_para(
            ref, None, obj.nombre, "angulo critico", fuente_angulos
        )
        tc = ag.angulo_critico_rad(obj.nombre) if ag is not None else None
        if tc is None:
            tc = obj.angulo_critico(ref.hipotenusa_cm)

        # Regresion global de mu_d sobre los angulos confiables de este material
        pares = []
        for c in condiciones:
            if (
                c["objeto"] == obj.nombre
                and c["aceleracion_media"] is not None
                and "angulo_grados" in c
            ):
                th = ufloat(
                    math.radians(c["angulo_grados"][0]),
                    math.radians(c["angulo_grados"][1]),
                )
                a = ufloat(c["aceleracion_media"], c["error_de_la_media"])
                pares.append((th, a))

        reg_dict = None
        if len(pares) >= 2:
            try:
                reg = fisica.regresion_mu(pares)
                reg_dict = {
                    "mu": [reg.mu.n, reg.mu.s],
                    "n_angulos": reg.n_angulos,
                    "chi2_reducido": reg.chi2_reducido,
                    "ordenada_libre": (
                        [reg.ordenada_libre.n, reg.ordenada_libre.s]
                        if reg.ordenada_libre is not None
                        else None
                    ),
                    "puntos": reg.puntos,
                }
            except ValueError:
                reg_dict = None

        objetos[obj.nombre] = {
            "clave": clave,
            "masa_kg": [obj.masa_kg.n, obj.masa_kg.s],
            "mu_estatico": [mu_e.n, mu_e.s],
            "angulo_critico_grados": [
                math.degrees(tc.n),
                math.degrees(tc.s),
            ],
            "fuente_mu_estatico": fuente_mu_e,
            "mu_d_regresion": reg_dict,
        }

    return {
        "condiciones": condiciones,
        "objetos": objetos,
        "fuente_angulos": fuente_angulos,
        "totales": {
            "videos": len(filas),
            "confiables": sum(1 for f in filas if f["confiable"]),
            "con_error": sum(1 for f in filas if f.get("error")),
            "ventana_corta": sum(1 for f in filas if f.get("ventana_corta")),
        },
    }


def graficar_regresion(glob: dict[str, Any], destino: Path) -> Path | None:
    """Figura central del informe: g*sen(theta) - a vs g*cos(theta) por material."""
    con_reg = [
        (nombre, o["mu_d_regresion"])
        for nombre, o in glob.get("objetos", {}).items()
        if o.get("mu_d_regresion")
    ]
    if not con_reg:
        return None

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colores = {"tapa": "#2563cb", "esponja": "#2a9d8f", "jabon": "#d1495b"}
    fig, eje = plt.subplots(figsize=(8.5, 5.2))
    eje.set_facecolor("white")
    eje.grid(alpha=0.3)

    x_max = 0.0
    for nombre, reg in con_reg:
        color = colores.get(nombre, "#444444")
        xs = [p["x_g_cos"][0] for p in reg["puntos"]]
        sxs = [p["x_g_cos"][1] for p in reg["puntos"]]
        ys = [p["y_g_sen_menos_a"][0] for p in reg["puntos"]]
        sys = [p["y_g_sen_menos_a"][1] for p in reg["puntos"]]
        x_max = max(x_max, max(xs))
        mu_n, mu_s = reg["mu"]
        eje.errorbar(
            xs,
            ys,
            xerr=sxs,
            yerr=sys,
            fmt="o",
            color=color,
            capsize=4,
            markersize=6,
            label=(
                f"{nombre}: μ_d = {mu_n:.4f} ± {mu_s:.4f} "
                f"(n={reg['n_angulos']}, χ²_red={reg['chi2_reducido']:.2f})"
            ),
        )
        xr = [0.0, max(xs) * 1.06]
        eje.plot(xr, [mu_n * x for x in xr], "-", color=color, linewidth=1.6, alpha=0.85)

    eje.set_xlim(0.0, x_max * 1.08)
    eje.set_ylim(bottom=0.0)
    eje.set_xlabel("g · cos(θ)  [m/s²]")
    eje.set_ylabel("g · sen(θ) − a  [m/s²]")
    eje.set_title(
        f"Regresión lineal de μ_d por material (ángulos: {glob.get('fuente_angulos', '?')})",
        fontsize=11,
    )
    eje.legend(fontsize=8.5, framealpha=0.92, loc="upper left")
    fig.tight_layout()
    destino.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(destino, dpi=130)
    plt.close(fig)
    return destino


def main() -> None:
    p = argparse.ArgumentParser(description="Mide todas las corridas y cachea resultados")
    p.add_argument("--carpeta", type=Path, default=CARPETA_VIDEOS)
    p.add_argument("--salida", type=Path, default=SALIDA)
    p.add_argument(
        "--angulos",
        choices=["agente", "laboratorio"],
        default=FUENTE_ANGULOS_DEFAULT,
        help="de donde sacar el angulo del plano y el mu estatico (default: agente)",
    )
    args = p.parse_args()

    print(f"Midiendo {args.carpeta.name}/ (angulos: {args.angulos})\n")
    # La MISMA fuente va a las filas y al agregado: es lo que evita que
    # global.json reporte un mu calculado con un theta distinto del que llevan
    # las corridas de corridas.json.
    filas = medir_todo(args.carpeta, fuente_angulos=args.angulos)
    glob = agregar(filas, fuente_angulos=args.angulos)

    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "corridas.json").write_text(
        json.dumps(filas, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (args.salida / "global.json").write_text(
        json.dumps(glob, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    t = glob["totales"]
    print(f"\n{t['videos']} videos | {t['confiables']} confiables | {t['con_error']} con error")
    print("\nPor condicion:")
    for c in glob["condiciones"]:
        if c["aceleracion_media"] is not None:
            print(
                f"  {c['objeto']:8s} {c['condicion']:15s} "
                f"a = {c['aceleracion_media']:.3f} +/- {c['error_de_la_media']:.3f} m/s^2 "
                f"(disp {c['dispersion_relativa']:.0%}, n={c['n_confiables']})"
            )
        else:
            print(f"  {c['objeto']:8s} {c['condicion']:15s} sin datos confiables")
    print("\nRegresion global de mu_d sobre los angulos:")
    for nombre, o in glob["objetos"].items():
        reg = o.get("mu_d_regresion")
        if reg:
            mu_n, mu_s = reg["mu"]
            print(
                f"  {nombre:8s} mu_d = {mu_n:.4f} +/- {mu_s:.4f} "
                f"(n={reg['n_angulos']} angulos, chi2_red={reg['chi2_reducido']:.2f})"
            )
        else:
            print(f"  {nombre:8s} menos de 2 angulos confiables")

    grafico = graficar_regresion(glob, args.salida / "regresion_mu.png")
    print(f"\n-> {args.salida / 'corridas.json'}")
    print(f"-> {args.salida / 'global.json'}")
    if grafico:
        print(f"-> {grafico}")


if __name__ == "__main__":
    main()
