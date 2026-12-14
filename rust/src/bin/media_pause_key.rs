//! Map the physical Pause key to play/pause of the video being watched, without changing focus.
//!
//! A video showing in the Video Viewer (bin\video_viewer.exe) comes first and is asked directly.
//!
//! The key is taken system-wide, so no other window ever sees it. A video open in LibreWolf is toggled
//! through the Fill Browser Video add-on, which asks this helper for key presses over a local connection
//! and acts on the video element itself. Otherwise LibreWolf's own Windows media session is told to pause
//! (if it is playing) or play. No media key is sent: Windows would hand that to whichever app it considers
//! current (the Stream Wall, Discord, Spotify...), and when LibreWolf has nothing to play, nothing else is
//! touched.
//!
//! --probe  prints LibreWolf's media id and its media sessions, and changes nothing.
#![windows_subsystem = "windows"]

use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::sync::mpsc::{self, Sender};
use std::sync::{Arc, Condvar, Mutex, OnceLock};
use std::thread;
use std::time::{Duration, Instant};

use pepsi::{attach_parent_console, base_dir, log_line, mutex, single_instance, wide};
use serde_json::{json, Value};
use windows::core::{PCWSTR, PWSTR};
use windows::Media::Control::{
    GlobalSystemMediaTransportControlsSession as Session, GlobalSystemMediaTransportControlsSessionManager as Manager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
};
use windows::Win32::Foundation::{CloseHandle, ERROR_SUCCESS};
use windows::Win32::System::Com::{CoInitializeEx, COINIT_MULTITHREADED};
use windows::Win32::System::ProcessStatus::EnumProcesses;
use windows::Win32::System::Registry::{RegGetValueW, HKEY, HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, RRF_RT_REG_SZ};
use windows::Win32::System::Threading::{
    OpenProcess, QueryFullProcessImageNameW, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{RegisterHotKey, UnregisterHotKey, MOD_NOREPEAT};
use windows::Win32::UI::WindowsAndMessaging::{GetMessageW, MSG, WM_HOTKEY};

const PORT: u16 = 8797; // deskkit/registry.py PORTS['pause_key']
const POLL: Duration = Duration::from_secs(25);
const VK_PAUSE: u32 = 0x13;
const VIEWER_PORT: u16 = 8798; // deskkit/registry.py PORTS['video_viewer']

/// Where log lines go: the helper's log, or the console in the test and probe modes.
static LOG: OnceLock<Option<PathBuf>> = OnceLock::new();

fn log(text: &str) {
    match LOG.get().and_then(|path| path.as_ref()) {
        Some(path) => log_line(path, text),
        None => println!("{}", text.trim_end()),
    }
}

// ---- the add-on's link ----

#[derive(Default)]
struct BridgeState {
    waiting: u32,
    last_poll: Option<Instant>,
    seq: u64,
    command: Option<u64>,
    taken: bool,
    result: Option<bool>,
}

/// Hands key presses to the add-on's waiting request and collects its answer.
#[derive(Default)]
struct Bridge {
    state: Mutex<BridgeState>,
    changed: Condvar,
}

impl Bridge {
    /// Called for the add-on: block until a key press and return its number, or None at timeout.
    fn next(&self, timeout: Duration) -> Option<u64> {
        let end = Instant::now() + timeout;
        let mut state = self.state.lock().unwrap();
        state.waiting += 1;
        let mut answer = None;
        loop {
            if let (Some(command), false) = (state.command, state.taken) {
                state.taken = true;
                self.changed.notify_all();
                answer = Some(command);
                break;
            }
            let left = end.saturating_duration_since(Instant::now());
            if left.is_zero() {
                break;
            }
            state = self.changed.wait_timeout(state, left).unwrap().0;
        }
        state.waiting -= 1;
        state.last_poll = Some(Instant::now());
        answer
    }

    fn done(&self, command: Option<u64>, handled: bool) {
        let mut state = self.state.lock().unwrap();
        if command.is_some() && command == state.command {
            state.result = Some(handled);
            self.changed.notify_all();
        }
    }

    /// Some(true) if the add-on toggled a video; Some(false) if it had none; None if it is not connected.
    fn toggle(&self) -> Option<bool> {
        let mut state = self.state.lock().unwrap();
        // The add-on asks again right after each answer; allow for that gap.
        let recent = state.last_poll.is_some_and(|at| at.elapsed() <= Duration::from_secs(2));
        if state.waiting == 0 && !recent {
            return None;
        }
        state.seq += 1;
        state.command = Some(state.seq);
        state.taken = false;
        state.result = None;
        self.changed.notify_all();
        let (mut state, _) = self.changed.wait_timeout_while(state, Duration::from_millis(1000), |s| !s.taken).unwrap();
        if !state.taken {
            state.command = None;
            return None;
        }
        // Once the add-on has the press, never also use the media session on a slow answer: the two
        // together would toggle twice.
        let (mut state, _) =
            self.changed.wait_timeout_while(state, Duration::from_millis(1500), |s| s.result.is_none()).unwrap();
        state.command = None;
        Some(state.result.unwrap_or(true))
    }
}

fn reply(stream: &mut TcpStream, status: &str, body: &Value, origin: Option<&str>, close: bool) -> std::io::Result<()> {
    let data = body.to_string();
    let mut head = format!(
        "HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nCache-Control: no-store\r\n",
        data.len()
    );
    if let Some(origin) = origin {
        head += &format!("Access-Control-Allow-Origin: {origin}\r\n");
    }
    if close {
        head += "Connection: close\r\n";
    }
    stream.write_all(format!("{head}\r\n{data}").as_bytes())?;
    stream.flush()
}

/// One connection from the add-on; it may carry several requests, one after the other.
fn connection(stream: TcpStream, bridge: &Bridge) -> std::io::Result<()> {
    stream.set_read_timeout(Some(Duration::from_secs(120)))?; // an idle connection is let go
    let mut out = stream.try_clone()?;
    let mut input = BufReader::new(stream);
    loop {
        let mut line = String::new();
        if input.by_ref().take(8192).read_line(&mut line)? == 0 {
            return Ok(()); // closed by the other side
        }
        let mut parts = line.split_whitespace();
        let (method, path) = (parts.next().unwrap_or("").to_string(), parts.next().unwrap_or("").to_string());
        let (mut origin, mut length, mut close) = (String::new(), 0usize, false);
        let mut head = 0;
        loop {
            let mut header = String::new();
            let read = input.by_ref().take(8192).read_line(&mut header)?;
            head += read;
            if read == 0 || head > 65536 {
                return Ok(());
            }
            let header = header.trim_end();
            if header.is_empty() {
                break;
            }
            if let Some((name, value)) = header.split_once(':') {
                let value = value.trim();
                match name.trim().to_ascii_lowercase().as_str() {
                    "origin" => origin = value.to_string(),
                    "content-length" => length = value.parse().unwrap_or(0),
                    "connection" => close = value.eq_ignore_ascii_case("close"),
                    _ => {}
                }
            }
        }
        if method != "POST" {
            return reply(&mut out, "501 Not Implemented", &json!({}), None, true);
        }
        // Only a browser extension may listen for key presses, not web pages.
        if !origin.starts_with("moz-extension://") {
            return reply(&mut out, "403 Forbidden", &json!({}), None, true);
        }
        let origin = Some(origin.as_str());
        if length > 65536 {
            return reply(&mut out, "400 Bad Request", &json!({}), origin, true);
        }
        let mut raw = vec![0u8; length];
        input.read_exact(&mut raw)?;
        let body: Value = if raw.is_empty() {
            json!({})
        } else {
            match serde_json::from_slice(&raw) {
                Ok(body) => body,
                Err(_) => return reply(&mut out, "400 Bad Request", &json!({}), origin, true),
            }
        };
        match path.as_str() {
            "/next" => {
                let answer = match bridge.next(POLL) {
                    Some(id) => json!({"id": id, "command": "toggle"}),
                    None => json!({}),
                };
                reply(&mut out, "200 OK", &answer, origin, close)?;
            }
            "/result" => {
                let handled = match body.get("handled") {
                    Some(Value::Bool(value)) => *value,
                    Some(Value::Null) | None => false,
                    Some(Value::Number(number)) => number.as_f64() != Some(0.0),
                    Some(Value::String(text)) => !text.is_empty(),
                    Some(_) => true,
                };
                bridge.done(body.get("id").and_then(Value::as_u64), handled);
                reply(&mut out, "200 OK", &json!({}), origin, close)?;
            }
            "/log" => {
                let text = match body.get("text") {
                    Some(Value::String(text)) => text.clone(),
                    Some(other) => other.to_string(),
                    None => String::new(),
                };
                log(&format!("add-on: {}", text.chars().take(2000).collect::<String>()));
                reply(&mut out, "200 OK", &json!({}), origin, close)?;
            }
            _ => reply(&mut out, "404 Not Found", &json!({}), origin, close)?,
        }
        if close {
            return Ok(());
        }
    }
}

fn serve(bridge: Arc<Bridge>, port: u16) -> std::io::Result<()> {
    let listener = TcpListener::bind(("127.0.0.1", port))?;
    thread::spawn(move || {
        for stream in listener.incoming().flatten() {
            let bridge = bridge.clone();
            thread::spawn(move || {
                let _ = connection(stream, &bridge);
            });
        }
    });
    Ok(())
}

// ---- the Video Viewer ----

/// Ask the Video Viewer (bin\video_viewer.exe) something over its local link; None when it is not running.
fn viewer(path: &str) -> Option<Value> {
    let address = std::net::SocketAddr::from(([127, 0, 0, 1], VIEWER_PORT));
    let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(300)).ok()?;
    stream.set_read_timeout(Some(Duration::from_secs(2))).ok()?;
    stream.write_all(viewer_request(path).as_bytes()).ok()?;
    let mut answer = String::new();
    let _ = stream.read_to_string(&mut answer);
    viewer_answer(&answer)
}

