#!/usr/bin/env bash
# Builds the spike's Rust library into tools/render_spike/native/target (ignored by git).
# Needs cargo and a C++ compiler (the crate builds its own libzmq).
set -euo pipefail
cargo build --release --locked --manifest-path "$(cd "$(dirname "$0")" && pwd)/native/Cargo.toml"
