# Agent Lab 0.2.0

Coordenação pelo Codex CLI, inferência no Ollama local. Linux, Python 3.11+, uv. O servidor MCP stdio expõe lab_status e delegate. Os especialistas recebem texto, sem shell ou acesso direto ao repositório. A decisão de aplicar mudanças continua com o coordenador.

## Primeiro uso

Feche a sessão anterior do codex-lab. Rode na raiz do projeto com o Ollama ativo e sem outros modelos residentes.

```bash
bash iniciar.sh
bash codex-lab
```

O primeiro comando sincroniza dependências, roda a suíte offline, consulta o servidor e chama os dois modelos em sequência. O segundo registra o MCP somente nessa sessão. Confirme a versão 0.2.0 por lab_status. Selecione o coordenador em /model. Para abrir a partir de outro repositório use bash ~/Coding/agent-lab/codex-lab na pasta dele. O AGENTS.md do laboratório se aplica ao seu próprio diretório. Em outro repositório passe explicitamente o protocolo desejado.

## Validação E03 para colar no Codex

> Use exclusivamente o MCP agent_lab. Consulte lab_status e confirme versão 0.2.0. Faça duas chamadas sequenciais de delegate com role=python_engineer e context=32768. Na primeira use model=oss e reasoning=medium. Na segunda use model=qwen e reasoning=off. Envie exatamente a mesma tarefa aos dois sem revelar a primeira resposta. Tarefa: “Proponha uma função Python tipada que receba um iterável de páginas de Mapping com id str ou int. Retorne IDs presentes em páginas distintas. Ignore ausentes e nulos. Trate repetição só na própria página como uma ocorrência. Preserve as entradas e aceite geradores.” Confira os resultados previstos para [[1,1],[1]], [[1,1],[]] e [[1],["1"]] usando registros com a chave id. Relate id da chamada, role, model, think, contexto, prompt_tokens, tokens_s, wall_s, vram_mib e gpu0_peak_mib. Se falhar, relate o erro sem substituir o modelo. Não altere arquivos nem execute propostas.

Gabarito independente em Python: {1}, set(), set(). As instruções de perfil devem ser idênticas. Modelo e nível de raciocínio ainda diferem. Uma única rodada não determina superioridade geral.

## Perfis e comandos

Edite profiles.toml e reabra a sessão. Defaults propostos para esta fase:

| Modelo | Perfil | think |
|---|---|---|
| oss | python_engineer, sql_engineer, test_engineer, debugger, research_assistant, data_scientist | medium |
| oss | statistician | high |
| qwen | automation_engineer, code_reviewer | off |

As chaves model e reasoning são opcionais em delegate. Use oss para gpt-oss:20b (low, medium, high) ou qwen para qwen3.5:9b-q4_K_M (on, off). A troca preserva o texto do perfil. Nenhum fallback automático. O laboratório envia seed 42 e temperatura zero, sem garantia de determinismo entre máquinas.

```bash
uv run python lab.py doctor
uv run python lab.py bench --ctx 32768
uv run python lab.py bench --model oss --reasoning low --ctx 16384
echo 'Investigue vazamento temporal em uma divisão aleatória de séries.' | uv run python lab.py ask --role data_scientist
uv run python lab.py stats
```

bench usa o perfil test_engineer para os dois modelos. Com reasoning explícito selecione um modelo. Contextos 8192, 16384, 32768 e 65536. A janela configurada não mede a qualidade de recuperação em contexto longo. A entrada tem limite conservador de min(contexto - 4096, 32000) bytes. A saída tem teto de 3072 tokens incluindo raciocínio. Se truncar, reduza o escopo ou o esforço.

## Observabilidade e limites

- stats mostra as últimas 20 linhas de $XDG_STATE_HOME/agent-lab/metrics.jsonl (padrão ~/.local/state/agent-lab/metrics.jsonl). O log contém métricas, UTC, identificação de chamada e classe de falha. Omite conteúdo de entradas, respostas e mensagens de erro. Falhas anteriores à aquisição da trava não são registradas. A retenção é local, sem rotação automática.
- vram_mib vem de size_vram do Ollama. gpu0_peak_mib é o máximo observado na placa NVIDIA 0 inteira, incluindo outros processos, amostrado aproximadamente a cada 0,5 s. Não é o pico contínuo. null indica ausência de amostras. Para desligar use AGENT_LAB_GPU_MONITOR=0.
- seconds mede pré-carga até a conferência após geração. wall_s inclui verificação inicial e descarga, excluindo transporte MCP. tokens_s usa a duração da geração informada pelo Ollama. prompt_tokens vem de prompt_eval_count e pode faltar.
- Duas conferências exigem size_vram igual a size e contexto correto. A pré-carga vazia pode tentar alocação parcial. Nesse caso a tarefa não é enviada. A trava serializa instâncias por usuário, sem controlar outros clientes. Se ocupado, consulte ollama ps e aguarde. Em caso de erro de conexão, confira systemctl status ollama. A inferência usa 127.0.0.1:11434 sem proxy ou redirecionamento.
- O coordenador remoto recebe os resultados e utiliza sua franquia. Para material privado autorizado prefira ask fora do Codex. Não use segredos. Nenhuma integração foi adicionada ao ARGOS.

## Registro dos experimentos anteriores

E01 e E02 são dados observados no desktop na versão 0.1.0 com janela 32768. Ambos tiveram duas delegações bem-sucedidas. E01 teve Qwen implementando e OSS revisando (35,16 s acumulados no MCP). E02 inverteu as funções (43,26 s). Os perfis, instruções e entradas variaram. Esses tempos não constituem uma comparação controlada. A versão 0.2.0 permite repetir o perfil, mantendo a entrada fixa.
