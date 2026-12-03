#!/usr/bin/env python3
"""Analyze Claude Code token usage from local transcripts (~/.claude/projects).

Reads only local JSONL transcripts; sends nothing anywhere.

Usage:
  analyze_usage.py                      # last 30 days
  analyze_usage.py --days 0             # all time
  analyze_usage.py --split 2026-12-04   # before/after comparison (proof)
  analyze_usage.py --session <id-prefix>
  analyze_usage.py --json out.json

Cost units ("ITE" = input-token equivalents) use Anthropic's published price
ratios, which are the same across models: fresh input 1x, cache write 1.25x,
cache read 0.1x, output 5x. Model price differences are reported separately.
"""
import argparse, collections, glob, json, os, sys, time
from datetime import datetime

ROOT = os.path.expanduser("~/.claude/projects")
W = {"in": 1.0, "cw": 1.25, "cr": 0.1, "out": 5.0}


def ite(u):
    return sum(u[k] * W[k] for k in W)


def scan_file(path):
    s = {
        "path": path,
        "project": path[len(ROOT) + 1:].split("/")[0],
        "sub": "/subagents/" in path,
        "u": collections.Counter(),
        "turns": 0,
        "ctx": [],
        "models": collections.Counter(),
        "tools": collections.Counter(),
        "tool_bytes": collections.Counter(),
        "reads": collections.Counter(),
        "compactions": 0,
        "start": None,
        "end": None,
    }
    seen = set()
    pending = {}  # tool_use_id -> tool name
    try:
        fh = open(path, errors="ignore")
    except OSError:
        return None
    for line in fh:
        if '"usage"' not in line and '"tool_result"' not in line and "compact" not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        ts = d.get("timestamp")
        if ts:
            s["start"] = s["start"] or ts
            s["end"] = ts
        if d.get("type") == "system" and "compact" in str(d.get("subtype", "")):
            s["compactions"] += 1
        if d.get("isCompactSummary"):
            s["compactions"] += 1
        m = d.get("message")
        if not isinstance(m, dict):
            continue
        if d.get("type") == "assistant" and m.get("usage"):
            mid = m.get("id")
            dup = mid in seen
            seen.add(mid)
            u = m["usage"]
            vals = {
                "in": u.get("input_tokens", 0) or 0,
                "cw": u.get("cache_creation_input_tokens", 0) or 0,
                "cr": u.get("cache_read_input_tokens", 0) or 0,
                "out": u.get("output_tokens", 0) or 0,
            }
            if m.get("model") == "<synthetic>":
                continue
            if not dup:
                s["u"].update(vals)
                s["turns"] += 1
                s["ctx"].append(vals["in"] + vals["cw"] + vals["cr"])
                s["models"][m.get("model", "?")] += ite(vals)
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    n = c.get("name", "?")
                    if n.startswith("mcp__"):
                        n = "mcp:" + n.split("__")[1]
                    s["tools"][n] += 1
                    pending[c.get("id")] = n
                    if n == "Read":
                        fp = (c.get("input") or {}).get("file_path")
                        if fp:
                            s["reads"][fp] += 1
        elif d.get("type") == "user" and isinstance(m.get("content"), list):
            for c in m["content"]:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    n = pending.get(c.get("tool_use_id"), "?")
                    s["tool_bytes"][n] += len(json.dumps(c.get("content"), ensure_ascii=False))
    fh.close()
    return s if s["turns"] else None


def load(days, since=None, project=None, session=None):
    cut = time.time() - days * 86400 if days else 0
    out = []
    for f in glob.glob(ROOT + "/**/*.jsonl", recursive=True):
        if os.path.getmtime(f) < cut:
            continue
        if project and project not in f:
            continue
        if session and session not in os.path.basename(f) and session not in f:
            continue
        s = scan_file(f)
        if s:
            out.append(s)
    return out


