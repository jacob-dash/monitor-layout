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

/// The Video Viewer's local link (bin\video_viewer.exe), for the helpers that ask it something: the Pause
/// key and the mute button. The viewer takes a POST from an add-on origin and answers in JSON.
pub mod viewer {
    use std::io::{Read, Write};
    use std::net::{SocketAddr, TcpStream};
    use std::time::Duration;

    use serde_json::Value;

    pub const PORT: u16 = 8798; // deskkit/registry.py PORTS['video_viewer']

    /// The request the viewer's link takes: a POST from an add-on origin with an empty JSON body.
    pub fn request(path: &str) -> String {
        format!(
            "POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: moz-extension://pepsi-helper\r\n\
             Content-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}"
        )
    }

    /// The JSON body of the viewer's answer, if it answered 200.
    pub fn answer(answer: &str) -> Option<Value> {
        let (head, body) = answer.split_once("\r\n\r\n").or_else(|| answer.split_once("\n\n"))?;
        let status = head.lines().next()?;
        if status.split_whitespace().nth(1) != Some("200") {
            return None;
        }
        serde_json::from_str(body.trim()).ok()
    }

    /// Ask the viewer on the given port, waiting this long for its answer; None when it is not running.
    pub fn ask_at(port: u16, path: &str, wait: Duration) -> Option<Value> {
        let address = SocketAddr::from(([127, 0, 0, 1], port));
        let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(300)).ok()?;
        stream.set_read_timeout(Some(wait)).ok()?;
        stream.write_all(request(path).as_bytes()).ok()?;
        let mut text = String::new();
        let _ = stream.read_to_string(&mut text);
        answer(&text)
    }

    pub fn ask(path: &str, wait: Duration) -> Option<Value> {
        ask_at(PORT, path, wait)
    }

    /// Whether a /state answer says a video is up in the viewer's window: loading, playing (paused or not),
    /// or stopped on its last picture. Closed, idle and failed videos have no window.
    pub fn showing(state: &Value) -> bool {
        matches!(state.get("status").and_then(Value::as_str), Some("loading" | "playing" | "ended"))
    }

    #[cfg(test)]
    mod tests {
        use super::*;
        use serde_json::json;

        #[test]
        fn request_is_proper_http() {
            let request = request("/pause");
            let (head, body) = request.split_once("\r\n\r\n").expect("head ends with a blank CRLF line");
            assert!(head.starts_with("POST /pause HTTP/1.1\r\n"));
            assert!(!head.replace("\r\n", "").contains('\n'), "no bare line feeds");
            assert!(head.contains("\r\nOrigin: moz-extension://"));
            assert!(head.contains("\r\nContent-Length: 2"));
            assert_eq!(body, "{}");
        }

        #[test]
        fn answer_reads_the_viewers_crlf_reply() {
            // The shape the viewer's own reply() writes.
            let text = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 35\r\n\
                        Cache-Control: no-store\r\nConnection: close\r\n\r\n{\"status\":\"playing\",\"paused\":false}";
            let body = answer(text).expect("body parsed");
            assert_eq!(body["status"], "playing");
            assert_eq!(body["paused"], false);
            assert_eq!(answer("HTTP/1.1 403 Forbidden\r\n\r\n{}"), None);
            assert_eq!(answer(""), None);
        }

        #[test]
        fn a_video_on_its_last_picture_is_still_showing() {
            for status in ["loading", "playing", "ended"] {
                assert!(showing(&json!({"status": status})), "{status}");
            }
            for status in ["idle", "closed", "error"] {
                assert!(!showing(&json!({"status": status})), "{status}");
            }
            assert!(!showing(&json!({})));
        }

        #[test]
        fn nobody_listening_is_none() {
            // A port nothing listens on: bound, then let go.
            let port = std::net::TcpListener::bind(("127.0.0.1", 0)).unwrap().local_addr().unwrap().port();
            assert_eq!(ask_at(port, "/state", Duration::from_millis(200)), None);
        }
    }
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
