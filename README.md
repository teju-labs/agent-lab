# Agent Lab · 0.1.0

Delegação de tarefas curtas pelo Codex CLI para dois modelos locais. Linux, Python 3.11+, uv, Ollama e Codex CLI. O processo usa apenas o endereço local 127.0.0.1:11434 para inferência. A primeira instalação pelo uv precisa de internet para obter as dependências. O comando de inicialização não baixa modelos.

## Comece no terminal

Feche consultas em andamento. Confira `ollama ps`. Se houver um modelo ocioso, aguarde a expiração ou use `ollama stop NOME`. Rode na raiz do projeto.

```bash
bash iniciar.sh
```

O script cria .venv e uv.lock, testa a integração offline, consulta os modelos disponíveis e faz duas inferências sintéticas em sequência. Os dois recebem o mesmo desafio de paginação. Espera-se que reconheçam 9 ocorrências, 8 IDs distintos e repetição do 5. Confira se o teste falharia ao remover a detecção. A resposta é exibida, sem executar código gerado.

O contexto inicial é 16384. O teste mede alocação e geração curta, não prova compreensão de toda a janela. seconds inclui pré-carga e geração, tokens_s mede apenas geração e vram_mib usa o valor do Ollama após a resposta. O modelo é descarregado a cada chamada, o que adiciona latência. Comandos adicionais:

```bash
uv run python lab.py doctor
uv run python lab.py bench --model oss --ctx 8192
uv run python lab.py bench --model qwen --ctx 32768
echo 'Critique uma validação aleatória para previsão temporal.' | uv run python lab.py ask --role statistician
```

Se ocorrer erro de conexão, confira `systemctl status ollama`. Se faltar uma tag, confira `ollama list` e MODELS em lab.py. Em caso de alocação parcial, reduza o contexto. No Codex, peça explicitamente context=8192 para o perfil afetado. Se 8192 falhar, mantenha esse modelo fora das delegações. Não há fallback para uma API externa.

## Abra o Codex com o laboratório disponível

```bash
cd ~/Coding/ARGOS
bash ~/Coding/agent-lab/codex-lab
```

O launcher preserva a pasta atual e registra o MCP apenas nessa execução. Selecione Astra em /model se estiver disponível. Confira /mcp. Para uma sessão convencional use codex normalmente. O launcher não altera seu modelo padrão nem arquivos globais. Para conferir a configuração sem abrir a interface, use `bash ~/Coding/agent-lab/codex-lab mcp get agent_lab`.

### Primeira tarefa

> Consulte lab_status. Use delegate com test_engineer para propor um teste pytest sintético que detecte o ID repetido em [1,2,3,4,5] e [5,6,7,8] com total anunciado de 9. Aguarde. Use delegate com code_reviewer para revisar a proposta incluindo o código no pedido. Confira se a asserção detecta a falha e informe os modelos, tempos e conclusão. Não altere arquivos nem execute o código.

## Perfis

| Modelo | Perfis |
|---|---|
| qwen3.5:9b-q4_K_M | python_engineer, sql_engineer, automation_engineer, test_engineer |
| gpt-oss:20b | data_scientist, statistician, debugger, code_reviewer, research_assistant |

Perfis são instruções de especialidade. Cada chamada é independente. O coordenador escolhe trechos, revisa a proposta e aplica e testa mudanças conforme autorização. Limite de entrada conservador em bytes, até 12288 com contexto de 16k. Geração limitada a 3072 tokens. O servidor não lê repositórios nem executa propostas.

## Limites operacionais

- Uma trava por usuário evita concorrência entre instâncias do Agent Lab. Outros clientes do Ollama não respeitam essa trava. Evite usá-los durante uma delegação.
- A pré-carga vazia permite conferir size_vram, size e context_length antes de enviar o texto. Não impede uma tentativa inicial de alocação parcial pelo Ollama. A verificação mede residência reportada, sem garantir uso zero de CPU. Uma nova conferência ocorre no fim.
- A resposta da ferramenta volta ao Codex e pode chegar ao provedor do coordenador. Use somente exemplos sintéticos ou material autorizado. Para tarefas privadas use ask diretamente fora de uma sessão do Codex. Não envie segredos.
- A instalação não modifica serviços, repositórios ou configurações permanentes do Codex. Para desativar, feche a sessão.
