//! The game's own pointer, keys and focus. Nothing here reads, moves or takes the real ones.
use crate::{patch, pipe};
use std::ffi::c_void;
use std::sync::atomic::{AtomicBool, AtomicI32, AtomicU8, AtomicU32, AtomicUsize, Ordering::SeqCst};
use windows_sys::Win32::Foundation::{HWND, LPARAM, POINT, RECT, WPARAM};
use windows_sys::Win32::Graphics::Gdi::ClientToScreen;
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleA;
use windows_sys::Win32::System::SystemInformation::GetTickCount;
use windows_sys::Win32::System::Threading::GetCurrentThreadId;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::LASTINPUTINFO;
use windows_sys::Win32::UI::WindowsAndMessaging::{
    EnumThreadWindows, GetClientRect, IsWindow, MSG, PostMessageW, WM_CHAR, WM_KEYDOWN, WM_KEYUP, WM_MOUSEMOVE,
    WM_MOUSEWHEEL,
};

pub static WINDOW: AtomicUsize = AtomicUsize::new(0);
static THREAD: AtomicU32 = AtomicU32::new(0);
static X: AtomicI32 = AtomicI32::new(5);
static Y: AtomicI32 = AtomicI32::new(5);
static BUTTONS: AtomicUsize = AtomicUsize::new(0);
static KEYS: [AtomicU8; 256] = [const { AtomicU8::new(0) }; 256];
static LAST: AtomicU32 = AtomicU32::new(0);
static PEEK: AtomicUsize = AtomicUsize::new(0);
static OTHERS: AtomicBool = AtomicBool::new(false);

/// The keys a request may name: name, virtual key, scan code, extended.
const NAMED: &[(&str, u8, u8, bool)] = &[
    ("esc", 27, 1, false), ("enter", 13, 28, false), ("space", 32, 57, false), ("tab", 9, 15, false),
    ("backspace", 8, 14, false), ("delete", 46, 83, true), ("insert", 45, 82, true), ("home", 36, 71, true),
    ("end", 35, 79, true), ("pageup", 33, 73, true), ("pagedown", 34, 81, true), ("up", 38, 72, true),
    ("down", 40, 80, true), ("left", 37, 75, true), ("right", 39, 77, true), ("shift", 16, 42, false),
    ("ctrl", 17, 29, false), ("alt", 18, 56, false), ("rshift", 16, 54, false),
    ("rctrl", 17, 29, true), ("ralt", 18, 56, true), ("add", 107, 78, false), ("subtract", 109, 74, false),
    ("multiply", 106, 55, false), ("divide", 111, 53, true), ("decimal", 110, 83, false), ("numenter", 13, 28, true),
    ("num0", 96, 82, false), ("num1", 97, 79, false), ("num2", 98, 80, false), ("num3", 99, 81, false),
    ("num4", 100, 75, false), ("num5", 101, 76, false), ("num6", 102, 77, false), ("num7", 103, 71, false),
    ("num8", 104, 72, false), ("num9", 105, 73, false), ("-", 189, 12, false), ("=", 187, 13, false),
    ("[", 219, 26, false), ("]", 221, 27, false), (";", 186, 39, false), ("'", 222, 40, false),
    ("\\", 220, 43, false), (",", 188, 51, false), (".", 190, 52, false), ("/", 191, 53, false),
    ("grave", 192, 41, false),
    ("f1", 112, 59, false), ("f2", 113, 60, false), ("f3", 114, 61, false), ("f4", 115, 62, false),
    ("f5", 116, 63, false), ("f6", 117, 64, false), ("f7", 118, 65, false), ("f8", 119, 66, false),
    ("f9", 120, 67, false), ("f10", 121, 68, false), ("f11", 122, 87, false), ("f12", 123, 88, false),
    ("1", 49, 2, false), ("2", 50, 3, false), ("3", 51, 4, false), ("4", 52, 5, false), ("5", 53, 6, false),
    ("6", 54, 7, false), ("7", 55, 8, false), ("8", 56, 9, false), ("9", 57, 10, false), ("0", 48, 11, false),
    ("q", 81, 16, false), ("w", 87, 17, false), ("e", 69, 18, false), ("r", 82, 19, false), ("t", 84, 20, false),
    ("y", 89, 21, false), ("u", 85, 22, false), ("i", 73, 23, false), ("o", 79, 24, false), ("p", 80, 25, false),
    ("a", 65, 30, false), ("s", 83, 31, false), ("d", 68, 32, false), ("f", 70, 33, false), ("g", 71, 34, false),
    ("h", 72, 35, false), ("j", 74, 36, false), ("k", 75, 37, false), ("l", 76, 38, false), ("z", 90, 44, false),
    ("x", 88, 45, false), ("c", 67, 46, false), ("v", 86, 47, false), ("b", 66, 48, false), ("n", 78, 49, false),
    ("m", 77, 50, false),
];

