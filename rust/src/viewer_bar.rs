//! The Video Viewer's control bar for the time before its player has the video (src/bin/video_viewer.rs): while
//! the slot shows the browser's own picture, this stands where the player's bar will be, looks like it (the
//! ModernZ skin's "compact" layout, with that skin's icons) and works the page's video instead.
#![allow(non_upper_case_globals)] // GDI+'s own names
use std::path::Path;
use std::ptr::null_mut;

use windows::core::PCWSTR;
use windows::Win32::Foundation::{COLORREF, HWND, POINT, SIZE};
use windows::Win32::Graphics::Gdi::*;
use windows::Win32::Graphics::GdiPlus::*;
use windows::Win32::UI::WindowsAndMessaging::{UpdateLayeredWindow, ULW_ALPHA};

use crate::wide;

/// What the bar shows.
#[derive(Clone, Default, Debug)]
pub struct Look {
    pub title: String,
    pub time: f64,
    pub duration: f64, // 0: live, or not known
    pub paused: bool,
    pub muted: bool,
    pub volume: f64, // 0 to 100
}

/// What is under the mouse.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Hit {
    Picture,
    Bar,
    Play,
    Skip(f64),
    Seek(f64),   // a part of the whole, 0 to 1
    Mute,
    Volume(f64), // 0 to 100
    Close,
}

// Places in the skin's own units (the window is 720 of them high), from the left or right edge and the bottom.
const MARGIN: f64 = 15.0;
const SEEK: f64 = 61.0;
const ROW: f64 = 30.0;
const PLAY: f64 = 37.0;
const BACK: f64 = 82.0;
const AHEAD: f64 = 126.5;
const SPEAKER: f64 = 172.0;
const SLIDER: (f64, f64) = (192.0, 243.0);
const TIMES: f64 = 107.0; // these three from the right
const MENU: f64 = 82.0;
const CLOSE: f64 = 37.0;
/// How much of the window the bar's shade takes.
const SHADE: f64 = 200.0;
pub const SKIP: f64 = 10.0;

/// What is at (x, y) in a window of this size.
pub fn hit(width: f64, height: f64, x: f64, y: f64) -> Hit {
    let unit = height / 720.0;
    let (x, up, wide) = (x / unit, (height - y) / unit, width / unit);
    if up > SEEK + 12.0 {
        return Hit::Picture;
    }
    if up > SEEK - 11.0 {
        return seek_at(width, height, x * unit);
    }
    let near = |at: f64| (x - at).abs() <= 21.0;
    match () {
        _ if near(PLAY) => Hit::Play,
        _ if near(BACK) => Hit::Skip(-SKIP),
        _ if near(AHEAD) => Hit::Skip(SKIP),
        _ if x > SLIDER.0 - 6.0 && x < SLIDER.1 + 8.0 => Hit::Volume(((x - SLIDER.0) / (SLIDER.1 - SLIDER.0)).clamp(0.0, 1.0) * 100.0),
        _ if near(SPEAKER) => Hit::Mute,
        _ if near(wide - CLOSE) => Hit::Close,
        _ => Hit::Bar,
    }
}

/// The place along the seek line at x, however high the mouse is (a drag).
pub fn seek_at(width: f64, height: f64, x: f64) -> Hit {
    let margin = MARGIN * height / 720.0;
    Hit::Seek(((x - margin) / (width - 2.0 * margin)).clamp(0.0, 1.0))
}

/// A time as the skin writes it: 41:37, 1:02:03.
pub fn clock(seconds: f64) -> String {
    let all = if seconds.is_finite() { seconds.max(0.0) as u64 } else { 0 };
    let (hours, minutes, seconds) = (all / 3600, all / 60 % 60, all % 60);
    if hours > 0 { format!("{hours}:{minutes:02}:{seconds:02}") } else { format!("{minutes}:{seconds:02}") }
}

struct Paint {
    icons: *mut GpFontFamily,
    letters: *mut GpFontFamily,
}

/// Draws the bar. Made once, on the window's thread, and kept: GDI+ holds the skin's icon font.
pub struct Bar {
    paint: Option<Paint>,
    accent: u32,
}

impl Bar {
    pub fn new(icon_font: Option<&Path>, accent: &str) -> Bar {
        let accent = 0xFF00_0000 | u32::from_str_radix(accent.trim_start_matches('#'), 16).unwrap_or(0xD97757);
        unsafe {
            let (mut token, input) = (0usize, GdiplusStartupInput { GdiplusVersion: 1, ..Default::default() });
            if GdiplusStartup(&mut token, &input, null_mut()) != Ok {
                return Bar { paint: None, accent };
            }
            let (mut icons, mut letters): (*mut GpFontFamily, *mut GpFontFamily) = (null_mut(), null_mut());
            if let Some(file) = icon_font {
                let mut fonts: *mut GpFontCollection = null_mut();
                GdipNewPrivateFontCollection(&mut fonts);
                let (path, name) = (wide(&file.to_string_lossy()), wide("modernz-icons"));
                if GdipPrivateAddFontFile(fonts, PCWSTR(path.as_ptr())) == Ok {
                    GdipCreateFontFamilyFromName(PCWSTR(name.as_ptr()), fonts, &mut icons);
                }
            }
            let name = wide("Arial");
            GdipCreateFontFamilyFromName(PCWSTR(name.as_ptr()), null_mut(), &mut letters);
            Bar { paint: Some(Paint { icons, letters }), accent }
        }
    }

