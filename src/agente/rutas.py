"""Las rutas del proyecto, en un solo lugar.

Antes cada modulo calculaba la raiz por su cuenta con

    RAIZ = Path(__file__).resolve().parents[2]

repetido en ocho archivos, y con `parents[3]` en los dos de llm/ porque estan
un nivel mas abajo. El numero depende de donde esta parado el archivo, asi que
mover un modulo de carpeta rompia la ruta en silencio: no falla al importar,
falla despues al no encontrar un JSON, y el mensaje no dice que la culpa es de
un indice.

Aca la raiz se calcula UNA vez y todo lo demas se deriva de ella.
"""

from __future__ import annotations

from pathlib import Path

# rutas.py vive en src/agente/, asi que la raiz del repo esta dos niveles arriba.
# Este es el unico lugar del proyecto donde aparece este calculo.
RAIZ = Path(__file__).resolve().parents[2]

# --- fuentes de dato (van al repo: son el experimento, no una salida) ---
DATOS = RAIZ / "datos"
REFERENCIA = DATOS / "referencia"
ARCHIVO_REFERENCIA = REFERENCIA / "laboratorio.json"
ARCHIVO_PERFILES = REFERENCIA / "hsv_grupo3.json"

# --- medido por el agente, cacheado porque tarda minutos ---
AGENTE = DATOS / "agente"
ARCHIVO_ANGULOS = AGENTE / "angulos.json"
# inventario.py escribe las dos: el CSV para abrir en una planilla y el JSON
# para que lo lean las herramientas del chat.
ARCHIVO_INVENTARIO = DATOS / "inventario.csv"
ARCHIVO_INVENTARIO_JSON = DATOS / "inventario.json"

# --- salidas generadas (en .gitignore: se regeneran corriendo el agente) ---
RESULTADOS = RAIZ / "resultados"
SERIES = RESULTADOS / "series"
ANGULO_CRITICO = RESULTADOS / "angulo_critico"
ARCHIVO_CORRIDAS = RESULTADOS / "corridas.json"
ARCHIVO_GLOBAL = RESULTADOS / "global.json"

# --- configuracion local (NO va al repo: tiene las claves de API) ---
ARCHIVO_ENV = RAIZ / ".env"
ARCHIVO_ENV_EJEMPLO = RAIZ / ".env.ejemplo"

# --- documentos que el chat puede leer ---
DOCUMENTO = {
    "arquitectura": RAIZ / "arquitectura.md",
    "hallazgos": RAIZ / "hallazgos.md",
    "correcciones": RAIZ / "correcciones.md",
    "como_usarlo": RAIZ / "COMO_USARLO.md",
    "readme": RAIZ / "README.md",
}