fn window() -> HWND {
    WINDOW.load(SeqCst) as HWND
}

pub fn size() -> (i32, i32) {
    let mut r = RECT { left: 0, top: 0, right: 0, bottom: 0 };
    unsafe { GetClientRect(window(), &mut r) };
    (r.right, r.bottom)
}

fn send(message: u32, w: WPARAM, l: LPARAM) -> Result<(), String> {
    LAST.store(unsafe { GetTickCount() }, SeqCst);
    if window().is_null() || unsafe { PostMessageW(window(), message, w, l) } == 0 {
        return Err("no_window the game has no window yet".into());
    }
    Ok(())
}

fn place() -> LPARAM {
    ((Y.load(SeqCst) as isize & 0xffff) << 16) | (X.load(SeqCst) as isize & 0xffff)
}

pub fn point(x: i32, y: i32) -> Result<(), String> {
    let (w, h) = size();
    if !(0..w).contains(&x) || !(0..h).contains(&y) {
        return Err(format!("bad_argument {x} {y} lies outside the picture of {w} x {h}"));
    }
    X.store(x, SeqCst);
    Y.store(y, SeqCst);
    send(WM_MOUSEMOVE, BUTTONS.load(SeqCst), place())
}

pub fn button(name: &str, down: bool) -> Result<(), String> {
    let (key, flag, message) = match name {
        "left" => (1, 1, 0x201),
        "right" => (2, 2, 0x204),
        "middle" => (4, 0x10, 0x207),
        _ => return Err("bad_argument the button is left, right or middle".into()),
    };
    KEYS[key].store(if down { 0x80 } else { 0 }, SeqCst);
    let held = if down { BUTTONS.fetch_or(flag, SeqCst) | flag } else { BUTTONS.fetch_and(!flag, SeqCst) & !flag };
    send(message + u32::from(!down), held, place())
}

pub fn wheel(turns: i32) -> Result<(), String> {
    if turns == 0 || !(-10..=10).contains(&turns) {
        return Err("bad_argument the wheel turns 1 to 10 steps, minus is down".into());
    }
    let mut at = POINT { x: X.load(SeqCst), y: Y.load(SeqCst) };
    unsafe { ClientToScreen(window(), &mut at) };
    let place = ((at.y as isize & 0xffff) << 16) | (at.x as isize & 0xffff);
    for _ in 0..turns.abs() {
        send(WM_MOUSEWHEEL, ((120 * turns.signum()) as u16 as usize) << 16, place)?;
    }
    Ok(())
}

