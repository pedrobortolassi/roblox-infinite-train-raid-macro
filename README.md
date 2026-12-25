# Roblox Infinite Train Raid Macro & Live Loot Monitor

A lightweight, external **Windows** automation utility and real-time dashboard built in Python for **Roblox Infinite Train (Hard Raid)** farming.

It automates melee attacks, cooldown-aware `Z` / `X` / `C` skills, cutscene skipping, end-of-raid replay clicking, and automatic loot/drop screenshot archiving — all using standard Windows `SendInput` APIs with **zero memory injection**.

---

## Features

- **Live Dashboard UI (`tkinter`)**
  - Real-time preview of the Roblox window, current detected state (`IN COMBAT`, `CUTSCENE -> SKIP`, `RAID CLEARED -> REPLAY`, `PAUSED`), raid counter, and live `Z` / `X` / `C` cooldown badges.
  - Text-only **Drop Log (Name & Rarity)** panel + dedicated **1M+ Rare Drop Screenshots** gallery.
- **Visual Skill Cooldown Detection (`Z`, `X`, `C`)**
  - Reads the in-game `BAT` HUD directly to detect when `Z`, `X`, or `ULT C` is on cooldown (`3s`, `8s`, `0%`, `82%` dark overlay + white timer ring) and only fires skills when visually ready.
- **Smart Drop OCR & 1M+ Rarity Alerts**
  - Uses built-in **Windows 10/11 OCR** (zero extra installs) to extract the item **name** and **rarity** (`1 IN ...`) from drop banners.
  - Logs **only name and rarity** to `drops_log.txt` for normal drops.
  - Saves a **screenshot** to `drops/` and fires an **audible + visual alert banner** **only** when a drop's rarity is **>= 1,000,000 (1M+)**.
- **Dynamic Screen Search (No Fixed Coordinates Needed)**
  - Uses native **Windows OCR word bounding boxes** (`find_text_center`) to dynamically locate the exact pixel center of **`SKIP`** and **`REPLAY`** buttons on screen regardless of resolution or window size (with automatic relative fallback).
  - **Per-Monitor DPI Awareness** (`SetProcessDpiAwareness`) + `1px` relative hover wiggle before clicking so Roblox UI buttons reliably register hover and click events.
- **Smart Visual State Detection**
  - **Final Boss Clash QTE (`CLICK! CLICK! CLICK!`):** Detects the white/pink boss clash bar and immediately switches to rapid-fire clicking (~25+ clicks/sec) until the clash ends.
  - **Cutscene Skip:** Detects the black letterbox bar and bottom-right `SKIP` button and skips automatically.
  - **End-of-Raid Replay:** Detects the green `REPLAY` button on the `HARD RAID CLEARED IN` screen, increments the raid counter, and clicks `REPLAY`.
- **Roblox-Only Focus Safety Guard**
  - Automatically pauses all mouse/keyboard inputs the moment you `Alt+Tab` away from Roblox, preventing accidental clicks in other applications.

---

## Requirements

- **OS:** Windows 10 / 11
- **Python:** 3.10+ (includes `tkinter`)
- **Dependencies:** `Pillow`

---

## Installation

```powershell
git clone https://github.com/pedrobortolassi/roblox-infinite-train-raid-macro.git
cd roblox-infinite-train-raid-macro
pip install -r requirements.txt
```

---

## Usage

1. Launch Roblox and join the **Infinite Train** raid (recommended: keep the in-game **`AUTO: ON`** toggle enabled so your character walks toward enemies).
2. Run the dashboard:
   ```powershell
   python macro.py
   ```
3. Adjust your `Z`, `X`, and `C` skill cooldowns in the dashboard if needed, focus the Roblox window, and press **`F8`** to start.

### Global Hotkeys

| Key | Action |
| --- | --- |
| **`F8`** | Start / Stop the macro |
| **`F7`** | Recalibrate the **SKIP** button position to your current mouse cursor |
| **`F6`** | Manually capture a loot/drop snapshot right now |
| **`F9`** | Close the application |

---

## Running Tests

Unit tests validate all visual state detectors (`detect_replay_screen`, `detect_cutscene_skip`, `detect_drop_banner`):

```powershell
python -m unittest discover -s tests -v
```

---

## Notes & Limitations

- **Background / Unfocused Input:** The Windows Roblox client ignores synthetic background messages (`PostMessage`/`SendMessage`) and requires foreground focus for `SendInput`. For safety, this tool pauses whenever Roblox is unfocused. If you want to farm completely in the background while using your PC for other tasks, run Roblox inside a virtual machine (Hyper-V, VirtualBox, or VMware).
- **Disclaimer:** This project is an external accessibility/automation macro built strictly for educational and personal use. It does not read, modify, or inject into Roblox process memory. Use responsibly and in accordance with the game's terms of service.

---

## License

[MIT](LICENSE)
