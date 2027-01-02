//! The finished picture, taken just before the game would show it.
//!
//! The frame of a hidden game ends here. It never goes on to Windows or to an overlay such as the one of Steam:
//! nobody could see it, and an overlay that hooks the same function could call back without end.
use crate::patch;
use std::ffi::c_void;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering::SeqCst};
use std::sync::mpsc::{Sender, channel};
use std::time::{Duration, Instant};
use windows_sys::Win32::System::LibraryLoader::{GetProcAddress, LoadLibraryA};
use windows_sys::Win32::UI::WindowsAndMessaging::{CreateWindowExA, DestroyWindow, WS_POPUP};

pub static FRAMES: AtomicUsize = AtomicUsize::new(0);
/// The shortest time between two pictures in milliseconds.
pub static PACE: AtomicUsize = AtomicUsize::new(33);
static ATTACHED: AtomicBool = AtomicBool::new(false);
/// Where the wanted picture goes, and who waits for it.
type Wanted = (PathBuf, Sender<Result<String, String>>);
static WANTED: Mutex<Option<Wanted>> = Mutex::new(None);
static LAST: Mutex<Option<Instant>> = Mutex::new(None);

type Object = *mut c_void;

// Entries in the function tables of the Direct3D 11 interfaces.
const RELEASE: usize = 2;
const CHAIN_DEVICE: usize = 7;
const CHAIN_PRESENT: usize = 8;
const CHAIN_BUFFER: usize = 9;
const CHAIN_PRESENT1: usize = 22;
const DEVICE_TEXTURE: usize = 5;
const DEVICE_CONTEXT: usize = 40;
const TEXTURE_DESC: usize = 10;
const CONTEXT_MAP: usize = 14;
const CONTEXT_UNMAP: usize = 15;
const CONTEXT_COPY: usize = 47;
const CONTEXT_RESOLVE: usize = 57;
const CONTEXT_FLUSH: usize = 111;

/// Entry `n` of the object's function table.
unsafe fn entry(object: Object, n: usize) -> usize {
    unsafe { *(*(object as *const *const usize)).add(n) }
}
macro_rules! com {
    ($object:expr, $n:expr, ($($t:ty),*) -> $r:ty, $($a:expr),*) => {{
        let f: unsafe extern "system" fn(Object, $($t),*) -> $r = std::mem::transmute(entry($object, $n));
        f($object, $($a),*)
    }};
}

/// Gives an object back at the end of its scope.
struct Owned(Object);
impl Drop for Owned {
    fn drop(&mut self) {
        if !self.0.is_null() {
            unsafe { com!(self.0, RELEASE, () -> u32,) };
        }
    }
}

#[repr(C)]
struct Guid(u32, u16, u16, [u8; 8]);
const TEXTURE: Guid = Guid(0x6f15aaf2, 0xd208, 0x4e89, [0x9a, 0xb4, 0x48, 0x95, 0x35, 0xd3, 0x4f, 0x9c]);
const DEVICE: Guid = Guid(0xdb6f6ddb, 0xac77, 0x4e88, [0x82, 0x53, 0x81, 0x9d, 0xf9, 0xbb, 0xf1, 0x40]);

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Desc {
    width: u32,
    height: u32,
    mips: u32,
    array: u32,
    format: u32,
    samples: u32,
    quality: u32,
    usage: u32,
    bind: u32,
    cpu: u32,
    misc: u32,
}
#[repr(C)]
struct Mapped {
    data: *const u8,
    row: u32,
    depth: u32,
}

unsafe fn device_of(chain: Object) -> Option<(Owned, Owned)> {
    unsafe {
        let (mut device, mut context): (Object, Object) = (std::ptr::null_mut(), std::ptr::null_mut());
        if com!(chain, CHAIN_DEVICE, (*const Guid, *mut Object) -> i32, &DEVICE, &mut device) < 0 {
            return None;
        }
        com!(device, DEVICE_CONTEXT, (*mut Object) -> (), &mut context);
        Some((Owned(device), Owned(context)))
    }
}

