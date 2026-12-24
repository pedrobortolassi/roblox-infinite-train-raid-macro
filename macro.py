"""Roblox Infinite Train Raid Macro & Live Loot Monitor.

A lightweight, external Windows automation tool with a real-time dark dashboard
designed for Roblox Anime Raid / Infinite Train (Hard) gameplay:
- DPI-aware relative coordinate targeting (works on any resolution / windowed mode)
- Roblox-safe UI clicking (cursor positioning + relative hover wiggle via SendInput)
- Automatic cutscene SKIP detection & clicking
- Automatic end-of-raid REPLAY detection, LOOT capture, and click
- Rare drop banner detection & automatic screenshot/log archiving
- Individual skill cooldown timers (Z, X, C) configurable in real time
- Automatic focus safety guard (pauses immediately when Roblox is not focused)
"""

import ctypes
import ctypes.wintypes as wintypes
import os
import threading
import time
from datetime import datetime
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageGrab, ImageTk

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
LOG_KEY = 0x75      # F6 -> Capture loot snapshot manually
EXIT_KEY = 0x78     # F9 -> Exit application

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DROPS_DIR = os.path.join(BASE_DIR, "drops")
LOG_FILE = os.path.join(BASE_DIR, "drops_log.txt")
os.makedirs(DROPS_DIR, exist_ok=True)

# Relative coordinates inside the Roblox client area (0.0 to 1.0)
REL_SKIP_BTN = (0.925, 0.922)      # Cutscene SKIP button (bottom-right)
REL_REPLAY_BTN = (0.815, 0.948)    # End-of-raid green REPLAY button
REL_CENTER_ATTACK = (0.50, 0.50)   # Center of Roblox viewport for melee swings

