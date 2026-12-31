# Agent Lab 0.3.1

[English](README.md) · [Arquitetura](README.md#architecture) · [Experimentos](docs/experiments.md) · [Apache 2.0](LICENSE)

Coordenação pelo Codex CLI, inferência no Ollama local. Linux, Python 3.11+, uv. O servidor MCP stdio expõe lab_status e delegate. Os especialistas recebem texto, sem shell ou acesso direto ao repositório. A decisão de aplicar mudanças continua com o coordenador.

## Primeiro uso

Feche a sessão anterior do codex-lab. Rode na raiz do projeto com o Ollama ativo e sem outros modelos residentes.

```bash
bash iniciar.sh
bash codex-lab
```

O primeiro comando sincroniza dependências, roda a suíte offline, consulta o servidor e chama o bench com os três modelos em sequência. Para essa execução, instale as tags `qwen3.5:9b-q4_K_M`, `gpt-oss:20b` e `qwen3-coder:30b` com `ollama pull`. O segundo comando registra o MCP somente nessa sessão. Confirme a versão 0.3.1 por lab_status. Selecione o coordenador em /model. Para abrir a partir de outro repositório use bash ~/Coding/agent-lab/codex-lab na pasta dele. O AGENTS.md do laboratório se aplica ao seu próprio diretório. Em outro repositório passe explicitamente o protocolo desejado.

## Verificações de qualidade estática

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
```

## Validação E03c

Na raiz do projeto, com o serviço Ollama iniciado e ollama ps vazio, rode os comandos abaixo. Não é preciso iniciar o Codex. O script abre um cliente MCP local, verifica o servidor, solicita uma única proposta e imprime o resultado sem executar o Python gerado. O contrato foi reconstruído a partir do texto enviado no E03b. Compare os 401 tokens de entrada registrados na época. Igualdade de contagens não prova igualdade textual.

```bash
uv sync
uv run python -m unittest discover -s tests -v
uv run python e03c.py
uv run python lab.py stats | tail -n 1
```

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

As chaves model e reasoning são opcionais em delegate. Use oss para gpt-oss:20b (low, medium, high) ou qwen para qwen3.5:9b-q4_K_M (on, off). A troca preserva o texto do perfil. Nenhum fallback automático. O laboratório envia seed 42 e temperatura zero, sem garantia de determinismo entre máquinas.

Qwen3-Coder 30B é opcional para `ask` e `delegate`. Para selecioná-lo explicitamente em qualquer perfil, instale-o com `ollama pull qwen3-coder:30b` e use `--model coder` na CLI ou `model="coder"` no MCP. Se o modelo selecionado estiver ausente, a chamada retorna um erro sem fallback. Coder não tem reasoning configurável. Omita `--reasoning` na CLI e o argumento `reasoning` no MCP. O contexto padrão é 32768, o orçamento de geração padrão é 4096 e o teto é 8192 tokens.

```bash
uv run python lab.py doctor
uv run python lab.py bench --ctx 32768
uv run python lab.py bench --model oss --reasoning low --ctx 16384
uv run python lab.py bench --model coder
echo 'Investigue vazamento temporal em uma divisão aleatória de séries.' | uv run python lab.py ask --role data_scientist
uv run python lab.py stats
```

bench usa o perfil test_engineer e, sem seleção explícita, percorre qwen, oss e coder nessa ordem. Com reasoning explícito selecione um modelo. Contextos permitidos de 8192, 16384, 32768 e 65536. A janela configurada não mede a qualidade de recuperação em contexto longo. A entrada aceita até min(contexto − max_tokens − 1024, 32000) bytes. Essa estimativa conserva espaço para a geração e o perfil. Se a reserva não couber, selecione uma janela maior ou reduza o teto.

## Orçamento e falhas

- OSS low, medium e high usam 4096, 6144 e 8192 tokens. Qwen off e on usam 3072 e 6144. O orçamento inclui raciocínio. Use --max-tokens na CLI ou max_tokens no delegate para escolher de 1 a 8192.
- A repetição fica desativada por padrão. --retry-on-length ou retry_on_length=true permite apenas uma nova tentativa com o dobro do orçamento, limitado a 8192 e à janela disponível. Só ocorre se done_reason for length e houver como aumentar o limite. Cada tentativa tem ID próprio. retry_of aponta para a primeira. Nenhum modelo pago é chamado.
- GenerationTruncated indica length, mesmo com conteúdo parcial. IncompleteResponse indica geração incompleta ou motivo inesperado. EmptyResponse indica conteúdo final vazio após término normal. A CLI escreve falhas em stderr e sai com código 1. O MCP sinaliza erro com dados JSON na mensagem. Erros de validação anteriores à medição não têm ID.
- budget_utilization divide eval_count por max_tokens. answer_present e thinking_present indicam presença de texto. thinking_tokens fica nulo sem contador explícito thinking_count. O texto de raciocínio nunca é registrado. A versão 0.2.0 não registrava done_reason. Atingir o teto sozinho não prova truncamento.

## Observabilidade e limites

- stats mostra as últimas 20 linhas de $XDG_STATE_HOME/agent-lab/metrics.jsonl (padrão ~/.local/state/agent-lab/metrics.jsonl). O log contém métricas, UTC, identificação de chamada e classe de falha. Omite conteúdo de entradas, respostas e mensagens de erro. A medição começa antes da tentativa de obter a trava. A retenção é local, sem rotação automática.
- vram_mib vem de size_vram do Ollama. gpu0_peak_mib é o máximo observado na placa NVIDIA 0 inteira, incluindo outros processos, amostrado aproximadamente a cada 0,5 s. Não é o pico contínuo. null indica ausência de amostras. Para desligar use AGENT_LAB_GPU_MONITOR=0.
- seconds mede pré-carga até a conferência após geração. wall_s inclui verificação inicial e descarga, excluindo transporte MCP. tokens_s usa a duração da geração informada pelo Ollama. prompt_tokens vem de prompt_eval_count e pode faltar.
- Antes e depois da geração, o laboratório exige residência exclusiva e contexto correto. Qwen 3.5 e GPT-OSS exigem `size_vram` igual a `size`. Qwen3-Coder pode executar em modo híbrido CPU/GPU com `size_vram` positivo e menor que `size`. A trava serializa instâncias por usuário, sem controlar outros clientes. Se ocupado, consulte ollama ps e aguarde. Em caso de erro de conexão, confira systemctl status ollama. A inferência usa 127.0.0.1:11434 sem proxy ou redirecionamento.
- O coordenador remoto recebe os resultados e utiliza sua franquia. Para material privado autorizado prefira ask fora do Codex. Não use segredos.

## Registro dos experimentos anteriores

E01 e E02 são dados observados no desktop na versão 0.1.0 com janela 32768. Ambos tiveram duas delegações bem-sucedidas. E01 teve Qwen implementando e OSS revisando (35,16 s acumulados no MCP). E02 inverteu as funções (43,26 s). Os perfis, instruções e entradas variaram. Esses tempos não constituem uma comparação controlada. A versão 0.2.0 permite repetir o perfil, mantendo a entrada fixa.

## Equipe híbrida 0.3.1

O modo clássico codex-lab continua disponível. Para ativar a equipe em um projeto Git, rode na raiz do Agent Lab com o Codex CLI autenticado e Ollama disponível.

```bash
uv sync
uv run python -m unittest discover -s tests -v
uv run python team.py install ~/Coding/example-project
uv run python team.py check ~/Coding/example-project
uv run python team.py smoke ~/Coding/example-project
```

install cria três TOMLs em .codex/agents/ do destino. Mantém os demais perfis e recusa conflitos de nome de arquivo. Confira se a pasta fica ignorada pelo Git quando o projeto exigir. Para remover, exclua somente os arquivos criados nessa instalação, após verificar se foram editados. check verifica arquivos locais. Se houver aviso de confiança no projeto, confira a pasta antes de continuar.

smoke abre Sol em modo somente leitura com um pedido sintético para Luna, Qwen e uma revisão separada pelo Sol. Verifique os registros de delegação e o ID MCP. Não use dados privados. O modo híbrido consome franquia do Codex e o coordenador recebe a proposta local. As escolhas de roteamento são instruções ao coordenador. Os agentes herdam permissões da sessão. Um papel separado não garante independência estatística ou isolamento. O teste não chama Astra por desenho. Confirme a disponibilidade dos modelos na sua conta.

Após validar, encerre a sessão de teste e rode:

```bash
uv run python team.py start ~/Coding/example-project
```

Peça explicitamente a equipe híbrida para a tarefa desejada. Sol coordena. lab_triage usa Luna para o contrato, lab_review usa Sol para uma revisão separada e lab_architect usa Astra para impasses. Os especialistas locais passam pelo MCP. O coordenador deve revisar toda proposta antes de usar. O protocolo inicial vale para esta conversa. Em outra conversa abra novamente pelo lançador.

Exemplo de pedido inicial — “Use a equipe híbrida para revisar uma função que soma pares. Confira o contrato e proponha três exemplos sintéticos, sem editar arquivos nem executar propostas.”

O novo padrão vale para chamadas da CLI `ask` e do MCP `delegate` que selecionam `python_engineer` sem override de modelo. O lançador híbrido continua pedindo explicitamente Qwen off para tarefas Python delimitadas. O E03c histórico seleciona explicitamente GPT-OSS medium, com orçamento de 6144 tokens e retry desativado. Sua execução é opcional na instalação.
