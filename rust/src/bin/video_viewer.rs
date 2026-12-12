//! A bare window that plays the video a browser tab hands over, so the browser does not have to.
//!
//! The Fill Browser Video add-on sends the stream's address (and where the page had got to) to this
//! helper over a local connection when a player's fullscreen button is pressed. The video then plays here
//! through mpv's playback library, in the slot `video-viewer.json` names, and the page's own copy is
//! paused. Esc, q, mpv's fullscreen button or a double-click hands the video back; the add-on is told how
//! far it got. Nothing is loaded until the first video, and the player is let go when the video is closed,
//! so the helper costs next to nothing while it waits.
//!
//! --test          no one-copy rule, log to the console
//! --port N        listen on another port
//! --bounds l,t,r,b  another place for the window (physical pixels)
//! --mpv-log FILE  have mpv write its own log
#![windows_subsystem = "windows"]

use std::ffi::{c_char, c_double, c_int, c_void, CStr, CString};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicIsize, AtomicU8, Ordering};
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::{Arc, Condvar, Mutex, OnceLock};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use pepsi::{attach_parent_console, base_dir, log_line, log_panics, mutex, single_instance, wide};
use serde_json::{json, Value};
use windows::core::{PCSTR, PCWSTR};
use windows::Win32::Foundation::{HWND, LPARAM, LRESULT, WPARAM};
use windows::Win32::Graphics::Gdi::{GetStockObject, BLACK_BRUSH, HBRUSH};
use windows::Win32::System::LibraryLoader::{GetModuleHandleW, GetProcAddress, LoadLibraryExW, LOAD_WITH_ALTERED_SEARCH_PATH};
use windows::Win32::UI::HiDpi::{SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    GetKeyState, ReleaseCapture, SetCapture, SetFocus, TrackMouseEvent, TME_LEAVE, TRACKMOUSEEVENT,
};
use windows::Win32::UI::WindowsAndMessaging::*;

const PORT: u16 = 8798; // deskkit/registry.py PORTS['video_viewer']
const TITLE: &str = "Video Viewer"; // deskkit/registry.py TITLES['video_viewer']
const WALL_PORT: u16 = 8792; // market_wall.py (deskkit/registry.py PORTS['market_wall']): its music window
const CLASS: &str = "PepsiVideoViewer";
const POLL: Duration = Duration::from_secs(25);
const SHOW: u32 = WM_APP + 1;
const HIDE: u32 = WM_APP + 2;
/// With "hide_idle": put the window away once nothing is playing (the player stays ready behind it).
const IDLE: u32 = WM_APP + 3;
const MOUSE_LEFT_WINDOW: u32 = 0x02A3; // WM_MOUSELEAVE

static LOG: OnceLock<Option<PathBuf>> = OnceLock::new();

fn log(text: &str) {
    match LOG.get().and_then(|path| path.as_ref()) {
        Some(path) => log_line(path, text),
        None => println!("{}", text.trim_end()),
    }
}

// ---- mpv's library, found and loaded on the first video ----

type Handle = *mut c_void;

#[repr(C)]
struct Event {
    id: c_int,
    error: c_int,
    userdata: u64,
    data: *mut c_void,
}
#[repr(C)]
struct PropertyEvent {
    name: *const c_char,
    format: c_int,
    data: *mut c_void,
}
#[repr(C)]
struct EndFile {
    reason: c_int,
    error: c_int,
}
#[repr(C)]
struct LogMessage {
    prefix: *const c_char,
    level: *const c_char,
    text: *const c_char,
}

const EVENT_SHUTDOWN: c_int = 1;
const EVENT_LOG: c_int = 2;
const EVENT_END_FILE: c_int = 7;
const EVENT_FILE_LOADED: c_int = 8;
const EVENT_PLAYBACK_RESTART: c_int = 21;
const EVENT_PROPERTY: c_int = 22;
const FORMAT_FLAG: c_int = 3;
const FORMAT_DOUBLE: c_int = 5;
const END_ERROR: c_int = 4;
// What each watched property is numbered as.
const P_TIME: u64 = 1;
const P_DURATION: u64 = 2;
const P_PAUSE: u64 = 3;
const P_EOF: u64 = 4;
const P_FULLSCREEN: u64 = 5;
const P_IDLE: u64 = 6;

struct Mpv {
    create: unsafe extern "C" fn() -> Handle,
    initialize: unsafe extern "C" fn(Handle) -> c_int,
    set_option_string: unsafe extern "C" fn(Handle, *const c_char, *const c_char) -> c_int,
    set_property_string: unsafe extern "C" fn(Handle, *const c_char, *const c_char) -> c_int,
    command: unsafe extern "C" fn(Handle, *const *const c_char) -> c_int,
    observe_property: unsafe extern "C" fn(Handle, u64, *const c_char, c_int) -> c_int,
    request_log_messages: unsafe extern "C" fn(Handle, *const c_char) -> c_int,
    wait_event: unsafe extern "C" fn(Handle, c_double) -> *mut Event,
    terminate_destroy: unsafe extern "C" fn(Handle),
    error_string: unsafe extern "C" fn(c_int) -> *const c_char,
}

fn c(text: &str) -> CString {
    CString::new(text.replace('\0', "")).unwrap_or_default()
}

impl Mpv {
    fn load(folders: &[PathBuf]) -> Result<Mpv, String> {
        let path = folders
            .iter()
            .map(|folder| folder.join("libmpv-2.dll"))
            .find(|path| path.is_file())
            .ok_or("The mpv library (libmpv-2.dll) is missing. Run tools\\get_mpv.ps1.")?;
        unsafe {
            let name = wide(&path.to_string_lossy());
            let module = LoadLibraryExW(PCWSTR(name.as_ptr()), None, LOAD_WITH_ALTERED_SEARCH_PATH)
                .map_err(|error| format!("Could not load {}: {error}", path.display()))?;
            macro_rules! function {
                ($name:literal) => {
                    std::mem::transmute(
                        GetProcAddress(module, PCSTR(concat!($name, "\0").as_ptr()))
                            .ok_or(concat!("The mpv library has no ", $name, "."))?,
                    )
                };
            }
            Ok(Mpv {
                create: function!("mpv_create"),
                initialize: function!("mpv_initialize"),
                set_option_string: function!("mpv_set_option_string"),
                set_property_string: function!("mpv_set_property_string"),
                command: function!("mpv_command"),
                observe_property: function!("mpv_observe_property"),
                request_log_messages: function!("mpv_request_log_messages"),
                wait_event: function!("mpv_wait_event"),
                terminate_destroy: function!("mpv_terminate_destroy"),
                error_string: function!("mpv_error_string"),
            })
        }
    }

    fn error(&self, code: c_int) -> String {
        unsafe { CStr::from_ptr((self.error_string)(code)).to_string_lossy().into_owned() }
    }

    fn option(&self, handle: Handle, name: &str, value: &str) -> c_int {
        unsafe { (self.set_option_string)(handle, c(name).as_ptr(), c(value).as_ptr()) }
    }

    fn set(&self, handle: Handle, name: &str, value: &str) -> c_int {
        unsafe { (self.set_property_string)(handle, c(name).as_ptr(), c(value).as_ptr()) }
    }

    fn run(&self, handle: Handle, arguments: &[&str]) -> c_int {
        let owned: Vec<CString> = arguments.iter().map(|argument| c(argument)).collect();
        let mut pointers: Vec<*const c_char> = owned.iter().map(|argument| argument.as_ptr()).collect();
        pointers.push(std::ptr::null());
        unsafe { (self.command)(handle, pointers.as_ptr()) }
    }
}

