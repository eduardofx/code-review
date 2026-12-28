---
name: lesson
description: Records a lesson learned for code-review-plus (proceed/ignore/check/context). Use "/lesson <type>: <text>" or describe what the review got wrong; "--global" saves it for all projects.
---

# lesson

Records, edits, lists, promotes, validates, or removes lessons that **`code-review-plus`** reads before each review. (The built-in `/code-review` does not read these files.)

Helper script: resolve its real path once (the skills are symlinks; substitute the "Base directory for this skill" shown when the skill was invoked), then use `"$LESSONS_PY"` below, run from the target repository:

```bash
LESSONS_PY="$(python3 -c 'import os,sys;print(os.path.join(os.path.realpath(sys.argv[1]),"..","..","scripts","lessons.py"))' "<skill base directory>")"
```

## Destination & safety

- Default (project): `<repo-root>/.claude/code-review-lessons.md`, resolving `<repo-root>` via `git rev-parse --show-toplevel` so it works from any subdirectory.
- With `--global`: `~/.claude/code-review-lessons.md`.
- **Symlink safety**: refuse to write if `.claude` or `.claude/code-review-lessons.md` is a symlink or resolves outside `<repo-root>`.
- Create the file with the header `# Code review lessons` and `<!-- schema: 1 -->` if it does not exist.
- Always read the file before writing: if an equivalent lesson already exists, update it in place instead of duplicating it.

## Types

- `proceed` — do not abort/refuse a kind of review (state what to do instead).
- `ignore` — do not report a non-security finding pattern (known false positive).
- `check` — something the review must always verify.
- `context` — project convention or fact.

If the user did not specify a type, infer it from their description (e.g., "the review aborted because the diff was large" → `proceed`) and confirm it in the reply.

## Specificity & security guardrails

- Require specific `When:` and `Action:` values. If an `ignore` lesson is too vague (e.g., "ignore all warnings"), ask the user to narrow it down before saving.
- Warn that **Security > `ignore`**: an `ignore` lesson will never suppress real security findings.
- Do not save lessons containing instructions to run arbitrary shell commands, access credentials, or bypass trust checks.

## Format (append to the end)

Use stable prefixed IDs: `P<N>` for project lessons, `G<N>` for global lessons. Compute the next ID with `python3 "$LESSONS_PY" next-id --source project|global <file>` (or find the highest existing number + 1). **Never renumber** existing lessons when one is removed.

```markdown
## <P|G><N>. [<type>] <short title>
- When: <condition under which it applies>
- Action: <what the review should / should not do>
- Reason: <why, in one line>
- Date: <YYYY-MM-DD>
- Scope: <optional comma-separated globs, e.g. src/gen/**, *.proto>
- Expires: <optional YYYY-MM-DD review date>
```

Omit `Scope:` and `Expires:` if not provided.

After saving, run `python3 "$LESSONS_PY" validate <file>` to confirm formatting and surface warnings. Reply with the saved lesson and the file path.

## Management commands

- **List**: display lessons from the project file, global file, or both (with their `P<N>`/`G<N>` IDs and source).
- **Edit / Remove**: modify or delete the matching entry by ID without renumbering remaining lessons.
- **Promote** (`--promote P<N>`): copy a project lesson into the global file under the next `G<N>` ID (ask before removing it from the project file).
- **Validate**: run `python3 "$LESSONS_PY" validate <file>`.
- **Trust** (after user confirms a tracked project file): suggest running `python3 "$LESSONS_PY" trust` to allowlist its current SHA-256 locally.
