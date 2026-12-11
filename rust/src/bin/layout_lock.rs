//! The layout lock: keeps the saved panels of left-monitor.json in their places.
//!
//! This is the long-running half of ../../screen_layout.py (watch, watch-taskbar) with the one-shot
//! commands that go with it (restore, unlock, show-taskbars, inspect). Capturing a layout and the
//! border commands are still done by screen_layout.py. All coordinates are physical pixels.
#![windows_subsystem = "windows"]

use std::cell::RefCell;
use std::collections::{HashMap, HashSet};
use std::ffi::c_void;
use std::io::Write;
use std::mem::size_of;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use serde_json::Value;
use windows::core::{BOOL, PWSTR};
use windows::Win32::Foundation::{CloseHandle, HWND, LPARAM, RECT};
use windows::Win32::Graphics::Dwm::{DwmGetWindowAttribute, DwmSetWindowAttribute, DWMWINDOWATTRIBUTE};
use windows::Win32::Graphics::Gdi::{
    CreateRectRgn, DeleteObject, EnumDisplayMonitors, GetMonitorInfoW, GetWindowRgnBox, SetWindowRgn, HDC,
    HGDIOBJ, HMONITOR, MONITORINFO, MONITORINFOEXW,
};
use windows::Win32::System::Com::{CoCreateInstance, CoInitializeEx, CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED};
use windows::Win32::System::Threading::{
    OpenProcess, QueryFullProcessImageNameW, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION,
};
use windows::Win32::UI::Accessibility::{SetWinEventHook, UnhookWinEvent, HWINEVENTHOOK};
use windows::Win32::UI::HiDpi::{SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2};
use windows::Win32::UI::Input::KeyboardAndMouse::GetAsyncKeyState;
use windows::Win32::UI::Shell::{ITaskbarList, TaskbarList};
use windows::Win32::UI::WindowsAndMessaging::{
    DispatchMessageW, EnumWindows, GetClassNameW, GetWindow, GetWindowLongPtrW, GetWindowRect, GetWindowTextW,
    GetWindowThreadProcessId, IsIconic, IsWindowVisible, IsZoomed, MsgWaitForMultipleObjects, PeekMessageW,
    SetWindowPos, ShowWindowAsync, TranslateMessage, GWL_EXSTYLE, GW_HWNDPREV, HWND_TOPMOST, MSG, PM_REMOVE,
    QS_ALLINPUT, SET_WINDOW_POS_FLAGS, SHOW_WINDOW_CMD,
};

type Rect4 = [i32; 4];
type Exes = HashMap<u32, String>; // process id -> program path, looked up once per pass

const SHELL_CLASSES: [&str; 4] = ["Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"];
const SWP_NOSIZE: u32 = 0x0001;
const SWP_NOMOVE: u32 = 0x0002;
const SWP_NOZORDER: u32 = 0x0004;
const SWP_NOACTIVATE: u32 = 0x0010;
const SWP_NOOWNERZORDER: u32 = 0x0200;
const PYTHON_ONLY: [&str; 4] = ["capture", "clean-borders", "restore-borders", "show-taskbar-buttons"];
const COMMANDS: [&str; 6] = ["restore", "watch", "unlock", "inspect", "watch-taskbar", "show-taskbars"];

struct Monitor {
    device: String,
    rect: Rect4,
    work: Rect4,
}

struct Win {
    hwnd: isize,
    exe: String,
    class: String,
    title: String,
    bounds: Rect4,
    minimized: bool,
    maximized: bool,
}

/// What the lock remembers between passes.
#[derive(Default)]
struct State {
    /// hwnd -> (wanted, resting) bounds of a window that would not go to the exact pixel
    nearest: HashMap<isize, (Rect4, Rect4)>,
    /// hwnd -> (outer bounds, panel bounds) the window region was last set for
    regions: HashMap<isize, (Rect4, Rect4)>,
}

fn h(hwnd: isize) -> HWND {
    HWND(hwnd as *mut c_void)
}

fn say(text: &str) {
    let mut out = std::io::stdout();
    let _ = writeln!(out, "{text}");
    let _ = out.flush();
}

fn os(error: windows::core::Error) -> String {
    format!("[WinError {}] {}", error.code().0 & 0xffff, error.message())
}

fn last_error() -> String {
    os(windows::core::Error::from_thread())
}

/// A negative result the way Python prints it with {:#x}.
fn hex(code: i32) -> String {
    if code < 0 { format!("-{:#x}", (code as i64).unsigned_abs()) } else { format!("{code:#x}") }
}

fn rect4(r: &RECT) -> Rect4 {
    [r.left, r.top, r.right, r.bottom]
}

fn list(r: &Rect4) -> String {
    format!("[{}, {}, {}, {}]", r[0], r[1], r[2], r[3])
}

fn file_name(path: &str) -> &str {
    path.rsplit(['\\', '/']).next().unwrap_or(path)
}

fn file_stem(path: &str) -> &str {
    let name = file_name(path);
    match name.rfind('.') {
        Some(dot) if dot > 0 => &name[..dot],
        _ => name,
    }
}

// ---- reading the profile ----