/// The request the viewer's link takes: a POST from an add-on origin with an empty JSON body.
fn viewer_request(path: &str) -> String {
    format!(
        "POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: moz-extension://pause-key\r\n\
         Content-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}"
    )
}

/// The JSON body of the viewer's answer, if it answered 200.
fn viewer_answer(answer: &str) -> Option<Value> {
    let (head, body) = answer.split_once("\r\n\r\n").or_else(|| answer.split_once("\n\n"))?;
    let status = head.lines().next()?;
    if status.split_whitespace().nth(1) != Some("200") {
        return None;
    }
    serde_json::from_str(body.trim()).ok()
}

/// A video showing in the viewer is the one the key is for, whichever window has the keyboard and
/// whether or not a browser is there to pass the press on. Some(now paused) if it took the press.
fn viewer_toggle() -> Option<bool> {
    let showing = |state: &Value| matches!(state.get("status").and_then(Value::as_str), Some("loading" | "playing"));
    if !showing(&viewer("/state")?) {
        return None;
    }
    viewer("/pause")?.get("paused").and_then(Value::as_bool).map(|before| !before)
}

// ---- LibreWolf's Windows media session ----

const K0: u64 = 0xc3a5c85c97cb3127;
const K1: u64 = 0xb492b66fbe98f273;
const K2: u64 = 0x9ae16a3b2f90404f;
const K3: u64 = 0xc949d7c7509e6557;

