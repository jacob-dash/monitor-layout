//! The Stream Deck plugin (../stream-deck): keys and dials that work this desktop's panels directly.
//!
//! No key presses are simulated: the Market Wall and the Video Viewer are asked over their local links, Messenger
//! Dock, the black-out covers, and the pause helper by window or thread message, and the volume
//! through Windows' own mixer. Each key shows whether its panel is up, each dial what it holds.
//!
//! The Stream Deck app starts this with -port, -pluginUUID, -registerEvent and -info, and speaks JSON over a
//! WebSocket. Its threads: the socket (main), what a press does, the volume, Nova's microphone, and a look at the rest once a second.
//!
//! --probe  prints what the once-a-second look sees, and changes nothing.
#![windows_subsystem = "windows"]

use std::collections::HashMap;
use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use pepsi::{attach_parent_console, hardware, log_line, log_panics, nova, viewer, wall, wide};
use serde_json::{json, Value};
use tungstenite::{Message, WebSocket};
use windows::core::{Interface, BOOL, PCWSTR, PWSTR};
use windows::Win32::Foundation::{CloseHandle, HWND, LPARAM, WPARAM};
use windows::Win32::Media::Audio::Endpoints::IAudioEndpointVolume;
use windows::Win32::Media::Audio::{
    eMultimedia, eRender, AudioSessionStateActive, IAudioSessionControl2, IAudioSessionManager2, IMMDevice,
    IMMDeviceEnumerator, ISimpleAudioVolume, MMDeviceEnumerator,
};
use windows::Win32::System::Com::{CoCreateInstance, CoInitializeEx, CLSCTX_ALL, COINIT_MULTITHREADED};
use windows::Win32::System::Diagnostics::ToolHelp::{
    CreateToolhelp32Snapshot, Process32FirstW, Process32NextW, Thread32First, Thread32Next, PROCESSENTRY32W,
    TH32CS_SNAPPROCESS, TH32CS_SNAPTHREAD, THREADENTRY32,
};
use windows::Win32::System::RemoteDesktop::ProcessIdToSessionId;
use windows::Win32::System::Threading::{
    GetCurrentProcessId, OpenProcess, QueryFullProcessImageNameW, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION,
};
use windows::Win32::UI::Shell::ShellExecuteW;
use windows::Win32::UI::WindowsAndMessaging::{
    EnumWindows, FindWindowExW, FindWindowW, GetWindow, GetWindowTextW, GetWindowThreadProcessId, IsIconic, IsWindowVisible,
    PostMessageW, PostThreadMessageW, SendMessageTimeoutW, SetWindowPos, ShowWindow, GW_OWNER, HWND_MESSAGE, HWND_NOTOPMOST, HWND_TOPMOST,
    SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SW_SHOWNOACTIVATE, SW_SHOWNORMAL, SMTO_ABORTIFHUNG, WM_COPYDATA, WM_HOTKEY,
};

const PREFIX: &str = "space.spherein.pepsi.";
/// The Market Wall's views in the order the dial and the wall key go through them, and their names. "site" is named by the wall.
const VIEWS: [(&str, &str); 7] = [
    ("wall", "Charts"),
    ("nova", "Nova"),
    ("status", "Status"),
    ("obs", "OBS"),
    ("site", "Site"),
    ("music", "Music"),
    ("exodus", "Exodus"),
];
/// A view with something to start first (its app is closed) opens this long after the last turn or press, so passing
/// it does not start it. The others open at once, as fast as the dial goes round.
const SETTLE: Duration = Duration::from_millis(400);
/// Steps of Nova's dial closer together than this are one turn.
const SPIN: Duration = Duration::from_millis(350);

/// Messenger Dock's tabs: this plugin's name, the number its window takes (WM 0x8001 in MessengerDock.cs), and
/// how its window title begins while that tab is up.
const TABS: [(&str, usize, &str); 10] = [ // Passwords and a second Discord account have no number: the dock key gets there
    ("discord", 0, "Discord"),
    ("telegram", 1, "Telegram"),
    ("mail", 2, "Mail"),
    ("phone", 3, "Phone"),
    ("t3", 4, "T3 Code"),
    ("donut", 5, "Donut"),
    ("noo", 10, "Noosphere"),
    ("orbi", 11, "Orbisphere"),
    ("vpn", 12, "VPN"),
    ("relays", 13, "Relays"),
];
/// This plugin's name for the tab with this title.
fn tab_name(title: &str) -> Option<&'static str> {
    TABS.iter().find(|tab| title.starts_with(tab.2)).map(|tab| tab.0)
}

/// The black-out covers: this plugin's name, the key's number in MonitorPrivacy.cs, its zone in the status file.
const COVERS: [(&str, usize, &str); 4] = [
    ("dock", 1, "Messenger Dock"),
    ("streams", 2, "Stream Wall"),
    ("market", 3, "Market Wall"),
    ("all", 4, "every monitor"),
];

// ---- what is going on ----

#[derive(Default, Clone, PartialEq, Debug)]
struct Now {
    wall: bool,
    view: String,
    site: String,
    /// The views that show at once, as the wall says.
    ready: Vec<String>,
    obs_live: bool,
    /// Whether a view takes the whole wall, or only the charts' place.
    full: bool,
    /// Whether Nova is listening on any of her pages; None while she or her page is not there.
    mic: Option<bool>,
    music_open: bool,
    music_playing: bool,
    song: String,
    artist: String,
    /// The song's picture as a data: address, empty without one.
    cover: String,
    /// How far the song was at song_at and how long it is, in seconds.
    song_time: f64,
    song_length: f64,
    song_at: Option<Instant>,
    dock: String,
    /// The tab that was up before T3 Code, by this plugin's name for it.
    dock_before: String,
    covers: Vec<bool>,
    video: bool,
    video_paused: bool,
    video_title: String,
    video_time: f64,
    video_length: f64,
    volume: i32,
    muted: bool,
    video_volume: Option<(i32, bool)>,
    /// What the media dial holds: "video" or "music".
    media: &'static str,
    /// In percent: processor and graphics card (None without one), memory and video memory.
    load: (i32, Option<i32>),
    memory: (i32, Option<i32>),
    /// Claude's weekly limits as the left strip last wrote them, and whether that is recent.
    claude: Vec<Limit>,
    claude_fresh: bool,
}

#[derive(Default, Clone, PartialEq, Debug)]
struct Limit {
    name: String,
    left: i32,
    resets: String,
}

impl Now {
    fn sing(&mut self, music: &Value) {
        let text = |value: &Value| value.as_str().unwrap_or("").trim().to_string();
        self.music_open = music["open"] == true;
        self.music_playing = music["playing"] == true;
        self.song = text(&music["title"]);
        self.artist = text(&music["artist"]);
        self.song_time = music["time"].as_f64().unwrap_or(0.0);
        self.song_length = music["length"].as_f64().unwrap_or(0.0);
        self.song_at = Some(Instant::now());
        if let Some(cover) = music["cover"].as_str() {
            self.cover = cover.into(); // only /api/music has it
        }
        self.choose();
    }

    /// The media dial goes to what is playing, a video before a song, and stays with it while it is paused.
    fn choose(&mut self) {
        let (video, music) = (self.video && !self.video_paused, self.music_open && self.music_playing);
        self.media = match self.media {
            _ if video => "video",
            _ if music => "music",
            "music" if self.music_open => "music",
            _ if self.video => "video",
            _ => "music",
        };
    }

    /// Whether Messenger Dock and the Market Wall are covered: what the panels key works on.
    fn panels(&self) -> (bool, bool) {
        let on = |name: &str| COVERS.iter().zip(&self.covers).any(|(cover, on)| cover.0 == name && *on);
        (on("dock"), on("market"))
    }

    /// How far the song is by now.
    fn sung_for(&self) -> f64 {
        let since = self.song_at.filter(|_| self.music_playing).map_or(0.0, |at| at.elapsed().as_secs_f64());
        (self.song_time + since).min(self.song_length)
    }