unsafe fn copy(chain: Object, path: &Path) -> Result<String, String> {
    unsafe {
        let mut back: Object = std::ptr::null_mut();
        if com!(chain, CHAIN_BUFFER, (u32, *const Guid, *mut Object) -> i32, 0, &TEXTURE, &mut back) < 0 {
            return Err("no_picture the game gives no picture".into());
        }
        let back = Owned(back);
        let (device, context) = device_of(chain).ok_or("no_picture the game has no Direct3D 11 device")?;
        let mut desc = Desc::default();
        com!(back.0, TEXTURE_DESC, (*mut Desc) -> (), &mut desc);
        if !matches!(desc.format, 24 | 27..=29 | 87 | 88 | 90 | 91 | 93) {
            return Err(format!("no_picture the picture has the unknown format {}", desc.format));
        }
        let make = |desc: &Desc| {
            let mut texture: Object = std::ptr::null_mut();
            let made = com!(device.0, DEVICE_TEXTURE, (*const Desc, Object, *mut Object) -> i32, desc, std::ptr::null_mut(), &mut texture);
            if made < 0 { Err(format!("no_picture no room for a copy, {made:#x}")) } else { Ok(Owned(texture)) }
        };
        let one = Desc { mips: 1, array: 1, samples: 1, quality: 0, misc: 0, cpu: 0, ..desc };
        let mut plain = None;
        if desc.samples > 1 {
            let texture = make(&Desc { usage: 0, bind: 0x28, ..one })?;
            com!(context.0, CONTEXT_RESOLVE, (Object, u32, Object, u32, u32) -> (), texture.0, 0, back.0, 0, desc.format);
            plain = Some(texture);
        }
        let readable = make(&Desc { usage: 3, bind: 0, cpu: 0x20000, ..one })?;
        com!(context.0, CONTEXT_COPY, (Object, Object) -> (), readable.0, plain.as_ref().unwrap_or(&back).0);
        let mut mapped = Mapped { data: std::ptr::null(), row: 0, depth: 0 };
        let got = com!(context.0, CONTEXT_MAP, (Object, u32, u32, u32, *mut Mapped) -> i32, readable.0, 0, 1, 0, &mut mapped);
        if got < 0 {
            return Err(format!("no_picture the copy cannot be read, {got:#x}"));
        }
        let length = desc.width as usize * 4;
        let mut bytes = Vec::with_capacity(length * desc.height as usize);
        for row in 0..desc.height as usize {
            bytes.extend_from_slice(std::slice::from_raw_parts(mapped.data.add(row * mapped.row as usize), length));
        }
        com!(context.0, CONTEXT_UNMAP, (Object, u32) -> (), readable.0, 0);
        std::fs::File::create(path)
            .and_then(|mut f| f.write_all(&bytes))
            .map(|()| format!("{} {} {}", desc.width, desc.height, desc.format))
            .map_err(|e| format!("no_picture {e}"))
    }
}

/// The end of a frame: the picture if one is wanted, then the commands go to the graphics card.
unsafe fn finish(chain: Object, flags: u32) -> i32 {
    // The lowest flag only asks whether the window can be seen. The game draws less when it cannot.
    if flags & 1 != 0 {
        return 0;
    }
    FRAMES.fetch_add(1, SeqCst);
    if let Some((path, to)) = WANTED.lock().ok().and_then(|mut w| w.take()) {
        let _ = to.send(unsafe { copy(chain, &path) });
    }
    if let Some((_, context)) = unsafe { device_of(chain) } {
        unsafe { com!(context.0, CONTEXT_FLUSH, () -> (),) };
    }
    let pace = Duration::from_millis(PACE.load(SeqCst) as u64);
    if let Ok(mut last) = LAST.lock() {
        if let Some(rest) = last.and_then(|t| pace.checked_sub(t.elapsed())) {
            std::thread::sleep(rest);
        }
        *last = Some(Instant::now());
    }
    0
}
unsafe extern "system" fn present(chain: Object, _: u32, flags: u32) -> i32 {
    unsafe { finish(chain, flags) }
}
unsafe extern "system" fn present1(chain: Object, _: u32, flags: u32, _: Object) -> i32 {
    unsafe { finish(chain, flags) }
}

