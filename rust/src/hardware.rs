//! Processor, graphics card and memory figures, for the taskbar strip and the Stream Deck.
use std::ffi::c_void;
use std::mem::{size_of, zeroed};
use std::os::windows::process::CommandExt;
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use windows::core::{PCSTR, PCWSTR};
use windows::Win32::Foundation::{FILETIME, HMODULE};
use windows::Win32::System::LibraryLoader::{GetProcAddress, LoadLibraryExW, LOAD_LIBRARY_SEARCH_SYSTEM32};
use windows::Win32::System::SystemInformation::{GlobalMemoryStatusEx, MEMORYSTATUSEX};
use windows::Win32::System::Threading::GetSystemTimes;

use crate::wide;

const NO_WINDOW: u32 = 0x0800_0000; // CREATE_NO_WINDOW

pub type Reading = [f64; 4]; // load %, temperature C, memory used MiB, memory total MiB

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
pub struct Nvml {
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

pub enum Gpu {
    Nvml(Nvml),
    Smi(Arc<Mutex<Option<Reading>>>),
}

impl Gpu {
    pub fn new() -> Gpu {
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

    pub fn read(&self) -> Option<Reading> {
        match self {
            Gpu::Nvml(nvml) => nvml.read(),
            Gpu::Smi(latest) => *latest.lock().unwrap(),
        }
    }

    pub fn source(&self) -> &'static str {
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
pub fn cpu_times() -> (u64, u64) {
    let (mut idle, mut kernel, mut user) = (FILETIME::default(), FILETIME::default(), FILETIME::default());
    unsafe {
        let _ = GetSystemTimes(Some(&mut idle), Some(&mut kernel), Some(&mut user));
    }
    (filetime(idle), filetime(kernel) + filetime(user)) // kernel time includes idle time
}

/// The share of processor time spent working between two cpu_times, in percent.
pub fn cpu_load(before: (u64, u64), after: (u64, u64)) -> f64 {
    let (idle, total) = (after.0.saturating_sub(before.0), after.1.saturating_sub(before.1));
    if total > 0 { total.saturating_sub(idle) as f64 / total as f64 * 100.0 } else { 0.0 }
}

/// (used, total) bytes of memory.
pub fn memory() -> (f64, f64) {
    let mut memory = MEMORYSTATUSEX { dwLength: size_of::<MEMORYSTATUSEX>() as u32, ..Default::default() };
    unsafe {
        let _ = GlobalMemoryStatusEx(&mut memory);
    }
    (memory.ullTotalPhys.saturating_sub(memory.ullAvailPhys) as f64, memory.ullTotalPhys as f64)
}
