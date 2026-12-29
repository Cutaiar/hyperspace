//! A window's frames drawn by a thread Python never owns. Python makes the window, pumps its
//! events and publishes the state; the thread here holds the GL context, reads the newest
//! state and presents. Nothing here calls into Python, so nothing here can wait for its GIL.
//! The C functions are for `ctypes` (`tools/render_spike/native.py`).

mod gl;
mod net;
mod shape;
mod triple;

use std::ffi::{c_char, c_int, c_void, CStr};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

use gl::{Gl, Loader};
use shape::{Posed, Shape};
use triple::Triple;

/// What a frame is drawn from, whole: published by Python, read by the render thread.
#[repr(C)]
#[derive(Clone, Copy)]
pub struct State {
    /// `CLOCK_MONOTONIC` seconds when the values below were made
    pub at: f64,
    pub ql: [f64; 4],
    pub qr: [f64; 4],
    /// each plane's rate, radians a second
    pub rates: [f64; 6],
    pub turn: [f64; 9],
    pub depth4: f64,
    pub zoom: f64,
    pub bright: f64,
    pub lines_alpha: f64,
    pub points_alpha: f64,
    pub phase: f64,
    pub phase_rate: f64,
    pub time: f64,
    /// column-major, as GL takes them
    pub vp: [f32; 16],
    pub model: [f32; 16],
    pub mix: f32,
    pub fx_zoom: f32,
    pub swirl: f32,
    pub segments: i32,
}

#[repr(C)]
pub struct Config {
    window: *mut c_void,
    make_current: unsafe extern "C" fn(*mut c_void),
    swap: unsafe extern "C" fn(*mut c_void),
    swap_interval: unsafe extern "C" fn(c_int),
    get_proc: Loader,
    line_vs: *const c_char,
    line_fs: *const c_char,
    point_vs: *const c_char,
    point_fs: *const c_char,
    quad_vs: *const c_char,
    fx_fs: *const c_char,
    verts: *const f64,
    n_verts: usize,
    edges: *const u32,
    n_edges: usize,
    /// how many of `verts` are dotted: the first ones, none of a curve's
    n_points: usize,
    flat: c_int,
    width: c_int,
    height: c_int,
    /// frames a second by this thread's own timer; 0: the swap waits for the display
    hz: f64,
    /// frames a second it is meant to show, whatever paces it: a real-time schedule's period
    rate: f64,
    /// carry the motion on from the published state, or draw it as published
    carry: c_int,
    /// ask for a real-time schedule
    realtime: c_int,
}
unsafe impl Send for Config {}

/// One presented frame, seconds on `CLOCK_MONOTONIC`.
#[repr(C)]
#[derive(Clone, Copy)]
pub struct Shown {
    pub presented: f64,
    /// the time the motion drawn belongs to
    pub motion_at: f64,
    /// when the state it was drawn from was made
    pub state_at: f64,
    pub cpu: f64,
}

pub struct Spike {
    state: Arc<Triple<State>>,
    snap: Arc<Triple<Vec<u8>>>,
    stop: Arc<AtomicBool>,
    log: Arc<Mutex<Vec<Shown>>>,
    served: Arc<AtomicU64>,
    said: Arc<Mutex<String>>,
    threads: Vec<JoinHandle<()>>,
}

fn clock(id: libc::clockid_t) -> f64 {
    let mut t = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    unsafe { libc::clock_gettime(id, &mut t) };
    t.tv_sec as f64 + t.tv_nsec as f64 * 1e-9
}

/// Python's `time.monotonic`: macOS's is `mach_absolute_time`, which stops while it sleeps.
#[cfg(target_os = "macos")]
fn now() -> f64 {
    clock(libc::CLOCK_UPTIME_RAW)
}
#[cfg(not(target_os = "macos"))]
fn now() -> f64 {
    clock(libc::CLOCK_MONOTONIC)
}

