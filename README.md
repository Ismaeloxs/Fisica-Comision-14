# Fuerza de Rozamiento — Comisión 14

Proyecto de Física 1. Mide la **aceleración de un cuerpo deslizando por un
plano inclinado** a partir del video, con su incerteza, y de ahi el
coeficiente de rozamiento con su diagrama de cuerpo libre.

Que el cuerpo desliza y no rueda es algo ya **verificado**, no un supuesto: la
rodadura predice mas aceleracion de la que se midio, y el chequeo esta en
[hallazgos.md](hallazgos.md) seccion 4.

El Grupo 3 filmó el experimento y lo midió a mano con Tracker. Este agente hace
la misma medición automáticamente desde los videos, y los resultados se
comparan contra los suyos.

```
video.mp4  ──►  escala px/cm  ──►  seguimiento  ──►  ajuste de s(t)  ──►  μ, DCL
               (papel rosa)       (color HSV)       (parábola)           veredicto
```

Ningún número viaja sin incerteza: todo sale como valor ± σ.

---

## Documentación

| Archivo | Para qué |
|---|---|
| **[COMO_USARLO.md](COMO_USARLO.md)** | **Empezá acá.** Instalación paso a paso y todos los comandos explicados, sin asumir que sabés programar. |
| [hallazgos.md](hallazgos.md) | Qué resultados dieron los 61 videos y qué limitaciones quedan abiertas. |
| [correcciones.md](correcciones.md) | Qué se corrigió del código y por qué importa físicamente. |
| [arquitectura.md](arquitectura.md) | Por qué el código está organizado así. Para quien lo vaya a modificar. |
| [docs/chat.md](docs/chat.md) | Cómo configurar y usar la pestaña de Chat IA, y el servidor MCP. |
| [docs/tests.md](docs/tests.md) | Cómo están organizados los tests y qué cubre cada uno. |

---

## Instalación rápida

Guía detallada, con qué esperar en cada paso, en
[COMO_USARLO.md §2](COMO_USARLO.md#2-instalarlo-una-sola-vez).

Necesitás **Python 3.10 o más nuevo** (el grupo usa 3.14). Después:

```powershell
git clone https://github.com/Ismaeloxs/Fisica-Comision-14.git
```

```powershell
cd Fisica-Comision-14
```

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\activate
```

> Este último hay que repetirlo **cada vez que abrís una consola nueva**. La
> línea tiene que empezar con `(.venv)`.

```powershell
pip install -r requirements.txt
```

Para comprobar que quedó bien (no necesita los videos):

```powershell
python src/agente/referencia.py
```

---

## Primer uso

Los videos **no están en el repositorio** (pesan ~1 GB). Descomprimilos en
`videos\Videos Proyecto mp4 120fps\` y abrí la ventana:

```powershell
python src/agente/visor.py
```

O medí una corrida desde la consola:

```powershell
python src/agente/medir.py "Tapa 4Libros Video1.mp4"
```

---

## Herramientas

- **Python** 3.10+ (el grupo usa 3.14)
- **OpenCV** — lectura de video y segmentación por color
- **NumPy** / **SciPy** — ajuste por cuadrados mínimos y filtrado Savitzky-Golay
- **uncertainties** — propagación de incertezas en todo el pipeline
- **Matplotlib** — gráficos del visor
- **tkinter** — la ventana (viene con Python)
- **Anthropic** / **Google GenAI** — capa de chat, opcional

Las versiones fijas están en [requirements.txt](requirements.txt).

> El proyecto **no usa YOLO ni PyTorch**. Se probaron al principio y se
> descartaron: el umbral de color en HSV es determinista y auditable, que es lo
> que hace falta para declarar una incerteza. El detalle está en
> [correcciones.md §8](correcciones.md).

---

## Estructura

```
src/agente/
  rutas.py          todas las rutas del proyecto, en un solo lugar
  calidad.py        umbrales de calidad de una corrida, con su justificación
  referencia.py     lee las mediciones del Grupo 3 y deriva ángulos y μ_e
  inventario.py     sondea los videos y verifica el framerate real
  calibracion.py    escala px/cm y eje de la rampa, del papel rosa
  tracking.py       sigue al objeto por color y recorta la ventana útil
  cinematica.py     ajuste de s(t) y derivadas crudas vs filtradas
  fisica.py         los modelos físicos: deslizamiento, cuerpo libre
  diagrama.py       el cuerpo libre dibujado sobre un cuadro del video
  angulos_agente.py ángulos medidos en video, cacheados
  medir.py          orquesta una corrida de punta a punta (el motor)
  lote.py           mide los 61 videos y cachea los resultados
  visor.py          la ventana
  chat_ui.py        el panel de chat dentro de la ventana
  chat.py           el chat por consola
  mcp_servidor.py   las mismas herramientas, servidas por MCP
  llm/              la capa de modelos de lenguaje y sus herramientas

datos/referencia/   los datos del laboratorio (van al repo: son el experimento)
datos/agente/       lo que midió el agente y tarda en recalcularse
resultados/         las salidas generadas (no van al repo)
tests/              los tests
```

---

## Tests

```powershell
python -m pytest
```

Están clasificados en `verde` (camino feliz), `rojo` (manejo de errores) y
`amarillo` (casos degradados). Para correr solo uno:

```powershell
python -m pytest -m verde
```

Detalle en [docs/tests.md](docs/tests.md).
