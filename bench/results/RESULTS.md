Model: `opus` · 14 graded runs · cost = Claude Code's own `total_cost_usd` (includes subagents) · time = wall clock.

| Scenario | Runs | Quality (pass) | Avg cost | Avg time | Avg turns | Subagents |
|---|---|---|---|---|---|---|
| Bug fix · plain Claude Code | 2 | 2/2 | $0.241 | 22s | 6 | 0.0 |
| Bug fix · Terse | 2 | 2/2 | $0.171 | 20s | 4 | 0.0 |
| Codebase question · plain | 2 | 2/2 | $0.136 | 14s | 3 | 0.0 |
| Codebase question · Terse | 2 | 2/2 | $0.149 | 16s | 4 | 0.0 |
| Small (~50k) session → next phase · keep going (next phase only) | 2 | 2/2 | $0.150 | 31s | 6 | 0.0 |
| Small (~50k) session → next phase · /compact (next phase only) | 2 | 2/2 | $0.324 | 57s | 8 | 0.0 |
| Small (~50k) session → next phase · Terse checkpoint (next phase only) | 2 | 2/2 | $0.341 | 58s | 13 | 0.0 |

- **Bug fix · Terse** vs *plain Claude Code*: cost **-29%**, time **-8%**
- **Codebase question · Terse** vs *plain*: cost **+9%**, time **+12%**
- **Small (~50k) session → next phase · Terse checkpoint** vs *keep going*: cost **+127%**, time **+87%**
- **Small (~50k) session → next phase · Terse checkpoint** vs */compact*: cost **+5%**, time **+2%**