fn truthy(value: Option<&Value>) -> bool {
    match value {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => n.as_f64().map(|f| f != 0.0).unwrap_or(true),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

fn int(value: &Value) -> Option<i32> {
    value.as_i64().map(|n| n as i32).or_else(|| value.as_f64().map(|f| f as i32))
}

fn rect_of(value: Option<&Value>) -> Option<Rect4> {
    let items = value?.as_array()?;
    if items.len() != 4 {
        return None;
    }
    Some([int(&items[0])?, int(&items[1])?, int(&items[2])?, int(&items[3])?])
}

fn text<'a>(saved: &'a Value, key: &str) -> &'a str {
    saved.get(key).and_then(Value::as_str).unwrap_or("")
}

fn saved_bounds(saved: &Value) -> Result<Rect4, String> {
    rect_of(saved.get("bounds")).ok_or_else(|| "the saved window has no usable 'bounds'".to_string())
}

fn saved_windows(profile: &Value) -> Result<&Vec<Value>, String> {
    profile.get("windows").and_then(Value::as_array).ok_or_else(|| "'windows'".to_string())
}

fn load(path: &Path) -> Result<Value, String> {
    let raw = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    serde_json::from_str(raw.trim_start_matches('\u{feff}')).map_err(|e| format!("{}: {e}", path.display()))
}

// ---- what is on the screen ----

unsafe extern "system" fn visit_monitor(handle: HMONITOR, _dc: HDC, _rect: *mut RECT, data: LPARAM) -> BOOL {
    let found = &mut *(data.0 as *mut Vec<Monitor>);
    let mut info = MONITORINFOEXW::default();
    info.monitorInfo.cbSize = size_of::<MONITORINFOEXW>() as u32;
    if GetMonitorInfoW(handle, &mut info as *mut MONITORINFOEXW as *mut MONITORINFO).as_bool() {
        let end = info.szDevice.iter().position(|&ch| ch == 0).unwrap_or(info.szDevice.len());
        found.push(Monitor {
            device: String::from_utf16_lossy(&info.szDevice[..end]),
            rect: rect4(&info.monitorInfo.rcMonitor),
            work: rect4(&info.monitorInfo.rcWork),
        });
    }
    BOOL(1)
}

fn monitors() -> Result<Vec<Monitor>, String> {
    let mut found: Vec<Monitor> = Vec::new();
    unsafe {
        if !EnumDisplayMonitors(None, None, Some(visit_monitor), LPARAM(&mut found as *mut _ as isize)).as_bool() {
            return Err(last_error());
        }
    }
    found.sort_by_key(|m| (m.rect[0], m.rect[1]));
    Ok(found)
}

/// A window's rectangle. The visible one leaves out the invisible resize borders Windows adds.
fn bounds(hwnd: isize, visible: bool) -> Result<Rect4, String> {
    let mut r = RECT::default();
    unsafe {
        if visible
            && DwmGetWindowAttribute(h(hwnd), DWMWINDOWATTRIBUTE(9), &mut r as *mut RECT as *mut c_void, size_of::<RECT>() as u32).is_ok()
        {
            return Ok(rect4(&r));
        }
        GetWindowRect(h(hwnd), &mut r).map_err(os)?;
    }
    Ok(rect4(&r))
}

fn process(hwnd: isize, exes: &mut Exes) -> String {
    let mut pid = 0u32;
    unsafe { GetWindowThreadProcessId(h(hwnd), Some(&mut pid)) };
    if let Some(known) = exes.get(&pid) {
        return known.clone();
    }
    let mut path = String::new();
    unsafe {
        if let Ok(handle) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) {
            let mut buffer = vec![0u16; 32768];
            let mut size = buffer.len() as u32;
            if QueryFullProcessImageNameW(handle, PROCESS_NAME_WIN32, PWSTR(buffer.as_mut_ptr()), &mut size).is_ok() {
                path = String::from_utf16_lossy(&buffer[..size as usize]);
            }
            let _ = CloseHandle(handle);
        }
    }
    let path = real_path(&path);
    exes.insert(pid, path.clone());
    path
}

