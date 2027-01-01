//! Mod-aware game content: with mods enabled the game reads each file from the last mod that
//! has it (mods in load order over the install), and a mod's `replace_path` hides the install's
//! (and earlier mods') files in that folder. The readers use plain paths, so the merged view is
//! materialised once as a tree of symbolic links in the temporary folder and handed out instead
//! of the install. Without enabled mods the install is used as before.
//!
//! Sources, all read-only: the user folder (`HOI4_USERDIR`, else the running game's
//! `-userdir=` argument, else the platform default; on Windows `gameDataPath` in the game's
//! `launcher-settings.json`, else Documents), its `dlc_load.json` `enabled_mods`, and
//! each mod's `.mod` descriptor (`path`, `replace_path`).
use std::{
    collections::{BTreeMap, HashMap},
    path::{Path, PathBuf},
    sync::{Mutex, OnceLock},
};

/// Folders the tools read from the game's content.
const LAYERED: [&str; 6] = [
    "map",
    "history",
    "common",
    "localisation",
    "interface",
    "events",
];

#[derive(Clone, Debug, PartialEq)]
pub(super) struct ModDescriptor {
    pub path: PathBuf,
    pub replace_paths: Vec<String>,
}

/// `path` and `replace_path` entries of a `.mod` descriptor (relative paths are taken from
/// the user folder, as the launcher writes them).
pub(super) fn parse_descriptor(text: &str, userdir: &Path) -> Option<ModDescriptor> {
    let mut path = None;
    let mut replace = Vec::new();
    for line in text.lines() {
        let line = line.split('#').next().unwrap_or("").trim();
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        let value = value.trim().trim_matches('"').to_string();
        match key.trim() {
            "path" | "archive" if !value.is_empty() => {
                let p = PathBuf::from(&value);
                path = Some(if p.is_absolute() { p } else { userdir.join(p) });
            }
            "replace_path" if !value.is_empty() => {
                replace.push(value.trim_end_matches('/').to_string())
            }
            _ => {}
        }
    }
    Some(ModDescriptor {
        path: path?,
        replace_paths: replace,
    })
}

/// `enabled_mods` of a `dlc_load.json` (descriptor paths relative to the user folder).
pub(super) fn parse_enabled_mods(json: &str) -> Vec<String> {
    serde_json::from_str::<serde_json::Value>(json)
        .ok()
        .and_then(|v| v.get("enabled_mods").cloned())
        .and_then(|v| v.as_array().cloned())
        .unwrap_or_default()
        .into_iter()
        .filter_map(|v| v.as_str().map(str::to_string))
        .collect()
}

/// `-userdir=` from a command line.
pub(super) fn userdir_argument(args: &str) -> Option<PathBuf> {
    let at = args.find("-userdir=")?;
    let rest = &args[at + "-userdir=".len()..];
    // The path may hold spaces; it ends at the next ` -` option or the end.
    let end = rest.find(" -").unwrap_or(rest.len());
    let p = rest[..end].trim().trim_matches('"');
    (!p.is_empty()).then(|| PathBuf::from(p))
}

pub(super) fn userdir(exe: &str) -> Option<PathBuf> {
    if let Some(d) = std::env::var_os("HOI4_USERDIR") {
        return Some(PathBuf::from(d));
    }
    #[cfg(windows)]
    return windows_userdir(Path::new(exe).parent()?);
    #[cfg(not(windows))]
    posix_userdir(exe)
}

/// The user folder named by `gameDataPath` in a `launcher-settings.json` text. The Windows game
/// follows this setting and ignores `-userdir=`. `documents` stands for `%USER_DOCUMENTS%`; a
/// relative path is taken from the game folder. None when the value holds another variable.
#[cfg(any(windows, test))]
pub(super) fn settings_userdir(text: &str, game: &Path, documents: &Path) -> Option<PathBuf> {
    let settings: serde_json::Value =
        serde_json::from_str(text.trim_start_matches('\u{feff}')).ok()?;
    let raw = settings["gameDataPath"].as_str()?.trim();
    let raw = raw.replace("%USER_DOCUMENTS%", &documents.to_string_lossy());
    (!raw.is_empty() && !raw.contains('%')).then(|| game.join(raw))
}

#[cfg(windows)]
fn windows_userdir(game: &Path) -> Option<PathBuf> {
    let documents = documents_folder()?;
    std::fs::read_to_string(game.join("launcher-settings.json"))
        .ok()
        .and_then(|text| settings_userdir(&text, game, &documents))
        .or_else(|| Some(documents.join("Paradox Interactive/Hearts of Iron IV")))
        .filter(|d| d.is_dir())
}

