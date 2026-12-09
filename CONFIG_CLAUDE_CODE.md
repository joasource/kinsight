# Claude Code no kinsight: Sonnet + Opus como advisor

Objetivo: código limpo gastando poucos tokens. A estratégia tem três peças:

1. **Sonnet 5.5 faz o trabalho** e o **Opus 5.5 entra só como advisor**, nos pontos de decisão (antes de escolher a abordagem, quando um erro se repete, antes de dar a tarefa por concluída).
2. **Verificação que não custa tokens**: formatação automática por hook, testes, as checagens do CI no pre-commit.
3. **Contexto pequeno**: `/clear` entre tarefas, prompts específicos, CLAUDE.md enxuto.

Preços na API (por milhão de tokens, entrada / saída): Sonnet 5.5 $2 / $10, Opus 5.5 $4 / $20. Em plano de assinatura, o advisor conta nos limites do plano.

---

## 0. Requisitos

- **API da Anthropic** (login normal ou chave). O advisor **não** funciona no Bedrock, Vertex, Foundry nem no Claude Platform on AWS. Nesses casos, use `/model opusplan` (Opus no modo de planejamento, Sonnet na execução) e pule o passo 1.
- **Não** definir `DISABLE_TELEMETRY` nem `CLAUDE_CODE_DISABLE_ADVISOR_TOOL`: as duas desligam o advisor.
- `jq` instalado (o hook do passo 3 usa) e o ambiente conda do kinsight ativo ao abrir o `claude` (para o `ruff` estar no PATH).

## 1. Modelo e advisor

Escolha **uma** das opções.

**Opção A: só na sua máquina, para todos os projetos.** Em `~/.claude/settings.json`:

```json
{
  "model": "sonnet",
  "advisorModel": "opus"
}
```

**Opção B: no projeto, valendo também nas sessões na nuvem.** Coloque as mesmas duas chaves no `.claude/settings.json` do repositório (o arquivo completo está no passo 3). Nesse caso, atualize no `CLAUDE.md` a linha "modelo, advisor e subagentes ficam no padrão de fábrica".

Alternativas pontuais: `/advisor opus` dentro da sessão (fica salvo), `claude --advisor opus` (só aquela sessão), `/advisor off` para desligar.

## 2. Esforço (effort)

- No Claude Code, o padrão do Sonnet 5.5 já é `medium`, que serve para a maior parte do trabalho. **Não precisa configurar nada.**
- Tarefa difícil (migração de esquema, refatoração grande, bug que não cede): `/effort high`. O `/effort` fica salvo por modelo.
- Para pedir raciocínio mais profundo num turno só, escreva `ultrathink` no prompt.
- Evite `max`: a documentação avisa que tem retorno decrescente e tende a pensar demais.

> **Correção do que sugeri antes:** a chave `effortLevel` em `~/.claude/settings.json` só vale para modelos anteriores ao Opus 5.5, então lá ela **não** afeta o Sonnet 5.5. Use o `/effort`.

## 3. Hook de formatação (zero tokens)

Toda vez que o Claude edita ou cria um arquivo, o hook formata o arquivo com as mesmas regras do CI: `ruff format` para Python, prettier com `web/.prettierrc.json` para `web/src` e para o JS/CSS do leitor. Roda no seu computador, então não gasta tokens, e o Claude não perde turnos corrigindo formatação apontada pelo CI.

Ele **só formata**. O `ruff check --fix` ficou de fora de propósito: ele apagaria um import que o Claude acabou de adicionar e só vai usar na edição seguinte (regra F401).

**3.1** Crie `.claude/hooks/formatar.sh` e rode `chmod +x .claude/hooks/formatar.sh`:

```bash
#!/bin/bash
# PostToolUse (Edit|Write): formata o arquivo que o Claude acabou de mexer, com as mesmas regras do CI.
# Roda na máquina, então não gasta tokens. Só formata: `ruff check --fix` ficou de fora porque
# apagaria um import que o Claude acabou de pôr e só vai usar na próxima edição (F401).
arq=$(jq -r '.tool_input.file_path // empty')
if [ -z "$arq" ] || [ ! -f "$arq" ]; then
  exit 0
fi
raiz="${CLAUDE_PROJECT_DIR:-$(pwd)}"
case "$arq" in
  "$raiz"/*.py)
    command -v ruff >/dev/null && ruff format --quiet "$arq"
    ;;
  "$raiz"/web/src/* | "$raiz"/src/kinsight/export/leitor/js/* | "$raiz"/src/kinsight/export/leitor/css/*)
    prettier="$raiz/web/node_modules/.bin/prettier"
    [ -x "$prettier" ] && "$prettier" --config "$raiz/web/.prettierrc.json" --ignore-unknown --log-level warn --write "$arq"
    ;;
esac
exit 0
```

Se o `ruff` ou o `web/node_modules` não existirem, o hook simplesmente não faz nada: nunca bloqueia a edição.

