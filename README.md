# Desktop-PokemonPet

A lightweight **Linux & macOS** desktop virtual-pet overlay using native per-pixel transparency (**GTK3 + GdkPixbuf** on Linux, **AppKit / Cocoa** on macOS). Summon animated pixel-art Pokemon directly onto your desktop with **zero window frame, zero titlebar, zero square outline, and zero drop shadow**, staying always on top without interrupting your workflow.

---

## Features

- **Pure Transparent Floating Sprites (Linux & macOS)**:
  - **Linux**: GTK3 32-bit RGBA visual + undecorated window + transparent CSS + X11/XWayland `XFixes` click-through.
  - **macOS**: Native `NSPanel` (`NSWindowStyleMaskBorderless`, `opaque=False`, `clearColor`, `hasShadow=False`, `ignoresMouseEvents=True`, `NSApplicationActivationPolicyAccessory`).
- **12 Animated Pixel-Art & Cartoon Desktop Buddies**: 8 Pokemon (Pikachu, Bulbasaur, Charmander, Jigglypuff, Psyduck, Snorlax, Meowth, and Squirtle Squad with black sunglasses) plus 4 classic characters (**Mario**, **Luigi**, **Dexter**, and **Johnny Bravo**).
- **Non-Intrusive Always-On-Top Overlay (Default)**:
  - **100% Click-Through & Scroll-Through**: Clicks, drags, text selection, and scrolling pass straight through the pet to apps underneath.
  - **Never Steals Focus**: Active editors, browsers, and terminals never lose keyboard focus.
  - **Zero Dock / Taskbar / Switcher Clutter**: Hidden from Linux dock/Alt+Tab and macOS Dock/Cmd+Tab while staying always on top across all workspaces/Spaces.
- **3D Front-and-Back Depth Movement**:
  - Uses both **front** (`assets/<name>.gif`) and **back** (`assets/<name>_back.gif`) animated sprites.
  - Walking upward/away switches to the back sprite and shrinks smoothly (`0.76×`) for 3D perspective depth; walking downward/toward you switches to the front sprite and scales closer (`1.10×`).
- **Modular Playful & Movement Animations** ([`pet_animations.py`](./pet_animations.py)):
  - **Movement**: `animate_walk()` (step bounce & waddle), `animate_sprint()` (fast dash with pixel dust puffs), and `animate_depth_walk()` (3D front/back curved depth walks).
  - **Playful Stationary & Hover Animations**: `animate_happy_hop()` (joyful hops with floating `♥`), `animate_spin_dance()` (360° 3D turnaround spin with `✦`), `animate_look_around()` (curious left/right/behind peek), `animate_wiggle_play()` (excited shimmy with `♪`), and `animate_cozy_nap()` (peaceful breathing bob with `zZ`).
  - **Unpredictable Randomized Sequencing**: `BehaviorDirector` combines all movements and playful animations in a non-repeating weighted random order tailored to each Pokemon's personality.
  - **Passive Cursor Avoidance & Hover Reactions**: Moving your mouse near a pet makes it playfully scurry away from the pointer while obeying active roaming rules (including the 5 cm top/left border band), and hovering triggers playful reactions even while click-through is active (`XQueryPointer` on Linux, `NSEvent.mouseLocation()` on macOS).
- **Activity-Aware Top & Left Border Mode**:
  - **Active use (mouse/keyboard used within the last 60 seconds)**: Pets smoothly move to the top or left screen edge and stay confined within an L-shaped **5 cm** margin band along the top and left borders (computed from physical monitor dimensions in mm, falling back to 96 DPI).
  - **Idle (> 1 minute without mouse or keyboard activity)**: Pets automatically resume full-screen animations and roaming across the entire desktop.
- **Optional Interactive Mode (`--interactive`)**: Re-enables direct dragging, hover-to-pause, double-click Poke Ball toggle, right-click close, and a subtle floating red `×` badge on hover.
- **One-Script Install & Cleanup**: [`install.sh`](./install.sh) works on both Linux and macOS (Bash 3.2+ compatible), cleaning up old runtime state and generated files without resetting your pet settings.

---

## Available Pokemon

