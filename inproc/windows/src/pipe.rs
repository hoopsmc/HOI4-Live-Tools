//! The private pipe of one hidden start. One line in, one line out: `<number> <command> <arguments>`, answered with
//! `<number> ok ...` or `<number> err <reason> <sentence>`.
//!
//! Only this Windows user can open the pipe, only from this computer, only from the server process that started the
//! game, and only with the random token of this start. Commands have names, their arguments are checked, and none of
//! them takes an address to call or to write. Everything that acts runs on the game's main thread, behind the check
//! that the session is single player.
use crate::game::{Game, State};
use crate::setup::Setup;
use crate::{input, layout, picture};
use std::fs::File;
use std::io::{BufRead, BufReader, Read, Write};
use std::os::windows::io::FromRawHandle;
use std::path::Path;
use std::sync::atomic::{AtomicU8, AtomicU64, Ordering::SeqCst};
use std::sync::mpsc::{Sender, channel};
use std::sync::{Arc, Condvar, Mutex, OnceLock};
use std::time::{Duration, Instant};
use windows_sys::Win32::Foundation::{HANDLE, INVALID_HANDLE_VALUE};
use windows_sys::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW,
};
use windows_sys::Win32::Security::{GetTokenInformation, SECURITY_ATTRIBUTES, TOKEN_QUERY, TOKEN_USER, TokenUser};
use windows_sys::Win32::Storage::FileSystem::{FILE_FLAG_FIRST_PIPE_INSTANCE, PIPE_ACCESS_DUPLEX};
use windows_sys::Win32::System::Pipes::{
    ConnectNamedPipe, CreateNamedPipeW, GetNamedPipeClientProcessId, PIPE_REJECT_REMOTE_CLIENTS,
};
use windows_sys::Win32::System::Threading::{
    GetCurrentProcess, OpenProcess, OpenProcessToken, PROCESS_SYNCHRONIZE, TerminateProcess, WaitForSingleObject,
};

const PROTOCOL: u32 = 1;
const LONGEST_LINE: u64 = 1 << 16;
const WAITING: u8 = 0;
const TAKEN: u8 = 1;
const GIVEN_UP: u8 = 2;

struct Job {
    line: String,
    state: Arc<AtomicU8>,
    answer: Sender<String>,
}
struct Served {
    setup: Setup,
    game: Result<Game, String>,
}

static SERVED: OnceLock<Served> = OnceLock::new();
static JOBS: Mutex<Vec<Job>> = Mutex::new(Vec::new());
static NEWS: Mutex<Vec<String>> = Mutex::new(Vec::new());
/// While held, the main thread stands still, so that reads from outside see one moment.
static HOLD: Mutex<Option<Instant>> = Mutex::new(None);
static WAKE: Condvar = Condvar::new();
static ROUNDS: AtomicU64 = AtomicU64::new(0);

/// Something the game said that nobody would see on its hidden desktop.
pub fn note(text: &str) {
    if let Ok(mut news) = NEWS.lock() {
        news.push(text.to_string());
        let extra = news.len().saturating_sub(50);
        news.drain(..extra);
    }
}

fn one_line(text: &str) -> String {
    text.replace('\\', "\\\\").replace('\n', "\\n").replace('\r', "")
}

/// Called by the game's main thread each time it looks for messages.
pub fn work() {
    ROUNDS.fetch_add(1, SeqCst);
    if let Ok(game) = game() {
        game.stop_on_time();
    }
    loop {
        let jobs = JOBS.lock().map(|mut j| std::mem::take(&mut *j)).unwrap_or_default();
        for job in jobs {
            // A client that stopped waiting must not see its command run later.
            if job.state.compare_exchange(WAITING, TAKEN, SeqCst, SeqCst).is_ok() {
                let _ = job.answer.send(say(on_main_thread(&job.line)));
            }
        }
        let Ok(mut hold) = HOLD.lock() else { return };
        let Some(until) = *hold else { return };
        let now = Instant::now();
        if now >= until {
            *hold = None;
            return;
        }
        let _ = WAKE.wait_timeout(hold, (until - now).min(Duration::from_millis(5)));
    }
}

fn say(result: Result<String, String>) -> String {
    match result {
        Ok(text) => format!("ok {}", one_line(&text)),
        Err(text) => format!("err {}", one_line(&text)),
    }
}

fn game() -> Result<&'static Game, String> {
    SERVED.get().ok_or("no_window the module is starting")?.game.as_ref().map_err(Clone::clone)
}

fn done(result: Result<(), String>) -> Result<String, String> {
    result.map(|()| String::new())
}

