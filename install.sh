#!/usr/bin/env bash
# Instala as skills via symlink (edições no repo valem na hora).
# Uso: ./install.sh [--project]   (padrão: global em ~/.claude)
set -euo pipefail
repo="$(cd "$(dirname "$0")" && pwd)"
dest="$HOME/.claude/skills"
[[ "${1:-}" == "--project" ]] && dest="$PWD/.claude/skills"
mkdir -p "$dest"
for s in code-review-plus lesson; do
  ln -sfn "$repo/skills/$s" "$dest/$s"
  echo "linked $dest/$s"
done
