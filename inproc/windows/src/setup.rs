//! What Live Tools passes to its own hidden start. The variables are removed at once, so no child sees them.
use std::path::PathBuf;

#[cfg(not(feature = "standin"))]
const PROGRAM: &str = "hoi4.exe";
#[cfg(feature = "standin")]
const PROGRAM: &str = "hoi4-live-standin.exe";

pub struct Setup {
    pub pipe: String,
    pub token: String,
    /// The process id of the server that started this game.
    pub server: u32,
    /// Console and script are allowed for this start.
    pub test: bool,
    /// The one file a picture is written to.
    pub picture: PathBuf,
}

pub fn take() -> Option<Setup> {
    let value = |name: &str| {
        let full = format!("HOI4_LIVE_HIDDEN_{name}");
        let got = std::env::var_os(&full);
        // DllMain runs before the program has a second thread.
        unsafe { std::env::remove_var(&full) };
        got
    };
    let (pipe, token, server, test, folder) =
        (value("PIPE"), value("TOKEN"), value("SERVER"), value("TEST"), value("FOLDER"));
    let program = std::env::current_exe().ok()?;
    if !program.file_name()?.eq_ignore_ascii_case(PROGRAM) {
        return None;
    }
    let token = token?.into_string().ok().filter(|t| t.len() >= 32)?;
    Some(Setup {
        pipe: pipe?.into_string().ok()?,
        token,
        server: server?.to_str()?.parse().ok()?,
        test: test.is_some_and(|t| t == "1"),
        picture: PathBuf::from(folder?).join("picture.raw"),
    })
}