/// How the control bar is set up: a web player's layout, with only the buttons that mean something here.
const SKIN: &[(&str, &str)] = &[
    ("layout", "compact"),
    ("icon_theme", "material"),
    ("icon_style", "filled"),
    ("window_top_bar", "no"),
    ("idlescreen", "no"),
    ("osc_on_start", "no"),
    ("hidetimeout", "2500"),
    // As on a web player: moving the mouse anywhere over the picture brings the controls up, and they
    // fade after the timeout (the skin's default only reacts in the bottom quarter and hides at once above it).
    ("deadzonesize", "0"),
    ("deadzone_hide", "timeout"),
    ("showonpause", "yes"),
    ("keeponpause", "bottombar"),
    ("seekbar_height", "medium"),
    ("seekbarbg_color", "#FFFFFF"),
    ("seekbar_cache_color", "#FFFFFF"),
    ("hover_effect", "size"),
    ("hover_effect_color", "#FFFFFF"),
    ("volumebar_match_seek_color", "no"),
    ("ontop_button", "no"),
    ("screenshot_button", "no"),
    ("download_button", "no"),
    // Its button opens the viewer's settings menu (speed, subtitles, audio) instead; see MENU.
    ("playlist_button", "yes"),
    ("playlist_mbtn_left_command", "script-message-to viewer_menu toggle"),
    ("playlist_mbtn_right_command", "script-message-to viewer_menu toggle"),
    ("subtitles_button", "no"),
    ("audio_tracks_button", "no"),
    ("speed_button", "no"),
    // The wheel changes the volume without mpv's own bar in the middle; the skin's slider shows it.
    ("vol_ctrl_wheel_up_command", "no-osd add volume 5"),
    ("vol_ctrl_wheel_down_command", "no-osd add volume -5"),
    ("volumebar_wheel_up_command", "no-osd add volume 5"),
    ("volumebar_wheel_down_command", "no-osd add volume -5"),
    ("info_button", "no"),
    ("loop_button", "no"),
    ("track_nextprev_buttons", "no"),
    ("zoom_control", "no"),
    ("jump_buttons", "no"),
    ("show_chapter_title", "no"),
    ("tooltip_hints", "no"),
];
/// The settings menu behind the bar's ⋮ button, written next to the skin when the player starts.
const MENU: &str = include_str!("video_viewer_menu.lua");

/// ModernZ draws its playlist button with a playlist icon; the viewer uses that button for its
/// menu, so a copy of the skin with the ⋮ icon is loaded instead. None if the skin has changed.
fn menu_skin(folder: &std::path::Path) -> Option<PathBuf> {
    let source = std::fs::read_to_string(folder.join("modernz.lua")).ok()?;
    let from = "ne = new_element(\"playlist\", \"button\")";
    let start = source.find(from)?;
    let content = source[start..].find("ne.content = icons.playlist")? + start;
    let mut patched = source.clone();
    patched.replace_range(content..content + "ne.content = icons.playlist".len(), "ne.content = icons.menu");
    let copy = folder.join("viewer");
    std::fs::create_dir_all(&copy).ok()?;
    write_if_changed(&copy.join("modernz.lua"), &patched)?;
    Some(copy.join("modernz.lua"))
}

fn write_if_changed(path: &std::path::Path, text: &str) -> Option<()> {
    if std::fs::read_to_string(path).ok().as_deref() != Some(text) {
        std::fs::write(path, text).ok()?;
    }
    Some(())
}

/// The play / pause mark in the middle of the picture: shown for a moment, then gone.
const INDICATOR: [(&str, &str); 6] = [
    ("indicator_stay", "no"),
    ("indicator_timeout", "0.5"),
    ("flash_play_icon", "yes"),
    ("flash_icon_timeout", "0.4"),
    ("icon_opacity", "55"),
    ("themed_icons", "no"),
];

// ---- YouTube and Twitch, worked out before the fullscreen press ----
//
// mpv asks yt-dlp for a YouTube or Twitch stream when the video is loaded, which takes five seconds or
// more (yt-dlp unpacks itself, then reads the page and its player). The add-on asks for that here as soon
// as such a video plays in a tab (/prepare), so a press only has the stream itself to open.

/// A page's stream as yt-dlp gave it: what mpv opens, and the headers its servers expect.
#[derive(Clone)]
struct Resolved {
    url: String,
    user_agent: String,
    headers: Vec<String>,
    /// YouTube refuses its addresses (403) until a few seconds after yt-dlp has them (its "available_at").
    available: Option<SystemTime>,
    /// Meanwhile: its HLS streams, which it serves at once (the same picture height or less).
    quick: Option<String>,
}

impl Resolved {
    /// How long until YouTube serves the addresses.
    fn wait(&self) -> Duration {
        self.available.and_then(|at| at.duration_since(SystemTime::now()).ok()).unwrap_or_default()
    }
    /// What to open now, and how long to wait first.
    fn now(&self) -> (&str, Duration) {
        match (self.wait(), &self.quick) {
            (wait, Some(quick)) if !wait.is_zero() => (quick, Duration::ZERO),
            (wait, _) => (&self.url, wait),
        }
    }
}

enum Prep {
    Working(Instant),
    Done(Resolved, Instant, bool), // when, live
    Failed(Instant),
}

/// How long a worked-out stream is used for: its addresses last hours, a live stream's token minutes.
const PREPARED_FOR: Duration = Duration::from_secs(20 * 60);
const PREPARED_LIVE_FOR: Duration = Duration::from_secs(5 * 60);
/// yt-dlp is not asked again for a page it could not work out for this long (the press still tries).
const FAILED_FOR: Duration = Duration::from_secs(60);
/// The longest one yt-dlp run is waited for.
const PREPARE_LIMIT: Duration = Duration::from_secs(20);
/// At most this many yt-dlp runs at once (Shorts start a video at every scroll).
const PREPARE_AT_ONCE: usize = 3;

impl Prep {
    fn usable(&self) -> bool {
        match self {
            Prep::Working(since) => since.elapsed() < PREPARE_LIMIT,
            Prep::Done(_, at, live) => at.elapsed() < if *live { PREPARED_LIVE_FOR } else { PREPARED_FOR },
            Prep::Failed(at) => at.elapsed() < FAILED_FOR,
        }
    }
    fn name(&self) -> &'static str {
        match self {
            Prep::Working(_) => "working",
            Prep::Done(..) => "ready",
            Prep::Failed(_) => "failed",
        }
    }
}

/// mpv's EDL quoting: the text with its length in bytes in front.
fn edl(text: &str) -> String {
    format!("%{}%{}", text.len(), text)
}

fn available_at(format: &Value) -> Option<SystemTime> {
    let at = format.get("available_at").and_then(Value::as_f64).filter(|at| at.is_finite() && *at > 0.0)?;
    Some(UNIX_EPOCH + Duration::from_secs_f64(at))
}

/// One address for mpv out of yt-dlp's formats: picture and sound apart are joined into one, as mpv's
/// own hook does. None when one is something only that hook can open (a stream in fragments).
fn joined(formats: &[&Value]) -> Option<String> {
    let mut urls = Vec::new();
    for format in formats {
        let url = format.get("url").and_then(Value::as_str).filter(|url| web(url))?;
        let protocol = format.get("protocol").and_then(Value::as_str).unwrap_or("https");
        if !matches!(protocol, "https" | "http" | "m3u8" | "m3u8_native") || format.get("fragments").is_some() {
            return None;
        }
        urls.push(url.to_string());
    }
    match urls.len() {
        0 => None,
        1 => urls.pop(),
        _ => {
            let parts: Vec<String> = urls.iter().map(|url| format!("!no_clip;!no_chapters;{}", edl(url))).collect();
            Some(format!("edl://{};", parts.join(";!new_stream;")))
        }
    }
}

/// YouTube's HLS picture (the tallest up to max_height) and HLS sound, served without its wait.
fn quick_formats(info: &Value, max_height: u64, before: SystemTime) -> Option<String> {
    let formats = info.get("formats").and_then(Value::as_array)?;
    let ready = |format: &&Value| {
        format.get("protocol").and_then(Value::as_str).is_some_and(|protocol| protocol.starts_with("m3u8"))
            && available_at(format).is_none_or(|at| at <= before)
    };
    let number = |format: &Value, key: &str| format.get(key).and_then(Value::as_f64).unwrap_or(0.0);
    let has = |format: &Value, key: &str| format.get(key).and_then(Value::as_str).is_some_and(|codec| codec != "none");
    let picture = formats
        .iter()
        .filter(ready)
        .filter(|format| has(format, "vcodec") && number(format, "height") <= max_height as f64)
        .max_by(|a, b| (number(a, "height"), number(a, "tbr")).partial_cmp(&(number(b, "height"), number(b, "tbr"))).unwrap_or(std::cmp::Ordering::Equal))?;
    if has(picture, "acodec") {
        return joined(&[picture]);
    }
    let sound = formats
        .iter()
        .filter(ready)
        .filter(|format| !has(format, "vcodec"))
        .max_by(|a, b| number(a, "tbr").partial_cmp(&number(b, "tbr")).unwrap_or(std::cmp::Ordering::Equal))?;
    joined(&[picture, sound])
}