    /// Where the T3 key goes: T3 Code, or from there back to the tab before it.
    fn flip(&self) -> &str {
        match (tab_name(&self.dock), self.dock_before.as_str()) {
            (Some("t3"), "") => "discord",
            (Some("t3"), before) => before,
            _ => "t3",
        }
    }
}

struct Shared {
    base: PathBuf,
    images: PathBuf,
    now: Mutex<Now>,
    /// Set to have the look done at once rather than at the next second.
    stale: (Mutex<bool>, Condvar),
    /// The view the wall dial has been turned to but which is not open yet, and word of each turn.
    picked: Mutex<Option<(usize, Instant)>>,
    picking: Condvar,
    /// When a view was last opened from here: what the wall said before that is old.
    opened: Mutex<Option<Instant>>,
    /// When the player last had news (watch_song), for the same reason.
    sung: Mutex<Option<Instant>>,
    /// When Nova's microphone was last said to be switched.
    switched: Mutex<Option<Instant>>,
    /// Until when the video dial shows the volume it was just turned to rather than the time.
    turned: Mutex<Option<Instant>>,
    /// When Claude's dial was last touched: for a while it shows when the limits reset.
    asked: Mutex<Option<Instant>>,
}

/// So long after her microphone is switched Nova's server may still say the old state: opening it takes up to a second.
const MIC_SETTLE: Duration = Duration::from_millis(1500);

impl Shared {
    /// Nova's microphone was switched, here or elsewhere. Nothing while she is not there.
    fn switched_mic(&self, on: bool) {
        let mut now = self.now.lock().unwrap();
        if now.mic.is_some() {
            now.mic = Some(on);
            *self.switched.lock().unwrap() = Some(Instant::now());
        }
    }

    fn refresh(&self) {
        *self.stale.0.lock().unwrap() = true;
        self.stale.1.notify_all();
    }

    fn log(&self, text: &str) {
        log_line(&self.base.join("stream-deck.log"), text);
    }
}

/// Her server stalls now and then (5 s seen), so this has a thread of its own, and one missed answer changes nothing.
fn watch_mic(shared: &Shared) {
    let mut missed = 0;
    loop {
        match nova::mic(Duration::from_secs(10)) {
            Ok(mic) => {
                missed = 0;
                let mut now = shared.now.lock().unwrap();
                let settling = shared.switched.lock().unwrap().is_some_and(|at| at.elapsed() < MIC_SETTLE);
                if !settling || mic.is_none() || now.mic.is_none() {
                    now.mic = mic;
                }
            }
            Err(_) => {
                missed += 1;
                if missed == 3 {
                    shared.now.lock().unwrap().mic = None;
                }
            }
        }
        thread::sleep(Duration::from_secs(1));
    }
}

/// Her microphone switched on her page, by the mouse or from the left strip: the wall says so at once.
fn follow_mic(shared: &Shared) {
    let mut change = None;
    loop {
        match nova::news(change) {
            Ok((on, now)) => {
                if change.is_some_and(|before| before != now) {
                    shared.switched_mic(on);
                }
                change = Some(now);
            }
            Err(_) => {
                change = None;
                thread::sleep(Duration::from_secs(2));
            }
        }
    }
}

/// Every top-level window with a title.
fn windows() -> Vec<(HWND, String)> {
    unsafe extern "system" fn each(window: HWND, list: LPARAM) -> BOOL {
        let mut buffer = [0u16; 300];
        let length = GetWindowTextW(window, &mut buffer) as usize;
        if length > 0 {
            (*(list.0 as *mut Vec<(HWND, String)>)).push((window, String::from_utf16_lossy(&buffer[..length])));
        }
        true.into()
    }
    let mut found: Vec<(HWND, String)> = Vec::new();
    unsafe {
        let _ = EnumWindows(Some(each), LPARAM(&mut found as *mut _ as isize));
    }
    found
}

fn program_of(pid: u32) -> String {
    unsafe {
        let Ok(handle) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) else { return String::new() };
        let mut buffer = [0u16; 1024];
        let mut size = buffer.len() as u32;
        let found = QueryFullProcessImageNameW(handle, PROCESS_NAME_WIN32, PWSTR(buffer.as_mut_ptr()), &mut size);
        let _ = CloseHandle(handle);
        if found.is_err() {
            return String::new();
        }
        let path = String::from_utf16_lossy(&buffer[..size as usize]);
        path.rsplit('\\').next().unwrap_or("").to_ascii_lowercase()
    }
}

fn owner_of(window: HWND) -> u32 {
    let mut pid = 0;
    unsafe { GetWindowThreadProcessId(window, Some(&mut pid)) };
    pid
}

/// Messenger Dock's own window (its header and tab strips are windows it owns) and the title of the tab that is up.
fn dock() -> Option<(HWND, String)> {
    windows().into_iter().find_map(|(window, title)| {
        let tab = title.strip_suffix(" - Messenger Dock")?.to_string();
        let own = unsafe { GetWindow(window, GW_OWNER) }.map_or(true, |owner| owner.is_invalid());
        (own && program_of(owner_of(window)).starts_with("messengerdock")).then_some((window, tab))
    })
}

fn covers(status: &str) -> Vec<bool> {
    COVERS
        .iter()
        .map(|(_, _, zone)| status.lines().any(|line| line.contains(&format!("({zone})")) && line.ends_with(": covered")))
        .collect()
}

/// Keeps the music dial on what is playing: the wall answers the moment the player names another song, and the
/// look, once a second, stays for a wall that does not answer.
fn watch_song(shared: &Shared) {
    let mut change = None;
    loop {
        match pepsi::song(change) {
            Ok(music) => {
                change = music["change"].as_u64();
                let mut now = shared.now.lock().unwrap();
                *shared.sung.lock().unwrap() = Some(Instant::now());
                now.sing(&music);
            }
            Err(_) => {
                change = None;
                thread::sleep(Duration::from_secs(2));
            }
        }
    }
}

/// Look at everything but the volume, which its own thread keeps.
fn look(shared: &Shared) {
    let began = Instant::now();
    let answer = wall(None).ok();
    let video = viewer::ask("/state", Duration::from_millis(500));
    let tab = dock().map(|(_, tab)| tab).unwrap_or_default();
    let hidden = message_window("Monitor Privacy Hotkey").is_some();
    let status = std::fs::read_to_string(shared.base.join("MessengerDock").join("MonitorPrivacy.status")).unwrap_or_default();
    let limits = claude(&shared.base);
    let text = |value: &Value| value.as_str().unwrap_or("").trim().to_string();
    let mut now = shared.now.lock().unwrap();
    (now.claude, now.claude_fresh) = limits;
    now.wall = answer.is_some();
    if let Some(answer) = &answer {
        if shared.opened.lock().unwrap().is_none_or(|at| at < began) {
            now.view = text(&answer["view"]);
        }
        now.ready = answer["ready"].as_array().into_iter().flatten().map(&text).collect();
        now.site = text(&answer["site"]["name"]);
        now.full = answer["full"] == true;
        now.obs_live = answer["obs"].as_array().is_some_and(|doing| !doing.is_empty());
        if shared.sung.lock().unwrap().is_none_or(|at| at < began) {
            now.sing(&answer["music"]);
        }
    } else {
        now.view.clear();
        now.music_open = false;
        now.music_playing = false;
    }
    if let Some(name) = tab_name(&tab).filter(|name| *name != "t3") {
        now.dock_before = name.into();
    }
    now.dock = tab;
    now.covers = if hidden { covers(&status) } else { vec![false; COVERS.len()] };
    now.video = video.as_ref().is_some_and(viewer::showing);
    if let Some(video) = &video {
        now.video_paused = video["paused"] == true || video["status"] == "ended";
        now.video_title = text(&video["title"]).trim_end_matches(" - YouTube").to_string();
        now.video_time = video["time"].as_f64().unwrap_or(0.0);
        now.video_length = video["duration"].as_f64().unwrap_or(0.0);
    }
    now.choose();
}

