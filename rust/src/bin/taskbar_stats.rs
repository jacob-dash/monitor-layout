//! Live hardware stats drawn inside the main monitor's taskbar, left of its tray icons and clock.
//!
//! The strip is click-through: the mouse reaches the taskbar underneath as if the strip were not there.
//! The native twin of ../../taskbar_stats.py: same mutex, same stop file, same logs.
//!
//!   taskbar_stats.exe          run (a second copy exits at once)
//!   taskbar_stats.exe --stop   ask the running copy to leave
//!   taskbar_stats.exe --dump   print the figures once (label, value, meter percent) and exit
#![windows_subsystem = "windows"]

use std::cell::RefCell;
use std::ffi::c_void;
use std::mem::{size_of, zeroed};
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use pepsi::{attach_parent_console, base_dir, log_line, log_panics, mutex, record_crash, single_instance, wide};
use windows::core::{PCSTR, PCWSTR};
use windows::Win32::Foundation::{COLORREF, FILETIME, HMODULE, HWND, LPARAM, LRESULT, POINT, RECT, SIZE, WPARAM};
use windows::Win32::Graphics::Dwm::{DwmGetWindowAttribute, DWMWA_CLOAKED};
use windows::Win32::Graphics::Gdi::{
    BeginPaint, BitBlt, CreateCompatibleBitmap, CreateCompatibleDC, CreateFontW, CreateSolidBrush, DeleteDC,
    DeleteObject, EndPaint, FillRect, GetDC, GetMonitorInfoW, GetPixel, GetTextExtentPoint32W, MonitorFromPoint,
    MonitorFromWindow, ReleaseDC, SelectObject, SetBkMode, SetTextColor, TextOutW, HBITMAP, HDC, HFONT, HGDIOBJ,
    MONITORINFO, MONITOR_DEFAULTTONEAREST, MONITOR_DEFAULTTOPRIMARY, PAINTSTRUCT, SRCCOPY, TRANSPARENT,
};
use windows::Win32::NetworkManagement::IpHelper::{
    GetAdaptersAddresses, GetIfEntry2, GET_ADAPTERS_ADDRESSES_FLAGS, IP_ADAPTER_ADDRESSES_LH, MIB_IF_ROW2,
};
use windows::Win32::Storage::FileSystem::{GetDiskFreeSpaceExW, GetDriveTypeW, GetLogicalDrives};
use windows::Win32::System::LibraryLoader::{GetModuleHandleW, GetProcAddress, LoadLibraryExW, LOAD_LIBRARY_SEARCH_SYSTEM32};
use windows::Win32::System::SystemInformation::{GetTickCount64, GlobalMemoryStatusEx, MEMORYSTATUSEX};
use windows::Win32::System::Threading::GetSystemTimes;
use windows::Win32::UI::HiDpi::{SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2};
use windows::Win32::UI::WindowsAndMessaging::*;

const TEXT: COLORREF = rgb(0xf3, 0xf3, 0xf3);
const MUTED: COLORREF = rgb(0x9d, 0x9d, 0x9d);
const TRACK: COLORREF = rgb(0x3d, 0x3d, 0x3d);
const ACCENT: COLORREF = rgb(0xd9, 0x77, 0x57);
const WARN: COLORREF = rgb(0xd9, 0xa6, 0x57);
const BAD: COLORREF = rgb(0xe0, 0x6c, 0x6c);
const BACKGROUND: COLORREF = rgb(0x20, 0x20, 0x20);
const TRAY_INSET: f64 = 215.0; // logical pixels: room kept for the tray icons and clock
const GAP: f64 = 26.0; // logical pixels: space between stats
const GIB: f64 = 1024.0 * 1024.0 * 1024.0;
const CLASS: &str = "PepsiTaskbarStats";
const TIMER: usize = 1;
const NO_MOVE_SIZE_ACTIVATE: SET_WINDOW_POS_FLAGS = SET_WINDOW_POS_FLAGS(0x0013);
const NO_WINDOW: u32 = 0x0800_0000; // CREATE_NO_WINDOW

const fn rgb(r: u8, g: u8, b: u8) -> COLORREF {
    COLORREF(r as u32 | (g as u32) << 8 | (b as u32) << 16)
}

fn level(percent: f64) -> COLORREF {
    if percent >= 90.0 { BAD } else if percent >= 70.0 { WARN } else { ACCENT }
}

fn rate(bytes_per_second: f64) -> String {
    if bytes_per_second >= 1024.0 * 1024.0 {
        format!("{:.1} MB/s", bytes_per_second / (1024.0 * 1024.0))
    } else {
        format!("{:.0} KB/s", bytes_per_second / 1024.0)
    }
}

