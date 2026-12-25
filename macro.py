"""Roblox Infinite Train Raid Macro & Live Loot Monitor.

A lightweight, external Windows automation tool with a real-time dark dashboard
designed for Roblox Anime Raid / Infinite Train (Hard) gameplay:
- Real-time visual cooldown detection for Z, X, and C (ULT) skill slots
- DPI-aware relative coordinate targeting (works on any resolution / windowed mode)
- Roblox-safe UI clicking (cursor positioning + relative hover wiggle via SendInput)
- Automatic cutscene SKIP detection & clicking
- Automatic end-of-raid REPLAY detection & clicking
- Built-in Windows OCR drop parser: logs only item name + rarity for every drop,
  and saves a screenshot + triggers an audible & visual alert ONLY for 1M+ rarity drops
- Automatic focus safety guard (pauses immediately when Roblox is not focused)
"""

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import winsound
from datetime import datetime
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageGrab, ImageOps, ImageTk

# ============================================================================
# DPI AWARENESS (prevents scaled-monitor click offsets on Windows)
# ============================================================================
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI aware
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

# ============================================================================
# CONSTANTS & DEFAULT SETTINGS
# ============================================================================
TOGGLE_KEY = 0x77   # F8 -> Start / Stop macro
POS_KEY = 0x76      # F7 -> Calibrate SKIP button to current mouse position
LOG_KEY = 0x75      # F6 -> Capture drop/OCR manually right now
EXIT_KEY = 0x78     # F9 -> Exit application

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DROPS_DIR = os.path.join(BASE_DIR, "drops")
LOG_FILE = os.path.join(BASE_DIR, "drops_log.txt")
os.makedirs(DROPS_DIR, exist_ok=True)

# Rarity threshold for saving screenshots and firing alerts (1,000,000 = 1M)
RARE_ALERT_THRESHOLD = 1_000_000

# Relative coordinates inside the Roblox client area (0.0 to 1.0)
REL_SKIP_BTN = (0.925, 0.922)      # Cutscene SKIP button (bottom-right)
REL_REPLAY_BTN = (0.815, 0.948)    # End-of-raid green REPLAY button
REL_CENTER_ATTACK = (0.50, 0.50)   # Center of Roblox viewport for melee swings

# Skill slot regions (Z, X, C) inside the Roblox client area
SKILL_SLOTS = {
    "Z": (0.785, 0.840, 0.835, 0.920),
    "X": (0.850, 0.840, 0.900, 0.920),
    "C": (0.915, 0.840, 0.965, 0.920),
}

# Hardware scan codes (required by Roblox via SendInput)
SCAN_Z = 0x2C
SCAN_X = 0x2D
SCAN_C = 0x2E
SKILL_SCANCODES = {"Z": SCAN_Z, "X": SCAN_X, "C": SCAN_C}

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
PW_RENDERFULLCONTENT = 0x00000002

PUL = ctypes.POINTER(ctypes.c_ulong)


class KeyBdInput(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", PUL),
    ]


class HardwareInput(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_ulong),
        ("wParamL", ctypes.c_short),
        ("wParamH", ctypes.c_ushort),
    ]


class MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", PUL),
    ]


class InputI(ctypes.Union):
    _fields_ = [
        ("ki", KeyBdInput),
        ("mi", MouseInput),
        ("hi", HardwareInput),
    ]


class Input(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_ulong),
        ("ii", InputI),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_ulong),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", ctypes.c_ushort),
        ("biBitCount", ctypes.c_ushort),
        ("biCompression", ctypes.c_ulong),
        ("biSizeImage", ctypes.c_ulong),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", ctypes.c_ulong),
        ("biClrImportant", ctypes.c_ulong),
    ]


# ============================================================================
# WINDOW & INPUT HELPERS
# ============================================================================
def find_roblox_hwnd():
    """Return the window handle (HWND) of the visible Roblox window, or None."""
    hwnd = user32.FindWindowW(None, "Roblox")
    if hwnd and user32.IsWindowVisible(hwnd):
        return hwnd
    return None


def is_roblox_foreground(hwnd):
    """Return True only when the Roblox window currently has foreground focus."""
    if not hwnd:
        return False
    return user32.GetForegroundWindow() == hwnd


def get_client_rect_screen(hwnd):
    """Return (left, top, width, height) of the Roblox client area in screen coordinates."""
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    pt = POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None
    return (pt.x, pt.y, w, h)