/// The commands that touch the game.
fn on_main_thread(line: &str) -> Result<String, String> {
    let game = game()?;
    game.may_act()?;
    let (command, rest) = line.split_once(' ').unwrap_or((line, ""));
    let words: Vec<&str> = rest.split_whitespace().collect();
    let number = |n: usize| words.get(n).and_then(|w| w.parse::<i32>().ok()).ok_or("bad_argument a number is missing");
    let switch = |n: usize, yes: &str, no: &str| match words.get(n) {
        Some(w) if *w == yes => Ok(true),
        Some(w) if *w == no => Ok(false),
        _ => Err(format!("bad_argument {yes} or {no}")),
    };
    let count = |n: usize| if words.len() == n { Ok(()) } else { Err(format!("bad_argument {command} takes {n}")) };
    match command {
        "hold" => {
            count(1)?;
            let time = number(0)?.clamp(1, 20_000) as u64;
            *HOLD.lock().map_err(|e| e.to_string())? = Some(Instant::now() + Duration::from_millis(time));
            Ok(String::new())
        }
        "place" => {
            let asked: Option<Vec<usize>> = words.iter().map(|w| usize::from_str_radix(w.strip_prefix("0x")?, 16).ok()).collect();
            let asked = asked.filter(|a| (1..=1000).contains(&a.len())).ok_or("bad_argument 1 to 1000 controls")?;
            game.place(&asked)
        }
        "point" => count(2).and_then(|()| done(input::point(number(0)?, number(1)?))),
        "button" => {
            count(2)?;
            done(game.press(words[0], switch(1, "down", "up")?))
        }
        "wheel" => count(1).and_then(|()| done(input::wheel(number(0)?))),
        "key" => {
            count(2)?;
            done(input::key(words[0], switch(1, "down", "up")?, game.test))
        }
        "type" => done(input::write(rest, game.test)),
        "pause" => {
            count(1)?;
            done(game.pause(switch(0, "on", "off")?))
        }
        "run" => {
            count(1)?;
            done(game.run(number(0)?))
        }
        "console" => game.console(rest),
        _ => Err("unknown_command this command does not exist".into()),
    }
}

fn answer(line: &str, picture: &Path) -> String {
    let (command, rest) = line.split_once(' ').unwrap_or((line, ""));
    match command {
        "info" => {
            let (w, h) = input::size();
            let state = match game().and_then(Game::state) {
                Ok(State::Starting) => "starting",
                Ok(State::Menu) => "menu",
                Ok(State::SinglePlayer) => "campaign",
                Err(_) => "refused",
            };
            format!(
                "ok state={state} window={} width={w} height={h} rounds={} frames={}",
                u8::from(input::WINDOW.load(SeqCst) != 0), ROUNDS.load(SeqCst), picture::FRAMES.load(SeqCst),
            )
        }
        "news" => say(Ok(NEWS.lock().map(|mut n| std::mem::take(&mut *n).join("\n")).unwrap_or_default())),
        "free" => {
            if let Ok(mut hold) = HOLD.lock() {
                *hold = None;
            }
            WAKE.notify_all();
            "ok".into()
        }
        "ready" => say(game().and_then(|_| unsafe { picture::attach() }).map(|()| String::new())),
        "pace" => match rest.trim().parse::<usize>() {
            Ok(time) if time <= 200 => {
                picture::PACE.store(time, SeqCst);
                "ok".into()
            }
            _ => "err bad_argument 0 to 200 milliseconds".into(),
        },
        "picture" => say(game().and_then(|_| picture::take(picture, Duration::from_secs(60)))),
        _ => {
            let (send, get) = channel();
            let state = Arc::new(AtomicU8::new(WAITING));
            let Ok(mut jobs) = JOBS.lock() else { return "err internal the list of commands is broken".into() };
            jobs.push(Job { line: line.into(), state: state.clone(), answer: send });
            drop(jobs);
            WAKE.notify_all();
            match get.recv_timeout(Duration::from_secs(60)) {
                Ok(text) => text,
                Err(_) if state.compare_exchange(WAITING, GIVEN_UP, SeqCst, SeqCst).is_ok() => {
                    "err busy the game did not come to this command in 60 seconds, nothing was done".into()
                }
                Err(_) => get.recv_timeout(Duration::from_secs(60)).unwrap_or("err busy the game still works on it".into()),
            }
        }
    }
}

fn same(a: &str, b: &str) -> bool {
    a.len() == b.len() && a.bytes().zip(b.bytes()).fold(0, |d, (x, y)| d | (x ^ y)) == 0
}

