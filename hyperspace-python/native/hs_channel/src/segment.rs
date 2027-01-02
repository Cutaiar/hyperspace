//! A stretch of memory two programs of one machine share, in slots a picture each: what makes it
//! is written in place and read in place.
//!
//! Each slot has one word that says whose it is, which both ends change by compare and swap alone:
//! nobody's, being written, ready with picture `no`, or held by the one that reads it. Only the
//! maker writes a slot and only after it has claimed it; a picture that is ready and not held
//! gives way to a newer one, so a reader that never comes stops nothing.
//!
//! It is found by a name that nothing else knows, made unused again (`unname`) once the other end
//! has answered. What was made and whose maker is killed in the moment between is left until the
//! machine starts again.

use std::ffi::CString;
use std::io::{Error, Result};
use std::ptr::null_mut;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};

/// The most slots a segment has.
pub const MOST_SLOTS: usize = 32;
const PAGE: usize = 16 * 1024;          // a Mac's; a slot starts on one
const WORDS: usize = 64;                // where the slots' words are, after the key

const FREE: u64 = 0;
const WRITING: u64 = 1;
const READY: u64 = 2;
const HELD: u64 = 3;

fn word(no: u64, state: u64) -> u64 {
    no << 2 | state
}

pub struct Segment {
    at: *mut u8,
    slots: usize,
    size: usize,
    name: CString,
    named: AtomicBool,
}

// SAFETY: the words are atomics, and a slot's bytes are touched by the one end its word names
unsafe impl Send for Segment {}
unsafe impl Sync for Segment {}

fn whole(slots: usize, size: usize) -> Option<usize> {
    (1..=MOST_SLOTS).contains(&slots).then_some(())?;
    size.checked_next_multiple_of(PAGE)?.checked_mul(slots)?.checked_add(PAGE).filter(|&n| n <= i32::MAX as usize)
}

impl Segment {
    pub fn create(key: u64, slots: usize, size: usize) -> Result<Segment> {
        let name = CString::new(format!("/hs-{key:016x}")).expect("no zero in it");
        let len = whole(slots, size).ok_or_else(|| Error::other("too large to share"))?;
        // SAFETY: a name of our own, and a size set before it is mapped
        unsafe {
            let fd = libc::shm_open(name.as_ptr(), libc::O_RDWR | libc::O_CREAT | libc::O_EXCL, 0o600 as libc::c_uint);
            if fd < 0 {
                return Err(Error::last_os_error());
            }
            let made = if libc::ftruncate(fd, len as libc::off_t) == 0 { map(fd, len) } else { Err(Error::last_os_error()) };
            libc::close(fd);
            let at = made.inspect_err(|_| {
                libc::shm_unlink(name.as_ptr());
            })?;
            let made = Segment { at, slots, size, name, named: AtomicBool::new(true) };
            made.atom(0).store(key, Ordering::Release);
            Ok(made)
        }
    }

    /// The one `create` made under this key, if it is on this machine and is what it is said to be.
    pub fn open(key: u64, slots: usize, size: usize) -> Option<Segment> {
        let name = CString::new(format!("/hs-{key:016x}")).ok()?;
        let len = whole(slots, size)?;
        // SAFETY: mapped only when it is as long as it is said to be
        unsafe {
            let fd = libc::shm_open(name.as_ptr(), libc::O_RDWR, 0 as libc::c_uint);
            if fd < 0 {
                return None;
            }
            let mut is: libc::stat = std::mem::zeroed();
            let fits = libc::fstat(fd, &mut is) == 0 && is.st_size as usize >= len;
            let at = if fits { map(fd, len).ok() } else { None };
            libc::close(fd);
            let it = Segment { at: at?, slots, size, name, named: AtomicBool::new(false) };
            (it.atom(0).load(Ordering::Acquire) == key).then_some(it)
        }
    }

    /// Nobody finds it by its name from now on; who has it keeps it.
    pub fn unname(&self) {
        if self.named.swap(false, Ordering::AcqRel) {
            // SAFETY: the name `create` made
            unsafe { libc::shm_unlink(self.name.as_ptr()) };
        }
    }

    fn atom(&self, offset: usize) -> &AtomicU64 {
        // SAFETY: in the first page, which is mapped, and aligned to 8
        unsafe { &*self.at.add(offset).cast::<AtomicU64>() }
    }

    fn word(&self, slot: usize) -> &AtomicU64 {
        assert!(slot < self.slots);
        self.atom(WORDS + 8 * slot)
    }

    fn slot(&self, slot: usize) -> *mut u8 {
        assert!(slot < self.slots);
        // SAFETY: within what `whole` measured
        unsafe { self.at.add(PAGE + slot * self.size.next_multiple_of(PAGE)) }
    }