fn uptime(seconds: u64) -> String {
    let (days, rest) = (seconds / 86400, seconds % 86400);
    let days = if days > 0 { format!("{days}d ") } else { String::new() };
    format!("{days}{}h {}m", rest / 3600, rest % 3600 / 60)
}

fn round(value: f64) -> i32 {
    value.round_ties_even() as i32
}

// ---- the figures ----

/// One stat: its label, its value, the widest value to leave room for, and a meter percent if it has one.
struct Module {
    label: String,
    value: String,
    widest: &'static str,
    meter: Option<f64>,
}

type Reading = [f64; 4]; // load %, temperature C, memory used MiB, memory total MiB

#[repr(C)]
struct NvmlUtilization {
    gpu: u32,
    memory: u32,
}
#[repr(C)]
struct NvmlMemory {
    total: u64,
    free: u64,
    used: u64,
}
#[repr(C)]
struct NvmlMemoryV2 {
    version: u32,
    total: u64,
    reserved: u64,
    free: u64,
    used: u64,
}

/// The NVIDIA driver's own library, asked directly: no nvidia-smi program is started.
struct Nvml {
    device: *mut c_void,
    utilization: unsafe extern "C" fn(*mut c_void, *mut NvmlUtilization) -> i32,
    temperature: unsafe extern "C" fn(*mut c_void, i32, *mut u32) -> i32,
    memory_v2: Option<unsafe extern "C" fn(*mut c_void, *mut NvmlMemoryV2) -> i32>,
    memory: Option<unsafe extern "C" fn(*mut c_void, *mut NvmlMemory) -> i32>,
}

impl Nvml {
    fn load() -> Option<Nvml> {
        unsafe {
            let name = wide("nvml.dll");
            let library: HMODULE = LoadLibraryExW(PCWSTR(name.as_ptr()), None, LOAD_LIBRARY_SEARCH_SYSTEM32).ok()?;
            let find = |symbol: &[u8]| GetProcAddress(library, PCSTR(symbol.as_ptr())).map(|f| f as usize);
            let init: unsafe extern "C" fn() -> i32 = std::mem::transmute(find(b"nvmlInit_v2\0")?);
            let by_index: unsafe extern "C" fn(u32, *mut *mut c_void) -> i32 =
                std::mem::transmute(find(b"nvmlDeviceGetHandleByIndex_v2\0")?);
            let utilization = std::mem::transmute(find(b"nvmlDeviceGetUtilizationRates\0")?);
            let temperature = std::mem::transmute(find(b"nvmlDeviceGetTemperature\0")?);
            let memory_v2 = find(b"nvmlDeviceGetMemoryInfo_v2\0").map(|f| std::mem::transmute(f));
            let memory = find(b"nvmlDeviceGetMemoryInfo\0").map(|f| std::mem::transmute(f));
            if memory_v2.is_none() && memory.is_none() {
                return None;
            }
            if init() != 0 {
                return None;
            }
            let mut device = std::ptr::null_mut();
            if by_index(0, &mut device) != 0 || device.is_null() {
                return None;
            }
            let nvml = Nvml { device, utilization, temperature, memory_v2, memory };
            nvml.read().map(|_| nvml) // only trusted once it has answered
        }
    }

    fn read(&self) -> Option<Reading> {
        const MIB: f64 = 1024.0 * 1024.0;
        unsafe {
            let mut load = NvmlUtilization { gpu: 0, memory: 0 };
            if (self.utilization)(self.device, &mut load) != 0 {
                return None;
            }
            let mut heat = 0u32;
            if (self.temperature)(self.device, 0, &mut heat) != 0 {
                return None;
            }
            // The newer call leaves the driver's reserved memory out of "used", as nvidia-smi does.
            if let Some(ask) = self.memory_v2 {
                let mut memory: NvmlMemoryV2 = zeroed();
                memory.version = size_of::<NvmlMemoryV2>() as u32 | 2 << 24;
                if ask(self.device, &mut memory) == 0 && memory.total > 0 {
                    return Some([load.gpu as f64, heat as f64, memory.used as f64 / MIB, memory.total as f64 / MIB]);
                }
            }
            let mut memory: NvmlMemory = zeroed();
            if (self.memory?)(self.device, &mut memory) != 0 || memory.total == 0 {
                return None;
            }
            Some([load.gpu as f64, heat as f64, memory.used as f64 / MIB, memory.total as f64 / MIB])
        }
    }
}

