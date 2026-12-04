---
name: claude-wrapped
description: Generate a Spotify-Wrapped-style "year with AI agents" story — Instagram-ready 1080×1920 PNG cards plus a tap-through story viewer — from local Claude Code, Codex, Antigravity, T3 Code, git and claude.ai export data. Use when the user asks for their Claude/AI wrapped, year in review, or retrospective of coding with agents.
---

# Claude Wrapped

Everything runs locally. Scripts are stdlib Python + headless Chrome (for PNGs only).
`SKILL_DIR` = the folder holding this file. Output goes to `./wrapped-out/` unless the user picks another place.

**No spoilers:** do NOT print stats, samples or vibes in chat. The user discovers them in the viewer. Report only "done" + paths.

## 1. Ask (one AskUserQuestion, skip what the user already said)
- Year (default: current year).
- claude.ai export? (Settings → Privacy → Export data). Optional. Either the old single .zip, or the new multi-file export: the email gives a manifest .json with one link per file; the user downloads `conversations-000.zip` (+ `design_chats-000.zip`) in the browser (links need their login), puts them in one folder, and you pass that folder.
- Hide project/repo names on the cards? (recommended if they want to share work projects)

## 2. Collect
```bash
python3 "$SKILL_DIR/wrapped.py" collect --year YEAR [--claude-ai PATH.zip] [--hide-projects] --out wrapped-out
```
Writes `wrapped-out/stats.json` (numbers only) and `wrapped-out/samples.txt` (≤400 redacted prompt snippets).
Sources it reads if present: `~/.claude/projects`, `~/.codex/sessions`, `~/.gemini/antigravity*`, `~/.t3/userdata/statev2.sqlite`, git repos under `~` (your commits), claude.ai export.

## 3. Vibes pass (Haiku agent)
Spawn ONE subagent with `model: "haiku"` (Agent tool, foreground) with this prompt, replacing OUT with the absolute output path:

> You write the funny copy for a "Wrapped"-style year review of someone's work with AI coding agents.
> Read OUT/stats.json and OUT/samples.txt (prompt snippets: `[date|agent|project] text`). Write the language the person writes in (default Brazilian Portuguese).
> Write OUT/vibes.json, exactly this shape (all strings short; cards are phone stories):
> ```json
> {"persona": {"name": "≤4 words, e.g. 'Arquiteto da Madrugada'", "desc": "≤140 chars"},
>  "relationship": {"status": "Solteiro(a)|Ficando|Namorando sério|Noivo(a)|Casado(a)|Relacionamento aberto|É complicado|Divorciado(a) e voltando", "why": "≤130 chars, funny, grounded in stats"},
>  "code_age": {"age": integer 12-80, "why": "≤120 chars: 'age you'd be if you grew up with this stack/way of working'"},
>  "quote_of_year": {"text": "a REAL prompt from samples, ≤110 chars, funny or iconic", "context": "≤80 chars"},
>  "roasts": ["3 playful roasts ≤110 chars each, each based on a real stat or pattern"],
>  "captions": {"intro": "", "minutes": "", "days": "", "projects": "", "topcard": "", "agents": "", "tokens": "", "manners": "", "chaos": "", "agree": ""}}
> ```
> Captions: one-liners ≤110 chars, optional (empty string = default copy). The `topcard` caption is the back of the #1 project card.
> Base `relationship` on HOW they work: daily streaks and active days = commitment; several agents = open relationship; lots of frustration/interruptions/swearing = it's complicated. Base `code_age` on languages, tools, and habits (vim + shell + SQL = older; bleeding-edge TS/Rust + many agents = younger).
> Be funny, warm, never mean. NEVER include secrets, tokens, emails, URLs, client/company names, people's names, or anything private/embarrassing outside of coding. If `project` shows `?`, never name projects. Output only the file; reply "ok".

If the agent fails, skip it: the cards have built-in fallback copy.

## 4. Render
```bash
python3 "$SKILL_DIR/wrapped.py" render --out wrapped-out
```
- `wrapped-out/index.html`: story viewer (tap right/left or arrows, hold/space to pause, tap the #1 card to flip, "Baixar card" downloads the PNG). Open it with `xdg-open`/`open`.
- `wrapped-out/cards/NN-*.png`: 1080×1920, ready for Instagram stories.
No Chrome? Pass `--no-png`; the viewer still works.
Stickers come from `$SKILL_DIR/stickers/*.svg` (names are hard-coded per card in `viewer.html` → `P`). Swap the files for your own; a missing file just disappears.

## 5. Finish
Open the viewer for the user. Tell them the folder path, and that `stats.json` holds only numbers, while `samples.txt` holds prompt snippets, so **don't share `samples.txt`**.