/// The path with junctions and symlinks followed, so a program started through a junction
/// (Documents\ChatGPT\Pepsi -> Desktop\Infrastructure\Pepsi) is the same program as the saved one.
/// Falls back to the path as given when it can't be resolved (e.g. WindowsApps, no access).
fn real_path(path: &str) -> String {
    if path.is_empty() {
        return String::new();
    }
    match std::fs::canonicalize(path) {
        Ok(real) => {
            let real = real.to_string_lossy().into_owned();
            if let Some(rest) = real.strip_prefix(r"\\?\UNC\") {
                format!(r"\\{rest}")
            } else {
                real.strip_prefix(r"\\?\").map(str::to_string).unwrap_or(real)
            }
        }
        Err(_) => path.to_string(),
    }
}

unsafe extern "system" fn collect_window(hwnd: HWND, data: LPARAM) -> BOOL {
    (*(data.0 as *mut Vec<isize>)).push(hwnd.0 as isize);
    BOOL(1)
}

fn top_level() -> Result<Vec<isize>, String> {
    let mut handles: Vec<isize> = Vec::new();
    unsafe { EnumWindows(Some(collect_window), LPARAM(&mut handles as *mut _ as isize)).map_err(os)? };
    Ok(handles)
}

fn class_name(hwnd: isize) -> String {
    let mut buffer = [0u16; 256];
    let length = unsafe { GetClassNameW(h(hwnd), &mut buffer) }.max(0) as usize;
    String::from_utf16_lossy(&buffer[..length])
}

fn cloaked(hwnd: isize) -> bool {
    let mut value = 0u32;
    unsafe {
        let _ = DwmGetWindowAttribute(h(hwnd), DWMWINDOWATTRIBUTE(14), &mut value as *mut u32 as *mut c_void, 4);
    }
    value != 0
}

/// Every window a person would call a window: shown, titled, not cloaked, not part of the shell.
fn windows(exes: &mut Exes) -> Result<Vec<Win>, String> {
    let mut result = Vec::new();
    let mut title = vec![0u16; 2048];
    for hwnd in top_level()? {
        unsafe {
            if !IsWindowVisible(h(hwnd)).as_bool() {
                continue;
            }
            let length = GetWindowTextW(h(hwnd), &mut title).max(0) as usize;
            let class = class_name(hwnd);
            if length == 0 || cloaked(hwnd) || SHELL_CLASSES.contains(&class.as_str()) {
                continue;
            }
            let exe = process(hwnd, exes);
            if exe.is_empty() {
                continue;
            }
            // The window may have closed during enumeration.
            if let Ok(rect) = bounds(hwnd, true) {
                result.push(Win {
                    hwnd,
                    exe,
                    class,
                    title: String::from_utf16_lossy(&title[..length]),
                    bounds: rect,
                    minimized: IsIconic(h(hwnd)).as_bool(),
                    maximized: IsZoomed(h(hwnd)).as_bool(),
                });
            }
        }
    }
    Ok(result)
}

fn inside_monitor(window: &Rect4, monitor: &Rect4) -> bool {
    let (x, y) = ((window[0] as f64 + window[2] as f64) / 2.0, (window[1] as f64 + window[3] as f64) / 2.0);
    monitor[0] as f64 <= x && x < monitor[2] as f64 && monitor[1] as f64 <= y && y < monitor[3] as f64
}

fn profile_monitor(profile: &Value) -> Result<Rect4, String> {
    rect_of(profile.get("monitor").and_then(|m| m.get("rect"))).ok_or_else(|| "'monitor'".to_string())
}

fn target_monitor(profile: &Value) -> Result<(), String> {
    // DISPLAY numbers are session assignments and can change after power cycling.
    // The saved physical desktop rectangle identifies this panel unambiguously.
    let saved = profile_monitor(profile)?;
    if monitors()?.iter().filter(|m| m.rect == saved).count() != 1 {
        return Err("The saved monitor position/resolution is not currently available. Reconnect the portrait monitor and try Restore layout again.".to_string());
    }
    Ok(())
}

// ---- telling which window a saved entry means ----

/// A program's path, lower-cased, with the version taken out of a Store app's folder name
/// (_1.2.3.4_ becomes _VERSION_) so that an update does not make it a different program.
fn app_identity(executable: &str) -> String {
    let mut value = executable.to_lowercase();
    // A running exe swapped out by rename (Foo.exe -> Foo.before-change.exe, so a new build can be
    // copied in) is still that app until it restarts: Windows reports the renamed path.
    let name_at = value.rfind(['\\', '/']).map_or(0, |i| i + 1);
    if let Some(marker) = value[name_at..].find(".before-").map(|i| name_at + i) {
        if value.ends_with(".exe") {
            value = format!("{}.exe", &value[..marker]);
        }
    }
    if !value.contains("\\windowsapps\\") {
        return value;
    }
    let bytes = value.as_bytes();
    let digits = |mut at: usize| {
        let start = at;
        while at < bytes.len() && bytes[at].is_ascii_digit() {
            at += 1;
        }
        (at > start).then_some(at)
    };
    let version_end = |start: usize| -> Option<usize> {
        let mut at = digits(start + 1)?;
        for _ in 0..3 {
            if bytes.get(at) != Some(&b'.') {
                return None;
            }
            at = digits(at + 1)?;
        }
        (bytes.get(at) == Some(&b'_')).then_some(at + 1)
    };
    let mut out: Vec<u8> = Vec::with_capacity(bytes.len());
    let mut at = 0;
    while at < bytes.len() {
        if bytes[at] == b'_' {
            if let Some(end) = version_end(at) {
                out.extend_from_slice(b"_VERSION_");
                at = end;
                continue;
            }
        }
        out.push(bytes[at]);
        at += 1;
    }
    String::from_utf8(out).unwrap_or(value)
}

/// Shell-style match, case-sensitive: * is any run of characters, ? is any one.
fn fnmatch(name: &str, pattern: &str) -> bool {
    let (name, pattern): (Vec<char>, Vec<char>) = (name.chars().collect(), pattern.chars().collect());
    let (mut n, mut p, mut star, mut mark) = (0usize, 0usize, None, 0usize);
    while n < name.len() {
        if p < pattern.len() && (pattern[p] == '?' || pattern[p] == name[n]) && pattern[p] != '*' {
            n += 1;
            p += 1;
        } else if p < pattern.len() && pattern[p] == '*' {
            star = Some(p);
            mark = n;
            p += 1;
        } else if let Some(s) = star {
            p = s + 1;
            mark += 1;
            n = mark;
        } else {
            return false;
        }
    }
    pattern[p..].iter().all(|&ch| ch == '*')
}

fn find<'a>(saved: &Value, available: &'a [Win]) -> (Option<&'a Win>, &'static str) {
    let identity = app_identity(&real_path(text(saved, "exe")));
    let (class, suffix) = (text(saved, "window_class"), text(saved, "title_suffix"));
    let candidates: Vec<&Win> = available
        .iter()
        .filter(|win| app_identity(&win.exe) == identity && fnmatch(&win.class, class) && win.title.ends_with(suffix))
        .collect();
    // Exact identity first while this session is alive; titles often change with tabs.
    let handle = saved.get("hwnd").and_then(Value::as_i64);
    let same: Vec<&&Win> = candidates.iter().filter(|win| Some(win.hwnd as i64) == handle).collect();
    if same.len() == 1 {
        return (Some(same[0]), "");
    }
    let title = text(saved, "title");
    let same: Vec<&&Win> = candidates.iter().filter(|win| win.title == title).collect();
    if same.len() == 1 {
        return (Some(same[0]), "");
    }
    if candidates.len() == 1 {
        return (Some(candidates[0]), "");
    }
    let meaningful: Vec<&&Win> = candidates
        .iter()
        .filter(|win| win.title.trim().to_lowercase() != file_stem(&win.exe).to_lowercase())
        .collect();
    if meaningful.len() == 1 {
        return (Some(meaningful[0]), "");
    }
    (None, if candidates.is_empty() { "not open" } else { "multiple matching windows; recapture to identify the right one" })
}

