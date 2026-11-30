# Correcciones al código del agente

**Fecha:** 30/11/2026 · **Comisión 14** · Proyecto Fuerza de Rozamiento

Este documento explica **qué se corrigió y por qué importa físicamente**. No es
un changelog: cada entrada dice qué error permitía el código viejo, qué número
del informe podía salir mal por eso, y cómo quedó.

Las correcciones salieron de revisar el proyecto después de integrar dos ramas
que se habían desarrollado en paralelo (`rama-lucho`, con la capa de IA y el
refactor de seguimiento, y `angulo-critico`, con los ángulos medidos en video).
El merge expuso los problemas: los dos lados habían construido su propia copia
de las mismas cosas.

**Ninguna corrección cambió un resultado físico.** Se verificó corriendo el
pipeline completo antes y después: las aceleraciones, los ángulos y los μ son
los mismos. Lo que cambió es que ahora hay **un solo lugar** donde vive cada
número y cada fórmula, así que no pueden separarse sin que nadie se entere.

---

## Resumen

| # | Corrección | Riesgo físico que elimina |
|---|---|---|
| 1 | `g` y las fórmulas estaban implementadas 3 veces | Dos partes del informe contestando μ distintos |
| 2 | El agregado del lote usaba otro θ que sus propias filas | `global.json` contradiciendo a `corridas.json` |
| 3 | El fps estaba hardcodeado en 2 lugares | Error del 1 % en fps → 2 % en la aceleración |
| 4 | El largo del patrón estaba duplicado y la pantalla lo mentía | Escala px/cm mal, y el informe mostrando el valor viejo |
| 5 | Los umbrales de calidad parecían contradecirse | "Confiable" significando dos cosas distintas |
| 6 | Los rangos de color estaban hardcodeados de nuevo | Recalibrar el color requería editar Python |
| 7 | El error del ajuste no sale del σ declarado | Barras de error 20 veces más chicas de lo honesto |
| 8 | 3 GB de dependencias muertas, exigidas por un test | Nada físico: costo de entrada al proyecto |
| 9 | `analizar_corrida` crecía por la firma | Nada físico: era la causa mecánica de los conflictos |

---

## 1. La física estaba implementada tres veces

### Qué pasaba

El valor de la gravedad aparecía en tres archivos:

- `src/agente/fisica.py` — `G = 9.81`
- `src/agente/lote.py` — `g = 9.81`, dentro de una función
- `src/agente/llm/herramientas.py` — `G = 9.81`

Y no era solo la constante. `lote.py` **volvía a despejar** el coeficiente
dinámico a mano:

```python
mu = (g * umath.sin(theta) - a) / (g * umath.cos(theta))
```

que es exactamente `fisica.mu_dinamico()`. Y `herramientas.py` tenía su propia
tabla de momentos de inercia:

```python
("aro o cilindro hueco (I = mR^2)", 1.0),
("disco o cilindro macizo (I = mR^2/2)", 0.5),
("esfera maciza (I = 2mR^2/5)", 0.4),
```

duplicando `fisica.INERCIAS`.

### Por qué importa físicamente

El despeje de μ sale del sistema del cuerpo libre sobre el plano inclinado. Con
el eje x a lo largo del plano (positivo pendiente abajo) y el y perpendicular:

$$\hat{y}:\quad N - mg\cos\theta = 0 \;\Rightarrow\; N = mg\cos\theta$$
$$\hat{x}:\quad mg\sin\theta - f = ma \;\Rightarrow\; f = m(g\sin\theta - a)$$

y como $f = \mu_d N$ para deslizamiento,

$$\mu_d = \frac{f}{N} = \frac{g\sin\theta - a}{g\cos\theta}$$

Es una fórmula sola. Tenerla escrita en dos lugares no es redundancia inofensiva:
es la posibilidad de que **el visor y el chat contesten μ distintos para la misma
corrida**. Si alguien corrige un signo, ajusta `g` al valor local de La Plata, o
cambia la convención de ejes en `fisica.py`, la copia de `lote.py` queda vieja y
sigue produciendo números que parecen correctos. No hay ningún test que pueda
atrapar eso, porque ambas copias son internamente consistentes.

Lo mismo con las inercias. La hipótesis de rodadura sin deslizamiento da

$$a = \frac{g\sin\theta}{1 + I/mR^2}$$

y el factor $I/mR^2$ vale 1 para un aro, 1/2 para un cilindro macizo y 2/5 para
una esfera. Son constantes de la geometría del cuerpo, no parámetros ajustables.
Tener la tabla dos veces permite que el chat conteste "compatible con rodadura"
mientras el visor dice lo contrario.

### Cómo quedó

`fisica.py` es el **único** módulo del proyecto que contiene modelos físicos.
`lote.py` y `herramientas.py` ahora lo importan en vez de reescribirlo:

```python
mu = fisica.mu_dinamico(a, theta)
```

En un primer paso la tabla de inercias se consolidó en `fisica.INERCIAS`, y se
agregó `factor_inercia_si_rodara()` para despejar qué $I/mR^2$ haría falta para
explicar la $a$ medida, como control de plausibilidad.

**Eso quedó superado por una decisión posterior del grupo:** el modelo de
rodadura se eliminó entero de `fisica.py`. La verificación que pedía la consigna
("verificar si el cuerpo desliza o rueda") ya se hizo con los tres objetos y
cerró en **desliza**, con tres argumentos independientes documentados en
`hallazgos.md` §4:

