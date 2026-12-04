#!/usr/bin/env python3
"""Claude Wrapped: collect local AI-agent history into stats, then render story cards.

  python3 wrapped.py collect [--year 2026] [--claude-ai EXPORT.zip|dir] [--hide-projects] [--out DIR]
  python3 wrapped.py collect-web --chats chats.jsonl [--year 2026] [--tz America/Sao_Paulo] [--out DIR]
  python3 wrapped.py render  [--out DIR]          # builds DIR/index.html (viewer) + DIR/cards/*.png

collect-web is the claude.ai edition: no local agent data, just one JSON line per conversation
({"t": "<updated_at ISO>", "topic": "<label>", "title": "..."}) gathered by the agent from chat history.

Stdlib only. Nothing leaves the machine; samples.txt is for the local Haiku "vibes" pass.
"""
import argparse, collections, datetime as dt, glob, json, os, random, re, shutil, sqlite3, subprocess, sys, zipfile

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
C = collections.Counter

# ---------- helpers ----------
def ts(s):
    try:
        if isinstance(s, (int, float)):
            return dt.datetime.fromtimestamp(s / 1000 if s > 1e12 else s).astimezone()
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone()
    except Exception:
        return None

def jsonl(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except Exception:
                    pass
    except OSError:
        return

def proj_name(cwd):
    if not cwd:
        return None
    p = cwd.rstrip("/")
    for marker in ("/.t3/worktrees/", "/.claude/worktrees/", "/worktrees/"):
        if marker in p:
            return p.split(marker, 1)[1].split("/")[0]
    if "/.t3/scratch/" in p or p.startswith("/tmp"):
        return "scratch"
    if p == HOME:
        return "~"
    return os.path.basename(p)

SECRET = re.compile(r"(sk-[\w-]{10,}|gh[pousr]_\w{20,}|AKIA\w{12,}|eyJ[\w-]{20,}\.[\w-]+|[A-Za-z0-9+/_-]{40,}|\S+@\S+\.\w+)")
def redact(t):
    return SECRET.sub("[…]", t)

NOISE = ("<command-message>", "<local-command", "<system-reminder", "Caveat:", "<task-notification", "<environment_context",
         "<user_instructions", "# AGENTS.md", "<INSTRUCTIONS", "<permissions", "<user_shell_command", "<turn_aborted", "<subagent")
def clean_prompt(t):
    t = re.sub(r"<command-name>(.*?)</command-name>.*", r"\1", t, flags=re.S)
    t = re.sub(r"</?USER_REQUEST>", "", t)
    t = re.sub(r"<pasted_content.*?</pasted_content>", "", t, flags=re.S)
    t = re.sub(r"<t3_context.*?</t3_context>", "", t, flags=re.S)
    t = re.sub(r"\[Attached image.*?\]|\[Image[^\]]*\]", "", t)
    return t.strip()

EXT_LANG = {"ts": "TypeScript", "tsx": "TypeScript", "js": "JavaScript", "jsx": "JavaScript", "mjs": "JavaScript", "py": "Python",
            "rs": "Rust", "go": "Go", "php": "PHP", "rb": "Ruby", "java": "Java", "kt": "Kotlin", "swift": "Swift", "dart": "Dart",
            "c": "C", "h": "C", "cpp": "C++", "cs": "C#", "sh": "Shell", "zsh": "Shell", "sql": "SQL", "html": "HTML", "css": "CSS",
            "scss": "CSS", "vue": "Vue", "svelte": "Svelte", "md": "Markdown", "json": "JSON", "yml": "YAML", "yaml": "YAML",
            "toml": "TOML", "ex": "Elixir", "exs": "Elixir", "zig": "Zig", "lua": "Lua", "astro": "Astro", "prisma": "Prisma"}
# ponytail: "birth year" of each language drives a playful code age; not science.
LANG_YEAR = {"C": 1972, "SQL": 1974, "Shell": 1989, "Python": 1991, "HTML": 1993, "PHP": 1995, "Java": 1995, "JavaScript": 1995,
             "Ruby": 1995, "CSS": 1996, "C++": 1985, "C#": 2000, "JSON": 2001, "YAML": 2001, "Markdown": 2004, "Go": 2009,
             "Kotlin": 2011, "Dart": 2011, "TypeScript": 2012, "Elixir": 2012, "TOML": 2013, "Vue": 2014, "Swift": 2014,
             "Rust": 2015, "Lua": 1993, "Zig": 2016, "Svelte": 2016, "Prisma": 2019, "Astro": 2021}

FUNNY = {
    "por_favor": r"\bpor favor\b|\bpfv\b|\bpls\b|\bplease\b",
    "obrigado": r"\bobrigad|\bvaleu\b|\bthanks?\b|\bthank you\b|\bvlw\b",
    "desculpa": r"\bdesculp|\bsorry\b|\bfoi mal\b|\bperdão\b",
    "palavrao": r"\b(porra|caralho|merda|pqp|fdp|cacete|puta|fuck\w*|shit|wtf|bosta)\b",
    "risada": r"\b(k{3,}|(?:ha){2,}h?|(?:rs){2,}|lol|lmao)\b",
    "frustracao": r"\b(errado|não funcionou|nao funcionou|ainda não|ainda nao|de novo|wrong|broken|quebrou|não era isso|nao era isso|não é isso)\b",
    "ultrathink": r"\bultrathink\b",
}
ONE_WORD = {"ok", "sim", "s", "continue", "continua", "segue", "vai", "go", "yes", "y", "prossiga", "pode", "manda", "bora", "isso"}
AGREE = re.compile(r"absolutely right|you're right|tem (toda )?razão|você tem razão|voce tem razao|boa pegada|good catch", re.I)

class S:
    def __init__(s, year):
        s.year = year
        s.prompts = []          # (datetime, source, project, text)
        s.events = []           # datetimes of any activity (for minutes)
        s.tools, s.models, s.langs, s.skills, s.subagents, s.mcp = C(), C(), C(), C(), C(), C()
        s.tokens = C()
        s.sessions = C()
        s.agree = 0
        s.interrupts = 0
        s.extra = {}

    def inyear(s, d):
        return d is not None and d.year == s.year

# ---------- sources ----------
def claude_code(s):
    seen = set()
    for path in glob.glob(f"{HOME}/.claude/projects/**/*.jsonl", recursive=True):
        if "/subagents/" in path:
            continue
        sess = False
        for e in jsonl(path):
            if e.get("uuid") in seen:
                continue
            seen.add(e.get("uuid"))
            d = ts(e.get("timestamp"))
            if not s.inyear(d) or e.get("isSidechain"):
                continue
            t, m = e.get("type"), e.get("message") or {}
            if t not in ("user", "assistant"):
                continue
            s.events.append(d)
            sess = True
            content = m.get("content")
            if t == "user" and not e.get("isMeta"):
                texts = [content] if isinstance(content, str) else \
                    [b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
                if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                    continue
                for txt in texts:
                    if txt.startswith("[Request interrupted"):
                        s.interrupts += 1
                    elif txt and not txt.startswith(NOISE):
                        s.prompts.append((d, "Claude Code", proj_name(e.get("cwd")), clean_prompt(txt)))
            elif t == "assistant":
                if m.get("model") and not m["model"].startswith("<"):
                    s.models[m["model"]] += 1
                u = m.get("usage") or {}
                s.tokens["Claude Code"] += sum(u.get(k) or 0 for k in ("input_tokens", "output_tokens",
                                               "cache_read_input_tokens", "cache_creation_input_tokens"))
                for b in content if isinstance(content, list) else []:
                    if b.get("type") == "text" and AGREE.search(b.get("text", "")):
                        s.agree += 1
                    if b.get("type") != "tool_use":
                        continue
                    name, inp = b.get("name", ""), b.get("input") or {}
                    if name.startswith("mcp__"):
                        srv = name.split("__")[1]
                        s.mcp[srv] += 1
                        name = f"MCP · {srv}"
                    s.tools[name] += 1
                    if name == "Skill":
                        s.skills[inp.get("skill", "?")] += 1
                    if name in ("Agent", "Task"):
                        s.subagents[inp.get("subagent_type") or "general-purpose"] += 1
                    fp = inp.get("file_path") or ""
                    if name in ("Edit", "Write", "MultiEdit") and "." in fp:
                        lang = EXT_LANG.get(fp.rsplit(".", 1)[1].lower())
                        if lang:
                            s.langs[lang] += 1
        if sess:
            s.sessions["Claude Code"] += 1

def codex(s):
    for path in glob.glob(f"{HOME}/.codex/sessions/**/*.jsonl", recursive=True) + glob.glob(f"{HOME}/.codex/archived_sessions/**/*.jsonl", recursive=True):
        cwd, tok, any_ = None, 0, False
        for e in jsonl(path):
            d, p = ts(e.get("timestamp")), e.get("payload") or {}
            if not s.inyear(d):
                continue
            any_ = True
            s.events.append(d)
            t = e.get("type")
            if t == "session_meta":
                cwd = p.get("cwd")
            elif t == "turn_context":
                cwd = p.get("cwd") or cwd
                if p.get("model"):
                    s.models[p["model"]] += 1
            elif t == "event_msg" and p.get("type") == "token_count":
                tok = max(tok, ((p.get("info") or {}).get("total_token_usage") or {}).get("total_tokens") or 0)
            elif t == "response_item":
                pt = p.get("type")
                if pt in ("function_call", "custom_tool_call", "local_shell_call", "web_search_call"):
                    s.tools[f"codex · {p.get('name') or pt}"] += 1
                elif pt == "message":
                    for b in p.get("content") or []:
                        txt = b.get("text") or ""
                        if p.get("role") == "user" and b.get("type") == "input_text" and txt and not txt.lstrip().startswith(NOISE):
                            s.prompts.append((d, "Codex", proj_name(cwd), clean_prompt(txt)))
                        elif p.get("role") == "assistant" and AGREE.search(txt):
                            s.agree += 1
        if any_:
            s.sessions["Codex"] += 1
            s.tokens["Codex"] += tok

def antigravity(s):
    for path in glob.glob(f"{HOME}/.gemini/antigravity-cli/brain/*/.system_generated/logs/chunks/transcript_full/*.jsonl"):
        any_ = False
        for e in jsonl(path):
            d = ts(e.get("created_at"))
            if not s.inyear(d):
                continue
            any_ = True
            s.events.append(d)
            typ = e.get("type", "")
            if typ == "USER_INPUT":
                txt = clean_prompt(e.get("content") or "")
                if txt and not txt.startswith(NOISE):
                    s.prompts.append((d, "Antigravity", "antigravity", txt))
            elif e.get("source") == "MODEL" and typ not in ("PLANNER_RESPONSE", "GENERIC"):
                s.tools[f"agy · {typ.lower()}"] += 1
            if typ == "PLANNER_RESPONSE" and AGREE.search(e.get("content") or ""):
                s.agree += 1
        if any_:
            s.sessions["Antigravity"] += 1
    # IDE conversations are encrypted .pb; count them by mtime only
    for path in glob.glob(f"{HOME}/.gemini/antigravity/conversations/*.pb"):
        d = dt.datetime.fromtimestamp(os.path.getmtime(path)).astimezone()
        if s.inyear(d):
            s.sessions["Antigravity"] += 1
            s.events.append(d)

def t3(s):
    db = f"{HOME}/.t3/userdata/statev2.sqlite"
    if not os.path.exists(db):
        return
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        y = str(s.year)
        q = lambda sql: con.execute(sql, (y,)).fetchone()[0]
        s.extra["t3"] = {
            "threads": q("select count(*) from projection_threads where substr(created_at,1,4)=?"),
            "projects": q("select count(*) from projection_projects where substr(created_at,1,4)=?"),
            "messages": q("select count(*) from projection_thread_messages where role='user' and substr(created_at,1,4)=?"),
        }
        s.sessions["T3 Code"] = s.extra["t3"]["threads"]
    except Exception as ex:
        print("t3: skipped:", ex, file=sys.stderr)

def _convs(src, raw=None, name=""):
    """Yield conversation dicts (with chat_messages) from a .json/.jsonl, a .zip (old single export or the
    newer multi-zip export: conversations-000.zip, design_chats-000.zip…), or a folder of those."""
    if raw is None and os.path.isdir(src):
        for f in sorted(glob.glob(os.path.join(src, "**", "*"), recursive=True)):
            if f.endswith((".zip", ".json", ".jsonl")):
                yield from _convs(f)
        return
    name = name or src
    if name.endswith(".zip"):
        import io
        with zipfile.ZipFile(io.BytesIO(raw) if raw is not None else src) as z:
            for n in z.namelist():
                if n.endswith((".json", ".jsonl", ".zip")):
                    yield from _convs(src, z.read(n), n)
        return
    if not name.endswith((".json", ".jsonl")):
        return
    text = (raw if raw is not None else open(src, "rb").read()).decode("utf-8", "replace")
    try:
        docs = [json.loads(text)]
    except ValueError:
        docs = [json.loads(l) for l in text.splitlines() if l.strip().startswith("{")]
    stack = docs
    while stack:  # walk until we hit dicts that look like conversations
        d = stack.pop()
        if isinstance(d, list):
            stack.extend(d)
        elif isinstance(d, dict):
            if isinstance(d.get("chat_messages"), list):
                yield d
            else:
                stack.extend(v for v in d.values() if isinstance(v, (list, dict)))

def claude_ai(s, src):
    if not src:
        return
    data = list(_convs(src))
    for conv in data or []:
        any_ = False
        for m in conv.get("chat_messages") or []:
            d = ts(m.get("created_at"))
            if not s.inyear(d):
                continue
            any_ = True
            s.events.append(d)
            txt = m.get("text") or " ".join(b.get("text", "") for b in m.get("content") or [] if isinstance(b, dict))
            if m.get("sender") == "human" and txt.strip():
                s.prompts.append((d, "claude.ai", "claude.ai", clean_prompt(txt)))
            elif AGREE.search(txt):
                s.agree += 1
        if any_:
            s.sessions["claude.ai"] += 1

def git_stats(s):
    emails = set()
    for k in ("user.email", "user.name"):
        r = subprocess.run(["git", "config", "--global", k], capture_output=True, text=True)
        if r.stdout.strip():
            emails.add(r.stdout.strip())
    repos = set()
    for root, dirs, _ in os.walk(HOME):
        depth = root[len(HOME):].count(os.sep)
        if ".git" in dirs:
            repos.add(root)
        dirs[:] = [d for d in dirs if depth < 4 and not d.startswith(".") and d not in ("node_modules", "vendor", "target", "dist", "build", "venv")]
    seen, commits, coauth, add, rem, per_repo = set(), 0, 0, 0, 0, C()
    for r in repos:
        args = ["git", "-C", r, "log", "--all", f"--since={s.year}-01-01", f"--until={s.year + 1}-01-01", "--numstat",
                "--format=@@%H\x1f%(trailers:key=Co-authored-by,valueonly,separator=;)"]
        args += [f"--author={e}" for e in emails]
        out = subprocess.run(args, capture_output=True, text=True, errors="replace").stdout
        cur = None
        for line in out.splitlines():
            if line.startswith("@@"):
                h, co = (line[2:].split("\x1f") + [""])[:2]
                cur = h not in seen
                if cur:
                    seen.add(h); commits += 1; per_repo[os.path.basename(r)] += 1
                    coauth += bool(re.search(r"claude|anthropic|codex|openai|gemini|antigravity", co, re.I))
            elif cur and "\t" in line:
                a, b, _ = line.split("\t", 2)
                add += int(a) if a.isdigit() else 0
                rem += int(b) if b.isdigit() else 0
    s.extra["git"] = {"repos": len([r for r in per_repo if per_repo[r]]), "commits": commits, "ai_coauthored": coauth,
                      "lines_added": add, "lines_removed": rem, "top_repos": per_repo.most_common(5)}

# ---------- derived ----------
def active_minutes(events):
    ev = sorted(events)
    # ponytail: a gap <= 10 min counts as "together"; tune GAP if numbers look off.
    GAP = 600
    return int(sum(min((b - a).total_seconds(), GAP) for a, b in zip(ev, ev[1:]) if (b - a).total_seconds() <= GAP) / 60)

def streak(days):
    best = cur = 0; prev = None; best_end = None
    for d in sorted(days):
        cur = cur + 1 if prev and (d - prev).days == 1 else 1
        if cur > best:
            best, best_end = cur, d
        prev = d
    return best, best_end

def relationship(st):
    share = st["sources"][0][1] / max(1, st["prompts"]) if st["sources"] else 1
    fr = (st["funny"]["frustracao"] + st["funny"]["palavrao"] + st["interrupts"]) / max(1, st["prompts"])
    if fr > 0.08: return "É complicado"
    if len(st["sources"]) > 1 and share < 0.7: return "Relacionamento aberto"
    if st["streak"] >= 30 or st["active_days"] >= 200: return "Casado(a)"
    if st["active_days"] >= 90: return "Namorando sério"
    if st["active_days"] >= 30: return "Ficando"
    return "Conhecendo melhor"

def code_age(langs, year):
    tot = sum(langs.values())
    if not tot:
        return None
    avg = sum(LANG_YEAR.get(l, 2005) * n for l, n in langs.items()) / tot
    return int(round(year - (avg - 16)))  # "age you'd be if you grew up with this stack"

def collect(a):
    s = S(a.year)
    for name, fn in (("Claude Code", claude_code), ("Codex", codex), ("Antigravity", antigravity), ("T3", t3), ("git", git_stats)):
        print(f"· {name}…", file=sys.stderr)
        try:
            fn(s)
        except Exception as ex:
            print(f"  {name} skipped: {ex}", file=sys.stderr)
    if a.claude_ai:
        print("· claude.ai…", file=sys.stderr)
        claude_ai(s, a.claude_ai)

    P = [p for p in s.prompts if p[3]]
    days = C(p[0].date() for p in P)
    hours = C(p[0].hour for p in P)
    wd = C(p[0].weekday() for p in P)
    months = C(p[0].month for p in P)
    projects = C(p[2] for p in P if p[2] and p[2] not in ("~", "scratch"))
    low = [p[3].lower() for p in P]
    funny = {k: sum(len(re.findall(rx, t)) for t in low) for k, rx in FUNNY.items()}
    funny["uma_palavra"] = sum(t.strip(" .!") in ONE_WORD for t in low)
    funny["gritos"] = sum(len(re.sub(r"[^A-Za-z]", "", p[3])) >= 8 and p[3] == p[3].upper() for p in P)
    longest = max(P, key=lambda p: len(p[3]), default=None)
    night = [p for p in P if p[0].hour < 5]
    st_len, st_end = streak(days)
    busiest = days.most_common(1)[0] if days else None
    mins = active_minutes(s.events)
    tok = sum(s.tokens.values())

    if a.hide_projects:
        alias = {p: f"Projeto {chr(65 + i)}" for i, (p, _) in enumerate(projects.most_common())}
        projects = C({alias[p]: n for p, n in projects.items()})
        if "git" in s.extra:
            s.extra["git"]["top_repos"] = [[f"Repo {chr(65 + i)}", n] for i, (_, n) in enumerate(s.extra["git"]["top_repos"])]

    sources = C(p[1] for p in P).most_common()
    first = min(P, key=lambda p: p[0])[0] if P else None
    st = {
        "year": a.year, "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "prompts": len(P), "minutes": mins, "active_days": len(days),
        "streak": st_len, "streak_end": st_end.isoformat() if st_end else None,
        "busiest_day": [busiest[0].isoformat(), busiest[1]] if busiest else None,
        "first_prompt_date": first.date().isoformat() if first else None,
        "hours": [hours.get(h, 0) for h in range(24)], "weekdays": [wd.get(i, 0) for i in range(7)],
        "months": [months.get(m, 0) for m in range(1, 13)],
        "peak_hour": hours.most_common(1)[0][0] if hours else None,
        "night_prompts": len(night), "latest_night": max((p[0].strftime("%H:%M") for p in night), default=None),
        "sources": sources, "sessions": dict(s.sessions),
        "top_projects": projects.most_common(5), "projects_count": len(projects),
        "top_tools": s.tools.most_common(8), "tool_calls": sum(s.tools.values()),
        "models": s.models.most_common(6), "languages": s.langs.most_common(6),
        "skills": s.skills.most_common(5), "subagents": sum(s.subagents.values()), "subagent_types": s.subagents.most_common(3),
        "mcp_servers": s.mcp.most_common(5),
        "tokens": tok, "tokens_by_source": dict(s.tokens),
        "harry_potters": round(tok / 1_450_000, 1),      # whole HP saga ≈ 1.08M words ≈ 1.45M tokens
        "lotr_extended": round(mins / 686, 1),           # LOTR extended trilogy ≈ 686 min
        "agree": s.agree, "interrupts": s.interrupts, "funny": funny,
        "longest_prompt_chars": len(longest[3]) if longest else 0,
        "avg_prompt_chars": int(sum(len(p[3]) for p in P) / max(1, len(P))),
        **s.extra,
    }
    st["relationship"] = relationship(st)
    st["code_age"] = code_age(s.langs, a.year)

    os.makedirs(a.out, exist_ok=True)
    json.dump(st, open(os.path.join(a.out, "stats.json"), "w"), ensure_ascii=False, indent=1, default=str)
    # samples for the Haiku vibes pass (local only, redacted, trimmed)
    pool = [p for p in P if 12 <= len(p[3])]
    random.seed(a.year)
    pick = sorted(random.sample(pool, min(400, len(pool))), key=lambda p: p[0])
    with open(os.path.join(a.out, "samples.txt"), "w") as f:
        for d, src, proj, txt in pick:
            proj = "?" if a.hide_projects else proj
            f.write(f"[{d:%m-%d %H:%M}|{src}|{proj}] {redact(' '.join(txt.split()))[:280]}\n")
    print(f"ok → {a.out}/stats.json + samples.txt ({len(P)} prompts, {len(st['sources'])} fontes)", file=sys.stderr)


# ---------- web edition (claude.ai chat history, gathered by the agent) ----------
def web_relationship(st):
    if st["gap_days"] >= 60: return "Divorciado(a) e voltando"
    if st["streak"] >= 30 or st["active_days"] >= 200: return "Casado(a)"
    if st["active_days"] >= 90: return "Namorando sério"
    if st["active_days"] >= 30: return "Ficando"
    return "Conhecendo melhor"

def collect_web(a):
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(a.tz) if a.tz else None
    rows = []
    for line in open(a.chats, encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        d = ts(r["t"])
        if d is None:
            continue
        d = d.astimezone(tz) if tz else d.astimezone()
        if d.year == a.year:
            rows.append((d, (r.get("topic") or "Outros").strip()))
    if not rows:
        sys.exit("collect-web: no conversations from that year in " + a.chats)
    days = C(d.date() for d, _ in rows)
    hours = C(d.hour for d, _ in rows)
    sd = sorted(days)
    st_len, st_end = streak(sd)
    gap = max((((b - x).days, x, b) for x, b in zip(sd, sd[1:])), default=(0, None, None))
    night = [d for d, _ in rows if d.hour < 5]
    busiest = days.most_common(1)[0]
    st = {
        "mode": "web", "year": a.year, "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "chats": len(rows), "active_days": len(days), "streak": st_len, "streak_end": st_end.isoformat(),
        "busiest_day": [busiest[0].isoformat(), busiest[1]], "first_date": sd[0].isoformat(),
        "gap_days": gap[0], "gap_from": gap[1].isoformat() if gap[1] else None, "gap_to": gap[2].isoformat() if gap[2] else None,
        "hours": [hours.get(h, 0) for h in range(24)], "peak_hour": hours.most_common(1)[0][0],
        "weekdays": [C(d.weekday() for d, _ in rows).get(i, 0) for i in range(7)],
        "months": [C(d.month for d, _ in rows).get(m, 0) for m in range(1, 13)],
        "night": len(night), "latest_night": max((d.strftime("%H:%M") for d in night), default=None),
        "topics": C(t for _, t in rows).most_common(),
    }
    st["relationship"] = web_relationship(st)
    os.makedirs(a.out, exist_ok=True)
    json.dump(st, open(os.path.join(a.out, "stats.json"), "w"), ensure_ascii=False, indent=1)
    print(f"ok → {a.out}/stats.json ({len(rows)} conversas, {len(days)} dias)", file=sys.stderr)

WEB_CARDS = ["intro", "chats", "days", "clock", "topics", "ideas", "topidea", "ghost", "relationship", "codeage",
             "quote", "roast", "persona", "summary"]

def web_cards(st):
    # mirror of the `skip` rules in viewer-web.html, so PNG numbering matches the viewer
    v = st.get("vibes", {}); ideas = (v.get("ideas") or {}).get("list")
    skip = {"topics": not st.get("topics"), "ideas": not ideas, "topidea": not ideas, "ghost": st.get("gap_days", 0) < 21,
            "codeage": (v.get("code_age") or {}).get("age") is None, "quote": not v.get("quote_of_year"), "roast": not v.get("roasts")}
    return [c for c in WEB_CARDS if not skip.get(c)]

# ---------- render ----------
def chrome():
    for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
        if shutil.which(c) or os.path.exists(c):
            return c

CARDS = ["intro", "minutes", "days", "clock", "projects", "topcard", "tools", "agents", "relationship", "codeage",
         "tokens", "git", "manners", "chaos", "agree", "quote", "roast", "persona", "summary"]

def render(a):
    st = json.load(open(os.path.join(a.out, "stats.json")))
    vp = os.path.join(a.out, "vibes.json")
    st["vibes"] = json.load(open(vp)) if os.path.exists(vp) else {}
    with open(os.path.join(a.out, "data.js"), "w") as f:
        f.write("window.WRAPPED=" + json.dumps(st, ensure_ascii=False, default=str) + ";")
    web = st.get("mode") == "web"
    shutil.copy(os.path.join(HERE, "viewer-web.html" if web else "viewer.html"), os.path.join(a.out, "index.html"))
    shutil.copytree(os.path.join(HERE, "stickers"), os.path.join(a.out, "stickers"), dirs_exist_ok=True)
    print(f"viewer → {os.path.abspath(a.out)}/index.html", file=sys.stderr)
    if a.no_png:
        return
    exe = chrome()
    if not exe:
        print("Chrome/Chromium not found: skipping PNGs (viewer still works).", file=sys.stderr)
        return
    os.makedirs(os.path.join(a.out, "cards"), exist_ok=True)
    url = "file://" + os.path.abspath(os.path.join(a.out, "index.html"))
    for i, cid in enumerate(web_cards(st) if web else CARDS, 1):
        png = os.path.abspath(os.path.join(a.out, "cards", f"{i:02d}-{cid}.png"))
        sandbox = ["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []  # root in cloud containers
        subprocess.run([exe, *sandbox, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--window-size=1080,1920", "--virtual-time-budget=6000", f"--screenshot={png}",
                        f"{url}?card={cid}&static=1"], capture_output=True)
        print(("  ✓ " if os.path.exists(png) else "  ✗ ") + os.path.basename(png), file=sys.stderr)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["collect", "collect-web", "render"])
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--out", default="wrapped-out")
    ap.add_argument("--claude-ai", help="claude.ai export: .zip, conversations.json, or a folder with the export zips")
    ap.add_argument("--hide-projects", action="store_true", help="replace project/repo names with letters")
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--chats", help="collect-web: JSONL with one claude.ai conversation per line")
    ap.add_argument("--tz", help="collect-web: IANA time zone for hours/days (default: this machine's)")
    a = ap.parse_args()
    if a.cmd == "collect-web" and not a.chats:
        ap.error("collect-web needs --chats")
    {"collect": collect, "collect-web": collect_web, "render": render}[a.cmd](a)