/// What yt-dlp's JSON says to open. None when it is something only mpv's own hook can play.
fn resolved_from(info: &Value, max_height: u64) -> Option<(Resolved, bool)> {
    let formats: Vec<&Value> = match info.get("requested_formats").and_then(Value::as_array) {
        Some(formats) if !formats.is_empty() => formats.iter().collect(),
        _ => vec![info],
    };
    let url = joined(&formats)?;
    let available = formats.iter().filter_map(|format| available_at(format)).max();
    // Worked out a moment before a press, the main streams are not served yet: HLS meanwhile.
    let quick = match available {
        Some(at) => quick_formats(info, max_height, at - Duration::from_secs(2)),
        None => None,
    };
    let mut user_agent = String::new();
    let mut headers = Vec::new();
    if let Some(sent) = formats[0].get("http_headers").and_then(Value::as_object) {
        for (name, value) in sent {
            let Some(value) = value.as_str().filter(|value| !value.contains(['\r', '\n'])) else { continue };
            if name.eq_ignore_ascii_case("user-agent") {
                user_agent = value.to_string();
            } else if ["Cookie", "Referer", "X-Forwarded-For"].iter().any(|kept| name.eq_ignore_ascii_case(kept)) && !value.contains(',') {
                // The same ones mpv's own hook passes on.
                headers.push(format!("{name}: {value}"));
            }
        }
    }
    let live = info.get("is_live").and_then(Value::as_bool).unwrap_or(false);
    Some((Resolved { url, user_agent, headers, available, quick }, live))
}

/// Start working out a page's stream, unless it is already done or under way. Answers at once.
fn prepare(shared: &Arc<Shared>, body: &Value) -> Value {
    let url = text(body, "url");
    let Some(ytdl) = shared.settings.ytdl.clone().filter(|_| web(&url)) else {
        return json!({"prepared": "no"});
    };
    {
        let mut prepared = shared.prepared.lock().unwrap();
        prepared.retain(|_, prep| prep.usable());
        if let Some(prep) = prepared.get(&url) {
            let wait = match prep {
                Prep::Done(resolved, ..) => resolved.now().1.as_secs_f64(),
                _ => 0.0,
            };
            return json!({"prepared": prep.name(), "wait": wait});
        }
        if prepared.values().filter(|prep| matches!(prep, Prep::Working(_))).count() >= PREPARE_AT_ONCE {
            return json!({"prepared": "busy"});
        }
        prepared.insert(url.clone(), Prep::Working(Instant::now()));
    }
    let (shared, format) = (shared.clone(), ytdl_format(&shared.settings));
    thread::spawn(move || {
        let started = Instant::now();
        let outcome = run_ytdl(&ytdl, &format, &url, shared.settings.max_height);
        let prep = match outcome {
            Ok((resolved, live)) => {
                log(&format!("worked out ahead in {} ms: {}", started.elapsed().as_millis(), url.split('?').next().unwrap_or("")));
                Prep::Done(resolved, Instant::now(), live)
            }
            Err(error) => {
                log(&format!("could not work out ahead ({error}): {url}"));
                Prep::Failed(Instant::now())
            }
        };
        shared.prepared.lock().unwrap().insert(url, prep);
        shared.prepared_changed.notify_all();
    });
    json!({"prepared": "working"})
}

fn ytdl_format(settings: &Settings) -> String {
    format!("bestvideo[height<=?{0}]+bestaudio/best[height<=?{0}]/best", settings.max_height)
}

fn run_ytdl(ytdl: &str, format: &str, url: &str, max_height: u64) -> Result<(Resolved, bool), String> {
    use std::os::windows::process::CommandExt;
    use std::process::{Command, Stdio};
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    let output = Command::new(ytdl)
        .args(["-J", "--no-playlist", "--no-warnings", "-f", format, "--", url])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|error| format!("yt-dlp would not start: {error}"))?;
    if !output.status.success() {
        let error = String::from_utf8_lossy(&output.stderr);
        return Err(error.lines().rev().find(|line| !line.trim().is_empty()).unwrap_or("yt-dlp failed").trim().to_string());
    }
    let info: Value = serde_json::from_slice(&output.stdout).map_err(|_| "yt-dlp's answer was not readable".to_string())?;
    resolved_from(&info, max_height).ok_or_else(|| "a stream only mpv's own hook can open".to_string())
}

/// The worked-out stream for a page, waiting for a run still under way. None means mpv asks yt-dlp itself.
fn take_prepared(shared: &Shared, url: &str) -> Option<Resolved> {
    let mut prepared = shared.prepared.lock().unwrap();
    loop {
        match prepared.get(url) {
            Some(prep) if !prep.usable() => return None,
            Some(Prep::Done(resolved, ..)) => return Some(resolved.clone()),
            Some(Prep::Working(_)) => {
                prepared = shared.prepared_changed.wait_timeout(prepared, Duration::from_millis(250)).unwrap().0;
            }
            _ => return None,
        }
    }
}

/// A buffer mpv never fills: what keeps a held video at its first picture.
const HOLD_WAIT: &str = "100000";
/// The longest a video is held for the page.
const HOLD_LIMIT: Duration = Duration::from_secs(12);

// ---- what is playing ----

/// The player, as the add-on sees it. `version` goes up whenever something it waits on has changed.
#[derive(Clone, Default)]
struct Playing {
    session: u64,
    version: u64,
    status: &'static str, // idle, loading, playing, ended, closed, error
    time: f64,
    duration: f64,
    paused: bool,
    /// The picture is decoded and waiting at `time` (after loading, or after a seek).
    ready: bool,
    /// Loaded but held at its first picture until the page hands over (see `play`).
    held: bool,
    error: String,
    title: String,
}

impl Playing {
    fn json(&self) -> Value {
        json!({
            "session": self.session, "version": self.version, "status": self.status, "time": self.time,
            "duration": self.duration, "paused": self.paused, "ready": self.ready, "held": self.held,
            "error": self.error, "title": self.title,
        })
    }
}

#[derive(Clone)]
struct Subtitle {
    url: String,
    label: String,
    language: String,
    selected: bool,
}

struct Player(Handle);
unsafe impl Send for Player {}

struct Settings {
    bounds: [i32; 4],
    topmost: bool,
    /// Keep the window up (black) and the player ready between videos, so the next one starts at once.
    stay_open: bool,
    /// With stay_open: hide the window between videos instead of leaving it up black, so what is under it
    /// (the Market Wall) shows; the player is still kept ready.
    hide_idle: bool,
    mpv_folders: Vec<PathBuf>,
    mpv_log: Option<String>,
    ytdl: Option<String>,
    max_height: u64,
    accent: String,
    skin: Vec<(String, String)>,
    test: bool,
}

struct Shared {
    settings: Settings,
    mpv: OnceLock<Result<Mpv, String>>,
    /// The running player. Held while it is used, so it cannot be let go half-way through a request.
    player: Mutex<Option<Player>>,
    playing: Mutex<Playing>,
    changed: Condvar,
    subtitles: Mutex<Vec<Subtitle>>,
    /// When the video now loading was asked for, to log how long it took to appear.
    asked: Mutex<Option<Instant>>,
    /// A held video is let go by this time whatever happens, so it cannot sit there for good.
    hold_until: Mutex<Option<Instant>>,
    /// Pages whose stream yt-dlp has worked out (or is working out) ahead of the press, by address.
    prepared: Mutex<HashMap<String, Prep>>,
    prepared_changed: Condvar,
    /// The page to hand mpv's own hook if the worked-out stream now loading will not open.
    fallback: Mutex<Option<String>>,
    window: AtomicIsize,
}

impl Shared {
    fn update(&self, change: impl FnOnce(&mut Playing) -> bool) {
        let mut playing = self.playing.lock().unwrap();
        if change(&mut playing) {
            playing.version += 1;
            self.changed.notify_all();
        }
    }

