//! The C interface, which `hyperspace/channelnative.py` loads. Python is known here alone.
//!
//! Every function takes the intake `hc_open` made. A count or 0 is returned, `FAILED` for a fault
//! in here, which never crosses as a panic and whose words `hc_why` says, and `REFUSED` for
//! arguments that can't be worked on. None of them ever waits for a socket but `hc_reach` and
//! `hc_close`, and none takes the interpreter's lock.

use std::cell::RefCell;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice::from_raw_parts;

use crate::intake::Intake;
use crate::link::Limits;

/// Moved with any change to a signature or a struct here (`channelnative.ABI`).
pub const ABI: i32 = 1;
pub const FAILED: i64 = -1;
pub const REFUSED: i64 = -2;

thread_local! {
    static WHY: RefCell<String> = const { RefCell::new(String::new()) };
}

pub struct Handle {
    intake: Intake,
    /// What the last `hc_take` handed over, end to end, and where each part ends.
    bytes: Vec<u8>,
    ends: Vec<u64>,
}

/// What `hc_take` hands over: `bytes` holds, end to end, each request's client and message, each
/// message fed and each client gone, and `ends` says where each ends. They stay until the next.
#[repr(C)]
pub struct Taken {
    bytes: *const u8,
    ends: *const u64,
    requests: u64,
    fed: u64,
    gone: u64,
    not_sent: u64,
}

fn guard(f: impl FnOnce() -> Option<Result<i64, String>>) -> i64 {
    let why = match catch_unwind(AssertUnwindSafe(f)) {
        Ok(None) => return REFUSED,
        Ok(Some(Ok(n))) => return n,
        Ok(Some(Err(why))) => why,
        Err(_) => "it failed: the message is on stderr".into(),
    };
    WHY.with_borrow_mut(|w| *w = why);
    FAILED
}

/// # Safety
/// `at` holds `n` bytes, or `n` is 0.
unsafe fn slice<'a>(at: *const u8, n: usize) -> Option<&'a [u8]> {
    if n == 0 {
        Some(&[])
    } else {
        (!at.is_null()).then(|| from_raw_parts(at, n))
    }
}

#[no_mangle]
pub extern "C" fn hc_abi() -> i32 {
    ABI
}

/// The words of this thread's last `FAILED`: at most `n` bytes into `to`, and how many there are.
///
/// # Safety
/// `to` holds `n` bytes.
#[no_mangle]
pub unsafe extern "C" fn hc_why(to: *mut u8, n: usize) -> i64 {
    WHY.with_borrow(|w| {
        std::ptr::copy_nonoverlapping(w.as_ptr(), to, n.min(w.len()));
        w.len() as i64
    })
}

/// Open a door on four addresses, one a line (`Door::open`'s order), into `*to`.
///
/// # Safety
/// `addresses` holds `n` bytes, `limits` and `to` are what they say.
#[no_mangle]
pub unsafe extern "C" fn hc_open(addresses: *const u8, n: usize, limits: *const Limits, to: *mut *mut Handle) -> i64 {
    guard(|| {
        let text = std::str::from_utf8(slice(addresses, n)?).ok()?;
        let addresses: [&str; 4] = text.split('\n').collect::<Vec<_>>().try_into().ok()?;
        let (limits, to) = (limits.as_ref()?, to.as_mut()?);
        Some(Intake::open(addresses, limits).map(|intake| {
            *to = Box::into_raw(Box::new(Handle { intake, bytes: vec![], ends: vec![] }));
            0
        }))
    })
}

/// Where the door's sockets are, one a line: at most `n` bytes into `to`, and how many there are.
///
/// # Safety
/// `h` is open and `to` holds `n` bytes.
#[no_mangle]
pub unsafe extern "C" fn hc_at(h: *const Handle, to: *mut u8, n: usize) -> i64 {
    guard(|| {
        let at = h.as_ref()?.intake.at.join("\n");
        std::ptr::copy_nonoverlapping(at.as_ptr(), to, n.min(at.len()));
        Some(Ok(at.len() as i64))
    })
}

/// Send what was given, close the sockets and free the intake: `h` is not to be used again.
///
/// # Safety
/// `h` is open, and nothing else uses it.
#[no_mangle]
pub unsafe extern "C" fn hc_close(h: *mut Handle) -> i64 {
    guard(|| {
        if h.is_null() {
            return None;
        }
        drop(Box::from_raw(h));
        Some(Ok(0))
    })
}

/// `Intake::take`.
///
/// # Safety
/// `h` is open, and no other call that takes is running; `to` is a `Taken`.
#[no_mangle]
pub unsafe extern "C" fn hc_take(h: *mut Handle, requests: usize, fed: usize, to: *mut Taken) -> i64 {
    guard(|| {
        let (h, to) = (h.as_mut()?, to.as_mut()?);
        Some(h.intake.take(requests, fed).map(|got| {
            h.bytes.clear();
            h.ends.clear();
            let requests = got.requests.iter().flat_map(|(whose, bytes)| [whose, bytes]);
            for part in requests.chain(&got.fed).chain(&got.gone) {
                h.bytes.extend_from_slice(part);
                h.ends.push(h.bytes.len() as u64);
            }
            *to = Taken {
                bytes: h.bytes.as_ptr(), ends: h.ends.as_ptr(), requests: got.requests.len() as u64,
                fed: got.fed.len() as u64, gone: got.gone.len() as u64, not_sent: got.not_sent,
            };
            h.ends.len() as i64
        }))
    })
}

/// `Intake::waiting`: the requests, or with `fed` the messages fed.
///
/// # Safety
/// `h` is open.
#[no_mangle]
pub unsafe extern "C" fn hc_waiting(h: *const Handle, fed: i32) -> i64 {
    guard(|| {
        let (requests, messages) = h.as_ref()?.intake.waiting();
        Some(Ok(if fed != 0 { messages } else { requests } as i64))
    })
}

/// `Intake::answer`, `reach`, `event`, `feed` and `forget`, by `how` from 0. The client or topic
/// is `to`'s, where there is one. `reach` returns 1 when the client is there.
///
/// # Safety
/// `h` is open, `to` holds `n` bytes and `bytes` `len`.
#[no_mangle]
pub unsafe extern "C" fn hc_send(h: *const Handle, how: i32, to: *const u8, n: usize, bytes: *const u8, len: usize) -> i64 {
    guard(|| {
        let intake = &h.as_ref()?.intake;
        let (to, bytes) = (slice(to, n)?, slice(bytes, len)?);
        match how {
            0 => intake.answer(to, bytes),
            1 => return Some(Ok(intake.reach(to, bytes) as i64)),
            2 => intake.event(bytes),
            3 => intake.feed(to, bytes),
            4 => intake.forget(to),
            _ => return None,
        }
        Some(Ok(0))
    })
}
