#!/usr/bin/env bash
# Run from the repository root with the published main branch history available.
set -euo pipefail

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

archive() {
  mkdir "$tmp/$1"
  git archive "$2" -- tallyho cli | tar -xf - -C "$tmp/$1"
}

archive previous 7124eac16ca268ffd680fa86da44e7d3b03d2310
archive ordered 419480d716037253065133b2c2348d3d4c06f6f2
archive v07 5941c50e62c11a654d7ed8784cc47e24a078e61c
archive v09 b7e2892890eaa3eea6bd3f674647a31c454d1408
archive v010 24b1dac0b150db1a98844a642a8bd817570979b2

nix-build tests/compatibility.nix --no-out-link --option allow-import-from-derivation false \
  --argstr sources "$tmp" "$@"