fn fetch64(s: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(s[at..at + 8].try_into().unwrap())
}
fn fetch32(s: &[u8], at: usize) -> u64 {
    u32::from_le_bytes(s[at..at + 4].try_into().unwrap()) as u64
}
fn shift_mix(value: u64) -> u64 {
    value ^ (value >> 47)
}
fn hash16(u: u64, v: u64) -> u64 {
    const MUL: u64 = 0x9ddfea08eb382d69;
    let mut a = (u ^ v).wrapping_mul(MUL);
    a ^= a >> 47;
    let mut b = (v ^ a).wrapping_mul(MUL);
    b ^= b >> 47;
    b.wrapping_mul(MUL)
}
fn weak32(w: u64, x: u64, y: u64, z: u64, a: u64, b: u64) -> (u64, u64) {
    let a = a.wrapping_add(w);
    let b = b.wrapping_add(a).wrapping_add(z).rotate_right(21);
    let c = a;
    let a = a.wrapping_add(x).wrapping_add(y);
    let b = b.wrapping_add(a.rotate_right(44));
    (a.wrapping_add(z), b.wrapping_add(c))
}
fn weak32_at(s: &[u8], at: usize, a: u64, b: u64) -> (u64, u64) {
    weak32(fetch64(s, at), fetch64(s, at + 8), fetch64(s, at + 16), fetch64(s, at + 24), a, b)
}