- La rodadura predice **más** aceleración que la medida. El caso más lento de
  cualquier sólido rígido es el aro ($I = mR^2$), que da $a = g\sin\theta/2$:
  para la tapa son 2,77 m/s² a 4 libros y 2,04 a 3 libros, contra 2,29 y 1,28
  medidos. Ninguna geometría llega tan lento.
- El factor $1 + I/mR^2$ que haría falta para cerrarla **no es constante entre
  ángulos**, y tendría que serlo: es geometría del cuerpo, no un parámetro
  ajustable.
- La anomalía que había disparado la sospecha ($\mu_d > \mu_e$) aparece también
  en el jabón y la esponja, que son prismas y no ruedan. O sea que el síntoma
  **no distingue rodadura**: su causa está en el ensayo manual de ángulo
  crítico, en el ángulo de 4 libros del Grupo 3 y en la escala px/cm.

Así que hoy `fisica.py` modela solo deslizamiento, y el control que queda no es
"desliza o rueda" sino la desigualdad entre coeficientes: si el μ_d despejado de
la cinemática sale mayor que el μ_e del ángulo crítico, el deslizamiento puro no
cierra y se denuncia. `test_fisica.py` tiene una guarda explícita contra
reintroducir el modelo de rodadura.

Vale aclarar que esto **no invalida la corrección de esta sección**: el problema
era que la misma física estuviera escrita en tres lugares, y eliminar un modelo
solo tiene sentido si antes se sabe que vive en uno. El orden correcto fue
consolidar primero y decidir después.

---

## 2. El agregado del lote contradecía a sus propias filas

### Qué pasaba

Este lo introdujo el merge, y es el más grave de la lista porque producía
**números inconsistentes en el entregable**, no solo código feo.

`lote.py` mide los 61 videos y escribe dos archivos: `corridas.json` (una fila
por video) y `global.json` (el agregado por objeto y condición). Después del
merge:

- `medir_todo()` llamaba `analizar_corrida(ruta)` sin argumentos, y el default
  pasó a ser `fuente_angulos="agente"`. Cada fila de `corridas.json` salía con
  `fuente_theta="agente"` y el θ medido en video.
- `agregar()` recalculaba μ con `ref.angulo_rad(clave_ang)`, que son los ángulos
  **del laboratorio**.

O sea: `global.json` reportaba μ calculado con el θ de la regla, al lado de
filas que decían que el θ usado era el del agente.

### Por qué importa físicamente

La diferencia entre las dos fuentes no es despreciable. Para 4 libros:

- Laboratorio: $\theta = \arcsin(23{,}7/42) = 34{,}35°$
- Agente: $\theta = 32{,}57°$ medido sobre el canto de la rampa

Esos 1,8° se propagan a μ con una sensibilidad que vale calcular. Derivando
$\mu_d = (g\sin\theta - a)/(g\cos\theta) = \tan\theta - a/(g\cos\theta)$:

$$\frac{\partial \mu_d}{\partial \theta} = \sec^2\theta - \frac{a\tan\theta}{g\cos\theta}$$

Con $\theta = 34{,}35°$ y $a = 2{,}287$ m/s² eso da $1{,}274$ por radián, o sea
**0,0222 por grado**. Los 1,8° de diferencia entre las dos fuentes mueven μ en
0,040 — y el cálculo exacto lo confirma:

| θ usado | μ_d resultante |
|---|---|
| Laboratorio, 34,35° | 0,4011 |
| Agente, 32,57° | 0,3620 |
| **Diferencia** | **0,039** |

Contra una incerteza reportada de **±0,025** para ese μ. O sea: la discrepancia
entre las dos fuentes de θ era **1,6 veces mayor que la propia barra de error
del resultado**.

Un informe con `global.json` y `corridas.json` lado a lado habría sido
internamente contradictorio, y la contradicción habría sido más grande que la
precisión declarada. (El 0,4011 de la tabla de arriba es exactamente el valor
que figura en la columna "μ_d (áng. lab)" de `hallazgos.md` para la tapa a 4
libros, lo que confirma que el agregado estaba usando esa fuente.)

Peor: es exactamente el tipo de error que **no se nota**. Los dos números son
plausibles, las dos fuentes son legítimas, y nada falla.

### Cómo quedó

`agregar()` recibe `fuente_angulos` y lo usa para pedir el θ por la misma
función que usan las filas (`medir.angulos_para`). `main()` pasa la misma
fuente a las dos etapas, y `global.json` ahora registra cuál se usó:

```python
filas = medir_todo(args.carpeta, fuente_angulos=args.angulos)
glob  = agregar(filas, fuente_angulos=args.angulos)
```

Se agregó un test que lo fija (`test_el_angulo_del_agregado_es_el_de_la_fuente_pedida`):
comprueba que las dos fuentes dan ángulos distintos y que cada agregado declara
de dónde salió el suyo. Y `lote.py` ganó `--angulos`, para poder generar las dos
columnas de la tabla de `hallazgos.md` sin editar código.

### El arreglo tenía a su vez un error, que la verificación encontró

Vale contarlo porque es el mismo tipo de error una capa más abajo, y es
específicamente físico.

La primera versión del arreglo pedía el θ del grupo así:

```python
theta, fuente_theta, _, _ = angulos_para(
    ref, buenas[0]["archivo"], objeto, condicion, fuente_angulos
)
```

