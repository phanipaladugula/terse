#!/usr/bin/env python3
"""Turn run_bench.py output into a markdown table + an SVG bar chart for the README.

usage: report.py results/opus_raw.json --md results/RESULTS.md --svg ../assets/bench.svg
"""
import argparse, json, statistics as st

LABEL = {("bugfix", "baseline"): "Bug fix · plain Claude Code", ("bugfix", "terse"): "Bug fix · Terse",
         ("explore", "baseline"): "Codebase question · plain", ("explore", "terse"): "Codebase question · Terse",
         ("twophase", "continue"): "Small (~50k) session → next phase · keep going",
         ("twophase", "compact"): "Small (~50k) session → next phase · /compact",
         ("twophase", "terse"): "Small (~50k) session → next phase · Terse checkpoint",
         ("long", "continue"): "~180k-context session → next phase · keep going",
         ("long", "compact"): "~180k-context session → next phase · /compact",
         ("long", "terse"): "~180k-context session → next phase · Terse checkpoint"}


def agg(rows, key):
    v = [r.get(key) or 0 for r in rows]
    return st.mean(v) if v else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", nargs="+")
    ap.add_argument("--md", required=True)
    ap.add_argument("--svg", required=True)
    a = ap.parse_args()
    loaded = [json.load(open(f)) for f in a.raw]
    d = {"model": loaded[0]["model"], "results": [r for x in loaded for r in x["results"]]}
    res = [r for r in d["results"] if "task" in r and "error" not in r]
    groups = {}
    for r in res:
        groups.setdefault((r["task"], r["arm"]), []).append(r)
    lines = [f"Model: `{d['model']}` · {len(res)} graded runs · cost = Claude Code's own `total_cost_usd` "
             f"(includes subagents) · time = wall clock.\n",
             "| Scenario | Runs | Quality (pass) | Avg cost | Avg time | Avg turns | Subagents |",
             "|---|---|---|---|---|---|---|"]
    bars = []
    for key in LABEL:
        rows = groups.get(key)
        if not rows:
            continue
        passed = sum(1 for r in rows if (r.get("grade") or {}).get("pass"))
        if key[0] in ("twophase", "long"):
            cost, wall = agg(rows, "after_cost"), agg(rows, "after_wall_s")
            turns = st.mean([sum((s.get("turns") or 0) for s in r["steps"] if s["step"] in ("transition", "phase2")) for r in rows])
            note = " (next phase only)"
        else:
            cost, wall, turns, note = agg(rows, "cost"), agg(rows, "wall_s"), agg(rows, "turns"), ""
        subs = agg(rows, "subagents")
        lines.append(f"| {LABEL[key]}{note} | {len(rows)} | {passed}/{len(rows)} | ${cost:.3f} | {wall:.0f}s | {turns:.0f} | {subs:.1f} |")
        bars.append((LABEL[key], cost, key))
    # savings lines
    out = []
    for task, base, new in (("bugfix", "baseline", "terse"), ("explore", "baseline", "terse"),
                            ("twophase", "continue", "terse"), ("twophase", "compact", "terse"),
                            ("long", "continue", "terse"), ("long", "compact", "terse")):
        b, n = groups.get((task, base)), groups.get((task, new))
        if not b or not n:
            continue
        ck = "after_cost" if task in ("twophase", "long") else "cost"
        tk = "after_wall_s" if task in ("twophase", "long") else "wall_s"
        cb, cn = agg(b, ck), agg(n, ck)
        tb, tn = agg(b, tk), agg(n, tk)
        out.append(f"- **{LABEL[(task, new)]}** vs *{LABEL[(task, base)].split('·')[-1].strip()}*: "
                   f"cost **{(cn / cb - 1):+.0%}**, time **{(tn / tb - 1):+.0%}**" if cb and tb else "")
    lines += ["", *[o for o in out if o]]
    open(a.md, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))

    # SVG chart (theme-aware via prefers-color-scheme inside the SVG)
    W, rowh, left = 760, 34, 330
    H = 40 + rowh * len(bars) + 20
    mx = max(c for _, c, _ in bars) or 1
    rows = []
    for i, (lab, c, key) in enumerate(bars):
        y = 40 + i * rowh
        w = (W - left - 90) * c / mx
        cls = "t" if key[1] == "terse" else "b"
        rows.append(f'<text x="{left - 12}" y="{y + 15}" text-anchor="end" class="l">{lab}</text>'
                    f'<rect x="{left}" y="{y + 3}" width="{w:.1f}" height="16" rx="2" class="{cls}"/>'
                    f'<text x="{left + w + 8:.1f}" y="{y + 15}" class="v">${c:.3f}</text>')
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="Benchmark cost per scenario, Terse vs baseline">
<style>
text{{font-family:ui-monospace,'SF Mono',Menlo,Consolas,monospace;font-size:12px}}
.bg{{fill:#fbfbfa;stroke:#8a8a8f}} .l{{fill:#57575a}} .v{{fill:#18181a}} .h{{fill:#18181a;font-size:12.5px}}
.b{{fill:#b4b4b8}} .t{{fill:#18181a}}
@media (prefers-color-scheme:dark){{.bg{{fill:#131313;stroke:#6a6a6a}} .l{{fill:#a3a3a3}} .v,.h{{fill:#e6e6e6}} .b{{fill:#3e3e3e}} .t{{fill:#ffffff}}}}
</style>
<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" class="bg"/>
<text x="20" y="24" class="h">Measured cost per scenario · {d["model"]} · lower is better · same quality gate</text>
{"".join(rows)}
</svg>'''
    open(a.svg, "w").write(svg)


if __name__ == "__main__":
    main()
