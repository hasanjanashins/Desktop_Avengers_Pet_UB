# Desktop-PokemonPet

A lightweight **Linux, macOS & Windows** desktop virtual-pet overlay using native per-pixel transparency (**GTK3 + GdkPixbuf** on Linux, **AppKit / Cocoa** on macOS, **Win32 `UpdateLayeredWindow`** on Windows). Summon animated Pokemon and classic cartoon buddies directly onto your desktop with **zero window frame, zero titlebar, zero square outline, and zero drop shadow**, staying always on top without interrupting your workflow.

---

## Features

- **Pure Transparent Floating Sprites (Linux, macOS & Windows)**:
  - **Linux**: GTK3 32-bit RGBA visual + undecorated window + transparent CSS + X11/XWayland `XFixes` click-through.
  - **macOS**: Native `NSPanel` (`NSWindowStyleMaskBorderless`, `opaque=False`, `clearColor`, `hasShadow=False`, `ignoresMouseEvents=True`, `NSApplicationActivationPolicyAccessory`).
  - **Windows 10 / 11**: Native Win32 32-bit premultiplied BGRA layered window (`WS_EX_LAYERED` + `UpdateLayeredWindow`, `WS_EX_TOPMOST`, `WS_EX_TOOLWINDOW`, `WS_EX_NOACTIVATE`, `WS_EX_TRANSPARENT`) using Python's built-in `ctypes` + Pillow (no heavy GUI framework required).
- **14 Animated Desktop Buddies with Proportional Widget Sizing**:
  - **10 Avengers Superheroes** (Iron Man, Captain America, Thor, Hulk, Spider-Man, Black Widow, Hawkeye, Doctor Strange, Black Panther, and Scarlet Witch) plus **4 classic characters** (**Mario**, **Luigi**, **Dexter**, and **Johnny Bravo**).
  - **Scaled Widget Sizes**: Standard Avengers & Dexter use `128×128`, **Mario** and **Luigi** are larger (`154×154`), **Hulk** is extra big (`172×172`), and **Johnny Bravo** is the biggest widget (`192×192`).
- **Cel-Shaded Cartoon Action & Power Animations**:
  - Smooth 4×-supersampled cartoon animations triggered on mouse-driven direction changes: Iron Man repulsor blasts, Captain America shield throws, Thor Mjolnir & Asgardian lightning, Hulk ground smash & shockwaves, Spider-Man web shots, Black Widow widow's bite darts, Hawkeye arrow volleys, Doctor Strange spinning Tao Mandala rings, Black Panther vibranium claw slashes, Scarlet Witch chaos magic wisps, Johnny Bravo dance/jump, and Mario/Luigi jumping to bonk a `?` Question Block that pops out a **Super Mushroom** / **1-Up Mushroom**.
- **Non-Intrusive Always-On-Top Overlay (Default)**:
  - **100% Click-Through & Scroll-Through**: Clicks, drags, text selection, and scrolling pass straight through the pet to apps underneath.
  - **Never Steals Focus**: Active editors, browsers, and terminals never lose keyboard focus.
  - **Zero Dock / Taskbar / Switcher Clutter**: Hidden from Linux dock/Alt+Tab, macOS Dock/Cmd+Tab, and Windows Taskbar/Alt+Tab while staying always on top.
- **3D Front-and-Back Depth Movement**:
  - Uses both **front** (`assets/<name>.gif`) and **back** (`assets/<name>_back.gif`) animated sprites.
  - Walking upward/away switches to the back sprite and shrinks smoothly (`0.76×`) for 3D perspective depth; walking downward/toward you switches to the front sprite and scales closer (`1.10×`).
- **Modular Playful & Movement Animations** ([`pet_animations.py`](./pet_animations.py)):
  - **Movement**: `animate_walk()`, `animate_sprint()` (fast dash with cartoon dust puffs), and `animate_depth_walk()` (3D front/back curved depth walks).
  - **Mouse-Triggered Powers & Dizzy Fall**: Moving your mouse near a pet triggers its signature cartoon power/jump/dance animation before scurrying away (`XQueryPointer`/Wayland motion sensor on Linux, `NSEvent.mouseLocation()` on macOS, `GetCursorPos` on Windows). Rapid direction reversals (> 6 changes within 5s by default) trigger a dizzy fall-and-lay-down animation.