/// Claude's weekly limits, from the file the left strip (market_ticker.py) leaves after each check, and whether it is recent.
fn claude(base: &Path) -> (Vec<Limit>, bool) {
    let told: Value = std::fs::read_to_string(base.join("claude-limits.json")).ok().and_then(|text| serde_json::from_str(&text).ok()).unwrap_or_default();
    let limits = told["limits"].as_array().into_iter().flatten().map(|limit| Limit {
        name: limit["name"].as_str().unwrap_or("").into(),
        left: limit["left"].as_i64().unwrap_or(0) as i32,
        resets: limit["resets"].as_str().unwrap_or("").into(),
    });
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0.0, |since| since.as_secs_f64());
    (limits.take(2).collect(), now - told["at"].as_f64().unwrap_or(0.0) < 1200.0)
}

/// Keeps the two usage keys going.
fn watch_hardware(shared: &Shared) {
    let gpu = hardware::Gpu::new();
    let mut before = hardware::cpu_times();
    loop {
        thread::sleep(Duration::from_secs(2));
        let times = hardware::cpu_times();
        let cpu = hardware::cpu_load(before, times);
        before = times;
        let (used, total) = hardware::memory();
        let card = gpu.read();
        let mut now = shared.now.lock().unwrap();
        now.load = (cpu.round() as i32, card.map(|card| card[0].round() as i32));
        now.memory = ((used / total.max(1.0) * 100.0).round() as i32, card.map(|card| (card[2] / card[3] * 100.0).round() as i32));
    }
}

// ---- what a press does ----

type Done = Result<(), String>;

fn message_window(title: &str) -> Option<HWND> {
    let title = wide(title);
    unsafe { FindWindowExW(Some(HWND_MESSAGE), None, PCWSTR::null(), PCWSTR(title.as_ptr())) }.ok().filter(|w| !w.is_invalid())
}

/// The programs of this name in this session: NewsMap can have copies in the background one, which has no screen.
fn processes(name: &str) -> Vec<u32> {
    let mut found = Vec::new();
    unsafe {
        let mut mine = 0;
        let _ = ProcessIdToSessionId(GetCurrentProcessId(), &mut mine);
        let Ok(all) = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0) else { return found };
        let mut entry = PROCESSENTRY32W { dwSize: size_of::<PROCESSENTRY32W>() as u32, ..Default::default() };
        let mut more = Process32FirstW(all, &mut entry).is_ok();
        while more {
            let length = entry.szExeFile.iter().position(|c| *c == 0).unwrap_or(entry.szExeFile.len());
            let mut session = u32::MAX;
            if String::from_utf16_lossy(&entry.szExeFile[..length]).eq_ignore_ascii_case(name)
                && ProcessIdToSessionId(entry.th32ProcessID, &mut session).is_ok()
                && session == mine
            {
                found.push(entry.th32ProcessID);
            }
            more = Process32NextW(all, &mut entry).is_ok();
        }
        let _ = CloseHandle(all);
    }
    found
}

/// Hand a helper the message its hotkey would have sent. The threads that do not wait for one ignore it.
fn press_hotkey(pid: u32, id: usize) -> Done {
    let mut told = false;
    unsafe {
        let all = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0).map_err(|e| e.to_string())?;
        let mut entry = THREADENTRY32 { dwSize: size_of::<THREADENTRY32>() as u32, ..Default::default() };
        let mut more = Thread32First(all, &mut entry).is_ok();
        while more {
            if entry.th32OwnerProcessID == pid {
                told |= PostThreadMessageW(entry.th32ThreadID, WM_HOTKEY, WPARAM(id), LPARAM(0)).is_ok();
            }
            more = Thread32Next(all, &mut entry).is_ok();
        }
        let _ = CloseHandle(all);
    }
    if told { Ok(()) } else { Err("the helper took no message".into()) }
}

fn open(file: &str, arguments: &str) -> Done {
    let (file16, arguments, verb) = (wide(file), wide(arguments), wide("open"));
    let folder = wide(&Path::new(file).parent().unwrap_or(Path::new("")).to_string_lossy());
    let result = unsafe {
        ShellExecuteW(
            None,
            PCWSTR(verb.as_ptr()),
            PCWSTR(file16.as_ptr()),
            PCWSTR(arguments.as_ptr()),
            PCWSTR(folder.as_ptr()),
            SW_SHOWNORMAL,
        )
    };
    if result.0 as usize > 32 { Ok(()) } else { Err(format!("{file} did not start")) }
}

/// A sign-in shortcut of the helpers, which is also how one that has stopped is started again.
fn startup(name: &str) -> Done {
    let folder = std::env::var("APPDATA").map_err(|e| e.to_string())?;
    open(&format!(r"{folder}\Microsoft\Windows\Start Menu\Programs\Startup\{name}.lnk"), "")
}

