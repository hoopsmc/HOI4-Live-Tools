//! The in-game module of hidden play. It gives a hidden game a pointer, keys and a focus of its own, answers a
//! short list of named commands on a private pipe and copies the finished picture on request.
//!
//! It loads as the controller library of the private start folder and nowhere else. Without the settings that
//! Live Tools passes to its own hidden start it does nothing at all. See inproc/windows/README.md.
#![cfg(all(windows, target_arch = "x86_64"))]

mod game;
mod input;
mod layout;
mod patch;
mod picture;
mod pipe;
mod setup;

use std::ffi::c_void;
use windows_sys::Win32::System::Diagnostics::Debug::{SEM_FAILCRITICALERRORS, SEM_NOGPFAULTERRORBOX, SetErrorMode};

const NOT_CONNECTED: u32 = 1167;

// A hidden game has no controller: a real one would steer it from the desk of the person.
#[unsafe(no_mangle)]
extern "system" fn XInputGetState(_: u32, _: *mut c_void) -> u32 {
    NOT_CONNECTED
}
#[unsafe(no_mangle)]
extern "system" fn XInputSetState(_: u32, _: *mut c_void) -> u32 {
    NOT_CONNECTED
}
#[unsafe(no_mangle)]
extern "system" fn XInputGetCapabilities(_: u32, _: u32, _: *mut c_void) -> u32 {
    NOT_CONNECTED
}
#[unsafe(no_mangle)]
extern "system" fn XInputEnable(_: i32) {}

#[unsafe(no_mangle)]
unsafe extern "system" fn DllMain(_: *mut c_void, reason: u32, _: *mut c_void) -> i32 {
    if reason == 1
        && let Some(setup) = setup::take()
    {
        // A crash ends the game at once. Nobody would see the window in which Windows reports it.
        unsafe { SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX) };
        input::attach(game::base());
        pipe::start(setup);
    }
    1
}