#[cfg(target_os = "macos")]
fn realtime(rate: f64) -> String {
    // 3 ms of work promised in each period, done within half of it
    extern "C" {
        fn mach_thread_self() -> u32;
        fn thread_policy_set(t: u32, flavor: u32, policy: *const u32, count: u32) -> c_int;
        fn mach_timebase_info(info: *mut [u32; 2]) -> c_int;
    }
    unsafe {
        let mut tb = [0u32; 2];
        mach_timebase_info(&mut tb);
        let ticks = |ms: f64| (ms * 1e6 * tb[1] as f64 / tb[0] as f64) as u32;
        let period = 1000.0 / rate;
        let policy = [ticks(period), ticks(3.0), ticks(period / 2.0), 1];
        match thread_policy_set(mach_thread_self(), 2, policy.as_ptr(), 4) {
            0 => "time-constraint".into(),
            e => format!("refused ({e})"),
        }
    }
}

#[cfg(not(target_os = "macos"))]
fn realtime(_rate: f64) -> String {
    let p = libc::sched_param { sched_priority: 20 };
    match unsafe { libc::sched_setscheduler(0, libc::SCHED_FIFO, &p) } {
        0 => "SCHED_FIFO 20".into(),
        _ => format!("refused ({})", std::io::Error::last_os_error()),
    }
}

struct Pass {
    prog: u32,
    vao: u32,
    buf: u32,
}

struct Scene {
    gl: Gl,
    lines: Pass,
    points: Pass,
    fx: u32,
    empty: u32,
    fbo: u32,
    tex: u32,
    size: (i32, i32),
    posed: Posed,
    shape: Shape,
    frame: i32,
}

const TRIANGLES: u32 = 4;
const DEPTH_ALPHA: f64 = 0.25;

impl Scene {
    unsafe fn new(c: &Config) -> Result<Scene, String> {
        let gl = Gl::load(c.get_proc)?;
        let text = |p: *const c_char| CStr::from_ptr(p).to_str().unwrap();
        let mut inst = 0;
        (gl.GenBuffers)(1, &mut inst);
        (gl.BindBuffer)(0x8892, inst);
        let one = [0.0f32, 0.0, 1.0, 1.0];
        (gl.BufferData)(0x8892, 16, one.as_ptr().cast(), 0x88E4);
        let pass = |vs, fs, attrs: &[(&str, i32)]| -> Result<Pass, String> {
            let prog = gl.program(text(vs), text(fs))?;
            let (mut vao, mut buf) = (0, 0);
            (gl.GenVertexArrays)(1, &mut vao);
            (gl.GenBuffers)(1, &mut buf);
            (gl.BindVertexArray)(vao);
            let stride: i32 = attrs.iter().map(|a| a.1 * 4).sum();
            let mut off = 0usize;
            (gl.BindBuffer)(0x8892, buf);
            for (name, n) in attrs {
                let n0 = std::ffi::CString::new(*name).unwrap();
                let at = (gl.GetAttribLocation)(prog, n0.as_ptr());
                if at >= 0 {
                    (gl.EnableVertexAttribArray)(at as u32);
                    (gl.VertexAttribPointer)(at as u32, *n, 0x1406, 0, stride, off as *const c_void);
                }
                off += *n as usize * 4;
            }
            (gl.BindBuffer)(0x8892, inst);
            let at = (gl.GetAttribLocation)(prog, c"in_inst".as_ptr()) as u32;
            (gl.EnableVertexAttribArray)(at);
            (gl.VertexAttribPointer)(at, 4, 0x1406, 0, 16, std::ptr::null());
            (gl.VertexAttribDivisor)(at, 1);
            Ok(Pass { prog, vao, buf })
        };
        let lines = pass(c.line_vs, c.line_fs,
                         &[("in_a", 3), ("in_b", 3), ("in_corner", 2), ("in_width", 1), ("in_alpha", 1), ("in_rgb", 3)])?;
        let points = pass(c.point_vs, c.point_fs,
                          &[("in_pos", 3), ("in_corner", 2), ("in_size", 1), ("in_alpha", 1), ("in_rgb", 3)])?;
        let fx = gl.program(text(c.quad_vs), text(c.fx_fs))?;
        let (mut empty, mut fbo, mut tex) = (0, 0, [0u32; 2]);
        (gl.GenVertexArrays)(1, &mut empty);
        (gl.GenFramebuffers)(1, &mut fbo);
        (gl.GenTextures)(2, tex.as_mut_ptr());
        (gl.BindFramebuffer)(0x8D40, fbo);
        for (t, inner, fmt, kind, filter, slot) in [
            (tex[0], 0x8058, 0x1908, 0x1401, 0x2601, 0x8CE0),
            (tex[1], 0x81A6, 0x1902, 0x1405, 0x2600, 0x8D00),
        ] {
            (gl.BindTexture)(0x0DE1, t);
            (gl.TexImage2D)(0x0DE1, 0, inner, c.width, c.height, 0, fmt, kind, std::ptr::null());
            for (k, v) in [(0x2801, filter), (0x2800, filter), (0x2802, 0x812F), (0x2803, 0x812F)] {
                (gl.TexParameteri)(0x0DE1, k, v);
            }
            (gl.FramebufferTexture2D)(0x8D40, slot, 0x0DE1, t, 0);
        }
        let verts = std::slice::from_raw_parts(c.verts as *const [f64; 4], c.n_verts).to_vec();
        let edges = std::slice::from_raw_parts(c.edges as *const [u32; 2], c.n_edges).to_vec();
        Ok(Scene { gl, lines, points, fx, empty, fbo, tex: tex[0], size: (c.width, c.height),
                   posed: Posed::default(), shape: Shape { v: verts, e: edges, dots: c.n_points, flat: c.flat != 0 }, frame: 0 })
    }

