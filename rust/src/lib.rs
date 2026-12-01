//! What every helper shares: where the folder is, one copy at a time, and a record of what went wrong.
//!
//! The names (mutexes, files, ports) are the ones in ../deskkit/registry.py, so a helper here and its
//! older Python twin shut each other out and other programs find either the same way.
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};

use windows::core::PCWSTR;
use windows::Win32::Foundation::{CloseHandle, GetLastError, ERROR_ALREADY_EXISTS, HANDLE};
use windows::Win32::System::Console::{AttachConsole, ATTACH_PARENT_PROCESS};
use windows::Win32::System::SystemInformation::GetLocalTime;
use windows::Win32::System::Threading::{CreateMutexW, GetCurrentProcess, SetProcessWorkingSetSize};

/// Mutex names: a helper holds its name while it runs (deskkit/registry.py MUTEX).
pub mod mutex {
    pub const TASKBAR_STATS: &str = r"Local\PepsiTaskbarStats";
    pub const LAYOUT_LOCK: &str = r"Local\PepsiLeftMonitorLayoutLock";
    pub const TASKBAR_BUTTONS: &str = r"Local\PepsiLeftMonitorTaskbarButtons";
    pub const PAUSE_KEY: &str = r"Local\PepsiPauseMediaKey";
    pub const NOVA_MIC_BUTTON: &str = r"Local\PepsiNovaMicButton";
    pub const LIBREWOLF_MUTE: &str = r"Local\LibreWolfMuteButton";
    pub const VIDEO_VIEWER: &str = r"Local\PepsiVideoViewer";
    pub const MARKET_WALL_SITE: &str = r"Local\PepsiWallSite"; // market_wall.py --site; only looked for here
}

/// A string as the null-terminated UTF-16 Windows wants.
pub fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain(std::iter::once(0)).collect()
}

/// The helpers' folder: PEPSI_DIR when set, else the folder the program is in, or the one above when
/// that folder is called "bin" (where build.ps1 puts the programs).
pub fn base_dir() -> PathBuf {
    if let Some(dir) = std::env::var_os("PEPSI_DIR") {
        return PathBuf::from(dir);
    }
    let exe = std::env::current_exe().unwrap_or_default();
    let dir = exe.parent().map(Path::to_path_buf).unwrap_or_default();
    match dir.file_name().and_then(|name| name.to_str()) {
        Some(name) if name.eq_ignore_ascii_case("bin") => dir.parent().map(Path::to_path_buf).unwrap_or(dir),
        _ => dir,
    }
}

/// The claimed name; the name is given back when this is dropped (or the program ends).
pub struct Instance(HANDLE);
impl Drop for Instance {
    fn drop(&mut self) {
        unsafe { let _ = CloseHandle(self.0); }
    }
}

/// Claim the name for this program, or None when another copy already has it.
pub fn single_instance(name: &str) -> Option<Instance> {
    let name = wide(name);
    unsafe {
        let handle = CreateMutexW(None, false, PCWSTR(name.as_ptr())).ok()?;
        if GetLastError() == ERROR_ALREADY_EXISTS {
            let _ = CloseHandle(handle);
            return None;
        }
        Some(Instance(handle))
    }
}

/// Local time as "2026-11-27 13:45:54".
pub fn timestamp() -> String {
    let t = unsafe { GetLocalTime() };
    format!("{:04}-{:02}-{:02} {:02}:{:02}:{:02}", t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute, t.wSecond)
}

/// Add a dated line to a helper's log. The log is emptied once it passes 200 KB.
pub fn log_line(path: &Path, text: &str) {
    if fs::metadata(path).map(|m| m.len() > 200_000).unwrap_or(false) {
        let _ = fs::write(path, "");
    }
    if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(file, "{} {}", timestamp(), text.trim_end());
    }
}

/// Write a failure to the helper's error file; the newest failure replaces the last.
pub fn record_crash(path: &Path, text: &str) {
    let _ = fs::write(path, format!("{}\n{}\n", timestamp(), text));
}

/// The helpers have no console, so a panic is written to the given file before the program ends.
pub fn log_panics(path: PathBuf, append: bool) {
    std::panic::set_hook(Box::new(move |info| {
        let text = format!("panic: {info}");
        if append { log_line(&path, &text) } else { record_crash(&path, &text) }
    }));
}

/// Let print output reach the console the program was started from (the helpers are windowless
/// programs, which get no console of their own). Does nothing when output is already redirected.
pub fn attach_parent_console() {
    unsafe { let _ = AttachConsole(ATTACH_PARENT_PROCESS); }
}

/// Hand back the memory that was only needed to start up (loading libraries, first-time set-up).
/// Windows keeps what the program goes on using; a helper that then mostly waits settles at a
/// fraction of its start-up size. Call once, when the helper has reached its steady state.
pub fn release_startup_memory() {
    unsafe { let _ = SetProcessWorkingSetSize(GetCurrentProcess(), usize::MAX, usize::MAX); }
}