# Hardware scan codes (required by Roblox via SendInput)
SCAN_Z = 0x2C
SCAN_X = 0x2D
SCAN_C = 0x2E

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

    # Fallback using PrintWindow so the live dashboard preview works even when unfocused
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
        bmi.biHeight = -wh  # top-down bitmap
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
# VISUAL GAME STATE DETECTORS
# ============================================================================
def avg_rgb(img, rx1, ry1, rx2, ry2):
    """Compute the average (R, G, B) tuple in a normalized crop region."""
    w, h = img.size
    x1 = int(w * rx1)
    y1 = int(h * ry1)
    x2 = max(x1 + 1, int(w * rx2))
    y2 = max(y1 + 1, int(h * ry2))
    crop = img.crop((x1, y1, x2, y2))
    getter = getattr(crop, "get_flattened_data", crop.getdata)
    pixels = list(getter())
    if not pixels:
        return (0.0, 0.0, 0.0)
    count = len(pixels)
    r = sum(p[0] for p in pixels) / count
    g = sum(p[1] for p in pixels) / count
    b = sum(p[2] for p in pixels) / count
    return (r, g, b)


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
# MACRO ENGINE & LIVE DASHBOARD GUI
# ============================================================================
class RobloxMacroApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Roblox Infinite Train Raid Macro & Loot Monitor")
        self.root.geometry("980x620")
        self.root.configure(bg="#12141a")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.running = False
        self.stop_program = False
        self.status_text = "STOPPED"
        self.raids_count = 0
        self.drops_count = 0

        # Relative button coordinates (SKIP can be recalibrated with F7)
        self.rel_skip = REL_SKIP_BTN
        self.rel_replay = REL_REPLAY_BTN

        # Configurable per-skill cooldowns (seconds) & toggles
        self.cd_z_var = tk.DoubleVar(value=5.0)
        self.cd_x_var = tk.DoubleVar(value=8.0)
        self.cd_c_var = tk.DoubleVar(value=15.0)
        self.attack_enabled_var = tk.BooleanVar(value=True)
        self.auto_replay_var = tk.BooleanVar(value=True)
        self.auto_skip_var = tk.BooleanVar(value=True)

        self.last_z = 0.0
        self.last_x = 0.0
        self.last_c = 0.0
        self.last_replay_click = 0.0
        self.was_drop_banner = False
        self.was_replay_screen = False

        self.latest_preview_img = None
        self.loot_thumbs = []
        self.log_entries = []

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
            top, text="Capture Loot (F6)", command=lambda: self.capture_loot("MANUAL"),
            bg="#3b82f6", fg="#ffffff", font=("Segoe UI", 9, "bold"),
            relief="flat", padx=10, pady=4, cursor="hand2",
        ).pack(side="right", padx=4)

        tk.Button(
            top, text="Open Drops Folder", command=lambda: os.startfile(DROPS_DIR),
            bg="#2d3342", fg="#e6eaf2", font=("Segoe UI", 9),
            relief="flat", padx=10, pady=4, cursor="hand2",
        ).pack(side="right", padx=4)

        # Two-column layout
        body = tk.Frame(self.root, bg="#12141a", padx=12, pady=10)
        body.pack(fill="both", expand=True)

        # Left column: Live preview + settings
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
        self.lbl_raids.pack(side="left", padx=(0, 16))
        self.lbl_drops = tk.Label(
            stats_bar, text="Loot Captures: 0", bg="#1c202a", fg="#60a5fa", font=("Segoe UI", 10, "bold")
        )
        self.lbl_drops.pack(side="left", padx=(0, 16))
        self.lbl_cd = tk.Label(
            stats_bar, text="Skills: Z ready | X ready | C ready",
            bg="#1c202a", fg="#cbd5e1", font=("Segoe UI", 9),
        )
        self.lbl_cd.pack(side="right")

        cfg_card = tk.Frame(left, bg="#1c202a", padx=12, pady=10)
        cfg_card.pack(fill="both", expand=True, pady=(10, 0))

        tk.Label(
            cfg_card, text="Skill Cooldowns (seconds) & Options", bg="#1c202a", fg="#9aa4b8",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")

        cd_row = tk.Frame(cfg_card, bg="#1c202a")
        cd_row.pack(fill="x", pady=(8, 6))

        for label, var in [
            ("Skill Z (s):", self.cd_z_var),
            ("Skill X (s):", self.cd_x_var),
            ("ULT C (s):", self.cd_c_var),
        ]:
            tk.Label(cd_row, text=label, bg="#1c202a", fg="#e6eaf2", font=("Segoe UI", 9)).pack(side="left", padx=(0, 4))
            tk.Spinbox(
                cd_row, from_=0.5, to=120.0, increment=0.5, textvariable=var, width=5,
                bg="#12141a", fg="#ffffff", insertbackground="#ffffff", relief="flat",
            ).pack(side="left", padx=(0, 14))

        chk_row = tk.Frame(cfg_card, bg="#1c202a")
        chk_row.pack(fill="x", pady=(4, 6))
        for text, var in [
            ("Center Attack", self.attack_enabled_var),
            ("Auto Skip Cutscene", self.auto_skip_var),
            ("Auto Replay", self.auto_replay_var),
        ]:
            tk.Checkbutton(
                chk_row, text=text, variable=var, bg="#1c202a", fg="#e6eaf2",
                selectcolor="#12141a", activebackground="#1c202a",
                activeforeground="#ffffff", font=("Segoe UI", 9),
            ).pack(side="left", padx=(0, 12))

        tk.Label(
            cfg_card,
            text="• Only sends inputs when Roblox is focused (Alt+Tab pauses safely).\n"
                 "• Press F7 with your cursor over the SKIP button to recalibrate if needed.\n"
                 "• Tip: Keep in-game AUTO: ON enabled so your character moves toward enemies.",
            bg="#1c202a", fg="#94a3b8", justify="left", font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(4, 0))

        # Right column: Loot history + activity log
        right = tk.Frame(body, bg="#1c202a", width=340, padx=10, pady=10)
        right.pack(side="right", fill="both")
        right.pack_propagate(False)

        tk.Label(
            right, text="Recent Loot & Drops", bg="#1c202a", fg="#9aa4b8",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")

        canvas_wrap = tk.Frame(right, bg="#12141a")
        canvas_wrap.pack(fill="both", expand=True, pady=(6, 6))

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
            right, height=6, bg="#0b0d12", fg="#cbd5e1",
            font=("Consolas", 8), relief="flat", state="disabled",
        )
        self.log_box.pack(fill="x")

    def log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        self.log_entries.append(line)
        print(line)

        def _append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.root.after(0, _append)

    def add_loot_card(self, title, img_crop, filepath):
        self.drops_count += 1
        thumb = img_crop.copy()
        thumb.thumbnail((300, 110))

        def _add():
            photo = ImageTk.PhotoImage(thumb)
            self.loot_thumbs.append(photo)
            card = tk.Frame(self.loot_inner, bg="#1c202a", padx=6, pady=6)
            card.pack(fill="x", padx=4, pady=4)
            tk.Label(card, text=title, bg="#1c202a", fg="#fbbf24", font=("Segoe UI", 8, "bold")).pack(anchor="w")
            lbl = tk.Label(card, image=photo, bg="#0b0d12", cursor="hand2")
            lbl.pack(pady=(3, 0))
            lbl.bind("<Button-1>", lambda e, p=filepath: os.startfile(p))
            self.loot_canvas.yview_moveto(1.0)

        self.root.after(0, _add)

    def capture_loot(self, reason="LOOT", img=None):
        hwnd = find_roblox_hwnd()
        if img is None and hwnd:
            img = capture_window_image(hwnd)
        if img is None:
            self.log("Roblox window not found for loot capture.")
            return

        w, h = img.size
        if reason == "RAID_LOOT":
            crop = img.crop((int(w * 0.45), int(h * 0.67), int(w * 0.95), int(h * 0.90)))
        else:
            crop = img.crop((int(w * 0.08), int(h * 0.25), int(w * 0.92), int(h * 0.66)))

        ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        filename = f"{reason.lower()}_{ts}.png"
        filepath = os.path.join(DROPS_DIR, filename)
        crop.save(filepath)

        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] ({reason}) drops/{filename}\n")

        self.log(f"Saved {reason} -> drops/{filename}")
        self.add_loot_card(f"{datetime.now().strftime('%H:%M:%S')} — {reason}", crop, filepath)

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

            # 1. End-of-raid screen -> Capture LOOT & click REPLAY
            if detect_replay_screen(img):
                self.status_text = "RAID CLEARED -> REPLAY"
                if not self.was_replay_screen:
                    self.raids_count += 1
                    self.capture_loot("RAID_LOOT", img=img)
                    self.was_replay_screen = True

                if self.auto_replay_var.get() and (now - self.last_replay_click) >= 1.5:
                    rx = left + int(w * self.rel_replay[0])
                    ry = top + int(h * self.rel_replay[1])
                    click_ui_button(rx, ry, clicks=2)
                    self.last_replay_click = now
                    self.log("Clicked REPLAY.")
                time.sleep(0.3)
                continue
            else:
                self.was_replay_screen = False

            # 2. Cutscene -> Click SKIP
            if self.auto_skip_var.get() and detect_cutscene_skip(img):
                self.status_text = "CUTSCENE -> SKIP"
                sx = left + int(w * self.rel_skip[0])
                sy = top + int(h * self.rel_skip[1])
                click_ui_button(sx, sy, clicks=2)
                time.sleep(0.35)
                continue

            # 3. Rare drop banner -> Archive snapshot
            if detect_drop_banner(img):
                if not self.was_drop_banner:
                    self.capture_loot("RARE_DROP", img=img)
                    self.was_drop_banner = True
            else:
                self.was_drop_banner = False

            # 4. Combat: fire skills respecting individual cooldowns
            self.status_text = "IN COMBAT"
            try:
                cd_z = max(0.5, float(self.cd_z_var.get()))
                cd_x = max(0.5, float(self.cd_x_var.get()))
                cd_c = max(0.5, float(self.cd_c_var.get()))
            except Exception:
                cd_z, cd_x, cd_c = 5.0, 8.0, 15.0

            if now - self.last_z >= cd_z:
                press_key(SCAN_Z)
                self.last_z = now
                time.sleep(0.08)
            elif now - self.last_x >= cd_x:
                press_key(SCAN_X)
                self.last_x = now
                time.sleep(0.08)
            elif now - self.last_c >= cd_c:
                press_key(SCAN_C)
                self.last_c = now
                time.sleep(0.08)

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
                self.capture_loot("MANUAL")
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
        self.lbl_drops.configure(text=f"Loot Captures: {self.drops_count}")

        now = time.time()
        try:
            rz = max(0.0, float(self.cd_z_var.get()) - (now - self.last_z))
            rx = max(0.0, float(self.cd_x_var.get()) - (now - self.last_x))
            rc = max(0.0, float(self.cd_c_var.get()) - (now - self.last_c))
        except Exception:
            rz = rx = rc = 0.0
        sz = "ready" if rz == 0 else f"{rz:.1f}s"
        sx = "ready" if rx == 0 else f"{rx:.1f}s"
        sc = "ready" if rc == 0 else f"{rc:.1f}s"
        self.lbl_cd.configure(text=f"Skills: Z {sz} | X {sx} | C {sc}")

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