/// The old way, for a PC whose driver library cannot be loaded: nvidia-smi every two seconds, on its own thread.
fn nvidia_smi() -> Option<Reading> {
    let mut child = Command::new("nvidia-smi")
        .args(["--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .creation_flags(NO_WINDOW)
        .spawn()
        .ok()?;
    let started = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) if started.elapsed() < Duration::from_secs(5) => std::thread::sleep(Duration::from_millis(50)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return None;
            }
        }
    }
    let output = child.wait_with_output().ok()?;
    let text = String::from_utf8_lossy(&output.stdout);
    let values: Vec<f64> = text.lines().next()?.split(',').map(|v| v.trim().parse::<f64>()).collect::<Result<_, _>>().ok()?;
    if values.len() != 4 || values[3] <= 0.0 {
        return None;
    }
    Some([values[0], values[1], values[2], values[3]])
}

enum Gpu {
    Nvml(Nvml),
    Smi(Arc<Mutex<Option<Reading>>>),
}

impl Gpu {
    fn new() -> Gpu {
        if let Some(nvml) = Nvml::load() {
            return Gpu::Nvml(nvml);
        }
        let latest = Arc::new(Mutex::new(None));
        let shared = latest.clone();
        std::thread::spawn(move || loop {
            let reading = nvidia_smi();
            *shared.lock().unwrap() = reading;
            std::thread::sleep(Duration::from_secs(2));
        });
        Gpu::Smi(latest)
    }

    fn read(&self) -> Option<Reading> {
        match self {
            Gpu::Nvml(nvml) => nvml.read(),
            Gpu::Smi(latest) => *latest.lock().unwrap(),
        }
    }

    fn source(&self) -> &'static str {
        match self {
            Gpu::Nvml(_) => "nvml.dll",
            Gpu::Smi(_) => "nvidia-smi",
        }
    }
}

fn filetime(time: FILETIME) -> u64 {
    (time.dwHighDateTime as u64) << 32 | time.dwLowDateTime as u64
}

/// (idle, total) processor time so far, in 100 ns units, over all processors.
fn cpu_times() -> (u64, u64) {
    let (mut idle, mut kernel, mut user) = (FILETIME::default(), FILETIME::default(), FILETIME::default());
    unsafe {
        let _ = GetSystemTimes(Some(&mut idle), Some(&mut kernel), Some(&mut user));
    }
    (filetime(idle), filetime(kernel) + filetime(user)) // kernel time includes idle time
}

/// (received, sent) bytes so far, summed over the network adapters Windows lists (as psutil does).
fn network_totals() -> (u64, u64) {
    let mut size = 16 * 1024u32;
    let mut buffer: Vec<u64> = Vec::new();
    unsafe {
        for _ in 0..4 {
            buffer = vec![0u64; size as usize / 8 + 1];
            let first = buffer.as_mut_ptr() as *mut IP_ADAPTER_ADDRESSES_LH;
            match GetAdaptersAddresses(0, GET_ADAPTERS_ADDRESSES_FLAGS(0), None, Some(first), &mut size) {
                0 => break,
                111 => continue, // ERROR_BUFFER_OVERFLOW: size now holds what is needed
                _ => return (0, 0),
            }
        }
        let (mut received, mut sent) = (0u64, 0u64);
        let mut adapter = buffer.as_ptr() as *const IP_ADAPTER_ADDRESSES_LH;
        while !adapter.is_null() {
            let mut row: MIB_IF_ROW2 = zeroed();
            row.InterfaceIndex = (*adapter).Anonymous1.Anonymous.IfIndex;
            if GetIfEntry2(&mut row).0 == 0 {
                received = received.wrapping_add(row.InOctets);
                sent = sent.wrapping_add(row.OutOctets);
            }
            adapter = (*adapter).Next;
        }
        (received, sent)
    }
}

struct Disk {
    device: String,
    free: u64,
    total: u64,
}

fn fixed_disks() -> Vec<Disk> {
    let mut disks = Vec::new();
    unsafe {
        let present = GetLogicalDrives();
        for letter in 0..26u8 {
            if present & 1 << letter == 0 {
                continue;
            }
            let device = format!("{}:", (b'A' + letter) as char);
            let root = wide(&format!("{device}\\"));
            if GetDriveTypeW(PCWSTR(root.as_ptr())) != 3 {
                continue; // DRIVE_FIXED only
            }
            let (mut total, mut free) = (0u64, 0u64);
            if GetDiskFreeSpaceExW(PCWSTR(root.as_ptr()), None, Some(&mut total), Some(&mut free)).is_ok() && total > 0 {
                disks.push(Disk { device, free, total });
            }
        }
    }
    disks
}

