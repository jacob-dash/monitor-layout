//! Mouse Button 4 (the back side button, XButton1) mutes and unmutes the Video Viewer
//! (bin\\video_viewer.exe), the player that takes full-screen videos from the browser.
//!
//! It is also the call button of the calling tool on the Market Wall. While that site is what the wall shows,
//! a press is first offered to the wall (market_wall.py, /api/call), which presses the page's own "Hang up"
//! button during a call, or its "Call now" button otherwise. A press that calls or hangs up leaves the viewer's
//! sound alone; only when the page had neither button, or the site is not showing, does it mute and unmute.
//!
//! When the Video Viewer has no video sounding (not running, its video closed, or its video paused) and the
//! wall's music window is playing a song, the press goes to the music player instead (market_wall.py,
//! /api/music "mute"), which presses the player's own mute button. The music window shares its browser with
//! the wall's other windows, so its mixer entry is never touched.
//!
//! A paused video has no active mixer entry either (the player stops its sound stream while paused), so with
//! no song playing the viewer itself is asked whether a video is up; if one is, the press mutes or unmutes it
//! as it would while playing.
//!
//! Only its entry in the Windows volume mixer changes; Firefox, LibreWolf and everything else keep their sound. While
//! this runs the click is kept from every other program, so a browser does not go back a page. With
//! Shift, Ctrl, Alt or the Windows key held the button is left alone and works as an ordinary Back button.
//!
//! A second copy exits at once.  --probe  lists their audio sessions and changes nothing.
#![windows_subsystem = "windows"]

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::time::Duration;

use pepsi::{attach_parent_console, log_line, mutex, single_instance, viewer, wide};
use windows::core::{Interface, Result, PCWSTR, PWSTR};
use windows::Win32::Foundation::{CloseHandle, LPARAM, LRESULT, WPARAM};
use windows::Win32::Media::Audio::{
    eMultimedia, eRender, AudioSessionStateActive, IAudioSessionControl2, IAudioSessionManager2, IMMDeviceEnumerator, ISimpleAudioVolume,
    MMDeviceEnumerator,
};
use windows::Win32::System::Com::{CoCreateInstance, CoInitializeEx, CLSCTX_ALL, COINIT_APARTMENTTHREADED};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::System::Threading::{
    GetCurrentThreadId, OpenMutexW, OpenProcess, QueryFullProcessImageNameW, PROCESS_NAME_WIN32,
    PROCESS_QUERY_LIMITED_INFORMATION, SYNCHRONIZATION_SYNCHRONIZE,
};
use windows::Win32::UI::Input::KeyboardAndMouse::GetAsyncKeyState;
use windows::Win32::UI::WindowsAndMessaging::{
    CallNextHookEx, GetMessageW, PostThreadMessageW, SetWindowsHookExW, UnhookWindowsHookEx, MSG, MSLLHOOKSTRUCT,
    WH_MOUSE_LL, WM_APP, WM_XBUTTONDOWN, WM_XBUTTONUP,
};

/// The program whose sound the button toggles. Browsers are deliberately left alone.
const PROGRAMS: [&str; 1] = ["video_viewer.exe"];
const BUTTON: u32 = 1; // XButton1; 2 is the other side button (Nova's mic)
const MODIFIER_KEYS: [i32; 5] = [0x10, 0x11, 0x12, 0x5B, 0x5C]; // Shift, Ctrl, Alt, both Windows keys
const WALL_PORT: u16 = 8792; // market_wall.py (deskkit/registry.py PORTS)
const PRESSED: u32 = WM_APP; // the button went down
const ANSWERED: u32 = WM_APP + 1; // the wall's answer, as wparam: 0 nothing pressed, 1 called, 2 hung up
const SILENT: u32 = WM_APP + 2; // no video is sounding; wparam bit 1: the music took the press, bit 2: a video is up

static KEPT: AtomicBool = AtomicBool::new(false); // the press was kept from the window, so its release is too
static THREAD: AtomicU32 = AtomicU32::new(0);

fn log(text: &str) {
    let home = std::env::var_os("USERPROFILE").map(PathBuf::from).unwrap_or_default();
    log_line(&home.join("librewolf_mute.log"), text); // dated; emptied once it passes 200 KB
}