- **Full-Screen Unrestricted Roaming (Default) + Optional Border Mode**:
  - By default, pets roam freely across the **entire screen** at all times (`"active_border_enabled": false`).
  - Optionally set `"active_border_enabled": true` in your config file to confine pets to an L-shaped **5 cm** top/left border band while you are actively typing or moving the mouse, unlocking full-screen roaming after `idle_timeout_seconds` (default 60s).
- **Optional Interactive Mode (`--interactive`)**: Re-enables direct dragging, hover-to-pause, double-click Poke Ball toggle, right-click close, and a subtle floating red `×` badge on hover.
- **One-Script Install & Cleanup**: [`install.sh`](./install.sh) for Linux & macOS and [`install-windows.ps1`](./install-windows.ps1) / [`install-windows.bat`](./install-windows.bat) for Windows cleanly install or uninstall without touching your persistent settings file.

---

## Available Buddies

| Character | CLI Argument | Primary Command | Aliases |
| :--- | :--- | :--- | :--- |
| **Iron Man** *(default)* | `ironman` | `spawn-ironman` | `spawn-iron-man`, `spwan-ironman`, `spwan-iron-man` |
| **Captain America** | `captainamerica` | `spawn-captainamerica` | `spawn-captain-america`, `spawn-cap`, `spwan-captainamerica`, `spwan-captain-america` |
| **Thor** | `thor` | `spawn-thor` | `spwan-thor` |
| **Hulk** | `hulk` | `spawn-hulk` | `spwan-hulk` |
| **Spider-Man** | `spiderman` | `spawn-spiderman` | `spawn-spider-man`, `spwan-spiderman`, `spwan-spider-man` |
| **Black Widow** | `blackwidow` | `spawn-blackwidow` | `spawn-black-widow`, `spwan-blackwidow`, `spwan-black-widow` |
| **Hawkeye** | `hawkeye` | `spawn-hawkeye` | `spawn-hawk-eye`, `spwan-hawkeye` |
| **Doctor Strange** | `doctorstrange` | `spawn-doctorstrange` | `spawn-doctor-strange`, `spawn-drstrange`, `spawn-dr-strange`, `spwan-doctorstrange`, `spwan-doctor-strange` |
| **Black Panther** | `blackpanther` | `spawn-blackpanther` | `spawn-black-panther`, `spwan-blackpanther`, `spwan-black-panther` |
| **Scarlet Witch** | `scarletwitch` | `spawn-scarletwitch` | `spawn-scarlet-witch`, `spwan-scarletwitch`, `spwan-scarlet-witch` |
| **Mario** | `mario` | `spawn-mario` | `spwan-mario` |
| **Luigi** | `luigi` | `spawn-luigi` | `spwan-luigi`, `spawn-lugie`, `spwan-lugie` |
| **Dexter** | `dexter` | `spawn-dexter` | `spwan-dexter` |
| **Johnny Bravo** | `johnnybravo` | `spawn-johnnybravo` | `spawn-johnny-bravo`, `spawn-jhony-bravo` |
| **All 14 at once** | `--all` | `spawn-all` | `spwan-all` |
| **Stop buddies** | `--stop [name]` | `stop-pokemon` | `stop-all` |

---

## Installation — Linux

### 1. Prerequisites
- A composited Linux desktop environment (Ubuntu GNOME, KDE Plasma, XFCE, Cinnamon, etc.; X11 or Wayland with XWayland).
- On **Debian / Ubuntu**, [`install.sh`](./install.sh) automatically checks and installs missing system packages via `apt`.
- On **Fedora** or **Arch**, install the native GTK3 + Pillow packages first:
  ```bash
  # Fedora
  sudo dnf install python3-gobject gtk3 gdk-pixbuf2 python3-pillow xrandr

  # Arch Linux
  sudo pacman -S python-gobject gtk3 gdk-pixbuf2 python-pillow xorg-xrandr
  ```

### 2. Install (From Scratch or Clean Reinstall)
Run as your normal desktop user (**do not** run with `sudo`; the script only asks for `sudo` if a Debian/Ubuntu system package is missing):

```bash
git clone https://github.com/psyduck-13/Desktop-PokemonPet.git
cd Desktop-PokemonPet
chmod +x install.sh
./install.sh
source ~/.bashrc
```