o sea, el θ de **la primera corrida confiable** del grupo, con el razonamiento de
que "las filas de un grupo comparten objeto y condición". Eso es cierto para la
fuente `laboratorio`, donde todas las corridas de una condición comparten el
ángulo derivado de la altura de los libros. Pero es **falso para la fuente
`agente`**, que mide θ en cada video. Los valores reales de tapa a 4 libros:

```
31,70°   32,68°   32,82°   33,23°   33,28°
```

Un rango de 1,6°. A 0,0222 por grado, elegir una corrida u otra como "el ángulo
del grupo" corre el μ del grupo hasta **0,035** — otra vez del orden de su propia
barra de error.

Y conceptualmente está mal aunque los números fueran parecidos: la aceleración
que reporta el agregado es un **promedio sobre repeticiones**, así que el θ que
le corresponde es el promedio de esas mismas repeticiones, con su dispersión como
incerteza. No el de un miembro arbitrario del conjunto.

`angulos_agente.py` ya guardaba ese promedio por condición (es lo que muestra
`--ver`: `4libros 32.57 +/- 0.42 (15 videos)`), pero no había forma de pedirlo:
`angulo_rad(archivo, condicion)` siempre devuelve el del video. Se agregó
`angulo_condicion_rad()`, y `angulos_para()` acepta `archivo=None` para pedir el
promedio. El test
`test_el_angulo_del_agregado_es_el_promedio_no_el_de_una_corrida` lo fija, y
además comprueba que la descripción lo diga ("promedio de los 15 videos" y no
"en este video").

### Un efecto lateral que conviene tener presente

El control `_chequear_angulo()` de `medir.py` compara el ángulo del papel rosa en
la imagen (por PCA de la mancha) contra el θ que se usa para la física. Como
ahora ese θ depende de `--angulos`, **el control cambia de significado** según
la fuente:

```
--angulos laboratorio:  31,14° en imagen  vs  34,35° de referencia  (−3,21°)
--angulos agente:       31,14° en imagen  vs  32,60° de referencia  (−1,46°)
```

Con `laboratorio` es lo que era: un control de la imagen contra la medición de
la regla. Con `agente` las dos cantidades salen de la imagen (una del papel
rosa, la otra del canto de madera), así que ya no controla contra el
laboratorio, sino la **consistencia interna entre dos rasgos distintos del mismo
cuadro**.

Las dos versiones son útiles, pero son preguntas distintas. Y de paso el número
es informativo: la discrepancia baja de 3,2° a 1,5°, o sea que el eje del papel
coincide bastante mejor con el canto de la rampa que con el ángulo derivado de
la altura de los libros. Es evidencia independiente, por un camino que no
comparte nada con el de `angulos_agente.py`, de que el θ del agente describe
mejor lo que hay en el video.

---

## 3. El framerate estaba hardcodeado en dos lugares

### Qué pasaba

`FPS = 120.0` aparecía en `medir.py` y otra vez en `angulos_agente.py`, mientras
que `datos/referencia/laboratorio.json` ya declaraba `"fps_declarado": 120`.

Y había algo más incómodo: `inventario.py` existe justamente para **verificar**
que el framerate declarado sea real. Lee el timestamp de cada cuadro, calcula el
jitter y marca el video como VFR (framerate variable) si algún cuadro se aparta
más del 5 %. Su propio comentario dice *"VFR: no usar t = frame/fps"*. Pero nada
conectaba esa verificación con el módulo que efectivamente hace
`t = frames / FPS`.

### Por qué importa físicamente

El fps entra **al cuadrado** en la aceleración, y conviene ver por qué. El
ajuste es sobre $s(t)$ con $t_k = k/\text{fps}$. Si el fps real es
$\text{fps}(1+\varepsilon)$ y usamos el nominal, todos los tiempos quedan
escalados por $(1+\varepsilon)$:

$$s = \tfrac{1}{2} a t^2 \;\Rightarrow\; a_{\text{medida}} = a_{\text{real}}(1+\varepsilon)^2 \approx a_{\text{real}}(1 + 2\varepsilon)$$

Un error del 1 % en el framerate es un **2 % en la aceleración**, que para la
tapa a 4 libros ($a = 2{,}287 \pm 0{,}204$ m/s², o 9 %) es un cuarto de la
incerteza total. Si el celular hubiera grabado a 118 fps nominales 120, el sesgo
sería del 3,4 %, sistemático en todas las corridas y en la misma dirección: no
se promedia, se arrastra al μ final.

Y es un error invisible: los gráficos salen igual de lindos, el ajuste cierra
igual de bien, el χ² no cambia. Solo el eje temporal está estirado.

### Cómo quedó

```python
FPS = float(cargar_referencia().fps_declarado)
```

El número vive en `laboratorio.json` y los dos módulos lo leen de ahí.

**Hay que decir honestamente que esto no corrigió ningún número.** Se midió el
fps real de los videos con `inventario.sondear()` y dan 120,0 exactos, con
jitter 0,0 y CFR (framerate constante) en todos los casos. Así que el 120
hardcodeado era correcto. La corrección es de mantenibilidad: si el próximo
grupo filma a 60 fps, hay un solo lugar que editar, y es un archivo de datos, no
código.

---

## 4. El largo del patrón de calibración, duplicado y mal informado

### Qué pasaba

Dos cosas distintas, las dos sobre el mismo número.

**(a) El valor duplicado.** `calibracion.py` tiene un comentario que dice
explícitamente que se sacó el `7.5` hardcodeado para leerlo de
`laboratorio.json`, *"o sea el mismo número en dos lugares que podían separarse
sin que nada avisara"*. Después, la rama de ángulo crítico agregó en
`angulos_agente.py`:

```python
LARGO_PAPEL_CM = 7.5
```

reintroduciendo exactamente lo que la otra rama había eliminado.

**(b) La pantalla mentía.** `medir.py` y `visor.py` imprimían el literal:

```python
f"  papel rosa        = {cal.largo_papel_px:.1f} px para 7.5 cm"
```

El `7.5` del texto era una constante del código, mientras el número con el que
se dividía venía del JSON. Si alguien recalibraba el patrón a 7,4 cm, el cálculo
usaba 7,4 y la pantalla seguía informando 7,5.

### Por qué importa físicamente

El papel rosa es **la única referencia de longitud en cuadro**. De él sale

$$\text{px/cm} = \frac{L_{\text{papel}}^{\text{px}}}{L_{\text{papel}}^{\text{cm}}}$$

y esa escala multiplica todas las posiciones. Como la aceleración es lineal en
la escala:

$$a \;[\text{m/s}^2] = \frac{a \;[\text{px/s}^2]}{100 \cdot \text{px/cm}}$$

un error relativo en el largo del patrón se traslada **uno a uno** a la
aceleración y de ahí a μ. El patrón está declarado como $7{,}5 \pm 0{,}1$ cm,
o sea 1,3 % de incerteza, que ya es una contribución real: en el informe de
`medir.py` se ve desglosado como *"del ajuste 0.020 + de la escala 0.023"* — la
escala aporta más que el ajuste.

Por eso el caso (b) es el peligroso de los dos. Un desacuerdo entre el valor
usado y el valor informado hace que el informe sea **no auditable**: el profesor
ve "7,5 cm", recalcula a mano y obtiene otro número que el del programa, sin que
haya forma de saber de dónde salió la diferencia.

### Cómo quedó

`angulos_agente.py` lee el patrón y el fps de `laboratorio.json`:

```python
_REF = cargar_referencia()
FPS = float(_REF.fps_declarado)
LARGO_PAPEL_CM = _REF.patron_cm.n
```

Y la pantalla informa el valor real:

```python
patron = cargar_referencia().patron_cm
f"  papel rosa        = {cal.largo_papel_px:.1f} px para {patron.n:g} cm"
```

---

## 5. Los umbrales de calidad parecían contradecirse

### Qué pasaba

Había seis umbrales repartidos en cuatro archivos, y dos pares compartían
nombre con **valores distintos**:

| Constante | Archivo | Valor |
|---|---|---|
| `MIN_RECORRIDO_CM` | `lote.py` | 3,0 cm |
| `MIN_RECORRIDO_CM` | `visor.py` | 10,0 cm |
| `MIN_RECORRIDO_TOTAL_CM` | `medir.py` | 5,0 cm |
| `MIN_PUNTOS` | `lote.py` | 15 |
| `MIN_PUNTOS_VENTANA` | `tracking.py` | 15 |
| `MIN_PUNTOS_CONFIABLE` | `visor.py` | 25 |

Leído así parece un bug: la misma constante valiendo 3 en un archivo y 10 en
otro significaría que "confiable" quiere decir cosas distintas en el reporte del
lote y en el visor, para el mismo video.

**Hay que decir que no era un bug.** Al revisarlo contra la nota al pie de la
tabla de `hallazgos.md` quedó claro que son **dos niveles intencionales**: 15
puntos / 3 cm es el descarte duro, y 25 puntos / 10 cm es la marca amarilla de
"ventana corta" que aparece en la columna *Cortas* de esa tabla. El problema era
que los nombres los hacían parecer lo mismo.

### Por qué importa físicamente

Los dos niveles tienen una justificación cuantitativa que vale escribir, porque
es la que decide qué corridas entran al promedio.

**Por los puntos.** La aceleración sale del ajuste
$s(t) = s_0 + v_0 t + \tfrac{1}{2} a t^2$. Para $N$ puntos igualmente espaciados
sobre un intervalo $T$, la incerteza del coeficiente cuadrático escala como

$$\sigma_a \sim \frac{\sigma_s}{\sqrt{N}\, T^2}$$

El brazo temporal entra **al cuadrado**: no alcanza con tener muchos puntos, hay
que tenerlos repartidos sobre un intervalo largo. Y a 120 fps los dos no son
independientes ($T = N/\text{fps}$), así que en términos de $N$ solo:

$$\sigma_a \sim \frac{\sigma_s \cdot \text{fps}^2}{N^{5/2}}$$

El factor exacto se puede calcular sin ruido, invirtiendo la matriz normal del
ajuste $(X^\top X)^{-1}$ con $t_k = k/120$:

| $N$ | $T$ [s] | $\sigma_a/\sigma_s$ | $\sigma_a$ con $\sigma_s = 0{,}4$ mm |
|---:|---:|---:|---:|
| 15 | 0,125 | 390,6 | 0,156 m/s² |
| 25 | 0,208 | 114,4 | 0,046 m/s² |
| 50 | 0,417 | 21,0 | 0,008 m/s² |
| 69 | 0,575 | 9,5 | 0,004 m/s² |

Bajar de 25 a 15 puntos empeora la incerteza **3,4 veces**. El exponente medido
así es 2,44, cerca del 2,5 del estimado (la diferencia es la corrección por $N$
finito). Y sobre aceleraciones del orden de 1 m/s², una corrida de 15 puntos
tiene $\sigma_a = 0{,}16$ m/s², que es un 16 % — comparable a la dispersión
entre repeticiones, que es la incerteza que de verdad reportamos.

