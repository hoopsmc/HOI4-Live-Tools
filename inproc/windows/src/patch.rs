//! Changes an import entry of a loaded module, or one entry of an object's function table.
use windows_sys::Win32::System::Memory::{PAGE_READWRITE, VirtualProtect};

unsafe fn at<T: Copy>(address: usize) -> T {
    unsafe { (address as *const T).read_unaligned() }
}

/// Puts `value` into the entry and gives the old one back. Zero when the page cannot be changed.
pub unsafe fn set(entry: usize, value: usize) -> usize {
    unsafe {
        let mut was = 0;
        if VirtualProtect(entry as *mut _, 8, PAGE_READWRITE, &mut was) == 0 {
            return 0;
        }
        let old = at(entry);
        (entry as *mut usize).write_volatile(value);
        VirtualProtect(entry as *mut _, 8, was, &mut was);
        old
    }
}

unsafe fn text(address: usize) -> &'static [u8] {
    unsafe { std::ffi::CStr::from_ptr(address as *const _).to_bytes() }
}

/// Puts `new` where `module` keeps its import of `function`, and gives the old target back.
pub unsafe fn import(module: usize, library: &str, function: &str, new: usize) -> Option<usize> {
    unsafe {
        let header = module + at::<u32>(module + 0x3c) as usize;
        let imports = at::<u32>(header + 24 + 112 + 8) as usize;
        if imports == 0 {
            return None;
        }
        for n in 0.. {
            let [names, _, _, name, entries] = at::<[u32; 5]>(module + imports + n * 20);
            if name == 0 {
                break;
            }
            if names == 0 || !text(module + name as usize).eq_ignore_ascii_case(library.as_bytes()) {
                continue;
            }
            for i in 0.. {
                let item: u64 = at(module + names as usize + i * 8);
                if item == 0 {
                    break;
                }
                // The highest bit marks an import by number.
                if item >> 63 == 0 && text(module + item as usize + 2) == function.as_bytes() {
                    return Some(set(module + entries as usize + i * 8, new)).filter(|old| *old != 0);
                }
            }
        }
        None
    }
}
