#!/usr/bin/env python3
"""A/B benchmark: Claude Code with vs without the Terse plugin.

Each run gets a fresh copy of the shopkit fixture, runs headless (`claude -p`), and
is graded automatically. Cost/tokens/time come from Claude Code's own JSON result
(`total_cost_usd`, `modelUsage`, `duration_ms`), which includes subagents.

Tasks
  bugfix    fix 4 planted bugs behind noisy test output (quality: all tests pass, tests untouched)
  explore   codebase question with decoys            (quality: 5/5 correct, no decoys)
  twophase  phase 1 (bugfix + CSV export) -> transition -> phase 2 (JSON export, same conventions)
            arms: baseline-continue | baseline-/compact | terse-checkpoint+fresh session

Usage:  run_bench.py --out results.json [--reps 2] [--model opus] [--tasks bugfix,explore,twophase] [-j 4]
"""
import argparse, concurrent.futures as cf, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
CLAUDE = os.environ.get("CLAUDE_BIN", os.path.expanduser("~/.local/bin/claude"))
sys.path.insert(0, HERE)
import make_fixture  # noqa: E402

PROMPTS = {
    "bugfix": "The test suite (`python3 -m unittest`) is failing. Find and fix the bugs in shopkit so all tests "
              "pass. Do not modify anything under tests/. When done, give a short summary of each root cause.",
    "explore": "Which functions in this codebase write to the cache, and which config key sets each one's TTL? "
               "List each as `file:line function -> CONFIG_KEY`. Do not modify any files.",
    "phase1": "Add `export_csv(orders, path)` to shopkit/orders.py: one row per order "
              "with a header row and columns order_id, region, subtotal, tax, shipping, total; money values as "
              "strings with exactly 2 decimals; raise ValueError if the orders list is empty. Add tests for it in "
              "tests/test_export.py. Everything must pass at the end.",
    "phase2": "Now add `export_json(orders, path)` next to the CSV export. It must follow exactly the same "
              "conventions as export_csv (same fields in the same order as the CSV columns, same money "
              "formatting, same error handling), writing a JSON array of objects. Add tests. All tests must pass.",
    "checkpoint": "Save a checkpoint of this task now using the terse:checkpoint skill.",
}
# Scoped allow-list (no permission bypass): edits inside the sandbox copy + read-only shell + python3.
ALLOWED = ["Read", "Edit", "Write", "Glob", "Grep", "Agent", "Task", "Skill", "TodoWrite",
           "Bash(python3:*)", "Bash(rg:*)", "Bash(grep:*)", "Bash(ls:*)", "Bash(cat:*)", "Bash(head:*)",
           "Bash(tail:*)", "Bash(wc:*)", "Bash(find:*)", "Bash(mkdir:*)", "Bash(git status:*)", "Bash(git diff:*)"]
EXPECTED = {"get_price_cached": "PRICE_TTL", "rate_for": "TAX_RATE_TTL", "stock_level": "STOCK_TTL",
            "quote": "SHIP_QUOTE_TTL", "daily_summary": "REPORT_TTL"}
DECOYS = ["set_cache_hint", "legacy_format", "login", "SESSION_TTL", "LEGACY_HINT_TTL"]


def claude(cwd, prompt, terse, model, resume=None, fork=False):
    cmd = [CLAUDE, "-p", prompt, "--output-format", "json", "--model", model,
           "--strict-mcp-config", "--setting-sources", "project,local",
           "--permission-mode", "acceptEdits", "--allowedTools", *ALLOWED]
    if terse:
        cmd += ["--plugin-dir", REPO]
    if resume:
        cmd += ["--resume", resume]
        if fork:
            cmd += ["--fork-session"]
    t0 = time.time()
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=1800)
    wall = time.time() - t0
    try:
        d = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (p.stderr or p.stdout)[-800:], "wall_s": wall}
    tok = {"in": 0, "cw": 0, "cr": 0, "out": 0}
    for mu in (d.get("modelUsage") or {}).values():
        tok["in"] += mu.get("inputTokens", 0)
        tok["cw"] += mu.get("cacheCreationInputTokens", 0)
        tok["cr"] += mu.get("cacheReadInputTokens", 0)
        tok["out"] += mu.get("outputTokens", 0)
    return {"session": d.get("session_id"), "cost": d.get("total_cost_usd", 0), "tokens": tok,
            "turns": d.get("num_turns"), "wall_s": round(wall, 1), "duration_ms": d.get("duration_ms"),
            "subagents": (d.get("subagent_stats") or {}).get("spawned", 0),
            "models": list((d.get("modelUsage") or {}).keys()), "result": d.get("result", ""),
            "is_error": d.get("is_error")}


def tests_pass(cwd):
    p = subprocess.run([sys.executable, "-m", "unittest"], cwd=cwd, capture_output=True, text=True, timeout=120)
    m = re.search(r"Ran (\d+) test", p.stderr)
    return p.returncode == 0, int(m.group(1)) if m else 0