**Por el recorrido.** Es el mismo argumento visto en el espacio. Lo que
distingue un movimiento acelerado de uno uniforme es cuánto se **aparta** $s(t)$
de una recta. Para un cuerpo que arranca del reposo y recorre $L$ en un tiempo
$T$, la separación máxima respecto de la cuerda (la sagita del tramo parabólico)
vale

$$\text{sagita} = \frac{aT^2}{8} = \frac{L}{4}$$

Con $L = 3$ cm la sagita es 7,5 mm, contra un residuo RMS medido de ~2 mm: la
señal de curvatura apenas cuadruplica al ruido. Con $L = 10$ cm la sagita es
25 mm y la relación sube a ~12. De ahí los dos valores: con 3 cm el ajuste
todavía *existe*, con 10 cm además es *confiable*.

Y hay un tercer umbral que es otra cosa y conviene no mezclar:
`MIN_RECORRIDO_TOTAL_CM = 5,0` en `medir.py` no mide calidad del ajuste, mide
**si el tracker siguió al cuerpo o al fondo**. El recorrido en todo el video, no
en la ventana útil. Un objeto quieto del fondo recorre 1 o 2 cm de ruido de
centroide; el cuerpo recorre 25 a 37 cm.

### Cómo quedó

Un módulo nuevo, `src/agente/calidad.py`, con los dos niveles nombrados por lo
que son y la derivación de arriba en el docstring:

```python
MIN_PUNTOS_AJUSTE       = 15     # nivel 1: descarte duro
MIN_RECORRIDO_AJUSTE_CM = 3.0
MIN_COBERTURA           = 0.9

MIN_PUNTOS_HOLGADO       = 25    # nivel 2: aviso de ventana corta
MIN_RECORRIDO_HOLGADO_CM = 10.0
```

`lote.py` y `visor.py` llaman a `calidad.descartar()` y `calidad.ventana_corta()`
en vez de tener cada uno su copia, y `tracking.MIN_PUNTOS_VENTANA` ahora se
define *como* `MIN_PUNTOS_AJUSTE`, haciendo explícito que el piso del recorte de
ventana es el mismo número con el que después se descartaría la corrida.

Se agregó al informe de texto el aviso de ventana corta, que antes solo existía
como color amarillo en el visor: la línea de comandos no lo decía.

Y el test de los umbrales ahora verifica además que estén **ordenados** — que el
nivel de aviso no sea más permisivo que el de descarte, porque entonces habría
corridas descartadas sin haber sido avisadas nunca.

---

## 6. Los rangos de color, hardcodeados otra vez

### Qué pasaba

El proyecto tiene una regla declarada en `datos/referencia/hsv_grupo3.json`:

> Los rangos de color son DATO del laboratorio, no una constante del código: se
> cargan desde acá para que recalibrar sea editar este archivo y volver a correr
> el lote, sin tocar Python.

`angulos_agente.py` llegó con sus rangos escritos en Python:

```python
MADERA_MIN, MADERA_MAX = (5, 110, 60), (20, 255, 112)
ROSA_MIN, ROSA_MAX = (150, 80, 100), (179, 255, 255)
OBJETOS_HSV = {
    "tapa": ((98, 180, 90), (118, 255, 255)),
    ...
}
```

### Por qué importa físicamente

El rango HSV **es el instrumento de medición**. No es un detalle de
implementación: define qué píxeles se consideran "el objeto", y de ahí sale el
centroide, y de ahí $s(t)$, y de ahí $a$. Dos rangos distintos sobre el mismo
video dan trayectorias distintas.

Y en este proyecto eso ya pasó, documentado en `hallazgos.md`: el rango del
jabón también matchea la regla de madera y la pared, y corrido sobre un video de
la tapa da **100 % de cobertura siguiendo un objeto quieto del fondo**. La
cobertura alta no prueba que se esté siguiendo el objeto correcto. Por eso
recalibrar tiene que ser trazable: hay que poder ver en el historial qué rango
produjo qué número.

Con los rangos en código, "recalibramos el color" y "cambiamos el programa" son
el mismo commit, y no se puede reproducir una medición vieja sin volver atrás el
código entero.

### Un detalle que no había que "arreglar"

Al mover los rangos descubrí que los de `angulos_agente.py` **no coinciden** con
los del JSON para tapa y esponja:

| Objeto | Seguimiento (JSON) | Ángulo crítico |
|---|---|---|
| tapa | H 94–119 | H 98–118 |
| esponja | H 4–148 | H 17–30 |
| jabón | H 14–21 | H 14–21 |

La tentación era unificarlos. **Hubiera sido un error.** Son dos mediciones
distintas sobre dos escenas distintas: en los videos de ángulo crítico la rampa
se levanta a mano, cambia la iluminación y el objeto está casi quieto (no hay
desenfoque de movimiento que ensanche el tono). Y el caso de la esponja es el
más claro: el rango de seguimiento (H 4–148, casi toda la rueda de tonos) es el
que entregó el Grupo 3 y está marcado como degenerado, con
`verificar_perfiles()` denunciándolo en cada corrida; el de ángulo crítico
(H 17–30) es sano porque lo medimos nosotros. Forzarlos a ser iguales habría
roto la medición de ángulo crítico o borrado la evidencia de que el dato del
Grupo 3 tiene un problema.

### Cómo quedó

