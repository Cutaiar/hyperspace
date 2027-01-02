#!/usr/bin/env bash
# Builds hs_channel (the control API's sockets on a thread of their own; Rust, with
# ZeroMQ's own source inside) into native/hs_channel/out/, where hyperspace/channelnative.py
# loads it. Without it an engine serves no panel, plugin or other client.
#
# The first build fetches its crates and compiles ZeroMQ: under a minute, and a C++ compiler
# (on a Mac, xcode-select --install).
# Needs cargo: https://rustup.rs (on a Mac also `brew install rust`). Run from anywhere;
# a running app picks it up at its next start.
set -euo pipefail

CRATE="$(cd "$(dirname "$0")/.." && pwd)/native/hs_channel"
command -v cargo >/dev/null || { echo "cargo is needed: https://rustup.rs" >&2; exit 1; }

cargo build --release --locked --manifest-path "$CRATE/Cargo.toml" --target-dir "$CRATE/target"
mkdir -p "$CRATE/out"
case "$(uname)" in
  Darwin) LIB=libhs_channel.dylib ;;
  *) LIB=libhs_channel.so ;;
esac
# moved into place whole: a running app keeps the file it has open
cp "$CRATE/target/release/$LIB" "$CRATE/out/$LIB.new"
mv -f "$CRATE/out/$LIB.new" "$CRATE/out/$LIB"
echo "built $CRATE/out/$LIB"
