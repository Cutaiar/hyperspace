#!/usr/bin/env bash
# Builds hs_body (the body fit's heavy parts, compiled; Rust,
# no dependencies) into native/hs_body/out/, where hyperspace/bodynative.py
# loads it. Without it the app runs the same fit in Python, slower.
#
# Needs cargo: https://rustup.rs (on a Mac also `brew install rust`). Run from anywhere;
# a running app picks it up at its next start.
set -euo pipefail

CRATE="$(cd "$(dirname "$0")/.." && pwd)/native/hs_body"
command -v cargo >/dev/null || { echo "cargo is needed: https://rustup.rs" >&2; exit 1; }

cargo build --release --locked --manifest-path "$CRATE/Cargo.toml" --target-dir "$CRATE/target"
mkdir -p "$CRATE/out"
case "$(uname)" in
  Darwin) LIB=libhs_body.dylib ;;
  *) LIB=libhs_body.so ;;
esac
# moved into place whole: a running app keeps the file it has open
cp "$CRATE/target/release/$LIB" "$CRATE/out/$LIB.new"
mv -f "$CRATE/out/$LIB.new" "$CRATE/out/$LIB"
echo "built $CRATE/out/$LIB"
