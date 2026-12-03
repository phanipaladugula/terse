<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero/hero-dark.svg">
  <img alt="Terse: the context reel. Each turn winds more tape onto the reel and the read head re-reads all of it; the dial climbs. At the threshold the cutter drops, a checkpoint card snaps into the clip, and the next session starts from a thin reel." src="assets/hero/hero-light.svg">
</picture>

# Terse

**Same answers, fewer tokens.** Terse is a Claude Code plugin that goes after the cost driver most token-saving tools don't touch: **every turn re-sends the whole conversation**. A 300k-token session pays for 300k tokens on *every* tool call. Shortening Claude's prose doesn't help much when output is under 10% of the bill.

```
/plugin marketplace add phanipaladugula/terse
/plugin install terse@terse
```

Restart Claude Code, then **start with the audit:**

```
/terse:setup
```

`/terse:setup` audits **your** setup first and changes nothing until you choose:

1. **Read-only audit.** It lists every MCP server you have (user, project, `.mcp.json`, Claude Desktop) with how often each was *actually called* in your transcripts. It also checks your settings (auto-compact window, tool search, subagent model), oversized CLAUDE.md files, and usage patterns (long sessions, subagent share, screenshot pile-up).
2. **Evidence for each finding.** Every finding shows its numbers, an honest impact estimate, and its quality risk.
3. **You pick.** It asks a multi-select question per group. Nothing is pre-selected.
4. **It applies only your picks.** It shows a dry run first, backs up every file it touches, and `apply_setup.py --undo` restores everything.

After that, the hooks run on their own. The only habit Terse asks for is typing `/clear` when it tells you a checkpoint is saved.

## Where Terse can cost *more* (read this)

Measured in this repo's own benchmark, not hidden:

- **Checkpoints in small sessions.** Below ~250k context, a checkpoint + `/clear` costs more than just continuing (**+115%** in the test), because the fresh session re-reads files. That's why the guard stays quiet until 250k. If you `/clear` early on your own, you pay this.
- **The fresh session after a checkpoint is a little slower** for its first few turns (56s vs 49s after `/compact` in the test).
- **Some tasks see no gain.** The codebase question came out **+9%** (within noise at n=2).
- **Removing unused MCP servers is mostly cleanup.** With tool search on (the default), unused servers cost little per turn. Don't expect big savings from that alone.
- **The big projected win (−37%) is a replay projection**, not a measurement. Verify it on your own usage with `analyze_usage.py --split`.

---

## Where the tokens actually go

The tool was built by auditing **141,390 real turns** of the author's own Claude Code history (1,025 sessions) with the bundled analyzer. Cost units weight each token type by its price ratio: input 1×, cache write 1.25×, cache read 0.1×, output 5×.

| Where the cost went | Share | What most "token saver" skills target |
|---|---|---|
| **Re-reading cached context, every turn** | **79%** | ✗ |
| Writing new context to cache | 13% | ✗ |
| Claude's output (prose + code) | 8% | ✓ (Caveman-style terse prose, …) |
| …of which **subagents** | **63%** of everything | ✗ |

Other findings from the same audit:

- **The cost per turn grows with session length.** The average turn carried **282k tokens** of context, and the median session peaked at **572k**. 59% of all input was sent on turns that already carried over 300k.
- **Subagents are just as long-lived.** There were 965 of them, averaging 111 turns at 225k context each.
- **Screenshots pile up.** 11,065 PNG reads (2.7 GB as raw tool output) stayed in context and were re-sent on every later turn.

**So the lever is the size of the context and how long it lives, not the number of words in the answer.** Run the same audit on your own history:

```bash
python3 scripts/analyze_usage.py --days 30
```

## What Terse does