/// CityHash64 (version 1.0), the hash Firefox and its relatives make their install id with.
fn city_hash64(s: &[u8]) -> u64 {
    let len = s.len();
    let n = len as u64;
    if len <= 16 {
        if len > 8 {
            let (a, b) = (fetch64(s, 0), fetch64(s, len - 8));
            return hash16(a, b.wrapping_add(n).rotate_right(len as u32)) ^ b;
        }
        if len >= 4 {
            return hash16(n.wrapping_add(fetch32(s, 0) << 3), fetch32(s, len - 4));
        }
        if len > 0 {
            let y = (s[0] as u32).wrapping_add((s[len >> 1] as u32) << 8) as u64;
            let z = (len as u32).wrapping_add((s[len - 1] as u32) << 2) as u64;
            return shift_mix(y.wrapping_mul(K2) ^ z.wrapping_mul(K3)).wrapping_mul(K2);
        }
        return K2;
    }
    if len <= 32 {
        let a = fetch64(s, 0).wrapping_mul(K1);
        let b = fetch64(s, 8);
        let c = fetch64(s, len - 8).wrapping_mul(K2);
        let d = fetch64(s, len - 16).wrapping_mul(K0);
        return hash16(
            a.wrapping_sub(b).rotate_right(43).wrapping_add(c.rotate_right(30)).wrapping_add(d),
            a.wrapping_add((b ^ K3).rotate_right(20)).wrapping_sub(c).wrapping_add(n),
        );
    }
    if len <= 64 {
        let mut z = fetch64(s, 24);
        let mut a = fetch64(s, 0).wrapping_add(n.wrapping_add(fetch64(s, len - 16)).wrapping_mul(K0));
        let mut b = a.wrapping_add(z).rotate_right(52);
        let mut c = a.rotate_right(37);
        a = a.wrapping_add(fetch64(s, 8));
        c = c.wrapping_add(a.rotate_right(7));
        a = a.wrapping_add(fetch64(s, 16));
        let vf = a.wrapping_add(z);
        let vs = b.wrapping_add(a.rotate_right(31)).wrapping_add(c);
        a = fetch64(s, 16).wrapping_add(fetch64(s, len - 32));
        z = fetch64(s, len - 8);
        b = a.wrapping_add(z).rotate_right(52);
        c = a.rotate_right(37);
        a = a.wrapping_add(fetch64(s, len - 24));
        c = c.wrapping_add(a.rotate_right(7));
        a = a.wrapping_add(fetch64(s, len - 16));
        let wf = a.wrapping_add(z);
        let ws = b.wrapping_add(a.rotate_right(31)).wrapping_add(c);
        let r = shift_mix(vf.wrapping_add(ws).wrapping_mul(K2).wrapping_add(wf.wrapping_add(vs).wrapping_mul(K0)));
        return shift_mix(r.wrapping_mul(K0).wrapping_add(vs)).wrapping_mul(K2);
    }
    let mut x = fetch64(s, 0);
    let mut y = fetch64(s, len - 16) ^ K1;
    let mut z = fetch64(s, len - 56) ^ K0;
    let mut v = weak32_at(s, len - 64, n, y);
    let mut w = weak32_at(s, len - 32, n.wrapping_mul(K1), K0);
    z = z.wrapping_add(shift_mix(v.1).wrapping_mul(K1));
    x = z.wrapping_add(x).rotate_right(39).wrapping_mul(K1);
    y = y.rotate_right(33).wrapping_mul(K1);
    let mut at = 0;
    let mut left = (len - 1) & !63;
    while left != 0 {
        x = x.wrapping_add(y).wrapping_add(v.0).wrapping_add(fetch64(s, at + 16)).rotate_right(37).wrapping_mul(K1);
        y = y.wrapping_add(v.1).wrapping_add(fetch64(s, at + 48)).rotate_right(42).wrapping_mul(K1);
        x ^= w.1;
        y ^= v.0;
        z = (z ^ w.0).rotate_right(33);
        v = weak32_at(s, at, v.1.wrapping_mul(K1), x.wrapping_add(w.0));
        w = weak32_at(s, at + 32, z.wrapping_add(w.1), y);
        std::mem::swap(&mut z, &mut x);
        at += 64;
        left -= 64;
    }
    hash16(
        hash16(v.0, w.0).wrapping_add(shift_mix(y).wrapping_mul(K1)).wrapping_add(z),
        hash16(v.1, w.1).wrapping_add(x),
    )
}