#[repr(C)]
struct ChainDesc {
    width: u32,
    height: u32,
    rate: [u32; 2],
    format: u32,
    order: u32,
    scaling: u32,
    samples: u32,
    quality: u32,
    usage: u32,
    buffers: u32,
    window: *mut c_void,
    windowed: i32,
    swap: u32,
    flags: u32,
}

/// All swap chains of the process share one function table. A small one of our own shows where it is.
pub unsafe fn attach() -> Result<(), String> {
    if ATTACHED.load(SeqCst) {
        return Ok(());
    }
    unsafe {
        let library = LoadLibraryA(c"d3d11.dll".as_ptr().cast());
        let make = GetProcAddress(library, c"D3D11CreateDeviceAndSwapChain".as_ptr().cast())
            .ok_or("no_picture this computer has no Direct3D 11")?;
        let window = CreateWindowExA(
            0, c"STATIC".as_ptr().cast(), c"".as_ptr().cast(), WS_POPUP, 0, 0, 8, 8,
            std::ptr::null_mut(), std::ptr::null_mut(), std::ptr::null_mut(), std::ptr::null(),
        );
        if window.is_null() {
            return Err("no_picture no window for the first look".into());
        }
        let desc = ChainDesc {
            width: 8, height: 8, rate: [0, 0], format: 28, order: 0, scaling: 0, samples: 1, quality: 0, usage: 0x20,
            buffers: 1, window, windowed: 1, swap: 0, flags: 0,
        };
        type Make = unsafe extern "system" fn(
            Object, u32, Object, u32, Object, u32, u32, *const ChainDesc, *mut Object, *mut Object, *mut u32, *mut Object,
        ) -> i32;
        let make: Make = std::mem::transmute(make);
        let none: Object = std::ptr::null_mut();
        // The graphics card first, then the one that Windows computes itself.
        let got = [1, 5].into_iter().find_map(|driver| {
            let (mut chain, mut device, mut context, mut level) = (none, none, none, 0);
            let made = make(none, driver, none, 0, none, 0, 7, &desc, &mut chain, &mut device, &mut level, &mut context);
            (made >= 0).then(|| (Owned(context), Owned(chain), Owned(device)))
        });
        let Some((_context, chain, _device)) = got else {
            DestroyWindow(window);
            return Err("no_picture no Direct3D 11 device for the first look".into());
        };
        let table = *(chain.0 as *const usize);
        let set = patch::set(table + CHAIN_PRESENT1 * 8, present1 as *const () as usize) != 0
            && patch::set(table + CHAIN_PRESENT * 8, present as *const () as usize) != 0;
        drop(chain);
        DestroyWindow(window);
        if !set {
            return Err("no_picture the function table cannot be changed".into());
        }
    }
    ATTACHED.store(true, SeqCst);
    Ok(())
}

pub fn take(path: &Path, wait: Duration) -> Result<String, String> {
    if !ATTACHED.load(SeqCst) {
        return Err("no_picture the module is not ready".into());
    }
    let (send, get) = channel();
    *WANTED.lock().map_err(|e| e.to_string())? = Some((path.into(), send));
    get.recv_timeout(wait).unwrap_or_else(|_| {
        if let Ok(mut wanted) = WANTED.lock() {
            *wanted = None;
        }
        Err("no_picture the game finished no picture in time, the graphics card may be busy".into())
    })
}
