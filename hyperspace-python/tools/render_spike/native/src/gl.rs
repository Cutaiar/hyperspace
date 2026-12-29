//! The GL 3.3 calls the frame makes, found through the window library's own loader.
#![allow(non_snake_case)]

use std::ffi::{c_char, c_void, CString};

pub type Loader = unsafe extern "C" fn(*const c_char) -> *const c_void;

macro_rules! gl {
    ($($name:ident($($a:ty),*) $(-> $r:ty)?;)*) => {
        pub struct Gl { $(pub $name: unsafe extern "system" fn($($a),*) $(-> $r)?,)* }
        impl Gl {
            /// # Safety
            /// A context must be current on this thread.
            pub unsafe fn load(get: Loader) -> Result<Gl, String> {
                Ok(Gl { $($name: {
                    let n = CString::new(concat!("gl", stringify!($name))).unwrap();
                    let p = get(n.as_ptr());
                    if p.is_null() { return Err(format!("no gl{}", stringify!($name))); }
                    std::mem::transmute::<*const c_void, unsafe extern "system" fn($($a),*) $(-> $r)?>(p)
                },)* })
            }
        }
    };
}

gl! {
    ActiveTexture(u32); AttachShader(u32, u32); BindBuffer(u32, u32); BindFramebuffer(u32, u32);
    BindTexture(u32, u32); BindVertexArray(u32); BlendFuncSeparate(u32, u32, u32, u32);
    BufferData(u32, isize, *const c_void, u32); Clear(u32); ClearColor(f32, f32, f32, f32);
    CompileShader(u32); CreateProgram() -> u32; CreateShader(u32) -> u32; DepthFunc(u32); DepthMask(u8);
    Disable(u32); DrawArrays(u32, i32, i32); DrawArraysInstanced(u32, i32, i32, i32); Enable(u32);
    EnableVertexAttribArray(u32); FramebufferTexture2D(u32, u32, u32, u32, i32);
    GenBuffers(i32, *mut u32); GenFramebuffers(i32, *mut u32); GenTextures(i32, *mut u32);
    GenVertexArrays(i32, *mut u32); GetAttribLocation(u32, *const c_char) -> i32; GetError() -> u32;
    GetProgramInfoLog(u32, i32, *mut i32, *mut c_char); GetProgramiv(u32, u32, *mut i32);
    GetUniformLocation(u32, *const c_char) -> i32; LinkProgram(u32);
    PixelStorei(u32, i32);
    ReadPixels(i32, i32, i32, i32, u32, u32, *mut c_void);
    ShaderSource(u32, i32, *const *const c_char, *const i32);
    TexImage2D(u32, i32, i32, i32, i32, i32, u32, u32, *const c_void); TexParameteri(u32, u32, i32);
    Uniform1f(i32, f32); Uniform1i(i32, i32); Uniform2f(i32, f32, f32); Uniform2i(i32, i32, i32);
    UniformMatrix4fv(i32, i32, u8, *const f32); UseProgram(u32);
    VertexAttribDivisor(u32, u32); VertexAttribPointer(u32, i32, u32, u8, i32, *const c_void);
    Viewport(i32, i32, i32, i32);
}

impl Gl {
    pub unsafe fn program(&self, vs: &str, fs: &str) -> Result<u32, String> {
        let p = (self.CreateProgram)();
        for (kind, src) in [(0x8B31, vs), (0x8B30, fs)] {
            let s = (self.CreateShader)(kind);
            let (ptr, len) = (src.as_ptr() as *const c_char, src.len() as i32);
            (self.ShaderSource)(s, 1, &ptr, &len);
            (self.CompileShader)(s);
            (self.AttachShader)(p, s);
        }
        (self.LinkProgram)(p);
        let mut ok = 0;
        (self.GetProgramiv)(p, 0x8B82, &mut ok);
        if ok == 0 {
            let mut log = vec![0u8; 4096];
            let mut n = 0;
            (self.GetProgramInfoLog)(p, 4096, &mut n, log.as_mut_ptr() as *mut c_char);
            return Err(String::from_utf8_lossy(&log[..n as usize]).into_owned());
        }
        Ok(p)
    }

    /// A uniform's place, -1 (which GL ignores) for one the program does not use.
    pub unsafe fn at(&self, p: u32, name: &str) -> i32 {
        let n = CString::new(name).unwrap();
        (self.GetUniformLocation)(p, n.as_ptr())
    }
}