    /// Draw it into its window, over the bottom of a slot at (left, top) of this size.
    pub fn draw(&self, hwnd: HWND, left: i32, top: i32, width: i32, height: i32, look: &Look) {
        let Some(paint) = &self.paint else { return };
        let unit = height as f64 / 720.0;
        let tall = ((SHADE * unit) as i32).min(height).max(1);
        let info = BITMAPINFO {
            bmiHeader: BITMAPINFOHEADER {
                biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
                biWidth: width,
                biHeight: -tall,
                biPlanes: 1,
                biBitCount: 32,
                ..Default::default()
            },
            ..Default::default()
        };
        unsafe {
            let dc = CreateCompatibleDC(None);
            let mut bits = null_mut();
            let Result::Ok(bitmap) = CreateDIBSection(Some(dc), &info, DIB_RGB_COLORS, &mut bits, None, 0) else {
                let _ = DeleteDC(dc);
                return;
            };
            let was = SelectObject(dc, bitmap.into());
            // The shade: none at the top, nearly black at the bottom.
            let pixels = std::slice::from_raw_parts_mut(bits as *mut u32, (width * tall) as usize);
            for (row, line) in pixels.chunks_exact_mut(width as usize).enumerate() {
                let part = (row + 1) as f64 / tall as f64;
                line.fill(((part.powf(1.3) * 215.0) as u32) << 24);
            }
            let (mut image, mut canvas): (*mut GpBitmap, *mut GpGraphics) = (null_mut(), null_mut());
            const PREMULTIPLIED: i32 = 0x000E_200B; // PixelFormat32bppPARGB
            GdipCreateBitmapFromScan0(width, tall, width * 4, PREMULTIPLIED, Some(bits as *const u8), &mut image);
            GdipGetImageGraphicsContext(image as *mut GpImage, &mut canvas);
            if !canvas.is_null() {
                GdipSetSmoothingMode(canvas, SmoothingModeAntiAlias);
                GdipSetTextRenderingHint(canvas, TextRenderingHintAntiAlias);
                self.paint(&Canvas { canvas, unit, wide: width as f64 / unit, tall: tall as f64 / unit, paint }, look);
                GdipDeleteGraphics(canvas);
            }
            GdipDisposeImage(image as *mut GpImage);
            let blend = BLENDFUNCTION { BlendOp: AC_SRC_OVER as u8, BlendFlags: 0, SourceConstantAlpha: 255, AlphaFormat: AC_SRC_ALPHA as u8 };
            let _ = UpdateLayeredWindow(
                hwnd, None, Some(&POINT { x: left, y: top + height - tall }), Some(&SIZE { cx: width, cy: tall }),
                Some(dc), Some(&POINT::default()), COLORREF(0), Some(&blend), ULW_ALPHA,
            );
            SelectObject(dc, was);
            let _ = DeleteObject(bitmap.into());
            let _ = DeleteDC(dc);
        }
    }

    fn paint(&self, c: &Canvas, look: &Look) {
        const WHITE: u32 = 0xFFFF_FFFF;
        c.text(&look.title, c.paint.letters, 21.0, 25.0, 91.0, StringAlignmentNear, WHITE);
        let (from, to) = (MARGIN, c.wide - MARGIN);
        c.line(from, to, SEEK, 3.5, 0xB4FF_FFFF);
        let part = if look.duration > 0.0 { (look.time / look.duration).clamp(0.0, 1.0) } else { 1.0 };
        let at = from + (to - from) * part;
        c.line(from, at, SEEK, 3.5, self.accent);
        c.dot(at, SEEK, 7.0, self.accent);
        // The skin's own icons ("filled" Material), by their places in its font.
        for (icon, x, color) in [
            (if look.paused { 0xF01C } else { 0xF023 }, PLAY, WHITE),
            (0xF015, BACK, WHITE),
            (0xF02D, AHEAD, WHITE),
            (if look.muted || look.volume < 1.0 { 0xF025 } else { 0xF002 }, SPEAKER, WHITE),
            (0xF027, c.wide - MENU, 0x60FF_FFFF), // its menu needs the player
            (0xF02B, c.wide - CLOSE, WHITE),
        ] {
            let icon: String = char::from_u32(icon).into_iter().collect();
            c.text(&icon, c.paint.icons, 25.0, x, ROW, StringAlignmentCenter, color);
        }
        let level = SLIDER.0 + (SLIDER.1 - SLIDER.0) * (look.volume / 100.0).clamp(0.0, 1.0);
        c.line(SLIDER.0, SLIDER.1, ROW, 3.0, 0x80FF_FFFF);
        c.line(SLIDER.0, level, ROW, 3.0, WHITE);
        c.dot(level, ROW, 4.0, WHITE);
        let time = if look.duration > 0.0 { format!("{} / {}", clock(look.time), clock(look.duration)) } else { "LIVE".into() };
        c.text(&time, c.paint.letters, 14.5, c.wide - TIMES, ROW, StringAlignmentFar, WHITE);
    }
}