/// The install id of the browser in this folder: the hash of the folder's path as UTF-16. Windows
/// knows the browser's media sessions (and taskbar buttons) by this id.
fn install_hash(folder: &str) -> u64 {
    let bytes: Vec<u8> = folder.encode_utf16().flat_map(u16::to_le_bytes).collect();
    city_hash64(&bytes)
}

fn registry_text(root: HKEY, key: &str, value: &str) -> Option<String> {
    let (key, value) = (wide(key), wide(value));
    let mut buffer = [0u16; 1024];
    let mut size = (buffer.len() * 2) as u32;
    let result = unsafe {
        RegGetValueW(
            root,
            PCWSTR(key.as_ptr()),
            PCWSTR(value.as_ptr()),
            RRF_RT_REG_SZ,
            None,
            Some(buffer.as_mut_ptr().cast()),
            Some(&mut size),
        )
    };
    if result != ERROR_SUCCESS {
        return None;
    }
    let text = String::from_utf16_lossy(&buffer[..(size as usize / 2).min(buffer.len())]);
    Some(text.trim_end_matches('\0').to_string())
}

/// Full paths of every running program that may be asked for its path.
fn running_programs() -> Vec<String> {
    let mut pids = vec![0u32; 8192];
    let mut bytes = 0u32;
    if unsafe { EnumProcesses(pids.as_mut_ptr(), (pids.len() * 4) as u32, &mut bytes) }.is_err() {
        return Vec::new();
    }
    let mut paths = Vec::new();
    for &pid in &pids[..bytes as usize / 4] {
        unsafe {
            let Ok(handle) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) else { continue };
            let mut buffer = [0u16; 1024];
            let mut size = buffer.len() as u32;
            if QueryFullProcessImageNameW(handle, PROCESS_NAME_WIN32, PWSTR(buffer.as_mut_ptr()), &mut size).is_ok() {
                paths.push(String::from_utf16_lossy(&buffer[..size as usize]));
            }
            let _ = CloseHandle(handle);
        }
    }
    paths
}

fn folder_of(program: &str) -> Option<String> {
    let program = program.trim().trim_matches('"');
    let (folder, name) = program.rsplit_once('\\')?;
    name.eq_ignore_ascii_case("librewolf.exe").then(|| folder.to_string())
}

/// The folders LibreWolf is installed in: where a running copy is, what Windows has on record, and
/// the usual place.
fn librewolf_folders() -> Vec<String> {
    let mut folders: Vec<String> = running_programs().iter().filter_map(|path| folder_of(path)).collect();
    for root in [HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE] {
        let key = r"Software\Microsoft\Windows\CurrentVersion\App Paths\librewolf.exe";
        folders.extend(registry_text(root, key, "").and_then(|path| folder_of(&path)));
    }
    for variable in ["ProgramFiles", "ProgramW6432", "LOCALAPPDATA"] {
        if let Ok(root) = std::env::var(variable) {
            let folder = format!(r"{root}\LibreWolf");
            if std::path::Path::new(&folder).join("librewolf.exe").is_file() {
                folders.push(folder);
            }
        }
    }
    let mut unique: Vec<String> = Vec::new();
    for folder in folders {
        if !unique.iter().any(|known| known.eq_ignore_ascii_case(&folder)) {
            unique.push(folder);
        }
    }
    unique
}