/// The file name of a running program, lower case, or "" when it cannot be asked.
fn process_name(pid: u32) -> String {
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
        path.rsplit(['\\', '/']).next().unwrap_or("").to_lowercase()
    }
}

/// The video programs' entries in the volume mixer of the default output device, and whether each is active.
/// The Video Viewer keeps its entry after a video closes, inactive: only an active one has a video open.
fn video_sessions() -> Result<Vec<(String, u32, ISimpleAudioVolume, bool)>> {
    unsafe {
        let devices: IMMDeviceEnumerator = CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL)?;
        let speakers = devices.GetDefaultAudioEndpoint(eRender, eMultimedia)?;
        let manager: IAudioSessionManager2 = speakers.Activate(CLSCTX_ALL, None)?;
        let sessions = manager.GetSessionEnumerator()?;
        let mut found = Vec::new();
        for index in 0..sessions.GetCount()? {
            let Ok(session) = sessions.GetSession(index) else { continue };
            let Ok(pid) = session.cast::<IAudioSessionControl2>().and_then(|control| control.GetProcessId()) else {
                continue;
            };
            let name = if pid == 0 { String::new() } else { process_name(pid) };
            if PROGRAMS.contains(&name.as_str()) {
                if let Ok(volume) = session.cast::<ISimpleAudioVolume>() {
                    let active = session.GetState().is_ok_and(|state| state == AudioSessionStateActive);
                    found.push((name, pid, volume, active));
                }
            }
        }
        Ok(found)
    }
}

/// Whether the wall's site window (the calling tool) is running at all. Asked first, so that without it a
/// press mutes at once and nothing is sent anywhere.
fn site_running() -> bool {
    let name = wide(mutex::MARKET_WALL_SITE);
    unsafe {
        match OpenMutexW(SYNCHRONIZATION_SYNCHRONIZE, false, PCWSTR(name.as_ptr())) {
            Ok(handle) => {
                let _ = CloseHandle(handle);
                true
            }
            Err(_) => false,
        }
    }
}

/// What the wall's calling tool did with a press.
#[derive(Clone, Copy, PartialEq)]
enum Pressed {
    Nothing,
    Called,
    HungUp,
}

/// Offer the press to the Market Wall, which presses Hang up during a call and Call now otherwise.
/// The wall answers within a second and a half; no answer is Nothing.
fn call_now() -> Pressed {
    let asked = (|| -> Option<Pressed> {
        let address = SocketAddr::from(([127, 0, 0, 1], WALL_PORT));
        let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(300)).ok()?;
        stream.set_read_timeout(Some(Duration::from_millis(2500))).ok()?;
        let request = format!(
            "POST /api/call HTTP/1.1\r\nHost: 127.0.0.1:{WALL_PORT}\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}"
        );
        stream.write_all(request.as_bytes()).ok()?;
        let mut answer = String::new();
        let _ = stream.read_to_string(&mut answer);
        let reply: serde_json::Value = serde_json::from_str(answer.split_once("\r\n\r\n")?.1).ok()?;
        if reply.get("called")?.as_bool() != Some(true) {
            return Some(Pressed::Nothing);
        }
        Some(if reply.get("action").and_then(|action| action.as_str()) == Some("hangup") { Pressed::HungUp } else { Pressed::Called })
    })();
    asked.unwrap_or(Pressed::Nothing)
}

/// Ask the wall's music window to press the player's mute button. The wall takes it only while a song plays;
/// anything else (no wall, no music window, nothing playing) is false.
fn mute_music() -> bool {
    (|| -> Option<bool> {
        let address = SocketAddr::from(([127, 0, 0, 1], WALL_PORT));
        let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(300)).ok()?;
        stream.set_read_timeout(Some(Duration::from_millis(1500))).ok()?;
        let body = r#"{"do":"mute"}"#;
        let request = format!(
            "POST /api/music HTTP/1.1\r\nHost: 127.0.0.1:{WALL_PORT}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        );
        stream.write_all(request.as_bytes()).ok()?;
        let mut answer = String::new();
        let _ = stream.read_to_string(&mut answer);
        Some(answer.starts_with("HTTP/1.0 200") || answer.starts_with("HTTP/1.1 200"))
    })()
    .unwrap_or(false)
}

