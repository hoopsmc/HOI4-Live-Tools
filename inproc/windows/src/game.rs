//! What the module does inside the game, always on its main thread. Every address comes from the table of the
//! running executable, none from a request.
use crate::input;
use crate::layout::Layout;
use std::collections::HashSet;
use std::ffi::c_void;
use std::sync::atomic::{AtomicI32, Ordering::SeqCst};
use windows_sys::Win32::System::Diagnostics::Debug::ReadProcessMemory;
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::System::Threading::GetCurrentProcess;

/// The game hour at which the clock stops, zero for none.
static STOP_AT: AtomicI32 = AtomicI32::new(0);

pub fn base() -> usize {
    unsafe { GetModuleHandleW(std::ptr::null()) as usize }
}

/// Reads without a fault, whatever the address is.
fn read<const N: usize>(address: usize) -> Option<[u8; N]> {
    let (mut data, mut got) = ([0u8; N], 0usize);
    let fine = address >= 0x10000
        && unsafe {
            ReadProcessMemory(GetCurrentProcess(), address as *const c_void, data.as_mut_ptr().cast(), N, &mut got)
        } != 0;
    (fine && got == N).then_some(data)
}
fn pointer(address: usize) -> Option<usize> {
    read(address).map(usize::from_le_bytes)
}
fn bytes(address: usize, length: usize) -> Option<Vec<u8>> {
    let (mut data, mut got) = (vec![0u8; length], 0usize);
    let fine = length == 0
        || address >= 0x10000
            && unsafe {
                ReadProcessMemory(GetCurrentProcess(), address as *const c_void, data.as_mut_ptr().cast(), length, &mut got)
            } != 0;
    (fine && got == length).then_some(data)
}
fn string(address: usize, limit: usize) -> Option<String> {
    let (size, room) = (pointer(address + 16)?, pointer(address + 24)?);
    if size > limit || room < size {
        return None;
    }
    let data = bytes(if room < 16 { address } else { pointer(address)? }, size)?;
    Some(String::from_utf8_lossy(&data).into_owned())
}

#[derive(PartialEq, Clone, Copy)]
pub enum State {
    /// No menu and no campaign yet, such as during the first loading screen.
    Starting,
    Menu,
    SinglePlayer,
}

pub struct Game {
    pub layout: Layout,
    pub base: usize,
    /// Console and script are allowed for this start.
    pub test: bool,
    end: usize,
}

impl Game {
    pub fn new(layout: Layout, test: bool) -> Self {
        let base = base();
        let header = base + read::<4>(base + 0x3c).map_or(0, |b| u32::from_le_bytes(b) as usize);
        let size = read::<4>(header + 24 + 56).map_or(0, |b| u32::from_le_bytes(b) as usize);
        Self { layout, base, test, end: base + size }
    }

    fn is(&self, object: usize, kind: usize) -> bool {
        pointer(object) == Some(self.base + kind)
    }

    fn idler(&self) -> usize {
        pointer(self.base + self.layout.idler).unwrap_or(0)
    }

    /// The server object of the running session: the way from the screen over the application.
    fn server(&self, idler: usize) -> Option<usize> {
        let l = &self.layout;
        let application = pointer(idler + l.idler_application)?;
        if !self.is(application, l.application_type) {
            return None;
        }
        let session = pointer(application + l.application_session)?;
        if !self.is(session, l.session_type) {
            return None;
        }
        pointer(session + l.session_server).filter(|s| *s != 0)
    }

    /// Single player only. The game gives a single-player session a server of its own class. A network session of
    /// any kind is refused, and so is one that cannot be told.
    pub fn state(&self) -> Result<State, String> {
        let l = &self.layout;
        let idler = self.idler();
        if idler == 0 {
            return Ok(State::Starting);
        }
        let server = self.server(idler);
        let network = [l.network_server_type, l.dedicated_server_type, l.proxy_server_type];
        if server.is_some_and(|s| network.iter().any(|n| self.is(s, *n))) {
            return Err("single_player_required this is a multiplayer session".into());
        }
        if self.is(idler, l.menu_idler_type) {
            return Ok(State::Menu);
        }
        if !self.is(idler, l.ingame_idler_type) {
            return Err("unknown_session this screen is neither the main menu nor a campaign".into());
        }
        match server {
            Some(s) if self.is(s, l.single_server_type) => Ok(State::SinglePlayer),
            _ => Err("single_player_required the session cannot be told to be single player".into()),
        }
    }

    fn campaign(&self) -> Result<usize, String> {
        let state = pointer(self.base + self.layout.game_state).unwrap_or(0);
        if self.state()? == State::SinglePlayer && self.is(state, self.layout.game_state_type) {
            return Ok(self.idler());
        }
        Err("no_campaign no campaign is loaded".into())
    }

    fn gui(&self) -> Result<usize, String> {
        pointer(self.base + self.layout.gui).filter(|g| *g != 0).ok_or("no_window the game has no controls yet".into())
    }