/// Bring a panel in front of whatever covers its place, without taking the keyboard from what is being used.
fn raise(window: HWND) {
    unsafe {
        if IsIconic(window).as_bool() {
            let _ = ShowWindow(window, SW_SHOWNOACTIVATE);
        }
        for after in [HWND_TOPMOST, HWND_NOTOPMOST] {
            let _ = SetWindowPos(window, Some(after), 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        }
    }
}

fn show_view(view: &str) -> Done {
    let body = if matches!(view, "obs" | "exodus") { json!({"do": view}) } else { json!({"do": "view", "view": view}) };
    wall(Some(("/api/action", body))).map(|_| ())
}

/// Show a view and take it as the one that is up.
fn open_view(shared: &Shared, view: &str) -> Done {
    show_view(view)?;
    let mut now = shared.now.lock().unwrap();
    now.view = view.into();
    *shared.opened.lock().unwrap() = Some(Instant::now());
    Ok(())
}

/// Opens the views the dial and the wall key pick, always the newest: those turned past while one was opening are skipped.
fn follow_dial(shared: &Shared) {
    loop {
        let mut picked = shared.picked.lock().unwrap();
        let at = loop {
            let Some((at, turned)) = *picked else {
                picked = shared.picking.wait(picked).unwrap();
                continue;
            };
            let left = SETTLE.saturating_sub(turned.elapsed());
            if left.is_zero() || shared.now.lock().unwrap().ready.iter().any(|view| view == VIEWS[at].0) {
                break at;
            }
            picked = shared.picking.wait_timeout(picked, left).unwrap().0;
        };
        drop(picked);
        let done = open_view(shared, VIEWS[at].0);
        let mut picked = shared.picked.lock().unwrap();
        if picked.is_some_and(|(now, _)| now == at) {
            *picked = None;
        }
        drop(picked);
        if let Err(why) = done {
            shared.log(&format!("panel: {why}"));
        }
        shared.refresh();
    }
}

/// Pass an option to the running NewsMap the way a second copy of it would, without starting one, which took half a
/// second: the message of tauri-plugin-single-instance 2.5 (1543: folder and arguments, NUL between them).
fn tell_newsmap(option: &str) -> bool {
    #[repr(C)]
    struct CopyData {
        kind: usize,
        size: u32,
        data: *const u8,
    }
    let (class, title) = (wide("app.newsmap.desktop-sic"), wide("app.newsmap.desktop-siw"));
    let words = format!("\0NewsMap.exe\0{option}");
    let message = CopyData { kind: 1543, size: words.len() as u32, data: words.as_ptr() };
    let mut answer = 0;
    unsafe {
        let Ok(window) = FindWindowW(PCWSTR(class.as_ptr()), PCWSTR(title.as_ptr())) else { return false };
        let told = SendMessageTimeoutW(
            window, WM_COPYDATA, WPARAM(0), LPARAM(&message as *const _ as isize), SMTO_ABORTIFHUNG, 2000, Some(&mut answer),
        );
        told.0 != 0 && answer == 1
    }
}

/// Where NewsMap is installed, from the layout lock's list of the left monitor's windows.
fn newsmap_program(shared: &Shared) -> Option<String> {
    let layout: Value = serde_json::from_str(std::fs::read_to_string(shared.base.join("left-monitor.json")).ok()?.trim_start_matches('\u{feff}')).ok()?;
    find_program(&layout, "newsmap.exe")
}

/// The first "exe" anywhere in this JSON with that file name.
fn find_program(value: &Value, name: &str) -> Option<String> {
    match value {
        Value::Object(map) => map
            .get("exe")
            .and_then(Value::as_str)
            .filter(|exe| exe.rsplit('\\').next().is_some_and(|file| file.eq_ignore_ascii_case(name)))
            .map(str::to_string)
            .or_else(|| map.values().find_map(|inner| find_program(inner, name))),
        Value::Array(list) => list.iter().find_map(|inner| find_program(inner, name)),
        _ => None,
    }
}

fn news(shared: &Shared) -> Done {
    let up = windows().into_iter().find(|(window, title)| {
        title == "NewsMap" && unsafe { IsWindowVisible(*window).as_bool() } && program_of(owner_of(*window)) == "newsmap.exe"
    });
    if let Some((window, _)) = up {
        raise(window);
        if tell_newsmap("--swap") {
            return Ok(());
        }
    }
    // Hidden in the tray, or not running: a start shows it. (--swap trades the map and the anime calendar only in a
    // window that is on screen.)
    open(&newsmap_program(shared).ok_or("NewsMap's program is not in left-monitor.json")?, "--swap")
}

fn pause() -> Done {
    match processes("media_pause_key.exe").first() {
        Some(pid) => press_hotkey(*pid, 1),
        None => startup("Pepsi Pause Media Key").and(Err("the pause helper was not running; started it, press again".into())),
    }
}

fn press(shared: &Shared, name: &str) -> Done {
    let (view, mic) = {
        let now = shared.now.lock().unwrap();
        (now.view.clone(), now.mic)
    };
    match name.split_once('.').unwrap_or((name, "")) {
        ("wall", "full") => {
            let on = !shared.now.lock().unwrap().full;
            wall(Some(("/api/action", json!({"do": "full", "on": on}))))?;
            shared.now.lock().unwrap().full = on;
            Ok(())
        }
        ("wall", wanted) => open_view(shared, if view == wanted { "wall" } else { wanted }),
        ("dock", "next") => {
            // The dock steps through its own open tabs, in its own order (0x8008 in MessengerDock.cs).
            let Some((window, _)) = dock() else { return Err("Messenger Dock is not open".into()) };
            unsafe { PostMessageW(Some(window), 0x8008, WPARAM(0), LPARAM(0)) }.map_err(|e| e.to_string())
        }
        ("dock", wanted) => {
            let back = shared.now.lock().unwrap().flip().to_string();
            let wanted = if wanted == "flip" { back.as_str() } else { wanted };
            let tab = TABS.iter().find(|tab| tab.0 == wanted).ok_or("no such tab")?;
            let Some((window, _)) = dock() else { return Err("Messenger Dock is not open".into()) };
            unsafe { PostMessageW(Some(window), 0x8001, WPARAM(tab.1), LPARAM(0)) }.map_err(|e| e.to_string())
        }
        ("sys", _) => open("taskmgr.exe", ""),
        ("hide", wanted) => {
            // The panels key covers the dock, then the wall too, then shows both.
            let wanted: &[&str] = match (wanted, shared.now.lock().unwrap().panels()) {
                ("panels", (false, _)) => &["dock"],
                ("panels", (true, false)) => &["market"],
                ("panels", (true, true)) => &["dock", "market"],
                _ => &[wanted],
            };
            match message_window("Monitor Privacy Hotkey") {
                Some(window) => {
                    for name in wanted {
                        let cover = COVERS.iter().find(|cover| cover.0 == *name).ok_or("no such cover")?;
                        unsafe { PostMessageW(Some(window), WM_HOTKEY, WPARAM(cover.1), LPARAM(0)) }.map_err(|e| e.to_string())?;
                    }
                    Ok(())
                }
                None => startup("Pepsi Monitor Privacy").and(Err("the cover helper was not running; started it, press again".into())),
            }
        }
        ("nova", _) => {
            // Her microphone is switched on her page, which lives in the Market Wall's window: the wall passes it on.
            let on = mic.ok_or("Nova's page is not up, or she has no speech recognition")?;
            shared.switched_mic(!on); // shown at once; the watcher puts it right if she did not follow
            nova::listen(!on)
        }
        ("news", _) => news(shared),
        ("video", _) => pause(),
        ("music", _) => {
            if shared.now.lock().unwrap().music_open {
                music("toggle")
            } else {
                open_view(shared, "music") // starts the player's window
            }
        }
        _ => Err(format!("nothing to do for {name}")),
    }
}

fn music(order: &str) -> Done {
    wall(Some(("/api/music", json!({"do": order})))).map(|_| ())
}

enum Order {
    Press { name: String, context: String },
    Skip { ticks: i64, context: String },
}

/// Runs the presses one after the other, away from the socket.
fn work(shared: Arc<Shared>, orders: Receiver<Order>, out: Sender<Value>) {
    while let Ok(order) = orders.recv() {
        let (what, context, done) = match order {
            Order::Press { name, context } => {
                let done = press(&shared, &name);
                (name, context, done)
            }
            Order::Skip { ticks, context } => ("skip".into(), context, music(if ticks > 0 { "next" } else { "prev" })),
        };
        if let Err(why) = done {
            shared.log(&format!("{what}: {why}"));
            if !context.is_empty() {
                let _ = out.send(json!({"event": "showAlert", "context": context}));
            }
        }
        // The panels take a moment: look now, and once more when they have settled.
        shared.refresh();
        thread::sleep(Duration::from_millis(120));
        shared.refresh();
    }
}

// ---- volume ----

enum Turn {
    Volume(i64),
    Mute,
    Video(i64),
}

fn speakers() -> windows::core::Result<IMMDevice> {
    unsafe {
        let devices: IMMDeviceEnumerator = CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL)?;
        devices.GetDefaultAudioEndpoint(eRender, eMultimedia)
    }
}

/// The Video Viewer's entries in the volume mixer: those sounding, or all of them when its video is paused.
fn video_sessions(device: &IMMDevice) -> windows::core::Result<Vec<ISimpleAudioVolume>> {
    let pids = processes("video_viewer.exe");
    let (mut sounding, mut silent) = (Vec::new(), Vec::new());
    if pids.is_empty() {
        return Ok(silent);
    }
    unsafe {
        let manager: IAudioSessionManager2 = device.Activate(CLSCTX_ALL, None)?;
        let sessions = manager.GetSessionEnumerator()?;
        for index in 0..sessions.GetCount()? {
            let Ok(session) = sessions.GetSession(index) else { continue };
            let pid = session.cast::<IAudioSessionControl2>().and_then(|control| control.GetProcessId()).unwrap_or(0);
            if pids.contains(&pid) {
                if let Ok(volume) = session.cast::<ISimpleAudioVolume>() {
                    let active = session.GetState().is_ok_and(|state| state == AudioSessionStateActive);
                    if active { &mut sounding } else { &mut silent }.push(volume);
                }
            }
        }
    }
    Ok(if sounding.is_empty() { silent } else { sounding })
}

/// The level after a turn: two per step, on even numbers, within 0 to 100.
fn turned_to(level: i32, ticks: i64) -> i32 {
    (level / 2 * 2 + ticks.clamp(-50, 50) as i32 * 2).clamp(0, 100)
}

fn percent(level: f32) -> i32 {
    (level * 100.0).round() as i32
}