/// What a press does to the Video Viewer's mixer entries when none of them is sounding.
#[derive(Debug, PartialEq)]
enum Silent {
    /// A paused video is up and no song took the press: mute or unmute the video.
    Toggle,
    /// No video is up: a mute left on the idle viewer is cleared, so the next video does not start silent.
    Clear,
    /// A video is up but the press went to a playing song: the video keeps the sound setting it was given.
    Leave,
}

fn silent_press(music_took: bool, video_up: bool) -> Silent {
    match (video_up, music_took) {
        (true, false) => Silent::Toggle,
        (true, true) => Silent::Leave,
        (false, _) => Silent::Clear,
    }
}

/// No video is sounding: the press goes to the music player if a song is playing, and the viewer is asked
/// whether a (paused) video is up. Done on its own thread, since the message loop's thread is the one Windows
/// asks about every mouse event; the answer is posted back to it (SILENT). `ask_viewer` is false when the
/// viewer has no mixer entry at all, so it is not running or has never played: nothing to ask.
fn silent(ask_viewer: bool) {
    let home = THREAD.load(Ordering::Relaxed);
    std::thread::spawn(move || {
        let music = mute_music();
        let video = ask_viewer
            && viewer::ask("/state", Duration::from_millis(400)).is_some_and(|state| viewer::showing(&state));
        unsafe {
            let _ = PostThreadMessageW(home, SILENT, WPARAM(music as usize | (video as usize) << 1), LPARAM(0));
        }
    });
}

/// Mute everything still audible; only when all are silent does the press unmute.
fn toggle_all(volumes: &[&ISimpleAudioVolume]) -> Result<&'static str> {
    let mut muted = true;
    for volume in volumes {
        muted &= unsafe { volume.GetMute()? }.as_bool();
    }
    for volume in volumes {
        unsafe { volume.SetMute(!muted, std::ptr::null())? };
    }
    Ok(if muted { "unmuted" } else { "muted" })
}

/// The answer to `silent`: finish the press on the viewer's (inactive) mixer entries.
fn finish_silent(music_took: bool, video_up: bool) {
    let done = (|| -> Result<String> {
        let sessions = video_sessions()?;
        let volumes: Vec<&ISimpleAudioVolume> = sessions.iter().map(|session| &session.2).collect();
        Ok(match silent_press(music_took, video_up) {
            Silent::Toggle if !volumes.is_empty() => format!("{} the paused video", toggle_all(&volumes)?),
            Silent::Toggle => "a video is up but has no sound yet; nothing to mute".to_string(),
            Silent::Leave => "the video is paused; muted or unmuted the music player".to_string(),
            Silent::Clear => {
                for volume in &volumes {
                    unsafe {
                        if volume.GetMute().is_ok_and(|muted| muted.as_bool()) {
                            let _ = volume.SetMute(false, std::ptr::null());
                        }
                    }
                }
                if music_took {
                    "no video program has sound; muted or unmuted the music player".to_string()
                } else {
                    "no video program has sound to mute, and no song is playing".to_string()
                }
            }
        })
    })();
    match done {
        Ok(text) => log(&text),
        Err(error) => log(&format!("could not change the video's sound: {error}")),
    }
}

/// Mute or unmute the Video Viewer: toggled when the press did nothing on the wall, only muted when it
/// placed a call, only unmuted when it hung up. With no video sound, a playing song is muted instead.
fn toggle_mute(pressed: Pressed) {
    // A press the calling tool took (a call or a hang-up) is that and nothing more: the video keeps its sound.
    match pressed {
        Pressed::Called => return log("called; the video's sound left alone"),
        Pressed::HungUp => return log("hung up; the video's sound left alone"),
        Pressed::Nothing => {}
    }
    let done = (|| -> Result<Option<&'static str>> {
        let (sessions, idle): (Vec<_>, Vec<_>) = video_sessions()?.into_iter().partition(|session| session.3);
        if sessions.is_empty() {
            // Nothing sounding: a song, a paused video, or nothing at all. Found out off this thread.
            silent(!idle.is_empty());
            return Ok(None);
        }
        let volumes: Vec<&ISimpleAudioVolume> = sessions.iter().map(|session| &session.2).collect();
        toggle_all(&volumes).map(Some)
    })();
    match done {
        Ok(Some(text)) => log(text),
        Ok(None) => {}
        Err(error) => log(&format!("could not change the video's sound: {error}")),
    }
}