    /// The scene, then the effect over it into the window. `dt`: how far past `s` to carry it.
    unsafe fn draw(&mut self, s: &State, dt: f64) {
        let (ql, qr) = if dt == 0.0 { (s.ql, s.qr) } else { shape::carried(s, dt) };
        self.posed.pose(&self.shape, s, ql, qr, 1.0);
        let gl = &self.gl;
        let (w, h) = self.size;
        (gl.BindFramebuffer)(0x8D40, self.fbo);
        (gl.Viewport)(0, 0, w, h);
        (gl.DepthMask)(1);
        (gl.ClearColor)(0.0, 0.0, 0.0, 1.0);
        (gl.Clear)(0x4100);
        (gl.Enable)(0x0BE2);
        (gl.Enable)(0x0B71);
        (gl.DepthFunc)(0x0203);
        (gl.DepthMask)(0);
        (gl.BlendFuncSeparate)(0x0302, 0x0303, 1, 0x0303);
        let draws = [(&self.lines, &self.posed.lines, 13, self.posed.l_top),
                     (&self.points, &self.posed.points, 10, self.posed.p_top)];
        for (p, verts, _, _) in &draws {
            (gl.UseProgram)(p.prog);
            (gl.UniformMatrix4fv)(gl.at(p.prog, "u_vp"), 1, 0, s.vp.as_ptr());
            (gl.UniformMatrix4fv)(gl.at(p.prog, "u_model"), 1, 0, s.model.as_ptr());
            (gl.Uniform1f)(gl.at(p.prog, "u_depth_alpha"), -1.0);
            (gl.Uniform1f)(gl.at(p.prog, "u_wscale"), 1.0);
            (gl.Uniform2f)(gl.at(p.prog, "u_size"), w as f32, h as f32);
            (gl.Uniform2f)(gl.at(p.prog, "u_px"), w as f32, h as f32);
            (gl.BindBuffer)(0x8892, p.buf);
            // orphaned: the GPU may still read the last frame's
            let n = std::mem::size_of_val(verts.as_slice()) as isize;
            (gl.BufferData)(0x8892, n, std::ptr::null(), 0x88E8);
            (gl.BufferData)(0x8892, n, verts.as_ptr().cast(), 0x88E8);
        }
        for depth in [false, true] {
            if depth {
                (gl.DepthMask)(1);
                (gl.BlendFuncSeparate)(0, 1, 0, 1);
            }
            for (p, verts, row, top) in &draws {
                if depth && *top <= DEPTH_ALPHA {
                    continue;
                }
                (gl.UseProgram)(p.prog);
                if depth {
                    (gl.Uniform1f)(gl.at(p.prog, "u_depth_alpha"), DEPTH_ALPHA as f32);
                }
                (gl.BindVertexArray)(p.vao);
                (gl.DrawArraysInstanced)(TRIANGLES, 0, (verts.len() / row) as i32, 1);
            }
        }
        (gl.Disable)(0x0B71);
        (gl.Disable)(0x0BE2);
        (gl.BindFramebuffer)(0x8D40, 0);
        (gl.Viewport)(0, 0, w, h);
        let p = self.fx;
        (gl.UseProgram)(p);
        (gl.ActiveTexture)(0x84C0);
        (gl.BindTexture)(0x0DE1, self.tex);
        for (k, v) in [("u_src", 0), ("u_frame", self.frame), ("u_blend", 0), ("u_opaque", 1), ("u_aux", 1),
                       ("u_aux_on", 0), ("u_field", 3), ("u_field_on", 0), ("u_field_show", 0), ("u_scaled", 0),
                       ("u_segments", s.segments)] {
            (gl.Uniform1i)(gl.at(p, k), v);
        }
        for (k, v) in [("u_phase", (s.phase + s.phase_rate * dt) as f32), ("u_time", (s.time + dt) as f32),
                       ("u_dt", 1.0 / 60.0), ("u_mix", s.mix), ("u_zoom", s.fx_zoom), ("u_swirl", s.swirl)] {
            (gl.Uniform1f)(gl.at(p, k), v);
        }
        (gl.Uniform2f)(gl.at(p, "u_res"), w as f32, h as f32);
        (gl.Uniform2i)(gl.at(p, "u_origin"), 0, 0);
        (gl.BindVertexArray)(self.empty);
        (gl.DrawArrays)(TRIANGLES, 0, 3);
        self.frame += 1;
    }
}

