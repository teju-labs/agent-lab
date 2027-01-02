# Agent Lab 0.3.2

[English](README.md) · [Arquitetura](README.md#architecture) · [Experimentos](docs/experiments.md) · [Apache 2.0](LICENSE)

Coordenação pelo Codex CLI, inferência no Ollama local. Linux, Python 3.11+, uv. O servidor MCP stdio expõe lab_status e delegate. Os especialistas recebem texto, sem shell ou acesso direto ao repositório. A decisão de aplicar mudanças continua com o coordenador.

## Primeiro uso

Feche a sessão anterior do codex-lab. Rode na raiz do projeto com o Ollama ativo e sem outros modelos residentes.

```bash
bash iniciar.sh
bash codex-lab
```

O primeiro comando sincroniza dependências, roda a suíte offline, consulta o servidor e chama o bench com os três modelos em sequência. Para essa execução, instale as tags `qwen3.5:9b-q4_K_M`, `gpt-oss:20b` e `qwen3.6:27b-q4_K_M` com `ollama pull`. O segundo comando registra o MCP somente nessa sessão. Confirme a versão 0.3.2 por lab_status. Selecione o coordenador em /model. Para abrir a partir de outro repositório use bash ~/Coding/agent-lab/codex-lab na pasta dele. O AGENTS.md do laboratório se aplica ao seu próprio diretório. Em outro repositório passe explicitamente o protocolo desejado.

## Verificações de qualidade estática

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
```

## Reprodução do E03c e do E03d

Use o [procedimento de replay](docs/experiments.md#replay) em um worktree separado da tag histórica `v0.3.1`, com o lock dessa tag e o Ollama sem modelos residentes. E03c usa MCP e E03d usa a CLI. Os comandos exibem as propostas sem executá-las.

O E03c usa python_engineer, OSS medium, janela 32768, temperatura 0 e seed 42. O teto passa de 3072 para 6144. Nenhuma segunda tentativa é permitida nesse experimento. Uma resposta completa ainda requer revisão do tipo de retorno, recorrência, entradas imutáveis e geradores. O bench executado por iniciar.sh é separado do E03c.

## Perfis e comandos

Edite profiles.toml e reabra a sessão. Defaults propostos para esta fase:

| Modelo | Perfil | think |
|---|---|---|
| oss | python_engineer | low |
| oss | sql_engineer, test_engineer, debugger, research_assistant, data_scientist | medium |
| oss | statistician | high |
| qwen | automation_engineer, code_reviewer | off |

Use o padrão de `python_engineer`, GPT-OSS 20B com reasoning low e orçamento de 4096 tokens, em tarefas Python supervisionadas de baixa complexidade e com resultados verificáveis de forma independente. Nenhum modelo local foi aprovado para implementação autônoma de tarefas críticas de integridade de dados. Os perfis de estatística e ciência de dados ainda precisam de avaliações específicas. [Veja as evidências da A05 e seus limites](docs/experiments.md#a05).

| Alias | Tag no Ollama | Reasoning e orçamento padrão por nível |
|---|---|---|
| `qwen` | `qwen3.5:9b-q4_K_M` | `off` 3072, `on` 6144 |
| `oss` | `gpt-oss:20b` | `low` 4096, `medium` 6144, `high` 8192 |
| `qwen36` | `qwen3.6:27b-q4_K_M` | `off` 4096, `on` 8192 |

Use `--model qwen36 --reasoning off` em `ask` ou `model="qwen36", reasoning="off"` em `delegate`. Todos os perfis usam OFF quando o chamador seleciona `qwen36` e omite o nível. OFF e ON enviam `think=false` e `think=true`. A seleção explícita preserva o texto do perfil. Alias inválido e modelo ausente produzem erros distintos, sem substituição automática. Os clientes MCP devem enviar inteiros em `context` e `max_tokens` e um booleano em `retry_on_length`. Omita `max_tokens` ou envie `null` para usar o orçamento padrão. Clientes que dependiam de coerção automática precisam enviar os tipos JSON correspondentes.

O alias `coder` foi removido do registro operacional. `stats` continua exibindo as métricas históricas de `qwen3-coder:30b`. Para reproduzir experimentos dependentes de `coder`, use a base histórica correspondente, com seu lock e artefatos locais, em uma cópia isolada. O merge do PR #9, `292fefe7b05764816ef71ce71993b9687e002e7d`, contém o registro anterior. Confira a base registrada para cada experimento.

```bash
uv run python lab.py doctor
uv run python lab.py bench --ctx 32768
uv run python lab.py bench --model oss --reasoning low --ctx 16384
uv run python lab.py bench --model qwen36 --reasoning off
echo 'Investigue vazamento temporal em uma divisão aleatória de séries.' | uv run python lab.py ask --role data_scientist
uv run python lab.py stats
```

bench usa o perfil test_engineer e, sem seleção explícita, percorre `qwen`, `oss` e `qwen36` nessa ordem. O bench informa candidatos ausentes, executa os disponíveis e sai com código 1 se houver falha. Com reasoning explícito selecione um modelo. Contextos permitidos de 8192, 16384, 32768 e 65536, com padrão 32768. A janela configurada não mede a qualidade de recuperação em contexto longo. A entrada aceita até min(contexto − max_tokens − 1024, 32000) bytes. Essa estimativa conserva espaço para a geração e o perfil. Qwen3.6 ON com orçamento padrão é incompatível com a janela de 8192. Selecione uma janela maior ou um orçamento explícito compatível.

## Orçamento e falhas

- O orçamento de geração inclui raciocínio. Use `--max-tokens` na CLI ou `max_tokens` em `delegate` para escolher de 1 a 8192. O laboratório envia temperatura 0 e seed 42.
- A repetição fica desativada por padrão. --retry-on-length ou retry_on_length=true permite apenas uma nova tentativa com o dobro do orçamento, limitado a 8192 e à janela disponível. Só ocorre se done_reason for length e houver como aumentar o limite. Cada tentativa tem ID próprio. retry_of aponta para a primeira. Nenhum modelo pago é chamado.
- GenerationTruncated indica length, mesmo com conteúdo parcial. IncompleteResponse indica geração incompleta ou motivo inesperado. EmptyResponse indica conteúdo final vazio após término normal. A CLI escreve falhas em stderr e sai com código 1. O MCP retorna texto para erros de tipo na entrada e inclui dados JSON nas falhas tratadas por `delegate`. Erros de validação anteriores à medição não têm ID.
- budget_utilization divide eval_count por max_tokens. answer_present e thinking_present indicam presença de texto. thinking_tokens fica nulo sem contador explícito thinking_count. O texto de raciocínio nunca é registrado. A versão 0.2.0 não registrava done_reason. Atingir o teto sozinho não prova truncamento.

## Timeouts e residência

O cliente Ollama usa 3 s para conexão e 180 s de leitura por padrão, inclusive para status, preload, descarregamento e chat de Qwen3.5 ou GPT-OSS. O chat do Qwen3.6 usa leitura de 480 s em OFF até 4096 tokens e 900 s em ON ou quando um orçamento explícito ou retry eleva OFF acima de 4096. O chat usa `stream=false`. O processamento do prompt e a geração podem contribuir para a espera pela resposta.

Os lançadores Codex configuram 1020 s de timeout externo para a chamada MCP inteira. Verificações, preload, descarga e eventual retry consomem esse tempo. Duas tentativas completas de 900 s excedem esse limite. Um orçamento acumulado de execução fica para uma entrega futura.

Uma falha do próprio pedido de preload pode deixar incerto o estado de residência. A recuperação automática desse caso fica para AL06/AL07. Após preload confirmado, o fluxo existente tenta descarregar o próprio modelo ao concluir ou falhar.

## Observabilidade e limites

- stats mostra as últimas 20 linhas de $XDG_STATE_HOME/agent-lab/metrics.jsonl (padrão ~/.local/state/agent-lab/metrics.jsonl). O log contém métricas, UTC, identificação de chamada e classe de falha. Omite conteúdo de entradas, respostas e mensagens de erro. A medição começa antes da tentativa de obter a trava. A retenção é local, sem rotação automática.
- vram_mib vem de size_vram do Ollama. gpu0_peak_mib é o máximo observado na placa NVIDIA 0 inteira, incluindo outros processos, amostrado aproximadamente a cada 0,5 s. Não é o pico contínuo. null indica ausência de amostras. Para desligar use AGENT_LAB_GPU_MONITOR=0.
- seconds mede pré-carga até a conferência após geração. wall_s inclui verificação inicial e descarga, excluindo transporte MCP. tokens_s usa a duração da geração informada pelo Ollama. prompt_tokens vem de prompt_eval_count e pode faltar.
- Antes e depois da geração, o laboratório exige residência exclusiva e contexto correto. Qwen 3.5 e GPT-OSS exigem `size_vram` igual a `size`. Qwen3.6 pode executar em modo híbrido CPU/GPU com `size_vram` positivo e menor que `size`. A trava serializa instâncias por usuário, sem controlar outros clientes. Se ocupado, consulte ollama ps e aguarde. Em caso de erro de conexão, confira systemctl status ollama. A inferência usa 127.0.0.1:11434 sem proxy ou redirecionamento.
- O coordenador remoto recebe os resultados e utiliza sua franquia. Para material privado autorizado prefira ask fora do Codex. Não use segredos.

## Registro dos experimentos anteriores

E01 e E02 são dados observados no desktop na versão 0.1.0 com janela 32768. Ambos tiveram duas delegações bem-sucedidas. E01 teve Qwen implementando e OSS revisando (35,16 s acumulados no MCP). E02 inverteu as funções (43,26 s). Os perfis, instruções e entradas variaram. Esses tempos não constituem uma comparação controlada. A versão 0.2.0 permite repetir o perfil, mantendo a entrada fixa.

## Equipe híbrida 0.3.2

O modo clássico codex-lab continua disponível. Para ativar a equipe em um projeto Git, rode na raiz do Agent Lab com o Codex CLI autenticado e Ollama disponível.

```bash
uv sync
uv run python -m unittest discover -s tests -v
uv run python team.py install ~/Coding/example-project
uv run python team.py check ~/Coding/example-project
uv run python team.py smoke ~/Coding/example-project
```

install cria três TOMLs em .codex/agents/ do destino. Mantém os demais perfis e recusa conflitos de nome de arquivo. Confira se a pasta fica ignorada pelo Git quando o projeto exigir. Para remover, exclua somente os arquivos criados nessa instalação, após verificar se foram editados. check verifica arquivos locais. Se houver aviso de confiança no projeto, confira a pasta antes de continuar.

smoke abre Sol em modo somente leitura com um pedido sintético para Luna, Qwen3.6 OFF e uma revisão separada pelo Sol. Verifique os registros de delegação e o ID MCP. Não use dados privados. O modo híbrido consome franquia do Codex e o coordenador recebe a proposta local. As escolhas de roteamento são instruções ao coordenador. Os agentes herdam permissões da sessão. Um papel separado não garante independência estatística ou isolamento. O teste não chama Astra por desenho. Confirme a disponibilidade dos modelos na sua conta.

Após validar, encerre a sessão de teste e rode:

```bash
uv run python team.py start ~/Coding/example-project
```

Peça explicitamente a equipe híbrida para a tarefa desejada. Sol coordena. lab_triage usa Luna para o contrato, lab_review usa Sol para uma revisão separada e lab_architect usa Astra para impasses. Os especialistas locais passam pelo MCP. O coordenador deve revisar toda proposta antes de usar. O protocolo inicial vale para esta conversa. Em outra conversa abra novamente pelo lançador.

Exemplo de pedido inicial — “Use a equipe híbrida para revisar uma função que soma pares. Confira o contrato e proponha três exemplos sintéticos, sem editar arquivos nem executar propostas.”

CLI `ask` e MCP `delegate` com `python_engineer` usam GPT-OSS Low quando o chamador omite o modelo. O lançador híbrido e o smoke pedem explicitamente `python_engineer qwen36 off`, com orçamento padrão de 4096 tokens. O protocolo permite até duas propostas locais por tarefa, uma de cada vez e com retry desativado. Uma segunda proposta supervisionada pode usar `oss low`. Sol coordena, a revisão é independente e a integração depende de autorização humana.

Qwen3.6 OFF é uma escolha operacional provisória baseada na E04, em uma única família de tarefas do ARGOS e com protocolos específicos. Os resultados não estabelecem superioridade geral nem estimam competência calibrada. AL08, AL09 e AL10 vão reavaliar a escolha. ON permanece disponível por seleção explícita, considerando os truncamentos observados.