fn probe() {
    attach_parent_console();
    match video_sessions() {
        Ok(sessions) if sessions.is_empty() => println!("no video program has sound to mute"),
        Ok(sessions) => {
            for (name, pid, volume, active) in &sessions {
                let state = if *active { "active" } else { "idle" };
                match unsafe { volume.GetMute() } {
                    Ok(muted) => println!("{name} pid {pid} {state}: {}", if muted.as_bool() { "muted" } else { "not muted" }),
                    Err(error) => println!("{name} pid {pid}: {error}"),
                }
            }
        }
        Err(error) => println!("error: {error}"),
    }
}

/// Windows waits on this for every mouse event, so it only decides and leaves the muting to the loop.
unsafe extern "system" fn on_mouse(code: i32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    let message = wparam.0 as u32;
    if code == 0 && (message == WM_XBUTTONDOWN || message == WM_XBUTTONUP) {
        let info = unsafe { &*(lparam.0 as *const MSLLHOOKSTRUCT) };
        if info.mouseData >> 16 == BUTTON {
            if message == WM_XBUTTONUP {
                if KEPT.swap(false, Ordering::Relaxed) {
                    return LRESULT(1);
                }
            } else if !MODIFIER_KEYS.iter().any(|&key| unsafe { GetAsyncKeyState(key) } as u16 & 0x8000 != 0) {
                KEPT.store(true, Ordering::Relaxed);
                unsafe {
                    let _ = PostThreadMessageW(THREAD.load(Ordering::Relaxed), PRESSED, WPARAM(0), LPARAM(0));
                }
                return LRESULT(1);
            }
        }
    }
    unsafe { CallNextHookEx(None, code, wparam, lparam) }
}

fn main() {
    std::panic::set_hook(Box::new(|info| log(&format!("panic: {info}"))));
    unsafe {
        let _ = CoInitializeEx(None, COINIT_APARTMENTTHREADED);
    }
    if std::env::args().any(|arg| arg == "--probe") {
        probe();
        return;
    }
    let Some(_instance) = single_instance(mutex::LIBREWOLF_MUTE) else { return };
    unsafe {
        THREAD.store(GetCurrentThreadId(), Ordering::Relaxed);
        let module = GetModuleHandleW(None).unwrap_or_default();
        let hook = match SetWindowsHookExW(WH_MOUSE_LL, Some(on_mouse), Some(module.into()), 0) {
            Ok(hook) => hook,
            Err(error) => {
                log(&format!("could not hook the mouse: {error}"));
                std::process::exit(1);
            }
        };
        log("started; Mouse Button 4 hangs up or calls in the wall's calling tool, else mutes the Video Viewer (or a playing song); no keys hooked");
        pepsi::release_startup_memory();
        let mut message = MSG::default();
        loop {
            let result = GetMessageW(&mut message, None, 0, 0).0;
            if result == -1 {
                log(&format!("message loop failed: {}", windows::core::Error::from_thread()));
                break;
            }
            if result == 0 {
                break;
            }
            if message.message == PRESSED {
                if site_running() {
                    // The wall may take a moment to answer, and this thread is the one Windows asks about
                    // every mouse event: the asking is done on another, which posts the answer back.
                    let home = GetCurrentThreadId();
                    std::thread::spawn(move || {
                        let pressed = call_now() as usize;
                        let _ = PostThreadMessageW(home, ANSWERED, WPARAM(pressed), LPARAM(0));
                    });
                } else {
                    toggle_mute(Pressed::Nothing);
                }
            } else if message.message == SILENT {
                finish_silent(message.wParam.0 & 1 != 0, message.wParam.0 & 2 != 0);
            } else if message.message == ANSWERED {
                toggle_mute(match message.wParam.0 {
                    1 => Pressed::Called,
                    2 => Pressed::HungUp,
                    _ => Pressed::Nothing,
                });
            }
        }
        let _ = UnhookWindowsHookEx(hook);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_paused_video_takes_the_press_unless_a_song_did() {
        // (the music took it, a video is up)
        assert_eq!(silent_press(false, true), Silent::Toggle);
        assert_eq!(silent_press(true, true), Silent::Leave);
    }

    #[test]
    fn with_no_video_up_a_leftover_mute_is_cleared() {
        assert_eq!(silent_press(false, false), Silent::Clear);
        assert_eq!(silent_press(true, false), Silent::Clear);
    }
}
