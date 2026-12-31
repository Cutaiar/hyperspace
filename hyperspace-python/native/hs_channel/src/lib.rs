//! The channel live input enters the engine by: what a source declares, how its data gives way
//! under pressure, the messages as bytes, and how each event lands once whatever the link does.
//!
//! A source declares **ports** (`port`) and each port's kind says what may happen to its data
//! when it cannot go at once. `signals` holds the two ends of the connection values, events and
//! messages travel on, as state machines: bytes and the time go in, bytes come out, and nothing
//! here opens a socket, starts a thread or reads a clock. `wire` is the only module that knows
//! the bytes.

pub mod clock;
pub mod port;
pub mod signals;
pub mod wire;

/// Microseconds on a machine's own monotonic clock.
pub type Micros = u64;
