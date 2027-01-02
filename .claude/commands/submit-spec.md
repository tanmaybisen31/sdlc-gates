---
description: Run the checks and open a pull request for the spec
argument-hint: <project> <feature>
allowed-tools: Bash(python3 platform/core/*), Bash(python3 platform/stage1_spec/*), Bash(git *), Bash(gh *), Read
---

Submit a specification for approval. Only run this when the BA says they are
happy with it.

Arguments: `$ARGUMENTS` — `<project> <feature>`.

## 1. Run the checks once more, and stop if any fail

```
python3 platform/core/baseline.py --spec <spec path>
python3 platform/stage1_spec/checks.py --spec <spec path> \
  --baseline <the path baseline.py printed, if any> \
  --ticket-dir sdlc-demo-projects/<project>/requirements/<ticket>
```

If anything fails, show the findings and stop. Do not open a pull request for
a spec that will go red in CI — that wastes a review cycle and teaches people
to ignore the check.

## 2. Branch from an up-to-date main, commit, push

```
git fetch origin
git checkout -b spec/<ticket> origin/main
git add <spec path> <the ticket folder>
git commit -m "<feature> v<version> (<ticket>)"
git push -u origin spec/<ticket>
```

Name `origin/main` as the start point. `git checkout -b spec/<ticket>` on its
own cuts from whatever happens to be checked out, so a spec branch left over
from a previous ticket, or a stale main, silently carries unrelated commits
into the pull request and puts someone else's work in front of this reviewer.
The BA never chose that branch and has no reason to look for it.

Commit under the BA's own sign-in. Stage the spec and the ticket folder by
path — never `git add -A`.

## 3. Open the pull request

```
gh pr create --base main --head spec/<ticket> \
  --title "<feature> v<version> (<ticket>)" \
  --body "<what changed, and which requirement IDs>"
```

## 4. Tell them what happens next

The gate runs in CI and that result is the official one — the laptop run is
only a faster version of the same checks. When it passes, a second person
approves and merges; the BA cannot approve their own spec, by design.

Report the pull request URL and stop. **Never approve or merge it yourself.**