/// LibreWolf's media ids, one per install found. The browser writes its id under a TaskBarIDs key when
/// it has one there; otherwise it is worked out the way the browser does it.
fn librewolf_ids() -> Vec<String> {
    let mut ids = Vec::new();
    for folder in librewolf_folders() {
        let recorded = [HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE].into_iter().find_map(|root| {
            [r"Software\LibreWolf\TaskBarIDs", r"Software\LibreWolf\LibreWolf\TaskBarIDs"]
                .into_iter()
                .find_map(|key| registry_text(root, key, &folder))
        });
        let id = recorded.unwrap_or_else(|| format!("{:X}", install_hash(&folder)));
        if !id.is_empty() && !ids.contains(&id) {
            ids.push(id);
        }
    }
    ids
}

/// Wait for a Windows async operation, three seconds at most.
macro_rules! finish {
    ($operation:expr) => {{
        let (done, result) = mpsc::channel();
        match $operation.map_err(|error| error.to_string()) {
            Err(error) => Err(error),
            Ok(operation) => match operation.when(move |value| {
                let _ = done.send(value);
            }) {
                Err(error) => Err(error.to_string()),
                Ok(()) => match result.recv_timeout(Duration::from_secs(3)) {
                    Ok(value) => value.map_err(|error| error.to_string()),
                    Err(_) => Err("timeout".to_string()),
                },
            },
        }
    }};
}

struct Answer {
    action: &'static str,
    did: bool,
    sessions: Vec<(String, bool)>, // LibreWolf's sessions: (id Windows knows it by, playing)
}

/// Plays or pauses LibreWolf's Windows media session and nothing else. Lives on its own thread.
#[derive(Default)]
struct Sessions {
    manager: Option<Manager>,
    ids: Vec<String>,
}

impl Sessions {
    fn mine(&mut self) -> Result<Vec<(Session, String, bool)>, String> {
        if self.ids.is_empty() {
            self.ids = librewolf_ids();
            if self.ids.is_empty() {
                return Err("LibreWolf media id not found".into());
            }
        }
        if self.manager.is_none() {
            self.manager = Some(finish!(Manager::RequestAsync())?);
        }
        let manager = self.manager.as_ref().unwrap();
        let mut mine = Vec::new();
        for session in manager.GetSessions().map_err(|error| error.to_string())? {
            let source = session.SourceAppUserModelId().map(|id| id.to_string()).unwrap_or_default();
            let lower = source.to_lowercase();
            let ours = self.ids.iter().any(|id| {
                let id = id.to_lowercase();
                lower == id || lower.starts_with(&(id + ";"))
            });
            if ours {
                let playing = session.GetPlaybackInfo().and_then(|info| info.PlaybackStatus()).map_err(|e| e.to_string())?
                    == Status::Playing;
                mine.push((session, source, playing));
            }
        }
        Ok(mine)
    }

    fn act(&mut self, toggle: bool) -> Result<Answer, String> {
        let mine = self.mine()?;
        let (mut action, mut did) = ("none", false);
        if !toggle {
            action = "status";
        } else if mine.iter().any(|(_, _, playing)| *playing) {
            action = "pause";
            for (session, _, _) in mine.iter().filter(|(_, _, playing)| *playing) {
                if finish!(session.TryPauseAsync())? {
                    did = true;
                }
            }
        } else if let Some((session, _, _)) = mine.first() {
            action = "play";
            did = finish!(session.TryPlayAsync())?;
        }
        Ok(Answer { action, did, sessions: mine.into_iter().map(|(_, source, playing)| (source, playing)).collect() })
    }

    fn send(&mut self, toggle: bool) -> Result<Answer, String> {
        let answer = self.act(toggle);
        if answer.is_err() {
            self.manager = None; // a fresh one is asked for on the next press
        }
        answer
    }
}

type Request = (bool, Sender<Result<Answer, String>>);

/// Starts the thread that talks to Windows about media sessions, warmed up so a press does not wait.
fn session_worker() -> Sender<Request> {
    let (requests, inbox) = mpsc::channel::<Request>();
    thread::spawn(move || {
        unsafe {
            let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
        }
        let mut sessions = Sessions::default();
        match sessions.send(false) {
            Ok(_) => log(&format!("LibreWolf media sessions ready (id {})", sessions.ids.join(", "))),
            Err(error) => log(&format!("LibreWolf media sessions: {error}")),
        }
        for (toggle, answer) in inbox {
            let _ = answer.send(sessions.send(toggle));
        }
    });
    requests
}