### 3. What `install.sh` Sets Up on Linux
- Uses `/usr/bin/python3` with native GTK3 + GdkPixbuf + Pillow (fast ~2s install, no virtualenv bloat).
- Verifies/downloads all 6 front & 6 back sprites plus `poke-ball.png` into `assets/`.
- Forces `GDK_BACKEND=x11` when `DISPLAY` is available (XWayland on GNOME/KDE Wayland) so roaming, always-on-top, click-through, and passive hover reactions work reliably.
- Generates `dist/pokedeskbuddy` and `launch.sh`, symlinks all `spawn-*`, `spwan-*`, and `stop-*` commands into `~/.local/bin`, and updates `~/.bashrc` and `~/.profile` (plus `~/.zshrc` if present).

---

## Installation — macOS

### 1. Prerequisites
- **macOS 11+** (Apple Silicon `arm64` or Intel `x86_64`).
- **Python 3.9+** — install via Homebrew (recommended) or Xcode Command Line Tools:
  ```bash
  brew install python
  # or
  xcode-select --install
  ```

### 2. Install (From Scratch or Clean Reinstall)
Run as your normal macOS user (**do not** use `sudo`):

```bash
git clone https://github.com/psyduck-13/Desktop-PokemonPet.git
cd Desktop-PokemonPet
chmod +x install.sh
./install.sh
source ~/.zshrc
```

### 3. What `install.sh` Sets Up on macOS
- Automatically detects `Darwin` (macOS) and prefers `/opt/homebrew/bin/python3` (Apple Silicon), `/usr/local/bin/python3` (Intel Homebrew), or `python3`.
- Creates a clean local virtual environment at `mac-env/` and installs [`requirements-macos.txt`](./requirements-macos.txt) (`Pillow` + `pyobjc-framework-Cocoa`).
- Verifies/downloads all 6 front & 6 back sprites plus `poke-ball.png` into `assets/`.
- Generates macOS-compatible `dist/pokedeskbuddy` and `launch.sh`, installs all `spawn-*`, `spwan-*`, and `stop-*` commands into `~/.local/bin`, and updates `~/.zshrc` and `~/.zprofile` (plus `~/.bashrc` / `~/.bash_profile` if present).

---

## Installation — Windows