/// Apply a turn, then note both levels. The device is asked for afresh each time, so a change of output is followed.
fn mix(shared: &Shared, turn: Option<Turn>) -> windows::core::Result<()> {
    unsafe {
        let device = speakers()?;
        let master: IAudioEndpointVolume = device.Activate(CLSCTX_ALL, None)?;
        let none = std::ptr::null();
        let look_at_video = shared.now.lock().unwrap().video;
        let video = if look_at_video { video_sessions(&device).unwrap_or_default() } else { Vec::new() };
        match turn {
            Some(Turn::Volume(ticks)) => {
                let level = turned_to(percent(master.GetMasterVolumeLevelScalar()?), ticks);
                master.SetMasterVolumeLevelScalar(level as f32 / 100.0, none)?;
                if ticks > 0 {
                    master.SetMute(false, none)?;
                }
            }
            Some(Turn::Mute) => master.SetMute(!master.GetMute()?.as_bool(), none)?,
            Some(Turn::Video(ticks)) => {
                for one in &video {
                    one.SetMasterVolume(turned_to(percent(one.GetMasterVolume()?), ticks) as f32 / 100.0, none)?;
                    if ticks > 0 {
                        one.SetMute(false, none)?;
                    }
                }
            }
            None => {}
        }
        let (level, muted) = (percent(master.GetMasterVolumeLevelScalar()?), master.GetMute()?.as_bool());
        let video = video.first().and_then(|one| Some((percent(one.GetMasterVolume().ok()?), one.GetMute().ok()?.as_bool())));
        let mut now = shared.now.lock().unwrap();
        (now.volume, now.muted, now.video_volume) = (level, muted, video);
    }
    Ok(())
}

fn volume(shared: Arc<Shared>, turns: Receiver<Turn>) {
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
    }
    let mut said = false;
    loop {
        let mut turn = match turns.recv_timeout(Duration::from_millis(700)) {
            Ok(turn) => Some(turn),
            Err(RecvTimeoutError::Timeout) => None,
            Err(RecvTimeoutError::Disconnected) => return,
        };
        loop {
            // A quick spin arrives as many small turns: add up those already waiting.
            let next = turns.try_recv().ok();
            let (apply, rest) = match (turn, next) {
                (Some(Turn::Volume(a)), Some(Turn::Volume(b))) => (None, Some(Turn::Volume(a + b))),
                (Some(Turn::Video(a)), Some(Turn::Video(b))) => (None, Some(Turn::Video(a + b))),
                (now, next) => (now, next),
            };
            let merged = apply.is_none() && rest.is_some();
            if !merged {
                match mix(&shared, apply) {
                    Ok(()) => said = false,
                    Err(error) if !said => {
                        said = true;
                        shared.log(&format!("volume: {error}"));
                    }
                    Err(_) => {}
                }
            }
            turn = rest;
            if turn.is_none() {
                break;
            }
        }
    }
}

// ---- what the deck shows ----

fn clock(seconds: f64) -> String {
    let s = seconds.max(0.0) as u64;
    if s >= 3600 { format!("{}:{:02}:{:02}", s / 3600, s / 60 % 60, s % 60) } else { format!("{}:{:02}", s / 60, s % 60) }
}

/// The picture a key shows: a file name in img/, without ".png".
fn picture(name: &str, now: &Now, picked: Option<usize>) -> String {
    if name == "wall.next" {
        // The key that goes through the views shows the one that is up, or the one it is about to open.
        let at = picked.or_else(|| VIEWS.iter().position(|view| view.0 == now.view));
        return match at.map(|at| VIEWS[at].0) {
            _ if !now.wall => name.into(),
            Some("obs") if now.obs_live => "next.obs-live".into(),
            Some(view) => format!("next.{view}"),
            None => name.into(),
        };
    }
    if name == "dock.next" {
        let tab = TABS.iter().map(|tab| (tab.0, tab.2)).chain([("passwords", "Passwords"), ("notes", "Notes")]).find(|tab| now.dock.starts_with(tab.1));
        return tab.map_or(name.into(), |tab| format!("next.dock.{}", tab.0));
    }
    if name == "hide.panels" {
        return match now.panels() {
            (false, false) => name.into(),
            (false, true) => "hide.panels-dock".into(),
            (true, false) => "hide.panels-wall".into(),
            (true, true) => "hide.panels-show".into(),
        };
    }
    if name == "dock.flip" {
        return format!("dock.{}", now.flip()); // where a press goes
    }
    let on = match name.split_once('.').unwrap_or((name, "")) {
        ("wall", "obs") if now.obs_live => return "wall.obs-live".into(),
        ("wall", "full") => now.wall && now.full,
        ("wall", view) => now.wall && now.view == view,
        ("dock", tab) => TABS.iter().any(|t| t.0 == tab && now.dock.starts_with(t.2)),
        ("hide", zone) => COVERS.iter().zip(&now.covers).any(|(cover, on)| cover.0 == zone && *on),
        ("nova", _) => now.mic == Some(true),
        _ => false,
    };
    if on { format!("{name}-on") } else { name.into() }
}