Los cinco rangos pasaron al JSON con `uso: "angulo_critico"`, y el archivo tiene
una nota nueva (`_fuente_angulo_critico`) que dice que **no** son del Grupo 3,
que los medimos nosotros, y que el desacuerdo con los de seguimiento es correcto
y por qué. `angulos_agente.py` los pide por `tracking.perfil()`.

Se verificó que los nueve perfiles cargan con los mismos valores que antes, y
que `verificar_perfiles()` sigue reportando exactamente los dos problemas que
reportaba (la saturación permisiva del papel rosa y el tono degenerado de la
esponja), sin falsos positivos nuevos.

---

## 7. El error del ajuste no sale del σ que se le declara

Esto no era un bug: era una trampa sin documentar, y la dejo anotada porque el
próximo que la vea va a querer "arreglarla" y empeorar el resultado.

### Qué pasa

`cinematica.ajustar(t, s, sigma_s)` recibe el σ de posición, pero llama a
`np.polyfit(t0, s, 2, cov=True)` **sin pesos**. Con `cov=True` y sin pesos,
numpy escala la matriz de covarianza por la varianza de los residuos del propio
ajuste. Verificado empíricamente: declarando σ de 0,5 / 2 / 8 mm sobre los
mismos datos, el σ de $a$ **no cambia**; lo que lo mueve es el residuo.

Así que:

- el σ de $a$ que reportamos es **residual**: mide cuánto dispersan los puntos
  alrededor de la parábola, y no depende del `sigma_s` recibido;
- `sigma_s` se usa **solo** para el χ² reducido.

### Por qué está bien así

Son dos preguntas distintas y el informe muestra las dos:

- σ de $a$ responde *"cuánto vale a, y con qué precisión"*.
- χ² reducido responde *"el σ que declaramos para los puntos es creíble?"*.

Y en estas corridas el χ² da ~400, o sea que el residuo real es unas 20 veces el
σ medido con el cuerpo quieto (0,44 mm). La causa está identificada en
`hallazgos.md`: el desenfoque de movimiento corre el centroide, y el área
detectada cae de ~2200 a ~1300 px con correlación −0,65 contra la velocidad. El
σ en reposo **subestima** el ruido en movimiento.

Mientras eso sea cierto, el error residual es el honesto. Si alguien "arregla"
el ajuste pasándole $w = 1/\sigma_s$ para que use el σ declarado, el error de
$a$ se dividiría por $\sqrt{400} = 20$ de golpe: pasaríamos a reportar barras de
error veinte veces más chicas, basadas en un σ que **ya sabemos** que está
subestimado. Sería el error clásico de confundir precisión con exactitud, y en
la dirección peligrosa: hacia la sobreconfianza.

La regla general: pesar un ajuste por el σ declarado solo es legítimo cuando el
χ² reducido da cerca de 1. Si da 400, el σ está mal y el residuo es la mejor
estimación disponible.

### Cómo quedó

Solo documentación: un docstring largo en `cinematica.ajustar()` que explica de
dónde sale cada error, cita la verificación empírica y advierte explícitamente
contra el "arreglo".

---

## 8. Tres gigabytes de dependencias muertas, exigidas por un test

### Qué pasaba

`requirements.txt` era un `pip freeze`: 45 paquetes, entre ellos
`torch==2.14.1`, `torchvision`, `ultralytics`, `ultralytics-platform`,
`ultralytics-thop`, `nvidia-ml-py` y `polars`. Ninguno lo importa el pipeline:
venían de la primera etapa del proyecto, cuando se probó detectar los objetos
con YOLO antes de pasar a umbral de color.

Lo que lo convertía en un problema concreto: `tests/test_entorno.py` los listaba
en un conjunto llamado `NO_SE_IMPORTAN`, descrito como *"dependencias indirectas
que no se importan a mano"*. No lo eran — eran dependencias **directas
abandonadas**. Y el test `test_todo_lo_declarado_se_puede_importar_en_este_interprete`
**falla** si algo declarado no está instalado. O sea que el suite de tests
obligaba a los cinco integrantes a instalar ~3 GB de PyTorch para correr un
pipeline que no usa ni una línea de PyTorch.

Quedaban además tres scripts de esa etapa: `src/main.py`, `src/test_OpenCv.py` y
`src/test_YOLO.py`. Importan `ultralytics`, apuntan a `models/yolo11n.pt` y
`videos/prueba.mp4` (que no existen), y eran la única razón por la que torch
estaba declarado. El prefijo `test_` además engaña: no son tests, y
`testpaths = tests` de `pytest.ini` los excluye en silencio, así que si se
rompían nadie se enteraba.

### Por qué importa

No es física, es costo de entrada. Pero vale decirlo porque afecta la
reproducibilidad, que sí es parte del método: cuanto más pesada y más larga es
la instalación, más probable es que alguien corra el proyecto con "el Python que
tenía" en vez del entorno declarado. Y ese error ya pasó en este proyecto: el
docstring de `test_entorno.py` cuenta que el visor se caía por correr
`python src/agente/visor.py` sin activar el venv.

Hay también una razón metodológica para preferir el umbral de color sobre la red
neuronal, y conviene que quede escrita: el umbral HSV es **determinista y
auditable**. Dado un rango y un cuadro, el conjunto de píxeles está definido y
se puede verificar a mano. Una red da una caja con una confianza y no hay forma
de justificar por qué el centroide quedó donde quedó. Para medir una magnitud
física con incerteza declarada, lo primero es mejor.

### Cómo quedó

