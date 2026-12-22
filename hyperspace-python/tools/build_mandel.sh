#!/usr/bin/env bash
# Builds hs_mandel (the Mandelbrot effect's landmark search, compiled; Rust,
# no dependencies) into native/hs_mandel/out/, where hyperspace/mandelnative.py
# loads it. Without it the app runs the same search in Python, slower.
#
# Needs cargo: https://rustup.rs (on a Mac also `brew install rust`). Run from anywhere;
# a running app picks it up at its next start.
set -euo pipefail

CRATE="$(cd "$(dirname "$0")/.." && pwd)/native/hs_mandel"
command -v cargo >/dev/null || { echo "cargo is needed: https://rustup.rs" >&2; exit 1; }

cargo build --release --locked --manifest-path "$CRATE/Cargo.toml" --target-dir "$CRATE/target"
mkdir -p "$CRATE/out"
case "$(uname)" in
  Darwin) LIB=libhs_mandel.dylib ;;
  *) LIB=libhs_mandel.so ;;
esac
# moved into place whole: a running app keeps the file it has open
cp "$CRATE/target/release/$LIB" "$CRATE/out/$LIB.new"
mv -f "$CRATE/out/$LIB.new" "$CRATE/out/$LIB"
echo "built $CRATE/out/$LIB"
