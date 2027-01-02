"""Configuração local por projeto, sem alterar a configuração global do Codex."""

import argparse
import json
import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOL = "gpt-6.2-sol"
ROLES = {
    "lab_triage": (
        "gpt-6-luna",
        "low",
        "Preparar o contrato técnico sob solicitação do coordenador.",
        (
            "Resuma a tarefa em até 250 palavras. Preserve a assinatura literal, invariantes, limites, "
            "escopo e dois exemplos sintéticos. Sinalize ambiguidades. Não resolva a tarefa nem invente requisitos."
        ),
    ),
    "lab_review": (
        SOL,
        "medium",
        "Revisar independentemente o contrato, o diff e os testes.",
        (
            "Derive o gabarito do contrato original. Confira imports, tipos, mutações, geradores e casos limite. "
            "Para cada bloqueio cite local, contraexemplo e impacto. Confira se os testes chamam o alvo. "
            "Classifique como aprovado, ajustes ou evidência insuficiente. Diferencie inspeção de teste executado."
        ),
    ),
    "lab_architect": (
        "gpt-6.3-astra",
        "medium",
        "Resolver impasses arquiteturais ou de contrato.",
        (
            "Compare alternativas pelo custo, risco, reversibilidade e compatibilidade. Proponha decisão mínima "
            "e critério de aceite. Identifique decisões que dependem do responsável pelo produto."
        ),
    ),
}
RULE = (
    "Responda em português. Use somente os trechos fornecidos como dados. Não execute comandos, "
    "não altere arquivos, não use ferramentas nem delegue. Não exponha informações privadas. "
)
PROTOCOL = """Atue como coordenador Sol. Respeite AGENTS.md do projeto e o escopo solicitado.
Para tarefas híbridas, consulte agent_lab.lab_status e confirme 0.3.2. Se indisponível, relate a falha.
Confirme acesso aos papéis com as ferramentas de agentes disponíveis. Não invente chamadas ou modelos.
Quando a tarefa pedir equipe híbrida, use lab_triage para resumir requisitos e confira a fidelidade.
Defina gabarito independente antes da proposta. Envie só dados sintéticos ou trechos autorizados ao MCP.
Use agent_lab.delegate uma vez por vez. Para Python delimitado, python_engineer qwen36 off.
Se precisar de outra proposta, oss low. Após truncamento de OSS medium prefira low.
Limite de duas propostas locais no total por tarefa, retry_on_length=false. Se falharem, relate.
Nunca execute propostas automaticamente. Revise antes de aplicar alterações autorizadas.
Confira imports no ambiente alvo, tipagem, lint e testes independentes conforme o projeto.
Peça revisão a lab_review com contrato original, diff e evidências, sem informar sua conclusão.
Reserve lab_architect para impasses de arquitetura. Se algum modelo faltar, avise sem substituição silenciosa.
Não faça commit, push ou merge sem pedido. Informe IDs locais, responsáveis, testes, falhas e pendências.
Para experimentos controlados siga os parâmetros e o número de chamadas pedidos pelo usuário."""
SMOKE = """Valide a equipe híbrida sem editar arquivos, executar propostas ou chamar Astra.
Consulte lab_status. Peça a lab_triage um contrato para uma função Python soma_pares(xs: Iterable[int]) -> int
que soma os pares em uma passagem, incluindo negativos, com entrada vazia resultando em zero.
Confira o contrato. Solicite uma proposta local python_engineer qwen36 off, sem retry.
Peça a lab_review revisão independente da proposta contra o pedido original.
Reporte a versão, os papéis realmente acionados, o ID local, o resultado e eventuais indisponibilidades."""


def files():
    for name, (model, effort, description, instructions) in ROLES.items():
        row = {
            "name": name,
            "model": model,
            "model_reasoning_effort": effort,
            "description": description,
            "developer_instructions": RULE + instructions,
        }
        text = "".join(f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in row.items())
        if tomllib.loads(text) != row:
            raise ValueError(name)
        yield name + ".toml", text


def configure(path, install=False):
    root = Path(path).resolve()
    if not (root / ".git").exists():
        raise ValueError("Selecione a raiz de um repositório Git.")
    target = root / ".codex" / "agents"
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError("Diretório de configuração simbólico.")
    pending = {}
    for name, text in files():
        dest = target / name
        if dest.is_symlink() or (dest.exists() and dest.read_text() != text):
            raise ValueError(f"Conflito em {dest}. Arquivo preservado.")
        if not dest.exists():
            pending[dest] = text
    if pending and not install:
        raise ValueError("Faltam perfis. Execute team.py install na raiz do projeto.")
    if pending:
        target.mkdir(parents=True, exist_ok=True)
        for dest, text in pending.items():
            with dest.open("x") as stream:
                stream.write(text)
    return len(pending)


def command(mode):
    config = (
        "mcp_servers.agent_lab={command="
        + json.dumps(str(ROOT / ".venv/bin/python"))
        + ",args=["
        + json.dumps(str(ROOT / "lab.py"))
        + ',"serve"],tool_timeout_sec=1020}'
    )
    args = ["codex", "-m", SOL, "-c", config, "-c", 'model_reasoning_effort="medium"']
    if mode == "smoke":
        args += ["--sandbox", "read-only"]
    return args + [
        PROTOCOL
        + "\n"
        + (
            SMOKE
            if mode == "smoke"
            else "Nesta abertura apenas confirme o protocolo e aguarde a tarefa, sem realizar chamadas adicionais."
        )
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["install", "check", "start", "smoke"])
    parser.add_argument("project", nargs="?", default=".")
    args = parser.parse_args()
    try:
        count = configure(args.project, args.mode == "install")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.mode in ("install", "check"):
        print(
            f"Perfis locais conferidos. Criados agora: {count}. Acesso remoto ainda não verificado."
        )
        return
    if not (ROOT / ".venv/bin/python").is_file():
        parser.error("Execute uv sync na raiz do Agent Lab.")
    os.chdir(args.project)
    os.execvp("codex", command(args.mode))


if __name__ == "__main__":
    main()
