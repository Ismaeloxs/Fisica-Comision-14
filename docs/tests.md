# Tests

Con el entorno activado (que la línea empiece con `(.venv)`):

```powershell
python -m pytest
```

**196 tests.** Los marcados `video` necesitan los archivos del laboratorio y se
saltean solos si faltan; los marcados `red` no corren salvo que se pidan.

## Las tres categorías

No son etiquetas decorativas: cada una responde una pregunta distinta sobre el
programa.

| Marca | Qué verifica | Cuántos |
|---|---|---|
| 🟢 `verde` | Camino feliz: funciona y da el número correcto | 79 |
| 🔴 `rojo` | Entrada mala o datos faltantes dan error claro, nunca rompen ni inventan un número | 50 |
| 🟡 `amarillo` | Degradado: filtros de calidad, advertencias físicas, limitaciones documentadas | 41 |

Para correr una sola categoría:

```powershell
python -m pytest -m verde
```

```powershell
python -m pytest -m "rojo or amarillo"
```

Y las dos marcas de costo, que son aparte:

```powershell
python -m pytest -m video
```

```powershell
python -m pytest -m red
```

`video` corre el pipeline completo sobre videos reales y es lento (20 tests).
`red` llama a una API de verdad y gasta cuota (2 tests), así que está excluido
por defecto.

## Qué hay en cada archivo

| Archivo | Cubre | Tests |
|---|---|---|
| `test_referencia.py` | Ángulos y μ estático derivados de los datos del Grupo 3 | 16 |
| `test_cinematica.py` | Ajuste y derivación, contra datos sintéticos de respuesta conocida | 20 |
| `test_fisica.py` | Deslizamiento, cuerpo libre, el diagnóstico y la evidencia que descarta la rodadura | 16 |
| `test_lote.py` | Filtros de calidad, agregación por condición y coherencia de la fuente de ángulos | 24 |
| `test_herramientas.py` | Las funciones que el modelo de lenguaje puede llamar | 38 |
| `test_llm.py` | Esquemas, registro de herramientas y elección de proveedor | 21 |
| `test_mcp.py` | Que el servidor MCP publique las mismas herramientas que el chat | 7 |
| `test_entorno.py` | Dependencias instaladas y degradación sin ellas | 12 |
| `test_integracion.py` | Pipeline completo sobre un video real | 20 |
| `test_visor.py` | Que la ventana se arme entera y las perillas lleguen al motor | 7 |
| `test_diagrama.py` | Las direcciones del diagrama de cuerpo libre sobre el cuadro del video | 15 |

## Tres decisiones de diseño

**La cinemática se prueba con datos sintéticos.** Se genera `s(t)` con una
aceleración conocida de antemano y se verifica que el ajuste la recupere. Con un
video real no hay con qué comparar: no se sabe cuál es la respuesta correcta.

**Varios tests amarillos documentan limitaciones, no exigen que anden.** Por
ejemplo `test_el_jabon_sigue_sin_datos_confiables` o
`test_el_chi2_delata_que_el_sigma_esta_subestimado`. **Si esos fallan es buena
noticia:** quiere decir que alguien arregló el problema, y lo que hay que hacer
es actualizar [hallazgos.md](../hallazgos.md) y borrar el test.

**El visor se prueba armándolo de verdad.** `test_visor.py` abre una ventana
tkinter real y verifica que las pestañas sean las declaradas en
`Visor.PESTANIAS`, que el panel de chat se monte aunque no haya clave de API, y
que el selector de ángulos llegue al motor de medición. Se saltea solo si no hay
display donde dibujar. Existe porque `visor.py` es el archivo más grande del
proyecto y no tenía **ningún** test: los errores que se le escapaban no eran
sutiles (un import que falta, una pestaña que no se monta), pero solo aparecían
al abrir la ventana a mano, que es justo lo que nadie hace antes de pushear.

## Cinco bugs reales que encontraron

1. **`_leer_json` rompía al armar su propio mensaje de error.** Usaba
   `relative_to(RAIZ)`, que lanza `ValueError` si la ruta cae fuera del repo. El
   manejo de errores era el que fallaba.
2. **Una dependencia opcional faltante volteaba el visor entero.** El import de
   la capa de IA estaba fuera del `try`, así que un `ModuleNotFoundError` mataba
   la aplicación al abrirse en vez de deshabilitar la pestaña del chat.
3. **La afirmación de que la perspectiva aportaba ~±3 % estaba mal.** El área
   del cuerpo cae con la velocidad (correlación −0,65): es desenfoque de
   movimiento, no perspectiva, y las dos cosas están confundidas. Corregido en
   [hallazgos.md](../hallazgos.md).
4. **El agregado del lote usaba otro ángulo que sus propias filas.** El test
   `test_el_angulo_del_agregado_es_el_de_la_fuente_pedida` lo fija: `global.json`
   reportaba μ calculado con el θ del laboratorio al lado de corridas medidas con
   el θ del agente, y la diferencia era mayor que la barra de error del
   resultado. Explicado en [correcciones.md](../correcciones.md) §2.

5. **El ángulo del agregado era el de una corrida, no el promedio.** Con la
   fuente `agente` el θ se mide por video, así que las corridas de un grupo
   tienen θ distintos (31,70° a 33,28° en tapa 4 libros). El agregado tomaba el
   de la primera fila, lo que corría su μ hasta 0,035 — del orden de su barra
   de error. Lo fija
   `test_el_angulo_del_agregado_es_el_promedio_no_el_de_una_corrida`.

## Un test puede pasar por el motivo equivocado

`test_el_jabon_sigue_sin_datos_confiables` afirmaba, como limitación de la v1,
que el jabón no medía. Seguía verde **solo porque el `resultados/global.json`**
**del working tree era viejo**: con el caché regenerado, el jabón mide en las
tres condiciones. Se dio vuelta el test.

La moraleja: **un test que lee un caché en disco verifica el caché, no el**
**código.** Si el caché no se regenera, el test queda congelado describiendo un
estado del proyecto que ya no existe. Conviene correr `lote.py` antes de
confiar en los tests que leen `resultados/`.

## El test que hay que mirar primero cuando algo no anda

```
test_entorno.py::test_todo_lo_declarado_se_puede_importar_en_este_interprete
```

Si falla, se está corriendo el Python equivocado. Es el error más fácil de
cometer: `python src/agente/visor.py` sin activar el venv usa el Python del
sistema, que puede tener algunas dependencias y no otras.

Este test además se volvió más estricto. Antes tenía una lista de excepciones
(`NO_SE_IMPORTAN`) con treinta y pico de paquetes, porque `requirements.txt` era
un `pip freeze` y mezclaba lo que el proyecto usa con las dependencias
transitivas. Ahora `requirements.txt` declara solo lo que se importa, así que
**todo** lo declarado tiene que poder importarse y no hace falta ninguna
excepción. Ver [correcciones.md](../correcciones.md) §8.
