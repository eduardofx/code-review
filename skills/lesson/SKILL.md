---
name: lesson
description: Records a lesson learned for code-review (proceed/ignore/check/context). Use "/lesson <type>: <text>" or just describe what the review got wrong; "--global" saves it for all projects.
---

# lesson

Records a lesson that the `code-review` skill reads before each review.

## Destination
- Default: `.claude/code-review-lessons.md` (current project).
- With `--global`: `~/.claude/code-review-lessons.md`.
Create the file with the header `# Code review lessons` if it does not exist. Read the file before writing: if an equivalent lesson already exists, update it instead of duplicating it.

## Types
- `proceed` — stop aborting/refusing a kind of review (say what to do instead).
- `ignore` — do not report a finding pattern (false positive).
- `check` — something to always verify.
- `context` — project convention/fact.

If the user did not specify the type, infer it from their description (e.g. "the review aborted because the diff was large" → proceed) and confirm it in the reply.

## Format (append to the end)
```
## <N>. [<type>] <short title>
- When: <condition under which it applies>
- Action: <what the review should / should not do>
- Reason: <why, in one line>
- Date: <YYYY-MM-DD>
```
Number sequentially. Be specific: a lesson that is too vague suppresses real findings. Reply with the saved lesson and the file path.

If the user asks to list or remove lessons, do so by editing the file.