/// The Documents folder of this account, also where OneDrive or the user moved it.
#[cfg(windows)]
fn documents_folder() -> Option<PathBuf> {
    use std::os::windows::ffi::OsStringExt;
    #[repr(C)]
    struct Guid(u32, u16, u16, [u8; 8]);
    const DOCUMENTS: Guid = Guid(
        0xFDD3_9AD0,
        0x238F,
        0x46AF,
        [0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7],
    );
    #[link(name = "shell32")]
    extern "system" {
        fn SHGetKnownFolderPath(
            id: *const Guid,
            flags: u32,
            token: isize,
            out: *mut *mut u16,
        ) -> i32;
    }
    #[link(name = "ole32")]
    extern "system" {
        fn CoTaskMemFree(memory: *mut u16);
    }
    let mut out = std::ptr::null_mut();
    // SAFETY: `out` receives a zero-ended string owned by this call, freed once below.
    unsafe {
        let code = SHGetKnownFolderPath(&DOCUMENTS, 0, 0, &mut out);
        let path = (code == 0 && !out.is_null()).then(|| {
            let length = (0..).take_while(|&i| *out.add(i) != 0).count();
            PathBuf::from(std::ffi::OsString::from_wide(std::slice::from_raw_parts(
                out, length,
            )))
        });
        CoTaskMemFree(out);
        path
    }
}

#[cfg(not(windows))]
fn posix_userdir(exe: &str) -> Option<PathBuf> {
    // The running game's own argument (the process list holds every user's command lines;
    // only lines starting with this executable are looked at).
    if let Ok(out) = std::process::Command::new("ps")
        .args(["-ww", "-axo", "args="])
        .output()
    {
        let text = String::from_utf8_lossy(&out.stdout);
        for line in text.lines() {
            if line.trim_start().starts_with(exe) {
                if let Some(d) = userdir_argument(line) {
                    return Some(d);
                }
            }
        }
    }
    let home = std::env::var_os("HOME").map(PathBuf::from)?;
    let documents = home.join("Documents/Paradox Interactive/Hearts of Iron IV");
    if documents.is_dir() {
        return Some(documents);
    }
    let linux = home.join(".local/share/Paradox Interactive/Hearts of Iron IV");
    linux.is_dir().then_some(linux)
}

/// The enabled mods in load order: (descriptor `name`, folder), for hoi4_test.
pub(super) fn enabled_mods(exe: &str) -> Vec<(String, PathBuf)> {
    let Some(user) = userdir(exe) else {
        return Vec::new();
    };
    let Ok(text) = std::fs::read_to_string(user.join("dlc_load.json")) else {
        return Vec::new();
    };
    parse_enabled_mods(&text)
        .iter()
        .filter_map(|d| {
            let text = std::fs::read_to_string(user.join(d)).ok()?;
            let m = parse_descriptor(&text, &user)?;
            let name = text
                .lines()
                .filter_map(|l| l.split_once('='))
                .find(|(k, _)| k.trim() == "name")
                .map(|(_, v)| v.trim().trim_matches('"').to_string())
                .unwrap_or_default();
            m.path.is_dir().then_some((name, m.path))
        })
        .collect()
}

/// `disabled_dlcs` of a `dlc_load.json` (descriptor paths), or None when the text is not that file.
pub(super) fn parse_disabled_dlcs(json: &str) -> Option<Vec<String>> {
    let value = serde_json::from_str::<serde_json::Value>(json).ok()?;
    Some(
        value
            .get("disabled_dlcs")?
            .as_array()?
            .iter()
            .filter_map(|v| v.as_str().map(str::to_string))
            .collect(),
    )
}

/// The DLCs the running game's user folder switches off (None: no readable `dlc_load.json`).
pub(super) fn disabled_dlcs(exe: &str) -> Option<Vec<String>> {
    parse_disabled_dlcs(&std::fs::read_to_string(userdir(exe)?.join("dlc_load.json")).ok()?)
}