def capture_window_image(hwnd):
    """Capture the Roblox client viewport as a PIL RGB Image."""
    rect = get_client_rect_screen(hwnd)
    if not rect:
        return None
    left, top, w, h = rect

    if is_roblox_foreground(hwnd):
        try:
            return ImageGrab.grab(bbox=(left, top, left + w, top + h), all_screens=True)
        except Exception:
            pass

    try:
        win_rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(win_rect))
        ww = win_rect.right - win_rect.left
        wh = win_rect.bottom - win_rect.top
        if ww <= 0 or wh <= 0:
            return None

        hwnd_dc = user32.GetWindowDC(hwnd)
        mfc_dc = gdi32.CreateCompatibleDC(hwnd_dc)
        hbmp = gdi32.CreateCompatibleBitmap(hwnd_dc, ww, wh)
        old_bmp = gdi32.SelectObject(mfc_dc, hbmp)

        ok = user32.PrintWindow(hwnd, mfc_dc, PW_RENDERFULLCONTENT)
        if not ok:
            user32.PrintWindow(hwnd, mfc_dc, 0)

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = ww
        bmi.biHeight = -wh
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = ctypes.create_string_buffer(ww * wh * 4)
        gdi32.GetDIBits(mfc_dc, hbmp, 0, wh, buf, ctypes.byref(bmi), 0)

        gdi32.SelectObject(mfc_dc, old_bmp)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(mfc_dc)
        user32.ReleaseDC(hwnd, hwnd_dc)

        img = Image.frombuffer("RGBA", (ww, wh), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")
        cx = max(0, left - win_rect.left)
        cy = max(0, top - win_rect.top)
        return img.crop((cx, cy, min(ww, cx + w), min(wh, cy + h)))
    except Exception:
        return None


def press_key(scan_code, hold=0.05):
    """Send a hardware scan-code key press and release via SendInput."""
    extra = ctypes.c_ulong(0)
    ii_down = InputI()
    ii_down.ki = KeyBdInput(0, scan_code, KEYEVENTF_SCANCODE, 0, ctypes.pointer(extra))
    user32.SendInput(1, ctypes.byref(Input(INPUT_KEYBOARD, ii_down)), ctypes.sizeof(Input))
    time.sleep(hold)
    ii_up = InputI()
    ii_up.ki = KeyBdInput(0, scan_code, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, 0, ctypes.pointer(extra))
    user32.SendInput(1, ctypes.byref(Input(INPUT_KEYBOARD, ii_up)), ctypes.sizeof(Input))


def _mouse_relative_wiggle():
    """Send a 1px relative mouse wiggle so Roblox registers UI button hover state."""
    extra = ctypes.c_ulong(0)
    ii1 = InputI()
    ii1.mi = MouseInput(1, 0, 0, MOUSEEVENTF_MOVE, 0, ctypes.pointer(extra))
    user32.SendInput(1, ctypes.byref(Input(INPUT_MOUSE, ii1)), ctypes.sizeof(Input))
    time.sleep(0.015)
    ii2 = InputI()
    ii2.mi = MouseInput(-1, 0, 0, MOUSEEVENTF_MOVE, 0, ctypes.pointer(extra))
    user32.SendInput(1, ctypes.byref(Input(INPUT_MOUSE, ii2)), ctypes.sizeof(Input))


def left_click(hold=0.04):
    """Perform a hardware left mouse click via SendInput."""
    extra = ctypes.c_ulong(0)
    ii_down = InputI()
    ii_down.mi = MouseInput(0, 0, 0, MOUSEEVENTF_LEFTDOWN, 0, ctypes.pointer(extra))
    user32.SendInput(1, ctypes.byref(Input(INPUT_MOUSE, ii_down)), ctypes.sizeof(Input))
    time.sleep(hold)
    ii_up = InputI()
    ii_up.mi = MouseInput(0, 0, 0, MOUSEEVENTF_LEFTUP, 0, ctypes.pointer(extra))
    user32.SendInput(1, ctypes.byref(Input(INPUT_MOUSE, ii_up)), ctypes.sizeof(Input))


def click_ui_button(x, y, clicks=1):
    """Move cursor to a Roblox UI button, trigger hover wiggle, and click."""
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.03)
    _mouse_relative_wiggle()
    time.sleep(0.03)
    for _ in range(clicks):
        left_click(0.05)
        time.sleep(0.05)


def key_pressed(vk_code):
    """Return True if the given virtual key is currently held down."""
    return (user32.GetAsyncKeyState(vk_code) & 0x8000) != 0


# ============================================================================
# VISUAL GAME STATE & COOLDOWN DETECTORS
# ============================================================================
def _get_pixels(crop):
    getter = getattr(crop, "get_flattened_data", crop.getdata)
    return list(getter())


def avg_rgb(img, rx1, ry1, rx2, ry2):
    """Compute the average (R, G, B) tuple in a normalized crop region."""
    w, h = img.size
    x1 = int(w * rx1)
    y1 = int(h * ry1)
    x2 = max(x1 + 1, int(w * rx2))
    y2 = max(y1 + 1, int(h * ry2))
    pixels = _get_pixels(img.crop((x1, y1, x2, y2)))
    if not pixels:
        return (0.0, 0.0, 0.0)
    count = len(pixels)
    return (
        sum(p[0] for p in pixels) / count,
        sum(p[1] for p in pixels) / count,
        sum(p[2] for p in pixels) / count,
    )


