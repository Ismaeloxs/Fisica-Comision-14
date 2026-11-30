"""El agente expuesto como servidor MCP, para hablarle desde afuera del visor.

    python src/agente/mcp_servidor.py

MCP (Model Context Protocol) es el protocolo con el que un cliente de IA
--Claude Code, Claude Desktop, Gemini CLI-- descubre y llama herramientas de un
programa que corre en la maquina. Este modulo publica por ese protocolo las
MISMAS ocho funciones de llm/herramientas.py que ya usa la pestania "Chat IA".

Que agrega y que no:

  - NO reemplaza al chat del visor. La pestania sigue andando igual, con la
    clave de Gemini (o de Claude) y el mismo prompt. Esto es otra puerta a los
    mismos datos, no otra implementacion de ellos.
  - NO necesita clave de API. El modelo lo pone el cliente MCP: si se abre el
    proyecto con Claude Code, contesta el modelo de esa suscripcion. Para un
    integrante que no tiene clave configurada, es la unica forma de preguntarle
    a los datos sin pagar tokens.
  - El cliente ademas ve el repo, asi que puede cruzar un numero de
    resultados/ con el codigo que lo produjo. El chat del visor no puede: solo
    tiene las herramientas.

Por que no hay ni una definicion de herramienta escrita aca: el esquema que ve
el modelo sale de la firma y del docstring de cada funcion, igual que en los
dos proveedores de chat. Si este modulo redeclarara las ocho herramientas,
serian TRES lugares donde arreglar un docstring, y el chat del visor y el
cliente MCP podrian terminar contestando cosas distintas sobre la misma
corrida. Es exactamente el problema que documenta correcciones.md seccion 1.
Por la misma razon las instrucciones del servidor salen de llm/base.SISTEMA y
no son una copia editada.
"""

from __future__ import annotations

import functools
import sys
from pathlib import Path
from typing import Any

# Los modulos del agente se importan por nombre plano (fisica, inventario, ...)
# igual que cuando se corre `python src/agente/visor.py`. Un servidor MCP lo
# arranca el cliente desde cualquier directorio, asi que no se puede depender
# de que el cwd sea el que hace falta.
AGENTE = Path(__file__).resolve().parent
if str(AGENTE) not in sys.path:
    sys.path.insert(0, str(AGENTE))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from llm import herramientas  # noqa: E402
from llm.base import SISTEMA  # noqa: E402

NOMBRE = "agente-rozamiento"
VERSION = "1.0.0"

# El cliente MCP tiene su propia personalidad; lo que necesita de aca es el
# contexto del experimento y las reglas que mantienen honesta la respuesta.
# SISTEMA ya las tiene y es el unico lugar donde viven.
PREAMBULO = """\
Servidor MCP del proyecto de Fuerza de Rozamiento (Fisica I, Comision 14).

Las herramientas leen los resultados del pipeline determinista que mide los 61
videos del experimento: no calculan nada en el momento ni llaman a ningun
modelo. Si falta el cache de resultados, devuelven en texto el comando que hay
que correr para generarlo.

Lo que sigue son las reglas de trabajo del proyecto. Valen igual acá:

"""


def _tolerante(funcion):  # noqa: ANN001, ANN202
    """Convierte la falta de cache en un dato, no en una excepcion.

    Sin resultados/ las herramientas levantan FaltanDatos. Por el protocolo eso
    viaja como un error de la herramienta, que el cliente suele resumir en
    "fallo la llamada": se pierde justo lo unico accionable, que es el comando
    a correr. Devolverlo como contenido hace que el modelo lo lea y lo diga.

    functools.wraps no es cosmetico: el esquema de la herramienta se deduce de
    la firma y del docstring, asi que si se perdieran aca, el cliente veria una
    funcion sin descripcion y la llamaria mal.
    """

    @functools.wraps(funcion)
    def envuelta(*args: Any, **kwargs: Any) -> Any:
        try:
            return funcion(*args, **kwargs)
        except herramientas.FaltanDatos as e:
            return {
                "disponible": False,
                "motivo": str(e),
                "que_hacer": "correr `python src/agente/lote.py` en la raiz del repo",
            }

    return envuelta


def construir() -> MCPServer:
    """Arma el servidor con las ocho herramientas del chat.

    Separado de main() para poder testearlo: el test lista las herramientas
    publicadas y las compara contra herramientas.HERRAMIENTAS, que es lo que
    impide que esta puerta quede con menos funciones que la otra.
    """
    servidor = MCPServer(
        name=NOMBRE,
        version=VERSION,
        instructions=PREAMBULO + SISTEMA,
    )
    for funcion in herramientas.HERRAMIENTAS:
        # structured_output=False: estas funciones devuelven dict heterogeneos
        # (claves distintas segun el caso, y None donde no hay dato). Dejar que
        # el SDK infiera un esquema de salida de la anotacion `-> dict` no
        # agrega informacion y puede rechazar una respuesta valida.
        servidor.add_tool(_tolerante(funcion), structured_output=False)
    return servidor


def main() -> None:
    # stdio: el cliente arranca este proceso y le habla por la entrada y la
    # salida estandar. Por eso NADA puede imprimir a stdout en este modulo --
    # un print suelto rompe el protocolo.
    construir().run("stdio")


if __name__ == "__main__":
    main()