fn ask(worker: &Sender<Request>, toggle: bool) -> Result<Answer, String> {
    let (answer, inbox) = mpsc::channel();
    worker.send((toggle, answer)).map_err(|_| "media session worker stopped".to_string())?;
    inbox.recv_timeout(Duration::from_secs(10)).unwrap_or_else(|_| Err("no answer".into()))
}

fn probe() {
    attach_parent_console();
    let _ = LOG.set(None);
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
    }
    println!("LibreWolf folders: {:?}", librewolf_folders());
    println!("LibreWolf media ids: {:?}", librewolf_ids());
    let mut sessions = Sessions::default();
    let answer = sessions.send(false);
    if let Some(all) = sessions.manager.as_ref().and_then(|manager| manager.GetSessions().ok()) {
        let sources: Vec<String> =
            all.into_iter().map(|s| s.SourceAppUserModelId().map(|id| id.to_string()).unwrap_or_default()).collect();
        println!("every media session Windows has: {sources:?}");
    }
    match answer {
        Ok(answer) if answer.sessions.is_empty() => println!("LibreWolf has no media session"),
        Ok(answer) => {
            for (source, playing) in answer.sessions {
                println!("session {source}: {}", if playing { "playing" } else { "not playing" });
            }
        }
        Err(error) => println!("error: {error}"),
    }
}

