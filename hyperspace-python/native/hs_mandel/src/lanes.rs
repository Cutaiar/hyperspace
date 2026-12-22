//! Several f64s worked on at once: `V<M>` is M registers of two, `Z<M>` a complex
//! number a lane. Two f64s a register is what every x86-64 and every Apple chip has,
//! so nothing is detected at run time and a build runs anywhere its target does.

use std::ops::{Add, Mul, Sub};

#[cfg(target_arch = "aarch64")]
mod reg {
    use std::arch::aarch64::*;
    pub type R = float64x2_t;
    // SAFETY, for all of these: NEON is part of every aarch64 target.
    #[inline(always)]
    pub fn load(x: [f64; 2]) -> R {
        unsafe { vld1q_f64(x.as_ptr()) }
    }
    #[inline(always)]
    pub fn store(x: R) -> [f64; 2] {
        let mut out = [0.0; 2];
        unsafe { vst1q_f64(out.as_mut_ptr(), x) };
        out
    }
    #[inline(always)]
    pub fn add(a: R, b: R) -> R {
        unsafe { vaddq_f64(a, b) }
    }
    #[inline(always)]
    pub fn sub(a: R, b: R) -> R {
        unsafe { vsubq_f64(a, b) }
    }
    #[inline(always)]
    pub fn mul(a: R, b: R) -> R {
        unsafe { vmulq_f64(a, b) }
    }
    /// Which lanes have a < b, a bit each; a NaN is not.
    #[inline(always)]
    pub fn below(a: R, b: R) -> u32 {
        unsafe {
            let m = vcltq_f64(a, b);
            (vgetq_lane_u64::<0>(m) & 1) as u32 | ((vgetq_lane_u64::<1>(m) & 1) as u32) << 1
        }
    }
}

#[cfg(target_arch = "x86_64")]
mod reg {
    use std::arch::x86_64::*;
    pub type R = __m128d;
    // SAFETY, for all of these: SSE2 is part of every x86-64 target.
    #[inline(always)]
    pub fn load(x: [f64; 2]) -> R {
        unsafe { _mm_loadu_pd(x.as_ptr()) }
    }
    #[inline(always)]
    pub fn store(x: R) -> [f64; 2] {
        let mut out = [0.0; 2];
        unsafe { _mm_storeu_pd(out.as_mut_ptr(), x) };
        out
    }
    #[inline(always)]
    pub fn add(a: R, b: R) -> R {
        unsafe { _mm_add_pd(a, b) }
    }
    #[inline(always)]
    pub fn sub(a: R, b: R) -> R {
        unsafe { _mm_sub_pd(a, b) }
    }
    #[inline(always)]
    pub fn mul(a: R, b: R) -> R {
        unsafe { _mm_mul_pd(a, b) }
    }
    /// Which lanes have a < b, a bit each; a NaN is not.
    #[inline(always)]
    pub fn below(a: R, b: R) -> u32 {
        unsafe { _mm_movemask_pd(_mm_cmplt_pd(a, b)) as u32 }
    }
}

/// f64s in a register.
pub const WIDE: usize = 2;

#[derive(Clone, Copy)]
pub struct V<const M: usize>([reg::R; M]);

impl<const M: usize> V<M> {
    pub const LANES: usize = M * WIDE;

    #[inline(always)]
    pub fn all(x: f64) -> Self {
        V([reg::load([x; WIDE]); M])
    }
    #[inline(always)]
    pub fn of(mut lane: impl FnMut(usize) -> f64) -> Self {
        V(std::array::from_fn(|r| reg::load([lane(r * WIDE), lane(r * WIDE + 1)])))
    }
    #[inline(always)]
    pub fn get(self, lane: usize) -> f64 {
        reg::store(self.0[lane / WIDE])[lane % WIDE]
    }
    /// Which lanes are under `b`'s, a bit each; a NaN is not.
    #[inline(always)]
    pub fn below(self, b: Self) -> u32 {
        let mut out = 0;
        for r in 0..M {
            out |= reg::below(self.0[r], b.0[r]) << (r * WIDE);
        }
        out
    }
}

macro_rules! lanewise {
    ($trait:ident, $fn:ident) => {
        impl<const M: usize> $trait for V<M> {
            type Output = Self;
            #[inline(always)]
            fn $fn(mut self, b: Self) -> Self {
                for r in 0..M {
                    self.0[r] = reg::$fn(self.0[r], b.0[r]);
                }
                self
            }
        }
    };
}
lanewise!(Add, add);
lanewise!(Sub, sub);
lanewise!(Mul, mul);

#[derive(Clone, Copy)]
pub struct Z<const M: usize> {
    pub re: V<M>,
    pub im: V<M>,
}

impl<const M: usize> Z<M> {
    #[inline(always)]
    pub fn all(re: f64, im: f64) -> Self {
        Z { re: V::all(re), im: V::all(im) }
    }
    #[inline(always)]
    pub fn get(self, lane: usize) -> C {
        C { re: self.re.get(lane), im: self.im.get(lane) }
    }
    #[inline(always)]
    pub fn scale(self, k: V<M>) -> Self {
        Z { re: self.re * k, im: self.im * k }
    }
    /// |z|²
    #[inline(always)]
    pub fn norm(self) -> V<M> {
        self.re * self.re + self.im * self.im
    }
    /// zⁿ
    #[inline(always)]
    pub fn pow(self, n: usize) -> Self {
        if n == 0 {
            return Z::all(1.0, 0.0);
        }
        let mut out = self;
        for _ in 1..n {
            out = out * self;
        }
        out
    }
}
impl<const M: usize> Add for Z<M> {
    type Output = Self;
    #[inline(always)]
    fn add(self, b: Self) -> Self {
        Z { re: self.re + b.re, im: self.im + b.im }
    }
}
impl<const M: usize> Sub for Z<M> {
    type Output = Self;
    #[inline(always)]
    fn sub(self, b: Self) -> Self {
        Z { re: self.re - b.re, im: self.im - b.im }
    }
}
impl<const M: usize> Mul for Z<M> {
    type Output = Self;
    #[inline(always)]
    fn mul(self, b: Self) -> Self {
        Z { re: self.re * b.re - self.im * b.im, im: self.re * b.im + self.im * b.re }
    }
}

/// One complex number, for what is decided a lane at a time.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct C {
    pub re: f64,
    pub im: f64,
}

impl C {
    pub fn abs(self) -> f64 {
        self.re.hypot(self.im)
    }
    pub fn over(self, b: C) -> C {
        let d = b.re * b.re + b.im * b.im;
        C { re: (self.re * b.re + self.im * b.im) / d, im: (self.im * b.re - self.re * b.im) / d }
    }
}
impl Add for C {
    type Output = C;
    fn add(self, b: C) -> C {
        C { re: self.re + b.re, im: self.im + b.im }
    }
}
impl Sub for C {
    type Output = C;
    fn sub(self, b: C) -> C {
        C { re: self.re - b.re, im: self.im - b.im }
    }
}