fn close_enough(actual: &Rect4, desired: &Rect4, tolerance: i32) -> bool {
    actual.iter().zip(desired).all(|(a, b)| (a - b).abs() <= tolerance)
}

// ---- taskbars and their buttons ----

/// Taskbar windows (shown or hidden) that sit on any of the given monitor rectangles.
fn taskbars(rects: &[Rect4]) -> Vec<isize> {
    let mut found = Vec::new();
    for hwnd in top_level().unwrap_or_default() {
        let class = class_name(hwnd);
        if class == "Shell_TrayWnd" || class == "Shell_SecondaryTrayWnd" {
            if let Ok(bar) = bounds(hwnd, false) {
                if rects.iter().any(|rect| inside_monitor(&bar, rect)) {
                    found.push(hwnd);
                }
            }
        }
    }
    found
}

/// Keep the taskbars of the monitors listed in "hide_taskbars" out of sight, so panels can use the
/// whole screen. Windows still reserves the strip, so only pinned windows reach into it.
fn hide_taskbars(profile: &Value, show: bool) {
    let rects: Vec<Rect4> = profile
        .get("hide_taskbars")
        .and_then(Value::as_array)
        .map(|all| all.iter().filter_map(|rect| rect_of(Some(rect))).collect())
        .unwrap_or_default();
    if rects.is_empty() {
        return;
    }
    for hwnd in taskbars(&rects) {
        unsafe {
            if IsWindowVisible(h(hwnd)).as_bool() != show {
                let _ = ShowWindowAsync(h(hwnd), SHOW_WINDOW_CMD(if show { 8 } else { 0 })); // show without activating / hide
            }
        }
    }
}

/// One per-window DWM appearance value: title bars, resize behaviour and controls stay.
fn appearance_one(hwnd: isize, attribute: &str, number: u32, force: bool) -> Result<(), String> {
    let id = DWMWINDOWATTRIBUTE(attribute.parse::<i32>().map_err(|_| format!("invalid appearance attribute {attribute}"))?);
    unsafe {
        if !force {
            let mut current = 0u32;
            if id.0 == 2 {
                // DWMWA_NCRENDERING_POLICY (1 = off: no frame and no drop shadow) can only be set; its state
                // is read back as DWMWA_NCRENDERING_ENABLED (1). Without this check it would be set again
                // on every pass, and each set makes Windows redo the window's frame.
                if DwmGetWindowAttribute(h(hwnd), DWMWINDOWATTRIBUTE(1), &mut current as *mut u32 as *mut c_void, 4).is_ok()
                    && (current == 0) == (number == 1)
                {
                    return Ok(());
                }
            } else if DwmGetWindowAttribute(h(hwnd), id, &mut current as *mut u32 as *mut c_void, 4).is_ok() && current == number {
                return Ok(());
            }
        }
        DwmSetWindowAttribute(h(hwnd), id, &number as *const u32 as *const c_void, 4)
            .map_err(|e| format!("Windows rejected appearance attribute {attribute}: {}", hex(e.code().0)))
    }
}

fn appearance(hwnd: isize, values: &Value, force: bool) -> Result<(), String> {
    if let Some(values) = values.as_object() {
        for (attribute, number) in values {
            appearance_one(hwnd, attribute, number.as_u64().unwrap_or(0) as u32, force)?;
        }
    }
    Ok(())
}

fn border_color(saved: &Value) -> Option<u32> {
    saved.get("appearance")?.get("34")?.as_u64().map(|n| n as u32)
}