/// The picture being drawn, addressed in the skin's units with heights from the bottom.
struct Canvas<'a> {
    canvas: *mut GpGraphics,
    unit: f64,
    wide: f64,
    tall: f64,
    paint: &'a Paint,
}

impl Canvas<'_> {
    fn brush(&self, color: u32, with: impl FnOnce(*mut GpBrush)) {
        let mut brush: *mut GpSolidFill = null_mut();
        unsafe {
            GdipCreateSolidFill(color, &mut brush);
            with(brush as *mut GpBrush);
            GdipDeleteBrush(brush as *mut GpBrush);
        }
    }

    /// A filled box between two heights above the bottom.
    fn block(&self, left: f64, right: f64, low: f64, high: f64, color: u32) {
        let u = self.unit;
        self.brush(color, |brush| unsafe {
            GdipFillRectangle(self.canvas, brush, (left * u) as f32, ((self.tall - high) * u) as f32, ((right - left) * u) as f32, ((high - low) * u) as f32);
        });
    }

    fn line(&self, left: f64, right: f64, up: f64, thick: f64, color: u32) {
        self.block(left, right, up - thick / 2.0, up + thick / 2.0, color);
    }

    fn dot(&self, x: f64, up: f64, radius: f64, color: u32) {
        let u = self.unit;
        self.brush(color, |brush| unsafe {
            GdipFillEllipse(self.canvas, brush, ((x - radius) * u) as f32, ((self.tall - up - radius) * u) as f32, (2.0 * radius * u) as f32, (2.0 * radius * u) as f32);
        });
    }

    #[allow(clippy::too_many_arguments)]
    fn text(&self, text: &str, family: *mut GpFontFamily, size: f64, x: f64, up: f64, align: StringAlignment, color: u32) {
        if family.is_null() || text.is_empty() {
            return;
        }
        let u = self.unit;
        let text = wide(text);
        let (mut font, mut format): (*mut GpFont, *mut GpStringFormat) = (null_mut(), null_mut());
        const ONE_LINE: i32 = 0x1000; // StringFormatFlagsNoWrap
        // The box the text is placed in: up to the other edge, or both ways from the middle.
        let (left, wide) = match align {
            StringAlignmentNear => (x, self.wide - 2.0 * x),
            StringAlignmentFar => (x - 400.0, 400.0),
            _ => (x - 40.0, 80.0),
        };
        let place = RectF { X: (left * u) as f32, Y: ((self.tall - up - 25.0) * u) as f32, Width: (wide * u) as f32, Height: (50.0 * u) as f32 };
        unsafe {
            GdipCreateFont(family, (size * u) as f32, 0, UnitPixel, &mut font);
            GdipCreateStringFormat(ONE_LINE, 0, &mut format);
            GdipSetStringFormatAlign(format, align);
            GdipSetStringFormatLineAlign(format, StringAlignmentCenter);
            GdipSetStringFormatTrimming(format, StringTrimmingEllipsisCharacter);
            if !font.is_null() {
                self.brush(color, |brush| {
                    GdipDrawString(self.canvas, PCWSTR(text.as_ptr()), -1, font, &place, format, brush);
                });
                GdipDeleteFont(font);
            }
            GdipDeleteStringFormat(format);
        }

    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_click_finds_what_is_drawn_there() {
        // 2160 x 1068, and the windowed place: the bar keeps its proportions to the height.
        for (width, height) in [(2160.0, 1068.0), (1828.0, 962.0)] {
            let unit = height / 720.0;
            let at = |x: f64, up: f64| hit(width, height, x * unit, height - up * unit);
            assert_eq!(at(400.0, 300.0), Hit::Picture);
            assert_eq!(at(PLAY, ROW), Hit::Play);
            assert_eq!(at(BACK, ROW), Hit::Skip(-SKIP));
            assert_eq!(at(AHEAD, ROW), Hit::Skip(SKIP));
            assert_eq!(at(SPEAKER, ROW), Hit::Mute);
            assert_eq!(at(width / unit - CLOSE, ROW), Hit::Close);
            assert_eq!(at(500.0, ROW), Hit::Bar);
            let Hit::Seek(part) = at(width / unit / 2.0, SEEK) else { panic!() };
            assert!((part - 0.5).abs() < 1e-9);
            assert_eq!(at(1.0, SEEK), Hit::Seek(0.0));
        }
    }

    #[test]
    fn times_are_written_as_the_player_does() {
        assert_eq!(clock(75.9), "1:15");
        assert_eq!(clock(3723.0), "1:02:03");
        assert_eq!(clock(f64::NAN), "0:00");
    }
}
