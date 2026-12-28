#!/usr/bin/env bash
# Installs or uninstalls skills via symlinks so edits take effect immediately.
# Usage: ./install.sh [--project] [--uninstall] [--help]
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
  echo "Usage: $0 [--project] [--uninstall] [--help]"
}

repo="$(resolve_source)"
project_mode=false
uninstall=false

for arg in "$@"; do
  case "$arg" in
    --project) project_mode=true ;;
    --uninstall) uninstall=true ;;
    -h|--help) usage; exit 0 ;;
    *) echo "error: unknown option '$arg'" >&2; usage >&2; exit 1 ;;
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

if $uninstall; then
  for s in "${skills[@]}"; do
    target="$dest/$s"
    if [[ -L "$target" && "$(readlink "$target")" == "$repo/skills/$s" ]]; then
      rm -f "$target"
      echo "removed $target"
    elif [[ -e "$target" ]]; then
      echo "warning: skipping $target (not a symlink to this repo)" >&2
    fi
  done
  exit 0
fi

# Validate all targets before linking any
for s in "${skills[@]}"; do
  target="$dest/$s"
  if [[ -e "$target" && ! -L "$target" ]]; then
    echo "error: $target already exists and is not a symlink; remove or rename it first" >&2
    exit 1
  fi
done

mkdir -p "$dest"
[[ -w "$dest" ]] || { echo "error: $dest is not writable" >&2; exit 1; }

for s in "${skills[@]}"; do
  target="$dest/$s"
  if [[ -L "$target" ]]; then
    old="$(readlink "$target")"
    [[ "$old" == "$repo/skills/$s" ]] || echo "warning: $target pointed to $old; repointing" >&2
  fi
  ln -sfn "$repo/skills/$s" "$target"
  echo "linked $target -> $repo/skills/$s"
done