`requirements.txt` declara 9 paquetes: los que el código importa. Las
transitivas las resuelve pip. Se mantuvo el pinneado con `==`, que es lo que
hace que los cinco corran lo mismo, y se documentó en el propio archivo qué se
sacó y por qué.

En `test_entorno.py` desapareció `NO_SE_IMPORTAN` entero: ya no hace falta
ninguna lista de excepciones, porque ahora **todo** lo declarado tiene que poder
importarse. El test quedó más fuerte y más corto. Los tres scripts se borraron.

---

## 9. La función que crecía por la firma

### Qué pasaba

Este es el problema mecánico que causó el merge conflictivo, y lo anoto porque
la lección es reutilizable.

Las dos ramas le agregaron un parámetro a `analizar_corrida()` al mismo tiempo:

```python
def analizar_corrida(ruta, objeto_forzado=None)                   # rama-lucho
def analizar_corrida(ruta, fuente_angulos=FUENTE_ANGULOS_DEFAULT) # angulo-critico
```

Git no puede resolver eso: son dos cambios a la misma línea. Y el conflicto no
termina ahí, porque se propaga a los cuatro lugares que llaman a la función
(`medir()`, `lote.py`, `visor.py` dos veces). La resolución a mano que quedó en
el working tree había perdido **los dos** parámetros mientras el cuerpo seguía
usándolos, y compilaba igual.

Lo mismo con `_medir_en_hilo()` en el visor, y lo mismo con las pestañas: una
rama agregó la de Chat IA y la otra una fila de filtros, las dos editando
`_panel_derecho()` y `_panel_izquierdo()`.

### Cómo quedó

Las perillas van en un objeto, no en la firma:

```python
@dataclass(frozen=True)
class Opciones:
    fuente_angulos: str = FUENTE_ANGULOS_DEFAULT
    objeto_forzado: str | None = None

def analizar_corrida(ruta, opciones=None, *, fuente_angulos=None, objeto_forzado=None)
```

Agregar una perilla ahora es agregar un campo al dataclass: no toca la firma ni
a quien ya llamaba. Se dejaron los argumentos por nombre para no romper a los
tests y al código existente.

El visor hace lo mismo: un método `_opciones()` traduce las perillas de la
ventana a un `Opciones`, en un solo lugar, y `_medir_en_hilo(ruta, opciones)`
recibe el objeto. Antes cada botón que dispara una medición leía la perilla por
su cuenta.

Y el informe de texto pasó de ser un bloque de cien líneas a una **lista de
secciones**:

```python
SECCIONES = (_seccion_calibracion, _seccion_seguimiento,
             _seccion_cinematica, _seccion_fisica)
```

Agregar un control es agregar una función y un renglón, no insertar líneas en
medio de lo que ya hay. Las pestañas del visor también se declaran en una lista
(`Visor.PESTANIAS`).

### Una decisión que tomé al revés de lo que había propuesto

Al revisar el proyecto propuse partir `visor.py` (967 líneas) en cuatro archivos
por pestaña. Al ir a hacerlo miré **dónde estuvo el conflicto de verdad**, y no
fue en los pintores: fue en el armado de la ventana y en el paso de parámetros a
los hilos. Partir los pintores no habría evitado nada y habría dejado el mismo
acoplamiento repartido en más archivos.

Así que hice el arreglo que sí corresponde (`Opciones` y las pestañas
declarativas) y dejé el archivo junto. Queda anotado como pendiente si el visor
sigue creciendo.

Lo que sí hacía falta y no existía: **`visor.py` no tenía ni un test**, siendo el
archivo más grande. Se agregó `tests/test_visor.py`, que arma la ventana de
verdad y verifica que las pestañas sean las declaradas, que el chat se monte
siempre, que la perilla de ángulos llegue al motor, y que la lista no explote si
no está la carpeta de videos. Se saltea solo si no hay display donde dibujar.

---

## Lo que además se sacó o se ordenó

Cosas menores, sin consecuencia física, agrupadas para no alargar la lista:

- **`RAIZ` calculado en ocho archivos.** Cada módulo hacía
  `Path(__file__).resolve().parents[2]`, y los dos de `llm/` `parents[3]` porque
  están un nivel más abajo. El índice depende de dónde está parado el archivo,
  así que mover un módulo rompía la ruta en silencio: no falla al importar,
  falla después al no encontrar un JSON, y el mensaje no dice que la culpa es de
  un número. Ahora hay `src/agente/rutas.py` con la raíz calculada **una** vez y
  todo lo demás derivado.

- **La lista de objetos en cuatro lugares.** `("tapa", "esponja", "jabon")`
  estaba en `inventario.py`, `angulos_agente.py`, `llm/herramientas.py` y
  `visor.py`. Ahora sale de `inventario.py`, que es el módulo que sabe cómo se
  llaman los videos, y las condiciones igual.

- **`CONDICION_A_ANGULO` duplicado** en `medir.py` y `lote.py`, y además
  derivable de `CONDICION_A_CLAVE`, que ya existía en `inventario.py` con el
  mapeo completo. Ahora se deriva filtrando la condición de ángulo crítico, que
  es la única sin ángulo fijo.

- **`except (ErrorMedicion, Exception)`** en `lote.py`, que es solo
  `except Exception` con ruido.

- **Un `import` adentro de una función** en `lote.py`, contra el estilo del resto
  del proyecto.

- **Un comentario huérfano** en `calibracion.py`: quedó explicando una constante
  que ya se había borrado, con dos líneas en blanco de más.