struct Sampler {
    gpu: Gpu,
    cpu: (u64, u64),
    network: (u64, u64),
    network_time: Instant,
    disks: Vec<Disk>,
    disk_refresh: Option<Instant>,
}

impl Sampler {
    fn new() -> Sampler {
        Sampler {
            gpu: Gpu::new(),
            cpu: cpu_times(),
            network: network_totals(),
            network_time: Instant::now(),
            disks: Vec::new(),
            disk_refresh: None,
        }
    }

    fn modules(&mut self) -> Vec<Module> {
        let (now, counters) = (Instant::now(), network_totals());
        let elapsed = now.duration_since(self.network_time).as_secs_f64().max(0.001);
        let down = counters.0.saturating_sub(self.network.0) as f64 / elapsed;
        let up = counters.1.saturating_sub(self.network.1) as f64 / elapsed;
        self.network = counters;
        self.network_time = now;
        if self.disk_refresh.is_none_or(|due| now >= due) {
            self.disks = fixed_disks();
            self.disk_refresh = Some(now + Duration::from_secs(30));
        }
        let times = cpu_times();
        let (idle, total) = (times.0.saturating_sub(self.cpu.0), times.1.saturating_sub(self.cpu.1));
        self.cpu = times;
        let cpu = if total > 0 { (total.saturating_sub(idle)) as f64 / total as f64 * 100.0 } else { 0.0 };
        let mut memory = MEMORYSTATUSEX { dwLength: size_of::<MEMORYSTATUSEX>() as u32, ..Default::default() };
        unsafe {
            let _ = GlobalMemoryStatusEx(&mut memory);
        }
        let (ram_total, ram_used) = (memory.ullTotalPhys as f64, memory.ullTotalPhys.saturating_sub(memory.ullAvailPhys) as f64);

        let module = |label: &str, value: String, widest: &'static str, meter: Option<f64>| Module { label: label.to_string(), value, widest, meter };
        let mut result = vec![module("CPU", format!("{cpu:.0}%"), "100%", Some(cpu))];
        if let Some([load, heat, used, total]) = self.gpu.read() {
            result.push(module("GPU", format!("{load:.0}%  {heat:.0}°C"), "100%  88°C", Some(load)));
            result.push(module("VRAM", format!("{:.1} / {:.0} GB", used / 1024.0, total / 1024.0), "88.8 / 88 GB", Some(used / total * 100.0)));
        }
        let ram_percent = if ram_total > 0.0 { ram_used / ram_total * 100.0 } else { 0.0 };
        result.push(module("RAM", format!("{:.1} / {:.0} GB", ram_used / GIB, ram_total / GIB), "888.8 / 888 GB", Some(ram_percent)));
        for disk in &self.disks {
            let used = (disk.total - disk.free.min(disk.total)) as f64 / disk.total as f64 * 100.0;
            result.push(module(&disk.device, format!("{:.0} GB free", disk.free as f64 / GIB), "8888 GB free", Some(used)));
        }
        result.push(module("DOWN", rate(down), "888.8 MB/s", None));
        result.push(module("UP", rate(up), "888.8 MB/s", None));
        result.push(module("UPTIME", uptime(unsafe { GetTickCount64() } / 1000), "88d 23h 59m", None));
        result
    }
}

// ---- windows ----

fn window_rect(hwnd: HWND) -> Option<RECT> {
    let mut rect = RECT::default();
    unsafe { GetWindowRect(hwnd, &mut rect).ok().map(|_| rect) }
}

fn class_name(hwnd: HWND) -> String {
    let mut name = [0u16; 64];
    let length = unsafe { GetClassNameW(hwnd, &mut name) }.max(0) as usize;
    String::from_utf16_lossy(&name[..length])
}

fn ex_style(hwnd: HWND) -> isize {
    unsafe { GetWindowLongPtrW(hwnd, GWL_EXSTYLE) }
}

fn topmost(hwnd: HWND) -> bool {
    ex_style(hwnd) & 0x0000_0008 != 0
}

fn visible(hwnd: HWND) -> bool {
    unsafe { IsWindowVisible(hwnd).as_bool() }
}

/// The window directly above this one in the window stack, or null.
fn window_above(hwnd: HWND) -> HWND {
    unsafe { GetWindow(hwnd, GW_HWNDPREV).unwrap_or_default() }
}

fn is_null(hwnd: HWND) -> bool {
    hwnd.0.is_null()
}

struct Search {
    monitor: RECT,
    found: Option<HWND>,
}

