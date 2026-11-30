"""El servidor MCP: la segunda puerta a las mismas herramientas.

Lo que estos tests cuidan no es el protocolo (de eso se encarga el SDK) sino
que las dos puertas no se separen. El chat del visor y un cliente MCP tienen
que ver las MISMAS ocho funciones, con las mismas descripciones y los mismos
parametros requeridos: si alguien agrega una herramienta al chat y el servidor
MCP se queda con siete, el que pregunte desde Claude Code recibe una respuesta
peor sin que nada avise.

Es el mismo riesgo que documenta correcciones.md seccion 1 con la formula de mu
escrita en tres lugares, pero aplicado a la capa de herramientas.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]

mcp_servidor = pytest.importorskip(
    "mcp_servidor", reason="falta el paquete mcp: pip install -r requirements.txt"
)


def publicadas() -> dict:
    """{nombre: Tool} de lo que el servidor le ofrece a un cliente."""
    servidor = mcp_servidor.construir()
    return {h.name: h for h in asyncio.run(servidor.list_tools())}


def texto_de(resultado) -> dict:  # noqa: ANN001
    """El dict que devolvio una herramienta, sacado del contenido del protocolo."""
    return json.loads(resultado.content[0].text)


# --------------------------------------------------------------------------
# VERDE
# --------------------------------------------------------------------------


@pytest.mark.verde
def test_publica_exactamente_las_herramientas_del_chat() -> None:
    """Ni una de mas ni una de menos: las dos puertas salen de la misma lista."""
    from llm import herramientas

    esperadas = {f.__name__ for f in herramientas.HERRAMIENTAS}
    assert set(publicadas()) == esperadas


@pytest.mark.verde
def test_cada_herramienta_llega_con_su_descripcion_y_sus_parametros() -> None:
    """El esquema sale de la firma y del docstring. Si el envoltorio de errores
    perdiera functools.wraps, el cliente veria funciones sin descripcion y las
    llamaria mal; esto lo atrapa."""
    hs = publicadas()
    for nombre, h in hs.items():
        assert len(h.description or "") > 40, f"{nombre} sin descripcion util"

    esperado = {
        "detalle_corrida": {"archivo"},
        "contrastar_deslizamiento": {"objeto", "condicion"},
        "leer_documento": {"nombre"},
        "estado_del_proyecto": set(),
        "inventario_videos": set(),
    }
    for nombre, requeridos in esperado.items():
        req = set((hs[nombre].input_schema or {}).get("required", []))
        assert req == requeridos, f"{nombre}: requeridos {req}, esperados {requeridos}"


@pytest.mark.verde
def test_las_instrucciones_son_las_del_proyecto_y_no_una_copia() -> None:
    """Si manana se afloja una regla del prompt (por ejemplo la de no inventar
    numeros), tiene que aflojarse en los dos lados a la vez."""
    from llm.base import SISTEMA

    servidor = mcp_servidor.construir()
    assert SISTEMA in (servidor.instructions or ""), (
        "las instrucciones del servidor MCP dejaron de salir de llm/base.SISTEMA"
    )


@pytest.mark.verde
def test_una_herramienta_contesta_a_traves_del_protocolo(exige_resultados) -> None:  # noqa: ANN001
    servidor = mcp_servidor.construir()
    r = asyncio.run(
        servidor.call_tool("contrastar_deslizamiento", {"objeto": "tapa", "condicion": "4libros"})
    )
    assert not r.is_error
    d = texto_de(r)
    assert d["mu_dinamico"]["valor"] > 0
    assert d["aceleracion_medida_m_s2"]["incerteza"] > 0


# --------------------------------------------------------------------------
# ROJO
# --------------------------------------------------------------------------


@pytest.mark.rojo
def test_sin_cache_devuelve_el_comando_a_correr_y_no_una_excepcion(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    """Por el protocolo una excepcion viaja como "fallo la llamada" y el
    cliente la resume: se pierde lo unico accionable, que es el comando."""
    from llm import herramientas

    monkeypatch.setattr(herramientas, "ARCHIVO_GLOBAL", tmp_path / "no-existe.json")
    monkeypatch.setattr(herramientas, "ARCHIVO_CORRIDAS", tmp_path / "no-existe.json")

    servidor = mcp_servidor.construir()
    r = asyncio.run(servidor.call_tool("resumen_por_condicion", {}))
    assert not r.is_error, "la falta de cache no deberia viajar como error del protocolo"
    d = texto_de(r)
    assert d["disponible"] is False
    assert "lote.py" in d["que_hacer"]


@pytest.mark.rojo
def test_el_registro_del_proyecto_apunta_a_algo_que_existe() -> None:
    """.mcp.json es lo que lee el cliente al abrir el repo. Un intérprete o un
    script mal escritos ahi fallan recien al arrancar el cliente, con un error
    que no nombra este archivo."""
    config = json.loads((RAIZ / ".mcp.json").read_text(encoding="utf-8"))
    entrada = config["mcpServers"]["agente-rozamiento"]

    guion = RAIZ / entrada["args"][0]
    assert guion.is_file(), f"{entrada['args'][0]} no existe"
    assert guion.resolve() == Path(mcp_servidor.__file__).resolve()

    interprete = RAIZ / entrada["command"]
    if not interprete.is_file():
        pytest.skip(
            f"{entrada['command']} no existe en esta maquina: en Linux o macOS "
            "el venv pone el intérprete en .venv/bin/python"
        )


# --------------------------------------------------------------------------
# AMARILLO
# --------------------------------------------------------------------------


@pytest.mark.amarillo
def test_el_servidor_arranca_como_proceso_y_responde_el_handshake() -> None:
    """Prueba de punta a punta: levanta el proceso igual que lo levantaria el
    cliente y le pide la lista de herramientas por stdio.

    Es la unica forma de atrapar lo que no se ve importando el modulo: un print
    a stdout que rompa el protocolo, o un import que falle cuando el proceso
    arranca fuera del venv activado.
    """
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    config = json.loads((RAIZ / ".mcp.json").read_text(encoding="utf-8"))
    entrada = config["mcpServers"]["agente-rozamiento"]
    interprete = RAIZ / entrada["command"]
    if not interprete.is_file():
        interprete = Path(sys.executable)

    async def preguntar() -> list[str]:
        parametros = StdioServerParameters(
            command=str(interprete),
            args=[str(RAIZ / entrada["args"][0])],
            cwd=str(RAIZ),
        )
        async with stdio_client(parametros) as (leer, escribir):
            async with ClientSession(leer, escribir) as sesion:
                await sesion.initialize()
                return [h.name for h in (await sesion.list_tools()).tools]

    async def con_limite() -> list[str]:
        return await asyncio.wait_for(preguntar(), timeout=60)

    nombres = asyncio.run(con_limite())

    from llm import herramientas

    assert set(nombres) == {f.__name__ for f in herramientas.HERRAMIENTAS}
