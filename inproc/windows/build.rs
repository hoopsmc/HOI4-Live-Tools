//! Compiles the address tables of `hoi4_live/hidden/layouts` into the module, so that no request ever carries an
//! address. Every table must have exactly the same entries.
use std::fmt::Write;
use std::path::Path;

/// The value of each `"name": "text"` line. The tables are written one entry to a line.
fn entries(text: &str) -> Vec<(String, String)> {
    text.lines()
        .filter_map(|line| {
            let (name, value) = line.trim().trim_end_matches(',').split_once(": ")?;
            let text = |s: &str| s.strip_prefix('"')?.strip_suffix('"').map(String::from);
            Some((text(name)?, text(value)?))
        })
        .collect()
}

fn main() {
    let here = std::env::var("CARGO_MANIFEST_DIR").unwrap();
    println!("cargo:rustc-cdylib-link-arg=/DEF:{here}\\xinput.def");
    println!("cargo:rustc-link-arg-bins=/EXPORT:standin_table");
    let folder = Path::new(&here).join("../../hoi4_live/hidden/layouts");
    println!("cargo:rerun-if-changed={}", folder.display());
    println!("cargo:rerun-if-changed=xinput.def");
    let mut files: Vec<_> = std::fs::read_dir(&folder).unwrap().map(|f| f.unwrap().path()).collect();
    files.sort();
    let (mut names, mut tables) = (Vec::<String>::new(), String::new());
    for file in files.iter().filter(|f| f.extension().is_some_and(|e| e == "json")) {
        println!("cargo:rerun-if-changed={}", file.display());
        let all = entries(&std::fs::read_to_string(file).unwrap());
        let of = |name: &str| all.iter().find(|e| e.0 == name).unwrap_or_else(|| panic!("{name} missing")).1.clone();
        let numbers: Vec<_> = all.iter().filter(|e| e.1.starts_with("0x")).collect();
        let here: Vec<String> = numbers.iter().map(|e| e.0.clone()).collect();
        assert!(names.is_empty() || names == here, "{} has other entries than the first table", file.display());
        names = here;
        let (version, sum) = (of("game_version"), of("sha256"));
        assert!(sum.len() == 64, "sha256 of {}", file.display());
        write!(tables, "(\"{version}\", \"{sum}\", Layout {{ ").unwrap();
        for (name, value) in numbers {
            write!(tables, "{name}: {value}, ").unwrap();
        }
        tables += "}),\n";
    }
    let fields: String = names.iter().map(|n| format!("    pub {n}: usize,\n")).collect();
    let listed: String = names.iter().map(|n| format!("(\"{n}\", self.{n}), ")).collect();
    let code = format!(
        "#[repr(C)]\n#[derive(Clone, Copy)]\npub struct Layout {{\n{fields}}}\n\
         impl Layout {{\n    /// For the stand-in of the tests, which prints its own table.\n    #[allow(dead_code)]\n    pub fn listed(&self) -> Vec<(&'static str, usize)> {{\n        vec![{listed}]\n    }}\n}}\n\
         #[allow(dead_code)]\npub const TABLES: &[(&str, &str, Layout)] = &[\n{tables}];\n"
    );
    std::fs::write(Path::new(&std::env::var("OUT_DIR").unwrap()).join("layouts.rs"), code).unwrap();
}
