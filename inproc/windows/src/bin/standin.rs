//! A harmless program for the tests. It has the same kinds of objects in its memory as the game, a window on the
//! desktop it is given, a clock, menus, an event and saves, and nothing of the game itself. Built with the feature
//! `standin` only, never part of a release. `--layout` prints its address table and ends.
#![cfg(all(windows, target_arch = "x86_64"))]
#![allow(static_mut_refs)]

include!(concat!(env!("OUT_DIR"), "/layouts.rs"));

use std::ffi::c_void;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::time::{Duration, Instant};
use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, RECT, WPARAM};
use windows_sys::Win32::System::LibraryLoader::{GetModuleHandleW, GetProcAddress, LoadLibraryA};
use windows_sys::Win32::UI::WindowsAndMessaging::*;

#[link(name = "xinput1_3", kind = "raw-dylib")]
unsafe extern "system" {
    fn XInputGetState(index: u32, state: *mut c_void) -> u32;
}

const WIDTH: i32 = 1280;
const HEIGHT: i32 = 720;
const SIZE: usize = 0x1400;
const PLACE: usize = 0x1300;
const KINDS: [&[u8]; 16] = [
    b".?AVCStandinWindow@@", b".?AVCInstantTextBox@@", b".?AVCStandinButtonStandard@@", b".?AVCTextSprite@@",
    b".?AVIngame@@", b".?AVMenu@@", b".?AVState@@", b".?AVApplication@@", b".?AVSession@@", b".?AVSingle@@",
    b".?AVNetwork@@", b".?AVDedicated@@", b".?AVProxy@@", b".?AVEdit@@", b".?AV1@@", b".?AV2@@",
];
const WINDOW: usize = 0;
const LABEL: usize = 1;
const BUTTON: usize = 2;
const SPRITE: usize = 3;
const EDIT: usize = 13;

// Function tables with the type information of each kind in front, as a C++ compiler lays them out.
static mut TABLES_HERE: [[usize; 12]; 16] = [[0; 12]; 16];
static mut LOCATORS: [[u32; 8]; 16] = [[0; 8]; 16];
static mut TYPES: [[u8; 64]; 16] = [[0; 64]; 16];
// The pointers the game keeps: controls, screen, state, countries.
static mut GUI: usize = 0;
static mut IDLER: usize = 0;
static mut STATE: usize = 0;
static mut TAGS: usize = 0;

static READY: AtomicBool = AtomicBool::new(false);
static mut LAYOUT: Layout = TABLES[0].2;
static mut WORLD: Option<World> = None;

fn base() -> usize {
    unsafe { GetModuleHandleW(std::ptr::null()) as usize }
}
fn table(kind: usize) -> usize {
    unsafe { &raw const TABLES_HERE[kind][1] as usize }
}
fn put<T>(address: usize, value: T) {
    unsafe { (address as *mut T).write_unaligned(value) }
}
fn get<T: Copy>(address: usize) -> T {
    unsafe { (address as *const T).read_unaligned() }
}
fn room(size: usize) -> usize {
    Box::leak(vec![0u64; size / 8].into_boxed_slice()).as_mut_ptr() as usize
}
fn text(at: usize, value: &str) {
    put(at + 16, value.len());
    if value.len() < 16 {
        put(at, [0u8; 16]);
        unsafe { std::ptr::copy_nonoverlapping(value.as_ptr(), at as *mut u8, value.len()) };
        put(at + 24, 15usize);
    } else {
        put(at, Box::leak(value.to_string().into_boxed_str()).as_ptr() as usize);
        put(at + 24, value.len());
    }
}
fn read_text(at: usize) -> String {
    let (size, most) = (get::<usize>(at + 16), get::<usize>(at + 24));
    let from = if most < 16 { at } else { get::<usize>(at) };
    String::from_utf8_lossy(unsafe { std::slice::from_raw_parts(from as *const u8, size) }).into_owned()
}
fn list(at: usize, items: &[usize]) {
    let data = Box::leak(items.to_vec().into_boxed_slice());
    put(at, data.as_ptr() as usize);
    put(at + 8, items.len() as i32);
    put(at + 12, items.len() as i32);
}

fn object(kind: usize) -> usize {
    let at = room(SIZE);
    put(at, table(kind));
    at
}