/// `free`: this start may use the console, so its keys are allowed.
pub fn key(name: &str, down: bool, free: bool) -> Result<(), String> {
    let (_, code, scan, extended) =
        NAMED.iter().find(|k| k.0 == name).copied().ok_or_else(|| format!("bad_argument no key is named {name}"))?;
    let held = |code: usize| KEYS[code].load(SeqCst) != 0;
    // The keys and chords with which the game opens its console on the different keyboards.
    let chord = matches!(name, "1" | "2" | "3" | "7" | "0") && (held(18) || held(16));
    if down && !free && (name == "grave" || chord) {
        return Err("test_mode_required this key opens the game's console".into());
    }
    KEYS[code as usize].store(if down { 0x80 } else { 0 }, SeqCst);
    let state = 1 | (scan as isize) << 16 | (extended as isize) << 24 | if down { 0 } else { 3 << 30 };
    send(if down { WM_KEYDOWN } else { WM_KEYUP }, code as usize, state)
}

pub fn write(text: &str, free: bool) -> Result<(), String> {
    if text.chars().count() > 200 || text.chars().any(char::is_control) {
        return Err("bad_argument up to 200 printable characters".into());
    }
    if !free && text.contains(['`', '~', '^', '§', '°', '²']) {
        return Err("test_mode_required this character opens the game's console".into());
    }
    text.encode_utf16().try_for_each(|unit| send(WM_CHAR, unit as usize, 1))
}

/// Lets go of everything that is still held, for a client that went away.
pub fn release() {
    for (code, name) in [(1, "left"), (2, "right"), (4, "middle")] {
        if KEYS[code].load(SeqCst) != 0 {
            let _ = button(name, false);
        }
    }
    for (name, code, ..) in NAMED {
        if KEYS[*code as usize].load(SeqCst) != 0 {
            let _ = key(name, false, true);
        }
    }
}

/// A window of the game's own thread, large enough to be the screen.
unsafe extern "system" fn seen(window: HWND, _: LPARAM) -> i32 {
    let mut r = RECT { left: 0, top: 0, right: 0, bottom: 0 };
    unsafe { GetClientRect(window, &mut r) };
    if r.right >= 640 && r.bottom >= 480 {
        WINDOW.store(window as usize, SeqCst);
        return 0;
    }
    1
}

type Peek = unsafe extern "system" fn(*mut MSG, HWND, u32, u32, u32) -> i32;

/// The game looks for messages in every round of its main thread. That is the moment in which commands run.
unsafe extern "system" fn peek(msg: *mut MSG, of: HWND, first: u32, last: u32, remove: u32) -> i32 {
    let me = unsafe { GetCurrentThreadId() };
    if window().is_null() || unsafe { IsWindow(window()) } == 0 {
        WINDOW.store(0, SeqCst);
        unsafe { EnumThreadWindows(me, Some(seen), 0) };
        if !window().is_null() {
            THREAD.store(me, SeqCst);
        }
    }
    if THREAD.load(SeqCst) == me {
        // A Script Extender of the player loads with the same start and asks for focus and pointer too.
        if !OTHERS.swap(true, SeqCst) {
            let extender = unsafe { GetModuleHandleA(c"winmm.dll".as_ptr().cast()) } as usize;
            if extender != 0 {
                replace(extender);
            }
        }
        pipe::work();
    }
    let real: Peek = unsafe { std::mem::transmute(PEEK.load(SeqCst)) };
    unsafe { real(msg, of, first, last, remove) }
}