- **El docstring de `leer_documento()`** listaba documentos que el chat puede
  leer. Importa más de lo que parece: de ese docstring sale el esquema de la
  herramienta que ve el modelo de lenguaje, así que si miente, el modelo llama
  mal a la función. Se actualizó con los documentos que existen hoy.

---

## Verificación

Todo lo de arriba se verificó, no se asumió:

1. **Los tests pasan.** 172 recolectados: 170 corren y pasan, 2 se saltean (los
   que pegan a una API real y gastan cuota). Se agregaron **8**: los 5 del visor,
   el de coherencia de la fuente del ángulo del agregado, el de que ese ángulo
   sea el promedio y no el de una corrida, y el de serializabilidad con tipos de
   numpy. Y se reescribieron **2**: el de los umbrales (ahora verifica además que
   los dos niveles estén ordenados) y el del jabón (ver más abajo).

2. **El pipeline da los mismos números.** Se corrió `medir.py` sobre la misma
   corrida antes y después del refactor, con las dos fuentes de ángulos, y la
   salida es idéntica dígito por dígito: escala 27,13 ± 0,54 px/cm, ventana de
   69 puntos, recorrido 23,6 cm, $a$ = 1,163 ± 0,031 m/s².

3. **Los perfiles de color cargan igual.** Los nueve perfiles dan los mismos
   rangos que antes del movimiento al JSON, y `verificar_perfiles()` sigue
   reportando los mismos dos problemas, sin falsos positivos.

4. **La ventana se abre.** Smoke test real de tkinter, ahora permanente en
   `tests/test_visor.py`.

5. **El lote completo corre** sobre los 61 videos y produce `corridas.json` y
   `global.json` consistentes entre sí.

### Un bug que la verificación encontró

Vale contarlo porque justifica el paso 5. Al agregar la marca de ventana corta a
cada fila del lote, `calidad.ventana_corta()` devolvía un `numpy.bool_` y no un
`bool` de Python: `recorrido_cm` sale de una cuenta de numpy, así que
`recorrido < umbral` hereda el tipo. `json.dumps` no lo acepta, y el lote
**cortaba al escribir `corridas.json` después de haber medido los 61 videos**.

Los 171 tests pasaban igual, porque las fichas de prueba de `test_lote.py` usan
floats de Python. Solo apareció al correr el pipeline de verdad.

Se arregló con un `bool()` explícito y se agregó
`test_las_filas_son_json_serializables_con_tipos_de_numpy`, que construye la
ficha con `np.float64` y `np.int64` como en una corrida real.

La lección, que es la misma que el proyecto ya aplica a la física: un test con
datos sintéticos verifica la *regla*, no la *integración*. Hacen falta los dos.

### Y un test que estaba pasando por el motivo equivocado

Al regenerar `resultados/global.json` con el pipeline actual empezó a fallar
`test_el_jabon_sigue_sin_datos_confiables`, que afirmaba —como limitación de la
v1— que el jabón no producía corridas confiables.

Ese problema **ya estaba arreglado**: se recalibró el rango HSV del jabón con el
muestreo del otro grupo y `hallazgos.md` v2 documenta 15/15 videos con libros. El
test seguía pasando únicamente porque el `global.json` que había en el working
tree era de la v1. O sea: verde por leer datos viejos, no por describir la
realidad.

`docs/tests.md` ya tenía escrita la regla para este caso —*"si esos fallan es
buena noticia: actualizar hallazgos.md y borrar el test"*— y `hallazgos.md` ya
estaba actualizado. Así que el test se dio vuelta: ahora afirma que el jabón
mide en las tres condiciones con libros, y su mensaje de error distingue los dos
motivos posibles de falla (se rompió el tracker, o el caché está viejo).

Vale como advertencia general: **un test que lee un caché en disco verifica el
caché, no el código.** Si el caché no se regenera, el test puede quedar congelado
describiendo un estado del proyecto que ya no existe.

---

## Lo que queda pendiente

Honestidad sobre lo que no se tocó:

- **`visor.py` sigue teniendo ~970 líneas** en una sola clase. Se le bajó el
  acoplamiento en los dos puntos donde se chocaba, pero si crece más conviene
  partirlo por pestaña.

- **El dataclass `Corrida` sigue plano**, con unos 25 campos. Pensé agruparlo en
  sub-dataclasses para que dos personas puedan agregar diagnósticos sin
  pisarse, y lo descarté: obliga a cambiar todos los consumidores y el beneficio
  real es chico, porque agregar un campo igual toca el dataclass. La alternativa
  de meter un `dict` genérico de diagnósticos sería peor código a cambio de un
  merge más fácil.

- **La verificación de framerate no está conectada al cálculo.**
  `inventario.py` detecta si un video es VFR y avisa *"no usar t = frame/fps"*,
  pero `medir.py` usa el fps declarado igual. Hoy no importa (los 61 videos son
  CFR 120,0 con jitter 0,0), pero si el próximo grupo filma con otro celular, el
  aviso existe y nadie lo lee. Lo correcto sería que `analizar_corrida()` use el
  fps medido del video, o que se niegue a medir un VFR.

- **El σ de posición sigue midiéndose solo en reposo.** Es el pendiente físico
  más importante y ya está en `hallazgos.md`: habría que medir σ en función de
  la velocidad. Mientras no se haga, el χ² de ~400 es el aviso de que las barras
  de error vienen del residuo y no del σ declarado (ver corrección 7).