    /// A slot to write: one that is nobody's, else the oldest ready one, whose picture is given up.
    /// None while every one is held.
    pub fn claim(&self) -> Option<(usize, bool)> {
        loop {
            let words: Vec<u64> = (0..self.slots).map(|i| self.word(i).load(Ordering::Acquire)).collect();
            let free = words.iter().position(|&w| w & 3 == FREE);
            let old = || (0..self.slots).filter(|&i| words[i] & 3 == READY).min_by_key(|&i| words[i]);
            let i = free.or_else(old)?;
            if self.swap(i, words[i], WRITING) {
                return Some((i, free.is_none()));
            }
        }
    }

    fn swap(&self, slot: usize, was: u64, now: u64) -> bool {
        self.word(slot).compare_exchange(was, now, Ordering::AcqRel, Ordering::Relaxed).is_ok()
    }

    /// The slot claimed holds picture `no`.
    pub fn ready(&self, slot: usize, no: u64) {
        self.word(slot).store(word(no, READY), Ordering::Release);
    }

    /// Take picture `no` to read; false when it has given way.
    pub fn hold(&self, slot: usize, no: u64) -> bool {
        slot < self.slots && self.swap(slot, word(no, READY), word(no, HELD))
    }

    /// The slot picture `no` is ready in.
    pub fn find(&self, no: u64) -> Option<usize> {
        (0..self.slots).find(|&i| self.word(i).load(Ordering::Acquire) == word(no, READY))
    }

    pub fn release(&self, slot: usize) {
        self.word(slot).store(FREE, Ordering::Release);
    }

    /// The bytes of a slot this end holds.
    ///
    /// # Safety
    /// This end holds `slot` or has claimed it, for as long as they are used.
    pub unsafe fn bytes(&self, slot: usize) -> &[u8] {
        std::slice::from_raw_parts(self.slot(slot), self.size)
    }

    /// # Safety
    /// This end has claimed `slot`, and nothing else has its bytes.
    #[allow(clippy::mut_from_ref)]
    pub unsafe fn bytes_mut(&self, slot: usize) -> &mut [u8] {
        std::slice::from_raw_parts_mut(self.slot(slot), self.size)
    }
}

unsafe fn map(fd: i32, len: usize) -> Result<*mut u8> {
    let at = libc::mmap(null_mut(), len, libc::PROT_READ | libc::PROT_WRITE, libc::MAP_SHARED, fd, 0);
    if at == libc::MAP_FAILED { Err(Error::last_os_error()) } else { Ok(at.cast()) }
}

impl Drop for Segment {
    fn drop(&mut self) {
        self.unname();
        if let Some(len) = whole(self.slots, self.size) {
            // SAFETY: what `map` mapped, and nothing borrows it any more
            unsafe { libc::munmap(self.at.cast(), len) };
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::hash::{BuildHasher, RandomState};

    fn key() -> u64 {
        RandomState::new().hash_one(1)
    }

    #[test]
    fn what_one_end_writes_the_other_reads_where_it_lies_and_the_name_goes() {
        let k = key();
        let made = Segment::create(k, 3, 100_000).unwrap();
        let (i, gave) = made.claim().unwrap();
        // SAFETY: claimed just now
        unsafe { made.bytes_mut(i) }.fill(7);
        made.ready(i, 5);
        assert!(!gave && Segment::open(k, 3, 200_000).is_none(), "one that is not as long as it is said to be");
        assert!(Segment::open(k ^ 1, 3, 100_000).is_none());
        let other = Segment::open(k, 3, 100_000).unwrap();
        made.unname();
        assert!(Segment::open(k, 3, 100_000).is_none());
        assert!(!other.hold(i, 4) && other.hold(i, 5) && !other.hold(i, 5));
        // SAFETY: held
        assert!(unsafe { other.bytes(i) }.iter().all(|&b| b == 7));
        drop(made);
        // SAFETY: held still: what one end has outlives the other
        assert_eq!(unsafe { other.bytes(i) }[99_999], 7);
    }

    #[test]
    fn a_picture_nobody_took_gives_way_and_one_that_is_held_never_does() {
        let s = Segment::create(key(), 3, 10).unwrap();
        for no in 1..=3 {
            let (i, gave) = s.claim().unwrap();
            assert!(!gave);
            s.ready(i, no);
        }
        let first = s.find(1).unwrap();
        assert!(s.hold(first, 1));
        let (i, gave) = s.claim().unwrap();         // the oldest not held: 2
        assert!(gave && s.find(2).is_none() && s.find(3).is_some());
        let (j, _) = s.claim().unwrap();
        assert!(i != first && j != first && s.claim().is_none());
        s.release(first);
        assert_eq!(s.claim(), Some((first, false)));
    }
}
