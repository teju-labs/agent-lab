"""Reproduz o contrato do E03b em uma única chamada local via MCP."""

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

TASK = """Implemente uma função Python 3.13 com a assinatura:

def ids_in_multiple_pages(
    pages: Iterable[Iterable[Mapping[str, object]]]
) -> set[str | int]:

Cada página é um iterável de registros.
Cada registro é um Mapping cuja chave "id",
quando presente e não nula, contém um str ou int.

Exemplo exclusivamente da estrutura de entrada:

[
    [{"id": 7, "texto": "abc"}, {"id": 9}],
    [{"id": 12}]
]

Retorne o conjunto dos valores do campo "id" que
aparecem em pelo menos duas páginas distintas.

Repetições do mesmo ID dentro de uma única página
contam como uma única ocorrência naquela página.

Ignore registros sem a chave "id" ou com id igual a None.

Zero e string vazia são identificadores válidos.
O inteiro 1 e a string "1" são distintos.

Aceite geradores tanto no nível externo quanto interno.
Não modifique as entradas.
Não materialize integralmente todas as páginas.

Forneça a implementação completa, a complexidade
temporal e espacial e um contraexemplo que poderia
revelar um defeito na solução."""

MODEL = "gpt-oss:20b"


async def experiment(session):
    status = await session.call_tool("lab_status", {})
    if status.isError:
        raise RuntimeError(status.content[0].text)
    info = json.loads(status.content[0].text)
    if info["version"] != "0.3.1" or not info["installed"].get(MODEL) or info["running"]:
        raise RuntimeError(
            "Confira versão 0.3.1, ollama list e ollama ps. Nenhuma geração solicitada."
        )
    result = await session.call_tool(
        "delegate",
        {
            "role": "python_engineer",
            "task": TASK,
            "context": 32768,
            "model": "oss",
            "reasoning": "medium",
            "max_tokens": 6144,
            "retry_on_length": False,
        },
    )
    if result.isError:
        raise RuntimeError(result.content[0].text)
    data = json.loads(result.content[0].text)
    expected = {
        "ok": True,
        "version": "0.3.1",
        "model": MODEL,
        "role": "python_engineer",
        "think": "medium",
        "context": 32768,
        "max_tokens": 6144,
        "temperature": 0,
        "seed": 42,
        "attempt": 1,
    }
    if any(data.get(k) != v for k, v in expected.items()) or not data.get("proposal"):
        raise RuntimeError(
            "Resposta sem proposta ou configuração divergente. Verifique lab.py stats."
        )
    if data.get("prompt_tokens") != 401:
        print(
            "Atenção, o E03b registrou 401 tokens de entrada. Confira a comparabilidade.",
            file=sys.stderr,
        )
    return data


async def main():
    params = StdioServerParameters(
        command=sys.executable, args=[str(Path(__file__).with_name("lab.py")), "serve"]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        try:
            data = await experiment(session)
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
