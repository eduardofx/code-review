#!/usr/bin/env bash
# Installs or uninstalls skills via symlinks so edits take effect immediately.
# Usage: ./install.sh [--project] [--init-global] [--dry-run] [--uninstall] [--help]
set -euo pipefail

resolve_source() {
  local src="${BASH_SOURCE[0]}"
  while [[ -L "$src" ]]; do
    local dir
    dir="$(cd -P "$(dirname "$src")" && pwd)"
    src="$(readlink "$src")"
    [[ "$src" != /* ]] && src="$dir/$src"
  done
  cd -P "$(dirname "$src")" && pwd
}

usage() {
  cat <<EOF
Usage: $0 [options]

Options:
  --project      Install/uninstall into ./.claude/skills of the current git repo
  --init-global  Copy lessons/global.example.md to ~/.claude/code-review-lessons.md if absent
  --dry-run      Print actions without making changes
  --uninstall    Remove skill symlinks pointing to this repository
  -h, --help     Show this help message
EOF
}

repo="$(resolve_source)"
project_mode=false
init_global=false
dry_run=false
uninstall=false

for arg in "$@"; do
  case "$arg" in
    --project) project_mode=true ;;
    --init-global) init_global=true ;;
    --dry-run) dry_run=true ;;
    --uninstall) uninstall=true ;;
    -h|--help) usage; exit 0 ;;
    *)
      echo "error: unknown option '$arg'" >&2
      usage >&2
      exit 1
      ;;
  esac
done

dest="$HOME/.claude/skills"
if $project_mode; then
  root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
    echo "error: --project must be run inside a git repository" >&2
    exit 1
  }
  dest="$root/.claude/skills"
fi

# Auto-discover skills from skills/*/SKILL.md
skills=()
for skill_md in "$repo"/skills/*/SKILL.md; do
  [[ -f "$skill_md" ]] || continue
  skills+=("$(basename "$(dirname "$skill_md")")")
done

if [[ ${#skills[@]} -eq 0 ]]; then
  echo "error: no skills found under $repo/skills/*/SKILL.md" >&2
  exit 1
fi

run_cmd() {
  if $dry_run; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

if $uninstall; then
  for s in "${skills[@]}"; do
    target="$dest/$s"
    if [[ -L "$target" ]]; then
      old="$(readlink "$target")"
      if [[ "$old" == "$repo/skills/$s" ]]; then
        run_cmd rm -f "$target"
        echo "removed $target"
      else
        echo "warning: skipping $target (points to $old, not this repo)" >&2
      fi
    elif [[ -e "$target" ]]; then
      echo "warning: skipping $target (not a symlink)" >&2
    fi
  done
  exit 0
fi

# Validate all targets before creating any symlink
for s in "${skills[@]}"; do
  target="$dest/$s"
  if [[ -e "$target" && ! -L "$target" ]]; then
    echo "error: $target already exists and is not a symlink; remove or rename it first" >&2
    exit 1
  fi
done

if ! $dry_run; then
  mkdir -p "$dest"
  [[ -w "$dest" ]] || { echo "error: $dest is not writable" >&2; exit 1; }
fi

for s in "${skills[@]}"; do
  target="$dest/$s"
  if [[ -L "$target" ]]; then
    old="$(readlink "$target")"
    [[ "$old" == "$repo/skills/$s" ]] || echo "warning: $target pointed to $old; repointing" >&2
  fi
  run_cmd ln -sfn "$repo/skills/$s" "$target"
  echo "linked $target -> $repo/skills/$s"
done

if $project_mode; then
  echo "note: these symlinks use absolute paths on this machine; do not commit $dest (add it to .gitignore or .git/info/exclude)" >&2
  proj_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
  exclude="${proj_root:+$(git -C "$proj_root" rev-parse --git-path info/exclude 2>/dev/null)}"
  if [[ -n "$exclude" ]] && ! $dry_run; then
    [[ "$exclude" = /* ]] || exclude="$proj_root/$exclude"
    entry=".claude/skills/"
    mkdir -p "$(dirname "$exclude")"
    grep -qxF "$entry" "$exclude" 2>/dev/null || { echo "$entry" >> "$exclude"; echo "added $entry to $exclude"; }
  fi
fi

if $init_global; then
  global_lessons="$HOME/.claude/code-review-lessons.md"
  example="$repo/lessons/global.example.md"
  if [[ -e "$global_lessons" || -L "$global_lessons" ]]; then
    echo "kept existing $global_lessons"
  elif [[ -f "$example" ]]; then
    if ! $dry_run; then
      mkdir -p "$(dirname "$global_lessons")"
    fi
    run_cmd cp "$example" "$global_lessons"
    echo "initialized $global_lessons from $example"
  else
    echo "warning: $example not found; skipping --init-global" >&2
  fi
fi
