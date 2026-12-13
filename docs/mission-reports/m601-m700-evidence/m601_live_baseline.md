# M601 — live repository baseline (before any M601–M700 edit)

Captured on 2026-11-29 (sandbox clock, UTC) in the Arena workspace, right after `git fetch origin` and before any
file was changed. This is the actual terminal output; the long commit subjects are cut at 100 characters.

```
$ git branch --show-current
arena/72010272-drill-master
$ git status --short --branch
## arena/72010272-drill-master
$ git status --porcelain=v2 --branch
# branch.oid 36813e7a99b4a2b423cbed2904dcaac3956dbfcf
# branch.head arena/72010272-drill-master
$ git diff --stat
$ git diff --cached --stat
$ git stash list
$ git worktree list --porcelain
worktree /home/user/Drill-master
HEAD 36813e7a99b4a2b423cbed2904dcaac3956dbfcf
branch refs/heads/arena/72010272-drill-master

$ git log -8 --oneline --decorate
36813e7 (HEAD -> arena/72010272-drill-master, origin/arena/72010272-drill-master) M596-M600: M521-M600 integrated deli…
8585a0c M576-M581: governance packages and P1-P19 matrix (OWNER_APPROVALS empty), M196 M600 status, backlog st…
dbe7626 M566-M575: WITSML 1.4.1.1 read-only trajectory pilot (GetFromStore only, synthetic mock store, review …
61211ca M561-M565: CI reliability ledger (m561_ci_ledger collect/report; BL-M408 0 recurrences in 658 passing …
be4ad93 M555: explain the deliberate non-numeric -> missing handler in the EOWR consistency analyzer (silent-ok…
0f5a817 M556-M560: M475 audit; additive drill-off L1 diagnostics (tied optima, flat interval, leave-one-out, l…
f1c23ea M546-M555: U4 citation record v2 (document content SHA-256 from the library, page/quote hashes, passage…
43ee98f M521-M545: preflight baseline/audit/backlog; source audits (open-ended surge BLOCKED, eccentric/rotation…
$ git rev-parse HEAD
36813e7a99b4a2b423cbed2904dcaac3956dbfcf
$ git rev-parse origin/arena/72010272-drill-master
36813e7a99b4a2b423cbed2904dcaac3956dbfcf
$ git ls-remote origin refs/heads/arena/72010272-drill-master refs/heads/drill-Master
36813e7a99b4a2b423cbed2904dcaac3956dbfcf	refs/heads/arena/72010272-drill-master
e3fa42a3257e981d9bdf9d012c97919e3352a53a	refs/heads/drill-Master
```

## Findings

| Item | State |
|---|---|
| Local HEAD vs remote | Equal (`36813e7`). There is no divergence. |
| Protected `drill-Master` | `e3fa42a3257e981d9bdf9d012c97919e3352a53a`, the same as the mission preparation baseline. |
| Staged / unstaged / untracked changes | None. |
| Stashes / linked worktrees | None. There is one worktree (the repository root). |
| Ignored files (`git status --ignored`) | Only `.ruff_cache/` and `__pycache__/` directories, which are regenerated caches. None were deleted. |
| Outside the repository (`/home/user`) | The M581 scratch logs (`g2.txt`, `g3.txt`, `gates.txt`, `mut_console.txt`, `suite_console.txt`) and `m581_full_suite_8585a0c.json`. The JSON was deliberately not committed because it repeats the privacy checker's synthetic test IDs. All are kept and none were deleted. |
| Git hooks | `.git/hooks/commit-msg` appends the Arena co-author trailer. No other hooks; `core.hooksPath` is not set. |
| Environment | `/home/user/.venv` (Python 3.11.2, from `requirements-lock.txt` plus pytest 9.1.1, ruff 0.16.6, build 1.6.1 and coverage 7.16.2, the CI tool set). `/home/user/qt-libs` holds generated stub libraries for libEGL, libGL, libdbus-1 and libxkbcommon so that PySide6 6.8.1.1 loads offscreen; PySide6 itself is not changed. Both survived the session boundary. |

The lock (`requirements-lock.txt`) and the PySide6 / shiboken6 6.8.1.1 pin were not changed.
