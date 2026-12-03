#!/usr/bin/env python3
"""Replay YOUR real transcripts under Terse's checkpoint policy (a projection, not a measurement).

For every real session we take the true per-turn context sizes. Terse's policy: when the main
session passes HARD (default 250k) at a turn, it checkpoints and the next turn restarts from the
session's own starting context + the checkpoint (~6k), after which context grows by the same
real per-turn increments as before. Subagents are capped the same way at SUB (default 160k):
they report back and the parent resumes them with a fresh ~20k brief.

Costs use the published price ratios (cache read 0.1x, cache write 1.25x, output 5x, all
relative to fresh input). Each checkpoint is charged generously: 8k output tokens to write it,
plus re-writing the new starting context to cache.

usage: simulate.py [--days 30] [--hard 250] [--sub 160] [--project substr]
"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze_usage as A  # noqa: E402


def replay(ctx, cap, base_extra):
    if not ctx:
        return 0.0, 0
    base = ctx[0]
    sim, cur, resets, cost = [], ctx[0], 0, 0.0
    for i, c in enumerate(ctx):
        if i:
            inc = c - ctx[i - 1]
            if inc < 0:  # real compaction happened: keep the policy's own state
                inc = 0
            cur += inc
        if cur > cap:
            resets += 1
            cost += 8000 * 5 + (base + base_extra) * 1.25  # write checkpoint + re-cache new start
            cur = base + base_extra
        sim.append(cur)
    cost += sum(sim) * 0.1
    return cost, resets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=float, default=30)
    ap.add_argument("--hard", type=int, default=250)
    ap.add_argument("--sub", type=int, default=160)
    ap.add_argument("--project")
    a = ap.parse_args()
    ss = A.load(a.days, project=a.project)
    real_total = sum(A.ite(s["u"]) for s in ss)
    real_read = sim_read = 0.0
    resets = 0
    for s in ss:
        real_read += sum(s["ctx"]) * 0.1
        cap, extra = (a.sub * 1000, 20000) if s["sub"] else (a.hard * 1000, 6000)
        c, r = replay(s["ctx"], cap, extra)
        sim_read += c
        resets += r
    other = real_total - real_read  # writes + output + fresh input stay as they were
    sim_total = other + sim_read
    print(f"sessions replayed: {len(ss)} ({sum(1 for s in ss if s['sub'])} subagents) over "
          f"{'all time' if not a.days else f'{a.days:g} days'}")
    print(f"real cost units:      {A.fmt(real_total)}  (context re-reads {real_read / real_total:.0%})")
    print(f"with Terse policy:    {A.fmt(sim_total)}  ({resets} checkpoints, each charged 8k output + re-cache)")
    print(f">>> projected change: {sim_total / real_total - 1:+.0%}")


if __name__ == "__main__":
    main()