/// Shell taskbar registration; leaves window styles and Alt+Tab intact.
fn taskbar_buttons(profile: &Value, exes: &mut Exes) -> Result<Vec<String>, String> {
    let taskbar: ITaskbarList = unsafe { CoCreateInstance(&TaskbarList, None, CLSCTX_INPROC_SERVER) }
        .map_err(|e| format!("Could not connect to Windows taskbar: {}", hex(e.code().0)))?;
    unsafe { taskbar.HrInit() }.map_err(|_| "Windows taskbar initialization failed.".to_string())?;
    let (available, mut messages) = (windows(exes)?, Vec::new());
    let profile_home = profile_monitor(profile)?;
    for saved in saved_windows(profile)? {
        let Some(wanted) = saved.get("hide_taskbar_button") else { continue };
        let (Some(win), _) = find(saved, &available) else { continue };
        // Pinned windows belong to their own monitor, not the profile's.
        let home = if truthy(saved.get("monitor")) { rect_of(saved.get("monitor")).unwrap_or(profile_home) } else { profile_home };
        let hide = truthy(Some(wanted)) && (win.minimized || inside_monitor(&win.bounds, &home));
        let result = unsafe { if hide { taskbar.DeleteTab(h(win.hwnd)) } else { taskbar.AddTab(h(win.hwnd)) } };
        if let Err(error) = result {
            return Err(format!("Taskbar rejected {}: {}", text(saved, "title"), hex(error.code().0)));
        }
        if let Some(border) = border_color(saved) {
            if border != 0xffff_ffff {
                appearance_one(win.hwnd, "34", border, false)?;
            }
        }
        messages.push(format!("{}: taskbar button {}", win.title, if hide { "hidden" } else { "shown" }));
    }
    Ok(messages)
}

// ---- putting windows where they belong ----

fn set_pos(hwnd: isize, after: Option<HWND>, x: i32, y: i32, width: i32, height: i32, flags: u32) -> windows::core::Result<()> {
    unsafe { SetWindowPos(h(hwnd), after, x, y, width, height, SET_WINDOW_POS_FLAGS(flags)) }
}

fn position(state: &mut State, hwnd: isize, desired: &Rect4, tolerance: i32) -> Result<(), String> {
    // DWM excludes invisible resize borders. Convert desired visible bounds to
    // the outer window rectangle SetWindowPos expects, recalculating after resize.
    // The exact pixel is always tried first: one pixel off leaves a seam of wallpaper
    // between neighbouring panels. The tolerance only decides what is accepted when an
    // app will not go there, and such a window is not nudged again until it moves.
    for _ in 0..3 {
        let (actual, outer) = (bounds(hwnd, true)?, bounds(hwnd, false)?);
        if actual == *desired || state.nearest.get(&hwnd) == Some(&(*desired, actual)) {
            return Ok(());
        }
        let [l, t, r, b]: Rect4 = std::array::from_fn(|i| desired[i] + outer[i] - actual[i]);
        set_pos(hwnd, None, l, t, r - l, b - t, SWP_NOACTIVATE | SWP_NOZORDER | SWP_NOOWNERZORDER).map_err(os)?;
        std::thread::sleep(Duration::from_millis(80));
    }
    let actual = bounds(hwnd, true)?;
    if !close_enough(&actual, desired, tolerance) {
        return Err("App refused the saved size (it may enforce a minimum size).".to_string());
    }
    if actual != *desired {
        state.nearest.insert(hwnd, (*desired, actual));
    }
    Ok(())
}

fn position_panel(state: &mut State, hwnd: isize, saved: &Value) -> Result<(), String> {
    let desired = saved_bounds(saved)?;
    let [l, t, r, b] = desired;
    // trim_border is one number or [left, top, right, bottom]: Gecko paints an additional frame even
    // with DWM borders disabled, so the window is enlarged by that much and clipped at the panel edges.
    let [tl, tt, tr, tb]: Rect4 = match saved.get("trim_border") {
        Some(Value::Array(_)) => rect_of(saved.get("trim_border")).ok_or_else(|| "invalid 'trim_border'".to_string())?,
        Some(one) => [int(one).unwrap_or(0); 4],
        None => [0; 4],
    };
    // trim_top pushes an app's own title bar above the panel, where the clip hides it.
    let trim_top = saved.get("trim_top").and_then(int).unwrap_or(0);
    let exact = tl != 0 || tt != 0 || tr != 0 || tb != 0;
    position(state, hwnd, &[l - tl, t - tt - trim_top, r + tr, b + tb], if exact { 0 } else { 1 })?;
    if !saved.get("clip").map(|clip| truthy(Some(clip))).unwrap_or(true) {
        return Ok(()); // The app manages its own window region.
    }
    let outer = bounds(hwnd, false)?;
    let wanted = [l - outer[0], t - outer[1], r - outer[0], b - outer[1]];
    // The cache alone is not enough: Firefox/LibreWolf discards its window region on
    // its own (e.g. leaving fullscreen), and its 3 px border then paints onto the
    // middle monitor. Skip only while the live region still matches.
    let mut live = RECT::default();
    unsafe {
        if state.regions.get(&hwnd) == Some(&(outer, desired)) && GetWindowRgnBox(h(hwnd), &mut live).0 != 0 && rect4(&live) == wanted {
            return Ok(());
        }
        let region = CreateRectRgn(wanted[0], wanted[1], wanted[2], wanted[3]);
        if region.is_invalid() {
            return Err(last_error());
        }
        if SetWindowRgn(h(hwnd), Some(region), true) == 0 {
            let error = last_error();
            let _ = DeleteObject(HGDIOBJ(region.0));
            return Err(error);
        }
    }
    state.regions.insert(hwnd, (outer, desired));
    Ok(())
}

fn is_above(mut hwnd: isize, other: isize) -> bool {
    for _ in 0..2000 {
        hwnd = match unsafe { GetWindow(h(hwnd), GW_HWNDPREV) } {
            Ok(up) if !up.0.is_null() => up.0 as isize, // the next window up the z-order
            _ => return false,
        };
        if hwnd == other {
            return true;
        }
    }
    false
}