/// The function of a control that tells its place.
extern "system" fn place(control: usize, to: *mut i32) -> usize {
    put(to as usize, get::<[i32; 2]>(control + PLACE));
    to as usize
}
extern "system" fn toggle(idler: usize, _: usize) -> usize {
    let at = idler + unsafe { LAYOUT.idler_paused };
    put(at, 1 - get::<u8>(at));
    0
}
extern "system" fn manager() -> usize {
    1
}
extern "system" fn split(line: *const u64, words: *mut u64, _: usize) -> usize {
    put(words as usize, Box::leak(Box::new(read_text(line as usize))) as *const String as usize);
    words as usize
}
extern "system" fn execute(_: usize, result: *mut u64, words: usize) -> usize {
    let line: &String = unsafe { &*get::<*const String>(words) };
    let (fine, said) = unsafe { WORLD.as_mut().unwrap() }.command(line);
    put(result as usize, fine as u8);
    text(result as usize + 8, &said);
    result as usize
}

/// The module asks as soon as it is loaded, which is before `main` has filled the table.
#[unsafe(no_mangle)]
extern "C" fn standin_table() -> *const Layout {
    while !READY.load(SeqCst) {
        std::thread::sleep(Duration::from_millis(1));
    }
    &raw const LAYOUT
}

#[derive(Clone)]
struct Seen {
    at: usize,
    name: String,
    kind: usize,
    place: [i32; 2],
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Screen {
    Menu,
    Single,
    Scenario,
    Countries,
    Ready,
    FrontLoad,
    Loading,
    Campaign,
    Pause,
    Save,
    Load,
    Confirm,
}

struct World {
    screen: Screen,
    seen: Vec<Seen>,
    all: Vec<usize>,
    line: i32,
    hover: Option<usize>,
    country: String,
    typed: String,
    picked: String,
    event: Option<String>,
    until: Option<(Instant, i32, String)>,
    user: PathBuf,
    network: bool,
    ending: bool,
}

impl World {
    fn control(&mut self, kind: usize, name: &str, words: &str) -> usize {
        let l = unsafe { LAYOUT };
        let at = object(kind);
        text(at + l.control_name, name);
        put(at + l.control_flags, l.control_shown as u8);
        let place = [80, 40 + self.line * 26];
        if kind != WINDOW {
            self.line += 1;
        }
        put(at + PLACE, place);
        if kind == LABEL {
            text(at + l.text_box_text, words);
        } else if kind == BUTTON {
            let face = object(SPRITE);
            text(face + l.face_text, words);
            put(at + l.button_face, face);
        }
        self.all.push(at);
        self.seen.push(Seen { at, name: name.into(), kind, place });
        at
    }
    fn window(&mut self, name: &str, children: &[usize]) -> usize {
        let at = self.control(WINDOW, name, "");
        list(at + unsafe { LAYOUT.window_children }, children);
        at
    }
    fn buttons(&mut self, window: &str, names: &[(&str, &str)]) {
        let made: Vec<usize> = names.iter().map(|(n, t)| self.control(if *n == "game_name" { EDIT } else { BUTTON }, n, t)).collect();
        self.window(window, &made);
    }

