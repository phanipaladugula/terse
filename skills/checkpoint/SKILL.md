---
name: checkpoint
description: Save the current task state to .terse/checkpoint.md so the user can /clear and continue in a fresh, cheap session with nothing lost (auto-restored by the Terse SessionStart hook). Use when Terse reports a large context, when the user says "checkpoint", "handoff", "save state", "I'm going to clear", or before switching to a new phase of a long task. Better than /compact - structured, lossless for what matters, and the next session starts at ~5k tokens.
---

# Terse checkpoint

**Do it in ONE turn: a single Write call, from what you already know.** At this point every extra turn re-reads the whole large context, and that is exactly the cost the checkpoint is meant to stop. Do not read files, grep, run tests, or run git to "refresh" your memory first. Everything you need is already in this conversation. If something is uncertain, mark it UNVERIFIED and let the next session check it cheaply. (The only exception: if you genuinely don't know the branch, put `git status --short -b` in the *same* message as the Write, not before it.)

Write `.terse/checkpoint.md` at the repo root. The Write tool creates `.terse/`. Overwrite any previous checkpoint, carrying forward what is still true. Don't edit `.gitignore` now; mention it in the checkpoint's Next steps if `.terse/` isn't ignored.

The next session will see ONLY this file plus the repo. Write it for a capable engineer who has never seen this conversation. Be specific: paths, line numbers, exact commands, exact error strings. No narrative.

Use exactly this structure:

```markdown
# Checkpoint — <task name> — <YYYY-MM-DD HH:MM>

## Goal
<the user's actual request, in their terms, plus acceptance criteria / definition of done>

## Constraints & preferences
<rules the user stated in this conversation that are NOT already in CLAUDE.md: style, forbidden actions, tone, branches, things they rejected>

## State
- Done: <what is finished and verified, with how it was verified>
- In progress: <exactly where you stopped, file:line, half-done edits>
- Branch / uncommitted changes: <git branch, `git status --short` summary>

## Key facts learned
<non-obvious findings that took effort to discover: root causes, API quirks, where things live (file:line), values, IDs, URLs. Mark anything not yet confirmed as UNVERIFIED>

## Decisions (and why)
<choices made and the rejected alternatives, so the next session doesn't relitigate them>

## Next steps
1. <concrete next action>
2. ...

## Commands
<build / test / run commands that work for this task, with any env needed>

## Open questions for the user
<only if any>
```

Rules:
- Aim for 60–200 lines. Prefer file:line pointers over pasting code; paste only small snippets that are hard to find again.
- Do not include secrets, tokens, or passwords.
- After writing, tell the user in one line: "Checkpoint saved to .terse/checkpoint.md — type /clear to continue in a fresh session; it restores automatically." Do not run /clear yourself.
