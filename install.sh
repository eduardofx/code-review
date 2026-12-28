#!/usr/bin/env bash
# Instala as skills via symlink (edições no repo valem na hora).
# Uso: ./install.sh [--project]   (padrão: global em ~/.claude)
set -euo pipefail
repo="$(cd "$(dirname "$0")" && pwd)"
dest="$HOME/.claude/skills"
[[ $# -le 1 ]] || { echo "uso: $0 [--project]" >&2; exit 1; }
case "${1:-}" in
  "") ;;
  --project) dest="$PWD/.claude/skills" ;;
  *) echo "uso: $0 [--project]" >&2; exit 1 ;;
esac
skills=(code-review-plus lesson)
# valida todos os destinos antes de linkar qualquer um
for s in "${skills[@]}"; do
  target="$dest/$s"
  if [[ -e "$target" && ! -L "$target" ]]; then
    echo "erro: $target já existe e não é um symlink; remova ou renomeie antes" >&2
    exit 1
  fi
done
mkdir -p "$dest"
for s in "${skills[@]}"; do
  target="$dest/$s"
  ln -sfn "$repo/skills/$s" "$target"
  echo "linked $target"
done
