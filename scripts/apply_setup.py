#!/usr/bin/env python3
"""Apply ONLY the audit findings the user chose. Every touched file is backed up first.

usage:
  apply_setup.py --ids 1,4,7           # finding numbers from the audit (1-based)
  apply_setup.py --ids 1,4 --dry-run   # show exactly what would change
  apply_setup.py --undo                # restore the most recent backup
  apply_setup.py --list-backups
"""
import argparse, json, os, shutil, sys, time

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".claude", "terse-state")
BACKUPS = os.path.join(STATE, "backups")


def get_parent(d, path):
    for k in path[:-1]:
        d = d.setdefault(k, {}) if isinstance(d, dict) else None
        if d is None:
            return None
    return d


def apply_op(op, dry):
    f = op["file"]
    with open(f) as fh:
        data = json.load(fh)
    parent = get_parent(data, op["path"])
    key = op["path"][-1]
    if op["op"] in ("remove_key", "delete_key"):
        if parent is None or key not in parent:
            return f"skip (already gone): {' > '.join(op['path'])} in {f}"
        desc = f"remove {' > '.join(op['path'])} from {f}"
        if not dry:
            del parent[key]
    elif op["op"] == "set_key":
        old = parent.get(key, "<unset>") if parent is not None else "<unset>"
        desc = f"set {' > '.join(op['path'])} = {json.dumps(op['value'])} (was {json.dumps(old)}) in {f}"
        if not dry:
            parent[key] = op["value"]
    else:
        return f"unknown op {op['op']}"
    if not dry:
        tmp = f + ".terse-tmp"
        with open(tmp, "w") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp, f)
    return ("[dry-run] " if dry else "") + desc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", help="comma-separated finding numbers from the audit")
    ap.add_argument("--audit", default=os.path.join(STATE, "audit.json"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--undo", action="store_true")
    ap.add_argument("--list-backups", action="store_true")
    a = ap.parse_args()

    if a.list_backups or a.undo:
        snaps = sorted(os.listdir(BACKUPS)) if os.path.isdir(BACKUPS) else []
        if not snaps:
            sys.exit("no backups")
        if a.list_backups:
            print("\n".join(snaps)); return
        snap = os.path.join(BACKUPS, snaps[-1])
        manifest = json.load(open(os.path.join(snap, "manifest.json")))
        for orig, saved in manifest.items():
            shutil.copy2(os.path.join(snap, saved), orig)
            print("restored", orig)
        shutil.move(snap, snap + ".undone")
        return

    if not a.ids:
        sys.exit("pass --ids (numbers shown by audit_setup.py)")
    audit = json.load(open(a.audit))
    fs = audit["findings"]
    chosen = []
    for i in a.ids.split(","):
        i = int(i)
        if not 1 <= i <= len(fs):
            sys.exit(f"no finding #{i}")
        if not fs[i - 1].get("op"):
            print(f"#{i} is advice only (no automatic change): {fs[i-1]['title']}")
            continue
        chosen.append(fs[i - 1])
    if not chosen:
        return
    files = sorted({f["op"]["file"] for f in chosen})
    if not a.dry_run:
        snap = os.path.join(BACKUPS, time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(snap)
        manifest = {}
        for n, f in enumerate(files):
            name = f"{n}-{os.path.basename(f)}"
            shutil.copy2(f, os.path.join(snap, name))
            manifest[f] = name
        json.dump(manifest, open(os.path.join(snap, "manifest.json"), "w"), indent=1)
        print(f"backup: {snap}  (undo with: apply_setup.py --undo)")
    for f in chosen:
        print(apply_op(f["op"], a.dry_run))
    if not a.dry_run:
        os.makedirs(STATE, exist_ok=True)
        p = os.path.join(STATE, "setup_applied_at")
        if not os.path.exists(p):
            open(p, "w").write(time.strftime("%Y-%m-%d"))
        print("\nRestart Claude Code (and the Claude desktop app if its config changed) for this to take effect.")


if __name__ == "__main__":
    main()
