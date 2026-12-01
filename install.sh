#!/usr/bin/env bash
# PokeDeskBuddy - Cross-platform (Linux & macOS) from-scratch installer & clean-reinstall script.
# Compatible with both GNU Bash (Linux) and Bash 3.2 (macOS default).
#
# Re-running this script completely erases previous PokeDeskBuddy configuration,
# launcher symlinks, legacy shims, virtualenvs, logs, PATH blocks, and generated
# files before performing a clean installation from scratch.

set -Eeuo pipefail
trap 'printf "\n[ERROR] Installation failed at line %s.\n" "$LINENO" >&2' ERR

resolve_path() {
    local target="$1"
    local dir base link
    while [[ -L "$target" ]]; do
        dir="$(cd -P -- "$(dirname -- "$target")" && pwd -P)"
        link="$(readlink "$target")"
        if [[ "$link" == /* ]]; then
            target="$link"
        else
            target="$dir/$link"
        fi
    done
    dir="$(cd -P -- "$(dirname -- "$target")" && pwd -P)"
    base="$(basename -- "$target")"
    printf '%s/%s\n' "$dir" "$base"
}

SCRIPT_PATH="$(resolve_path "${BASH_SOURCE[0]}")"
PROJECT_DIR="$(dirname -- "$SCRIPT_PATH")"
OS_NAME="$(uname -s)"

VENV_DIR="$PROJECT_DIR/build-env"
MAC_VENV_DIR="$PROJECT_DIR/mac-env"
BUILD_DIR="$PROJECT_DIR/build"
DIST_DIR="$PROJECT_DIR/dist"
SPEC_FILE="$PROJECT_DIR/pokedeskbuddy.spec"
EXE_PATH="$DIST_DIR/pokedeskbuddy"
LAUNCHER_PATH="$PROJECT_DIR/launch.sh"
ASSETS_DIR="$PROJECT_DIR/assets"

LOCAL_BIN="$HOME/.local/bin"
COMPAT_DIR="$HOME/.local/lib/flet-compat"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/poke-deskbuddy"
FLET_CLIENT_DIR="$HOME/.flet/bin/flet-0.26.0"

PATH_MARKER_START="# >>> PokeDeskBuddy PATH setup >>>"
PATH_MARKER_END="# <<< PokeDeskBuddy PATH setup <<<"

UNINSTALL_ONLY=0
PURGE_FLET_CACHE=0
REQUESTED_PYTHON="${PYTHON_BIN:-}"
PYTHON_CMD=""

ALIASES=(
    spawn-pikachu spwan-pikachu
    spawn-bulbasaur spwan-bulbasaur
    spawn-jigglypuff spwan-jigglypuff spwan-giglipuff
    spawn-charmander spwan-charmander spwan-charmender
    spawn-psyduck spwan-psyduck
    spawn-snorlax spwan-snorlax spawn-snoarlax spwan-snoarlax
    spawn-meowth spwan-meowth
    spawn-squirtle spwan-squirtle
    spawn-mario spwan-mario
    spawn-luigi spwan-luigi spawn-lugie spwan-lugie
    spawn-dexter spwan-dexter
    spawn-johnnybravo spwan-johnnybravo spawn-johnny-bravo spwan-johnny-bravo spawn-jhony-bravo spwan-jhony-bravo
    spawn-all spwan-all
    stop-pokemon stop-all
)

# Bash 3.2 compatible name:pokedex_id pairs (no associative arrays).
SPRITE_SPECS=(
    pikachu:25
    bulbasaur:1
    charmander:4
    jigglypuff:39
    psyduck:54
    snorlax:143
    meowth:52
    squirtle:7
)

log()  { printf '[PokeDeskBuddy] %s\n' "$*"; }
warn() { printf '[PokeDeskBuddy] WARNING: %s\n' "$*" >&2; }
die()  { printf '[PokeDeskBuddy] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<'EOF'
Usage: ./install.sh [OPTIONS]

Sets up PokeDeskBuddy completely from scratch on Linux (native GTK3 + GdkPixbuf)
or macOS (native AppKit / PyObjC) for true per-pixel transparent, borderless,
click-through desktop pets with 3D front/back animations and hover reactions.

If run again, it first erases all previous PokeDeskBuddy configuration,
launcher commands, virtualenvs, legacy shims, logs, shell PATH entries, and
generated files, then sets up everything cleanly from scratch.

Options:
  --python PATH       Use a specific Python 3 interpreter.
  --purge-flet-cache  Also remove legacy ~/.flet/bin/flet-0.26.0 cache if present.
  --uninstall         Erase all PokeDeskBuddy configuration and generated files, then exit.
  -h, --help          Show this help message and exit.
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --uninstall)
                UNINSTALL_ONLY=1
                shift
                ;;
            --purge-flet-cache)
                PURGE_FLET_CACHE=1
                shift
                ;;
            --python)
                [[ $# -ge 2 ]] || die "--python requires a path argument."
                REQUESTED_PYTHON="$2"
                shift 2
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                die "Unknown option: $1 (run './install.sh --help' for usage)"
                ;;
        esac
    done
}

preflight_checks() {
    case "$OS_NAME" in
        Linux|Darwin) ;;
        *) die "Unsupported operating system: $OS_NAME (supported: Linux, macOS)." ;;
    esac
    [[ "${EUID:-$(id -u)}" -ne 0 ]] || die "Run as your normal desktop user, not with sudo/root."
    [[ -f "$PROJECT_DIR/main.py" ]] || die "main.py not found in $PROJECT_DIR."
}

strip_rc_block() {
    local rc_file="$1"
    [[ -f "$rc_file" ]] || return 0

    local tmp
    tmp="$(mktemp "${rc_file}.pokedeskbuddy.XXXXXX")"

    awk -v start="$PATH_MARKER_START" -v end="$PATH_MARKER_END" '
        BEGIN { in_fenced = 0; in_legacy = 0 }
        $0 == start { in_fenced = 1; next }
        in_fenced {
            if ($0 == end) { in_fenced = 0 }
            next
        }
        $0 == "# PokeDeskBuddy PATH setup" { in_legacy = 1; next }
        in_legacy {
            if ($0 == "esac") { in_legacy = 0 }
            next
        }
        { print }
    ' "$rc_file" > "$tmp"

    awk '
        { lines[NR] = $0 }
        END {
            last = NR
            while (last > 0 && lines[last] == "") { last-- }
            for (i = 1; i <= last; i++) { print lines[i] }
        }
    ' "$tmp" > "${tmp}.trimmed"

    mv -f "${tmp}.trimmed" "$rc_file"
    rm -f "$tmp"
}

erase_old_config() {
    log "Erasing any previous PokeDeskBuddy configuration and generated files..."

    # 1. Stop any running desktop buddy processes cleanly.
    if [[ -x "$EXE_PATH" ]]; then
        "$EXE_PATH" --stop >/dev/null 2>&1 || true
    fi
    if command -v pkill >/dev/null 2>&1; then
        pkill -x pokedeskbuddy 2>/dev/null || true
        pkill -f "$PROJECT_DIR/main.py" 2>/dev/null || true
    fi

    # 2. Remove known launcher symlinks and any symlink pointing into this repo.
    if [[ -d "$LOCAL_BIN" ]]; then
        local alias_name link target
        for alias_name in "${ALIASES[@]}"; do
            rm -f "$LOCAL_BIN/$alias_name"
        done
        for link in "$LOCAL_BIN"/*; do
            [[ -L "$link" ]] || continue
            target="$(resolve_path "$link" 2>/dev/null || true)"
            if [[ "$target" == "$LAUNCHER_PATH" || "$target" == "$EXE_PATH" ]]; then
                rm -f "$link"
            fi
        done
    fi

    # 3. Remove user-level runtime state, logs, and legacy Flet shims.
    rm -rf "$COMPAT_DIR" "$STATE_DIR"

    if [[ "$PURGE_FLET_CACHE" -eq 1 && -d "$FLET_CLIENT_DIR" ]]; then
        log "Purging legacy Flet client cache at $FLET_CLIENT_DIR..."
        rm -rf "$FLET_CLIENT_DIR"
    fi

    # 4. Remove legacy Linux ld.so.conf.d workaround if present.
    if [[ "$OS_NAME" == "Linux" ]]; then
        local old_ldconf="/etc/ld.so.conf.d/flet-compat.conf"
        if [[ -f "$old_ldconf" && "$(cat "$old_ldconf" 2>/dev/null || true)" == "/usr/local/lib/flet-compat" ]]; then
            log "Removing legacy $old_ldconf..."
            sudo rm -f -- "$old_ldconf"
            sudo ldconfig
        fi
    fi

    # 5. Strip old PATH blocks from shell startup files.
    local rc
    for rc in "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.profile" "$HOME/.zshrc" "$HOME/.zprofile"; do
        strip_rc_block "$rc"
    done

    # 6. Remove local generated build files, virtualenvs, and launchers.
    rm -rf \
        "$VENV_DIR" \
        "$MAC_VENV_DIR" \
        "$BUILD_DIR" \
        "$DIST_DIR" \
        "$SPEC_FILE" \
        "$PROJECT_DIR/__pycache__" \
        "$LAUNCHER_PATH" \
        "$PROJECT_DIR/launch.sh.pre-setup"

    log "Clean reset complete."
}

linux_has_runtime() {
    local py="$1"
    "$py" -c "
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib
from PIL import Image
" >/dev/null 2>&1
}

setup_linux_runtime() {
    log "Checking Linux Python GTK3, GdkPixbuf, and Pillow runtime..."

    if [[ -n "$REQUESTED_PYTHON" ]]; then
        command -v "$REQUESTED_PYTHON" >/dev/null 2>&1 || die "Requested Python not found: $REQUESTED_PYTHON"
        PYTHON_CMD="$(command -v "$REQUESTED_PYTHON")"
    elif [[ -x /usr/bin/python3 ]]; then
        PYTHON_CMD="/usr/bin/python3"
    else
        PYTHON_CMD="$(command -v python3 || true)"
        [[ -n "$PYTHON_CMD" ]] || die "Python 3 not found."
    fi

    local missing_apt=()
    if ! linux_has_runtime "$PYTHON_CMD"; then
        missing_apt+=(python3-gi gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0 python3-pil)
    fi
    command -v xrandr >/dev/null 2>&1 || missing_apt+=(x11-xserver-utils)

    if [[ "${#missing_apt[@]}" -gt 0 ]]; then
        if command -v apt-get >/dev/null 2>&1; then
            log "Installing missing system packages via apt: ${missing_apt[*]}"
            sudo apt-get update
            sudo apt-get install -y "${missing_apt[@]}"
        else
            warn "Missing runtime packages (${missing_apt[*]}), and apt-get is unavailable. Install GTK3, PyGObject, GdkPixbuf, Pillow, and xrandr via your package manager."
        fi
    fi

    linux_has_runtime "$PYTHON_CMD" || die "Python runtime check failed for $PYTHON_CMD (requires GTK3/PyGObject, GdkPixbuf, and Pillow)."

    local py_ver
    py_ver="$("$PYTHON_CMD" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')"
    log "Verified Python $py_ver ($PYTHON_CMD) with GTK3 + GdkPixbuf + Pillow."
}

setup_macos_runtime() {
    log "Setting up macOS Python AppKit (PyObjC) + Pillow runtime..."

    local base_py=""
    if [[ -n "$REQUESTED_PYTHON" ]]; then
        command -v "$REQUESTED_PYTHON" >/dev/null 2>&1 || die "Requested Python not found: $REQUESTED_PYTHON"
        base_py="$(command -v "$REQUESTED_PYTHON")"
    else
        local candidate
        for candidate in /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
            if command -v "$candidate" >/dev/null 2>&1; then
                base_py="$(command -v "$candidate")"
                break
            fi
        done
        [[ -n "$base_py" ]] || die "Python 3 not found. Install Python 3 (e.g. 'brew install python') and re-run."
    fi

    [[ -f "$PROJECT_DIR/requirements-macos.txt" ]] || die "requirements-macos.txt not found in $PROJECT_DIR."

    log "Creating fresh macOS virtual environment at $MAC_VENV_DIR..."
    "$base_py" -m venv "$MAC_VENV_DIR"

    log "Installing macOS dependencies (Pillow & pyobjc-framework-Cocoa)..."
    "$MAC_VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
    "$MAC_VENV_DIR/bin/pip" install -r "$PROJECT_DIR/requirements-macos.txt"

    PYTHON_CMD="$MAC_VENV_DIR/bin/python"
    "$PYTHON_CMD" -c "import AppKit, Foundation; from PIL import Image" >/dev/null 2>&1 \
        || die "macOS runtime verification failed (AppKit/PyObjC or Pillow import error)."

    local py_ver
    py_ver="$("$PYTHON_CMD" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')"
    log "Verified Python $py_ver ($PYTHON_CMD) with AppKit + Pillow."
}

ensure_assets() {
    log "Verifying Pokemon front & back sprite assets..."
    mkdir -p "$ASSETS_DIR"

    local base_url="https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/versions/generation-v/black-white/animated"
    local back_base_url="$base_url/back"
    local ball_url="https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/items/poke-ball.png"

    local spec name dex_id file back_file
    for spec in "${SPRITE_SPECS[@]}"; do
        name="${spec%%:*}"
        dex_id="${spec##*:}"

        file="$ASSETS_DIR/${name}.gif"
        if [[ ! -s "$file" ]]; then
            command -v curl >/dev/null 2>&1 || die "Missing $file and curl is not installed."
            log "Downloading missing sprite: ${name}.gif"
            curl -fsSL "$base_url/${dex_id}.gif" -o "$file"
        fi

        back_file="$ASSETS_DIR/${name}_back.gif"
        if [[ ! -s "$back_file" ]]; then
            command -v curl >/dev/null 2>&1 || die "Missing $back_file and curl is not installed."
            log "Downloading missing 3D back sprite: ${name}_back.gif"
            curl -fsSL "$back_base_url/${dex_id}.gif" -o "$back_file"
        fi
    done

    if [[ ! -s "$ASSETS_DIR/poke-ball.png" ]]; then
        command -v curl >/dev/null 2>&1 || die "Missing $ASSETS_DIR/poke-ball.png and curl is not installed."
        log "Downloading missing sprite: poke-ball.png"
        curl -fsSL "$ball_url" -o "$ASSETS_DIR/poke-ball.png"
    fi
}

write_entrypoints() {
    log "Creating executable entrypoints ($EXE_PATH and $LAUNCHER_PATH)..."
    mkdir -p "$DIST_DIR" "$STATE_DIR"
    chmod 755 "$PROJECT_DIR/main.py"

    # Cross-platform dist/pokedeskbuddy wrapper (works on Linux & macOS).
    local tmp_exe
    tmp_exe="$(mktemp "$DIST_DIR/.pokedeskbuddy.XXXXXX")"
    cat > "$tmp_exe" <<EOF
#!/usr/bin/env bash
set -eu
resolve_self() {
    local t="\$1" d l
    while [[ -L "\$t" ]]; do
        d="\$(cd -P -- "\$(dirname -- "\$t")" && pwd -P)"
        l="\$(readlink "\$t")"
        if [[ "\$l" == /* ]]; then t="\$l"; else t="\$d/\$l"; fi
    done
    printf '%s/%s\n' "\$(cd -P -- "\$(dirname -- "\$t")" && pwd -P)" "\$(basename -- "\$t")"
}
self="\$(resolve_self "\$0")"
project="\$(dirname -- "\$(dirname -- "\$self")")"
if [[ "\$(uname -s)" == "Linux" && -n "\${DISPLAY:-}" && -z "\${POKEDESKBUDDY_ALLOW_WAYLAND:-}" ]]; then
    export GDK_BACKEND=x11
fi
exec "$PYTHON_CMD" "\$project/main.py" "\$@"
EOF
    chmod 755 "$tmp_exe"
    mv -f "$tmp_exe" "$EXE_PATH"

    "$EXE_PATH" --help >/dev/null || die "Entrypoint smoke test failed (--help)."

    # Cross-platform launch.sh wrapper (Bash 3.2 + GNU Bash compatible).
    local tmp_launch
    tmp_launch="$(mktemp "$PROJECT_DIR/.launch.XXXXXX")"
    cat > "$tmp_launch" <<'LAUNCH'
#!/usr/bin/env bash
set -eu

resolve_self() {
    local t="$1" d l
    while [[ -L "$t" ]]; do
        d="$(cd -P -- "$(dirname -- "$t")" && pwd -P)"
        l="$(readlink "$t")"
        if [[ "$l" == /* ]]; then t="$l"; else t="$d/$l"; fi
    done
    printf '%s/%s\n' "$(cd -P -- "$(dirname -- "$t")" && pwd -P)" "$(basename -- "$t")"
}

self="$(resolve_self "$0")"
project="$(dirname -- "$self")"
exe="$project/dist/pokedeskbuddy"

if [[ "$(uname -s)" == "Linux" && -n "${DISPLAY:-}" && -z "${POKEDESKBUDDY_ALLOW_WAYLAND:-}" ]]; then
    export GDK_BACKEND=x11
fi

logs="${XDG_STATE_HOME:-$HOME/.local/state}/poke-deskbuddy"
mkdir -p "$logs"

[[ -x "$exe" ]] || { echo "Executable missing: $exe (run ./install.sh)" >&2; exit 1; }
cd "$project"

cmd="$(basename -- "$0")"
case "$cmd" in
    stop-pokemon|stop-all)
        if [[ $# -gt 0 ]]; then
            exec "$exe" --stop "$1"
        fi
        exec "$exe" --stop
        ;;
    spawn-pikachu|spwan-pikachu) pokemon=pikachu ;;
    spawn-bulbasaur|spwan-bulbasaur) pokemon=bulbasaur ;;
    spawn-jigglypuff|spwan-jigglypuff|spwan-giglipuff) pokemon=jigglypuff ;;
    spawn-charmander|spwan-charmander|spwan-charmender) pokemon=charmander ;;
    spawn-psyduck|spwan-psyduck) pokemon=psyduck ;;
    spawn-snorlax|spwan-snorlax|spawn-snoarlax|spwan-snoarlax) pokemon=snorlax ;;
    spawn-meowth|spwan-meowth) pokemon=meowth ;;
    spawn-squirtle|spwan-squirtle) pokemon=squirtle ;;
    spawn-mario|spwan-mario) pokemon=mario ;;
    spawn-luigi|spwan-luigi|spawn-lugie|spwan-lugie) pokemon=luigi ;;
    spawn-dexter|spwan-dexter) pokemon=dexter ;;
    spawn-johnnybravo|spwan-johnnybravo|spawn-johnny-bravo|spwan-johnny-bravo|spawn-jhony-bravo|spwan-jhony-bravo) pokemon=johnnybravo ;;
    spawn-all|spwan-all) pokemon=--all ;;
    launch.sh) pokemon="${1:-pikachu}"; [[ $# -eq 0 ]] || shift ;;
    *) echo "Unknown Pokemon command: $cmd" >&2; exit 2 ;;
esac

debug=0
extra_args=()
for arg in "$@"; do
    case "$arg" in
        --debug) debug=1 ;;
        *) extra_args+=("$arg") ;;
    esac
done

for arg in "${extra_args[@]+"${extra_args[@]}"}"; do
    if [[ "$arg" == "--stop" ]]; then
        if [[ "$pokemon" == "--all" ]]; then
            exec "$exe" --stop
        fi
        exec "$exe" --stop "$pokemon"
    fi
done

if [[ "$debug" -eq 1 ]]; then
    exec "$exe" "$pokemon" "${extra_args[@]+"${extra_args[@]}"}"
fi

log="$logs/${pokemon#--}.log"
if command -v setsid >/dev/null 2>&1; then
    nohup setsid -f "$exe" "$pokemon" "${extra_args[@]+"${extra_args[@]}"}" </dev/null >>"$log" 2>&1
else
    nohup "$exe" "$pokemon" "${extra_args[@]+"${extra_args[@]}"}" </dev/null >>"$log" 2>&1 &
    disown 2>/dev/null || true
fi
printf 'Launch requested: %s (log: %s)\n' "$pokemon" "$log"
LAUNCH
    chmod 755 "$tmp_launch"
    mv -f "$tmp_launch" "$LAUNCHER_PATH"
}

install_commands_and_path() {
    log "Installing launcher commands into $LOCAL_BIN..."
    mkdir -p "$LOCAL_BIN"

    local alias_name
    for alias_name in "${ALIASES[@]}"; do
        ln -sfn "$LAUNCHER_PATH" "$LOCAL_BIN/$alias_name"
    done

    local rc_targets=()
    if [[ "$OS_NAME" == "Darwin" ]]; then
        rc_targets=("$HOME/.zshrc" "$HOME/.zprofile")
        [[ -f "$HOME/.bashrc" ]] && rc_targets+=("$HOME/.bashrc")
        [[ -f "$HOME/.bash_profile" ]] && rc_targets+=("$HOME/.bash_profile")
    else
        rc_targets=("$HOME/.bashrc" "$HOME/.profile")
        [[ -f "$HOME/.zshrc" ]] && rc_targets+=("$HOME/.zshrc")
    fi

    local rc
    for rc in "${rc_targets[@]}"; do
        touch "$rc"
        cat >> "$rc" <<EOF

$PATH_MARKER_START
case ":\$PATH:" in
    *":\$HOME/.local/bin:"*) ;;
    *) export PATH="\$HOME/.local/bin:\$PATH" ;;
esac
$PATH_MARKER_END
EOF
    done
}

print_summary() {
    local reload_cmd="source ~/.bashrc"
    if [[ "$OS_NAME" == "Darwin" ]]; then
        reload_cmd="source ~/.zshrc"
    fi
    cat <<EOF

============================================================
PokeDeskBuddy installation complete! ($OS_NAME)
============================================================
Reload your shell PATH (first time only):
  $reload_cmd

Available commands:
  spawn-pikachu     spawn-bulbasaur   spawn-charmander
  spawn-jigglypuff  spawn-psyduck     spawn-snorlax
  spawn-meowth      spawn-squirtle    spawn-mario
  spawn-luigi       spawn-dexter      spawn-johnnybravo
  spawn-all         (launches all 12 buddies at once)
  stop-pokemon      (stops all running buddies, or 'stop-pokemon psyduck')
  stop-all          (stops all running buddies)

By default, pets render as pure transparent floating sprites (zero window
outline or titlebar) that stay always on top, never steal focus, react
playfully to cursor hovers, and let clicks & scrolling pass straight through.

Optional flags:
  spawn-psyduck --interactive   Enable dragging, hover-pause, double-click Poke Ball, and close badge
  spawn-psyduck --debug         Run in the foreground with logs in terminal

Runtime logs:
  $STATE_DIR

To wipe everything and reinstall cleanly later:
  ./install.sh

To completely uninstall:
  ./install.sh --uninstall
============================================================
EOF
}

main() {
    parse_args "$@"
    preflight_checks
    erase_old_config

    if [[ "$UNINSTALL_ONLY" -eq 1 ]]; then
        log "PokeDeskBuddy has been completely uninstalled."
        exit 0
    fi

    if [[ "$OS_NAME" == "Darwin" ]]; then
        setup_macos_runtime
    else
        setup_linux_runtime
    fi

    ensure_assets
    write_entrypoints
    install_commands_and_path
    print_summary
}

main "$@"
