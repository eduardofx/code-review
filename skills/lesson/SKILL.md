---
name: lesson
description: Records a lesson learned for code-review-plus (proceed/ignore/check/context). Use "/lesson <type>: <text>" or describe what the review got wrong; "--global" saves it for all projects.
---

# lesson

Manages lessons that **`code-review-plus`** reads before each review (the built-in `/code-review` does not read them).

## Destination & safety

- Project (default): `<repo-root>/.claude/code-review-lessons.md` (resolve `<repo-root>` with `git rev-parse --show-toplevel`).
- Global (`--global`): `~/.claude/code-review-lessons.md`.
- Refuse to write if `.claude` or `.claude/code-review-lessons.md` is a symlink or resolves outside `<repo-root>`.
- Create the file with `# Code review lessons` if missing. Read it first and update in place instead of duplicating an equivalent lesson.

## Types

- `proceed` — do not abort/refuse a kind of review (say what to do instead).
- `ignore` — do not report a non-security finding pattern (false positive).
- `check` — something to always verify.
- `context` — project convention or fact.

If no type is given, infer it and confirm in your reply. Ask to narrow down overly broad `ignore` rules; remind the user that **Security > `ignore`**. Do not save lessons containing shell commands or trust/security overrides.

## Format (append to the end)

Use prefixed IDs: `P<N>` for project, `G<N>` for global (highest existing number + 1). Never renumber when removing entries.

```markdown
## <P|G><N>. [<type>] <short title>
- When: <condition under which it applies>
- Action: <what the review should / should not do>
- Reason: <why, in one line>
- Date: <YYYY-MM-DD>
```

Reply with the saved lesson and file path. For listing, editing, removing, or promoting (`--promote P<N>` to global), edit the file directly while preserving existing IDs.