/// Test mode (--no-hotkey): the add-on's link alone, on the port given, with nothing claimed and no
/// media session touched. Each line on standard input stands for one press of the key.
fn test_link(port: u16) {
    attach_parent_console();
    let _ = LOG.set(None);
    let bridge = Arc::new(Bridge::default());
    if let Err(error) = serve(bridge.clone(), port) {
        println!("port {port}: {error}");
        return;
    }
    println!("listening on 127.0.0.1:{port}");
    for _ in std::io::stdin().lock().lines().map_while(Result::ok) {
        println!("toggle: {:?}", bridge.toggle());
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.iter().any(|arg| arg == "--probe") {
        return probe();
    }
    if args.iter().any(|arg| arg == "--no-hotkey") {
        let port = args.iter().position(|arg| arg == "--port").and_then(|at| args.get(at + 1)?.parse().ok());
        return test_link(port.unwrap_or(PORT + 1000));
    }
    let base = base_dir();
    let log_file = base.join("media_pause_key.log");
    pepsi::log_panics(log_file.clone(), true);
    let _ = LOG.set(Some(log_file));
    let Some(_instance) = single_instance(mutex::PAUSE_KEY) else { return };
    unsafe {
        // MOD_NOREPEAT avoids toggling repeatedly while the key is held.
        if let Err(error) = RegisterHotKey(None, 1, MOD_NOREPEAT, VK_PAUSE) {
            log(&format!("the Pause key could not be claimed: {error}"));
            std::process::exit(1);
        }
    }
    let bridge = Arc::new(Bridge::default());
    let bridge = match serve(bridge.clone(), PORT) {
        Ok(()) => {
            log(&format!("started; listening for the add-on on 127.0.0.1:{PORT}"));
            Some(bridge)
        }
        Err(error) => {
            log(&format!("started without the add-on link (port {PORT}: {error}); media session only"));
            None
        }
    };
    let worker = session_worker();
    let _ = std::fs::write(base.join("media_pause_key.status"), "Pause hotkey registered (LibreWolf only)\n");
    pepsi::release_startup_memory();
    let mut message = MSG::default();
    loop {
        let result = unsafe { GetMessageW(&mut message, None, 0, 0) }.0;
        if result == -1 {
            log(&format!("message loop failed: {}", windows::core::Error::from_thread()));
            break;
        }
        if result == 0 {
            break;
        }
        if message.message != WM_HOTKEY || message.wParam.0 != 1 {
            continue;
        }
        if let Some(paused) = viewer_toggle() {
            log(&format!("Pause: the Video Viewer's video {}", if paused { "paused" } else { "resumed" }));
            continue;
        }
        let handled = bridge.as_ref().and_then(|bridge| bridge.toggle());
        if handled == Some(true) {
            log("Pause: add-on toggled the browser video");
            continue;
        }
        // Never the media key: Windows would pick the app. Only LibreWolf's own session; with none, no
        // other window is touched.
        let why = if handled.is_none() { "add-on not connected" } else { "add-on has no video to toggle" };
        match ask(&worker, true) {
            Err(error) => log(&format!("Pause: {why}; LibreWolf media session failed: {error}")),
            Ok(answer) if answer.action == "none" => {
                log(&format!("Pause: {why}; LibreWolf has no media session, nothing else touched"))
            }
            Ok(answer) => log(&format!(
                "Pause: {why}; LibreWolf media session {}{}",
                answer.action,
                if answer.did { "" } else { " (refused)" }
            )),
        }
    }
    unsafe {
        let _ = UnregisterHotKey(None, 1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn install_ids_match_the_browsers_own() {
        // Firefox's well-known id for its usual folder, and LibreWolf's as Windows reports it on this PC.
        assert_eq!(format!("{:X}", install_hash(r"C:\Program Files\Mozilla Firefox")), "308046B0AF4A39CB");
        assert_eq!(format!("{:X}", install_hash(r"C:\Program Files\LibreWolf")), "83C1C0F3FA8524B1");
    }

    #[test]
    fn a_press_goes_to_the_waiting_add_on_once() {
        let bridge = Arc::new(Bridge::default());
        assert_eq!(bridge.toggle(), None); // nobody waiting
        let waiter = bridge.clone();
        let add_on = thread::spawn(move || {
            let id = waiter.next(Duration::from_secs(5));
            waiter.done(id, false);
            id
        });
        thread::sleep(Duration::from_millis(100));
        assert_eq!(bridge.toggle(), Some(false));
        assert_eq!(add_on.join().unwrap(), Some(1));
        assert_eq!(bridge.next(Duration::from_millis(50)), None); // the press is not handed out twice
    }

    #[test]
    fn viewer_request_is_proper_http() {
        let request = viewer_request("/pause");
        let (head, body) = request.split_once("\r\n\r\n").expect("head ends with a blank CRLF line");
        assert!(head.starts_with("POST /pause HTTP/1.1\r\n"));
        assert!(!head.replace("\r\n", "").contains('\n'), "no bare line feeds");
        assert!(head.contains("\r\nOrigin: moz-extension://"));
        assert!(head.contains("\r\nContent-Length: 2"));
        assert_eq!(body, "{}");
    }

    #[test]
    fn viewer_answer_reads_the_viewers_crlf_reply() {
        // The shape the viewer's own reply() writes; the old reader looked for "\n\n" and never found it.
        let answer = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 35\r\n\
                      Cache-Control: no-store\r\nConnection: close\r\n\r\n{\"status\":\"playing\",\"paused\":false}";
        let body = viewer_answer(answer).expect("body parsed");
        assert_eq!(body["status"], "playing");
        assert_eq!(body["paused"], false);
        assert_eq!(viewer_answer("HTTP/1.1 403 Forbidden\r\n\r\n{}"), None);
        assert_eq!(viewer_answer(""), None);
    }

    #[test]
    fn a_press_reaches_a_live_viewer_link() {
        // A stand-in for the viewer's link on a spare port, answering the way the real one does.
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let server = thread::spawn(move || {
            let (stream, _) = listener.accept().unwrap();
            let mut out = stream.try_clone().unwrap();
            let mut input = BufReader::new(stream);
            let mut line = String::new();
            input.read_line(&mut line).unwrap();
            loop {
                let mut header = String::new();
                input.read_line(&mut header).unwrap();
                if header.trim_end().is_empty() {
                    break;
                }
            }
            reply(&mut out, "200 OK", &json!({"status": "playing", "paused": false}), Some("moz-extension://x"), true)
                .unwrap();
            line
        });
        let mut stream = TcpStream::connect(("127.0.0.1", port)).unwrap();
        stream.write_all(viewer_request("/pause").as_bytes()).unwrap();
        let mut answer = String::new();
        stream.read_to_string(&mut answer).unwrap();
        assert_eq!(server.join().unwrap(), "POST /pause HTTP/1.1\r\n");
        assert_eq!(viewer_answer(&answer).unwrap()["paused"], false);
    }
}