fn keep_stacked(mut stacked: Vec<(f64, isize)>) {
    // Windows 11 draws a 2 px dark-mode frame inside each panel's edge, and no
    // attribute or window region removes it from these apps. Each panel's bottom
    // frame therefore overhangs the panel below, and a higher "z" panel is kept
    // above its neighbour so the frame stays hidden. Focus is never changed.
    stacked.sort_by(|a, b| b.0.total_cmp(&a.0).then(b.1.cmp(&a.1)));
    for pair in stacked.windows(2) {
        let (upper, lower) = (pair[0].1, pair[1].1);
        if !is_above(lower, upper) {
            let _ = set_pos(lower, Some(h(upper)), 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER);
        }
    }
}

fn show_async(hwnd: isize, command: i32) {
    unsafe {
        let _ = ShowWindowAsync(h(hwnd), SHOW_WINDOW_CMD(command));
    }
}

fn place(state: &mut State, win: &Win, saved: &Value, watch: bool, stacked: &mut Vec<(f64, isize)>) -> Result<(), String> {
    let maximized = truthy(saved.get("maximized"));
    if win.minimized || (win.maximized && !maximized) {
        show_async(win.hwnd, 9); // Restore, without requesting foreground.
        std::thread::sleep(Duration::from_millis(150));
    }
    if maximized {
        let desired = saved_bounds(saved)?;
        if !win.maximized || !close_enough(&bounds(win.hwnd, true)?, &desired, 1) {
            if win.maximized {
                show_async(win.hwnd, 9);
                std::thread::sleep(Duration::from_millis(150));
            }
            position(state, win.hwnd, &desired, 1)?;
            show_async(win.hwnd, 3);
        }
    } else {
        position_panel(state, win.hwnd, saved)?;
    }
    if truthy(saved.get("appearance")) {
        appearance(win.hwnd, &saved["appearance"], !watch)?;
    }
    if truthy(saved.get("topmost")) && unsafe { GetWindowLongPtrW(h(win.hwnd), GWL_EXSTYLE) } & 0x0000_0008 == 0 {
        // Electron apps (Messenger Dock's clients) paint a few pixels past the edge they are
        // clipped to, over whatever lies under them. A panel beside one is kept always on top
        // so that overspill stays hidden, with no flicker when focus moves between them.
        let _ = set_pos(win.hwnd, Some(HWND_TOPMOST), 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE);
    }
    if let Some(z) = saved.get("z").and_then(Value::as_f64) {
        if !win.minimized {
            stacked.push((z, win.hwnd));
        }
    }
    Ok(())
}

fn restore(state: &mut State, profile: &Value, dry_run: bool, watch: bool, exes: &mut Exes) -> Result<Vec<String>, String> {
    target_monitor(profile)?;
    let available = windows(exes)?;
    let present: Vec<Rect4> = monitors()?.iter().map(|m| m.rect).collect();
    let (mut used, mut messages, mut stacked) = (HashSet::new(), Vec::new(), Vec::new());
    let keep_minimized_default = truthy(profile.get("restore_minimized"));
    for saved in saved_windows(profile)? {
        let (win, reason) = find(saved, &available);
        let label = file_name(text(saved, "exe"));
        if truthy(saved.get("monitor")) && !rect_of(saved.get("monitor")).is_some_and(|rect| present.contains(&rect)) {
            messages.push(format!("{label}: its monitor is not connected"));
            continue;
        }
        let Some(win) = win else {
            messages.push(format!("{label}: {reason}"));
            continue;
        };
        if !used.insert(win.hwnd) {
            messages.push(format!("{label}: duplicate match; recapture the layout"));
            continue;
        }
        let restore_minimized = saved.get("restore_minimized").map(|v| truthy(Some(v))).unwrap_or(keep_minimized_default);
        if watch && win.minimized && !restore_minimized {
            continue; // Keep mode respects deliberate minimization.
        }
        if dry_run {
            messages.push(format!("{label}: {} -> {}", list(&win.bounds), list(&saved_bounds(saved)?)));
            continue;
        }
        if let Err(error) = place(state, win, saved, watch, &mut stacked) {
            messages.push(format!("{label}: {error}"));
        }
    }
    if !dry_run {
        keep_stacked(stacked);
        messages.extend(taskbar_buttons(profile, exes)?);
    }
    Ok(messages)
}

// ---- inspect: what the lock sees, as JSON in the shape screen_layout.py prints ----

