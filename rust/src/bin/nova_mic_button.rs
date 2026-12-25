//! Mouse Button 5 (the front side button, XButton2) switches Nova's listening on and off, from any window.
//!
//! Nova runs in the background session, so this asks her page, through the Market Wall (pepsi::nova). When she is
//! run on the desktop instead she claims a key for it, F24, and a press of the mouse button becomes a press of that.
//!
//! While Nova is running the click is kept from every other program: the window under the pointer never
//! sees it, so a browser does not go forward a page. While she is not running the button is an ordinary
//! Forward button again. The button pressed with Shift, Ctrl, Alt or the Windows key held is always left
//! alone. A second copy exits at once.
#![windows_subsystem = "windows"]

use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::{mpsc, Mutex};
use std::time::{Duration, Instant};

use pepsi::{base_dir, log_line, log_panics, mutex, nova, single_instance};
use windows::Win32::Foundation::{LPARAM, LRESULT, WPARAM};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::System::Threading::GetCurrentThreadId;
use windows::Win32::UI::Input::KeyboardAndMouse::{
    keybd_event, GetAsyncKeyState, RegisterHotKey, UnregisterHotKey, KEYBD_EVENT_FLAGS, KEYEVENTF_KEYUP, MOD_NOREPEAT,
};
use windows::Win32::UI::WindowsAndMessaging::{
    CallNextHookEx, GetMessageW, PostThreadMessageW, SetWindowsHookExW, UnhookWindowsHookEx, MSG, MSLLHOOKSTRUCT,
    WH_MOUSE_LL, WM_APP, WM_XBUTTONDOWN, WM_XBUTTONUP,
};

const NOVA_KEY: u8 = 0x87; // F24: "listen_hotkey" in Nova (plugins/hotkeys.py)
const BUTTON: u32 = 2; // XButton2; 1 would be the other side button
const MODIFIER_KEYS: [i32; 5] = [0x10, 0x11, 0x12, 0x5B, 0x5C]; // Shift, Ctrl, Alt, both Windows keys

static KEPT: AtomicBool = AtomicBool::new(false); // the press was kept from the window, so its release is too
static THREAD: AtomicU32 = AtomicU32::new(0);

static THERE: AtomicBool = AtomicBool::new(false); // her page can be asked: kept by follow(), read by the hook

/// What her microphone was last known to do, and when this helper last switched it.
static MIC: Mutex<(Option<bool>, Option<Instant>)> = Mutex::new((None, None));

/// Keep MIC and THERE up to date. Her server stalls for seconds at times: a few missed answers change nothing.
fn follow() {
    let mut missed = 0;
    loop {
        let asked = Instant::now();
        let answer = nova::mic(Duration::from_secs(10));
        missed = if answer.is_ok() { 0 } else { missed + 1 };
        if answer.is_ok() || missed == 3 {
            let mut mic = MIC.lock().unwrap();
            // An answer from before a press, or from while she was still switching, is old.
            if mic.1.is_none_or(|at| asked > at + Duration::from_secs(1)) {
                mic.0 = answer.ok().flatten();
                THERE.store(mic.0.is_some(), Ordering::Relaxed);
            }
        }
        std::thread::sleep(Duration::from_secs(3));
    }
}

/// Switch her microphone over, by what it does now: it may have been switched elsewhere since the last look.
fn switch(log: &Path) {
    let (known, at) = *MIC.lock().unwrap();
    let just_now = at.is_some_and(|at| at.elapsed() < Duration::from_secs(1));
    let now = if just_now { known } else { nova::mic(Duration::from_millis(400)).ok().flatten().or(known) };
    let Some(on) = now else { return log_line(log, "her page is not up") };
    *MIC.lock().unwrap() = (Some(!on), Some(Instant::now()));
    if let Err(why) = nova::listen(!on) {
        *MIC.lock().unwrap() = (Some(on), None);
        log_line(log, &format!("not switched: {why}"));
    }
}

/// Nova runs on the desktop exactly when her key is taken: claiming it fails.
fn nova_has_her_key() -> bool {
    unsafe {
        if RegisterHotKey(None, 1, MOD_NOREPEAT, NOVA_KEY as u32).is_ok() {
            let _ = UnregisterHotKey(None, 1);
            return false;
        }
    }
    true
}

/// Windows waits on this for every mouse event, so it only decides and leaves the key press to the loop.
unsafe extern "system" fn on_mouse(code: i32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    let message = wparam.0 as u32;
    if code == 0 && (message == WM_XBUTTONDOWN || message == WM_XBUTTONUP) {
        let info = unsafe { &*(lparam.0 as *const MSLLHOOKSTRUCT) };
        if info.mouseData >> 16 == BUTTON {
            if message == WM_XBUTTONUP {
                if KEPT.swap(false, Ordering::Relaxed) {
                    return LRESULT(1);
                }
            } else if !MODIFIER_KEYS.iter().any(|&key| unsafe { GetAsyncKeyState(key) } as u16 & 0x8000 != 0)
                && (THERE.load(Ordering::Relaxed) || nova_has_her_key())
            {
                KEPT.store(true, Ordering::Relaxed);
                unsafe {
                    let _ = PostThreadMessageW(THREAD.load(Ordering::Relaxed), WM_APP, WPARAM(0), LPARAM(0));
                }
                return LRESULT(1);
            }
        }
    }
    unsafe { CallNextHookEx(None, code, wparam, lparam) }
}

fn main() {
    let log = base_dir().join("nova_mic_button.log");
    log_panics(log.clone(), true);
    let Some(_instance) = single_instance(mutex::NOVA_MIC_BUTTON) else { return };
    unsafe {
        THREAD.store(GetCurrentThreadId(), Ordering::Relaxed);
        let module = GetModuleHandleW(None).unwrap_or_default();
        let hook = match SetWindowsHookExW(WH_MOUSE_LL, Some(on_mouse), Some(module.into()), 0) {
            Ok(hook) => hook,
            Err(error) => {
                log_line(&log, &format!("could not hook the mouse: {error}"));
                std::process::exit(1);
            }
        };
        log_line(&log, "started; Mouse Button 5 is Nova's mic button while she runs");
        std::thread::spawn(follow);
        let (presses, waiting) = mpsc::channel::<()>();
        let switch_log = log.clone();
        std::thread::spawn(move || waiting.iter().for_each(|()| switch(&switch_log)));
        pepsi::release_startup_memory();
        let mut message = MSG::default();
        loop {
            let result = GetMessageW(&mut message, None, 0, 0).0;
            if result == -1 {
                log_line(&log, &format!("message loop failed: {}", windows::core::Error::from_thread()));
                break;
            }
            if result == 0 {
                break;
            }
            if message.message == WM_APP && !nova_has_her_key() {
                let _ = presses.send(()); // away from here: the hook runs on this thread
            } else if message.message == WM_APP {
                keybd_event(NOVA_KEY, 0, KEYBD_EVENT_FLAGS(0), 0); // down
                keybd_event(NOVA_KEY, 0, KEYEVENTF_KEYUP, 0); // and up
            }
        }
        let _ = UnhookWindowsHookEx(hook);
    }
}