fn render(c: Config, state: Arc<Triple<State>>, stop: Arc<AtomicBool>, log: Arc<Mutex<Vec<Shown>>>,
          said: Arc<Mutex<String>>) {
    unsafe {
        (c.make_current)(c.window);
        (c.swap_interval)(if c.hz > 0.0 { 0 } else { 1 });
        let mut scene = match Scene::new(&c) {
            Ok(s) => s,
            Err(e) => {
                *said.lock().unwrap() = format!("error: {e}");
                return;
            }
        };
        if c.realtime != 0 {
            *said.lock().unwrap() = realtime(c.rate);
        }
        // kept here and handed over at the end, so the loop takes no lock and grows no buffer
        let mut shown: Vec<Shown> = Vec::with_capacity(1 << 17);
        let period = Duration::from_secs_f64(if c.hz > 0.0 { 1.0 / c.hz } else { 0.0 });
        let mut due = Instant::now();
        while !stop.load(Relaxed) {
            let cpu = clock(libc::CLOCK_THREAD_CPUTIME_ID);
            let s = state.read();
            let motion_at = if c.carry != 0 { now() } else { s.at };
            scene.draw(s, (motion_at - s.at).max(0.0));
            (c.swap)(c.window);
            if shown.len() < shown.capacity() {
                shown.push(Shown { presented: now(), motion_at, state_at: s.at,
                                   cpu: clock(libc::CLOCK_THREAD_CPUTIME_ID) - cpu });
            }
            if c.hz > 0.0 {
                due += period;
                let t = Instant::now();
                if due > t {
                    std::thread::sleep(due - t);
                } else {
                    due = t; // a late frame is not made up by a burst
                }
            }
        }
        let e = (scene.gl.GetError)();
        if e != 0 {
            *said.lock().unwrap() = format!("error: GL {e:#x}");
        }
        (c.make_current)(std::ptr::null_mut());
        *log.lock().unwrap() = shown;
    }
}

/// Starts the render thread, and with an `addr` the socket thread.
/// # Safety
/// `c` and all it points to are whole; its window's context is current on no thread.
#[no_mangle]
pub unsafe extern "C" fn rs_start(c: *const Config, first: *const State, addr: *const c_char) -> *mut Spike {
    let c = std::ptr::read(c);
    let mut sp = Spike {
        state: Arc::new(Triple::new(*first)),
        snap: Arc::new(Triple::new(Vec::new())),
        stop: Arc::new(AtomicBool::new(false)),
        log: Arc::default(),
        served: Arc::default(),
        said: Arc::default(),
        threads: Vec::new(),
    };
    if !addr.is_null() {
        let a = CStr::from_ptr(addr).to_str().unwrap().to_owned();
        let (snap, stop, served) = (sp.snap.clone(), sp.stop.clone(), sp.served.clone());
        sp.threads.push(std::thread::Builder::new().name("hs-net".into())
            .spawn(move || net::serve(a, snap, stop, served)).unwrap());
    }
    let (state, stop, log, said) = (sp.state.clone(), sp.stop.clone(), sp.log.clone(), sp.said.clone());
    let own = Owned::of(c);
    sp.threads.push(std::thread::Builder::new().name("hs-render".into())
        .spawn(move || { let own = own; render(own.config(), state, stop, log, said) }).unwrap());
    Box::into_raw(Box::new(sp))
}