    fn snapshot(&self) -> Playing {
        self.playing.lock().unwrap().clone()
    }

    fn post(&self, message: u32) {
        let hwnd = HWND(self.window.load(Ordering::Relaxed) as *mut c_void);
        unsafe { let _ = PostMessageW(Some(hwnd), message, WPARAM(0), LPARAM(0)); }
    }

    fn library(&self) -> Result<&Mpv, String> {
        self.mpv.get_or_init(|| Mpv::load(&self.settings.mpv_folders)).as_ref().map_err(Clone::clone)
    }
}

/// Start a player drawing into the window, with its on-screen controls and keys.
fn create(shared: &Arc<Shared>, mpv: &'static Mpv) -> Result<Player, String> {
    let handle = unsafe { (mpv.create)() };
    if handle.is_null() {
        return Err("mpv could not start.".into());
    }
    let window = shared.window.load(Ordering::Relaxed).to_string();
    let mut options = vec![
        ("wid", window.as_str()),
        ("osc", "yes"),
        ("input-default-bindings", "yes"),
        ("input-vo-keyboard", "yes"),
        ("idle", "yes"),
        ("keep-open", "yes"), // stay on the last frame; the add-on decides what comes next
        ("hwdec", "auto-safe"),
        ("ytdl", "yes"),
        ("sub-auto", "no"),
        ("volume-max", "100"), // a page's 100% is the end of the slider, as in a browser
        ("slang", "en,eng,english,en-US"),
        ("demuxer-max-bytes", "96MiB"),
        ("demuxer-max-back-bytes", "24MiB"),
        ("terminal", "no"),
    ];
    // No more picture than the window can show (YouTube would otherwise send 4K).
    let format = ytdl_format(&shared.settings);
    options.push(("ytdl-format", &format));
    let mut script_options: Vec<String> = Vec::new();
    if let Some(path) = &shared.settings.ytdl {
        script_options.push(format!("ytdl_hook-ytdl_path={path}"));
    }
    // The control bar: the ModernZ skin when tools\\get_mpv.ps1 has fetched it (it looks like a web
    // player's), else mpv's own. Only the buttons that mean something in this window are kept.
    let skin = shared.settings.mpv_folders.iter().map(|folder| folder.join("skin")).find(|folder| folder.join("modernz.lua").is_file());
    // Its companion flashes a play or pause mark in the middle of the picture, as web players do.
    let (skin_scripts, skin_fonts) = match &skin {
        Some(folder) => {
            let modernz = menu_skin(folder).unwrap_or_else(|| {
                log("the skin's playlist button was not found; the settings menu has no button");
                folder.join("modernz.lua")
            });
            let mut scripts = modernz.to_string_lossy().into_owned();
            let menu = folder.join("viewer_menu.lua");
            if write_if_changed(&menu, MENU).is_some() {
                scripts = format!("{scripts};{}", menu.to_string_lossy());
            }
            let indicator = folder.join("pause_indicator_lite.lua");
            if indicator.is_file() {
                scripts = format!("{scripts};{}", indicator.to_string_lossy());
            }
            (scripts, folder.to_string_lossy().into_owned())
        }
        None => (String::new(), String::new()),
    };
    if skin.is_some() {
        options.retain(|(name, _)| *name != "osc");
        options.extend([("osc", "no"), ("scripts", skin_scripts.as_str()), ("osd-fonts-dir", skin_fonts.as_str())]);
        let accent = shared.settings.accent.as_str();
        let mut look: Vec<(String, String)> = SKIN.iter().map(|(name, value)| (name.to_string(), value.to_string())).collect();
        for name in ["seekbarfg_color", "seek_handle_color", "seek_handle_border_color", "nibble_color"] {
            look.push((name.to_string(), accent.to_string()));
        }
        // video-viewer.json "skin": {...} changes or adds to these (the names are ModernZ's own).
        for (name, value) in &shared.settings.skin {
            look.retain(|(known, _)| known != name);
            look.push((name.clone(), value.clone()));
        }
        script_options.extend(look.iter().map(|(name, value)| format!("modernz-{name}={value}")));
        script_options.extend(INDICATOR.iter().map(|(name, value)| format!("pause_indicator_lite-{name}={value}")));
    }
    let script_options = script_options.join(",");
    if !script_options.is_empty() {
        options.push(("script-opts", &script_options));
    }
    if let Some(file) = &shared.settings.mpv_log {
        options.push(("log-file", file));
    }
    for (name, value) in options {
        let code = mpv.option(handle, name, value);
        if code < 0 {
            log(&format!("mpv option {name}={value}: {}", mpv.error(code)));
        }
    }
    let code = unsafe { (mpv.initialize)(handle) };
    if code < 0 {
        unsafe { (mpv.terminate_destroy)(handle) };
        return Err(format!("mpv could not start: {}", mpv.error(code)));
    }
    unsafe {
        (mpv.request_log_messages)(handle, c("error").as_ptr());
        (mpv.observe_property)(handle, P_TIME, c("time-pos").as_ptr(), FORMAT_DOUBLE);
        (mpv.observe_property)(handle, P_DURATION, c("duration").as_ptr(), FORMAT_DOUBLE);
        (mpv.observe_property)(handle, P_PAUSE, c("pause").as_ptr(), FORMAT_FLAG);
        (mpv.observe_property)(handle, P_EOF, c("eof-reached").as_ptr(), FORMAT_FLAG);
        (mpv.observe_property)(handle, P_FULLSCREEN, c("fullscreen").as_ptr(), FORMAT_FLAG);
        (mpv.observe_property)(handle, P_IDLE, c("idle-active").as_ptr(), FORMAT_FLAG);
    }
    // Closing the video: the player goes with it, unless it is kept ready for the next one.
    let close = if shared.settings.stay_open { "stop" } else { "quit" };
    mpv.run(handle, &["keybind", "ESC", close]);
    mpv.run(handle, &["keybind", "q", close]);
    // As on a web player: a click on the picture pauses and resumes. A double click is two of those
    // and nothing more (mpv would take it for fullscreen, which here means handing the video back).
    mpv.run(handle, &["keybind", "MBTN_LEFT", "cycle pause"]);
    mpv.run(handle, &["keybind", "MBTN_LEFT_DBL", "ignore"]);
    // The wheel over the picture: volume, shown on the skin's own slider (mpv would put its plain
    // bar in the middle of the picture).
    mpv.run(handle, &["keybind", "WHEEL_UP", "no-osd add volume 5; script-message-to modernz osc-show"]);
    mpv.run(handle, &["keybind", "WHEEL_DOWN", "no-osd add volume -5; script-message-to modernz osc-show"]);
    if shared.settings.stay_open {
        // The picture's surface is made now, not when the first video arrives.
        mpv.set(handle, "force-window", "yes");
    }
    let (shared, player) = (shared.clone(), Player(handle));
    thread::spawn(move || events(shared, mpv, player));
    Ok(Player(handle))
}

