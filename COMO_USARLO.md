# Cómo usar el agente

Esta guía está escrita para que la pueda seguir **cualquiera, sepa programar o
no**. Cada comando viene con qué hace, cuándo usarlo y qué tendría que aparecer
en pantalla.

- Si algo no funciona → [§7 Si algo sale mal](#7-si-algo-sale-mal)
- Si querés saber **por qué** está hecho así → [arquitectura.md](arquitectura.md)
- Si querés ver **qué resultados dio** → [hallazgos.md](hallazgos.md)
- Si querés ver **qué se corrigió del código** → [correcciones.md](correcciones.md)

---

## 1. Qué hace esto, en dos frases

Le das un **video** de un objeto resbalando por una rampa, y te devuelve **con
qué aceleración bajó**, con su margen de error, el coeficiente de rozamiento
que sale de ahí y las fuerzas que actuaron sobre él, dibujadas sobre un cuadro
del propio video.

El Grupo 3 filmó el experimento y lo midió a mano con Tracker. Nosotros medimos
lo mismo automáticamente desde el video, y comparamos.

### Cómo lo hace

```
 video.mp4
     │
     ├─► busca el papel rosa de 7,5 cm  ─────►  cuántos píxeles mide 1 cm
     │                                          y hacia dónde apunta la rampa
     │
     ├─► sigue al objeto por su color   ─────►  dónde está en cada cuadro
     │                                          (120 cuadros por segundo)
     │
     ├─► recorta el tramo donde          ────►  descarta cuando la mano lo
     │   realmente desliza                      sostiene y cuando se cae
     │
     ├─► ajusta una parábola a s(t)      ────►  la aceleración, con su error
     │
     └─► despeja μ del modelo de         ────►  μ ± σ, el diagrama de
         deslizamiento                          cuerpo libre sobre el video
```

**Una regla que vale saber:** ningún número sale sin su margen de error. Todo lo
que calcula el programa viaja como "valor ± incerteza".

---

## 2. Instalarlo (una sola vez)

Necesitás tener **Python** instalado. Si no lo tenés, se baja de
[python.org](https://www.python.org/downloads/) — al instalarlo, tildá la
casilla que dice *"Add Python to PATH"*.

### Paso 1 — Abrir una consola en la carpeta del proyecto

En el Explorador de Windows, entrá a la carpeta del proyecto, hacé **click
derecho en un espacio vacío** y elegí *"Abrir en Terminal"*.

Te aparece una ventana negra o azul con texto. Eso es la consola: ahí se
escriben los comandos.

### Paso 2 — Crear el entorno

Copiá y pegá esto, y apretá Enter:

```powershell
python -m venv .venv
```

Tarda unos segundos y no imprime nada. Eso está bien.

> **¿Qué hizo?** Creó una carpeta `.venv` con una copia de Python solo para este
> proyecto, así los paquetes que instalemos no se mezclan con los de tu
> computadora.

### Paso 3 — Activar el entorno

```powershell
.venv\Scripts\activate
```

Ahora el comienzo de la línea tiene que mostrar `(.venv)`, así:

```
(.venv) C:\Fisica-Comision-14>
```

> **Esto hay que hacerlo cada vez que abrís una consola nueva.** Si los comandos
> te dan error de "módulo no encontrado", lo más probable es que te hayas
> olvidado de este paso.

### Paso 4 — Instalar los paquetes

```powershell
pip install -r requirements.txt
```

Tarda uno o dos minutos e imprime muchas líneas. Al final tiene que decir
`Successfully installed ...`.

### Paso 5 — Comprobar que quedó bien

```powershell
python src/agente/referencia.py
```

Si imprime una tabla de ángulos como esta, ya está todo listo:

```
ANGULOS DEL PLANO
  angulo_1 (4 libros apilados): 34.353 +/- 0.190 grados
  angulo_2 (3 libros apilados): 24.624 +/- 0.163 grados
  angulo_3 (2 libros apilados): 20.196 +/- 0.154 grados

COEFICIENTE ESTATICO (del angulo critico)
  tapa     : theta_c = 16.32 +/- 0.15 grados -> mu_e = 0.2927+/-0.0028
  esponja  : theta_c = 14.20 +/- 0.14 grados -> mu_e = 0.2530+/-0.0027
  jabon    : theta_c = 17.89 +/- 0.15 grados -> mu_e = 0.3227+/-0.0029
```

Este comando no toca los videos, así que sirve de prueba aunque todavía no los
tengas.

---

## 3. Dónde poner los videos

Los videos **no vienen en el repositorio**: pesan cerca de 1 GB. Cada uno los
tiene en su computadora.

**Lo más fácil:** descomprimilos en una carpeta llamada
`videos\Videos Proyecto mp4 120fps\` dentro del proyecto. Si hacés eso, no hay
nada que configurar y todos los comandos de esta guía funcionan tal como están
escritos.

Debería quedarte así:

```
Fisica-Comision-14\
  videos\
    Videos Proyecto mp4 120fps\
      Tapa 4Libros Video1.mp4
      Tapa 4Libros Video2.mp4
      Esponja 2Libros Video1.mp4
      ...
```

Si los tenés en otro lado, agregale `--carpeta "la ruta donde están"` a
cualquier comando. Por ejemplo:

```powershell
python src/agente/medir.py "Tapa 4Libros Video1.mp4" --carpeta "D:\Videos\Fisica"
```

### Los nombres de los archivos importan

El programa deduce **qué objeto, qué inclinación y qué repetición** es cada
video a partir de su nombre. El formato tiene que ser exactamente:

```
Tapa 4Libros Video1.mp4
Esponja 3Libros Video2.mp4
Jabon Angulo Critico Video1.mp4
```

- El objeto es `Tapa`, `Esponja` o `Jabon` — **sin tilde en Jabon**.
- La condición es `4Libros`, `3Libros`, `2Libros` o `Angulo Critico`.
- Al final `Video` y el número.

Si un archivo no sigue ese formato, el programa lo rechaza diciendo
`Nombre no interpretable`. Las carpetas que tienen los nombres originales del
celular (`IMG_4060.mov`) no sirven: usá la carpeta `Videos Proyecto mp4 120fps`,
que ya está renombrada.

---

## 4. Empezá por acá: la ventana

Es la forma más cómoda y no hay que escribir nada más que esto:

```powershell
python src/agente/visor.py
```

Se abre una ventana. A la izquierda está la lista de videos; a la derecha, los
resultados.

### Los tres controles de la izquierda

| Control | Para qué |
|---|---|
| **Objeto** | Mostrar solo tapa, solo esponja, solo jabón, o todos. |
| **Condición** | Mostrar solo una inclinación (4, 3 o 2 libros). |
| **Ángulos** | De dónde sale el ángulo de la rampa: `agente` (medido en el video, por defecto) o `laboratorio` (el que midió el Grupo 3 con la regla). |

### Los dos botones

- **Medir corrida** mide el video que tengas seleccionado. Tarda unos 6
  segundos. (También funciona haciendo doble click sobre el nombre.)
- **Medir todo el grupo filtrado** mide todos los que quedaron en la lista, uno
  por uno, mostrando el avance abajo.

### Las pestañas de la derecha

| Pestaña | Qué vas a ver |
|---|---|
| **Resumen** | Los números en tarjetas y el veredicto en un cartel de color. Es la que vas a mirar siempre. |
| **Gráficos** | La posición en el tiempo con la parábola ajustada encima, los residuos, y la velocidad y aceleración crudas contra filtradas. |
| **Trayectoria** | Un cuadro del video con los puntos detectados dibujados: verde los que entraron al cálculo, blanco los descartados. **Mirá esta pestaña siempre**: es la forma rápida de confirmar que el programa siguió al objeto y no a un reflejo o a un libro. |
| **Cuerpo libre** | El mismo cuadro del video, pero con el **diagrama de cuerpo libre dibujado encima**: el peso vertical, la normal perpendicular a la rampa, el rozamiento pendiente arriba, las componentes del peso punteadas y, destacada y con escala propia, **la aceleración medida** con su incerteza. Es la forma de controlar las *direcciones*, que en la tabla de milinewtons del Resumen no se ven. En las corridas de ángulo crítico no hay diagrama (el plano se mueve mientras se filma) y la pestaña dice por qué. |
| **Lote** | Se llena al apretar *Medir todo el grupo filtrado*: una fila por repetición y, abajo, cuánto se dispersaron entre sí. Las corridas poco confiables salen en amarillo. |
| **Texto** | El mismo informe que imprime la consola, para copiar y pegar. |
| **Chat IA** | Preguntas en castellano sobre los resultados. Necesita configuración aparte (ver [docs/chat.md](docs/chat.md)); si no la hiciste, la pestaña te lo explica y el resto del visor sigue andando igual. |

Si un video falla, no se corta nada: aparece un cartel con el motivo, y dentro
de un lote queda como fila roja mientras el resto sigue.

---

## 5. Los comandos, uno por uno

Todos se escriben en la consola con el entorno activado (que muestre `(.venv)`).

### Medir un video

El comando principal. Imprime el informe completo en pantalla y guarda la tabla
de datos en `resultados/series/`.

```powershell
python src/agente/medir.py "Tapa 4Libros Video1.mp4"
```

Las comillas son necesarias porque el nombre tiene espacios.

Para usar los ángulos del Grupo 3 en vez de los medidos en el video:

```powershell
python src/agente/medir.py "Tapa 4Libros Video1.mp4" --angulos laboratorio
```

Para guardar además el resumen en un archivo:

```powershell
python src/agente/medir.py "Tapa 4Libros Video1.mp4" --json resultado.json
```

### Medir los 61 videos de una vez

Tarda unos 5 minutos. Hay que correrlo **antes de usar el Chat IA**, porque el
chat lee estos resultados en vez de medir en vivo.

```powershell
python src/agente/lote.py
```

Deja tres archivos en `resultados\`:

- `corridas.json` — una fila por video
- `global.json` — el promedio por objeto y condición, con la dispersión entre
  repeticiones y el **μ dinámico global por regresión sobre los ángulos**
- `regresion_mu.png` — el gráfico de $g\sin\theta - a$ contra $g\cos\theta$ con
  la recta ajustada por material y barras de error

Para generar la versión con los ángulos del Grupo 3:

```powershell
python src/agente/lote.py --angulos laboratorio
```

> **Importante:** la fuente de ángulos que elegís acá se usa tanto para cada
> video como para el promedio. No se pueden mezclar, justamente para que el
> promedio no contradiga a las filas de las que salió.

### Ver los ángulos que midió el agente

Los ángulos medidos en video ya vienen calculados en el repositorio, así que
nadie tiene que esperar. Para verlos:

```powershell
python src/agente/angulos_agente.py --ver
```

Para comparar esos ángulos contra los que midió el Grupo 3 con la regla:

```powershell
python src/agente/angulos_agente.py --validar
```

Solo si cambian los videos hace falta recalcularlos (tarda varios minutos):

```powershell
python src/agente/angulos_agente.py
```

Y si querés solo una parte:

```powershell
python src/agente/angulos_agente.py --solo-libros
```

```powershell
python src/agente/angulos_agente.py --solo-criticos
```

### Revisar los videos

Comprueba que los 61 videos estén bien y, sobre todo, que los 120 cuadros por
segundo sean **reales**. Tarda alrededor de un minuto.

```powershell
python src/agente/inventario.py
```

Deja `datos\inventario.csv` (se abre con Excel) y `datos\inventario.json`.

> **Por qué importa:** los celulares a veces graban a velocidad variable y
> declaran un número fijo. Si eso pasara, todo el eje de tiempos quedaría
> deformado y los gráficos **igual se verían bien**. Ya está verificado: los 61
> videos son constantes a 120 cuadros por segundo.

### Ver los datos del laboratorio

```powershell
python src/agente/referencia.py
```

### Correr los tests

Comprueba que todo el programa siga funcionando. Tarda cerca de un minuto.

```powershell
python -m pytest
```

Tiene que terminar con `passed` y ningún `failed`. Más detalle en
[docs/tests.md](docs/tests.md).

---

## 6. Cómo leer el resultado

La salida viene en cuatro bloques. Esta es una corrida real.

### CALIBRACION — cuánto mide un centímetro

```
CALIBRACION
  eje de la rampa   = 31.14 grados
  papel rosa        = 203.4 px para 7.5 cm
  escala            = 27.13+/-0.54 px/cm
  control con rampa = 16.84 px/cm (discrepancia +61.0%, cota inferior)
  angulo en imagen  = 31.14 grados vs 32.60 de referencia (-1.46)
```

El **papel rosa** es el único objeto de tamaño conocido en el cuadro: de ahí
sale la escala, y la escala multiplica todas las distancias.

El **eje de la rampa** es hacia dónde apunta la rampa en la imagen. Sirve para
convertir el movimiento en dos dimensiones a una sola coordenada a lo largo del
plano. **No** es el ángulo que se usa en la física: ese aparece en el bloque
`FISICA`.

El **control con rampa** es un chequeo grueso: mide los 42 cm de la tabla y
compara. Da bajo a propósito, porque los extremos de la tabla quedan tapados.

### SEGUIMIENTO — si encontró al objeto

```
SEGUIMIENTO (centro de masa de la silueta)
  cobertura         = 100% (120/120)
  sigma de posicion = 0.28 px = 0.10 mm (medido con el cuerpo quieto)
  ventana util      = cuadros 26-94 (69 puntos, 0.57 s)
  fin de la ventana = no se despega del eje
  recorrido         = 23.6 cm
```

**Cobertura** es en cuántos cuadros encontró el objeto. Si baja del 50 %, el
comando se detiene.

**Ventana útil** es el tramo que de verdad entra al cálculo. Se recortan dos
cosas que no son deslizamiento: el principio, donde la mano todavía sostiene el
cuerpo, y el final, donde el cuerpo deja la rampa y cae.

Si aparece `[!] ventana corta`, el número salió pero con poco margen: el tramo
medido es demasiado breve y el error crece rápido.

### CINEMATICA — la aceleración

```
CINEMATICA
  a (ajuste)        = 1.163+/-0.031 m/s^2
     del ajuste 0.020 + de la escala 0.023
  v inicial         = 0.096+/-0.006 m/s
  residuo RMS       = 2.01 mm   max 5.49 mm
  chi2 reducido     = 402.33
  a por diferencias = 1.326 m/s^2 (mediana, filtrada)
```

**Este es el número principal.** Sale de ajustar una parábola a la posición, no
de derivar dos veces: derivar amplifica el ruido y a 120 cuadros por segundo la
aceleración derivada queda tapada por él.

El error tiene **dos partes que se informan por separado**: cuánto dispersan los
puntos alrededor de la parábola, y cuánta incerteza tiene la escala del papel.

> **El `chi2 reducido` alto es un problema conocido, no un error del programa.**
> Significa que el margen de error de la posición, medido con el cuerpo quieto,
> subestima el ruido real cuando el cuerpo se mueve rápido (la mancha se
> desenfoca y cambia de forma). Está explicado en
> [hallazgos.md](hallazgos.md) y en [correcciones.md](correcciones.md) §7.

### FISICA — el coeficiente de rozamiento

```
FISICA
  angulo del plano de: agente: canto de la rampa en este video
  mu estatico de:      agente: angulo critico, corrimiento (> 0.3 cm)
  angulo del plano     = 32.60 +/- 0.42 grados
  a medida             = 1.163+/-0.031 m/s^2
  g sen@ (sin rozam.)  = 5.285+/-0.061 m/s^2

  DESLIZAMIENTO  (a = g (sen@ - mu cos@)):
    mu_dinamico        = 0.4987+/-0.0104
    mu_estatico (ref.) = 0.2237+/-0.0061   (debe cumplirse mu_d < mu_e)

  VEREDICTO: deslizamiento descartado
```

Primero dice **de dónde salieron** el ángulo y el μ estático, que es lo que hace
el resultado auditable.

Después despeja μ de la aceleración medida con el modelo de deslizamiento:

- **Desliza:** `a = g·(sen θ − μ·cos θ)`  →  `μ_d = (g·sen θ − a) / (g·cos θ)`

Y si ese μ dinámico sale **mayor** que el μ estático, el veredicto lo denuncia —
el rozamiento al moverse no puede ser mayor que el que había que vencer para
arrancar.

> **¿Y la rodadura?** La consigna pedía verificar si el cuerpo desliza o rueda.
> Está verificado: **desliza**. Rodando sin deslizar la aceleración sería
> `a = g·sen θ / (1 + I/mR²)`, que incluso en el caso más lento posible (un aro,
> `g·sen θ / 2`) da **más** que la aceleración medida, y además el síntoma
> `μ_d > μ_e` aparece igual en el jabón y la esponja, que son prismas. Por eso el
> modelo de rodadura ya no está en el código: está la evidencia que lo descarta,
> en [hallazgos.md](hallazgos.md) §4 y en `tests/test_fisica.py`.

---

## 7. Si algo sale mal

| Lo que dice la pantalla | Qué pasó y cómo se arregla |
|---|---|
| `ModuleNotFoundError` o `No module named ...` | Falta activar el entorno. Corré `.venv\Scripts\activate` y fijate que la línea empiece con `(.venv)`. |
| `python: command not found` o no reconoce `python` | Python no está instalado, o se instaló sin tildar *"Add Python to PATH"*. Reinstalalo desde python.org. |
| `No existe la carpeta: ...` | No encontró los videos. Ver [§3](#3-dónde-poner-los-videos). |
| `No existe: <ruta>` | El nombre del video está mal escrito. Las mayúsculas y los espacios cuentan, y el nombre va entre comillas. |
| `Nombre no interpretable: ...` | El archivo no sigue el formato de nombres. Ver [§3](#3-dónde-poner-los-videos). |
| `No se encontro el papel rosa de calibracion` | Le pasaste un video de **ángulo crítico** a `medir.py`. En esos la rampa arranca casi horizontal y el papel queda fuera del recorte. Esos videos se miden con `angulos_agente.py`. |
| `Cobertura del tracker demasiado baja (NN%)` | El color configurado no logró separar al objeto del fondo en al menos la mitad de los cuadros. |
| `El objeto seguido se movio N cm en todo el video` | El programa siguió algo **quieto del fondo** (la pared, la regla de madera) en vez del objeto. Es una protección a propósito: la cobertura puede dar 100 % siguiendo al fondo, así que no alcanza para confiar. |
| `Falta datos/...json` | Falta un archivo de datos. Si es `angulos.json`, corré `python src/agente/angulos_agente.py`. |
| El chat dice que falta correr `lote.py` | Es correcto: el chat no mide en vivo. Corré `python src/agente/lote.py` primero. |

En la ventana estos errores salen en un cartel y no cierran la aplicación.

---

## 8. Dónde se cambia cada cosa

El proyecto está armado para que **los datos del experimento se editen en
archivos de datos, no en el código**. Si algo se recalibra, se toca un `.json` y
se vuelve a correr.

| Qué querés cambiar | Dónde |
|---|---|
| Medidas del laboratorio: alturas, masas, hipotenusa, fps, largo del papel | [`datos/referencia/laboratorio.json`](datos/referencia/laboratorio.json) — **el único lugar**. Los ángulos se *derivan* de las alturas, no se escriben. |
| Rangos de color de cada objeto | [`datos/referencia/hsv_grupo3.json`](datos/referencia/hsv_grupo3.json) — tanto los de seguimiento como los de ángulo crítico. |
| Ángulos medidos por el agente | [`datos/agente/angulos.json`](datos/agente/angulos.json) — generado por `angulos_agente.py`. **No editar a mano:** volver a correr el script. |
| Umbrales de calidad (cuántos puntos y cuántos cm hacen falta) | [`src/agente/calidad.py`](src/agente/calidad.py) — con la justificación de cada valor. |
| Gravedad y modelos físicos | [`src/agente/fisica.py`](src/agente/fisica.py) — el único módulo con física. |
| Rutas de archivos y carpetas | [`src/agente/rutas.py`](src/agente/rutas.py) |
| Dónde se buscan los videos | `CARPETAS_POSIBLES` en [`src/agente/inventario.py`](src/agente/inventario.py) |
| Fuente de ángulos por defecto | `FUENTE_ANGULOS_DEFAULT` en [`src/agente/medir.py`](src/agente/medir.py), o `--angulos` en cada comando |

---

## 9. Estado actual

**Lo que funciona de punta a punta:**

- Seguimiento de los tres objetos (tapa, esponja, jabón) en los 45 videos con
  libros.
- Ángulos medidos por el agente: los 45 videos con libros y los 16 de ángulo
  crítico, cacheados, con selector `agente` / `laboratorio` en la consola y en
  la ventana.
- Exportación automática de la serie temporal de cada corrida a
  `resultados/series/*.csv`.
- Inventario de los 61 videos, con los 120 cuadros por segundo confirmados.

**Lo que queda pendiente:**

- **2 libros:** los objetos casi no aceleran (esponja y jabón quedan en
  0,01–0,03 m/s²) y la dispersión entre repeticiones es grande.
- **Regresión global de μ dinámico** sobre los tres ángulos, y comparación
  formal contra los datos de Tracker del Grupo 3.
- **Videos en superficie horizontal**, que pide la consigna y todavía no se
  filmaron.
- **Medir el margen de error de la posición en función de la velocidad**, no
  solo con el cuerpo quieto. Es el pendiente más importante: ver
  [hallazgos.md](hallazgos.md).

Los números actualizados están en [hallazgos.md](hallazgos.md).
