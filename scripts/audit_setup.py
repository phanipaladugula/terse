#!/usr/bin/env python3
"""Terse setup audit. READ-ONLY: inspects your Claude Code setup and usage, changes nothing.

Finds:
  * every MCP server you have configured (user, project-local, .mcp.json, Claude Desktop),
    and how often each was actually called in your transcripts
  * settings that make sessions expensive (huge auto-compact window, tool search off, ...)
  * oversized CLAUDE.md files that ride along in every turn
  * usage patterns from your transcripts (long sessions, subagents, screenshots)

Each finding carries evidence, an honest impact estimate, the quality risk, and (if it can be
fixed automatically) an `op` that scripts/apply_setup.py can apply after the user agrees.

usage: audit_setup.py [--days 30] [--json out.json]     (default json: ~/.claude/terse-state/audit.json)
"""
import argparse, glob, json, os, re, sys, time
from collections import Counter

HOME = os.path.expanduser("~")
CLAUDE_JSON = os.path.join(HOME, ".claude.json")
SETTINGS = os.path.join(HOME, ".claude", "settings.json")
DESKTOP = os.path.join(HOME, "Library", "Application Support", "Claude", "claude_desktop_config.json")
PROJECTS = os.path.join(HOME, ".claude", "projects")
STATE = os.path.join(HOME, ".claude", "terse-state")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def load_json(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def mcp_usage(days):
    """Count tool calls per MCP server name in transcripts (fast regex scan)."""
    cut = time.time() - days * 86400 if days else 0
    pat = re.compile(rb'"type":"tool_use","id":"[^"]+","name":"mcp__([^"]+?)__')
    calls, last = Counter(), {}
    for f in glob.glob(PROJECTS + "/**/*.jsonl", recursive=True):
        mt = os.path.getmtime(f)
        if mt < cut:
            continue
        try:
            data = open(f, "rb").read()
        except OSError:
            continue
        for m in pat.finditer(data):
            n = m.group(1).decode()
            calls[n] += 1
            last[n] = max(last.get(n, 0), mt)
    return calls, last


def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def find_mcp_servers():
    """Return list of {name, scope, file, path(list of keys), project}."""
    out = []
    cj = load_json(CLAUDE_JSON) or {}
    for n in (cj.get("mcpServers") or {}):
        out.append({"name": n, "scope": "user (all projects)", "file": CLAUDE_JSON, "path": ["mcpServers", n]})
    project_dirs = []
    for proj, v in (cj.get("projects") or {}).items():
        project_dirs.append(proj)
        for n in (v.get("mcpServers") or {}):
            out.append({"name": n, "scope": f"local: {proj}", "file": CLAUDE_JSON, "path": ["projects", proj, "mcpServers", n], "project": proj})
    for proj in project_dirs:
        p = os.path.join(proj, ".mcp.json")
        d = load_json(p)
        for n in ((d or {}).get("mcpServers") or {}):
            out.append({"name": n, "scope": f"project file (shared via git): {p}", "file": p, "path": ["mcpServers", n], "project": proj, "shared": True})
    dd = load_json(DESKTOP) or {}
    for n in (dd.get("mcpServers") or {}):
        out.append({"name": n, "scope": "Claude Desktop app", "file": DESKTOP, "path": ["mcpServers", n]})
    return out


def claude_md_files():
    cj = load_json(CLAUDE_JSON) or {}
    cands = [os.path.join(HOME, ".claude", "CLAUDE.md")]
    for proj in (cj.get("projects") or {}):
        cands += [os.path.join(proj, "CLAUDE.md"), os.path.join(proj, ".claude", "CLAUDE.md")]
    out = []
    for p in cands:
        if os.path.isfile(p):
            txt = open(p, errors="ignore").read()
            out.append({"file": p, "lines": txt.count("\n") + 1, "tokens_est": len(txt) // 4})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=float, default=30)
    ap.add_argument("--json", default=os.path.join(STATE, "audit.json"))
    a = ap.parse_args()
    findings = []
    add = lambda **f: findings.append(f)

    # ---------- MCP servers ----------
    calls, last = mcp_usage(a.days)
    used_norm = {norm(k): (v, last[k]) for k, v in calls.items()}
    servers = find_mcp_servers()
    for s in servers:
        n = norm(s["name"])
        c, lt = used_norm.get(n, (0, 0))
        s["calls"] = c
        s["last_used"] = time.strftime("%Y-%m-%d", time.localtime(lt)) if lt else None
        if c == 0:
            risk = "none if you really don't use it; re-add any time with `claude mcp add`"
            if s.get("shared"):
                risk += ". This file is shared with your team via git, so removing it affects them too"
            add(id=f"mcp-remove:{s['name']}@{s['scope'][:40]}", category="MCP server",
                title=f"Remove unused MCP server '{s['name']}' ({s['scope']})",
                evidence=f"0 tool calls in the last {a.days:g} days",
                impact="low-medium: fewer tool names in every session's prompt and faster startup; large token wins only if tool search is off",
                quality_risk=risk,
                op={"op": "remove_key", "file": s["file"], "path": s["path"]})
        elif c < 5:
            add(id=f"mcp-review:{s['name']}@{s['scope'][:40]}", category="MCP server",
                title=f"Rarely used MCP server '{s['name']}' ({s['scope']})",
                evidence=f"{c} calls in {a.days:g} days, last {s['last_used']}",
                impact="low", quality_risk="you lose it until re-added",
                op={"op": "remove_key", "file": s["file"], "path": s["path"]})
    # ---------- settings ----------
    st = load_json(SETTINGS) or {}
    env = st.get("env") or {}
    if str(env.get("ENABLE_TOOL_SEARCH", "")).lower() == "false":
        add(id="setting:tool-search", category="Setting", title="Tool search is OFF: every MCP tool schema is loaded upfront",
            evidence="settings.json env ENABLE_TOOL_SEARCH=false",
            impact="medium-high with many MCP servers", quality_risk="none (tools load on demand)",
            op={"op": "delete_key", "file": SETTINGS, "path": ["env", "ENABLE_TOOL_SEARCH"]})
    if env.get("DISABLE_AUTO_COMPACT") or env.get("DISABLE_COMPACT"):
        add(id="setting:autocompact-off", category="Setting", title="Auto-compact is disabled",
            evidence="DISABLE_AUTO_COMPACT / DISABLE_COMPACT set", impact="high in long sessions",
            quality_risk="compaction summarizes old turns", op={"op": "delete_key", "file": SETTINGS, "path": ["env", "DISABLE_AUTO_COMPACT"]})
    if st.get("model") in ("opus", "claude-opus-5-5") and not env.get("CLAUDE_CODE_SUBAGENT_MODEL"):
        add(id="setting:subagent-model", category="Setting",
            title="Subagents inherit Opus (optional: route them to Sonnet)",
            evidence=f"default model '{st.get('model')}', no CLAUDE_CODE_SUBAGENT_MODEL",
            impact="depends on subagent share (see usage findings)",
            quality_risk="REAL: Sonnet subagents may be weaker on hard implementation work. Terse's scout agent already uses Sonnet for read-only exploration; only choose this if most of your subagents are search/review",
            op={"op": "set_key", "file": SETTINGS, "path": ["env", "CLAUDE_CODE_SUBAGENT_MODEL"], "value": "sonnet"})

    # ---------- usage patterns ----------
    try:
        import analyze_usage as A
        ss = A.load(a.days)
        r = A.summarize(ss) if ss else None
    except Exception as e:  # analyzer optional
        r, ss = None, []
    if r:
        big = r["ctx_buckets"].get("300-600k", 0) + r["ctx_buckets"].get(">600k", 0)
        over600 = r["ctx_buckets"].get(">600k", 0)
        if over600 >= 0.05 and st.get("autoCompactWindow") in (None, 1000000):
            add(id="setting:autocompact-window", category="Setting",
                title="Sessions run up to the 1M window before compacting",
                evidence=f"{over600:.0%} of all input was sent on turns already over 600k context ({big:.0%} over 300k)",
                impact="high: each turn's cost scales with context size",
                quality_risk="low-medium: compaction summarizes older turns earlier (400k is Claude Code's own default)",
                op={"op": "set_key", "file": SETTINGS, "path": ["autoCompactWindow"], "value": 400000})
        if r["subagent_share"] > 0.3:
            add(id="info:subagents", category="Usage", title=f"Subagents are {r['subagent_share']:.0%} of your cost",
                evidence=f"{r['sessions_sub']} subagent runs in {a.days:g} days",
                impact="high", quality_risk="n/a: habit, not a setting",
                advice="Delegate only broad searches or truly parallel work; use terse:scout for read-only exploration; resume agents with SendMessage instead of spawning new ones.")
        png = sum(s["tool_bytes"].get("Read", 0) for s in ss)
        if r["share"].get("cr", 0) > 0.6:
            add(id="info:long-sessions", category="Usage",
                title=f"{r['share']['cr']:.0%} of cost is re-reading context; avg {A.fmt(r['avg_context_per_turn'])} per turn",
                evidence=f"{r['turns']:,} turns, median peak {A.fmt(r['median_peak_ctx'])}",
                impact="high", quality_risk="n/a: habit",
                advice="Start a new session per task; when Terse says 'checkpoint saved', /clear.")
        if r["tool_result_mb"].get("Read", 0) > 200:
            add(id="info:screenshots", category="Usage", title="Large file/image reads pile up in context",
                evidence=f"{r['tool_result_mb']['Read']:.0f} MB of Read output in {a.days:g} days",
                impact="medium", quality_risk="n/a: habit",
                advice="Prefer DOM/a11y/computed-style data over screenshots; crop images; read files with offset/limit.")

    # ---------- CLAUDE.md ----------
    for m in claude_md_files():
        if m["lines"] > 200 or m["tokens_est"] > 4000:
            add(id=f"info:claudemd:{m['file']}", category="CLAUDE.md",
                title=f"Large CLAUDE.md ({m['lines']} lines, ~{m['tokens_est']//1000}k tokens): {m['file']}",
                evidence="loaded into every session of that project", impact="low-medium (it is cached, but re-read each turn)",
                quality_risk="medium if you cut rules Claude needs: move reference sections to separate docs instead of deleting",
                advice="Keep must-follow rules (<200 lines); move long references to docs/ files Claude reads on demand.")

    report = {"generated": time.strftime("%Y-%m-%d %H:%M"), "days": a.days, "mcp_servers": servers,
              "usage": {k: r[k] for k in ("turns", "share", "subagent_share", "avg_context_per_turn", "median_peak_ctx")} if r else None,
              "findings": findings}
    os.makedirs(os.path.dirname(a.json), exist_ok=True)
    json.dump(report, open(a.json, "w"), indent=1, default=str)

    # human summary
    print(f"Terse setup audit (read-only) — last {a.days:g} days — saved to {a.json}\n")
    print("MCP servers configured:")
    for s in sorted(servers, key=lambda s: -s["calls"]):
        print(f"  {s['calls']:6} calls  {s['name']:28} {s['scope']}" + (f"  (last {s['last_used']})" if s["last_used"] else ""))
    print(f"\nFindings ({len(findings)}):")
    for i, f in enumerate(findings, 1):
        fix = "auto-fixable" if f.get("op") else "advice"
        print(f"  [{i}] ({f['category']}, {fix}) {f['title']}\n      evidence: {f['evidence']}\n      impact: {f['impact']} | quality risk: {f['quality_risk']}")
        if f.get("advice"):
            print(f"      advice: {f['advice']}")


if __name__ == "__main__":
    main()