/// Follow one player until it shuts down, then let it go and hide the window.
fn events(shared: Arc<Shared>, mpv: &'static Mpv, player: Player) {
    let handle = player.0;
    let mut failed = false;
    loop {
        let event = unsafe { &*(mpv.wait_event)(handle, 1.0) };
        if shared.hold_until.lock().unwrap().is_some_and(|end| Instant::now() > end) {
            let_go(&shared, mpv, handle);
        }
        match event.id {
            EVENT_SHUTDOWN => break,
            EVENT_LOG if !event.data.is_null() => unsafe {
                let message = &*(event.data as *const LogMessage);
                let text = |pointer: *const c_char| if pointer.is_null() { String::new() } else { CStr::from_ptr(pointer).to_string_lossy().into_owned() };
                log(&format!("mpv {}: {}", text(message.prefix), text(message.text)));
            },
            EVENT_FILE_LOADED => {
                *shared.fallback.lock().unwrap() = None;
                let subtitles = std::mem::take(&mut *shared.subtitles.lock().unwrap());
                for subtitle in subtitles {
                    let flag = if subtitle.selected { "select" } else { "auto" };
                    let label = if subtitle.label.is_empty() { subtitle.language.as_str() } else { subtitle.label.as_str() };
                    let mut arguments = vec!["sub-add", subtitle.url.as_str(), flag];
                    if !label.is_empty() {
                        arguments.push(label);
                        if !subtitle.language.is_empty() {
                            arguments.push(subtitle.language.as_str());
                        }
                    }
                    let code = mpv.run(handle, &arguments);
                    if code < 0 {
                        log(&format!("subtitle {} not added: {}", subtitle.url, mpv.error(code)));
                    }
                }
                shared.update(|playing| {
                    playing.status = "playing";
                    true
                });
            }
            EVENT_PLAYBACK_RESTART => {
                shared.update(|playing| {
                    playing.ready = true;
                    true
                });
                if let Some(asked) = shared.asked.lock().unwrap().take() {
                    let held = if shared.snapshot().held { " (held for the page)" } else { "" };
                    log(&format!("picture after {} ms{held}", asked.elapsed().as_millis()));
                }
            }
            EVENT_END_FILE if !event.data.is_null() => {
                let end = unsafe { &*(event.data as *const EndFile) };
                let fallback = if end.reason == END_ERROR { shared.fallback.lock().unwrap().take() } else { None };
                if let Some(page) = fallback {
                    // The worked-out stream would not open (expired, refused): mpv asks yt-dlp itself.
                    log(&format!("the worked-out stream would not open ({}); asking yt-dlp again", mpv.error(end.error)));
                    shared.prepared.lock().unwrap().remove(&page);
                    mpv.run(handle, &["change-list", "http-header-fields", "clr", ""]);
                    mpv.run(handle, &["loadfile", &page, "replace"]);
                } else if end.reason == END_ERROR {
                    let reason = mpv.error(end.error);
                    log(&format!("could not play: {reason}"));
                    failed = !shared.settings.stay_open;
                    shared.update(|playing| {
                        playing.status = "error";
                        playing.error = reason;
                        true
                    });
                    if !shared.settings.stay_open {
                        mpv.run(handle, &["quit"]);
                    }
                    shared.post(IDLE);
                }
            }
            EVENT_PROPERTY if !event.data.is_null() => {
                let property = unsafe { &*(event.data as *const PropertyEvent) };
                if property.data.is_null() {
                    continue;
                }
                let number = || unsafe { *(property.data as *const c_double) };
                let flag = || unsafe { *(property.data as *const c_int) != 0 };
                match (event.userdata, property.format) {
                    (P_TIME, FORMAT_DOUBLE) => shared.playing.lock().unwrap().time = number(),
                    (P_DURATION, FORMAT_DOUBLE) => shared.playing.lock().unwrap().duration = number(),
                    (P_PAUSE, FORMAT_FLAG) => shared.update(|playing| {
                        playing.paused = flag();
                        true
                    }),
                    (P_EOF, FORMAT_FLAG) => {
                        let ended = flag();
                        shared.update(|playing| match (ended, playing.status) {
                            (true, "playing") => {
                                playing.status = "ended";
                                true
                            }
                            (false, "ended") => {
                                playing.status = "playing";
                                true
                            }
                            _ => false,
                        });
                    }
                    // mpv cannot go fullscreen inside this window; its button and a double-click
                    // hand the video back to the page instead.
                    (P_FULLSCREEN, FORMAT_FLAG) if flag() => {
                        mpv.set(handle, "fullscreen", "no");
                        mpv.run(handle, &[if shared.settings.stay_open { "stop" } else { "quit" }]);
                    }
                    // Kept ready between videos: nothing loaded any more means the video was closed.
                    (P_IDLE, FORMAT_FLAG) if flag() => {
                        shared.update(|playing| {
                            if matches!(playing.status, "loading" | "playing" | "ended") {
                                playing.status = "closed";
                                playing.held = false;
                                return true;
                            }
                            false
                        });
                        shared.post(IDLE);
                    }
                    _ => {}
                }
            }
            _ => {}
        }
    }
    {
        let mut current = shared.player.lock().unwrap();
        if current.as_ref().is_some_and(|current| current.0 == handle) {
            *current = None;
        }
        unsafe { (mpv.terminate_destroy)(handle) };
    }
    if !shared.settings.stay_open {
        shared.post(HIDE);
    }
    shared.update(|playing| {
        if !failed {
            playing.status = "closed";
        }
        true
    });
    log("closed");
    // Give back what the player used; the helper is back to waiting.
    pepsi::release_startup_memory();
    if shared.settings.stay_open {
        shared.post(IDLE);
        // Kept ready, but the player went away (its own quit): bring another up.
        thread::spawn(move || warm_up(&shared));
    }
}

fn text(body: &Value, key: &str) -> String {
    body.get(key).and_then(Value::as_str).unwrap_or("").chars().filter(|c| !c.is_control()).collect()
}

fn web(address: &str) -> bool {
    let lower = address.to_ascii_lowercase();
    (lower.starts_with("https://") || lower.starts_with("http://")) && address.len() < 8192
}

/// Play what the add-on sent: {url, title, time, volume, muted, rate, headers{}, subs[]}.
fn play(shared: &Arc<Shared>, body: &Value) -> Result<Value, String> {
    let asked = Instant::now();
    let url = text(body, "url");
    if !web(&url) {
        return Err("Only http and https addresses can be played.".into());
    }
    // 'static: the library stays loaded for the life of the program.
    let mpv: &'static Mpv = unsafe { &*(shared.library()? as *const Mpv) };
    let header = |name: &str| body.get("headers").map(|headers| text(headers, name)).unwrap_or_default();
    // Each one is fetched before the picture shows, so the same file twice, or the page
    // itself (a track with no file of its own), would only hold it up.
    let page = text(body, "page");
    let mut listed = std::collections::HashSet::new();
    let subtitles: Vec<Subtitle> = body
        .get("subs")
        .and_then(Value::as_array)
        .map(|subs| {
            subs.iter()
                .filter(|sub| {
                    let address = text(sub, "url");
                    web(&address) && address.split('#').next() != Some(page.split('#').next().unwrap_or("")) && listed.insert(address)
                })
                .take(40)
                .map(|sub| Subtitle {
                    url: text(sub, "url"),
                    label: text(sub, "label"),
                    language: text(sub, "lang"),
                    selected: sub.get("selected").and_then(Value::as_bool).unwrap_or(false),
                })
                .collect()
        })
        .unwrap_or_default();
    let start = body.get("time").and_then(Value::as_f64).filter(|time| time.is_finite() && *time > 1.0);
    let title = text(body, "title");
    // "hold": load it and stop at the first picture, without sound, until /pause {paused:false}.
    // The page goes on playing meanwhile and hands over when it reaches `time`. mpv's own wait
    // for its buffer does the holding, so nothing on screen says "paused".
    let hold = body.get("hold").and_then(Value::as_bool).unwrap_or(false) && start.is_some();
    // A YouTube or Twitch page already worked out (see `prepare`): its stream is opened directly.
    let ready = take_prepared(shared, &url);
    if let Some(wait) = ready.as_ref().map(|ready| ready.now().1).filter(|wait| !wait.is_zero() && *wait < Duration::from_secs(15)) {
        // Pressed within seconds of yt-dlp's answer: still sooner than asking it again.
        thread::sleep(wait + Duration::from_millis(100));
    }

    let (mut started, mut quick) = (false, false);
    for _ in 0..2 {
        let mut player = shared.player.lock().unwrap();
        if player.is_none() {
            *player = Some(create(shared, mpv)?);
        }
        let handle = player.as_ref().unwrap().0;
        *shared.subtitles.lock().unwrap() = subtitles.clone();
        mpv.set(handle, "start", &start.map(|time| format!("{time:.3}")).unwrap_or_else(|| "none".into()));
        mpv.set(handle, "pause", "no");
        mpv.set(handle, "cache-pause", "yes");
        mpv.set(handle, "cache-pause-initial", if hold { "yes" } else { "no" });
        mpv.set(handle, "cache-pause-wait", if hold { HOLD_WAIT } else { "1" });
        mpv.set(handle, "mute", if body.get("muted").and_then(Value::as_bool).unwrap_or(false) { "yes" } else { "no" });
        if let Some(volume) = body.get("volume").and_then(Value::as_f64).filter(|volume| volume.is_finite()) {
            mpv.set(handle, "volume", &format!("{:.0}", volume.clamp(0.0, 100.0)));
        }
        if let Some(rate) = body.get("rate").and_then(Value::as_f64).filter(|rate| rate.is_finite()) {
            mpv.set(handle, "speed", &format!("{:.2}", rate.clamp(0.25, 4.0)));
        }
        mpv.set(handle, "force-media-title", &title);
        mpv.set(handle, "referrer", &header("Referer"));
        let agent = match &ready {
            Some(ready) if !ready.user_agent.is_empty() => ready.user_agent.clone(),
            _ => header("User-Agent"),
        };
        if !agent.is_empty() {
            mpv.set(handle, "user-agent", &agent);
        }
        mpv.run(handle, &["change-list", "http-header-fields", "clr", ""]);
        let origin = header("Origin");
        if !origin.is_empty() {
            mpv.run(handle, &["change-list", "http-header-fields", "append", &format!("Origin: {origin}")]);
        }
        // The page's sign-in, for sites that serve their videos only to it (never written to the log).
        let cookie = header("Cookie");
        if !cookie.is_empty() && !cookie.contains(['\r', '\n']) {
            mpv.run(handle, &["change-list", "http-header-fields", "append", &format!("Cookie: {cookie}")]);
        }
        for line in ready.iter().flat_map(|ready| ready.headers.iter()) {
            mpv.run(handle, &["change-list", "http-header-fields", "append", line]);
        }
        let open = ready.as_ref().map_or(url.as_str(), |ready| ready.now().0);
        *shared.fallback.lock().unwrap() = ready.as_ref().map(|_| url.clone());
        quick = ready.as_ref().is_some_and(|ready| ready.quick.as_deref() == Some(open));
        if mpv.run(handle, &["loadfile", open, "replace"]) >= 0 {
            started = true;
            break;
        }
        // The player was on its way out (closed a moment ago): wait for it to go and start another.
        drop(player);
        let end = Instant::now() + Duration::from_secs(3);
        while shared.player.lock().unwrap().is_some() && Instant::now() < end {
            thread::sleep(Duration::from_millis(50));
        }
    }
    if !started {
        return Err("The player would not take the video.".into());
    }
    let how = match &ready {
        Some(_) if quick => " (worked out ahead; HLS, as YouTube is not serving the rest yet)",
        Some(_) => " (worked out ahead)",
        None => "",
    };
    log(&format!("play {title:?} at {:.0}s{how}: {}", start.unwrap_or(0.0), url.split('?').next().unwrap_or("")));
    *shared.asked.lock().unwrap() = Some(asked);
    *shared.hold_until.lock().unwrap() = hold.then(|| Instant::now() + HOLD_LIMIT);
    shared.update(|playing| {
        playing.session += 1;
        playing.status = "loading";
        playing.time = start.unwrap_or(0.0);
        playing.duration = 0.0;
        playing.paused = false;
        playing.ready = false;
        playing.held = hold;
        playing.error.clear();
        playing.title = title.clone();
        true
    });
    shared.post(SHOW);
    pause_music();
    Ok(shared.snapshot().json())
}

