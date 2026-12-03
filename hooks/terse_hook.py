#!/usr/bin/env python3
"""Terse hook engine. One file, stdlib only, fast (<50 ms).

Subcommands (wired in hooks/hooks.json):
  session-start   inject the core rules + restore the latest checkpoint
  guard           context-size guard (UserPromptSubmit / PostToolUse)

Tunables (env vars, all optional):
  TERSE_SOFT_K=150      main session: suggest checkpoint at this many k tokens
  TERSE_HARD_K=250      main session: insist on checkpoint + fresh session
  TERSE_SUB_K=160       subagent: tell it to wrap up and report
  TERSE_QUIET=1         disable all injections (kill switch)
"""
import json, os, sys, time

SOFT = int(os.environ.get("TERSE_SOFT_K", 150)) * 1000
HARD = int(os.environ.get("TERSE_HARD_K", 250)) * 1000
SUB = int(os.environ.get("TERSE_SUB_K", 160)) * 1000
STATE_DIR = os.path.join(os.path.expanduser("~"), ".claude", "terse-state")
CKPT_REL = os.path.join(".terse", "checkpoint.md")

RULES = """[Terse] Token-efficiency rules (keep quality identical; cut only waste):
1. Every turn re-sends the whole context, so the cost of a turn ~ context size. Batch independent tool calls into one message; never poll in a loop when a wait/notify exists.
2. Read narrowly: grep/rg first, then Read with offset/limit around the hit. Never re-read a file you already have unless it changed. Pipe noisy commands through `| tail -n 80` or grep for the failure; re-run with full output only if needed.
3. Screenshots/images stay in context forever. Prefer DOM/text/computed-style/a11y data; when an image is needed, crop to the region (`sips -c H W --cropOffset Y X in.png --out crop.png`) and look once.
4. Subagents: only for broad searches or truly parallel work, not for a handful of calls. Read-only exploration -> `terse:scout` (Sonnet). Brief narrowly, ask for a <=200-word answer with file:line refs, continue an existing agent via SendMessage instead of spawning a new one.
5. Long tasks: at a natural boundary past ~150k context, run the terse:checkpoint skill (writes .terse/checkpoint.md) and tell the user to /clear - the checkpoint auto-restores. This beats /compact: no lossy summary, starts ~5k instead of 100k+.
6. Answers: lead with the result; no restating the question, no recap of unchanged code, no filler. Never shorten code, error details, or reasoning the user needs."""


def emit(event, ctx):
    if not ctx or os.environ.get("TERSE_QUIET") == "1":
        return
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": ctx}}))


def last_context_tokens(path):
    """Read the tail of a transcript and return the latest prompt size in tokens."""
    if not path or not os.path.exists(path):
        return 0
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 400_000))
            lines = f.read().splitlines()
    except OSError:
        return 0
    for raw in reversed(lines):
        if b'"usage"' not in raw:
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        m = d.get("message") or {}
        u = m.get("usage") if isinstance(m, dict) else None
        if u and m.get("model") != "<synthetic>":
            return (u.get("input_tokens", 0) or 0) + (u.get("cache_creation_input_tokens", 0) or 0) + (
                u.get("cache_read_input_tokens", 0) or 0)
    return 0


def band_once(key, band):
    """Return True the first time a session crosses into `band` (so we nag once, not every call)."""
    os.makedirs(STATE_DIR, exist_ok=True)
    p = os.path.join(STATE_DIR, key.replace("/", "_") + ".json")
    try:
        prev = json.load(open(p)).get("band", 0)
    except (OSError, ValueError):
        prev = 0
    if band <= prev:
        return False
    json.dump({"band": band, "t": time.time()}, open(p, "w"))
    return True


def find_checkpoint(cwd):
    d = cwd or os.getcwd()
    for _ in range(6):
        p = os.path.join(d, CKPT_REL)
        if os.path.exists(p):
            return p
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    return None


def session_start(inp):
    parts = [RULES]
    if not os.path.exists(os.path.join(STATE_DIR, "audit.json")):
        parts.append("[Terse] Setup not run yet. Once, at a natural moment (not mid-task), mention to the user in one line: "
                     "'Tip: run /terse:setup to audit your Claude Code setup; it only changes what you pick.'")
    src = inp.get("source", "startup")
    ck = find_checkpoint(inp.get("cwd"))
    if ck:
        age_h = (time.time() - os.path.getmtime(ck)) / 3600
        body = open(ck, errors="ignore").read()[:12000]
        if src in ("clear", "compact") or age_h < 12:
            parts.append(
                f"[Terse] Restored checkpoint from {ck} (written {age_h:.1f}h ago). Treat it as ground truth for "
                f"the task state; verify anything marked UNVERIFIED before relying on it. Do not re-read files it "
                f"already summarizes unless you need exact lines.\n\n{body}")
        else:
            parts.append(f"[Terse] An older checkpoint exists at {ck} ({age_h:.0f}h old). Read it only if the "
                         f"user continues that task.")
    emit("SessionStart", "\n\n".join(parts))


def guard(inp):
    event = inp.get("hook_event_name", "PostToolUse")
    is_sub = bool(inp.get("agent_id"))
    path = inp.get("agent_transcript_path") if is_sub else inp.get("transcript_path")
    if is_sub and not path:
        return
    ctx = last_context_tokens(path)
    k = ctx // 1000
    key = (inp.get("session_id") or "s") + ("-" + inp["agent_id"] if is_sub else "")
    if is_sub:
        if ctx >= SUB and band_once(key, 1):
            emit(event, f"[Terse] This subagent's context is {k}k tokens. Every further turn re-reads all of it. "
                        f"Finish the current step, then return your findings now (concise, with file:line refs and "
                        f"what remains). The parent can resume you via SendMessage if more is needed.")
        return
    if ctx >= HARD and band_once(key, 2 + (ctx - HARD) // 100_000):
        emit(event, f"[Terse] Context is {k}k tokens: each turn now re-reads ~{k}k. At the next safe boundary "
                    f"(tests green / step done) run the terse:checkpoint skill (one Write call, no exploration), then tell the user in one line: "
                    f"'Checkpoint saved - type /clear to continue cheaper; it restores automatically.' "
                    f"Don't stop mid-edit.")
    elif SOFT <= ctx < HARD and band_once(key, 1):
        emit(event, f"[Terse] Context is {k}k tokens. If the current task has a natural boundary soon, plan to "
                    f"checkpoint there (terse:checkpoint) so the next phase starts from ~5k instead of {k}k.")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "guard"
    try:
        inp = json.load(sys.stdin)
    except ValueError:
        inp = {}
    try:
        (session_start if cmd == "session-start" else guard)(inp)
    except Exception:
        pass  # never break the user's session


if __name__ == "__main__":
    main()
