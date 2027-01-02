//! ZeroMQ from its own source, with CURVE over the libsodium that `libsodium-sys-stable` builds.

use std::env;

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    let at = |what| env::var(what).expect("libsodium-sys-stable says where it built libsodium");
    let sodium = zeromq_src::LibLocation::new(at("DEP_SODIUM_LIB"), at("DEP_SODIUM_INCLUDE"));
    zeromq_src::Build::new().with_libsodium(Some(sodium)).build();
}
