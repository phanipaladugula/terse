---
name: terse
description: Audit and cut Claude Code token usage without lowering output quality or speed. Use when the user asks why tokens/limits run out fast, "where did my tokens go", "reduce token usage", "token audit", "make Claude cheaper", or wants to check whether Terse is saving tokens (before/after proof).
---

# Terse — token audit and tuning

Terse's hooks already run in every session: they inject the efficiency rules, warn as context grows, nudge long-running subagents to report back, and restore `.terse/checkpoint.md` after `/clear`. This skill covers the parts that need you to look at the user's actual data.

## 1. Audit (always start here)

Run the bundled analyzer. It reads only local transcripts in `~/.claude/projects` and sends nothing anywhere:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyze_usage.py" --days 30 --top 10
```

(Outside the plugin, find the script with `find ~/.claude/plugins -name analyze_usage.py | head -1`.)

Read the result against this table. Cost units are input-token equivalents: input ×1, cache write ×1.25, cache read ×0.1, output ×5.

| Signal in the report | What it means | Fix |
|---|---|---|
| cache-read is over 60% of cost, and avg context per turn is over 150k | Sessions run too long, so every turn re-reads a huge context | Checkpoint + `/clear` at phase boundaries. Lower the auto-compact window (see section 2). |
| median peak context is over 400k, or sessions reach about 960k | The 1M auto-compact window is on | `/autocompact auto` (400k) or `autoCompactWindow: 300000` |
| subagents are over 30% of cost | Too many subagents, or long-lived ones | Use `terse:scout` for exploration, give narrow briefs, use SendMessage to resume, and keep work inline when it's under about 5 tool calls |
| Opus dominates the subagent model mix | Exploration agents inherit Opus | `terse:scout` runs on Sonnet. Optionally set `CLAUDE_CODE_SUBAGENT_MODEL=sonnet` |
| many `.png` reads, or Read output in the GB range | Screenshots pile up in context | Use DOM/a11y/computed-style data, crop images, and look at each one once |
| high Bash output MB | Noisy logs | Pipe through `tail`/`rg`. `BASH_MAX_OUTPUT_LENGTH=15000` |
| many duplicate re-reads | Files read repeatedly | Read with offset/limit and don't re-read unchanged files |
| output is over 25% of cost | Verbose answers | This is rarely the real problem. Only then, tighten answer style |

Report the top 3 causes, each with its number and the exact fix. Skip anything that is under 5% of cost.

## 2. Settings that cut cost with no quality loss

Propose these. Apply them only after the user agrees, and back up `~/.claude/settings.json` first:

```json
{
  "autoCompactWindow": 300000,
  "env": {
    "BASH_MAX_OUTPUT_LENGTH": "15000"
  }
}
```

- `autoCompactWindow` 300k: compaction still happens, just before every turn costs 3× more. Users who checkpoint rarely hit it at all.
- Do NOT switch the main model or effort level just to save tokens. That changes quality, and Terse's promise is the same output for less.
- For subagent-heavy users, `CLAUDE_CODE_SUBAGENT_MODEL=sonnet` is optional. Mention that implementation subagents may want Opus, and let the user decide.
- MCP servers with no calls in 30 days: count them with the analyzer's `top tools` list and offer to remove them.

## 3. Proof (before/after)

After the user has worked with Terse for a few days:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyze_usage.py" --days 60 --split <install-date YYYY-MM-DD>
```

Compare cost per turn, avg context per turn and subagent share. Cost per turn is the fair metric, because total cost depends on how much work was done.

## 4. Checkpoint instead of /compact or /clear

| | /clear | /compact | Terse checkpoint → /clear |
|---|---|---|---|
| Next turn's context | ~base | summary + base (often 30–100k) | base + checkpoint (~3–8k) |
| Keeps goal, decisions, file:line facts | no | partly (generic summary) | yes (structured) |
| When it happens | manual | at the window limit (late, after the expensive turns) | at a phase boundary (early) |
| Cost of doing it | 0 | one full-context summarization pass | one short write |

To checkpoint, use the `terse:checkpoint` skill.