unsafe extern "system" fn visit(hwnd: HWND, data: LPARAM) -> windows::core::BOOL {
    let search = &mut *(data.0 as *mut Search);
    if search.found.is_none() && matches!(class_name(hwnd).as_str(), "Shell_TrayWnd" | "Shell_SecondaryTrayWnd") && visible(hwnd) {
        if let Some(bar) = window_rect(hwnd) {
            let (x, y) = ((bar.left + bar.right) as f64 / 2.0, (bar.top + bar.bottom) as f64 / 2.0);
            let m = search.monitor;
            if m.left as f64 <= x && x < m.right as f64 && m.top as f64 <= y && y < m.bottom as f64 {
                search.found = Some(hwnd);
            }
        }
    }
    true.into()
}

/// The taskbar of the main monitor: the one whose origin is the desktop origin.
fn find_taskbar() -> Option<HWND> {
    unsafe {
        let mut info = MONITORINFO { cbSize: size_of::<MONITORINFO>() as u32, ..Default::default() };
        if !GetMonitorInfoW(MonitorFromPoint(POINT { x: 0, y: 0 }, MONITOR_DEFAULTTOPRIMARY), &mut info).as_bool() {
            return None;
        }
        let mut search = Search { monitor: info.rcMonitor, found: None };
        let _ = EnumWindows(Some(visit), LPARAM(&mut search as *mut Search as isize));
        search.found
    }
}

struct Strip {
    hwnd: HWND,
    taskbar: HWND,
    stop: PathBuf,
    trace: PathBuf,
    seen: Option<(bool, bool, bool)>,
    placed: Option<(f64, i32, i32, i32, i32)>,
    ticks: u64,
    stopped: bool,
    background: COLORREF,
    label_font: HFONT,
    value_font: HFONT,
    canvas: HDC,
    bitmap: HBITMAP,
    blank: HGDIOBJ, // the bitmap the canvas came with, put back before the canvas is deleted
    canvas_size: (i32, i32),
}

thread_local! {
    static STRIP: RefCell<Option<Strip>> = const { RefCell::new(None) };
    static SAMPLER: RefCell<Option<Sampler>> = const { RefCell::new(None) };
}

fn font(pixels: i32, face: &str) -> HFONT {
    let face = wide(face);
    unsafe {
        CreateFontW(
            -pixels, 0, 0, 0, 400, 0, 0, 0,
            windows::Win32::Graphics::Gdi::DEFAULT_CHARSET,
            windows::Win32::Graphics::Gdi::OUT_DEFAULT_PRECIS,
            windows::Win32::Graphics::Gdi::CLIP_DEFAULT_PRECIS,
            windows::Win32::Graphics::Gdi::CLEARTYPE_QUALITY,
            0,
            PCWSTR(face.as_ptr()),
        )
    }
}

impl Strip {
    fn trace(&self, text: &str) {
        log_line(&self.trace, text);
    }

    fn measure(&self, font: HFONT, text: &str) -> SIZE {
        let text: Vec<u16> = text.encode_utf16().collect();
        let mut size = SIZE::default();
        unsafe {
            SelectObject(self.canvas, font.into());
            let _ = GetTextExtentPoint32W(self.canvas, &text, &mut size);
        }
        size
    }

    /// A focused fullscreen window (a borderless game such as WoW) on the taskbar's monitor stays above the
    /// taskbar. Windows sometimes leaves the taskbar on top after focus visits another window and comes back;
    /// this puts the game back on top of its band, without moving focus.
    fn keep_fullscreen_on_top(&self) {
        unsafe {
            let game = GetForegroundWindow();
            if is_null(game) || game == self.taskbar || game == self.hwnd {
                return;
            }
            if matches!(class_name(game).as_str(), "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd") {
                return;
            }
            let mut info = MONITORINFO { cbSize: size_of::<MONITORINFO>() as u32, ..Default::default() };
            if !GetMonitorInfoW(MonitorFromWindow(self.taskbar, MONITOR_DEFAULTTONEAREST), &mut info).as_bool() {
                return;
            }
            let Some(rect) = window_rect(game) else { return };
            let screen = info.rcMonitor;
            if rect.left > screen.left || rect.top > screen.top || rect.right < screen.right || rect.bottom < screen.bottom {
                return; // not covering the whole monitor
            }
            let mut above = window_above(game); // walk up from the game: is the taskbar or the strip above it?
            while !is_null(above) {
                if above == self.taskbar || above == self.hwnd {
                    let _ = SetWindowPos(game, Some(HWND_TOP), 0, 0, 0, 0, NO_MOVE_SIZE_ACTIVATE);
                    self.trace("fullscreen window was under the taskbar; raised it back on top");
                    return;
                }
                above = window_above(above);
            }
        }
    }