def is_skill_on_cooldown(img, slot_box):
    """Visually detect whether a Z/X/C skill slot shows a cooldown overlay (e.g. '3s', '8s', '0%', '82%').

    When on cooldown, the slot has a dark dimmed background (>45% dark pixels),
    crisp white timer/percentage text (>5% bright white pixels), and very few midtones (<20%).
    """
    w, h = img.size
    rx1, ry1, rx2, ry2 = slot_box
    crop = img.crop((int(w * rx1), int(h * ry1), max(int(w * rx1) + 1, int(w * rx2)), max(int(h * ry1) + 1, int(h * ry2))))
    pixels = _get_pixels(crop)
    if not pixels:
        return False
    total = len(pixels)
    dark = sum(1 for r, g, b in pixels if max(r, g, b) < 55)
    white = sum(1 for r, g, b in pixels if min(r, g, b) > 220)
    mid = sum(1 for r, g, b in pixels if 70 <= ((r + g + b) / 3) <= 210)
    return (dark / total) > 0.45 and (white / total) > 0.05 and (mid / total) < 0.20


def detect_boss_clash_qte(img):
    """Detect the final boss 'CLICK! CLICK! CLICK!' QTE clash bar (white + hot-pink bar)."""
    w, h = img.size
    crop = img.crop((int(w * 0.18), int(h * 0.765), max(int(w * 0.18) + 1, int(w * 0.79)), max(int(h * 0.765) + 1, int(h * 0.810))))
    pixels = _get_pixels(crop)
    if not pixels:
        return False
    total = len(pixels)
    white = sum(1 for r, g, b in pixels if r > 215 and g > 220 and b > 225)
    pink = sum(1 for r, g, b in pixels if r > 215 and g < 140 and b > 120)
    return ((white + pink) / total) > 0.65 and (white / total) > 0.02 and (pink / total) > 0.02


def detect_replay_screen(img):
    """Detect the bright green REPLAY button on the 'HARD RAID CLEARED IN' screen."""
    r, g, b = avg_rgb(img, 0.75, 0.92, 0.88, 0.97)
    return g > 140 and (g - r) > 45 and (g - b) > 45


def detect_cutscene_skip(img):
    """Detect the black top letterbox bar and bottom-right gray SKIP button."""
    tr, tg, tb = avg_rgb(img, 0.35, 0.01, 0.65, 0.05)
    top_is_black = tr < 18 and tg < 18 and tb < 18

    sr, sg, sb = avg_rgb(img, 0.89, 0.90, 0.96, 0.95)
    skip_is_gray = (
        75 < sr < 190
        and 75 < sg < 190
        and 85 < sb < 205
        and abs(sr - sg) < 20
    )
    return top_is_black and skip_is_gray


def detect_drop_banner(img):
    """Detect the rare item drop banner (dark background + glowing center card + right text)."""
    bg_r, bg_g, bg_b = avg_rgb(img, 0.18, 0.42, 0.32, 0.48)
    dark_bg = bg_r < 45 and bg_g < 45 and bg_b < 45

    br, bg, bb = avg_rgb(img, 0.44, 0.35, 0.56, 0.365)
    tr, tg, tb = avg_rgb(img, 0.58, 0.42, 0.78, 0.49)
    bright_card = (br + bg + bb) / 3 > 70
    bright_text = (tr + tg + tb) / 3 > 85
    return dark_bg and bright_card and bright_text


