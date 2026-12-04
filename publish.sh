#!/usr/bin/env bash
# Publish the Graduale Novum O.P. site to GitHub Pages.
#
#   ./publish.sh PATH/TO/graduale-tex/build [--previews]
#
# 1. generates the site into _site/ (python3 generate.py)
# 2. replaces the gh-pages branch with ONE fresh commit holding _site/, and pushes it.
#    Old copies of the PDFs are not kept, so the repository does not grow with each revision.
#
# The main branch (this code) is not touched. Run it from your clone of innocentop/graduale.
set -euo pipefail

BUILD="${1:?usage: ./publish.sh PATH/TO/graduale-tex/build [--previews]}"
shift
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

python3 generate.py "$BUILD" --out _site "$@"

REMOTE="$(git remote get-url origin)"
STAMP="$(date '+%Y-%m-%d %H:%M')"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cp -R _site/. "$TMP/"
cd "$TMP"
git init -q
git checkout -q -b gh-pages
git add -A
git -c user.name="$(git -C "$HERE" config user.name || echo Graduale)" \
    -c user.email="$(git -C "$HERE" config user.email || echo noreply@example.com)" \
    commit -q -m "Publish site ($STAMP)"
git push -q --force "$REMOTE" gh-pages
echo "Published to gh-pages ($STAMP). GitHub Pages updates within a minute or two."
