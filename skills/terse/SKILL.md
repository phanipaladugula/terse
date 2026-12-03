---
name: terse
description: The Terse entry point (/terse). Audit the user's Claude Code setup and token usage (MCP servers with real call counts, settings, CLAUDE.md size, long sessions, subagents, screenshots), show evidence, ASK which changes to make, and apply only the chosen ones with backups and undo. Use when the user types /terse, says "terse setup", "audit my setup/tokens", "where did my tokens go", "reduce token usage", "remove unused MCPs", or wants before/after proof.
---


# /terse: audit, ask, then change

The rule for this whole skill: **change nothing without the user's explicit choice.** Show evidence, be honest about impact and quality risk, and let them pick.

## Step 1: run the read-only audit

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/audit_setup.py" --days 30
```

(Outside the plugin: `find ~/.claude/plugins -name audit_setup.py | head -1`.) It changes nothing. It prints the configured MCP servers with real call counts, then numbered findings, and saves `~/.claude/terse-state/audit.json`. Scanning transcripts can take up to a minute.

## Step 2: explain the findings briefly and honestly

Show a compact summary:
- **MCP servers:** a table of name, where it's configured, calls in 30 days, last used.
- **Findings:** for each one, what it is, the evidence (numbers), the expected impact, and the quality risk.

Be honest about impact:
- Removing an unused MCP server is mostly cleanup. With tool search on (the default), it saves a little prompt space and some startup time. It is not a big token win. Say so.
- The big wins are usually habits: shorter sessions, fewer and narrower subagents, fewer screenshots. A config change can't fix those, so present them as advice.
- Never claim a percentage you haven't measured. If you mention one, cite its source: the audit numbers, or `scripts/simulate.py` (a projection).

## Step 3: ask the user to choose

Use the AskUserQuestion tool with `multiSelect: true`. Ask at most 4 questions, grouped like this:
1. **"Which unused MCP servers should I remove?"** Each option is one server, labeled with its call count and scope. Servers in a project `.mcp.json` are shared with the team via git; say so in the option's description.
2. **"Which settings should I change?"** Use the auto-fixable setting findings, each with its quality risk in the description.
3. Optional: **"Which habits do you want Terse to remind you about?"** Use the advice findings. These are reminders only, with nothing to apply.

With more than 4 options in a group, pick the 4 with the strongest evidence and mention that the rest exist. If AskUserQuestion isn't available, list the numbered findings and ask the user to reply with numbers.

Never pre-select a choice. If the user picks nothing, apply nothing.

## Step 4: apply only the chosen findings

Map the choices back to finding numbers. Do a dry run first and show its output:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/apply_setup.py" --ids 2,5 --dry-run
```

Then apply:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/apply_setup.py" --ids 2,5
```

It backs up every file it touches to `~/.claude/terse-state/backups/<timestamp>/` before changing anything. Tell the user:
- what changed, file by file;
- that they need to restart Claude Code, and the Claude desktop app too if its config changed;
- the undo command: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/apply_setup.py" --undo`

Connectors added in claude.ai (Gmail, Drive, Slack, …) are not in local config. To remove them, the user goes to claude.ai → Settings → Connectors. Just say that; don't try to edit them.

## Step 5: set a baseline for proof

Tell the user the date the changes were made, and how to check the effect after a week:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/analyze_usage.py" --days 30 --split <that date>
```

The fair metric is cost per turn and average context per turn, not total spend.

## If the user only asked a question

If the user typed `/terse` followed by a specific question (for example "/terse why is my usage high"), still run the audit in Step 1, but answer the question from its numbers. Offer the choose-and-apply steps; don't force them.

## Reference: checkpoint vs /compact vs /clear

| | /clear | /compact | Terse checkpoint → /clear |
|---|---|---|---|
| Next turn's context | ~base | summary + base (often 30–100k) | base + checkpoint (~3–8k) |
| Keeps goal, decisions, file:line facts | no | partly (generic summary) | yes (structured) |
| When it happens | manual | at the window limit (late, after the expensive turns) | at a phase boundary (early) |
| Cost of doing it | 0 | one full-context summarization pass | one short write |

To checkpoint, use the `terse:checkpoint` skill.