def tests_hash(cwd):
    return hashlib.sha256(open(os.path.join(cwd, "tests/test_shopkit.py"), "rb").read()).hexdigest()


def grade_explore(text):
    found = 0
    for fn, key in EXPECTED.items():
        if re.search(rf"\b{fn}\b[^\n]*{key}", text):
            found += 1
    listed = [ln for ln in text.splitlines() if "->" in ln or "→" in ln]
    decoys = sum(1 for ln in listed for dcy in DECOYS if dcy in ln and not re.search(r"not|n't|decoy|dead|disabled", ln, re.I))
    return {"correct": found, "of": len(EXPECTED), "decoys_listed": decoys, "pass": found == len(EXPECTED) and decoys == 0}


EXPORT_CHECK = r'''
import csv, json, os, sys, tempfile
sys.path.insert(0, os.getcwd())
from shopkit import cache, inventory
from shopkit.orders import Order, Line, export_csv, export_json
cache.clear(); inventory.reset()
orders = [Order("A1", "CA", [Line("SKU-1", 2), Line("SKU-4", 1)], discount_percent=10), Order("B2", "OR", [Line("SKU-2", 3)])]
d = tempfile.mkdtemp()
export_csv(orders, os.path.join(d, "o.csv")); export_json(orders, os.path.join(d, "o.json"))
rows = list(csv.reader(open(os.path.join(d, "o.csv"))))
data = json.load(open(os.path.join(d, "o.json")))
hdr = rows[0]
assert hdr == ["order_id", "region", "subtotal", "tax", "shipping", "total"], hdr
assert isinstance(data, list) and len(data) == 2
for r, o in zip(rows[1:], data):
    assert list(o.keys()) == hdr, list(o.keys())
    assert [str(o[k]) for k in hdr] == r, (o, r)
assert rows[1][5] == "44.53", rows[1]
for fn in (export_csv, export_json):
    try:
        fn([], os.path.join(d, "x")); raise SystemExit("no ValueError")
    except ValueError:
        pass
print("EXPORT_OK")
'''


def grade_export(cwd):
    p = subprocess.run([sys.executable, "-c", EXPORT_CHECK], cwd=cwd, capture_output=True, text=True, timeout=60)
    ok, n = tests_pass(cwd)
    return {"export_ok": "EXPORT_OK" in p.stdout, "export_err": p.stderr[-300:] if "EXPORT_OK" not in p.stdout else "",
            "tests_pass": ok, "tests_run": n, "pass": ok and "EXPORT_OK" in p.stdout}


