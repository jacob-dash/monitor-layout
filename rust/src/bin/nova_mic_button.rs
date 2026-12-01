//! Mouse Button 5 (the front side button, XButton2) switches Nova's listening on and off, from any window.
//!
//! Nova listens for a key to do that, F24, which she claims for herself while she runs. No keyboard has
//! that key, so nothing on the keyboard is taken. This helper turns a press of the mouse button into a
//! press of that key.
//!
//! While Nova is running the click is kept from every other program: the window under the pointer never
//! sees it, so a browser does not go forward a page. While she is not running the button is an ordinary
//! Forward button again. The button pressed with Shift, Ctrl, Alt or the Windows key held is always left
//! alone. A second copy exits at once.
#![windows_subsystem = "windows"]

use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};

use pepsi::{base_dir, log_line, log_panics, mutex, single_instance};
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

/// Nova is running exactly when her key is taken: claiming it fails.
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
                && nova_has_her_key()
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
            if message.message == WM_APP {
                keybd_event(NOVA_KEY, 0, KEYBD_EVENT_FLAGS(0), 0); // down
                keybd_event(NOVA_KEY, 0, KEYEVENTF_KEYUP, 0); // and up
            }
        }
        let _ = UnhookWindowsHookEx(hook);
    }
}