# ============================================================================
# BUILT-IN WINDOWS OCR & RARITY PARSER (zero external installs)
# ============================================================================
_WIN_OCR_WORDS_PS = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ImgPath = $env:OCR_IMG_PATH
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
Function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImgPath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$items = @()
if ($engine) {
    $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    foreach ($line in $res.Lines) {
        foreach ($w in $line.Words) {
            $r = $w.BoundingRect
            $items += [PSCustomObject]@{
                text = $w.Text
                x = [int]$r.X
                y = [int]$r.Y
                w = [int]$r.Width
                h = [int]$r.Height
            }
        }
    }
}
ConvertTo-Json -InputObject $items -Compress
"""


def ocr_scan_words(pil_img, upscale=1):
    """Run native Windows OCR and return a list of {'text', 'x', 'y', 'w', 'h'} in image pixels."""
    w, h = pil_img.size
    if upscale > 1:
        prep = pil_img.resize((max(1, w * upscale), max(1, h * upscale)), Image.Resampling.LANCZOS)
        prep = ImageOps.autocontrast(prep.convert("L"))
    else:
        prep = pil_img

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_path = tf.name
        prep.save(tmp_path)

        env = os.environ.copy()
        env["OCR_IMG_PATH"] = tmp_path
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _WIN_OCR_WORDS_PS],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        raw = proc.stdout.strip()
        if not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, dict):
            data = [data]
        results = []
        for item in data:
            results.append({
                "text": str(item.get("text", "")),
                "x": int(item.get("x", 0) / upscale),
                "y": int(item.get("y", 0) / upscale),
                "w": max(1, int(item.get("w", 1) / upscale)),
                "h": max(1, int(item.get("h", 1) / upscale)),
            })
        return results
    except Exception:
        return []
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def find_text_center(img, target_text, min_y_ratio=0.0, prefer_lowest=True):
    """Search the screen image for target_text (case-insensitive) and return its (cx, cy) pixel center.

    When multiple matches exist (e.g. 'AUTO REPLAY IN 4' above the green 'REPLAY' button),
    prefer_lowest=True selects the lowest match on screen (the actual button).
    """
    target = target_text.upper()
    h = img.size[1]
    matches = []
    for word in ocr_scan_words(img, upscale=1):
        cleaned = re.sub(r"[^A-Z0-9]", "", word["text"].upper())
        if cleaned == target:
            cx = word["x"] + word["w"] // 2
            cy = word["y"] + word["h"] // 2
            if cy >= int(h * min_y_ratio):
                matches.append((cx, cy, word["h"]))
    if not matches:
        return None
    if prefer_lowest:
        best = max(matches, key=lambda m: (m[1], m[2]))
    else:
        best = matches[0]
    return (best[0], best[1])


def find_skill_slots_from_hud(img):
    """Dynamically locate Z, X, and C skill slot boxes above the HUD key labels."""
    w, h = img.size
    # Only inspect the bottom-right HUD quadrant for speed and accuracy
    ox, oy = int(w * 0.72), int(h * 0.78)
    hud_crop = img.crop((ox, oy, w, h))
    words = ocr_scan_words(hud_crop, upscale=2)

    found = {}
    for word in words:
        key = re.sub(r"[^A-Z]", "", word["text"].upper())
        if key in ("Z", "X", "C"):
            cx = ox + word["x"] + word["w"] // 2
            cy = oy + word["y"] + word["h"] // 2
            # Skill icon box sits directly above the key badge
            box_w = int(w * 0.05)
            box_h = int(h * 0.08)
            x1 = max(0, cx - box_w // 2) / w
            x2 = min(w, cx + box_w // 2) / w
            y2 = max(0, cy - int(h * 0.02)) / h
            y1 = max(0, y2 - box_h / h)
            found[key] = (x1, y1, x2, y2)
    return found


def ocr_image_windows(pil_img):
    """Run native Windows 10/11 WinRT OCR on a PIL Image and return recognized text."""
    words = ocr_scan_words(pil_img, upscale=2)
    return " ".join(w["text"] for w in words).strip()


def parse_rarity_value(text):
    """Parse rarity odds from text like '1 IN 47478', '1 IN 1,500,000', or '1 IN 2.5M'.

    Returns (numeric_odds: int, formatted_label: str).
    """
    if not text:
        return 0, "Unknown"

    cleaned = text.upper().replace("@", "8").replace("O", "0")
    # Match "1 IN <number>[K|M|B]" or standalone big number
    m = re.search(r"(?:1\s*IN\s*)?(\d[\d,\.]*)\s*([KMB])?\b", cleaned)
    if not m:
        return 0, text.strip()

    num_str, suffix = m.group(1), m.group(2)
    try:
        if suffix:
            val = float(num_str.replace(",", ""))
            mult = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[suffix]
            odds = int(round(val * mult))
        else:
            # Remove thousand separators (commas/dots) when no K/M/B suffix
            digits = re.sub(r"[^\d]", "", num_str)
            odds = int(digits) if digits else 0
    except ValueError:
        return 0, text.strip()

    if odds <= 0:
        return 0, text.strip()
    return odds, f"1 IN {odds:,}"


def extract_drop_info(img):
    """Extract (item_name, rarity_value, rarity_label) from a drop banner screenshot."""
    w, h = img.size
    name_crop = img.crop((int(w * 0.17), int(h * 0.37), int(w * 0.43), int(h * 0.56)))
    rarity_crop = img.crop((int(w * 0.56), int(h * 0.40), int(w * 0.82), int(h * 0.53)))

    raw_name = ocr_image_windows(name_crop)
    raw_rarity = ocr_image_windows(rarity_crop)

    cleaned_name = re.sub(r"[^A-Za-z0-9\s'-]+", "", raw_name)
    item_name = re.sub(r"\s+", " ", cleaned_name).strip() or "Unknown Item"
    rarity_val, rarity_label = parse_rarity_value(raw_rarity)
    return item_name, rarity_val, rarity_label


def play_rare_alert_sound():
    """Play a distinct triple chime for 1M+ rarity drops without blocking the main loop."""
    def _beep():
        try:
            for freq, dur in [(880, 140), (1175, 140), (1568, 280)]:
                winsound.Beep(freq, dur)
                time.sleep(0.05)
        except Exception:
            pass
    threading.Thread(target=_beep, daemon=True).start()


# ============================================================================
# MACRO ENGINE & LIVE DASHBOARD GUI
# ============================================================================
class RobloxMacroApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Roblox Infinite Train Raid Macro & Loot Monitor")
        self.root.geometry("980x640")
        self.root.configure(bg="#12141a")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.running = False
        self.stop_program = False
        self.status_text = "STOPPED"
        self.raids_count = 0
        self.drops_count = 0
        self.rare_1m_count = 0

        self.rel_skip = REL_SKIP_BTN
        self.rel_replay = REL_REPLAY_BTN

        # Visual cooldown state & dynamically discovered HUD boxes
        self.skill_slots = dict(SKILL_SLOTS)
        self.hud_calibrated = False
        self.skill_on_cd = {"Z": False, "X": False, "C": False}
        self.last_skill_press = {"Z": 0.0, "X": 0.0, "C": 0.0}

        self.attack_enabled_var = tk.BooleanVar(value=True)
        self.auto_replay_var = tk.BooleanVar(value=True)
        self.auto_skip_var = tk.BooleanVar(value=True)
        self.sound_alert_var = tk.BooleanVar(value=True)

        self.last_replay_click = 0.0
        self.was_drop_banner = False
        self.was_replay_screen = False

        self.latest_preview_img = None
        self.loot_thumbs = []

        self._build_ui()

        threading.Thread(target=self.macro_loop, daemon=True).start()
        threading.Thread(target=self.hotkey_loop, daemon=True).start()
        threading.Thread(target=self.preview_loop, daemon=True).start()
        self.root.after(250, self.ui_refresh)

    def _build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")

        # Header Bar
        top = tk.Frame(self.root, bg="#181c24", padx=14, pady=10)
        top.pack(fill="x")

        tk.Label(
            top, text="ROBLOX RAID MONITOR", bg="#181c24", fg="#ffffff",
            font=("Segoe UI", 13, "bold"),
        ).pack(side="left")

        self.status_badge = tk.Label(
            top, text=" STOPPED ", bg="#3a3f4b", fg="#ffffff",
            font=("Segoe UI", 10, "bold"), padx=10, pady=4,
        )
        self.status_badge.pack(side="left", padx=16)

        self.toggle_btn = tk.Button(
            top, text="Start Macro (F8)", command=self.toggle_macro,
            bg="#22c55e", fg="#08120c", font=("Segoe UI", 10, "bold"),
            relief="flat", padx=12, pady=4, cursor="hand2",
        )
        self.toggle_btn.pack(side="right", padx=4)

        tk.Button(
            top, text="Scan Drop Now (F6)", command=lambda: self.handle_drop_capture(manual=True),
            bg="#3b82f6", fg="#ffffff", font=("Segoe UI", 9, "bold"),
            relief="flat", padx=10, pady=4, cursor="hand2",
        ).pack(side="right", padx=4)

        tk.Button(
            top, text="Open 1M+ Drops", command=lambda: os.startfile(DROPS_DIR),
            bg="#2d3342", fg="#e6eaf2", font=("Segoe UI", 9),
            relief="flat", padx=10, pady=4, cursor="hand2",
        ).pack(side="right", padx=4)

        # Rare 1M+ Alert Banner (hidden until triggered)
        self.alert_banner = tk.Label(
            self.root, text="", bg="#f59e0b", fg="#111827",
            font=("Segoe UI", 11, "bold"), pady=6,
        )

        # Two-column layout
        body = tk.Frame(self.root, bg="#12141a", padx=12, pady=10)
        body.pack(fill="both", expand=True)

        # Left column: Live preview + visual cooldown indicators
        left = tk.Frame(body, bg="#12141a")
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))

        prev_card = tk.Frame(left, bg="#1c202a", padx=10, pady=10)
        prev_card.pack(fill="x")

        tk.Label(
            prev_card, text="Live Preview — Roblox Window", bg="#1c202a", fg="#9aa4b8",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")

        self.preview_label = tk.Label(
            prev_card, text="Waiting for Roblox window...",
            bg="#0b0d12", fg="#6b7280", width=62, height=15,
        )
        self.preview_label.pack(pady=(6, 4))

        stats_bar = tk.Frame(prev_card, bg="#1c202a")
        stats_bar.pack(fill="x", pady=(4, 0))

        self.lbl_raids = tk.Label(
            stats_bar, text="Raids: 0", bg="#1c202a", fg="#4ade80", font=("Segoe UI", 10, "bold")
        )
        self.lbl_raids.pack(side="left", padx=(0, 14))
        self.lbl_drops = tk.Label(
            stats_bar, text="Drops Logged: 0", bg="#1c202a", fg="#60a5fa", font=("Segoe UI", 10, "bold")
        )
        self.lbl_drops.pack(side="left", padx=(0, 14))
        self.lbl_rare = tk.Label(
            stats_bar, text="1M+ Rares: 0", bg="#1c202a", fg="#fbbf24", font=("Segoe UI", 10, "bold")
        )
        self.lbl_rare.pack(side="left")

        cfg_card = tk.Frame(left, bg="#1c202a", padx=12, pady=10)
        cfg_card.pack(fill="both", expand=True, pady=(10, 0))

        tk.Label(
            cfg_card, text="Visual Skill Cooldown Status (Auto-Detected from HUD)", bg="#1c202a", fg="#9aa4b8",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")

        cd_row = tk.Frame(cfg_card, bg="#1c202a")
        cd_row.pack(fill="x", pady=(8, 8))

        self.skill_badges = {}
        for k, label in [("Z", "Z: READY"), ("X", "X: READY"), ("C", "ULT C: READY")]:
            b = tk.Label(
                cd_row, text=f" {label} ", bg="#16a34a", fg="#ffffff",
                font=("Segoe UI", 9, "bold"), padx=10, pady=4,
            )
            b.pack(side="left", padx=(0, 10))
            self.skill_badges[k] = b

        chk_row = tk.Frame(cfg_card, bg="#1c202a")
        chk_row.pack(fill="x", pady=(2, 6))
        for text, var in [
            ("Center Attack", self.attack_enabled_var),
            ("Auto Skip Cutscene", self.auto_skip_var),
            ("Auto Replay", self.auto_replay_var),
            ("1M+ Sound Alert", self.sound_alert_var),
        ]:
            tk.Checkbutton(
                chk_row, text=text, variable=var, bg="#1c202a", fg="#e6eaf2",
                selectcolor="#12141a", activebackground="#1c202a",
                activeforeground="#ffffff", font=("Segoe UI", 9),
            ).pack(side="left", padx=(0, 10))

        tk.Label(
            cfg_card,
            text="• Skills Z/X/C are only pressed when visually OFF cooldown (no white timer/ring).\n"
                 "• All drops log ONLY Name + Rarity to drops_log.txt.\n"
                 "• Screenshots & alerts trigger ONLY for drops with rarity >= 1,000,000 (1M+).",
            bg="#1c202a", fg="#94a3b8", justify="left", font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(4, 0))

        # Right column: Text Drop Log + 1M+ Rare Screenshots
        right = tk.Frame(body, bg="#1c202a", width=350, padx=10, pady=10)
        right.pack(side="right", fill="both")
        right.pack_propagate(False)

        tk.Label(
            right, text="Drop Log (Name & Rarity)", bg="#1c202a", fg="#9aa4b8",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")

        self.drop_log_box = tk.Text(
            right, height=11, bg="#0b0d12", fg="#e2e8f0",
            font=("Consolas", 9), relief="flat", state="disabled",
        )
        self.drop_log_box.tag_configure("rare", foreground="#fbbf24", font=("Consolas", 9, "bold"))
        self.drop_log_box.pack(fill="x", pady=(6, 8))

        tk.Label(
            right, text="1M+ Rare Drop Screenshots", bg="#1c202a", fg="#fbbf24",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")

        canvas_wrap = tk.Frame(right, bg="#12141a")
        canvas_wrap.pack(fill="both", expand=True, pady=(4, 6))

        self.loot_canvas = tk.Canvas(canvas_wrap, bg="#12141a", highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_wrap, orient="vertical", command=self.loot_canvas.yview)
        self.loot_inner = tk.Frame(self.loot_canvas, bg="#12141a")
        self.loot_inner.bind(
            "<Configure>",
            lambda e: self.loot_canvas.configure(scrollregion=self.loot_canvas.bbox("all")),
        )
        self.loot_canvas.create_window((0, 0), window=self.loot_inner, anchor="nw")
        self.loot_canvas.configure(yscrollcommand=scrollbar.set)
        self.loot_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.log_box = tk.Text(
            right, height=5, bg="#0b0d12", fg="#94a3b8",
            font=("Consolas", 8), relief="flat", state="disabled",
        )
        self.log_box.pack(fill="x")

    def log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        print(line)

        def _append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.root.after(0, _append)

    def append_drop_log(self, item_name, rarity_label, is_rare_1m):
        ts = datetime.now().strftime("%H:%M:%S")
        prefix = "★ [1M+] " if is_rare_1m else "• "
        line = f"{prefix}[{ts}] {item_name} | {rarity_label}\n"

        def _append():
            self.drop_log_box.configure(state="normal")
            if is_rare_1m:
                self.drop_log_box.insert("end", line, "rare")
            else:
                self.drop_log_box.insert("end", line)
            self.drop_log_box.see("end")
            self.drop_log_box.configure(state="disabled")

        self.root.after(0, _append)

    def show_rare_alert(self, item_name, rarity_label):
        def _show():
            self.alert_banner.configure(text=f"  ★ RARE 1M+ DROP ALERT: {item_name} ({rarity_label}) ★  ")
            self.alert_banner.pack(fill="x", after=self.root.winfo_children()[0])
            self.root.after(10000, self.alert_banner.pack_forget)

        self.root.after(0, _show)
        if self.sound_alert_var.get():
            play_rare_alert_sound()

    def add_rare_screenshot_card(self, title, img_crop, filepath):
        thumb = img_crop.copy()
        thumb.thumbnail((310, 105))

        def _add():
            photo = ImageTk.PhotoImage(thumb)
            self.loot_thumbs.append(photo)
            card = tk.Frame(self.loot_inner, bg="#262112", padx=6, pady=6)
            card.pack(fill="x", padx=4, pady=4)
            tk.Label(card, text=title, bg="#262112", fg="#fbbf24", font=("Segoe UI", 8, "bold")).pack(anchor="w")
            lbl = tk.Label(card, image=photo, bg="#0b0d12", cursor="hand2")
            lbl.pack(pady=(3, 0))
            lbl.bind("<Button-1>", lambda e, p=filepath: os.startfile(p))
            self.loot_canvas.yview_moveto(1.0)

        self.root.after(0, _add)

    def handle_drop_capture(self, img=None, manual=False):
        """Parse drop name & rarity via Windows OCR.

        - Always logs Name + Rarity to drops_log.txt and the UI drop list.
        - Saves a screenshot and triggers an alert ONLY if rarity >= 1,000,000 (1M+).
        """
        if img is None:
            hwnd = find_roblox_hwnd()
            if hwnd:
                img = capture_window_image(hwnd)
        if img is None:
            self.log("Roblox window not found.")
            return

        def _worker(frame):
            item_name, rarity_val, rarity_label = extract_drop_info(frame)
            is_rare_1m = rarity_val >= RARE_ALERT_THRESHOLD
            self.drops_count += 1

            ts_full = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            log_line = f"[{ts_full}] {item_name} | {rarity_label}"
            if is_rare_1m:
                log_line += " [1M+ RARE]"
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(log_line + "\n")

            self.append_drop_log(item_name, rarity_label, is_rare_1m)
            self.log(f"Drop: {item_name} ({rarity_label})")

            if is_rare_1m:
                self.rare_1m_count += 1
                w, h = frame.size
                crop = frame.crop((int(w * 0.08), int(h * 0.25), int(w * 0.92), int(h * 0.66)))
                ts_file = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", item_name).strip("_")[:30] or "rare"
                filename = f"rare_1m_{safe_name}_{ts_file}.png"
                filepath = os.path.join(DROPS_DIR, filename)
                crop.save(filepath)
                self.add_rare_screenshot_card(f"★ {item_name} ({rarity_label})", crop, filepath)
                self.show_rare_alert(item_name, rarity_label)
                self.log(f"1M+ RARE SCREENSHOT SAVED -> drops/{filename}")
            elif manual:
                self.log("Rarity below 1M — logged text only (no screenshot saved).")

        threading.Thread(target=_worker, args=(img.copy(),), daemon=True).start()

    def toggle_macro(self):
        self.running = not self.running
        if self.running:
            self.status_text = "RUNNING"
            self.log("Macro STARTED.")
        else:
            self.status_text = "STOPPED"
            self.log("Macro STOPPED.")

    def calibrate_skip(self):
        hwnd = find_roblox_hwnd()
        if not hwnd:
            self.log("Open Roblox before calibrating SKIP.")
            return
        rect = get_client_rect_screen(hwnd)
        if not rect:
            return
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        left, top, w, h = rect
        rx = max(0.0, min(1.0, (pt.x - left) / w))
        ry = max(0.0, min(1.0, (pt.y - top) / h))
        self.rel_skip = (rx, ry)
        self.log(f"Calibrated SKIP button to ({rx:.3f}, {ry:.3f})")

    def preview_loop(self):
        while not self.stop_program:
            hwnd = find_roblox_hwnd()
            if hwnd:
                img = capture_window_image(hwnd)
                if img is not None:
                    self.latest_preview_img = img
            time.sleep(0.8)

    def macro_loop(self):
        while not self.stop_program:
            if not self.running:
                time.sleep(0.08)
                continue

            hwnd = find_roblox_hwnd()
            if not hwnd:
                self.status_text = "ROBLOX NOT FOUND"
                time.sleep(0.4)
                continue

            if not is_roblox_foreground(hwnd):
                self.status_text = "PAUSED (unfocused)"
                time.sleep(0.2)
                continue

            rect = get_client_rect_screen(hwnd)
            if not rect:
                time.sleep(0.2)
                continue
            left, top, w, h = rect
            now = time.time()

            img = capture_window_image(hwnd)
            if img is None:
                time.sleep(0.15)
                continue

            # 1. Final Boss QTE Clash ("CLICK! CLICK! CLICK!") -> Rapid click burst
            if detect_boss_clash_qte(img):
                self.status_text = "BOSS CLASH -> RAPID CLICK!"
                cx = left + int(w * REL_CENTER_ATTACK[0])
                cy = top + int(h * REL_CENTER_ATTACK[1])
                user32.SetCursorPos(cx, cy)
                for _ in range(8):
                    if not self.running or self.stop_program:
                        break
                    left_click(0.015)
                    time.sleep(0.02)
                continue

            # 2. End-of-raid screen -> Locate REPLAY text dynamically & click
            if detect_replay_screen(img):
                self.status_text = "RAID CLEARED -> REPLAY"
                if not self.was_replay_screen:
                    self.raids_count += 1
                    self.log(f"Raid #{self.raids_count} cleared!")
                    self.was_replay_screen = True

                if self.auto_replay_var.get() and (now - self.last_replay_click) >= 1.5:
                    pos = find_text_center(img, "REPLAY", min_y_ratio=0.75)
                    if pos:
                        rx, ry = left + pos[0], top + pos[1]
                    else:
                        rx, ry = left + int(w * self.rel_replay[0]), top + int(h * self.rel_replay[1])
                    click_ui_button(rx, ry, clicks=2)
                    self.last_replay_click = now
                    self.log(f"Clicked REPLAY at ({rx}, {ry}).")
                time.sleep(0.3)
                continue
            else:
                self.was_replay_screen = False

            # 3. Cutscene -> Locate SKIP text dynamically & click
            if self.auto_skip_var.get() and detect_cutscene_skip(img):
                self.status_text = "CUTSCENE -> SKIP"
                pos = find_text_center(img, "SKIP", min_y_ratio=0.75)
                if pos:
                    sx, sy = left + pos[0], top + pos[1]
                else:
                    sx, sy = left + int(w * self.rel_skip[0]), top + int(h * self.rel_skip[1])
                click_ui_button(sx, sy, clicks=2)
                time.sleep(0.35)
                continue

            # 4. Drop banner -> OCR Name + Rarity (screenshot + alert ONLY if >= 1M)
            if detect_drop_banner(img):
                if not self.was_drop_banner:
                    self.handle_drop_capture(img=img, manual=False)
                    self.was_drop_banner = True
            else:
                self.was_drop_banner = False

            # 5. Combat: Auto-discover Z/X/C HUD slots once, then detect cooldowns visually
            self.status_text = "IN COMBAT"
            if not self.hud_calibrated:
                discovered = find_skill_slots_from_hud(img)
                if len(discovered) >= 2:
                    self.skill_slots.update(discovered)
                    self.hud_calibrated = True
                    self.log(f"Auto-located HUD skills: {sorted(discovered.keys())}")

            for key in ("Z", "X", "C"):
                on_cd = is_skill_on_cooldown(img, self.skill_slots[key])
                self.skill_on_cd[key] = on_cd
                if not on_cd and (now - self.last_skill_press[key]) >= 0.8:
                    press_key(SKILL_SCANCODES[key])
                    self.last_skill_press[key] = now
                    time.sleep(0.08)
                    break

            # 5. Melee attack click in center of viewport
            if self.attack_enabled_var.get():
                cx = left + int(w * REL_CENTER_ATTACK[0])
                cy = top + int(h * REL_CENTER_ATTACK[1])
                user32.SetCursorPos(cx, cy)
                left_click(0.03)

            time.sleep(0.14)

    def hotkey_loop(self):
        while not self.stop_program:
            if key_pressed(TOGGLE_KEY):
                self.root.after(0, self.toggle_macro)
                while key_pressed(TOGGLE_KEY):
                    time.sleep(0.05)

            if key_pressed(POS_KEY):
                self.calibrate_skip()
                while key_pressed(POS_KEY):
                    time.sleep(0.05)

            if key_pressed(LOG_KEY):
                self.handle_drop_capture(manual=True)
                while key_pressed(LOG_KEY):
                    time.sleep(0.05)

            if key_pressed(EXIT_KEY):
                self.root.after(0, self.on_close)
                break

            time.sleep(0.04)

    def ui_refresh(self):
        if self.stop_program:
            return

        color_map = {
            "STOPPED": "#3a3f4b",
            "IN COMBAT": "#16a34a",
            "BOSS CLASH -> RAPID CLICK!": "#ec4899",
            "CUTSCENE -> SKIP": "#eab308",
            "RAID CLEARED -> REPLAY": "#2563eb",
            "PAUSED (unfocused)": "#d97706",
            "ROBLOX NOT FOUND": "#dc2626",
        }
        bg = color_map.get(self.status_text, "#3a3f4b")
        self.status_badge.configure(text=f" {self.status_text} ", bg=bg)
        if self.running:
            self.toggle_btn.configure(text="Stop Macro (F8)", bg="#ef4444", fg="#ffffff")
        else:
            self.toggle_btn.configure(text="Start Macro (F8)", bg="#22c55e", fg="#08120c")

        self.lbl_raids.configure(text=f"Raids: {self.raids_count}")
        self.lbl_drops.configure(text=f"Drops Logged: {self.drops_count}")
        self.lbl_rare.configure(text=f"1M+ Rares: {self.rare_1m_count}")

        for key, label_prefix in [("Z", "Z"), ("X", "X"), ("C", "ULT C")]:
            on_cd = self.skill_on_cd[key]
            if on_cd:
                self.skill_badges[key].configure(text=f" {label_prefix}: COOLDOWN ", bg="#dc2626")
            else:
                self.skill_badges[key].configure(text=f" {label_prefix}: READY ", bg="#16a34a")

        if self.latest_preview_img is not None:
            prev = self.latest_preview_img.copy()
            prev.thumbnail((560, 315))
            self._preview_photo = ImageTk.PhotoImage(prev)
            self.preview_label.configure(image=self._preview_photo, text="", width=560, height=315)

        self.root.after(250, self.ui_refresh)

    def on_close(self):
        self.stop_program = True
        self.running = False
        self.root.destroy()


def main():
    root = tk.Tk()
    RobloxMacroApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