| Piece | How it saves | Quality cost |
|---|---|---|
| **Context guard** (hook, ~40 ms) | Watches the real context size from the transcript. At 150k it plans a checkpoint; at 250k it asks for one at the next safe boundary (tests green, step done). It never stops Claude mid-edit. | none: it only decides *when* |
| **Checkpoint → `/clear` → auto-restore** | The `terse:checkpoint` skill writes a structured `.terse/checkpoint.md` (goal, constraints, state, file:line facts, decisions, next steps, commands). After `/clear`, the SessionStart hook injects it, so the next session starts at ~5–8k tokens instead of 250k+. | designed to keep what `/compact` loses |
| **Subagent guard** | A subagent that passes 160k context is told to report back now. The parent can resume it with `SendMessage`; it doesn't respawn and re-read everything. | none: the work continues, it just stops dragging context |
| **`terse:scout` agent** | Read-only exploration on Sonnet with `maxTurns` and a 150k compaction window. Returns ≤250 words with `file:line` refs, not file dumps. | Sonnet is excellent at search/read; implementation stays on your model |
| **Session rules** (injected once, ~350 tokens) | Batch independent tool calls (fewer turns = fewer full re-reads). grep, then read with offset/limit. Never re-read unchanged files. Pipe noisy logs through `tail`. Crop screenshots and prefer DOM/a11y data. | none |
| **`/terse:setup`** | Audits MCP servers (with real call counts), settings, CLAUDE.md and usage, then **asks** what to change and applies only your picks, with backup and undo. | none: you choose |
| **Analyzer + replay simulator** | Shows *your* biggest leaks, and proves the change afterwards with `--split <install-date>`. | — |

### How it differs from `/compact` and `/clear`

|  | `/clear` | `/compact` | **Terse checkpoint → `/clear`** |
|---|---|---|---|
| Next turn's context | base only | summary + base (often 30–100k) | **base + checkpoint (~5–8k)** |
| Keeps goal, decisions, file:line facts | ✗ everything gone | partly: a generic prose summary | **✓ structured, written for a fresh engineer** |
| When it happens | whenever you remember | at the window limit, *after* the most expensive turns | **early, at a phase boundary** |
| Cost of doing it | 0 | one full-context summarization pass | one short write |
| Re-explaining the task | yes | sometimes | **no: auto-restored** |

## Proof

### 1. Head-to-head benchmark (measured)

`bench/run_bench.py` runs headless Claude Code (`claude -p`) on a generated project with planted bugs, decoys and noisy logs. Each run gets a fresh copy, an identical prompt and the same model, and is **graded automatically**: the test suite must pass, tests must be untouched, the answer must have 5/5 correct facts with no decoys, and the JSON export must match the CSV conventions byte for byte. Cost is Claude Code's own `total_cost_usd`, which includes subagents.

Model: `opus` · 23 graded runs · cost = Claude Code's own `total_cost_usd` (includes subagents) · time = wall clock.

| Scenario | Runs | Quality (pass) | Avg cost | Avg time | Avg turns | Subagents |
|---|---|---|---|---|---|---|
| Bug fix · plain Claude Code | 2 | 2/2 | $0.241 | 22s | 6 | 0.0 |
| Bug fix · Terse | 2 | 2/2 | $0.171 | 20s | 4 | 0.0 |
| Codebase question · plain | 2 | 2/2 | $0.136 | 14s | 3 | 0.0 |
| Codebase question · Terse | 2 | 2/2 | $0.149 | 16s | 4 | 0.0 |
| Small (~50k) session → next phase · keep going (next phase only) | 2 | 2/2 | $0.150 | 31s | 6 | 0.0 |
| Small (~50k) session → next phase · /compact (next phase only) | 2 | 2/2 | $0.324 | 57s | 8 | 0.0 |
| Small (~50k) session → next phase · Terse checkpoint (next phase only) | 2 | 2/2 | $0.341 | 58s | 13 | 0.0 |
| Long session (25–125k measured) → next phase · keep going (next phase only) | 3 | 3/3 | $0.153 | 28s | 6 | 2.0 |
| Long session (25–125k measured) → next phase · /compact (next phase only) | 3 | 3/3 | $0.333 | 49s | 5 | 0.0 |
| Long session (25–125k measured) → next phase · Terse checkpoint (next phase only) | 3 | 3/3 | $0.329 | 56s | 14 | 2.0 |

- **Bug fix · Terse** vs *plain Claude Code*: cost **-29%**, time **-8%**
- **Codebase question · Terse** vs *plain*: cost **+9%**, time **+12%**
- **Small (~50k) session → next phase · Terse checkpoint** vs *keep going*: cost **+127%**, time **+87%**
- **Small (~50k) session → next phase · Terse checkpoint** vs */compact*: cost **+5%**, time **+2%**
- **Long session (25–125k measured) → next phase · Terse checkpoint** vs *keep going*: cost **+115%**, time **+102%**
- **Long session (25–125k measured) → next phase · Terse checkpoint** vs */compact*: cost **-1%**, time **+13%**

<picture><img alt="Benchmark cost per scenario" src="assets/bench.svg"></picture>