/// Relative file path -> source file, for the layered folders: the install, then each mod in
/// order (its replace_paths first remove what is below them).
pub(super) fn merge(install: &Path, mods: &[ModDescriptor]) -> BTreeMap<String, PathBuf> {
    merge_folders(install, mods, &LAYERED)
}
fn merge_folders(
    install: &Path,
    mods: &[ModDescriptor],
    folders: &[&str],
) -> BTreeMap<String, PathBuf> {
    let mut files: BTreeMap<String, PathBuf> = BTreeMap::new();
    let add_tree = |root: &Path, files: &mut BTreeMap<String, PathBuf>| {
        for &top in folders {
            walk(&root.join(top), top, files);
        }
    };
    add_tree(install, &mut files);
    for m in mods {
        for r in &m.replace_paths {
            let prefix = format!("{r}/");
            files.retain(|k, _| {
                // replace_path hides the files directly in that folder, not its sub-folders.
                !(k.starts_with(&prefix) && !k[prefix.len()..].contains('/'))
            });
        }
        add_tree(&m.path, &mut files);
    }
    files
}
fn walk(dir: &Path, rel: &str, out: &mut BTreeMap<String, PathBuf>) {
    let Ok(entries) = std::fs::read_dir(dir) else {
        return;
    };
    for e in entries.flatten() {
        let name = e.file_name().to_string_lossy().to_string();
        let path = e.path();
        let key = format!("{rel}/{name}");
        if path.is_dir() {
            walk(&path, &key, out);
        } else {
            out.insert(key, path);
        }
    }
}

fn materialise(files: &BTreeMap<String, PathBuf>, root: &Path) -> std::io::Result<()> {
    if root.exists() {
        std::fs::remove_dir_all(root)?;
    }
    std::fs::create_dir_all(root)?;
    for (rel, source) in files {
        let target = root.join(rel);
        if let Some(parent) = target.parent() {
            std::fs::create_dir_all(parent)?;
        }
        #[cfg(unix)]
        std::os::unix::fs::symlink(source, &target)?;
        #[cfg(not(unix))]
        std::fs::copy(source, &target).map(|_| ())?;
    }
    Ok(())
}

/// The enabled mods of a user folder whose own folder exists, in load order.
fn loaded_mods(user: &Path) -> Vec<ModDescriptor> {
    let Ok(text) = std::fs::read_to_string(user.join("dlc_load.json")) else {
        return Vec::new();
    };
    parse_enabled_mods(&text)
        .iter()
        .filter_map(|d| {
            let text = std::fs::read_to_string(user.join(d)).ok()?;
            parse_descriptor(&text, user)
        })
        .filter(|m| m.path.is_dir())
        .collect()
}

/// The calendar of the running game: its defines and bookmarks as its enabled mods leave them.
/// Reads only these files in place, so it needs no merged content folder.
pub(crate) fn calendar(exe: &str) -> Option<crate::calendar::Window> {
    let install = super::mapdata::install_dir(exe).ok()?;
    let mods = userdir(exe).map_or_else(Vec::new, |user| loaded_mods(&user));
    calendar_of(&install, &mods)
}
fn calendar_of(install: &Path, mods: &[ModDescriptor]) -> Option<crate::calendar::Window> {
    let files = merge_folders(install, mods, &["common/defines", "common/bookmarks"]);
    let read = |folder: &str, ending: &str| -> Vec<String> {
        files
            .iter()
            .filter(|(name, _)| {
                name.strip_prefix(folder)
                    .is_some_and(|rest| !rest.contains('/') && rest.ends_with(ending))
            })
            .filter_map(|(_, path)| std::fs::read(path).ok())
            .map(|bytes| String::from_utf8_lossy(&bytes).into_owned())
            .collect()
    };
    crate::calendar::content_window_of(
        &read("common/defines/", ".lua"),
        &read("common/bookmarks/", ".txt"),
    )
}

