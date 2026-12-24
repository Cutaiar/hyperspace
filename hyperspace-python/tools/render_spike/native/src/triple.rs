//! One writer's newest value for one reader, neither ever waiting on the other: three
//! slots, one the writer fills, one the reader reads, one between them that they swap for
//! with a single atomic exchange. The reader sees whole values only, and always the newest.

use std::cell::UnsafeCell;
use std::sync::atomic::{AtomicU8, Ordering::AcqRel};

const FRESH: u8 = 4;

pub struct Triple<T> {
    slots: [UnsafeCell<T>; 3],
    middle: AtomicU8,
    back: UnsafeCell<u8>,
    front: UnsafeCell<u8>,
}

// SAFETY: `write` is called by one thread and `read` by one thread; each touches only the
// slot whose index it holds, and the exchange hands an index over whole.
unsafe impl<T: Send> Sync for Triple<T> {}

impl<T: Clone> Triple<T> {
    pub fn new(first: T) -> Self {
        Triple {
            slots: [UnsafeCell::new(first.clone()), UnsafeCell::new(first.clone()), UnsafeCell::new(first)],
            middle: AtomicU8::new(1),
            back: UnsafeCell::new(0),
            front: UnsafeCell::new(2),
        }
    }

    /// The writer's: `fill` its slot (which holds some older value), then hand it over.
    pub fn write(&self, fill: impl FnOnce(&mut T)) {
        unsafe {
            let back = &mut *self.back.get();
            fill(&mut *self.slots[*back as usize].get());
            *back = self.middle.swap(*back | FRESH, AcqRel) & 3;
        }
    }

    /// The reader's: the newest value, the last one again where nothing newer was written.
    pub fn read(&self) -> &T {
        unsafe {
            let front = &mut *self.front.get();
            if self.middle.load(std::sync::atomic::Ordering::Relaxed) & FRESH != 0 {
                *front = self.middle.swap(*front, AcqRel) & 3;
            }
            &*self.slots[*front as usize].get()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Triple;

    #[test]
    fn the_reader_sees_only_whole_values_and_never_an_older_one() {
        const LAST: u64 = 2_000_000;
        let t = Triple::new([0u64; 8]);
        std::thread::scope(|s| {
            s.spawn(|| (1..=LAST).for_each(|n| t.write(|slot| *slot = [n; 8])));
            let mut seen = 0;
            while seen < LAST {
                let v = *t.read();
                assert!(v.iter().all(|x| *x == v[0]), "torn: {v:?}");
                assert!(v[0] >= seen, "{} after {seen}", v[0]);
                seen = v[0];
            }
        });
    }
}