**Reading this honestly**
- **Bug fix:** Terse's session rules cut cost **29%** and time **8%** at the same 2/2 pass. It needed 4 turns instead of 6.
- **Codebase question:** +9%, within noise at n=2.
- **Checkpoint vs `/compact`, same history, n=3:** a tie on total cost (**−1%**). Making the checkpoint is **19% cheaper** than `/compact`'s summarization pass ($0.108 vs $0.133), and every run passed the quality gate. What Terse adds over `/compact` is *timing* (it asks at 250k, while auto-compact waits for the window limit) and a structured, file-backed state that survives `/clear`.
- **Keep going was cheapest in these runs, and that's expected.** Claude streamed the big log instead of keeping it all, so these sessions only reached 25–125k per turn. Below ~250k, just continuing beats any reset, which is exactly why Terse's guard stays quiet until 250k. Reproducing 250k+ sessions reliably costs far more than this benchmark's budget, so the evidence for that range is the replay of real history below (−37% projected).
- An earlier version of the checkpoint skill took 6 turns to write and lost to `/compact` ($0.68 vs $0.35). The skill now writes in a single turn. Both runs are kept in `bench/results/` (`opus_long.json` = before the fix, `opus_long_v2.json` = after).

Raw data: [`bench/results/`](bench/results/). Reproduce: `python3 bench/run_bench.py --out results.json --reps 2 --model opus`.


### 2. Replay of real history (projection)

`scripts/simulate.py` replays every real session, turn by turn, under Terse's policy: checkpoint at 250k for main sessions and 160k for subagents. Each checkpoint is charged generously (8k output tokens plus re-caching the new start). Everything else is unchanged.

| Window | Sessions replayed | Real cost units | With Terse policy | Change |
|---|---|---|---|---|
| Last 30 days | 861 (778 subagents) | 4.46 B | 2.82 B | **−37%** |
| All history | 1,025 (965 subagents) | 4.98 B | 3.88 B | **−22%** |

`python3 scripts/simulate.py --days 30` runs the same replay on your own history.

This is a model, not a measurement. It assumes the work after a checkpoint grows context the same way it really did.

### 3. Your own before/after

```bash
python3 scripts/analyze_usage.py --days 60 --split 2026-12-04   # your install date
```

Compare **cost per turn** and **average context per turn**. Those are fair metrics; total spend depends on how much work you did.

## How it compares to other token savers

| Tool | Approach | What it misses for long agentic sessions |
|---|---|---|
| Caveman | Terse prose output | Output is ~8% of cost; its own A/B shows ~8.5% fewer output tokens |
| rtk Bash-rewrite hook | Compresses Bash output | An independent test found no gain at high effort (+7.6% at low); Bash is ~3% of input |
| token-saver | Routes reads to cheap subagents | No session-length or subagent-context cap; no measured proof |
| token-optimizer | Checkpoint/restore around compaction, warnings | Still compacts late; keep-warm pings cost money; no pass-rate study |
| **Terse** | **Caps context size and lifetime for main sessions and subagents, lossless restore, Sonnet scout** | — |

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `TERSE_SOFT_K` | `150` | Main session: plan a checkpoint (k tokens) |
| `TERSE_HARD_K` | `250` | Main session: checkpoint at the next safe boundary |
| `TERSE_SUB_K` | `160` | Subagent: report back now |
| `TERSE_QUIET` | unset | `1` disables all injections |

Recommended settings, also offered by the `terse` skill after an audit:

```json
{ "autoCompactWindow": 300000, "env": { "BASH_MAX_OUTPUT_LENGTH": "15000" } }
```

Terse **never** changes your main model or effort level. That would trade quality for tokens.

## Privacy

Everything runs locally. The hooks read only the current session's transcript tail, and the analyzer and simulator read `~/.claude/projects`. Nothing is sent anywhere.

## Repo map

```
.claude-plugin/   plugin + marketplace manifests
hooks/            terse_hook.py (session-start, guard) + hooks.json
skills/setup      audit → ask → apply (with backup/undo)
skills/terse      audit & tuning playbook
skills/checkpoint structured checkpoint writer
agents/scout.md   Sonnet read-only explorer
scripts/          audit_setup.py, apply_setup.py, analyze_usage.py, simulate.py
bench/            fixture generator, A/B runner, report, raw results
assets/hero/      the figure above (anatomy kit build script)
```

MIT © phanipaladugula