    /// Sit directly above the taskbar in the window stack and nowhere higher, so whatever covers the taskbar
    /// (a fullscreen video or game, a flyout, a menu) covers the strip too. Hidden while the taskbar is.
    fn follow_taskbar(&mut self) {
        unsafe {
            self.keep_fullscreen_on_top();
            let mut cloaked = 0u32;
            let _ = DwmGetWindowAttribute(self.taskbar, DWMWA_CLOAKED, &mut cloaked as *mut u32 as *mut c_void, size_of::<u32>() as u32);
            let (bar_shown, bar_top) = (visible(self.taskbar) && cloaked == 0, topmost(self.taskbar));
            let mut above = window_above(self.taskbar);
            let seen = (bar_shown, bar_top, above == self.hwnd);
            if Some(seen) != self.seen {
                let mut title = [0u16; 80];
                let length = GetWindowTextW(GetForegroundWindow(), &mut title).max(0) as usize;
                let (yes, title) = (|flag: bool| if flag { "True" } else { "False" }, String::from_utf16_lossy(&title[..length]));
                self.trace(&format!(
                    "taskbar shown={} topmost={}; strip directly above it={}; focused window: '{}'",
                    yes(bar_shown), yes(bar_top), yes(above == self.hwnd), title
                ));
                self.seen = Some(seen);
            }
            if !bar_shown {
                if visible(self.hwnd) {
                    let _ = ShowWindow(self.hwnd, SW_HIDE);
                }
                return;
            }
            if !visible(self.hwnd) {
                let _ = ShowWindow(self.hwnd, SW_SHOWNOACTIVATE); // show without taking focus
            }
            if above == self.hwnd && topmost(self.hwnd) == bar_top {
                return;
            }
            if topmost(self.hwnd) && !bar_top {
                let _ = SetWindowPos(self.hwnd, Some(HWND_NOTOPMOST), 0, 0, 0, 0, NO_MOVE_SIZE_ACTIVATE); // the taskbar dropped back: so does the strip
                above = window_above(self.taskbar);
                if above == self.hwnd {
                    return;
                }
            }
            // Going in behind the window above the taskbar puts the strip between the two. When that window is in
            // the other band (topmost or not), the top of the taskbar's own band is the same place.
            let after = if !is_null(above) && topmost(above) == bar_top {
                above
            } else if bar_top {
                HWND_TOPMOST
            } else {
                HWND_TOP
            };
            let _ = SetWindowPos(self.hwnd, Some(after), 0, 0, 0, 0, NO_MOVE_SIZE_ACTIVATE);
        }
    }

    /// One second's work. Returns false when the strip should be taken down (stop asked, or the taskbar gone).
    fn tick(&mut self, sampler: &mut Sampler) -> bool {
        unsafe {
            if self.stop.exists() || !IsWindow(Some(self.taskbar)).as_bool() {
                self.stopped = self.stop.exists(); // A vanished taskbar means Explorer restarted; main() reattaches.
                return false;
            }
            let Some(bar) = window_rect(self.taskbar) else { return true };
            let scale = (bar.bottom - bar.top) as f64 / 48.0;
            let modules = sampler.modules();
            if self.placed.is_none_or(|placed| placed.0 != scale) {
                let _ = DeleteObject(self.label_font.into());
                let _ = DeleteObject(self.value_font.into());
                self.label_font = font(round(10.0 * scale), "Segoe UI");
                self.value_font = font(round(13.0 * scale), "Segoe UI Semibold");
            }
            let gap = round(GAP * scale);
            let widths: Vec<i32> = modules
                .iter()
                .map(|module| self.measure(self.value_font, module.widest).cx.max(self.measure(self.label_font, &module.label).cx))
                .collect();
            let (width, height) = (widths.iter().sum::<i32>() + gap * widths.len() as i32, bar.bottom - bar.top - 3);
            let target = (scale, bar.right - round(TRAY_INSET * scale) - width, bar.top + 2, width, height);
            let wanted = RECT { left: target.1, top: target.2, right: target.1 + width, bottom: target.2 + height };
            if Some(target) != self.placed || window_rect(self.hwnd) != Some(wanted) {
                // Size and place only; follow_taskbar sets the stacking.
                let _ = SetWindowPos(self.hwnd, None, target.1, target.2, width, height, SWP_NOACTIVATE | SWP_NOZORDER);
                self.placed = Some(target);
            }
            self.follow_taskbar();
            if self.ticks % 10 == 9 {
                // No taskbar there right now (display asleep) is not a move; wait for it.
                if find_taskbar().is_some_and(|found| found != self.taskbar) {
                    self.trace("the main monitor has a new taskbar; reattaching");
                    return false; // main() builds a fresh strip on the new taskbar
                }
            }
            if self.ticks % 5 == 0 {
                // Match the taskbar's own shade, read from the strip just left of the stats.
                let screen = GetDC(None);
                let color = GetPixel(screen, target.1 - 4, bar.top + (bar.bottom - bar.top) / 2);
                ReleaseDC(None, screen);
                if color.0 != 0xffff_ffff {
                    self.background = color;
                }
            }
            self.ticks += 1;
            self.draw(&modules, &widths, gap, width, height, scale);
            if self.ticks == 10 {
                pepsi::release_startup_memory(); // the graphics library and fonts are loaded by now
            }
            true
        }
    }

