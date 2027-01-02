//! The channel live input enters the engine by: what a source declares, how its data gives way
//! under pressure, the messages as bytes, and how each event lands once whatever the link does.
//!
//! A source declares **ports** (`port`) and each port's kind says what may happen to its data
//! when it cannot go at once. `signals` holds the two ends of the connection values, events and
//! messages travel on, as state machines: bytes and the time go in, bytes come out, and they open
//! no socket, start no thread and read no clock. `bulk` is pictures and sound, which go beside it, and
//! `segment` the memory a picture lies in; `pack` and `window` are what a link between two machines
//! needs of them. `pair` makes two machines known to each other. `wire` alone knows the signals' bytes, `link` alone
//! ZeroMQ, `ffi` alone Python. `source` and `intake` are the ends a program uses, each with a
//! thread of its own at its sockets.

use std::sync::OnceLock;
use std::time::Instant;

pub mod bulk;
pub mod clock;
pub mod ffi;
pub mod intake;
pub mod link;
pub mod pack;
pub mod pair;
pub mod port;
pub mod segment;
pub mod signals;
pub mod source;
pub mod window;
pub mod wire;

/// Microseconds on a machine's own monotonic clock.
pub type Micros = u64;

/// Who a message came from, as the engine's door names them.
pub type Whose = Vec<u8>;

/// This machine's monotonic clock, from a start of its own that each run of a program has.
pub fn now() -> Micros {
    static START: OnceLock<Instant> = OnceLock::new();
    // (from 1 s, so that a moment ago has a time too)
    START.get_or_init(Instant::now).elapsed().as_micros() as Micros + 1_000_000
}

/// A thread that is handed no signal sent to the process: those are for the program's own threads,
/// which know what to do with one. What a thread brings on itself (a fault) is still its own.
fn thread<T: Send + 'static>(name: &str, work: impl FnOnce() -> T + Send + 'static) -> std::io::Result<std::thread::JoinHandle<T>> {
    // SAFETY: both sets are made before they are read, and a new thread starts with its maker's
    unsafe {
        let (mut none, mut was) = (std::mem::zeroed(), std::mem::zeroed());
        libc::sigfillset(&mut none);
        for own in [libc::SIGSEGV, libc::SIGBUS, libc::SIGFPE, libc::SIGILL, libc::SIGABRT, libc::SIGTRAP] {
            libc::sigdelset(&mut none, own);
        }
        libc::pthread_sigmask(libc::SIG_SETMASK, &none, &mut was);
        let made = std::thread::Builder::new().name(name.into()).spawn(work);
        libc::pthread_sigmask(libc::SIG_SETMASK, &was, std::ptr::null_mut());
        made
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn a_thread_of_ours_blocks_the_processs_signals_and_its_maker_does_not() {
        fn blocks(signal: i32) -> bool {
            // SAFETY: asks only
            unsafe {
                let mut now = std::mem::zeroed();
                libc::pthread_sigmask(libc::SIG_SETMASK, std::ptr::null(), &mut now);
                libc::sigismember(&now, signal) == 1
            }
        }
        let asked = || [libc::SIGUSR1, libc::SIGINT, libc::SIGTERM, libc::SIGSEGV].map(blocks);
        assert_eq!(super::thread("one", asked).unwrap().join().unwrap(), [true, true, true, false]);
        assert_eq!(asked(), [false; 4]);
    }
}