/// A video is starting: ask the Market Wall's music window to pause its song. The wall takes it only while a
/// song plays, so a stopped player is never started. Done on its own thread; no wall, no matter.
fn pause_music() {
    thread::spawn(|| {
        let asked = (|| -> Option<bool> {
            let address = std::net::SocketAddr::from(([127, 0, 0, 1], WALL_PORT));
            let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(300)).ok()?;
            stream.set_read_timeout(Some(Duration::from_millis(1500))).ok()?;
            let body = r#"{"do":"pause"}"#;
            let request = format!(
                "POST /api/music HTTP/1.1\r\nHost: 127.0.0.1:{WALL_PORT}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            );
            stream.write_all(request.as_bytes()).ok()?;
            let mut answer = String::new();
            let _ = stream.read_to_string(&mut answer);
            Some(answer.starts_with("HTTP/1.0 200") || answer.starts_with("HTTP/1.1 200"))
        })();
        if asked == Some(true) {
            log("paused the wall's music for the video");
        }
    });
}

/// Close the video and report where it had got to.
fn stop(shared: &Shared) -> Value {
    if let (Some(player), Some(Ok(mpv))) = (shared.player.lock().unwrap().as_ref(), shared.mpv.get()) {
        mpv.run(player.0, &[if shared.settings.stay_open { "stop" } else { "quit" }]);
    }
    let end = Instant::now() + Duration::from_secs(3);
    while matches!(shared.snapshot().status, "loading" | "playing" | "ended") && Instant::now() < end {
        thread::sleep(Duration::from_millis(30));
    }
    shared.snapshot().json()
}

/// With "stay_open": put the black window up and get the player going before any video is asked for.
fn warm_up(shared: &Arc<Shared>) {
    if !shared.settings.hide_idle {
        shared.post(SHOW);
    }
    let started = Instant::now();
    let ready = shared.library().map(|mpv| unsafe { &*(mpv as *const Mpv) }).and_then(|mpv: &'static Mpv| {
        let mut player = shared.player.lock().unwrap();
        if player.is_none() {
            *player = Some(create(shared, mpv)?);
        }
        Ok(())
    });
    match ready {
        Ok(()) => log(&format!("player ready in {} ms; the window stays up", started.elapsed().as_millis())),
        Err(error) => log(&format!("could not get the player ready: {error}")),
    }
}

/// Let a held video run (see `play`).
fn let_go(shared: &Shared, mpv: &Mpv, handle: Handle) {
    if shared.hold_until.lock().unwrap().take().is_none() {
        return;
    }
    mpv.set(handle, "cache-pause-initial", "no");
    mpv.set(handle, "cache-pause-wait", "1");
    shared.update(|playing| {
        playing.held = false;
        true
    });
}

/// Move a held video to another moment, and answer once its picture is waiting there.
fn seek(shared: &Shared, body: &Value) -> Value {
    let Some(time) = body.get("time").and_then(Value::as_f64).filter(|time| time.is_finite() && *time >= 0.0) else {
        return shared.snapshot().json();
    };
    if let (Some(player), Some(Ok(mpv))) = (shared.player.lock().unwrap().as_ref(), shared.mpv.get()) {
        shared.update(|playing| {
            playing.ready = false;
            true
        });
        mpv.run(player.0, &["seek", &format!("{time:.3}"), "absolute+exact"]);
    }
    let playing = shared.playing.lock().unwrap();
    let (playing, _) = shared
        .changed
        .wait_timeout_while(playing, Duration::from_secs(4), |playing| !playing.ready && playing.status == "playing")
        .unwrap();
    playing.json()
}

fn pause(shared: &Shared, body: &Value) -> Value {
    if let (Some(player), Some(Ok(mpv))) = (shared.player.lock().unwrap().as_ref(), shared.mpv.get()) {
        let_go(shared, mpv, player.0);
        match body.get("paused").and_then(Value::as_bool) {
            Some(paused) => mpv.set(player.0, "pause", if paused { "yes" } else { "no" }),
            None => mpv.run(player.0, &["cycle", "pause"]),
        };
    }
    shared.snapshot().json()
}

/// Answer once something has changed since `version`, or after a while with things as they are.
fn wait(shared: &Shared, body: &Value) -> Value {
    let seen = body.get("version").and_then(Value::as_u64).unwrap_or(0);
    let playing = shared.playing.lock().unwrap();
    let (playing, _) = shared.changed.wait_timeout_while(playing, POLL, |playing| playing.version == seen).unwrap();
    playing.json()
}