enum Json {
    Text(String),
    Number(i64),
    Flag(bool),
    List(Vec<Json>),
    Object(Vec<(&'static str, Json)>),
}

fn write_json(out: &mut String, value: &Json, depth: usize) {
    let pad = |n: usize| "  ".repeat(n);
    match value {
        Json::Text(text) => out.push_str(&serde_json::to_string(text).unwrap_or_default()),
        Json::Number(n) => out.push_str(&n.to_string()),
        Json::Flag(b) => out.push_str(if *b { "true" } else { "false" }),
        Json::List(items) if items.is_empty() => out.push_str("[]"),
        Json::List(items) => {
            out.push_str("[\n");
            for (i, item) in items.iter().enumerate() {
                out.push_str(&pad(depth + 1));
                write_json(out, item, depth + 1);
                out.push_str(if i + 1 < items.len() { ",\n" } else { "\n" });
            }
            out.push_str(&pad(depth));
            out.push(']');
        }
        Json::Object(fields) => {
            out.push_str("{\n");
            for (i, (key, item)) in fields.iter().enumerate() {
                out.push_str(&format!("{}\"{key}\": ", pad(depth + 1)));
                write_json(out, item, depth + 1);
                out.push_str(if i + 1 < fields.len() { ",\n" } else { "\n" });
            }
            out.push_str(&pad(depth));
            out.push('}');
        }
    }
}

fn inspect() -> Result<String, String> {
    let rect = |r: &Rect4| Json::List(r.iter().map(|&n| Json::Number(n as i64)).collect());
    let monitors = monitors()?
        .iter()
        .map(|m| Json::Object(vec![("device", Json::Text(m.device.clone())), ("rect", rect(&m.rect)), ("work", rect(&m.work))]))
        .collect();
    let windows = windows(&mut Exes::new())?
        .iter()
        .map(|win| {
            Json::Object(vec![
                ("hwnd", Json::Number(win.hwnd as i64)),
                ("exe", Json::Text(win.exe.clone())),
                ("window_class", Json::Text(win.class.clone())),
                ("title", Json::Text(win.title.clone())),
                ("bounds", rect(&win.bounds)),
                ("minimized", Json::Flag(win.minimized)),
                ("maximized", Json::Flag(win.maximized)),
            ])
        })
        .collect();
    let mut out = String::new();
    write_json(&mut out, &Json::Object(vec![("monitors", Json::List(monitors)), ("windows", Json::List(windows))]), 0);
    Ok(out)
}

// ---- watch-taskbar: hidden taskbar buttons, and borders that stay the colour they were given ----

struct Borders {
    current: Value,
    pending: Vec<Instant>,
}

thread_local! {
    static BORDERS: RefCell<Borders> = const { RefCell::new(Borders { current: Value::Null, pending: Vec::new() }) };
}

fn repaint_borders(profile: &Value) {
    let Ok(available) = windows(&mut Exes::new()) else { return };
    let Ok(saved_all) = saved_windows(profile) else { return };
    for saved in saved_all {
        if let (Some(color), (Some(win), _)) = (border_color(saved), find(saved, &available)) {
            let _ = appearance_one(win.hwnd, "34", color, true);
        }
    }
}

unsafe extern "system" fn focus_changed(_hook: HWINEVENTHOOK, _event: u32, _hwnd: HWND, _object: i32, _child: i32, _thread: u32, _time: u32) {
    // Windows and Electron repaint both the activated and deactivated
    // frames. Apply immediately, then after their queued frame updates.
    BORDERS.with(|cell| {
        if let Ok(mut borders) = cell.try_borrow_mut() {
            repaint_borders(&borders.current);
            let moment = Instant::now();
            borders.pending = [40, 150, 350].iter().map(|&ms| moment + Duration::from_millis(ms)).collect();
        }
    });
}

fn pump_messages() {
    let mut message = MSG::default();
    unsafe {
        while PeekMessageW(&mut message, None, 0, 0, PM_REMOVE).as_bool() {
            let _ = TranslateMessage(&message);
            DispatchMessageW(&message);
        }
    }
}

fn watch_taskbar(profile: Value, path: &Path) -> Result<(), String> {
    let Some(_instance) = pepsi::single_instance(pepsi::mutex::TASKBAR_BUTTONS) else { return Ok(()) };
    BORDERS.with(|cell| cell.borrow_mut().current = profile);
    let hook = unsafe { SetWinEventHook(3, 3, None, Some(focus_changed), 0, 0, 0) }; // EVENT_SYSTEM_FOREGROUND
    let mut next_scan = Instant::now();
    let outcome = loop {
        pump_messages();
        let moment = Instant::now();
        BORDERS.with(|cell| {
            let mut borders = cell.borrow_mut();
            if borders.pending.first().is_some_and(|due| moment >= *due) {
                borders.pending.remove(0);
                repaint_borders(&borders.current);
            }
        });
        if moment >= next_scan {
            // A profile caught half-written is skipped; the last good one stays in use.
            if let Ok(fresh) = load(path) {
                BORDERS.with(|cell| cell.borrow_mut().current = fresh);
            }
            let scan = BORDERS.with(|cell| {
                let borders = cell.borrow();
                taskbar_buttons(&borders.current, &mut Exes::new())?;
                Ok::<bool, String>(saved_windows(&borders.current)?.iter().any(|saved| truthy(saved.get("hide_taskbar_button"))))
            });
            match scan {
                Err(error) => break Err(error),
                Ok(false) => break Ok(()),
                Ok(true) => next_scan = moment + Duration::from_secs(1),
            }
        }
        let due = BORDERS.with(|cell| cell.borrow().pending.first().copied()).map_or(next_scan, |pending| pending.min(next_scan));
        let wait = due.saturating_duration_since(Instant::now()).as_millis() as u32;
        if wait > 0 {
            unsafe { MsgWaitForMultipleObjects(None, false, wait + 1, QS_ALLINPUT) };
        }
    };
    if !hook.is_invalid() {
        unsafe {
            let _ = UnhookWinEvent(hook);
        }
    }
    outcome
}

// ---- watch: the lock itself ----

fn watch(mut profile: Value, path: &Path, lock_stop: &Path, interval: f64) -> Result<(), String> {
    let Some(_instance) = pepsi::single_instance(pepsi::mutex::LAYOUT_LOCK) else { return Ok(()) };
    let _ = std::fs::remove_file(lock_stop);
    say("Layout locked. Run Unlock layout.cmd to stop.");
    let pause = Duration::from_secs_f64(interval.max(0.5));
    let (mut state, mut previous): (State, Option<Vec<String>>) = (State::default(), None);
    let mut passes = 0u32;
    loop {
        passes = passes.saturating_add(1);
        if passes == 4 {
            pepsi::release_startup_memory(); // every path has run by now
        }
        if lock_stop.exists() {
            hide_taskbars(&profile, true); // Unlocking gives the taskbars back.
            return Ok(());
        }
        // Never fight a drag/resize. Wait for the next full interval after release.
        let dragging = [1, 2].iter().any(|&button| unsafe { GetAsyncKeyState(button) } as u16 & 0x8000 != 0);
        if !dragging {
            let mut exes = Exes::new();
            let messages = match load(path) {
                Ok(fresh) => {
                    profile = fresh;
                    hide_taskbars(&profile, false);
                    // A disconnected monitor is waited through.
                    restore(&mut state, &profile, false, true, &mut exes).unwrap_or_else(|error| vec![error])
                }
                Err(error) => vec![error], // caught half-written; the next pass reads it again
            };
            if previous.as_ref() != Some(&messages) {
                for message in &messages {
                    say(message);
                }
                previous = Some(messages);
            }
            // Windows that have closed are forgotten, so a reused handle starts clean.
            if state.nearest.len() + state.regions.len() > 64 {
                state.nearest.clear();
                state.regions.clear();
            }
        }
        std::thread::sleep(pause);
    }
}

// ---- the command line ----

struct Args {
    command: String,
    profile: PathBuf,
    dry_run: bool,
    interval: f64,
}

fn usage(problem: &str) -> ! {
    let _ = writeln!(
        std::io::stderr(),
        "usage: layout_lock {{{}}} [--profile PATH] [--dry-run] [--interval SECONDS]\nlayout_lock: error: {problem}",
        COMMANDS.join(",")
    );
    std::process::exit(2);
}

fn parse_args() -> Args {
    let mut args = Args { command: String::new(), profile: pepsi::base_dir().join("left-monitor.json"), dry_run: false, interval: 2.0 };
    let mut given = std::env::args().skip(1);
    while let Some(word) = given.next() {
        let (name, inline) = match word.split_once('=') {
            Some((name, value)) if name.starts_with("--") => (name.to_string(), Some(value.to_string())),
            _ => (word.clone(), None),
        };
        let mut value = |name: &str| inline.clone().or_else(|| given.next()).unwrap_or_else(|| usage(&format!("argument {name}: expected one argument")));
        match name.as_str() {
            "--dry-run" => args.dry_run = true,
            "--profile" => args.profile = PathBuf::from(value("--profile")),
            "--interval" => {
                let text = value("--interval");
                args.interval = text.parse().unwrap_or_else(|_| usage(&format!("argument --interval: invalid float value: '{text}'")));
            }
            _ if name.starts_with('-') => usage(&format!("unrecognized arguments: {word}")),
            _ if args.command.is_empty() => args.command = word,
            _ => usage(&format!("unrecognized arguments: {word}")),
        }
    }
    if PYTHON_ONLY.contains(&args.command.as_str()) {
        let _ = writeln!(std::io::stderr(), "'{}' is done by screen_layout.py:  python screen_layout.py {}", args.command, args.command);
        std::process::exit(2);
    }
    if !COMMANDS.contains(&args.command.as_str()) {
        usage(&format!("argument command: invalid choice: '{}'", args.command));
    }
    args
}

fn run(args: &Args) -> Result<(), String> {
    let lock_stop = args.profile.with_file_name("layout-lock.stop");
    match args.command.as_str() {
        "unlock" => {
            std::fs::OpenOptions::new().create(true).append(true).open(&lock_stop).map_err(|e| e.to_string())?;
            say("Layout unlocked.");
            return Ok(());
        }
        "inspect" => {
            say(&inspect()?);
            return Ok(());
        }
        _ => {}
    }
    let profile = load(&args.profile)?;
    if profile.get("version").and_then(Value::as_i64) != Some(1) {
        return Err("Unsupported profile version.".to_string());
    }
    match args.command.as_str() {
        "show-taskbars" => {
            hide_taskbars(&profile, true);
            say("Hidden taskbars are shown again. A running layout lock hides them again; unlock it first.");
            Ok(())
        }
        "watch-taskbar" => watch_taskbar(profile, &args.profile),
        command if command == "restore" || args.dry_run => {
            for message in restore(&mut State::default(), &profile, args.dry_run, false, &mut Exes::new())? {
                say(&message);
            }
            say(if args.dry_run { "Preview complete." } else { "Layout restored for matched windows. See any skips/errors above." });
            Ok(())
        }
        _ => watch(profile, &args.profile, &lock_stop, args.interval),
    }
}

fn main() {
    pepsi::attach_parent_console();
    let crash_log = pepsi::base_dir().join("layout-lock-error.log");
    pepsi::log_panics(crash_log.clone(), false);
    unsafe {
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let _ = CoInitializeEx(None, COINIT_APARTMENTTHREADED);
    }
    let args = parse_args();
    if let Err(error) = run(&args) {
        let _ = writeln!(std::io::stderr(), "Error: {error}");
        if args.command.starts_with("watch") && !args.dry_run {
            pepsi::record_crash(&crash_log, &format!("{}: {error}", args.command));
        }
        std::process::exit(1);
    }
}