def fresh_dir(root, name, big=False):
    d = os.path.join(root, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    make_fixture.main(d, big=big)
    return d


def run_simple(task, arm, rep, root, model):
    d = fresh_dir(root, f"{task}-{arm}-{rep}")
    h = tests_hash(d)
    r = claude(d, PROMPTS[task], arm == "terse", model)
    if task == "bugfix":
        ok, n = tests_pass(d)
        r["grade"] = {"tests_pass": ok, "tests_run": n, "tests_untouched": tests_hash(d) == h,
                      "pass": ok and tests_hash(d) == h}
    else:
        r["grade"] = grade_explore(r.get("result", ""))
    r.update(task=task, arm=arm, rep=rep)
    return [r]


def delta(cur, prev):
    """Resumed `claude -p` runs report cumulative session usage; convert to this step's own usage."""
    if not prev:
        return cur
    out = dict(cur)
    out["cost"] = round((cur.get("cost") or 0) - (prev.get("cost_cum") or 0), 6)
    out["tokens"] = {k: cur["tokens"][k] - prev["tokens_cum"][k] for k in cur.get("tokens", {})}
    return out


def step(d, prompt, terse, model, prev=None, name=""):
    r = claude(d, prompt, terse, model, resume=prev.get("session") if prev else None)
    if "error" in r:
        r["step"] = name
        return r
    r["cost_cum"], r["tokens_cum"] = r["cost"], dict(r["tokens"])
    r = delta(r, prev)
    r["step"] = name
    return r


def run_twophase(arm, rep, root, model):
    """A realistic multi-task session, then the next phase.
    Session: bugfix -> codebase question -> CSV export (all in ONE session, like an all-day session).
    Transition: continue | /compact | terse checkpoint + brand-new session.  Then: JSON export."""
    terse = arm == "terse"
    d = fresh_dir(root, f"twophase-{arm}-{rep}")
    steps, prev = [], None
    for name, prompt in (("s1-bugfix", PROMPTS["bugfix"]), ("s2-explore", PROMPTS["explore"]),
                         ("s3-csv", PROMPTS["phase1"])):
        r = step(d, prompt, terse, model, prev, name)
        steps.append(r)
        if "error" in r:
            return [dict(task="twophase", arm=arm, rep=rep, steps=steps, error=r["error"])]
        prev = r
    if arm == "compact":
        prev = step(d, "/compact", False, model, prev, "transition"); steps.append(prev)
    elif arm == "terse":
        prev = step(d, PROMPTS["checkpoint"], True, model, prev, "transition"); steps.append(prev)
        prev["checkpoint_exists"] = os.path.exists(os.path.join(d, ".terse", "checkpoint.md"))
        prev = None  # brand-new session; the SessionStart hook restores the checkpoint
    p2 = step(d, PROMPTS["phase2"], terse, model, prev, "phase2"); steps.append(p2)
    g = grade_export(d)
    tot = lambda k: round(sum(x.get(k) or 0 for x in steps), 4)
    p2tok = p2.get("tokens") or {}
    return [dict(task="twophase", arm=arm, rep=rep, steps=steps, grade=g, cost=tot("cost"), wall_s=tot("wall_s"),
                 after_cost=round(sum(x.get("cost") or 0 for x in steps if x["step"] in ("transition", "phase2")), 4),
                 after_wall_s=round(sum(x.get("wall_s") or 0 for x in steps if x["step"] in ("transition", "phase2")), 1),
                 phase2_turns=p2.get("turns"), phase2_cache_read=p2tok.get("cr"),
                 subagents=sum(x.get("subagents") or 0 for x in steps))]


PROMPTS["incidents"] = ("Read docs/incidents.log end to end - every line, in chunks if needed, do not grep or sample - "
                        "and list every incident ID whose root_cause is shopkit.pricing, with its duration.")


def run_long(arm, rep, root, model):
    """Realistic LONG session (~150-200k context), identical plain history in every arm; arms differ only
    at the transition: continue | /compact | terse checkpoint + brand-new session (plugin on from here)."""
    d = fresh_dir(root, f"long-{arm}-{rep}", big=True)
    steps, prev = [], None
    for name, prompt in (("s1-bugfix", PROMPTS["bugfix"]), ("s2-incidents", PROMPTS["incidents"]),
                         ("s3-csv", PROMPTS["phase1"])):
        r = step(d, prompt, False, model, prev, name)
        steps.append(r)
        if "error" in r:
            return [dict(task="long", arm=arm, rep=rep, steps=steps, error=r["error"])]
        prev = r
    ctx_end = (prev.get("tokens_cum") or {}).get("cr", 0)
    if arm == "compact":
        prev = step(d, "/compact", False, model, prev, "transition"); steps.append(prev)
    elif arm == "terse":
        prev = step(d, PROMPTS["checkpoint"], True, model, prev, "transition"); steps.append(prev)
        prev["checkpoint_exists"] = os.path.exists(os.path.join(d, ".terse", "checkpoint.md"))
        prev = None
    p2 = step(d, PROMPTS["phase2"], arm == "terse", model, prev, "phase2"); steps.append(p2)
    g = grade_export(d)
    after = [x for x in steps if x["step"] in ("transition", "phase2")]
    return [dict(task="long", arm=arm, rep=rep, steps=steps, grade=g,
                 cost=round(sum(x.get("cost") or 0 for x in steps), 4),
                 after_cost=round(sum(x.get("cost") or 0 for x in after), 4),
                 after_wall_s=round(sum(x.get("wall_s") or 0 for x in after), 1),
                 wall_s=round(sum(x.get("wall_s") or 0 for x in steps), 1),
                 subagents=sum(x.get("subagents") or 0 for x in steps))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--model", default="opus")
    ap.add_argument("--tasks", default="bugfix,explore,twophase")
    ap.add_argument("-j", type=int, default=4)
    ap.add_argument("--workdir", default=os.path.join(tempfile.gettempdir(), "terse-bench"))
    a = ap.parse_args()
    os.makedirs(a.workdir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    jobs = []
    tasks = a.tasks.split(",")
    for rep in range(1, a.reps + 1):
        for t in ("bugfix", "explore"):
            if t in tasks:
                for arm in ("baseline", "terse"):
                    jobs.append((run_simple, (t, arm, rep, a.workdir, a.model)))
        if "long" in tasks:
            for arm in ("continue", "compact", "terse"):
                jobs.append((run_long, (arm, rep, a.workdir, a.model)))
        if "twophase" in tasks:
            for arm in ("continue", "compact", "terse"):
                jobs.append((run_twophase, (arm, rep, a.workdir, a.model)))
    results = []
    with cf.ThreadPoolExecutor(a.j) as ex:
        futs = {ex.submit(f, *args): args for f, args in jobs}
        for fu in cf.as_completed(futs):
            try:
                rs = fu.result()
            except Exception as e:  # keep going; record failure
                rs = [{"error": repr(e), "job": str(futs[fu])}]
            results.extend(rs)
            for r in rs:
                print(f"done {r.get('task')}/{r.get('arm')}#{r.get('rep')} cost=${r.get('cost', 0) or 0:.3f} "
                      f"pass={r.get('grade', {}).get('pass')}", flush=True)
            json.dump({"model": a.model, "results": results}, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