    fn draw(&mut self, modules: &[Module], widths: &[i32], gap: i32, width: i32, height: i32, scale: f64) {
        unsafe {
            if self.canvas_size != (width, height) && width > 0 && height > 0 {
                let screen = GetDC(None);
                let bitmap = CreateCompatibleBitmap(screen, width, height);
                ReleaseDC(None, screen);
                SelectObject(self.canvas, bitmap.into());
                let _ = DeleteObject(self.bitmap.into());
                self.bitmap = bitmap;
                self.canvas_size = (width, height);
            }
            let fill = |left: i32, top: i32, right: i32, bottom: i32, color: COLORREF| {
                let brush = CreateSolidBrush(color);
                FillRect(self.canvas, &RECT { left, top, right, bottom }, brush);
                let _ = DeleteObject(brush.into());
            };
            fill(0, 0, width, height, self.background);
            SetBkMode(self.canvas, TRANSPARENT);
            let text = |x: i32, middle: f64, words: &str, color: COLORREF, font: HFONT| {
                let tall = self.measure(font, words).cy; // also selects the font
                let words: Vec<u16> = words.encode_utf16().collect();
                SetTextColor(self.canvas, color);
                let _ = TextOutW(self.canvas, x, round(middle - tall as f64 / 2.0), &words);
            };
            let mut x = gap / 2;
            for (module, &size) in modules.iter().zip(widths) {
                text(x, height as f64 * 0.27, &module.label, MUTED, self.label_font);
                text(x, height as f64 * 0.60, &module.value, TEXT, self.value_font);
                if let Some(meter) = module.meter {
                    let (y, thick) = (round(height as f64 * 0.87), round(1.5 * scale).max(2));
                    fill(x, y, x + size, y + thick, TRACK);
                    fill(x, y, x + round(size as f64 * meter.clamp(0.0, 100.0) / 100.0), y + thick, level(meter));
                }
                x += size + gap;
            }
            let window = GetDC(Some(self.hwnd));
            let _ = BitBlt(window, 0, 0, width, height, Some(self.canvas), 0, 0, SRCCOPY);
            ReleaseDC(Some(self.hwnd), window);
        }
    }

    fn release(&mut self) {
        unsafe {
            SelectObject(self.canvas, self.blank);
            let _ = DeleteObject(self.bitmap.into());
            let _ = DeleteObject(self.label_font.into());
            let _ = DeleteObject(self.value_font.into());
            let _ = DeleteDC(self.canvas);
        }
    }
}

unsafe extern "system" fn window_proc(hwnd: HWND, message: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    match message {
        WM_TIMER => {
            SetTimer(Some(hwnd), TIMER, 1000, None);
            let keep = STRIP.with(|strip| match strip.try_borrow_mut() {
                Ok(mut strip) => match strip.as_mut() {
                    Some(strip) => SAMPLER.with(|sampler| sampler.borrow_mut().as_mut().is_none_or(|sampler| strip.tick(sampler))),
                    None => true,
                },
                Err(_) => true,
            });
            if !keep {
                let _ = DestroyWindow(hwnd);
            }
            LRESULT(0)
        }
        WM_PAINT => {
            let mut paint = PAINTSTRUCT::default();
            let dc = BeginPaint(hwnd, &mut paint);
            STRIP.with(|strip| {
                if let Ok(strip) = strip.try_borrow() {
                    if let Some(strip) = strip.as_ref() {
                        let _ = BitBlt(dc, 0, 0, strip.canvas_size.0, strip.canvas_size.1, Some(strip.canvas), 0, 0, SRCCOPY);
                    }
                }
            });
            let _ = EndPaint(hwnd, &paint);
            LRESULT(0)
        }
        WM_ERASEBKGND => LRESULT(1),
        WM_DESTROY => {
            let _ = KillTimer(Some(hwnd), TIMER);
            PostQuitMessage(0);
            LRESULT(0)
        }
        _ => DefWindowProcW(hwnd, message, wparam, lparam),
    }
}