    fn show(&mut self, screen: Screen) {
        (self.screen, self.line) = (screen, 0);
        self.seen.clear();
        self.all.clear();
        self.hover = None;
        match screen {
            Screen::Menu => self.buttons("mainmenu_panel_bottom", &[("single_player_button", "Single Player"),
                ("multi_player_button", "Multiplayer"), ("exit_button", "Quit")]),
            Screen::Single => self.buttons("mainmenu_single_player", &[("sp_new_button", "New Game"), ("sp_load_button", "Load Game")]),
            Screen::Scenario => {
                let button = self.control(BUTTON, "background", "");
                let date = self.control(LABEL, "date", "1 January, 1936");
                let entry = self.window("bookmark_entry", &[button, date]);
                let marks = self.window("bookmarks", &[entry]);
                let select = self.control(BUTTON, "select_button", "Select");
                self.window("gamesetup_scenario_window", &[marks, select]);
            }
            Screen::Countries => {
                let mut children = Vec::new();
                for name in ["Blueland", "Redland"] {
                    let button = self.control(BUTTON, "country", "");
                    let label = self.control(LABEL, "country_name", name);
                    children.push(self.window("country_entry", &[button, label]));
                }
                children.push(self.control(BUTTON, "select_button", "Select"));
                self.window("gamesetup_interesting_countries_window", &children);
            }
            Screen::Ready => self.buttons("frontendgamesetupview", &[("play_button", "Start"), ("back_button", "Back")]),
            Screen::Loading => {
                self.window("bg_load_screen", &[]);
            }
            Screen::Campaign => {
                self.topbar();
                if let Some(id) = self.event.clone() {
                    let title = self.control(LABEL, "Title", &format!("An event {id}"));
                    let top = self.window("top_Window", &[title]);
                    let words = self.control(LABEL, "Description", "§YSomething§! happened.");
                    let middle = self.window("midsection", &[words]);
                    let mut rows = Vec::new();
                    for name in ["Good", "Bad"] {
                        let back = self.control(BUTTON, "event_option_background", "");
                        let label = self.control(LABEL, "Name", name);
                        rows.push(self.window("event_option_entry", &[back, label]));
                    }
                    let grid = self.window("options_grid", &rows);
                    let bottom = self.window("bottom_Window", &[grid]);
                    self.window("EventWindow", &[top, middle, bottom]);
                }
            }
            Screen::Pause => {
                self.topbar();
                self.buttons("ingamemenu", &[("menu_save_button", "Save"), ("menu_load_button", "Load"),
                    ("menu_resign_button", "Resign"), ("menu_quit_button", "Quit"), ("menu_close_button", "Close")]);
            }
            Screen::Save => {
                self.topbar();
                self.buttons("ingamemenu_save", &[("game_name", ""), ("save", "Save"), ("cancel", "Cancel")]);
            }
            Screen::Load | Screen::FrontLoad => {
                let mut rows = Vec::new();
                for name in self.saves() {
                    let button = self.control(BUTTON, "background", "");
                    let label = self.control(LABEL, "name", &name);
                    rows.push(self.window("savegame_item", &[button, label]));
                }
                let games = self.window("games", &rows);
                let front = screen == Screen::FrontLoad;
                let load = self.control(BUTTON, if front { "play_button" } else { "load" }, "Load");
                self.window(if front { "gamesetup_load" } else { "ingamemenu_load" }, &[games, load]);
                if !front {
                    self.topbar();
                }
            }
            Screen::Confirm => self.buttons("default_confirmation_popup", &[("accept_button", "OK"), ("decline_button", "Cancel")]),
        }
        let all = self.all.clone();
        list(unsafe { GUI } + unsafe { LAYOUT.gui_controls }, &all);
        put(unsafe { GUI } + unsafe { LAYOUT.gui_hover }, 0usize);
    }
    fn topbar(&mut self) {
        self.buttons("topbar", &[("menu_button", ""), ("button_speedstep1", ""), ("button_speedstep2", ""),
            ("button_speedstep3", ""), ("button_speedstep4", ""), ("button_speedstep5", ""), ("politics_button", "")]);
    }

    fn saves(&self) -> Vec<String> {
        let Ok(files) = std::fs::read_dir(self.user.join("save games")) else { return Vec::new() };
        files.filter_map(|f| f.ok()?.path().file_stem().map(|s| s.to_string_lossy().into_owned())).collect()
    }
    fn date(&self) -> i32 {
        get(unsafe { STATE } + unsafe { LAYOUT.state_date })
    }
    fn save(&self, name: &str) {
        let hours = self.date() - 43_800_000;
        let (days, hour) = (hours / 24, hours % 24 + 1);
        let (year, mut day, mut month) = (days / 365, days % 365, 1);
        for length in [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31] {
            if day < length {
                break;
            }
            day -= length;
            month += 1;
        }
        let words = format!(
            "HOI4txt\nplayer=\"{}\"\nideology=democratic\ndate=\"{year}.{month}.{}.{hour}\"\ndifficulty=\"normal\"\n\
             version=\"Standin v1.0\"\nstandin={}\ncountries={{\n}}\n{}",
            self.country, day + 1, self.date(), "#".repeat(200)
        );
        std::fs::write(self.user.join("save games").join(format!("{name}.hoi4")), words).unwrap();
    }