/// A usage key: two figures, each with its bar, amber when nearly full and red when full. None for any other key.
fn gauges(name: &str, now: &Now) -> Option<String> {
    let percent = |of: Option<i32>| of.map_or("--".into(), |of| format!("{of}%"));
    let (first, second) = match name {
        "sys.load" => (("CPU", now.load.0, percent(Some(now.load.0))), ("GPU", now.load.1.unwrap_or(0), percent(now.load.1))),
        "sys.memory" => (("RAM", now.memory.0, percent(Some(now.memory.0))), ("VRAM", now.memory.1.unwrap_or(0), percent(now.memory.1))),
        _ => return None,
    };
    let row = |top: i32, (label, percent, value): (&str, i32, String)| {
        let color = match percent { 95.. => "#c4473a", 85.. => "#d9a657", _ => "#d97757" };
        let long = 116 * percent.clamp(0, 100) / 100;
        let bar = if long > 0 { format!(r#"<rect x="14" y="{}" width="{}" height="10" rx="5" fill="{color}"/>"#, top + 40, long.max(10)) } else { String::new() };
        format!(
            r##"<text x="14" y="{0}" font-family="Segoe UI" font-size="20" fill="#b8b2a8">{label}</text><text x="130" y="{0}" text-anchor="end" font-family="Segoe UI" font-weight="600" font-size="28" fill="#ece8e1">{value}</text><rect x="14" y="{1}" width="116" height="10" rx="5" fill="#3a3834"/>{bar}"##,
            top + 30,
            top + 40
        )
    };
    Some(format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144"><rect width="144" height="144" fill="#22211e"/>{}{}</svg>"##,
        row(12, first),
        row(74, second)
    ))
}

/// What a video or a song puts on the media dial: its picture, its title over one or two lines, then what else there is to say.
fn playing(title: &str, more: &[&str], cover: &str, paused: bool, part: i32) -> Value {
    let bold = |text: &str| json!({"value": text, "color": "#ece8e1", "font": {"size": 16, "weight": 600}});
    let dim = |text: &str| json!({"value": text, "color": "#b8b2a8", "font": {"size": 13, "weight": 400}});
    let (one, two) = two_lines(title, 112.0 / 16.0);
    let mut lines = vec![bold(&one)];
    lines.extend(two.map(|two| bold(&two)));
    lines.extend(more.iter().filter(|text| !text.is_empty()).map(|text| dim(text)));
    lines.resize(lines.len().max(3), dim(""));
    json!({"first": lines[0], "second": lines[1], "third": lines[2], "cover": cover,
        "paused": {"value": "img/cover-paused.png", "enabled": paused},
        "bar": {"value": part.clamp(0, 100), "bar_fill_c": if paused { "#5a564f" } else { "#d97757" }}})
}

/// Claude's weekly limits, two rows as on the left strip: what is left, or for a while when it starts afresh.
fn limits(now: &Now, asked: bool) -> Value {
    let row = |at: usize| match now.claude.get(at) {
        Some(limit) => {
            let color = match limit.left { ..=10 => "#c4473a", ..=30 => "#d9a657", _ => "#d97757" };
            let text = if asked && !limit.resets.is_empty() { limit.resets.clone() } else { format!("{}% left", limit.left) };
            let ink = if !now.claude_fresh { "#8a847a" } else if limit.left <= 30 && !asked { color } else { "#ece8e1" };
            let fill = if now.claude_fresh { color } else { "#5a564f" };
            (json!({"value": limit.name}), json!({"value": text, "color": ink}), json!({"value": limit.left, "bar_fill_c": fill, "enabled": true}))
        }
        None if at == 0 => (json!({"value": "Claude"}), json!({"value": "No word", "color": "#8a847a"}), json!({"value": 0, "enabled": true})),
        None => (json!({"value": ""}), json!({"value": ""}), json!({"value": 0, "enabled": false})),
    };
    let ((name1, left1, bar1), (name2, left2, bar2)) = (row(0), row(1));
    json!({"name1": name1, "left1": left1, "bar1": bar1, "name2": name2, "left2": left2, "bar2": bar2})
}

/// What a dial's part of the touch strip shows.
fn strip(name: &str, now: &Now, turned: bool) -> Value {
    const ACCENT: &str = "#d97757";
    const DIM: &str = "#5a564f";
    let bar = |value: i32, on: bool| json!({"value": value.clamp(0, 100), "bar_fill_c": if on { ACCENT } else { DIM }});
    let show = |title: String, value: String, icon: &str, bar: Value| {
        json!({"title": title, "value": value, "icon": format!("img/dial-{icon}.png"), "bar": bar})
    };
    match name {
        "volume" if now.muted => show("Volume".into(), "Muted".into(), "muted", bar(now.volume, false)),
        "volume" => show("Volume".into(), format!("{}%", now.volume), "volume", bar(now.volume, true)),
        "media" if now.media != "video" => {
            if !now.music_open || now.song.is_empty() {
                return playing("Music", &[if now.music_open { "Nothing playing" } else { "Tap to open" }], "img/cover-none.png", false, 0);
            }
            let (at, length) = (now.sung_for(), now.song_length);
            let time = if length > 0.0 { format!("{} / {}", clock(at), clock(length)) } else { String::new() };
            let part = if length > 0.0 { (at / length * 100.0) as i32 } else { 0 };
            let cover = if now.cover.is_empty() { "img/cover-none.png" } else { &now.cover };
            playing(&now.song, &[&now.artist, &time], cover, !now.music_playing, part)
        }
        "media" => {
            let title = if now.video_title.is_empty() { "Video" } else { &now.video_title };
            let (at, length) = (now.video_time, now.video_length);
            let (text, part) = match now.video_volume {
                Some((level, muted)) if turned => (if muted { "Muted".into() } else { format!("Volume {level}%") }, level),
                _ if length > 0.0 => (format!("{} / {}", clock(at), clock(length)), (at / length * 100.0) as i32),
                _ => (clock(at), 0),
            };
            playing(title, &[&text], "img/cover-video.png", now.video_paused, part)
        }
        "claude" => limits(now, turned),
        _ => match now.mic {
            Some(true) => show("Nova".into(), "Listening".into(), "mic", bar(100, true)),
            Some(false) => show("Nova".into(), "Muted".into(), "mic-off", bar(0, false)),
            None => show("Nova".into(), "Not there".into(), "mic-off", bar(0, false)),
        },
    }
}

/// A title over two lines, broken between words; the strip itself cuts a second line that is still too long. The width
/// is in letter heights, and each letter's is near enough: the app does not say how wide its text comes out.
fn two_lines(text: &str, width: f64) -> (String, Option<String>) {
    let wide = |c: char| match c {
        ' ' | 'i' | 'j' | 'l' | 't' | 'f' | 'r' | 'I' | '.' | ',' | ':' | ';' | '\'' | '’' | '!' | '|' | '(' | ')' | '[' | ']' | '-' => 0.34,
        'm' | 'w' | 'M' | 'W' | '@' | '%' => 0.9,
        c if c.is_ascii_uppercase() => 0.67,
        c if c >= '\u{2e80}' => 1.0,
        _ => 0.57,
    };
    let (mut used, mut space) = (0.0, None);
    for (at, c) in text.char_indices() {
        if c == ' ' {
            space = Some(at);
        }
        used += wide(c);
        if used > width && at > 0 {
            let cut = space.unwrap_or(at);
            return (text[..cut].trim_end().into(), Some(text[cut..].trim_start().into()));
        }
    }
    (text.into(), None)
}

fn base64(data: &[u8]) -> String {
    const SET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut text = String::with_capacity(data.len().div_ceil(3) * 4);
    for three in data.chunks(3) {
        let bits = (three[0] as u32) << 16 | (*three.get(1).unwrap_or(&0) as u32) << 8 | *three.get(2).unwrap_or(&0) as u32;
        for place in 0..4 {
            text.push(if place <= three.len() { SET[(bits >> (18 - 6 * place) & 63) as usize] as char } else { '=' });
        }
    }
    text
}

struct Spot {
    name: String,
    dial: bool,
    shown: String,
    /// A dial's: what each part of its place on the strip shows.
    parts: Value,
}

struct Deck {
    shared: Arc<Shared>,
    spots: HashMap<String, Spot>,
    orders: Sender<Order>,
    turns: Sender<Turn>,
    /// When Nova's dial last moved.
    spun: Option<Instant>,
}

impl Deck {
    /// One event from the Stream Deck app.
    fn event(&mut self, event: &Value) {
        let context = event["context"].as_str().unwrap_or("").to_string();
        let name = event["action"].as_str().and_then(|action| action.strip_prefix(PREFIX)).unwrap_or("").to_string();
        let payload = &event["payload"];
        // The media dial works on what it holds, the video or the song.
        let held = |name: String| if name == "media" { self.shared.now.lock().unwrap().media.to_string() } else { name };
        match event["event"].as_str().unwrap_or("") {
            "willAppear" => {
                let dial = payload["controller"] == "Encoder";
                self.spots.insert(context, Spot { name, dial, shown: String::new(), parts: json!({}) });
                self.shared.refresh();
            }
            "willDisappear" => {
                self.spots.remove(&context);
            }
            "keyDown" if name == "wall.next" => self.turn(1),
            "keyDown" => {
                let _ = self.orders.send(Order::Press { name, context });
            }
            "dialDown" | "touchTap" | "dialRotate" if name == "claude" => *self.shared.asked.lock().unwrap() = Some(Instant::now()),
            "dialDown" => match name.as_str() {
                "volume" => {
                    let _ = self.turns.send(Turn::Mute);
                }
                _ => {
                    let _ = self.orders.send(Order::Press { name: held(name), context });
                }
            },
            "touchTap" => {
                let _ = match name.as_str() {
                    "volume" => self.turns.send(Turn::Mute).is_ok(),
                    _ => self.orders.send(Order::Press { name: held(name), context }).is_ok(),
                };
            }
            "dialRotate" => {
                let ticks = payload["ticks"].as_i64().unwrap_or(0);
                if ticks == 0 {
                    return;
                }
                let name = held(name);
                match name.as_str() {
                    "volume" => {
                        let _ = self.turns.send(Turn::Volume(ticks));
                    }
                    "video" => {
                        *self.shared.turned.lock().unwrap() = Some(Instant::now());
                        let _ = self.turns.send(Turn::Video(ticks));
                    }
                    "music" => {
                        let _ = self.orders.send(Order::Skip { ticks, context });
                    }
                    _ => {
                        // Nova's microphone: a turn switches it once, however many steps the turn has.
                        let turning = self.spun.is_some_and(|at| at.elapsed() < SPIN);
                        self.spun = Some(Instant::now());
                        if !turning {
                            let _ = self.orders.send(Order::Press { name, context });
                        }
                    }
                }
            }
            _ => {}
        }
    }

    /// Pick the view so many steps on; follow_dial opens it.
    fn turn(&self, ticks: i64) {
        let (view, site) = {
            let now = self.shared.now.lock().unwrap();
            (now.view.clone(), !now.site.is_empty())
        };
        let mut picked = self.shared.picked.lock().unwrap();
        let at = picked.map(|(at, _)| at).or_else(|| VIEWS.iter().position(|v| v.0 == view)).unwrap_or(0);
        *picked = Some((step(at, ticks, site), Instant::now()));
        self.shared.picking.notify_one();
    }

    /// The messages that bring every key and dial up to date; nothing for those that already are.
    fn draw(&mut self) -> Vec<Value> {
        let now = self.shared.now.lock().unwrap().clone();
        let picked = self.shared.picked.lock().unwrap().map(|(at, _)| at);
        let turned = self.shared.turned.lock().unwrap().is_some_and(|at| at.elapsed() < Duration::from_millis(1800));
        let asked = self.shared.asked.lock().unwrap().is_some_and(|at| at.elapsed() < Duration::from_secs(5));
        let mut out = Vec::new();
        for (context, spot) in &mut self.spots {
            if spot.dial {
                let feedback = strip(&spot.name, &now, if spot.name == "claude" { asked } else { turned });
                // Only the parts that changed: a cover is not sent again with each second of its song.
                let changed: serde_json::Map<String, Value> =
                    feedback.as_object().into_iter().flatten().filter(|(part, value)| spot.parts[*part] != **value).map(|(part, value)| (part.clone(), value.clone())).collect();
                if !changed.is_empty() {
                    out.push(json!({"event": "setFeedback", "context": context, "payload": changed}));
                    spot.parts = feedback;
                }
            } else if let Some(drawn) = gauges(&spot.name, &now) {
                if spot.shown != drawn {
                    let image = format!("data:image/svg+xml;base64,{}", base64(drawn.as_bytes()));
                    out.push(json!({"event": "setImage", "context": context, "payload": {"image": image, "target": 0}}));
                    spot.shown = drawn;
                }
            } else {
                let picture = picture(&spot.name, &now, picked);
                if spot.shown != picture {
                    if let Ok(png) = std::fs::read(self.shared.images.join(format!("{picture}.png"))) {
                        let image = format!("data:image/png;base64,{}", base64(&png));
                        out.push(json!({"event": "setImage", "context": context, "payload": {"image": image, "target": 0}}));
                    }
                    spot.shown = picture;
                }
            }
        }
        out
    }
}

/// The view so many steps on, round the ends. The site is passed over while the wall has none.
fn step(at: usize, ticks: i64, site: bool) -> usize {
    let on = |at: usize| (at as i64 + ticks.signum()).rem_euclid(VIEWS.len() as i64) as usize;
    (0..ticks.abs()).fold(at, |at, _| {
        let next = on(at);
        if VIEWS[next].0 == "site" && !site { on(next) } else { next }
    })
}

fn quiet(error: &tungstenite::Error) -> bool {
    matches!(error, tungstenite::Error::Io(e) if matches!(e.kind(), std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut))
}

fn serve(socket: &mut WebSocket<TcpStream>, deck: &mut Deck, out: Receiver<Value>) -> Result<(), tungstenite::Error> {
    loop {
        match socket.read() {
            Ok(Message::Text(text)) => {
                if let Ok(event) = serde_json::from_str::<Value>(text.as_str()) {
                    deck.event(&event);
                }
            }
            Ok(Message::Close(_)) => return Ok(()),
            Ok(_) => {}
            Err(error) if quiet(&error) => {}
            Err(error) => return Err(error),
        }
        for message in out.try_iter().chain(deck.draw()) {
            socket.send(Message::text(message.to_string()))?;
        }
    }
}

fn main() {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let option = |name: &str| arguments.iter().position(|a| a == name).and_then(|at| arguments.get(at + 1)).cloned();
    let home = std::env::current_exe().ok().and_then(|exe| exe.parent().map(Path::to_path_buf)).unwrap_or_default();
    // The plugin runs from the Stream Deck app's folder; stream-deck\install.ps1 wrote down where Pepsi is.
    let base = std::fs::read_to_string(home.join("pepsi-dir.txt")).map(|text| PathBuf::from(text.trim())).unwrap_or_else(|_| pepsi::base_dir());
    let shared = Arc::new(Shared {
        images: home.join("img"),
        base,
        now: Mutex::default(),
        stale: Default::default(),
        picked: Mutex::default(),
        picking: Condvar::new(),
        opened: Mutex::default(),
        sung: Mutex::default(),
        switched: Mutex::default(),
        turned: Mutex::default(),
        asked: Mutex::default(),
    });
    if arguments.iter().any(|a| a == "--probe") {
        attach_parent_console();
        unsafe {
            let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
        }
        look(&shared);
        shared.now.lock().unwrap().mic = nova::mic(Duration::from_secs(10)).ok().flatten();
        let _ = mix(&shared, None);
        println!("{:#?}", shared.now.lock().unwrap());
        return;
    }
    log_panics(shared.base.join("stream-deck.log"), true);
    let (Some(port), Some(uuid), Some(register)) = (option("-port"), option("-pluginUUID"), option("-registerEvent")) else {
        return; // not started by the Stream Deck app
    };
    let (send_out, out) = mpsc::channel();
    let (orders, take_orders) = mpsc::channel();
    let (turns, take_turns) = mpsc::channel();
    {
        let shared = shared.clone();
        thread::spawn(move || work(shared, take_orders, send_out));
    }
    {
        let shared = shared.clone();
        thread::spawn(move || volume(shared, take_turns));
    }
    {
        let shared = shared.clone();
        thread::spawn(move || watch_mic(&shared));
    }
    {
        let shared = shared.clone();
        thread::spawn(move || follow_mic(&shared));
    }
    {
        let shared = shared.clone();
        thread::spawn(move || watch_song(&shared));
    }
    {
        let shared = shared.clone();
        thread::spawn(move || watch_hardware(&shared));
    }
    {
        let shared = shared.clone();
        thread::spawn(move || follow_dial(&shared));
    }
    {
        let shared = shared.clone();
        thread::spawn(move || loop {
            look(&shared);
            let stale = shared.stale.0.lock().unwrap();
            let (mut stale, _) = shared.stale.1.wait_timeout_while(stale, Duration::from_secs(1), |stale| !*stale).unwrap();
            *stale = false;
        });
    }
    let failed = |why: String| shared.log(&format!("Stream Deck link: {why}"));
    let stream = match TcpStream::connect(format!("127.0.0.1:{port}")) {
        Ok(stream) => stream,
        Err(error) => return failed(error.to_string()),
    };
    let _ = stream.set_nodelay(true);
    let mut socket = match tungstenite::client(format!("ws://127.0.0.1:{port}/"), stream) {
        Ok((socket, _)) => socket,
        Err(error) => return failed(error.to_string()),
    };
    let _ = socket.get_ref().set_read_timeout(Some(Duration::from_millis(40)));
    if let Err(error) = socket.send(Message::text(json!({"event": register, "uuid": uuid}).to_string())) {
        return failed(error.to_string());
    }
    shared.log("started");
    pepsi::release_startup_memory();
    let mut deck = Deck { shared: shared.clone(), spots: HashMap::new(), orders, turns, spun: None };
    if let Err(error) = serve(&mut socket, &mut deck, out) {
        failed(error.to_string());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A tap on the touch strip does what pressing its dial does: the song and the video play or pause, Nova's
    /// microphone switches. So does turning hers, once per turn.
    #[test]
    fn a_tap_is_a_press_of_its_dial() {
        let shared = Arc::new(Shared {
            base: PathBuf::new(),
            images: PathBuf::new(),
            now: Mutex::default(),
            stale: Default::default(),
            picked: Mutex::default(),
            picking: Condvar::new(),
            opened: Mutex::default(),
            sung: Mutex::default(),
            switched: Mutex::default(),
            turned: Mutex::default(),
            asked: Mutex::default(),
        });
        let (orders, taken) = mpsc::channel();
        let (turns, _kept) = mpsc::channel();
        shared.now.lock().unwrap().media = "video";
        let mut deck = Deck { shared, spots: HashMap::new(), orders, turns, spun: None };
        let mut send = |dial: &str, event: &str| {
            deck.event(&json!({"event": event, "action": format!("{PREFIX}{dial}"), "context": "c", "payload": {"ticks": 1}}));
            taken.try_recv().ok().and_then(|order| match order {
                Order::Press { name, .. } => Some(name),
                _ => None,
            })
        };
        for (dial, does) in [("media", "video"), ("nova", "nova")] {
            for event in ["touchTap", "dialDown"] {
                assert_eq!(send(dial, event).as_deref(), Some(does));
            }
        }
        assert_eq!(send("nova", "dialRotate").as_deref(), Some("nova"));
        assert_eq!(send("nova", "dialRotate"), None); // the same turn goes on
        thread::sleep(SPIN + Duration::from_millis(30));
        assert_eq!(send("nova", "dialRotate").as_deref(), Some("nova"));
    }

    #[test]
    fn pictures_follow_the_panels() {
        let mut now = Now { wall: true, view: "obs".into(), dock: "T3 Code".into(), ..Default::default() };
        now.covers = covers("Hide dock (Messenger Dock): covered\r\nHide all (every monitor): visible\r\n");
        assert_eq!(picture("wall.obs", &now, None), "wall.obs-on");
        assert_eq!(picture("wall.nova", &now, None), "wall.nova");
        assert_eq!(picture("dock.t3", &now, None), "dock.t3-on");
        assert_eq!(picture("dock.discord", &now, None), "dock.discord");
        assert_eq!(picture("dock.next", &now, None), "next.dock.t3");
        now.dock = "Discord - HBG".into();
        assert_eq!(picture("dock.next", &now, None), "next.dock.discord");
        now.dock.clear();
        assert_eq!(picture("dock.next", &now, None), "dock.next");
        assert_eq!(picture("hide.dock", &now, None), "hide.dock-on");
        assert_eq!(picture("hide.all", &now, None), "hide.all");
        assert_eq!(picture("dock.flip", &now, None), "dock.t3");
        now.dock = "T3 Code".into();
        assert_eq!(picture("dock.flip", &now, None), "dock.discord"); // nothing seen before it yet
        now.dock_before = "relays".into();
        assert_eq!(picture("dock.flip", &now, None), "dock.relays");
        now.obs_live = true;
        assert_eq!(picture("wall.obs", &now, None), "wall.obs-live");
        assert_eq!(picture("wall.next", &now, None), "next.obs-live");
        assert_eq!(picture("wall.next", &now, Some(2)), "next.status");
        assert_eq!(picture("wall.full", &now, None), "wall.full");
        now.full = true;
        assert_eq!(picture("wall.full", &now, None), "wall.full-on");
        assert_eq!(picture("nova.mic", &now, None), "nova.mic");
        now.mic = Some(true);
        assert_eq!(picture("nova.mic", &now, None), "nova.mic-on");
        now.wall = false;
        assert_eq!(picture("wall.next", &now, None), "wall.next");
    }

    #[test]
    fn a_turn_stays_in_range_and_on_even_steps() {
        assert_eq!(turned_to(37, 1), 38);
        assert_eq!(turned_to(99, 3), 100);
        assert_eq!(turned_to(3, -9), 0);
    }

    #[test]
    fn the_view_dial_goes_round() {
        assert_eq!(step(0, -1, true), VIEWS.len() - 1);
        assert_eq!(step(VIEWS.len() - 1, 1, true), 0);
        assert_eq!(step(VIEWS.len() - 1, 3, true), 2); // a fast turn comes as several ticks at once
        let site = VIEWS.iter().position(|view| view.0 == "site").unwrap();
        assert_eq!(step(site - 1, 1, true), site);
        assert_eq!(step(site - 1, 1, false), site + 1);
        assert_eq!(step(site + 1, -1, false), site - 1);
    }

    #[test]
    fn newsmap_is_found_in_the_layout() {
        let layout = json!({"windows": [{"exe": r"C:\a\Other.exe"}, {"title": "NewsMap", "exe": r"C:\b\NewsMap.exe"}]});
        assert_eq!(find_program(&layout, "newsmap.exe").as_deref(), Some(r"C:\b\NewsMap.exe"));
        assert_eq!(find_program(&json!([]), "newsmap.exe"), None);
    }

    #[test]
    fn a_long_title_breaks_between_words() {
        assert_eq!(two_lines("Aerodynamic", 7.0), ("Aerodynamic".into(), None));
        assert_eq!(two_lines("Harder, Better, Faster, Stronger", 7.0), ("Harder, Better,".into(), Some("Faster, Stronger".into())));
        let (one, two) = two_lines("夜に駆ける夜に駆ける", 7.0);
        assert_eq!(one + &two.unwrap(), "夜に駆ける夜に駆ける"); // no spaces: broken between letters
    }

    #[test]
    fn the_media_dial_goes_to_what_plays() {
        let song = |playing: bool| json!({"open": true, "playing": playing, "title": "One", "artist": "Band", "time": 50, "length": 200});
        let mut now = Now::default();
        now.choose();
        assert_eq!(strip("media", &now, false)["second"]["value"], "Tap to open");
        now.sing(&json!({"open": true, "playing": false, "title": "One", "artist": "Band", "time": 50, "length": 200, "cover": "data:x"}));
        now.sing(&song(false)); // the look has no cover
        let shown = strip("media", &now, false);
        assert_eq!((&shown["cover"], &shown["paused"]["enabled"], &shown["bar"]["value"]), (&json!("data:x"), &json!(true), &json!(25)));
        assert_eq!(shown["third"]["value"], "0:50 / 3:20");
        now.sing(&song(true));
        (now.video, now.video_title, now.video_time, now.video_length) = (true, "Clip".into(), 60.0, 120.0);
        now.choose();
        assert_eq!(strip("media", &now, false)["second"]["value"], "1:00 / 2:00"); // both play: the video
        now.sing(&song(false));
        now.video_paused = true;
        now.choose();
        assert_eq!(now.media, "video"); // paused, it stays
        now.video_volume = Some((40, false));
        assert_eq!(strip("media", &now, true)["second"]["value"], "Volume 40%");
        now.sing(&song(true));
        assert_eq!(now.media, "music"); // a song started meanwhile
        now.sing(&song(false));
        assert_eq!(now.media, "music");
        now.music_open = false;
        now.choose();
        assert_eq!(now.media, "video");
    }

    #[test]
    fn the_panels_key_hides_one_more_each_press() {
        let mut now = Now::default();
        for (dock, market, shown) in [(false, false, "hide.panels"), (true, false, "hide.panels-wall"), (true, true, "hide.panels-show"), (false, true, "hide.panels-dock")] {
            now.covers = vec![dock, false, market, false];
            assert_eq!(picture("hide.panels", &now, None), shown);
        }
    }

    #[test]
    fn the_usage_keys_and_claudes_dial_show_their_figures() {
        let mut now = Now { load: (41, None), memory: (97, Some(60)), ..Default::default() };
        let load = gauges("sys.load", &now).unwrap();
        assert!(load.contains(">41%<") && load.contains(">--<"));
        assert!(gauges("sys.memory", &now).unwrap().contains("#c4473a"));
        assert!(gauges("news", &now).is_none());
        assert_eq!(limits(&now, false)["left1"]["value"], "No word");
        now.claude = vec![Limit { name: "Week".into(), left: 28, resets: "Sun 3 PM".into() }];
        now.claude_fresh = true;
        assert_eq!(limits(&now, false)["left1"], json!({"value": "28% left", "color": "#d9a657"}));
        assert_eq!(limits(&now, true)["left1"]["value"], "Sun 3 PM");
        assert_eq!(limits(&now, false)["bar2"]["enabled"], false);
    }

    #[test]
    fn base64_pads() {
        assert_eq!(base64(b"Man"), "TWFu");
        assert_eq!(base64(b"Ma"), "TWE=");
        assert_eq!(base64(b"M"), "TQ==");
    }

    #[test]
    fn times_read_as_a_clock() {
        assert_eq!(clock(65.4), "1:05");
        assert_eq!(clock(3725.0), "1:02:05");
    }
}