    /// The place on the screen of controls that are alive now. A destroyed one is answered with a minus sign: asking
    /// it would end the game.
    pub fn place(&self, asked: &[usize]) -> Result<String, String> {
        let list = self.gui()? + self.layout.gui_controls;
        let [data, sizes] = [pointer(list), pointer(list + 8)].map(|v| v.unwrap_or(0));
        let count = sizes >> 32;
        if count > 200_000 || count > sizes & 0xffff_ffff {
            return Err("no_window the list of controls cannot be read".into());
        }
        let list = bytes(data, count * 8).ok_or("no_window the list of controls cannot be read")?;
        let alive: HashSet<usize> = list.chunks_exact(8).map(|c| usize::from_le_bytes(c.try_into().unwrap())).collect();
        let inside = |a: usize| (self.base..self.end).contains(&a);
        let one = |control: &usize| -> Option<String> {
            let table = pointer(*control).filter(|t| alive.contains(control) && inside(*t))?;
            let function = pointer(table + self.layout.place_slot * 8).filter(|f| inside(*f))?;
            let mut at = [0i32; 4];
            let ask: unsafe extern "system" fn(usize, *mut i32) -> usize = unsafe { std::mem::transmute(function) };
            unsafe { ask(*control, at.as_mut_ptr()) };
            Some(format!("{},{}", at[0], at[1]))
        };
        Ok(asked.iter().map(|c| one(c).unwrap_or("-".into())).collect::<Vec<_>>().join(";"))
    }

    /// The name of the control under the pointer.
    fn hovered(&self) -> String {
        let l = &self.layout;
        let control = self.gui().ok().and_then(|g| pointer(g + l.gui_hover)).unwrap_or(0);
        let kind = pointer(control + l.control_type).and_then(|t| string(t + l.type_name, 200));
        format!("{} {}", string(control + l.control_name, 200).unwrap_or_default(), kind.unwrap_or_default())
    }

    /// Pointer and keys: allowed in the main menu and in a single-player campaign.
    pub fn may_act(&self) -> Result<(), String> {
        self.state().map(|_| ())
    }

    pub fn press(&self, button: &str, down: bool) -> Result<(), String> {
        if down && self.state()? == State::Menu && self.hovered().contains("multi_player") {
            return Err("single_player_required hidden play has no multiplayer".into());
        }
        input::button(button, down)
    }

    pub fn paused(&self, idler: usize) -> Option<bool> {
        read::<1>(idler + self.layout.idler_paused).map(|b| b[0] != 0)
    }

    fn date(&self) -> Option<i32> {
        let state = pointer(self.base + self.layout.game_state)?;
        read(state + self.layout.state_date).map(i32::from_le_bytes)
    }

    /// Runs the clock for this many game hours. The module stops it itself, so that no day is played too much.
    pub fn run(&self, hours: i32) -> Result<(), String> {
        if !(1..=24 * 366 * 10).contains(&hours) {
            return Err("bad_argument 1 hour to 10 years".into());
        }
        self.campaign()?;
        let now = self.date().filter(|d| *d > 0).ok_or("no_campaign the date cannot be read")?;
        self.pause(false)?;
        STOP_AT.store(now + hours, SeqCst);
        Ok(())
    }

    /// In every round of the main thread: has the wanted hour come?
    pub fn stop_on_time(&self) {
        let until = STOP_AT.load(SeqCst);
        // A loaded save or the main menu in between ends the run without a word.
        if until != 0 && self.date().is_none_or(|d| d >= until || until - d > 24 * 366 * 10) {
            let _ = self.pause(true);
        }
    }

    /// The game's own switch of the clock.
    pub fn pause(&self, on: bool) -> Result<(), String> {
        STOP_AT.store(0, SeqCst);
        let idler = self.campaign()?;
        if self.paused(idler) != Some(on) {
            let toggle: unsafe extern "system" fn(usize, usize) -> usize =
                unsafe { std::mem::transmute(self.base + self.layout.pause_toggle) };
            unsafe { toggle(idler, 1) };
        }
        if self.paused(idler) == Some(on) { Ok(()) } else { Err("not_done the clock did not follow".into()) }
    }

    /// One line of the game's console, through the functions its own console window uses.
    pub fn console(&self, line: &str) -> Result<String, String> {
        if !self.test {
            return Err("test_mode_required the console is for test mode, which is set when the game starts".into());
        }
        self.campaign()?;
        if line.is_empty() || line.len() > 0xe000 || line.chars().any(char::is_control) {
            return Err("bad_argument one line of text up to 57344 bytes".into());
        }
        // The game keeps short texts inside the string object and longer ones behind a pointer.
        let mut text = [0u64; 4];
        let long = std::ffi::CString::new(line).map_err(|e| e.to_string())?;
        if line.len() < 16 {
            let inside = text.as_mut_ptr().cast::<u8>();
            unsafe { std::ptr::copy_nonoverlapping(line.as_ptr(), inside, line.len()) };
            text[3] = 15;
        } else {
            text[0] = long.as_ptr() as u64;
            text[3] = line.len() as u64;
        }
        text[2] = line.len() as u64;
        let mut words = [0u64; 128];
        let mut result = [0u64; 128];
        let l = &self.layout;
        unsafe {
            type Manager = unsafe extern "system" fn() -> usize;
            type Split = unsafe extern "system" fn(*const u64, *mut u64, usize) -> usize;
            type Execute = unsafe extern "system" fn(usize, *mut u64, usize) -> usize;
            let manager: Manager = std::mem::transmute(self.base + l.console_manager);
            let split: Split = std::mem::transmute(self.base + l.console_split);
            let execute: Execute = std::mem::transmute(self.base + l.console_execute);
            let manager = manager();
            let words = split(text.as_ptr(), words.as_mut_ptr(), 0x20);
            execute(manager, result.as_mut_ptr(), words);
        }
        let said = string(result.as_ptr() as usize + 8, 1 << 20).unwrap_or_default();
        if result[0] as u8 == 0 { Err(format!("refused {said}")) } else { Ok(said) }
    }
}
