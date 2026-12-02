# Arquitectura del agente — Fuerza de rozamiento (Comisión 14)

Documento para quien vaya a **modificar** el código. Si solo querés usarlo, andá
a [COMO_USARLO.md](COMO_USARLO.md).

> **Nota sobre este archivo.** Hasta noviembre de 2026 este documento era el
> plan original, escrito antes de que existiera el código, y describía una
> estructura que nunca se construyó (`cli.py`, `tracking/aruco.py`, `senal.py`,
> `ajuste.py`, `reporte.py`). Se reescribió para que describa el proyecto que
> hay. Las decisiones que entonces estaban abiertas y hoy están tomadas quedaron
> registradas en [§8](#8-decisiones-que-estaban-abiertas-y-cómo-se-resolvieron).

---

## 1. Qué hay que entregar

Somos el **agente** del movimiento 1 (fuerza de rozamiento). El Grupo 3 monta el
experimento, filma y mide a mano con Tracker. Nosotros construimos el programa
que hace lo mismo automáticamente, y **nos comparamos contra su medición**: sus
datos son el patrón de referencia, no una validación opcional.

Salidas que pide la consigna, y dónde están:

| # | Qué pide | Dónde está | Estado |
|---|---|---|---|
| 1 | Tabla `(t, x, y, σx, σy)` por corrida | `resultados/series/*.csv` vía `medir.guardar_csv()` | ✅ |
| 2 | `v(t)` y `a(t)` crudas y filtradas, comparadas | `cinematica.derivar()`, pestaña Gráficos | ✅ |
| 3 | μ dinámico **por regresión sobre varios ángulos** | `fisica.regresion_mu()` → `global.json` + `resultados/regresion_mu.png` | ✅ |
| 4 | Comparación de μ entre materiales | `lote.agregar()` → `global.json` | ✅ |
| 5 | Diagrama de cuerpo libre | `fisica.cuerpo_libre()` + `diagrama.py`, dibujado sobre un cuadro del video | ✅ (falta plano horizontal) |
| 6 | Chequeo: ¿desliza o rueda? | cerrado: **desliza**. La verificación está en [hallazgos.md](hallazgos.md) §4 y la guarda contra reintroducir el modelo, en `test_fisica.py` | ✅ |
| 7 | Todo número con unidad e incerteza propagada | `uncertainties` en todo el núcleo | ✅ |
| 8 | Sección de limitaciones | [hallazgos.md](hallazgos.md) §5 | ✅ |

El punto 5 está completo para plano inclinado; el plano horizontal espera los
videos del Grupo 3.

---

## 2. Principio rector

> **El núcleo que produce números es determinista. El modelo de lenguaje nunca
> calcula.**

Dos razones, las dos de la consigna:

- Todo número necesita una incerteza **propagable**. Un número que sale de un
  modelo de lenguaje no tiene una fuente de error que se pueda rastrear.
- "Lo probamos y anduvo bien" no es un resultado. Correr el pipeline dos veces
  sobre el mismo video tiene que dar exactamente lo mismo.

El modelo entra en un solo lugar y no está en el camino del número: responde
preguntas **llamando funciones de Python** que leen el caché de resultados. Las
docstrings de esas funciones son el esquema que ve el modelo, así que no son
decorativas: si una miente, el modelo llama mal a la función. Están en
[`src/agente/llm/herramientas.py`](src/agente/llm/herramientas.py).

Corolario práctico: **una respuesta del chat es auditable**, porque se puede ver
qué funciones llamó y comparar con el JSON.

Esas mismas funciones se publican además por MCP
([`mcp_servidor.py`](src/agente/mcp_servidor.py)), así que un cliente externo
—Claude Code, Claude Desktop— contesta con los mismos números y sin necesidad
de una clave de API. La lista de herramientas se escribe **una sola vez**; ver
[docs/chat.md](docs/chat.md).

---

## 3. El flujo real

```
 datos/referencia/laboratorio.json        datos/referencia/hsv_grupo3.json
  (alturas, masas, hipotenusa,             (rangos de color: seguimiento
   fps, largo del patrón)                   y ángulo crítico)
         │                                          │
   referencia.py                              tracking.perfil()
   θ ± σ, μ_e, masas                          PerfilColor validado
         │                                          │
         │        datos/agente/angulos.json         │
         │        (θ por video, θ_c por objeto)     │
         │              angulos_agente.py           │
         └──────────────────┬─────────────────────  ┘
                            ▼
 video.mp4 ─► calibracion ─► tracking ─► cinematica ─► fisica
                   │            │            │           │
            papel rosa:     centroide    ajuste de    desliza:
            px/cm y eje     por cuadro,  s(t)         μ_d y el
            de la rampa     ventana útil → a ± σ      DCL
                            └──────────── medir.py ───────────┘
                                            │
                           ┌────────────────┼────────────────┐
                           ▼                ▼                ▼
                       visor.py         lote.py        resultados/series/
                      (la ventana)   (los 61 videos)      (CSV por corrida)
                                            │
                                      resultados/
                                   corridas.json + global.json
                                            │
                                         llm/  →  chat (visor y consola)
                                            └──→  mcp_servidor.py → cliente MCP
```

### Por qué `medir.py` es el único orquestador

La ventana **no calcula nada propio**: llama a `medir.analizar_corrida()`, que
es la misma función que usa la consola y la misma que usa `lote.py`. Así los
tres caminos dan exactamente el mismo número, en vez de tener tres
orquestaciones que se van separando con el tiempo.

`analizar_corrida()` no imprime: devuelve una `Corrida` con **todo** lo que
produjo, series incluidas. Quien quiera mostrarlo lo formatea.

### Por qué hay caché en disco

`lote.py` mide los 61 videos y guarda el resultado. No es ceremonia:

- Cada corrida tarda unos segundos; una pregunta del chat puede tocar las 61.
  Con caché, responder es leer un JSON.
- La **dispersión entre repeticiones** — que es la incerteza honesta del
  experimento — solo se puede calcular mirando todas las repeticiones juntas.

---

## 4. Los módulos

| Módulo | Responsabilidad | Regla |
|---|---|---|
| [`rutas.py`](src/agente/rutas.py) | Todas las rutas del proyecto | El **único** lugar donde se calcula la raíz del repo |
| [`calidad.py`](src/agente/calidad.py) | Umbrales de calidad de una corrida | Dos niveles, con la derivación en el docstring |
| [`referencia.py`](src/agente/referencia.py) | Los datos del Grupo 3 | Los ángulos se **derivan** de las alturas, no se escriben |
| [`inventario.py`](src/agente/inventario.py) | Qué videos hay y si el fps es real | Dueño del vocabulario: objetos, condiciones, parseo de nombres |
| [`calibracion.py`](src/agente/calibracion.py) | px/cm y eje de la rampa | Del papel rosa, que está **sobre** el plano del movimiento |
| [`tracking.py`](src/agente/tracking.py) | Seguir al objeto y recortar la ventana | Los rangos de color se **cargan**, no se hardcodean |
| [`cinematica.py`](src/agente/cinematica.py) | s(t) → a ± σ | El ajuste manda; las derivadas son para comparar |
| [`fisica.py`](src/agente/fisica.py) | Los modelos físicos | El **único** módulo con física y con `g` |
| [`angulos_agente.py`](src/agente/angulos_agente.py) | θ medido en video, cacheado | Tarda minutos: se calcula una vez y se comparte |
| [`medir.py`](src/agente/medir.py) | Orquesta una corrida | No imprime: devuelve todo |
| [`lote.py`](src/agente/lote.py) | Las 61 corridas y el agregado | No reimplementa física: importa `fisica` |
| [`visor.py`](src/agente/visor.py) | La ventana | No calcula: solo muestra |
| [`llm/`](src/agente/llm/) | La capa de chat | No calcula: solo lee el caché |
| [`diagrama.py`](src/agente/diagrama.py) | El cuerpo libre sobre un cuadro del video | La geometría se resuelve aparte del dibujo, para poder testearla |
| [`mcp_servidor.py`](src/agente/mcp_servidor.py) | Las mismas herramientas, por MCP | No define herramientas: las toma de `llm/herramientas.py` |

### Dato contra código

La decisión de diseño que más consecuencias tiene:

> Lo que se **midió en el laboratorio** va en un archivo de datos. Lo que es un
> **modelo** va en código.

Así, recalibrar es editar un `.json` y volver a correr, no cambiar el programa.
Y el historial muestra qué dato produjo qué resultado, separado de los cambios
de código.

Qué vive en datos: alturas, masas, hipotenusa, largo del patrón, fps declarado,
rangos HSV. Qué vive en código: las ecuaciones, `g`, los criterios de recorte de
ventana.

Esta regla se violó dos veces (el largo del patrón y los rangos HSV volvieron al
código en una rama) y está documentado en [correcciones.md](correcciones.md) §4
y §6.

---

## 5. Contratos entre módulos

Lo que importa que no cambie sin avisar:

**`PerfilColor`** (tracking) — rango HSV + áreas esperadas + si es sospechoso.
`verificar_perfiles()` reporta en cada corrida los perfiles que no discriminan
por color, así que un dato malo del laboratorio se denuncia en vez de pasar
callado.

**`Calibracion`** (calibracion) — `px_por_cm` como ufloat, `angulo_rampa_rad`,
y `versor_rampa` para proyectar.

**`Trayectoria`** (tracking) — las detecciones por cuadro más la cobertura.

**`Escena`** (diagrama) — el diagrama de cuerpo libre resuelto en geometría:
las flechas ya en píxeles de la imagen, con sus dos escalas (px/N para las
fuerzas, px/(m/s²) para la aceleración). Está separada del dibujo a propósito,
porque los errores que importan —un signo, una perpendicular al revés— son
numéricos y así se pueden testear sin abrir una ventana.

**`Cinematica`** (cinematica) — `aceleracion` y `v_inicial` como ufloat, los
diagnósticos del ajuste (residuo, χ²) y las series derivadas.

**`Corrida`** (medir) — todo lo anterior junto más la física. Es lo que
consumen el visor, `lote.py` y `resumen_dict()`.

**`Opciones`** (medir) — las perillas de `analizar_corrida()`. Están en un
dataclass y no en la firma a propósito: agregar una perilla no debe tocar la
firma ni a los cuatro lugares que llaman a la función. Ver
[correcciones.md](correcciones.md) §9.

**`resumen_dict()`** (medir) — la forma serializable de una corrida. Es el
contrato con `lote.py` y con la capa de chat: si cambia una clave, hay que
regenerar el caché.

---

## 6. Incertezas

El riesgo es inventar los σ. Las fuentes se **miden** o se declaran con criterio
explícito:

| Fuente | Cómo sale | Valor típico |
|---|---|---|
| σ del centroide | Dispersión del centroide con el cuerpo **quieto** | 0,3–1,2 px |
| σ de px/cm | Del largo del patrón (±0,1 cm sobre 7,5) y del borde en px (±3) | ~2 % |
| σ de las alturas y masas | Criterio de la cátedra: una unidad en la última cifra significativa | ±0,1 cm, ±1 g |
| σ de θ del agente | Dispersión entre los videos de la misma condición | ~0,4° |
| σ de μ_e del agente | Dispersión / √n sobre las repeticiones | ~0,006 |
| σ de `a` | **Residuos del ajuste**, no el σ declarado — ver abajo | 1–3 % |
| σ de `a` entre repeticiones | Desvío estándar entre corridas de la misma condición | 6–60 % |

Propagación con el paquete `uncertainties`.

**Regla del proyecto:** ninguna función del núcleo devuelve un `float` pelado.
Devuelve valor + incerteza, o una estructura que la lleve.

**Dos advertencias que hay que conocer antes de tocar esto:**

1. El σ de `a` sale de los **residuos** del ajuste, no del `sigma_s` que se le
   pasa a `cinematica.ajustar()`. Eso es a propósito y está explicado en el
   docstring de esa función y en [correcciones.md](correcciones.md) §7. El χ²
   reducido de ~400 dice que el σ medido en reposo subestima el ruido en
   movimiento, así que el residual es el honesto.

2. La incerteza que vale para el informe es la **dispersión entre
   repeticiones**, no el error del ajuste individual. La primera es entre tres y
   seis veces mayor.

---

## 7. Limitaciones conocidas

La consigna pide una sección de limitaciones. Las del programa:

- **No corrige perspectiva.** Asume cámara aproximadamente perpendicular. El
  control de escala contra la rampa de 42 cm detecta discrepancias grandes, pero
  es cota inferior porque los extremos quedan tapados.
- **El θ de la imagen es una proyección 2D.** Solo coincide con la inclinación
  real si la cámara estaba perpendicular al plano (el giro de cámara sí se
  corrige con los bordes verticales del termo). Por defecto se usa la fuente
  `agente` (`--angulos laboratorio` alterna a la regla del Grupo 3), y
  `medir.py` contrasta el eje del papel rosa contra el θ activo, avisando si
  difieren más de 6°.
- **No detecta si el cuerpo rebota o vibra**; asume deslizamiento plano.
- **No sirve si el objeto se ocluye o sale de cuadro**; la ventana útil se
  recorta pero la cobertura baja.
- **Degrada con sombras duras, reflejos y fondo no uniforme.** El caso
  documentado: el rango del jabón también matchea la regla de madera y la pared.
- **La cobertura alta no prueba que se siguió el objeto correcto.** Corrido
  sobre un video de la tapa, el perfil del jabón da 100 % de cobertura siguiendo
  algo quieto del fondo. Por eso existe la guarda de recorrido mínimo total.
- **El σ de posición se mide solo en reposo.** Es el pendiente físico más
  importante.
- **La verificación de framerate no está conectada al cálculo.**
  `inventario.py` detecta VFR y avisa, pero `medir.py` usa el fps declarado
  igual. Hoy no importa (los 61 videos son CFR 120,0), pero el aviso no tiene
  consumidor.

---

## 8. Decisiones que estaban abiertas y cómo se resolvieron

Registro de lo que el plan original dejaba a debatir:

| Decisión | Resolución |
|---|---|
| ¿ArUco o detección natural? | **Detección natural por color.** El Grupo 3 filmó sin marcador, así que quedó decidido por omisión. El papel rosa de 7,5 cm hace de patrón de escala. |
| ¿YOLO o umbral de color? | **Umbral de color en HSV.** Es determinista y auditable: dado un rango y un cuadro, el conjunto de píxeles está definido y se verifica a mano. Una red da una caja con una confianza y no permite justificar dónde quedó el centroide. |
| ¿Homografía para la perspectiva? | **No.** Agrega complejidad y una fuente de error más. Queda como limitación declarada. |
| ¿Claude o Gemini? | **Los dos.** La interfaz `llm.Conversacion` es común y el proveedor se elige por variable de entorno. |
| ¿Cuántos ángulos? | Tres (2, 3 y 4 libros) más el ángulo crítico de cada objeto. |
| Criterio de acuerdo con el Grupo 3 | Pendiente. La comparación formal contra sus exports de Tracker no está hecha. |
| ¿Interfaz? | **Ventana tkinter**, además de la consola. Por dentro llaman a lo mismo. |

### Lo que quedó sin hacer del plan original

- `comparar.py`, que iba a alinear nuestras series contra los exports de Tracker
  del Grupo 3 y reportar la diferencia en σ. No existe.
- Las etapas no escriben a disco en cadena (`datos/crudo/` → `datos/procesado/`)
  como planeaba el documento: `analizar_corrida()` hace el camino completo en
  memoria y solo se cachea el resultado final. Quedaban tres carpetas vacías de
  ese plan (`datos/crudo/`, `datos/procesado/`, `datos/calibracion/`) y se
  borraron.
- El segundo tracker (CSRT o diferencia de cuadros) para comparar métodos. El
  umbral de color alcanzó para los tres objetos.

---

## 9. Tests

Tres categorías, que son una decisión de diseño y no una etiqueta:

- **verde** — el camino feliz: tiene que funcionar y dar el número correcto.
- **rojo** — el manejo de errores: una entrada mala o un dato que falta tiene que
  dar un error claro, nunca romper ni devolver un número inventado.
- **amarillo** — los casos degradados: filtros de calidad, advertencias físicas,
  datos poco confiables.

Más dos marcas de costo: `video` (necesita los videos, que no están en el repo)
y `red` (llama a una API y gasta cuota; no corre salvo que se pida).

Detalle en [docs/tests.md](docs/tests.md).