// ---- the add-on's link ----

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
fn connection(stream: TcpStream, shared: &Arc<Shared>) -> std::io::Result<()> {
    stream.set_read_timeout(Some(Duration::from_secs(120)))?;
    let mut out = stream.try_clone()?;
    let mut input = BufReader::new(stream);
    loop {
        let mut line = String::new();
        if input.by_ref().take(8192).read_line(&mut line)? == 0 {
            return Ok(());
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
        // Only a browser extension may put a video up, not web pages.
        if !origin.starts_with("moz-extension://") {
            return reply(&mut out, "403 Forbidden", &json!({}), None, true);
        }
        let origin = Some(origin.as_str());
        if length > 262_144 {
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
        let answer = match path.as_str() {
            "/prepare" => prepare(shared, &body),
            "/play" => play(shared, &body).unwrap_or_else(|error| {
                log(&format!("play refused: {error}"));
                json!({"error": error})
            }),
            "/stop" => stop(shared),
            "/pause" => pause(shared, &body),
            "/seek" => seek(shared, &body),
            "/wait" => wait(shared, &body),
            "/state" => shared.snapshot().json(),
            _ => {
                reply(&mut out, "404 Not Found", &json!({}), origin, close)?;
                if close {
                    return Ok(());
                }
                continue;
            }
        };
        reply(&mut out, "200 OK", &answer, origin, close)?;
        if close {
            return Ok(());
        }
    }
}

// ---- the window ----

static SHARED: OnceLock<Arc<Shared>> = OnceLock::new();
/// What the mouse and keyboard did, in order, on its way to the player (see `input`).
static INPUT: OnceLock<Sender<Vec<String>>> = OnceLock::new();
/// The mouse buttons pressed over the window and not yet let go: 1 left, 2 right, 4 middle.
static BUTTONS_DOWN: AtomicU8 = AtomicU8::new(0);

/// Pass something the mouse or keyboard did on to the player. Queued, never dropped: the window
/// goes straight back to its messages, and `input` delivers it even while the player is busy.
fn tell(_shared: &Shared, arguments: &[&str]) {
    if let Some(queue) = INPUT.get() {
        let _ = queue.send(arguments.iter().map(|argument| argument.to_string()).collect());
    }
}

/// Hands the window's input to the player one command at a time, in order. A press or release that
/// went missing would leave mpv thinking a button is still held, so the next click would do nothing;
/// so this waits for a busy player rather than skipping. Of a run of pointer moves only the last
/// position is sent, so a busy moment never builds up a backlog.
fn input(shared: Arc<Shared>, queue: Receiver<Vec<String>>) {
    let send = |command: &[String]| {
        let Some(Ok(mpv)) = shared.mpv.get() else { return };
        let player = shared.player.lock().unwrap();
        if let Some(player) = player.as_ref() {
            let arguments: Vec<&str> = command.iter().map(String::as_str).collect();
            mpv.run(player.0, &arguments);
        }
    };
    while let Ok(mut command) = queue.recv() {
        while let Ok(next) = queue.try_recv() {
            if !(command[0] == "mouse" && next[0] == "mouse") {
                send(&command);
            }
            command = next;
        }
        send(&command);
    }
}

/// mpv's name and our bit for a mouse button message.
fn button(message: u32) -> Option<(&'static str, u8, bool)> {
    match message {
        WM_LBUTTONDOWN => Some(("MBTN_LEFT", 1, true)),
        WM_LBUTTONUP => Some(("MBTN_LEFT", 1, false)),
        WM_RBUTTONDOWN => Some(("MBTN_RIGHT", 2, true)),
        WM_RBUTTONUP => Some(("MBTN_RIGHT", 2, false)),
        WM_MBUTTONDOWN => Some(("MBTN_MID", 4, true)),
        WM_MBUTTONUP => Some(("MBTN_MID", 4, false)),
        _ => None,
    }
}

/// mpv's name for a key that types nothing, with the held modifiers in front.
fn key_name(key: u32) -> Option<String> {
    let name = match key {
        0x25 => "LEFT".to_string(),
        0x26 => "UP".to_string(),
        0x27 => "RIGHT".to_string(),
        0x28 => "DOWN".to_string(),
        0x1B => "ESC".to_string(),
        0x0D => "ENTER".to_string(),
        0x08 => "BS".to_string(),
        0x09 => "TAB".to_string(),
        0x2E => "DEL".to_string(),
        0x2D => "INS".to_string(),
        0x24 => "HOME".to_string(),
        0x23 => "END".to_string(),
        0x21 => "PGUP".to_string(),
        0x22 => "PGDWN".to_string(),
        0x70..=0x7B => format!("F{}", key - 0x6F),
        _ => return None,
    };
    let held = |key: i32| unsafe { GetKeyState(key) } < 0;
    let mut full = String::new();
    for (key, prefix) in [(0x11, "Ctrl+"), (0x12, "Alt+"), (0x10, "Shift+")] {
        if held(key) {
            full += prefix;
        }
    }
    Some(full + &name)
}

unsafe extern "system" fn window_proc(hwnd: HWND, message: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    let Some(shared) = SHARED.get() else {
        return DefWindowProcW(hwnd, message, wparam, lparam);
    };
    match message {
        SHOW => {
            let [left, top, right, bottom] = shared.settings.bounds;
            let after = if shared.settings.topmost { HWND_TOPMOST } else { HWND_TOP };
            // Shown without taking the keyboard from the browser.
            let _ = SetWindowPos(hwnd, Some(after), left, top, right - left, bottom - top, SWP_NOACTIVATE | SWP_SHOWWINDOW);
            LRESULT(0)
        }
        // The player draws in a child window that takes no input itself: it expects the window around
        // it to pass the mouse and keys on, which is what the rest of this does.
        WM_MOUSEMOVE | WM_LBUTTONDOWN | WM_LBUTTONUP | WM_RBUTTONDOWN | WM_RBUTTONUP | WM_MBUTTONDOWN | WM_MBUTTONUP => {
            let (x, y) = ((lparam.0 & 0xFFFF) as i16, ((lparam.0 >> 16) & 0xFFFF) as i16);
            tell(shared, &["mouse", &x.to_string(), &y.to_string()]);
            let mut track = TRACKMOUSEEVENT {
                cbSize: std::mem::size_of::<TRACKMOUSEEVENT>() as u32,
                dwFlags: TME_LEAVE,
                hwndTrack: hwnd,
                dwHoverTime: 0,
            };
            let _ = TrackMouseEvent(&mut track);
            if let Some((name, bit, down)) = button(message) {
                if down {
                    let _ = SetForegroundWindow(hwnd);
                    let _ = SetFocus(Some(hwnd));
                    // Keep the mouse while a button is held, so a release outside the window still arrives.
                    if BUTTONS_DOWN.fetch_or(bit, Ordering::Relaxed) == 0 {
                        SetCapture(hwnd);
                    }
                    tell(shared, &["keydown", name]);
                } else {
                    // A release with no press (the press was on another window) is not passed on.
                    if BUTTONS_DOWN.fetch_and(!bit, Ordering::Relaxed) & bit != 0 {
                        tell(shared, &["keyup", name]);
                    }
                    if BUTTONS_DOWN.load(Ordering::Relaxed) == 0 {
                        let _ = ReleaseCapture();
                    }
                }
            }
            LRESULT(0)
        }
        WM_CAPTURECHANGED => {
            // Something took the mouse away mid-press (a menu, Alt+Tab): let go of what is still held.
            let held = BUTTONS_DOWN.swap(0, Ordering::Relaxed);
            for (bit, name) in [(1, "MBTN_LEFT"), (2, "MBTN_RIGHT"), (4, "MBTN_MID")] {
                if held & bit != 0 {
                    tell(shared, &["keyup", name]);
                }
            }
            LRESULT(0)
        }
        MOUSE_LEFT_WINDOW => {
            // Not in a test: its made-up mouse is never really over the window.
            if !shared.settings.test {
                tell(shared, &["keypress", "MOUSE_LEAVE"]);
            }
            LRESULT(0)
        }
        WM_MOUSEWHEEL => {
            let up = ((wparam.0 >> 16) & 0xFFFF) as i16 > 0;
            tell(shared, &["keypress", if up { "WHEEL_UP" } else { "WHEEL_DOWN" }]);
            LRESULT(0)
        }
        WM_KEYDOWN | WM_SYSKEYDOWN => match key_name(wparam.0 as u32) {
            Some(name) => {
                tell(shared, &["keypress", &name]);
                LRESULT(0)
            }
            None => DefWindowProcW(hwnd, message, wparam, lparam),
        },
        WM_CHAR => {
            match char::from_u32(wparam.0 as u32) {
                Some(' ') => tell(shared, &["keypress", "SPACE"]),
                Some('#') => tell(shared, &["keypress", "SHARP"]),
                Some(typed) if !typed.is_control() => tell(shared, &["keypress", &typed.to_string()]),
                _ => {}
            }
            LRESULT(0)
        }
        HIDE => {
            // A newer video may already be starting in place of the one that closed.
            if shared.player.lock().unwrap().is_none() {
                let _ = ShowWindow(hwnd, SW_HIDE);
            }
            LRESULT(0)
        }
        IDLE => {
            // Only if no new video has started meanwhile.
            if shared.settings.hide_idle && !matches!(shared.snapshot().status, "loading" | "playing" | "ended") {
                let _ = ShowWindow(hwnd, SW_HIDE);
            }
            LRESULT(0)
        }
        WM_CLOSE => {
            let shared = shared.clone();
            thread::spawn(move || stop(&shared));
            let _ = ShowWindow(hwnd, SW_HIDE);
            LRESULT(0)
        }
        WM_DESTROY => {
            PostQuitMessage(0);
            LRESULT(0)
        }
        _ => DefWindowProcW(hwnd, message, wparam, lparam),
    }
}

fn numbers(text: &str) -> Option<[i32; 4]> {
    let parts: Vec<i32> = text.split(',').filter_map(|part| part.trim().parse().ok()).collect();
    <[i32; 4]>::try_from(parts).ok().filter(|b| b[2] > b[0] && b[3] > b[1])
}

fn main() {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let option = |name: &str| arguments.iter().position(|a| a == name).and_then(|at| arguments.get(at + 1)).cloned();
    let test = arguments.iter().any(|argument| argument == "--test");
    let base = base_dir();
    if test {
        attach_parent_console();
        let _ = LOG.set(None);
    } else {
        let _ = LOG.set(Some(base.join("video-viewer.log")));
        log_panics(base.join("video-viewer.log"), true);
    }
    let _instance = if test {
        None
    } else {
        match single_instance(mutex::VIDEO_VIEWER) {
            Some(instance) => Some(instance),
            None => return,
        }
    };

    // video-viewer.json: {"bounds": [left, top, right, bottom], "topmost": true, "port": 8798,
    // "stay_open": false, "hide_idle": false, "max_height": 1080, "accent": "#D97757", "mpv_dir": "...", "ytdl": "...\\yt-dlp.exe"}; every entry is optional.
    let saved: Value = std::fs::read_to_string(base.join("video-viewer.json"))
        .ok()
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_else(|| json!({}));
    let saved_bounds = saved.get("bounds").and_then(Value::as_array).and_then(|values| {
        numbers(&values.iter().map(|value| value.as_i64().unwrap_or(0).to_string()).collect::<Vec<_>>().join(","))
    });
    let bounds = option("--bounds").and_then(|text| numbers(&text)).or(saved_bounds).unwrap_or([-2160, 0, 0, 1068]);
    let port = option("--port").and_then(|text| text.parse().ok()).or(saved.get("port").and_then(Value::as_u64).map(|port| port as u16)).unwrap_or(PORT);
    let mut mpv_folders = Vec::new();
    if let Some(folder) = saved.get("mpv_dir").and_then(Value::as_str) {
        mpv_folders.push(PathBuf::from(folder));
    }
    if let Some(local) = std::env::var_os("LOCALAPPDATA") {
        mpv_folders.push(PathBuf::from(local).join("PepsiHelpers").join("mpv"));
    }
    mpv_folders.push(base.join("bin"));
    // yt-dlp (YouTube, Twitch): as video-viewer.json names it, else the one tools\get_mpv.ps1 put beside mpv:
    // its unpacked build (yt-dlp\yt-dlp.exe) first, which starts a second sooner than the one-file yt-dlp.exe.
    let ytdl = saved.get("ytdl").and_then(Value::as_str).map(str::to_string).or_else(|| {
        mpv_folders
            .iter()
            .flat_map(|folder| [folder.join("yt-dlp").join("yt-dlp.exe"), folder.join("yt-dlp.exe")])
            .find(|path| path.is_file())
            .map(|path| path.display().to_string())
    });
    let shared = Arc::new(Shared {
        settings: Settings {
            bounds,
            topmost: saved.get("topmost").and_then(Value::as_bool).unwrap_or(true),
            stay_open: saved.get("stay_open").and_then(Value::as_bool).unwrap_or(false),
            hide_idle: saved.get("hide_idle").and_then(Value::as_bool).unwrap_or(false),
            mpv_folders,
            mpv_log: option("--mpv-log"),
            test,
            skin: saved
                .get("skin")
                .and_then(Value::as_object)
                .map(|entries| {
                    entries
                        .iter()
                        .map(|(name, value)| (name.clone(), value.as_str().map(str::to_string).unwrap_or_else(|| value.to_string())))
                        .filter(|(name, value)| !name.contains([',', '=']) && !value.contains(','))
                        .collect()
                })
                .unwrap_or_default(),
            // The colour of the progress bar: the desktop's terracotta unless video-viewer.json says otherwise.
            accent: saved
                .get("accent")
                .and_then(Value::as_str)
                .filter(|c| c.len() == 7 && c.starts_with('#') && c[1..].chars().all(|d| d.is_ascii_hexdigit()))
                .unwrap_or("#D97757")
                .to_string(),
            ytdl,
            max_height: saved.get("max_height").and_then(Value::as_u64).filter(|height| *height >= 144).unwrap_or(1080),
        },
        mpv: OnceLock::new(),
        player: Mutex::new(None),
        playing: Mutex::new(Playing { status: "idle", ..Default::default() }),
        changed: Condvar::new(),
        subtitles: Mutex::new(Vec::new()),
        asked: Mutex::new(None),
        hold_until: Mutex::new(None),
        prepared: Mutex::new(HashMap::new()),
        prepared_changed: Condvar::new(),
        fallback: Mutex::new(None),
        window: AtomicIsize::new(0),
    });
    let _ = SHARED.set(shared.clone());
    let (queue, commands) = mpsc::channel();
    let _ = INPUT.set(queue);
    let link = shared.clone();
    thread::spawn(move || input(link, commands));

    unsafe {
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let instance = GetModuleHandleW(None).unwrap_or_default();
        let (class, title) = (wide(CLASS), wide(TITLE));
        let window_class = WNDCLASSW {
            lpfnWndProc: Some(window_proc),
            hInstance: instance.into(),
            lpszClassName: PCWSTR(class.as_ptr()),
            hCursor: LoadCursorW(None, IDC_ARROW).unwrap_or_default(),
            hbrBackground: HBRUSH(GetStockObject(BLACK_BRUSH).0),
            ..Default::default()
        };
        RegisterClassW(&window_class);
        // No frame, no taskbar button; hidden until there is a video.
        let hwnd = match CreateWindowExW(
            WS_EX_TOOLWINDOW,
            PCWSTR(class.as_ptr()),
            PCWSTR(title.as_ptr()),
            WS_POPUP | WS_CLIPCHILDREN,
            bounds[0], bounds[1], bounds[2] - bounds[0], bounds[3] - bounds[1],
            None,
            None,
            Some(instance.into()),
            None,
        ) {
            Ok(hwnd) => hwnd,
            Err(error) => {
                log(&format!("no window: {error}"));
                return;
            }
        };
        shared.window.store(hwnd.0 as isize, Ordering::Relaxed);

        let listener = match TcpListener::bind(("127.0.0.1", port)) {
            Ok(listener) => listener,
            Err(error) => {
                log(&format!("port {port} is taken: {error}"));
                return;
            }
        };
        log(&format!("waiting on port {port}; window at {bounds:?}"));
        let link = shared.clone();
        thread::spawn(move || {
            for stream in listener.incoming().flatten() {
                let shared = link.clone();
                thread::spawn(move || {
                    let _ = connection(stream, &shared);
                });
            }
        });

        if shared.settings.stay_open {
            let warm = shared.clone();
            thread::spawn(move || warm_up(&warm));
        } else {
            pepsi::release_startup_memory();
        }
        let mut message = MSG::default();
        while GetMessageW(&mut message, None, 0, 0).as_bool() {
            let _ = TranslateMessage(&message);
            DispatchMessageW(&message);
        }
    }
}
