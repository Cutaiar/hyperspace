//! A picture made smaller for a link between two machines, and made whole again: nothing is lost.
//!
//! Neighbours are alike, in depth as in colour, so each sample is kept as its step from the one
//! before it in its own channel; the steps' low and high bytes lie apart, and zstd packs them at
//! its quickest level. On depth that packs better than run lengths made for it (RVL) and takes no
//! longer: about 1 ms each way for 640 × 480.

use crate::port::{Element, Kind};

const LEVEL: i32 = 1;

fn lanes(kind: &Kind) -> usize {
    match kind {
        Kind::Frame { shape: [_, _, lanes], .. } => (*lanes as usize).max(1),
        _ => 1,
    }
}

/// `whole`, a picture of `kind`, packed; None where that is no smaller.
pub fn pack(kind: &Kind, whole: &[u8]) -> Option<Vec<u8>> {
    let steps = match kind {
        Kind::Frame { element: Element::U8, .. } => steps8(whole, lanes(kind)),
        Kind::Frame { element: Element::U16, .. } => steps16(whole, lanes(kind)),
        _ => whole.to_vec(),
    };
    zstd::bulk::compress(&steps, LEVEL).ok().filter(|p| p.len() < whole.len())
}

/// The picture of `kind` that `packed` is; None when it is none.
pub fn unpack(kind: &Kind, packed: &[u8]) -> Option<Vec<u8>> {
    let size = kind.bytes()?;
    let steps = zstd::bulk::decompress(packed, size).ok().filter(|s| s.len() == size)?;
    Some(match kind {
        Kind::Frame { element: Element::U8, .. } => whole8(&steps, lanes(kind)),
        Kind::Frame { element: Element::U16, .. } => whole16(&steps, lanes(kind)),
        _ => steps,
    })
}

// A step is written with its sign lowest, so that small ones either way are small numbers.

fn steps8(whole: &[u8], lanes: usize) -> Vec<u8> {
    let each = whole.len() / lanes;
    let mut to = vec![0; whole.len()];
    for (lane, to) in to.chunks_exact_mut(each.max(1)).enumerate() {
        let mut last = 0u8;
        for (to, &x) in to.iter_mut().zip(whole[lane..].iter().step_by(lanes)) {
            let step = x.wrapping_sub(last) as i8;
            *to = ((step << 1) ^ (step >> 7)) as u8;
            last = x;
        }
    }
    to
}

fn whole8(steps: &[u8], lanes: usize) -> Vec<u8> {
    let each = steps.len() / lanes;
    let mut to = vec![0; steps.len()];
    for (lane, steps) in steps.chunks_exact(each.max(1)).enumerate() {
        let mut last = 0u8;
        for (to, &s) in to[lane..].iter_mut().step_by(lanes).zip(steps) {
            last = last.wrapping_add((s >> 1) ^ 0u8.wrapping_sub(s & 1));
            *to = last;
        }
    }
    to
}

fn steps16(whole: &[u8], lanes: usize) -> Vec<u8> {
    let samples = whole.as_chunks::<2>().0;
    let mut to = vec![0; whole.len()];
    let (low, high) = to.split_at_mut(samples.len());
    let mut last = vec![0u16; lanes];
    for (i, x) in samples.iter().enumerate() {
        let (x, last) = (u16::from_le_bytes(*x), &mut last[i % lanes]);
        let step = x.wrapping_sub(*last) as i16;
        [low[i], high[i]] = ((step << 1) ^ (step >> 15)).to_le_bytes();
        *last = x;
    }
    to
}

fn whole16(steps: &[u8], lanes: usize) -> Vec<u8> {
    let (low, high) = steps.split_at(steps.len() / 2);
    let mut to = vec![0; steps.len()];
    let mut last = vec![0u16; lanes];
    for (i, (to, (&l, &h))) in to.as_chunks_mut::<2>().0.iter_mut().zip(low.iter().zip(high)).enumerate() {
        let (s, last) = (u16::from_le_bytes([l, h]), &mut last[i % lanes]);
        *last = last.wrapping_add((s >> 1) ^ 0u16.wrapping_sub(s & 1));
        *to = last.to_le_bytes();
    }
    to
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_picture_comes_back_as_it_was_whatever_is_in_it() {
        let mut random = 7u64;
        let mut any = || {
            random = random.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            (random >> 40) as u32
        };
        for element in [Element::U8, Element::U16, Element::F32] {
            for shape in [[48, 64, 1], [48, 64, 3], [7, 1, 1], [1, 1, 1], [5, 3, 4]] {
                let kind = Kind::Frame { element, shape };
                let n = kind.bytes().unwrap();
                let noise: Vec<u8> = (0..n).map(|_| any() as u8).collect();
                let ends: Vec<u8> = (0..n).map(|_| if any() & 1 == 0 { 0 } else { 255 }).collect();
                let smooth: Vec<u8> = (0..n).map(|i| (i / 100) as u8).collect();
                for whole in [noise, ends, smooth, vec![0; n]] {
                    if let Some(packed) = pack(&kind, &whole) {
                        assert!(packed.len() < n && unpack(&kind, &packed).unwrap() == whole);
                    }
                }
            }
        }
    }

    #[test]
    fn a_room_packs_well_and_what_is_no_picture_is_refused() {
        let kind = Kind::Frame { element: Element::U16, shape: [480, 640, 1] };
        let room: Vec<u8> = (0..480 * 640u32).flat_map(|i| {
            let (x, y) = (i % 640, i / 640);
            let near = (250..390).contains(&x) && y > 100;
            (if x < 8 { 0 } else if near { 2000 + x / 9 + i * 7 % 3 } else { 3500 - y + i * 5 % 4 } as u16).to_le_bytes()
        }).collect();
        let packed = pack(&kind, &room).unwrap();
        assert!(packed.len() * 3 < room.len(), "{}", packed.len());
        for cut in [0, 1, 50, packed.len() - 1] {
            assert!(unpack(&kind, &packed[..cut]).is_none());
        }
        let larger = Kind::Frame { element: Element::U16, shape: [480, 641, 1] };
        let smaller = Kind::Frame { element: Element::U16, shape: [480, 639, 1] };
        assert!(unpack(&larger, &packed).is_none() && unpack(&smaller, &packed).is_none());
    }
}