/// A config whose strings and arrays outlive the caller's.
struct Owned {
    c: Config,
    text: Vec<std::ffi::CString>,
    verts: Vec<f64>,
    edges: Vec<u32>,
}

impl Owned {
    unsafe fn of(c: Config) -> Owned {
        let text = [c.line_vs, c.line_fs, c.point_vs, c.point_fs, c.quad_vs, c.fx_fs]
            .iter().map(|p| CStr::from_ptr(*p).to_owned()).collect();
        let verts = std::slice::from_raw_parts(c.verts, c.n_verts * 4).to_vec();
        let edges = std::slice::from_raw_parts(c.edges, c.n_edges * 2).to_vec();
        Owned { c, text, verts, edges }
    }

    fn config(&self) -> Config {
        let mut c = unsafe { std::ptr::read(&self.c) };
        [c.line_vs, c.line_fs, c.point_vs, c.point_fs, c.quad_vs, c.fx_fs] =
            std::array::from_fn(|i| self.text[i].as_ptr());
        c.verts = self.verts.as_ptr();
        c.edges = self.edges.as_ptr();
        c
    }
}

/// # Safety
/// `sp` is `rs_start`'s; one thread publishes.
#[no_mangle]
pub unsafe extern "C" fn rs_publish(sp: *const Spike, s: *const State) {
    (*sp).state.write(|slot| *slot = *s);
}

/// # Safety
/// As `rs_publish`; `data` holds `n` bytes of JSON.
#[no_mangle]
pub unsafe extern "C" fn rs_publish_reads(sp: *const Spike, data: *const u8, n: usize) {
    let data = std::slice::from_raw_parts(data, n);
    (*sp).snap.write(|slot| {
        slot.clear();
        slot.extend_from_slice(data);
    });
}

/// Ends the threads. Returns how many frames were shown.
/// # Safety
/// `sp` is `rs_start`'s.
#[no_mangle]
pub unsafe extern "C" fn rs_stop(sp: *mut Spike) -> usize {
    (*sp).stop.store(true, Relaxed);
    for t in std::mem::take(&mut (*sp).threads) {
        let _ = t.join();
    }
    let n = (*sp).log.lock().unwrap().len();
    n
}

/// # Safety
/// After `rs_stop`, `out` room for the frames it returned and `said` for 256 bytes.
#[no_mangle]
pub unsafe extern "C" fn rs_take(sp: *mut Spike, out: *mut Shown, said: *mut u8) -> u64 {
    let sp = Box::from_raw(sp);
    let log = sp.log.lock().unwrap();
    std::ptr::copy_nonoverlapping(log.as_ptr(), out, log.len());
    let words = sp.said.lock().unwrap();
    let n = words.len().min(255);
    std::ptr::copy_nonoverlapping(words.as_ptr(), said, n);
    *said.add(n) = 0;
    sp.served.load(Relaxed)
}

/// One frame of `s` drawn on the calling thread, its window's RGB rows bottom up into `out`.
/// # Safety
/// As `rs_start`, but the window's context is current here; `out` holds width × height × 3.
#[no_mangle]
pub unsafe extern "C" fn rs_picture(c: *const Config, s: *const State, out: *mut u8) -> c_int {
    let c = std::ptr::read(c);
    let mut scene = match Scene::new(&c) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("{e}");
            return -1;
        }
    };
    // an error the caller left behind is not this frame's
    while (scene.gl.GetError)() != 0 {}
    scene.draw(&*s, 0.0);
    (scene.gl.PixelStorei)(0x0D05, 1);
    (scene.gl.ReadPixels)(0, 0, c.width, c.height, 0x1907, 0x1401, out.cast());
    (scene.gl.GetError)() as c_int
}
