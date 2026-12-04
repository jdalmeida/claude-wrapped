---
name: claude-wrapped
description: Generate a Spotify-Wrapped-style "year with AI" story — Instagram-ready 1080×1920 PNG cards plus a tap-through story viewer. CLI agents (Claude Code etc.) read local Claude Code, Codex, Antigravity, T3 Code, git and claude.ai export data; on claude.ai (web) it is built from the user's chat history. Use when the user asks for their Claude/AI wrapped, year in review, or retrospective.
---

# Claude Wrapped

## 0. Pick the edition first
- **CLI edition** (sections 1–5): you run as a CLI agent on the user's own machine (Claude Code, Codex…), so `~/.claude/projects`, git repos etc. are reachable. This is the original flow.
- **Web edition** (section 6): you run on claude.ai / the Claude app (a cloud sandbox, no access to the user's local agent history), but you have the past-chats tools (`recent_chats`, `conversation_search`). Skip sections 1–5.
If unsure: if `~/.claude/projects` exists and has sessions, it's CLI; otherwise, if `recent_chats` is available, it's web.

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

## 6. Web edition (claude.ai)
Built from the user's claude.ai chat history instead of local agent logs. There are no agents, projects, tools, tokens or git here, so those cards are replaced by **topics** ("assuntos no repeat"), an **ideas graveyard** (startup/side-project ideas of the year + a flip card for idea #1) and a **ghost** card (longest gap without chatting, shown only if ≥ 21 days).
Same rule: **no spoilers in chat**.

1. **Ask** only what's missing (one question at most): the year (default current). Use the user's time zone from context for `--tz`.
2. **Gather** with `recent_chats` (n=20), paging backwards with `before` = the oldest `updated_at` of the previous page and `after` = Jan 1 of the year, until a page returns nothing or crosses into the previous year. Here the year *is* the task, so go past the usual ~5-page limit. Write `wrapped-out/chats.jsonl`, one line per conversation:
   `{"t": "<updated_at>", "topic": "<label>", "title": "<title>"}`
   Pick 5–7 short topic labels in the user's language that fit *their* year (e.g. "Faculdade", "Linux & setup", "Startups & ideias", "Dinheiro"); assign each chat from its title/summary. File health, mental-health or other sensitive chats under a neutral label ("Vida & curiosidades") and never surface them on cards.
3. **Collect**: `python3 "$SKILL_DIR/wrapped.py" collect-web --year YEAR --chats wrapped-out/chats.jsonl --tz <IANA tz> --out wrapped-out`
   Hours come from each chat's *last* update, so the clock card is an approximation; say so once at the end.
4. **Vibes**: write `wrapped-out/vibes.json` yourself (no Haiku subagent needed; you already read the summaries). Every line must rest on something real in the history; quotes must be real user messages (≤110 chars). Same safety rules as section 3: no secrets, no private people's names beyond what the user named as collaborators, nothing sensitive.
   ```json
   {"persona": {"name": "", "desc": ""},
    "relationship": {"status": "", "why": ""},
    "code_age": {"age": 47, "why": "", "note": "optional tiny line"},
    "quote_of_year": {"text": "", "context": ""},
    "roasts": ["", "", ""],
    "ideas": {"count": 15, "list": [["Idea name", "status ≤30 chars + emoji"]], "note": "fun fact ≤110", "back": "back of the #1 idea card ≤140"},
    "captions": {"intro": "", "chats": "", "days": "", "topics": "", "ghost": ""}}
   ```
   `ideas.list`: up to 5 ideas, #1 = the one that kept coming back or that Claude judged strongest; omit `ideas` entirely if the year had none. A long gap followed by a comeback suits "Divorciado(a) e voltando".
5. **Render**: `python3 "$SKILL_DIR/wrapped.py" render --out wrapped-out` (picks `viewer-web.html` because `stats.json` has `"mode": "web"`; PNGs only for cards that have data).
6. **Deliver**: publish `index.html` + `data.js` + the `stickers/*.svg` the cards use as one artifact (relative paths work; the "Baixar card" button is gone because artifact frames block downloads), and send the PNGs zipped. Without an artifact tool, send `index.html` and the zip.