unsafe extern "system" fn cursor(p: *mut POINT) -> i32 {
    let mut at = POINT { x: X.load(SeqCst), y: Y.load(SeqCst) };
    unsafe {
        if !window().is_null() {
            ClientToScreen(window(), &mut at);
        }
        *p = at;
    }
    1
}
unsafe extern "system" fn move_cursor(x: i32, y: i32) -> i32 {
    let mut at = POINT { x: 0, y: 0 };
    unsafe { ClientToScreen(window(), &mut at) };
    X.store(x - at.x, SeqCst);
    Y.store(y - at.y, SeqCst);
    1
}
unsafe extern "system" fn focus() -> HWND {
    window()
}
unsafe extern "system" fn yes(_: *const c_void) -> i32 {
    1
}
unsafe extern "system" fn no(_: *const c_void) -> i32 {
    0
}
unsafe extern "system" fn key_now(code: i32) -> i16 {
    if KEYS[code as usize & 255].load(SeqCst) != 0 { i16::MIN } else { 0 }
}
unsafe extern "system" fn all_keys(keys: *mut u8) -> i32 {
    for (n, k) in KEYS.iter().enumerate() {
        unsafe { *keys.add(n) = k.load(SeqCst) };
    }
    1
}
unsafe extern "system" fn last_input(info: *mut LASTINPUTINFO) -> i32 {
    unsafe { (*info).dwTime = LAST.load(SeqCst) };
    1
}

fn narrow(p: *const u8) -> String {
    if p.is_null() { String::new() } else { unsafe { std::ffi::CStr::from_ptr(p.cast()) }.to_string_lossy().into_owned() }
}
fn wide(p: *const u16) -> String {
    if p.is_null() {
        return String::new();
    }
    let length = (0..4096).take_while(|n| unsafe { *p.add(*n) } != 0).count();
    String::from_utf16_lossy(unsafe { std::slice::from_raw_parts(p, length) })
}
/// Nobody could press OK on a hidden desktop. The text goes to the server instead.
unsafe extern "system" fn message_a(_: HWND, text: *const u8, title: *const u8, _: u32) -> i32 {
    pipe::note(&format!("message box: {} | {}", narrow(title), narrow(text)));
    1
}
unsafe extern "system" fn message_w(_: HWND, text: *const u16, title: *const u16, _: u32) -> i32 {
    pipe::note(&format!("message box: {} | {}", wide(title), wide(text)));
    1
}
/// A web page would open in the browser on the person's desktop. 42 is the answer of a page that opened.
unsafe extern "system" fn open_a(_: HWND, _: *const u8, what: *const u8, _: *const u8, _: *const u8, _: i32) -> isize {
    pipe::note(&format!("not opened: {}", narrow(what)));
    42
}
unsafe extern "system" fn open_w(_: HWND, _: *const u16, what: *const u16, _: *const u16, _: *const u16, _: i32) -> isize {
    pipe::note(&format!("not opened: {}", wide(what)));
    42
}

fn replace(module: usize) {
    let put = |library: &str, name: &str, to: usize| unsafe { patch::import(module, library, name, to) };
    for (name, to) in [
        ("GetCursorPos", cursor as *const () as usize),
        ("SetCursorPos", move_cursor as *const () as usize),
        ("ClipCursor", yes as *const () as usize),
        ("GetForegroundWindow", focus as *const () as usize),
        ("GetActiveWindow", focus as *const () as usize),
        ("GetFocus", focus as *const () as usize),
        ("SetForegroundWindow", yes as *const () as usize),
        ("GetAsyncKeyState", key_now as *const () as usize),
        ("GetKeyState", key_now as *const () as usize),
        ("GetKeyboardState", all_keys as *const () as usize),
        ("GetLastInputInfo", last_input as *const () as usize),
        // Windows would answer at once that the real pointer left the window.
        ("TrackMouseEvent", yes as *const () as usize),
        ("MessageBoxA", message_a as *const () as usize),
        ("MessageBoxW", message_w as *const () as usize),
        // The clipboard belongs to the person. Every desktop of the computer shares it.
        ("OpenClipboard", no as *const () as usize),
    ] {
        put("user32.dll", name, to);
    }
    put("shell32.dll", "ShellExecuteA", open_a as *const () as usize);
    put("shell32.dll", "ShellExecuteW", open_w as *const () as usize);
}

pub fn attach(game: usize) {
    replace(game);
    if let Some(old) = unsafe { patch::import(game, "user32.dll", "PeekMessageW", peek as *const () as usize) } {
        PEEK.store(old, SeqCst);
    }
}