/// The merged content folder for the running game's enabled mods, or None without mods (the
/// install is used) or when the mods cannot be read. Windows has no links without extra rights,
/// and a copy of the whole content is too large, so the install is used there.
pub(super) fn content_dir(install: &Path, exe: &str) -> Option<PathBuf> {
    if cfg!(windows) {
        return None;
    }
    static CACHE: OnceLock<Mutex<HashMap<PathBuf, Option<PathBuf>>>> = OnceLock::new();
    let cache = CACHE.get_or_init(|| Mutex::new(HashMap::new()));
    if let Some(found) = cache.lock().ok()?.get(install) {
        return found.clone();
    }
    let built = (|| {
        let mods = loaded_mods(&userdir(exe)?);
        if mods.is_empty() {
            return None;
        }
        let files = merge(install, &mods);
        // One folder per mod set: the hash of the descriptor paths names it.
        use std::hash::{Hash, Hasher};
        let mut h = std::collections::hash_map::DefaultHasher::new();
        for m in &mods {
            m.path.hash(&mut h);
            m.replace_paths.hash(&mut h);
        }
        let root = std::env::temp_dir().join(format!("hoi4-live-content-{:016x}", h.finish()));
        materialise(&files, &root).ok()?;
        // Readers check these two folders to recognise game content.
        (root.join("map").is_dir() && root.join("history").is_dir()).then_some(root)
    })();
    if let Ok(mut c) = cache.lock() {
        c.insert(install.to_path_buf(), built.clone());
    }
    built
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn descriptor_path_and_replace_paths_are_read() {
        let text = "version=\"1.0\"\nname=\"Big Map\"\nreplace_path=\"history/states\"\nreplace_path=\"map/strategicregions/\"\npath=\"/mods/bigmap\" # comment\n";
        let d = parse_descriptor(text, Path::new("/user")).unwrap();
        assert_eq!(d.path, PathBuf::from("/mods/bigmap"));
        assert_eq!(
            d.replace_paths,
            vec!["history/states", "map/strategicregions"]
        );
        let rel = parse_descriptor("path=\"mod/x\"", Path::new("/user")).unwrap();
        assert_eq!(rel.path, PathBuf::from("/user/mod/x"));
    }
    #[test]
    fn enabled_mods_come_from_dlc_load() {
        assert_eq!(
            parse_enabled_mods(
                "{\"enabled_mods\":[\"mod/ugc_1.mod\",\"mod/b.mod\"],\"disabled_dlcs\":[]}"
            ),
            vec!["mod/ugc_1.mod", "mod/b.mod"]
        );
        assert!(parse_enabled_mods("{\"enabled_mods\":[],\"disabled_dlcs\":[]}").is_empty());
    }
    #[test]
    fn disabled_dlcs_come_from_dlc_load() {
        assert_eq!(
            parse_disabled_dlcs(
                "{\"enabled_mods\":[],\"disabled_dlcs\":[\"dlc/dlc028_la_resistance.dlc\"]}"
            ),
            Some(vec!["dlc/dlc028_la_resistance.dlc".to_string()])
        );
        assert_eq!(
            parse_disabled_dlcs("{\"enabled_mods\":[],\"disabled_dlcs\":[]}"),
            Some(vec![])
        );
        assert_eq!(parse_disabled_dlcs("{\"enabled_mods\":[]}"), None);
        assert_eq!(parse_disabled_dlcs("not json"), None);
    }
    #[test]
    fn userdir_argument_keeps_spaces_in_the_path() {
        assert_eq!(
            userdir_argument("/x/hoi4 -userdir=/Users/a/My Runs/w12/userdata -debug"),
            Some(PathBuf::from("/Users/a/My Runs/w12/userdata"))
        );
        assert_eq!(userdir_argument("/x/hoi4"), None);
    }
    #[test]
    fn the_windows_user_folder_comes_from_the_launcher_settings() {
        let (game, documents) = (Path::new("/game"), Path::new("/me/Documents"));
        let read = |value: &str| {
            let text = format!("\u{feff}{{\"gameDataPath\": \"{value}\"}}");
            settings_userdir(&text, game, documents)
        };
        assert_eq!(
            read("%USER_DOCUMENTS%/Paradox Interactive/Hearts of Iron IV"),
            Some(documents.join("Paradox Interactive/Hearts of Iron IV"))
        );
        assert_eq!(read("profile"), Some(game.join("profile")));
        assert_eq!(read("%OTHER%/x"), None);
        assert_eq!(read(""), None);
        assert_eq!(settings_userdir("{}", game, documents), None);
    }
    #[test]
    fn the_calendar_follows_the_defines_and_bookmarks_of_the_loaded_mods() {
        let base = std::env::temp_dir().join(format!("modlayer-calendar-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        for (p, t) in [
            (
                "install/common/defines/00_defines.lua",
                "NGame = { START_DATE = \"1936.1.1.12\", END_DATE = \"1949.1.1.1\" }",
            ),
            (
                "install/common/bookmarks/a.txt",
                "bookmarks = { bookmark = { date = 1936.1.1.12 } }",
            ),
            (
                "mod/common/defines/zz_mod.lua",
                "NDefines.NGame.START_DATE = \"1748.1.1.12\"\nNDefines.NGame.END_DATE = \"1800.1.1.1\"",
            ),
            (
                "mod/common/bookmarks/b.txt",
                "bookmarks = { bookmark = { date = 1748.1.1.12 } }",
            ),
            ("user/mod/test.mod", "path = \"../mod\"\nreplace_path = \"common/bookmarks\""),
            ("user/dlc_load.json", "{\"enabled_mods\": [\"mod/test.mod\"]}"),
        ] {
            let f = base.join(p);
            std::fs::create_dir_all(f.parent().unwrap()).unwrap();
            std::fs::write(f, t).unwrap();
        }
        let years = |mods: &[ModDescriptor]| {
            let w = calendar_of(&base.join("install"), mods).unwrap();
            (w.first_year, w.last_year)
        };
        assert_eq!(years(&[]), (1936, 2000));
        let mods = loaded_mods(&base.join("user"));
        assert_eq!(mods.len(), 1);
        assert_eq!(years(&mods), (1748, 1851));
        let _ = std::fs::remove_dir_all(&base);
    }
    #[test]
    fn mods_override_files_and_replace_path_hides_a_folder() {
        let base = std::env::temp_dir().join(format!("modlayer-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        let install = base.join("install");
        let m = base.join("mod");
        for (p, t) in [
            ("install/history/states/1-A.txt", "a"),
            ("install/history/states/2-B.txt", "b"),
            ("install/map/buildings.txt", "vanilla"),
            ("install/common/resources/00_resources.txt", "r"),
            ("mod/history/states/9-Z.txt", "z"),
            ("mod/map/buildings.txt", "modded"),
        ] {
            let f = base.join(p);
            std::fs::create_dir_all(f.parent().unwrap()).unwrap();
            std::fs::write(f, t).unwrap();
        }
        let files = merge(
            &install,
            &[ModDescriptor {
                path: m.clone(),
                replace_paths: vec!["history/states".into()],
            }],
        );
        assert!(!files.contains_key("history/states/1-A.txt"));
        assert_eq!(
            files["history/states/9-Z.txt"],
            m.join("history/states/9-Z.txt")
        );
        assert_eq!(files["map/buildings.txt"], m.join("map/buildings.txt"));
        assert_eq!(
            files["common/resources/00_resources.txt"],
            install.join("common/resources/00_resources.txt")
        );
        let root = base.join("merged");
        materialise(&files, &root).unwrap();
        assert_eq!(
            std::fs::read_to_string(root.join("map/buildings.txt")).unwrap(),
            "modded"
        );
        let _ = std::fs::remove_dir_all(&base);
    }
    #[test]
    fn the_focus_rules_follow_the_mod_that_replaces_the_install_tree() {
        use crate::focus_rules::{Catalog, Snapshot, State};
        // The install's tree has no war condition on this focus; the mod's file of the same
        // name adds one, and drops a focus only the install had.
        const INSTALL: &str = include_str!(
            "../../../../tests/fixtures/focus_mod/game/common/national_focus/zeta.txt"
        );
        const MOD: &str = include_str!(
            "../../../../tests/fixtures/focus_mod/user/mod/zeta_overhaul/common/national_focus/zeta.txt"
        );
        let base = std::env::temp_dir().join(format!("modlayer-focus-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        for (path, text) in [
            ("install/common/national_focus/zeta.txt", INSTALL),
            ("mod/common/national_focus/zeta.txt", MOD),
        ] {
            let file = base.join(path);
            std::fs::create_dir_all(file.parent().unwrap()).unwrap();
            std::fs::write(file, text).unwrap();
        }
        let at_war = || {
            Snapshot(serde_json::json!({"tag": "ZZA", "completed": ["ZZA_root"], "wars": ["QQB"]}))
        };
        let install = Catalog::load(&base.join("install"));
        assert!(install.focus("ZZA_base_only").is_some());
        assert_eq!(
            install.verdict("ZZA_peace_works", &at_war()).state,
            State::Available
        );
        let files = merge(
            &base.join("install"),
            &[ModDescriptor {
                path: base.join("mod"),
                replace_paths: Vec::new(),
            }],
        );
        let merged = base.join("merged");
        materialise(&files, &merged).unwrap();
        let layered = Catalog::load(&merged);
        assert!(layered.focus("ZZA_base_only").is_none());
        let verdict = layered.verdict("ZZA_peace_works", &at_war());
        assert_eq!(verdict.state, State::Unavailable);
        assert_eq!(verdict.why, ["needs has_war = no"]);
        let _ = std::fs::remove_dir_all(&base);
    }
}
