# claude-wrapped

Um "Wrapped" estilo Spotify do seu ano com agentes de IA: Claude Code, Codex, Antigravity, T3 Code, git e claude.ai.
Gera um **visualizador de stories** (toque para avançar, segure para pausar) e **19 cards em PNG 1080×1920** prontos para o Instagram.

![preview (dados fictícios)](docs/preview.png)

## Instalar como skill do Claude Code

```bash
git clone https://github.com/jdalmeida/claude-wrapped ~/.claude/skills/claude-wrapped
```

Depois é só pedir no Claude Code: `/claude-wrapped` (ou "faz meu wrapped").
A skill coleta os dados, chama um agente Haiku para escrever as legendas engraçadas (estado civil, idade de código, frase do ano, zoeiras) e renderiza tudo.

## Versão web (claude.ai)

No claude.ai não existe histórico local de agentes, então a skill monta o wrapped a partir das suas conversas (`recent_chats`).
No lugar de agentes, projetos, ferramentas, tokens e git entram: **assuntos no repeat**, **cemitério de ideias** (com card da ideia nº1) e **dias de vácuo** (maior sumiço do ano).
Basta pedir "faz meu wrapped" no claude.ai com a skill instalada. O SKILL.md escolhe sozinho entre a edição CLI e a web.

```bash
python3 wrapped.py collect-web --year 2026 --chats chats.jsonl --tz America/Sao_Paulo
python3 wrapped.py render   # usa viewer-web.html
```
`chats.jsonl`: uma conversa por linha, `{"t": "2026-03-03T17:50:00Z", "topic": "Startups & ideias"}`.

## Usar sem o Claude

```bash
python3 wrapped.py collect --year 2026 [--claude-ai export.zip] [--hide-projects]
python3 wrapped.py render            # wrapped-out/index.html + wrapped-out/cards/*.png
```

- Só Python (stdlib). Os PNGs usam o Chrome/Chromium headless (`--no-png` pula essa etapa).
- **Tudo roda local.** `stats.json` tem só números. `samples.txt` tem trechos dos seus prompts para o agente Haiku: não compartilhe esse arquivo.
- Export do claude.ai: Settings → Privacy → Export data. Baixe `conversations-000.zip` (e `design_chats-000.zip`) numa pasta e passe `--claude-ai pasta/`.
- Stickers: troque os SVGs em `stickers/` pelos seus.