| Pokemon | CLI Argument | Primary Command | Aliases |
| :--- | :--- | :--- | :--- |
| **Pikachu** *(default)* | `pikachu` | `spawn-pikachu` | `spwan-pikachu` |
| **Bulbasaur** | `bulbasaur` | `spawn-bulbasaur` | `spwan-bulbasaur` |
| **Charmander** | `charmander` | `spawn-charmander` | `spwan-charmander`, `spwan-charmender` |
| **Jigglypuff** | `jigglypuff` | `spawn-jigglypuff` | `spwan-jigglypuff`, `spwan-giglipuff` |
| **Psyduck** | `psyduck` | `spawn-psyduck` | `spwan-psyduck` |
| **Snorlax** | `snorlax` | `spawn-snorlax` | `spwan-snorlax`, `spawn-snoarlax`, `spwan-snoarlax` |
| **Meowth** | `meowth` | `spawn-meowth` | `spwan-meowth` |
| **Squirtle** *(black specs)* | `squirtle` | `spawn-squirtle` | `spwan-squirtle` |
| **Mario** | `mario` | `spawn-mario` | `spwan-mario` |
| **Luigi** | `luigi` | `spawn-luigi` | `spwan-luigi`, `spawn-lugie`, `spwan-lugie` |
| **Dexter** | `dexter` | `spawn-dexter` | `spwan-dexter` |
| **Johnny Bravo** | `johnnybravo` | `spawn-johnnybravo` | `spawn-johnny-bravo`, `spawn-jhony-bravo` |
| **All 12 at once** | `--all` | `spawn-all` | `spwan-all` |
| **Stop pets** | `--stop [name]` | `stop-pokemon` | `stop-all` |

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

## Clean Reinstall & Uninstall (Both OSes)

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
spawn-pikachu
spawn-bulbasaur
spawn-charmander
spawn-jigglypuff
spawn-psyduck
spawn-snorlax

# Launch all 6 Pokemon at once
spawn-all
```

### Stop Running Pets

```bash
# Stop all running pets
stop-pokemon
# or
stop-all

# Stop a specific Pokemon
stop-pokemon psyduck
# or
spawn-psyduck --stop
```

### Interactive Mode

Pass `--interactive` to enable direct mouse interaction (still borderless and transparent):

```bash
spawn-psyduck --interactive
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
- `idle_timeout_seconds`: mouse/keyboard inactivity threshold before full-screen roaming resumes (default `60.0`).
- `active_border_band_cm`: physical top & left border margin width in centimeters during active use (default `5.0`).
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

## Project Structure

```text
Desktop-PokemonPet/
├── main.py                  # Cross-platform CLI, PID manager & Linux GTK3 backend
├── mac_overlay.py           # Native macOS AppKit/Cocoa transparent overlay backend
├── pet_animations.py        # Modular walk/sprint/3D-depth/playful animations & BehaviorDirector
├── pet_config.py            # Persistent JSON configuration defaults, validation & atomic persistence
├── activity_monitor.py      # Cross-platform keyboard/mouse idle monitor & 5cm border math
├── x11_overlay.py           # Linux X11/XWayland click-through, no-focus & passive cursor helper
├── install.sh               # Cross-platform (Linux & macOS) installer and uninstaller
├── build.sh                 # Wrapper delegating to install.sh
├── requirements.txt         # Linux Python dependencies
├── requirements-macos.txt   # macOS Python dependencies (Pillow + pyobjc-framework-Cocoa)
└── assets/                  # Animated Gen V front & back Pokemon GIFs + poke-ball.png
    ├── pikachu.gif / pikachu_back.gif
    ├── bulbasaur.gif / bulbasaur_back.gif
    ├── charmander.gif / charmander_back.gif
    ├── jigglypuff.gif / jigglypuff_back.gif
    ├── psyduck.gif / psyduck_back.gif
    ├── snorlax.gif / snorlax_back.gif
    ├── meowth.gif / meowth_back.gif
    ├── squirtle.gif / squirtle_back.gif
    ├── mario.gif / mario_back.gif / mario_dance.gif / mario_jump.gif
    ├── luigi.gif / luigi_back.gif / luigi_dance.gif / luigi_jump.gif
    ├── dexter.gif / dexter_back.gif
    ├── johnnybravo.gif / johnnybravo_back.gif / johnnybravo_dance.gif / johnnybravo_jump.gif
    └── poke-ball.png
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