fn serve(pipe: HANDLE, served: &'static Served) {
    let file = unsafe { File::from_raw_handle(pipe) };
    let mut client = 0;
    if unsafe { GetNamedPipeClientProcessId(pipe, &mut client) } == 0 || client != served.setup.server {
        return;
    }
    let Ok(mut out) = file.try_clone() else { return };
    let mut lines = BufReader::new(file);
    let mut known = false;
    loop {
        let mut raw = Vec::new();
        match lines.by_ref().take(LONGEST_LINE).read_until(b'\n', &mut raw) {
            Ok(n) if n > 0 && raw.ends_with(b"\n") => {}
            _ => break,
        }
        let text = String::from_utf8_lossy(&raw);
        let (id, line) = text.trim_end_matches(['\n', '\r']).split_once(' ').unwrap_or(("0", ""));
        let reply = if known {
            answer(line, &served.setup.picture)
        } else if line.strip_prefix("hello ").is_some_and(|t| same(t, &served.setup.token)) {
            match &served.game {
                Ok(game) => {
                    known = true;
                    format!("ok protocol={PROTOCOL} base={:#x} test={}", game.base, u8::from(game.test))
                }
                Err(text) => format!("err {text}"),
            }
        } else {
            let _ = out.write_all(format!("{id} err wrong_token this pipe needs the token of its start\n").as_bytes());
            break;
        };
        if out.write_all(format!("{id} {reply}\n").as_bytes()).is_err() {
            break;
        }
    }
    if known {
        input::release();
    }
}

fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain([0]).collect()
}

/// The descriptor that gives the pipe to this user alone.
fn only_this_user() -> Option<SECURITY_ATTRIBUTES> {
    unsafe {
        let mut token: HANDLE = std::ptr::null_mut();
        if OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) == 0 {
            return None;
        }
        let (mut room, mut used) = ([0u64; 64], 0);
        if GetTokenInformation(token, TokenUser, room.as_mut_ptr().cast(), 512, &mut used) == 0 {
            return None;
        }
        let mut sid = std::ptr::null_mut();
        if ConvertSidToStringSidW((*room.as_ptr().cast::<TOKEN_USER>()).User.Sid, &mut sid) == 0 {
            return None;
        }
        let length = (0..200).take_while(|n| *sid.add(*n) != 0).count();
        let sid = String::from_utf16_lossy(std::slice::from_raw_parts(sid, length));
        let mut descriptor = std::ptr::null_mut();
        let rule = wide(&format!("D:P(A;;GA;;;{sid})"));
        if ConvertStringSecurityDescriptorToSecurityDescriptorW(rule.as_ptr(), 1, &mut descriptor, std::ptr::null_mut()) == 0 {
            return None;
        }
        Some(SECURITY_ATTRIBUTES {
            nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
            lpSecurityDescriptor: descriptor,
            bInheritHandle: 0,
        })
    }
}

fn listen(served: &'static Served) {
    let name = wide(&format!(r"\\.\pipe\{}", served.setup.pipe));
    let Some(access) = only_this_user() else { return };
    let mut first = FILE_FLAG_FIRST_PIPE_INSTANCE;
    loop {
        let pipe = unsafe {
            CreateNamedPipeW(name.as_ptr(), PIPE_ACCESS_DUPLEX | first, PIPE_REJECT_REMOTE_CLIENTS, 8, 1 << 16, 1 << 16, 0, &access)
        };
        if pipe == INVALID_HANDLE_VALUE {
            if first != 0 {
                return;
            }
            // Eight clients that hang. One of them ends at last.
            std::thread::sleep(Duration::from_millis(200));
            continue;
        }
        first = 0;
        unsafe { ConnectNamedPipe(pipe, std::ptr::null_mut()) };
        // A handle is a plain number here, it may go to the other thread.
        let pipe = pipe as usize;
        std::thread::spawn(move || serve(pipe as HANDLE, served));
    }
}

/// The game must never outlive the server that started it. The job object does the same from outside.
fn end_with(server: u32) {
    unsafe {
        let process = OpenProcess(PROCESS_SYNCHRONIZE, 0, server);
        if !process.is_null() {
            WaitForSingleObject(process, u32::MAX);
        }
        TerminateProcess(GetCurrentProcess(), 0);
    }
}

pub fn start(setup: Setup) {
    let server = setup.server;
    std::thread::spawn(move || end_with(server));
    std::thread::spawn(move || {
        let game = layout::of_this_program().map(|l| Game::new(l, setup.test));
        listen(SERVED.get_or_init(|| Served { setup, game }));
    });
}