def summarize(sessions):
    tot = collections.Counter()
    models = collections.Counter()
    tools = collections.Counter()
    tbytes = collections.Counter()
    ctx_bucket = collections.Counter()
    sub_ite = 0.0
    turns = 0
    rereads = 0
    peak_list = []
    for s in sessions:
        tot.update(s["u"])
        models.update(s["models"])
        tools.update(s["tools"])
        tbytes.update(s["tool_bytes"])
        turns += s["turns"]
        if s["sub"]:
            sub_ite += ite(s["u"])
        rereads += sum(v - 1 for v in s["reads"].values() if v > 1)
        for c in s["ctx"]:
            b = "<50k" if c < 5e4 else "50-150k" if c < 1.5e5 else "150-300k" if c < 3e5 else "300-600k" if c < 6e5 else ">600k"
            ctx_bucket[b] += c
        if not s["sub"]:
            peak_list.append(max(s["ctx"]))
    total_ite = ite(tot) or 1
    ctx_total = sum(ctx_bucket.values()) or 1
    main = [s for s in sessions if not s["sub"]]
    return {
        "sessions_main": len(main),
        "sessions_sub": len(sessions) - len(main),
        "turns": turns,
        "tokens": dict(tot),
        "ite_total": total_ite,
        "ite_per_turn": total_ite / max(turns, 1),
        "avg_context_per_turn": sum(sum(s["ctx"]) for s in sessions) / max(turns, 1),
        "output_per_turn": tot["out"] / max(turns, 1),
        "share": {k: tot[k] * W[k] / total_ite for k in W},
        "subagent_share": sub_ite / total_ite,
        "ctx_buckets": {k: ctx_bucket[k] / ctx_total for k in ["<50k", "50-150k", "150-300k", "300-600k", ">600k"]},
        "median_peak_ctx": sorted(peak_list)[len(peak_list) // 2] if peak_list else 0,
        "models": {k: v / total_ite for k, v in models.most_common(8)},
        "top_tools": tools.most_common(12),
        "tool_result_mb": {k: v / 1e6 for k, v in tbytes.most_common(10)},
        "duplicate_reads": rereads,
    }


def fmt(n):
    return f"{n/1e9:.2f}B" if n >= 1e9 else f"{n/1e6:.1f}M" if n >= 1e6 else f"{n/1e3:.0f}k"


def report(title, r):
    print(f"\n=== {title} ===")
    print(f"sessions: {r['sessions_main']} main + {r['sessions_sub']} subagent | turns: {r['turns']:,}")
    t = r["tokens"]
    print(f"tokens: input {fmt(t.get('in',0))} | cache-write {fmt(t.get('cw',0))} | cache-read {fmt(t.get('cr',0))} | output {fmt(t.get('out',0))}")
    print(f"cost units (ITE): {fmt(r['ite_total'])} total | {fmt(r['ite_per_turn'])} per turn")
    print(f"avg context per turn: {fmt(r['avg_context_per_turn'])} | median peak context per session: {fmt(r['median_peak_ctx'])}")
    print("cost split: " + ", ".join(f"{k} {v:.0%}" for k, v in r["share"].items()) + f" | subagents {r['subagent_share']:.0%}")
    print("input volume by context size: " + ", ".join(f"{k} {v:.0%}" for k, v in r["ctx_buckets"].items()))
    print("model mix (by cost units): " + ", ".join(f"{k} {v:.0%}" for k, v in r["models"].items()))
    print("top tools: " + ", ".join(f"{k}={v}" for k, v in r["top_tools"]))
    print("tool output MB by tool: " + ", ".join(f"{k}={v:.0f}" for k, v in r["tool_result_mb"].items()))
    print(f"duplicate file re-reads: {r['duplicate_reads']:,}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=float, default=30, help="look back N days (0 = all time)")
    ap.add_argument("--project", help="substring of project folder name")
    ap.add_argument("--session", help="session id (prefix)")
    ap.add_argument("--split", help="YYYY-MM-DD: compare sessions started before vs on/after")
    ap.add_argument("--top", type=int, default=10, help="show N most expensive sessions")
    ap.add_argument("--json", help="write summary JSON to this path")
    a = ap.parse_args()
    if not os.path.isdir(ROOT):
        sys.exit(f"no transcripts at {ROOT}")
    ss = load(a.days, project=a.project, session=a.session)
    if not ss:
        sys.exit("no sessions matched")
    out = {}
    if a.split:
        before = [s for s in ss if (s["start"] or "") < a.split]
        after = [s for s in ss if (s["start"] or "") >= a.split]
        rb, ra = summarize(before) if before else None, summarize(after) if after else None
        if rb: report(f"BEFORE {a.split}", rb)
        if ra: report(f"AFTER {a.split}", ra)
        if rb and ra:
            d = 1 - ra["ite_per_turn"] / rb["ite_per_turn"]
            print(f"\n>>> cost per turn changed by {-d:+.0%} (lower is better)")
        out = {"before": rb, "after": ra}
    else:
        r = summarize(ss)
        report("ALL" if not a.days else f"LAST {a.days:g} DAYS", r)
        out = r
        print(f"\nTop {a.top} sessions by cost:")
        tot = r["ite_total"]
        for s in sorted(ss, key=lambda s: -ite(s["u"]))[: a.top]:
            print(f"  {ite(s['u'])/tot:5.1%}  {s['project'].replace('-Users-','')[:40]:40} {os.path.basename(s['path'])[:8]}"
                  f" turns={s['turns']} peak={fmt(max(s['ctx']))} compactions={s['compactions']}{' SUB' if s['sub'] else ''}")
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