    /// A new session after a loading screen of one second.
    fn load(&mut self, date: i32, country: &str) {
        self.until = Some((Instant::now() + Duration::from_millis(1000), date, country.into()));
        unsafe { (IDLER, STATE) = (object(5), 0) };
        self.show(Screen::Loading);
    }
    fn begin(&mut self, date: i32, country: &str) {
        let l = unsafe { LAYOUT };
        let (idler, state, app, session) = (object(4), object(6), object(7), object(8));
        put(idler + l.idler_application, app);
        put(app + l.application_session, session);
        put(session + l.session_server, object(if self.network { 10 } else { 9 }));
        put(idler + l.idler_paused, 1u8);
        put(state + l.state_date, date);
        put(state + l.state_speed, 2i32);
        put(state + l.state_player, if country == "RED" { 2i32 } else { 1 });
        self.country = country.into();
        unsafe { (IDLER, STATE) = (idler, state) };
        self.show(Screen::Campaign);
    }

    fn command(&mut self, line: &str) -> (bool, String) {
        let (word, rest) = line.split_once(' ').unwrap_or((line, ""));
        match word {
            "save" => self.save(rest),
            "event" => {
                self.event = Some(rest.into());
                put(unsafe { IDLER + LAYOUT.idler_paused }, 1u8);
                self.show(Screen::Campaign);
            }
            "nonsense" => return (false, "Unknown command".into()),
            _ => {}
        }
        (true, format!("did {line}"))
    }

    fn moved(&mut self, x: i32, y: i32) {
        self.hover = self.seen.iter().rposition(|s| {
            s.kind != WINDOW && (0..260).contains(&(x - s.place[0])) && (0..25).contains(&(y - s.place[1]))
        });
        // A label lets the pointer through to the button it belongs to, the control made just before it.
        if let Some(n) = self.hover.filter(|n| self.seen[*n].kind == LABEL) {
            self.hover = n.checked_sub(1).filter(|n| self.seen[*n].kind == BUTTON);
        }
        let at = self.hover.map_or(0, |n| self.seen[n].at);
        put(unsafe { GUI + LAYOUT.gui_hover }, at);
    }

    fn clicked(&mut self, x: i32, y: i32) {
        // A label of the game lies on the button beside it. Here the label is pressed itself.
        let label = self.seen.iter().find(|s| {
            s.kind == LABEL && (0..260).contains(&(x - s.place[0])) && (0..25).contains(&(y - s.place[1]))
        });
        if let Some(label) = label {
            let words = read_text(label.at + unsafe { LAYOUT.text_box_text });
            match label.name.as_str() {
                "country_name" => self.country = if words == "Redland" { "RED" } else { "BLU" }.into(),
                "name" => self.picked = words,
                "Name" => {
                    self.event = None;
                    self.show(Screen::Campaign);
                }
                _ => {}
            }
            return;
        }
        let Some(name) = self.hover.map(|n| self.seen[n].name.clone()) else { return };
        match (self.screen, name.as_str()) {
            (_, "single_player_button") => self.show(Screen::Single),
            (_, "sp_new_button") => self.show(Screen::Scenario),
            (_, "sp_load_button") => self.show(Screen::FrontLoad),
            (Screen::Scenario, "select_button") => self.show(Screen::Countries),
            (Screen::Countries, "select_button") => self.show(Screen::Ready),
            (Screen::Ready, "play_button") => {
                let country = self.country.clone();
                self.load(60_759_371, &country);
            }
            (Screen::Load, "load") | (Screen::FrontLoad, "play_button") => {
                let file = self.user.join("save games").join(format!("{}.hoi4", self.picked));
                let words = std::fs::read_to_string(file).unwrap_or_default();
                let value = |key: &str| words.lines().find_map(|l| l.strip_prefix(key)).unwrap_or("").trim_matches('"').to_string();
                self.load(value("standin=").parse().unwrap_or(60_759_371), &value("player="));
            }
            (_, "menu_button") => self.show(Screen::Pause),
            (_, "menu_save_button") => {
                self.typed = "a name the game offers".into();
                self.show(Screen::Save);
            }
            (_, "save") => {
                let name = self.typed.clone();
                self.save(&name);
                self.show(Screen::Pause);
            }
            (_, "menu_load_button") => self.show(Screen::Load),
            (_, "cancel") => self.show(Screen::Pause),
            (_, "menu_close_button") => self.show(Screen::Campaign),
            (_, "menu_quit_button" | "exit_button") => {
                self.ending = true;
                self.show(Screen::Confirm);
            }
            (_, "menu_resign_button") => self.show(Screen::Confirm),
            (Screen::Confirm, "accept_button") if self.ending => std::process::exit(0),
            (Screen::Confirm, "accept_button") => {
                unsafe { (IDLER, STATE) = (object(5), 0) };
                self.show(Screen::Menu);
            }
            (_, step) if step.starts_with("button_speedstep") => {
                let speed: i32 = step["button_speedstep".len()..].parse().unwrap();
                put(unsafe { STATE + LAYOUT.state_speed }, speed - 1);
            }
            _ => {}
        }
    }