/// Build the strip on the taskbar and keep it until it is stopped or its taskbar goes. Ok(true) when stopped.
fn run(stop: &PathBuf, trace: &PathBuf) -> Result<bool, String> {
    unsafe {
        let taskbar = find_taskbar().ok_or("No taskbar found on the main monitor.")?;
        let instance = GetModuleHandleW(None).map_err(|error| error.to_string())?;
        let (class, title) = (wide(CLASS), wide("Taskbar Stats"));
        // Never takes focus, and lets every click, hover and right-click through to the taskbar beneath
        // (layered + transparent). Owned by the taskbar, so it always sits directly on top of it and drops
        // behind fullscreen apps together with it.
        let hwnd = CreateWindowExW(
            WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TRANSPARENT,
            PCWSTR(class.as_ptr()),
            PCWSTR(title.as_ptr()),
            WS_POPUP,
            0, 0, 200, 40,
            Some(taskbar),
            None,
            Some(instance.into()),
            None,
        )
        .map_err(|error| format!("The strip's window could not be made: {error}"))?;
        let _ = SetLayeredWindowAttributes(hwnd, COLORREF(0), 255, LWA_ALPHA); // fully opaque to the eye
        SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, taskbar.0 as isize);
        let canvas = CreateCompatibleDC(None);
        let screen = GetDC(None);
        let bitmap = CreateCompatibleBitmap(screen, 1, 1);
        ReleaseDC(None, screen);
        let blank = SelectObject(canvas, bitmap.into());
        STRIP.with(|strip| {
            *strip.borrow_mut() = Some(Strip {
                hwnd,
                taskbar,
                stop: stop.clone(),
                trace: trace.clone(),
                seen: None,
                placed: None,
                ticks: 0,
                stopped: false,
                background: BACKGROUND,
                label_font: HFONT::default(),
                value_font: HFONT::default(),
                canvas,
                bitmap,
                blank,
                canvas_size: (1, 1),
            })
        });
        SetTimer(Some(hwnd), TIMER, 100, None);
        let mut message = MSG::default();
        while GetMessageW(&mut message, None, 0, 0).0 > 0 {
            DispatchMessageW(&message);
        }
        let mut strip = STRIP.with(|strip| strip.borrow_mut().take()).ok_or("The strip was lost.")?;
        strip.release();
        Ok(strip.stopped)
    }
}

fn dump() {
    attach_parent_console();
    let mut sampler = Sampler::new();
    std::thread::sleep(Duration::from_secs(1));
    println!("# gpu figures from {}", sampler.gpu.source());
    if matches!(sampler.gpu, Gpu::Smi(_)) {
        std::thread::sleep(Duration::from_secs(2)); // its first answer takes a moment
    }
    println!("# network bytes so far: {} received, {} sent", sampler.network.0, sampler.network.1);
    for module in sampler.modules() {
        println!("{}\t{}\t{}", module.label, module.value, module.meter.map_or("-".to_string(), |meter| format!("{meter:.1}")));
    }
}

fn main() {
    let base = base_dir();
    let (stop, log, trace) = (base.join("taskbar-stats.stop"), base.join("taskbar-stats-error.log"), base.join("taskbar-stats.log"));
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    if arguments.iter().any(|argument| argument == "--stop") {
        let _ = std::fs::OpenOptions::new().create(true).append(true).open(&stop);
        return;
    }
    unsafe {
        // All coordinates are physical pixels, including on mixed-scale monitors.
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    }
    if arguments.iter().any(|argument| argument == "--dump") {
        dump();
        return;
    }
    log_panics(log.clone(), false);
    let Some(_instance) = single_instance(mutex::TASKBAR_STATS) else { return };
    let _ = std::fs::remove_file(&stop);
    unsafe {
        let class = wide(CLASS);
        let window_class = WNDCLASSW {
            lpfnWndProc: Some(window_proc),
            hInstance: GetModuleHandleW(None).map(Into::into).unwrap_or_default(),
            lpszClassName: PCWSTR(class.as_ptr()),
            hCursor: LoadCursorW(None, IDC_ARROW).unwrap_or_default(),
            ..Default::default()
        };
        RegisterClassW(&window_class);
    }
    SAMPLER.with(|sampler| *sampler.borrow_mut() = Some(Sampler::new()));
    while !stop.exists() {
        match run(&stop, &trace) {
            Ok(true) => break,
            Ok(false) => {}
            Err(error) => record_crash(&log, &error),
        }
        std::thread::sleep(Duration::from_secs(3)); // Taskbar missing or Explorer restarting; try again.
    }
}