### 1. Prerequisites
- **Windows 10 or Windows 11** (64-bit or ARM64).
- **Python 3.9+** — install from [python.org](https://www.python.org/downloads/windows/) (check **"Add python.exe to PATH"** during setup) or via `winget`:
  ```powershell
  winget install Python.Python.3.12
  ```
- No external GUI toolkit (PyQt/GTK/pywin32) is needed — Windows overlays use native Win32 layered windows (`UpdateLayeredWindow`) via Python's built-in `ctypes` plus `Pillow`.

### 2. Install (From Scratch or Clean Reinstall)

**Option A — PowerShell (recommended):**
```powershell
git clone https://github.com/psyduck-13/Desktop-PokemonPet.git
cd Desktop-PokemonPet
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1
```

**Option B — Command Prompt (`cmd`) or File Explorer:**
```bat
git clone https://github.com/psyduck-13/Desktop-PokemonPet.git
cd Desktop-PokemonPet
install-windows.bat
```
*(You can also double-click `install-windows.bat` directly in File Explorer.)*

After installation finishes, **open a new PowerShell or Command Prompt window** so the updated User `PATH` takes effect, then run:
```powershell
spawn-ironman
spawn-captainamerica
spawn-thor
spawn-hulk
spawn-spiderman
spawn-mario
spawn-johnny-bravo

# Launch all 14 buddies at once
spawn-all

# Stop running buddies
stop-pokemon
```

### 3. What `install-windows.ps1` Sets Up on Windows
- Automatically locates Python 3.9+ (`py -3`, `python`, or `python3`), or accepts `-Python <path>`.
- Creates a clean local virtual environment at `win-env\` and installs [`requirements-windows.txt`](./requirements-windows.txt) (`Pillow`).
- Validates all bundled sprites in `assets\` via `main.py --check-assets`.
- Generates [`launch-windows.cmd`](./install-windows.ps1) (launches pets silently in the background via `pythonw.exe` with no console window, or runs in the foreground when `--debug`, `--stop`, `--list-pets`, or `--check-assets` is passed).
- Creates `.cmd` command shims for all `spawn-*`, `spwan-*`, `spawn-all`, `stop-pokemon`, and `stop-all` commands in `%LOCALAPPDATA%\PokeDeskBuddy\bin` and adds that folder to your User `PATH`.

### 4. Clean Reinstall & Uninstall on Windows

Re-running the installer cleanly resets old launchers, `win-env\`, and runtime PID state while keeping your optional settings file at `%APPDATA%\poke-deskbuddy\config.json` intact:

```powershell
# Clean reinstall
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1

# Specify an explicit Python interpreter
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 -Python C:\Python312\python.exe

# Completely uninstall (removes command shims, PATH entry, win-env\, and runtime state)
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 -Uninstall
```

---

## Clean Reinstall & Uninstall (Linux & macOS)

Reinstall and uninstall both clean up the previous installation:
- Stops running Desktop-PokemonPet instances
- Removes all `spawn-*`, `spwan-*`, and `stop-*` symlinks in `~/.local/bin`
- Deletes runtime logs and PID files in `$XDG_STATE_HOME/poke-deskbuddy` (default: `~/.local/state/poke-deskbuddy`) and any legacy `~/.local/lib/flet-compat` shims
- Cleanly removes `PATH` blocks from `~/.bashrc`, `~/.bash_profile`, `~/.profile`, `~/.zshrc`, and `~/.zprofile`
- Removes local generated artifacts (`dist/`, `build/`, `build-env/`, `mac-env/`, `pokedeskbuddy.spec`, `__pycache__/`, `launch.sh`)

The [persistent JSON settings file](#persistent-pet-configuration) survives reinstall and uninstall, whether you use the default path or select a file with `--config`. Keep custom settings files outside the directories listed for cleanup above.

```bash
# Clean up the old installation and reinstall
./install.sh

# Specify an explicit Python interpreter
./install.sh --python /usr/bin/python3               # Linux example
./install.sh --python /opt/homebrew/bin/python3      # macOS example

# Also delete legacy ~/.flet/bin/flet-0.26.0 cache if upgrading from an older version
./install.sh --purge-flet-cache

# Uninstall (removes symlinks, logs, PID files, and generated files)
./install.sh --uninstall
```

---

## Usage

### Launch as Non-Intrusive Overlays (Default)

```bash
spawn-ironman
spawn-captainamerica
spawn-thor
spawn-hulk
spawn-spiderman
spawn-doctorstrange

# Launch all 14 buddies at once
spawn-all
```

### Stop Running Pets

```bash
# Stop all running pets
stop-pokemon
# or
stop-all

# Stop a specific buddy
stop-pokemon ironman
# or
spawn-ironman --stop
```

### Interactive Mode

Pass `--interactive` to enable direct mouse interaction (still borderless and transparent):

```bash
spawn-ironman --interactive
spawn-all --interactive
```

| Mode / Action | Behavior |
| :--- | :--- |
| **Default (Overlay)** | Floating sprite only, always on top, hidden from Dock/taskbar/switcher, never steals focus, reacts to cursor hover, clicks & scrolls pass straight through |
| **`stop-pokemon [name]`** | Cleanly stops all pets (or one named pet) |
| **`--interactive` → Drag** | Left-click and drag the sprite anywhere on your desktop |
| **`--interactive` → Hover** | Pause roaming, play a hover animation, and show a floating red `×` close badge |
| **`--interactive` → Double-click** | Withdraw the Pokemon into its Poke Ball / release it again |
| **`--interactive` → Click `×` / Right-click** | Fade out and close that pet |

### Persistent pet configuration

Create a JSON file at the default location for your platform:

- **Linux:** `$XDG_CONFIG_HOME/poke-deskbuddy/config.json` if `XDG_CONFIG_HOME` is nonempty
  and absolute; otherwise `~/.config/poke-deskbuddy/config.json`.
- **macOS:** `~/Library/Application Support/poke-deskbuddy/config.json` (ignores `XDG_CONFIG_HOME`).
- **Windows:** `%APPDATA%\poke-deskbuddy\config.json` (fallback: `~\AppData\Roaming\poke-deskbuddy\config.json`).

Include all five keys. These defaults preserve the usual pet behavior:

```json
{
  "animation_speed": 1.0,
  "movement_speed": 1.0,
  "roaming_enabled": true,
  "reduced_motion": false,
  "interaction_enabled": true
}
```

- `animation_speed` scales sprite GIF playback, not overlay timers or movement.
- `movement_speed` scales autonomous travel.
- `roaming_enabled: false` keeps animations in place and still allows manual drag in interactive mode.
- `reduced_motion: true` makes the pet static, with no roaming or reactions. Transition fades and manual controls remain available.
- `interaction_enabled: false` overrides `--interactive` and disables cursor hover reactions.

Optional gesture, border, and pointer-avoidance keys (see [`config.example.json`](./config.example.json); omitted keys use these defaults):

```json
{
  "animation_speed": 1.0,
  "movement_speed": 1.0,
  "roaming_enabled": true,
  "reduced_motion": false,
  "interaction_enabled": true,
  "fall_enabled": true,
  "fall_change_threshold": 6,
  "fall_window_seconds": 5.0,
  "fall_lay_seconds": 3.5,
  "active_border_enabled": false,
  "idle_timeout_seconds": 60.0,
  "active_border_band_cm": 5.0,
  "pointer_avoid_enabled": true,
  "pointer_avoid_radius": 115.0
}
```

- `fall_enabled`: enables the falling & laying-down gesture when the pet changes movement too frequently.
- `fall_change_threshold`: triggers falling when movement changes **more than** this integer count (`> 6` by default, i.e. on the 7th change).
- `fall_window_seconds`: sliding time window in seconds for counting rapid movement changes (default `5.0`).
- `fall_lay_seconds`: how long the pet lays down dizzy/resting before standing back up (default `3.5`).
- `active_border_enabled`: optional 5 cm top/left border confinement during active mouse/keyboard use (default `false` — unrestricted full-screen roaming).
- `idle_timeout_seconds`: inactivity threshold before full-screen roaming resumes when `active_border_enabled` is `true` (default `60.0`).
- `active_border_band_cm`: physical top & left border margin width in centimeters when `active_border_enabled` is `true` (default `5.0`).
- `pointer_avoid_enabled` / `pointer_avoid_radius`: enables and sets the cursor avoidance radius in pixels (default `true`, `115.0`).

Use `--config PATH` to choose another file. Use an absolute path with installed aliases
because they change directories; direct `main.py` invocations accept relative paths.
`--all` forwards the chosen path to each pet. Launching never creates or writes the
configuration file. A missing file uses defaults; an invalid existing file aborts
before launch. Fix the file separately or remove it to use defaults; reinstalling
does not repair or remove it. `--list-pets`, `--check-assets`, and
`--stop` ignore configuration, even with an explicit `--config`.

---

## Debugging Installation & Runtime Issues

### General Diagnostics (Linux & macOS)

1. **Trace the installer line-by-line** to see the exact command that failed:
   ```bash
   bash -x ./install.sh
   ```
2. **Run a pet in foreground debug mode** so errors print directly in your terminal instead of a background log:
   ```bash
   spawn-psyduck --debug
   ```
3. **Inspect background logs and PID files**:
   ```bash
   ls -la ~/.local/state/poke-deskbuddy/
   cat ~/.local/state/poke-deskbuddy/*.log
   ```
4. **`spawn-psyduck: command not found` after installing**:
   - Reload your shell config (`source ~/.bashrc` on Linux or `source ~/.zshrc` on macOS) or open a new terminal.
   - Verify symlinks and `PATH`:
     ```bash
     ls -la ~/.local/bin/spawn-*
     echo "$PATH" | tr ':' '\n' | grep '\.local/bin'
     ```
5. **Installer says `Run as your normal desktop user, not with sudo/root`**:
   - Run `./install.sh` without `sudo`. Installing as root puts symlinks and shell config into `/root` instead of your desktop user's `$HOME`.
6. **Sprite download fails (`curl: (6) Could not resolve host` or timeout)**:
   - All 6 front + 6 back sprites and `poke-ball.png` are included in `assets/`; `curl` is only called if a sprite file is missing or empty.
   - Check internet/proxy settings, or manually place the missing `<name>.gif` / `<name>_back.gif` into `assets/` and re-run `./install.sh`.

---

### Linux Troubleshooting

- **Installer fails with `Python runtime check failed ... (requires GTK3/PyGObject, GdkPixbuf, and Pillow)`**:
  - Verify the system Python modules directly:
    ```bash
    /usr/bin/python3 -c "import gi; gi.require_version('Gtk','3.0'); gi.require_version('GdkPixbuf','2.0'); from gi.repository import Gtk, Gdk, GdkPixbuf; from PIL import Image; print('OK')"
    ```
  - If you use `pyenv`, `conda`, or `uv`, your default `python3` won't have distro `gi` bindings. Explicitly pass the system Python:
    ```bash
    ./install.sh --python /usr/bin/python3
    ```
  - On Ubuntu/Debian, reinstall the system packages if broken:
    ```bash
    sudo apt-get update
    sudo apt-get install --reinstall -y python3-gi gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0 python3-pil x11-xserver-utils
    ```
- **Pet launches in background (`Launch requested`), but nothing appears on screen**:
  - Run `spawn-psyduck --debug` and check `~/.local/state/poke-deskbuddy/psyduck.log` for any Python traceback.
  - Check that your display variables are set:
    ```bash
    echo "DISPLAY=$DISPLAY WAYLAND_DISPLAY=$WAYLAND_DISPLAY XDG_SESSION_TYPE=$XDG_SESSION_TYPE"
    ```
- **Pets stay stuck in the center of the screen, go behind windows, or block clicks (Ubuntu GNOME / Wayland)**:
  - Native Wayland ignores `window.move()`, `keep_above`, and X11 `XFixes` click-through. `launch.sh` automatically forces `GDK_BACKEND=x11` (XWayland) whenever `DISPLAY` is set.
  - Confirm the pet is running on XWayland with 32-bit RGBA transparency and click-through enabled:
    ```bash
    xwininfo -name "Poke-DeskBuddy - Psyduck" | grep -E "Window id|Depth|Absolute"
    xprop -name "Poke-DeskBuddy - Psyduck" _NET_WM_STATE WM_HINTS
    ```
  - Expected: `Depth: 32`, `_NET_WM_STATE_ABOVE`, `_NET_WM_STATE_SKIP_TASKBAR`, and `Client accepts input or input focus: False`.
  - If you are on a pure Wayland session with no XWayland (`DISPLAY` is empty), install/enable XWayland or set `POKEDESKBUDDY_ALLOW_WAYLAND=1` (note: roaming positioning and click-through are restricted by Wayland compositors without XWayland).
- **A black/solid square appears behind the sprite instead of transparency**:
  - Make sure desktop compositing is enabled in your window manager (enabled by default on GNOME, KDE, Cinnamon; on XFCE check *Window Manager Tweaks → Compositor → Enable display compositing*; on i3/Openbox run `picom`).
- **Upgrading from an older Flet/PyInstaller build**:
  - Run `./install.sh --purge-flet-cache` to cleanly wipe all legacy `build-env/`, `flet-compat`, and `~/.flet/bin/flet-0.26.0` files.

---

### macOS Troubleshooting

- **`Python 3 not found` or `xcrun: error: invalid active developer path`**:
  - Install Homebrew Python or Apple Command Line Tools, then re-run `./install.sh`:
    ```bash
    brew install python
    # or
    xcode-select --install
    ```
- **`pip install` fails while building `pyobjc-framework-Cocoa` or `Pillow` inside `mac-env/`**:
  - This usually happens with an outdated Apple system Python (`3.9`) or missing wheels for a brand-new Python preview release. Use Homebrew Python 3.11–3.13 instead:
    ```bash
    brew install python@3.12
    ./install.sh --python /opt/homebrew/bin/python3.12   # Apple Silicon
    # or on Intel Mac:
    ./install.sh --python /usr/local/bin/python3.12
    ```
  - Test the macOS runtime directly:
    ```bash
    ./mac-env/bin/python -c "import AppKit, Foundation; from PIL import Image; print('macOS runtime OK')"
    ```
- **Error `mac-env/bin/python: No such file or directory` after moving or renaming the repo folder**:
  - Python virtualenvs store absolute paths. Just re-run `./install.sh` from the new folder location to cleanly rebuild `mac-env/` and update all `~/.local/bin` symlinks.
- **`spawn-psyduck` runs, but nothing shows on screen**:
  - Run `spawn-psyduck --debug` to view any AppKit/PyObjC tracebacks in the foreground.
  - Check `~/.local/state/poke-deskbuddy/psyduck.log`.
  - If running over SSH or inside a headless terminal session without GUI access, macOS WindowServer will block `NSApplication` windows — launch from a local macOS Terminal / iTerm2 session.
- **Commands not found in Terminal (zsh vs bash)**:
  - macOS defaults to `zsh`. Reload `~/.zshrc`:
    ```bash
    source ~/.zshrc
    ```
  - If you use `bash` on macOS, ensure `~/.bash_profile` sources `~/.bashrc` or run `source ~/.bash_profile`.
- **Clean reinstall after a broken macOS setup**:
  ```bash
  ./install.sh
  ```

---

### Windows Troubleshooting

- **`Python 3.9+ was not found`**:
  - Install Python from [python.org](https://www.python.org/downloads/windows/) (check **"Add python.exe to PATH"**) or run `winget install Python.Python.3.12`, open a new terminal, and re-run `.\install-windows.bat`.
  - Or pass your Python path explicitly:
    ```powershell
    powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 -Python "C:\Users\<You>\AppData\Local\Programs\Python\Python312\python.exe"
    ```
- **PowerShell says `running scripts is disabled on this system`**:
  - Use `.\install-windows.bat` or run PowerShell with `-ExecutionPolicy Bypass`:
    ```powershell
    powershell -ExecutionPolicy Bypass -File .\install-windows.ps1
    ```
- **`spawn-ironman` is not recognized after installing**:
  - Open a **new** PowerShell or Command Prompt window so Windows reloads your updated User `PATH`, and verify `%LOCALAPPDATA%\PokeDeskBuddy\bin` exists.
- **Pet does not appear on screen or closes immediately**:
  - Run in foreground debug mode to view any Python errors directly:
    ```powershell
    spawn-mario --debug
    ```
  - Verify the Windows runtime inside `win-env\`:
    ```powershell
    .\win-env\Scripts\python.exe -c "import ctypes, win_overlay; from PIL import Image; print('Windows runtime OK')"
    ```
- **Moved or renamed the repository folder**:
  - Re-run `.\install-windows.bat` from the new location to rebuild `win-env\` and refresh all `%LOCALAPPDATA%\PokeDeskBuddy\bin` shims.

---

## Project Structure

```text
Desktop-PokemonPet/
├── main.py                   # Cross-platform CLI, sizing, PID manager & Linux GTK3 backend
├── mac_overlay.py            # Native macOS AppKit/Cocoa transparent overlay backend
├── win_overlay.py            # Native Windows Win32 layered-window transparent overlay backend
├── pet_animations.py         # Modular animations, cel-shaded cartoon effects & BehaviorDirector
├── pet_config.py             # Persistent JSON configuration defaults, validation & atomic persistence
├── activity_monitor.py       # Cross-platform keyboard/mouse idle monitor & 5cm border math
├── x11_overlay.py            # Linux X11/XWayland click-through, no-focus & passive cursor helper
├── install.sh                # Linux & macOS installer and uninstaller
├── install-windows.ps1       # Windows 10/11 PowerShell installer and uninstaller
├── install-windows.bat       # Windows Command Prompt / double-click installer wrapper
├── build.sh                  # Wrapper delegating to install.sh
├── config.example.json       # Example configuration with all core & optional keys
├── requirements.txt          # Linux Python dependencies
├── requirements-macos.txt    # macOS Python dependencies (Pillow + pyobjc-framework-Cocoa)
├── requirements-windows.txt  # Windows Python dependencies (Pillow)
└── assets/                   # Animated front/back/dance/jump GIFs + poke-ball.png
```

---

## Adding Another Pokemon

1. Download the Gen V front & back animated sprites from PokeAPI into `assets/`:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/versions/generation-v/black-white/animated/<pokedex-id>.gif -o assets/<name>.gif
   curl -fsSL https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/versions/generation-v/black-white/animated/back/<pokedex-id>.gif -o assets/<name>_back.gif
   ```
2. Add `"<name>": ("<name>.gif", "<name>_back.gif")` to `POKEMON` and `"spawn-<name>": "<name>"` to `COMMAND_POKEMON` in [`main.py`](./main.py).
3. Add `<name>:<pokedex-id>` to `SPRITE_SPECS` and the new alias to `ALIASES` & `launch.sh` in [`install.sh`](./install.sh).
4. Re-run `./install.sh`.

---

## Credits & Contributing

- Sprite assets are sourced from [PokeAPI](https://pokeapi.co/).
- Originally inspired by [poke-deskbuddy](https://github.com/redromnon/poke-deskbuddy).
- Contributions are welcome via Pull Request.