    /// One round: the loading screen ends, or an hour passes.
    fn round(&mut self) {
        if let Some((when, date, country)) = self.until.clone()
            && Instant::now() > when
        {
            self.until = None;
            self.begin(date, &country);
        }
        unsafe {
            if STATE != 0 && get::<u8>(IDLER + LAYOUT.idler_paused) == 0 {
                put(STATE + LAYOUT.state_date, self.date() + 1);
            }
        }
    }
}

unsafe extern "system" fn messages(window: HWND, message: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    let world = unsafe { WORLD.as_mut() };
    let Some(world) = world else { return unsafe { DefWindowProcW(window, message, w, l) } };
    let (x, y) = ((l & 0xffff) as i32, (l >> 16 & 0xffff) as i32);
    match message {
        WM_MOUSEMOVE => world.moved(x, y),
        WM_LBUTTONUP => world.clicked(x, y),
        WM_CHAR => world.typed.extend(char::from_u32(w as u32)),
        WM_KEYDOWN if w == 8 => {
            world.typed.pop();
        }
        _ => return unsafe { DefWindowProcW(window, message, w, l) },
    }
    0
}

type Object = *mut c_void;
unsafe fn entry(object: Object, n: usize) -> usize {
    unsafe { *(*(object as *const *const usize)).add(n) }
}

fn user_folder() -> PathBuf {
    let here = std::env::current_exe().unwrap().with_file_name("launcher-settings.json");
    let words = std::fs::read_to_string(here).unwrap_or_default();
    let after = words.split("\"gameDataPath\"").nth(1).unwrap_or("");
    PathBuf::from(after.split('"').nth(1).unwrap_or("."))
}

fn main() {
    let mut l = TABLES[0].2;
    let off = |address: usize| address - base();
    unsafe {
        for (n, name) in KINDS.iter().enumerate() {
            TYPES[n][16..16 + name.len()].copy_from_slice(name);
            LOCATORS[n][3] = off(&raw const TYPES[n] as usize) as u32;
            TABLES_HERE[n][0] = &raw const LOCATORS[n] as usize;
            TABLES_HERE[n][1 + l.place_slot] = place as *const () as usize;
        }
        l.gui = off(&raw const GUI as usize);
        l.idler = off(&raw const IDLER as usize);
        l.game_state = off(&raw const STATE as usize);
        l.tag_table = off(&raw const TAGS as usize);
    }
    l.console_manager = off(manager as *const () as usize);
    l.console_split = off(split as *const () as usize);
    l.console_execute = off(execute as *const () as usize);
    l.pause_toggle = off(toggle as *const () as usize);
    let kind = |n: usize| off(table(n));
    (l.ingame_idler_type, l.menu_idler_type, l.game_state_type) = (kind(4), kind(5), kind(6));
    (l.application_type, l.session_type, l.single_server_type) = (kind(7), kind(8), kind(9));
    (l.network_server_type, l.dedicated_server_type, l.proxy_server_type) = (kind(10), kind(11), kind(12));
    unsafe { LAYOUT = l };
    READY.store(true, SeqCst);
    let arguments: Vec<String> = std::env::args().collect();
    if arguments.iter().any(|a| a == "--layout") {
        for (name, value) in l.listed() {
            println!("{name}={value:#x}");
        }
        return;
    }
    let user = user_folder();
    let _ = std::fs::create_dir_all(user.join("logs"));
    let _ = std::fs::write(user.join("logs").join("error.log"), "[standin] started\n");
    unsafe {
        GUI = room(SIZE);
        TAGS = room(64);
        let names = room(32 * 3);
        for (n, tag) in ["---", "BLU", "RED"].iter().enumerate() {
            text(names + n * l.tag_stride, tag);
        }
        put(TAGS, names);
        put(TAGS + 8, [3i32, 3]);
        IDLER = object(5);
        WORLD = Some(World {
            screen: Screen::Menu, seen: Vec::new(), all: Vec::new(), line: 0, hover: None, country: "BLU".into(),
            typed: String::new(), picked: String::new(), event: None, until: None, user,
            network: arguments.iter().any(|a| a == "-network"), ending: false,
        });
        let world = WORLD.as_mut().unwrap();
        match arguments.iter().find_map(|a| a.strip_prefix("-start_tag=")) {
            Some(tag) => world.load(60_759_371, tag),
            None => world.show(Screen::Menu),
        }
        XInputGetState(0, std::ptr::null_mut());
        run();
    }
}

unsafe fn run() {
    unsafe {
        let class: Vec<u16> = "standin\0".encode_utf16().collect();
        let mut kind: WNDCLASSW = std::mem::zeroed();
        kind.lpfnWndProc = Some(messages);
        kind.lpszClassName = class.as_ptr();
        RegisterClassW(&kind);
        let window = CreateWindowExW(
            0, class.as_ptr(), class.as_ptr(), WS_POPUP | WS_VISIBLE, 0, 0, WIDTH, HEIGHT, std::ptr::null_mut(),
            std::ptr::null_mut(), std::ptr::null_mut(), std::ptr::null(),
        );
        let mut area = RECT { left: 0, top: 0, right: 0, bottom: 0 };
        GetClientRect(window, &mut area);
        let mut at = POINT { x: 0, y: 0 };
        GetCursorPos(&mut at);
        // A swap chain with one colour: blue 64, green 128, red 192.
        let make = GetProcAddress(LoadLibraryA(c"d3d11.dll".as_ptr().cast()), c"D3D11CreateDeviceAndSwapChain".as_ptr().cast());
        let desc: [u32; 18] = [
            WIDTH as u32, HEIGHT as u32, 0, 0, 28, 0, 0, 1, 0, 0x20, 1, 0, window as usize as u32,
            (window as usize >> 32) as u32, 1, 0, 0, 0,
        ];
        type Make = unsafe extern "system" fn(
            Object, u32, Object, u32, Object, u32, u32, *const u32, *mut Object, *mut Object, *mut u32, *mut Object,
        ) -> i32;
        let make: Make = std::mem::transmute(make.unwrap());
        let none: Object = std::ptr::null_mut();
        let (mut chain, mut device, mut context, mut level) = (none, none, none, 0);
        let made = [1, 5].iter().any(|driver| {
            make(none, *driver, none, 0, none, 0, 7, desc.as_ptr(), &mut chain, &mut device, &mut level, &mut context) >= 0
        });
        assert!(made, "no Direct3D 11 device");
        const TEXTURE: [u32; 4] = [0x6f15aaf2, 0x4e89d208, 0x9548b49a, 0x9c4fd335];
        let (mut back, mut view) = (none, none);
        let buffer: unsafe extern "system" fn(Object, u32, *const u32, *mut Object) -> i32 = std::mem::transmute(entry(chain, 9));
        buffer(chain, 0, TEXTURE.as_ptr(), &mut back);
        let target: unsafe extern "system" fn(Object, Object, Object, *mut Object) -> i32 = std::mem::transmute(entry(device, 9));
        target(device, back, none, &mut view);
        let mut round = 0u32;
        loop {
            let mut message: MSG = std::mem::zeroed();
            while PeekMessageW(&mut message, std::ptr::null_mut(), 0, 0, PM_REMOVE) != 0 {
                TranslateMessage(&message);
                DispatchMessageW(&message);
            }
            WORLD.as_mut().unwrap().round();
            round += 1;
            if round.is_multiple_of(4) {
                let clear: unsafe extern "system" fn(Object, Object, *const f32) = std::mem::transmute(entry(context, 50));
                clear(context, view, [192.0 / 255.0, 128.0 / 255.0, 64.0 / 255.0, 1.0f32].as_ptr());
                let present: unsafe extern "system" fn(Object, u32, u32) -> i32 = std::mem::transmute(entry(chain, 8));
                present(chain, 0, 0);
            }
            std::thread::sleep(Duration::from_millis(2));
        }
    }
}