**3.2** Registre o hook no `.claude/settings.json` do projeto, **mantendo** o hook de sessão que já existe. Este é o arquivo completo na Opção B; na Opção A, tire as linhas `model` e `advisorModel`:

```json
{
  "model": "sonnet",
  "advisorModel": "opus",
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$CLAUDE_PROJECT_DIR/.claude/hooks/session-start.sh"
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "$CLAUDE_PROJECT_DIR/.claude/hooks/formatar.sh"
          }
        ]
      }
    ]
  }
}
```

**3.3** Ative também o pre-commit do projeto (mesmas checagens do CI), se ainda não ativou:

```bash
git config core.hooksPath .githooks
```

## 4. Subagente de busca barato (opcional)

Os subagentes herdam o modelo principal (Sonnet). Para varreduras que só leem código, um subagente no Haiku sai bem mais barato. Crie `.claude/agents/explorador.md`:

```markdown
---
name: explorador
description: Localiza no código do kinsight onde algo está implementado (busca e leitura, sem editar). Use em varreduras amplas que só precisam da conclusão.
tools: Read, Grep, Glob
model: haiku
---
Localize o que foi pedido e devolva só os caminhos `arquivo:linha` com um resumo curto de cada um.
Não edite nada. Leia trechos, não arquivos inteiros, quando a busca já indicar a linha.
```

Para usar: "use o explorador para achar onde a migração v29 cria os índices".

## 5. Fluxo de cada tarefa

1. **Planejar**: Shift+Tab até o modo de planejamento. Prompt específico: área, arquivo e critério de pronto, no formato *"Em `<arquivo>`, <o que mudar> (<por quê>). Pronto quando <teste ou comportamento>."* Exemplo hipotético: *"Em `src/kinsight/identificadores/`, reconhecer também placa antiga com hífen. Pronto quando `tests/test_identificadores.py` tiver um caso novo passando."*
2. **Pedir o advisor quando vale a pena**: em mudança de esquema (`SCHEMA_VERSION`, `migracoes.py`), refatoração "só código movido" e bug que se repete, escreva *"consulte o advisor antes de implementar"*. Em tarefa trivial (texto da interface, entrada no CHANGELOG), escreva *"sem consultar o advisor"*.
3. **Implementar com testes como meta**: peça para rodar só os testes da área (`pytest tests/test_<area>.py -q`) e deixe a suíte inteira para o fim.
4. **Antes do commit**: `/code-review medium` (caça bugs) ou `/simplify` (limpa o código). Se mudou rota ou modelo de resposta, regerar o OpenAPI e os tipos (comando no `CLAUDE.md`).
5. **Fechar**: `/rename <nome>` e depois `/clear`. Para voltar àquela conversa, use `/resume`.

## 6. Hábitos que mais economizam

- **`/clear` entre tarefas sem relação.** O histórico vai em toda requisição. E **a leitura que o advisor faz da conversa não usa cache**: cada consulta reprocessa a transcrição inteira pelo preço do Opus (com 150k tokens de contexto, cerca de $0,60 de entrada por consulta). Sessão curta é o que mais economiza neste esquema.
- **Prompts específicos.** "Melhore o código" faz o Claude varrer o projeto; arquivo e função nomeados, não.
- **CLAUDE.md enxuto.** Ele entra em toda requisição. Hoje tem 95 linhas (o limite recomendado é 200). Instruções que só servem para um tipo de tarefa vão para uma skill em `.claude/skills/`, que só carrega quando é usada.
- **Ferramentas de linha de comando (`gh`, `git`) em vez de servidores MCP.** Desative no `/mcp` os servidores que não usa.
- **Interromper cedo.** Esc assim que o Claude tomar o caminho errado; `/rewind` (ou Esc duas vezes) volta a conversa e o código a um ponto anterior.
- Para o cache não esfriar, evite deixar a sessão parada muito tempo no meio de uma tarefa: a primeira mensagem depois de uma pausa longa reprocessa todo o contexto.

## 7. Conferir se ficou certo

| O quê | Como |
|---|---|
| Advisor ligado | Ao abrir a sessão aparece `Advisor Tool (experimental) is on and may use more tokens · /advisor` |
| Modelo principal | `/model` mostra o Sonnet selecionado |
| Hook registrado | `/hooks` lista o `formatar.sh` em PostToolUse |
| Advisor em ação | Linha `Advising` na transcrição; Ctrl+O mostra a orientação |
| Gasto por modelo | `/usage` separa Sonnet e Opus (o advisor entra no total) e mostra o uso de cache |
| O que ocupa o contexto | `/context` |

## Referências

- [Advisor](https://code.claude.com/docs/en/advisor)
- [Configuração de modelo e esforço](https://code.claude.com/docs/en/model-config)
- [Gerenciar custos](https://code.claude.com/docs/en/costs)
- [Hooks](https://code.claude.com/docs/en/hooks)
- [Subagentes](https://code.claude.com/docs/en/sub-agents)
