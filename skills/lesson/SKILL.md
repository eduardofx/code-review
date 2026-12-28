---
name: lesson
description: Registra uma lição aprendida para o code-review (proceed/ignore/check/context). Use "/lesson <tipo>: <texto>" ou apenas descreva o que o review fez de errado; "--global" grava para todos os projetos.
---

# lesson

Registra uma lição que a skill `code-review` lê antes de cada revisão.

## Destino
- Padrão: `.claude/code-review-lessons.md` (projeto atual).
- Com `--global`: `~/.claude/code-review-lessons.md`.
Crie o arquivo com o cabeçalho `# Code review lessons` se não existir. Leia o arquivo antes de gravar: se já houver lição equivalente, atualize-a em vez de duplicar.

## Tipos
- `proceed` — parar de abortar/recusar um tipo de revisão (diga o que fazer no lugar).
- `ignore` — não reportar um padrão de achado (falso positivo).
- `check` — algo a verificar sempre.
- `context` — convenção/fato do projeto.

Se o usuário não informou o tipo, infira pelo relato (ex.: "o review abortou porque o diff era grande" → proceed) e confirme na resposta.

## Formato (acrescente ao fim)
```
## <N>. [<tipo>] <título curto>
- Quando: <condição em que se aplica>
- Ação: <o que o review deve fazer / não fazer>
- Motivo: <por que, em uma linha>
- Data: <YYYY-MM-DD>
```
Numere sequencialmente. Seja específico: lição vaga demais suprime achados reais. Responda com a lição gravada e o caminho do arquivo.

Se o usuário pedir para listar ou remover lições, faça isso editando o arquivo.
