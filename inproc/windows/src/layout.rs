//! The address table of the running executable, chosen by the SHA-256 of its file.
include!(concat!(env!("OUT_DIR"), "/layouts.rs"));

#[cfg(not(feature = "standin"))]
pub fn of_this_program() -> Result<Layout, String> {
    let path = std::env::current_exe().map_err(|e| e.to_string())?;
    let sum = sha256(&path)?;
    TABLES.iter().find(|t| t.1 == sum).map(|t| t.2).ok_or_else(|| {
        let known: Vec<&str> = TABLES.iter().map(|t| t.0).collect();
        format!("unsupported_build this hoi4.exe has the SHA-256 {sum}, supported is {}", known.join(", "))
    })
}

/// Only in the test build: the stand-in program brings its own table.
#[cfg(feature = "standin")]
pub fn of_this_program() -> Result<Layout, String> {
    use windows_sys::Win32::System::LibraryLoader::GetProcAddress;
    let found = unsafe { GetProcAddress(crate::game::base() as _, c"standin_table".as_ptr().cast()) };
    let make: extern "C" fn() -> *const Layout =
        unsafe { std::mem::transmute(found.ok_or("unsupported_build this is not the stand-in")?) };
    Ok(unsafe { *make() })
}

#[cfg(not(feature = "standin"))]
fn sha256(path: &std::path::Path) -> Result<String, String> {
    use windows_sys::Win32::Security::Cryptography::{BCRYPT_SHA256_ALG_HANDLE, BCryptHash};
    let data = std::fs::read(path).map_err(|e| e.to_string())?;
    let mut sum = [0u8; 32];
    let state = unsafe {
        BCryptHash(BCRYPT_SHA256_ALG_HANDLE, std::ptr::null(), 0, data.as_ptr(), data.len() as u32, sum.as_mut_ptr(), 32)
    };
    if state != 0 {
        return Err(format!("no SHA-256 of this program, {state:#x}"));
    }
    Ok(sum.iter().map(|b| format!("{b:02x}")).collect())
}
