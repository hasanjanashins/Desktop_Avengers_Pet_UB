"""Modular animation functions and randomized behavior director for PokeDeskBuddy.

Each movement and playful state is implemented as its own dedicated animation
function so behaviors stay crisp, composable, and easy to extend:

Movement animations (with 3D front/back view switching & depth perspective):
  - animate_walk()       : Rhythmic walking stride with step-bounce & waddle
  - animate_sprint()     : Energetic dash with high bounce, faster frames & dust
  - animate_depth_walk() : Explicit 3D front-and-back walk into/out of screen depth

Playful animations (triggered randomly while still or when cursor hovers):
  - animate_happy_hop()    : Joyful hops in place with squash-stretch & hearts
  - animate_spin_dance()   : 360-degree 3D turnaround spin using front & back sprites
  - animate_look_around()  : Curious left/right/behind peek animation
  - animate_wiggle_play()  : Excited side-to-side shimmy with music notes
  - animate_cozy_nap()     : Peaceful breathing bob with floating zZ bubbles

BehaviorDirector combines all behaviors in a non-predictable randomized sequence
with anti-repetition memory and per-Pokemon personality weights.
"""

from dataclasses import dataclass
import math
import random
from typing import Dict, Optional, Tuple

from PIL import Image, ImageDraw


@dataclass
class Pose:
    """Visual transform state produced by an animation function for one tick."""

    view: str = "front"             # "front" or "back"
    facing_right: bool = True       # horizontal facing direction
    offset_x: float = 0.0           # horizontal micro-offset inside canvas
    offset_y: float = 0.0           # vertical hop/bob offset inside canvas
    scale_x: float = 1.0            # squash-and-stretch X factor
    scale_y: float = 1.0            # squash-and-stretch Y factor
    tilt_deg: float = 0.0           # subtle waddle/play tilt in degrees
    depth_scale: float = 1.0        # 3D perspective scale based on vertical position
    frame_speed: float = 1.0        # GIF animation playback speed multiplier
    emote: Optional[str] = None     # "heart", "sparkle", "note", "zzz", "dust"
    emote_progress: float = 0.0     # 0.0..1.0 animation progress for floating emote


@dataclass
class MotionContext:
    """Mutable state shared across behavior ticks for one Pokemon instance."""

    x: float
    y: float
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    dx: float = 0.0
    dy: float = 0.0
    view: str = "front"
    facing_right: bool = True
    behavior: str = "walk"
    tick: int = 0
    total_ticks: int = 60
    phase_speed: float = 0.35
    curve_rate: float = 0.0
    emote_kind: Optional[str] = None
    extra: Optional[Dict[str, float]] = None


def compute_depth_scale(y: float, min_y: float, max_y: float) -> float:
    """Map vertical desktop position to a 3D perspective depth scale (0.76..1.10).

    Higher on screen feels farther away; lower on screen feels closer to viewer.
    """
    span = max(1.0, max_y - min_y)
    t = min(1.0, max(0.0, (y - min_y) / span))
    return 0.76 + 0.34 * t


def _update_3d_orientation(ctx: MotionContext, depth_threshold: float = 0.55) -> None:
    """Select front/back sprite and left/right facing from current velocity."""
    if ctx.dx > 0.25:
        ctx.facing_right = True
    elif ctx.dx < -0.25:
        ctx.facing_right = False

    # Hysteresis avoids flickering when walking nearly horizontally.
    if ctx.dy < -depth_threshold:
        ctx.view = "back"
    elif ctx.dy > depth_threshold:
        ctx.view = "front"


def _advance_position_with_bounce(ctx: MotionContext) -> None:
    """Advance (x, y) by (dx, dy), bouncing smoothly off screen boundaries."""
    nx = ctx.x + ctx.dx
    ny = ctx.y + ctx.dy
    if nx < ctx.min_x or nx > ctx.max_x:
        ctx.dx = -ctx.dx
        nx = min(max(nx, ctx.min_x), ctx.max_x)
    if ny < ctx.min_y or ny > ctx.max_y:
        ctx.dy = -ctx.dy
        ny = min(max(ny, ctx.min_y), ctx.max_y)
    ctx.x = nx
    ctx.y = ny
    _update_3d_orientation(ctx)


# ---------------------------------------------------------------------------
# Separate Movement Animation Functions
# ---------------------------------------------------------------------------


def animate_walk(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Walking gesture: rhythmic footstep bounce, subtle waddle & front/back 3D view."""
    _advance_position_with_bounce(ctx)
    phase = ctx.tick * ctx.phase_speed
    step_wave = abs(math.sin(phase))
    waddle = math.sin(phase)

    # Slight squash on foot plant, slight stretch at top of step.
    squash = (0.5 - step_wave) * 0.08
    pose = Pose(
        view=ctx.view,
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=-step_wave * 7.5,
        scale_x=1.0 + squash,
        scale_y=1.0 - squash,
        tilt_deg=waddle * 5.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.35,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_sprint(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Energetic sprint/dash gesture with bigger hops, faster frames & dust puffs."""
    _advance_position_with_bounce(ctx)
    phase = ctx.tick * ctx.phase_speed
    step_wave = abs(math.sin(phase))
    waddle = math.sin(phase)
    squash = (0.5 - step_wave) * 0.13

    # Periodic dust puff every 12 ticks behind the running Pokemon.
    dust_cycle = (ctx.tick % 12) / 12.0
    pose = Pose(
        view=ctx.view,
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=-step_wave * 11.5,
        scale_x=1.0 + squash,
        scale_y=1.0 - squash,
        tilt_deg=waddle * 7.5,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.8,
        emote="dust",
        emote_progress=dust_cycle,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_depth_walk(ctx: MotionContext) -> Tuple[Pose, bool]:
    """3D front-and-back walk: smoothly weaves away (back sprite, shrinking)
    or toward the viewer (front sprite, growing) across 3D depth space."""
    # Gentle sinusoidal S-curve laterally while travelling decisively in depth (Y).
    if ctx.curve_rate != 0.0:
        lateral = math.sin(ctx.tick * ctx.curve_rate) * 2.2
        ctx.dx = lateral

    _advance_position_with_bounce(ctx)
    # Use lower threshold so depth direction immediately shows front vs back.
    _update_3d_orientation(ctx, depth_threshold=0.2)

    phase = ctx.tick * ctx.phase_speed
    step_wave = abs(math.sin(phase))
    waddle = math.sin(phase)
    squash = (0.5 - step_wave) * 0.09

    pose = Pose(
        view=ctx.view,
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=-step_wave * 8.5,
        scale_x=1.0 + squash,
        scale_y=1.0 - squash,
        tilt_deg=waddle * 4.5,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.4,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


# ---------------------------------------------------------------------------
# Separate Playful Stationary / Hover Animation Functions
# ---------------------------------------------------------------------------


def animate_happy_hop(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Playful joyful hops in place with elastic squash-and-stretch and hearts."""
    ctx.view = "front"
    t = ctx.tick / max(1, ctx.total_ticks)
    hops = ctx.extra.get("hops", 3.0) if ctx.extra else 3.0
    hop_phase = t * hops * math.pi
    jump = abs(math.sin(hop_phase))

    # Exaggerated cute squash when touching down, tall stretch in mid-air.
    squash = (0.35 - jump) * 0.22
    pose = Pose(
        view="front",
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=-jump * 16.0,
        scale_x=1.0 + squash,
        scale_y=1.0 - squash,
        tilt_deg=math.sin(hop_phase * 2.0) * 4.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.5,
        emote=ctx.emote_kind or "heart",
        emote_progress=min(1.0, t * 1.15),
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_spin_dance(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Playful 3D turnaround dance alternating front & back sprites in a 360 spin."""
    # Sequence: front-left -> back-left -> back-right -> front-right (smooth 3D spin)
    orientations = (
        ("front", False),
        ("back", False),
        ("back", True),
        ("front", True),
    )
    step_ticks = 6
    idx = (ctx.tick // step_ticks) % len(orientations)
    view, facing_right = orientations[idx]
    ctx.view = view
    ctx.facing_right = facing_right

    local_phase = (ctx.tick % step_ticks) / step_ticks
    mini_hop = math.sin(local_phase * math.pi)
    t = ctx.tick / max(1, ctx.total_ticks)

    pose = Pose(
        view=view,
        facing_right=facing_right,
        offset_x=0.0,
        offset_y=-mini_hop * 9.0,
        scale_x=1.0 - mini_hop * 0.06,
        scale_y=1.0 + mini_hop * 0.07,
        tilt_deg=(mini_hop - 0.5) * 6.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.45,
        emote=ctx.emote_kind or "sparkle",
        emote_progress=t,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_look_around(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Curious stationary peek: glances left, right, briefly behind (back sprite), then forward."""
    t = ctx.tick / max(1, ctx.total_ticks)
    if t < 0.25:
        view, facing_right = "front", False
    elif t < 0.50:
        view, facing_right = "front", True
    elif t < 0.78:
        view, facing_right = "back", ctx.tick % 20 < 10
    else:
        view, facing_right = "front", ctx.facing_right

    ctx.view = view
    ctx.facing_right = facing_right
    bob = abs(math.sin(ctx.tick * 0.2)) * 3.0

    pose = Pose(
        view=view,
        facing_right=facing_right,
        offset_x=0.0,
        offset_y=-bob,
        scale_x=1.0,
        scale_y=1.0,
        tilt_deg=math.sin(ctx.tick * 0.18) * 3.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.0,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_wiggle_play(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Playful excited side-to-side shimmy with tilt & floating music notes."""
    ctx.view = "front"
    t = ctx.tick / max(1, ctx.total_ticks)
    wave = math.sin(ctx.tick * 0.55)
    hop = abs(math.sin(ctx.tick * 0.35))

    pose = Pose(
        view="front",
        facing_right=wave >= 0 if (ctx.tick % 16 < 8) else ctx.facing_right,
        offset_x=wave * 5.5,
        offset_y=-hop * 6.5,
        scale_x=1.0 + abs(wave) * 0.05,
        scale_y=1.0 - abs(wave) * 0.04,
        tilt_deg=wave * 8.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.5,
        emote=ctx.emote_kind or "note",
        emote_progress=t,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_cozy_nap(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Cozy resting animation with slow breathing squash-stretch & floating zZ."""
    ctx.view = "front"
    breath = math.sin(ctx.tick * 0.14)
    zzz_cycle = (ctx.tick % 36) / 36.0

    pose = Pose(
        view="front",
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=breath * 1.8,
        scale_x=1.0 + breath * 0.055,
        scale_y=1.0 - breath * 0.055,
        tilt_deg=breath * 2.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=0.55,
        emote="zzz",
        emote_progress=zzz_cycle,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


ANIMATION_HANDLERS = {
    "walk": animate_walk,
    "sprint": animate_sprint,
    "depth_walk": animate_depth_walk,
    "happy_hop": animate_happy_hop,
    "spin_dance": animate_spin_dance,
    "look_around": animate_look_around,
    "wiggle_play": animate_wiggle_play,
    "cozy_nap": animate_cozy_nap,
}

MOVEMENT_BEHAVIORS = ("walk", "sprint", "depth_walk")
PLAYFUL_BEHAVIORS = ("happy_hop", "spin_dance", "look_around", "wiggle_play", "cozy_nap")
HOVER_REACTIONS = ("happy_hop", "spin_dance", "wiggle_play")

# Per-Pokemon personality weights (every behavior stays possible for unpredictability!)
PERSONALITY_WEIGHTS: Dict[str, Dict[str, float]] = {
    "pikachu": {
        "walk": 2.2, "sprint": 2.4, "depth_walk": 2.2,
        "happy_hop": 2.2, "spin_dance": 1.6, "look_around": 1.2,
        "wiggle_play": 1.8, "cozy_nap": 0.7,
    },
    "bulbasaur": {
        "walk": 2.5, "sprint": 1.4, "depth_walk": 2.4,
        "happy_hop": 1.6, "spin_dance": 1.2, "look_around": 1.8,
        "wiggle_play": 1.4, "cozy_nap": 1.5,
    },
    "charmander": {
        "walk": 2.2, "sprint": 2.2, "depth_walk": 2.4,
        "happy_hop": 2.0, "spin_dance": 1.8, "look_around": 1.3,
        "wiggle_play": 1.6, "cozy_nap": 0.9,
    },
    "jigglypuff": {
        "walk": 2.0, "sprint": 1.3, "depth_walk": 2.0,
        "happy_hop": 2.0, "spin_dance": 2.2, "look_around": 1.2,
        "wiggle_play": 2.5, "cozy_nap": 1.8,
    },
    "psyduck": {
        "walk": 2.2, "sprint": 1.2, "depth_walk": 2.2,
        "happy_hop": 1.5, "spin_dance": 2.2, "look_around": 2.5,
        "wiggle_play": 2.0, "cozy_nap": 1.4,
    },
    "snorlax": {
        "walk": 2.0, "sprint": 0.7, "depth_walk": 2.0,
        "happy_hop": 1.2, "spin_dance": 1.0, "look_around": 1.6,
        "wiggle_play": 1.3, "cozy_nap": 3.0,
    },
}


class BehaviorDirector:
    """Schedules non-predictable randomized movements and playful animations."""

    def __init__(self, pokemon_name: str, ctx: MotionContext):
        self.pokemon_name = pokemon_name
        self.ctx = ctx
        self.weights = PERSONALITY_WEIGHTS.get(
            pokemon_name, PERSONALITY_WEIGHTS["pikachu"]
        )
        self.last_behavior: Optional[str] = None
        self.consecutive_category: int = 0
        self.last_category: Optional[str] = None
        self.hover_cooldown_ticks: int = 0
        self.pick_next_behavior()

    def _configure_behavior(self, behavior: str) -> None:
        ctx = self.ctx
        ctx.behavior = behavior
        ctx.tick = 0
        ctx.curve_rate = 0.0
        ctx.emote_kind = None
        ctx.extra = {}

        if behavior == "walk":
            speed = random.uniform(2.4, 4.4)
            angle = random.uniform(0, math.tau)
            ctx.dx = math.cos(angle) * speed
            ctx.dy = math.sin(angle) * speed
            ctx.total_ticks = random.randint(45, 110)
            ctx.phase_speed = random.uniform(0.36, 0.48)
            _update_3d_orientation(ctx)

        elif behavior == "sprint":
            speed = random.uniform(6.8, 9.6)
            angle = random.uniform(0, math.tau)
            ctx.dx = math.cos(angle) * speed
            ctx.dy = math.sin(angle) * speed
            ctx.total_ticks = random.randint(32, 72)
            ctx.phase_speed = random.uniform(0.55, 0.72)
            _update_3d_orientation(ctx)

        elif behavior == "depth_walk":
            # Deliberately walk away (upward -> back sprite) if lower on screen,
            # or toward viewer (downward -> front sprite) if higher, with randomness.
            mid_y = (ctx.min_y + ctx.max_y) / 2.0
            if ctx.y > mid_y:
                going_away = random.random() < 0.78
            else:
                going_away = random.random() < 0.22
            speed_y = random.uniform(2.8, 5.2)
            ctx.dy = -speed_y if going_away else speed_y
            ctx.dx = random.uniform(-1.8, 1.8)
            ctx.curve_rate = random.choice((0.0, 0.11, -0.11, 0.16))
            ctx.total_ticks = random.randint(50, 105)
            ctx.phase_speed = random.uniform(0.38, 0.50)
            _update_3d_orientation(ctx, depth_threshold=0.2)

        elif behavior == "happy_hop":
            ctx.dx = 0.0
            ctx.dy = 0.0
            hops = random.choice((2, 3, 4))
            ctx.extra["hops"] = float(hops)
            ctx.total_ticks = hops * random.randint(12, 16)
            ctx.emote_kind = random.choice(("heart", "sparkle"))

        elif behavior == "spin_dance":
            ctx.dx = 0.0
            ctx.dy = 0.0
            spins = random.choice((1, 2))
            ctx.total_ticks = spins * 24
            ctx.emote_kind = random.choice(("sparkle", "note"))

        elif behavior == "look_around":
            ctx.dx = 0.0
            ctx.dy = 0.0
            ctx.total_ticks = random.randint(44, 72)

        elif behavior == "wiggle_play":
            ctx.dx = 0.0
            ctx.dy = 0.0
            ctx.total_ticks = random.randint(36, 58)
            ctx.emote_kind = random.choice(("note", "heart", "sparkle"))

        elif behavior == "cozy_nap":
            ctx.dx = 0.0
            ctx.dy = 0.0
            ctx.total_ticks = random.randint(60, 110)

        self.last_behavior = behavior
        category = "move" if behavior in MOVEMENT_BEHAVIORS else "play"
        if category == self.last_category:
            self.consecutive_category += 1
        else:
            self.last_category = category
            self.consecutive_category = 1

    def pick_next_behavior(self) -> None:
        # Keep transitions unpredictable: disallow repeating the exact same behavior,
        # and avoid more than 2 consecutive moves or 2 consecutive stationary plays.
        if self.consecutive_category >= 2:
            pool = (
                PLAYFUL_BEHAVIORS
                if self.last_category == "move"
                else MOVEMENT_BEHAVIORS
            )
        else:
            pool = MOVEMENT_BEHAVIORS + PLAYFUL_BEHAVIORS

        candidates = [b for b in pool if b != self.last_behavior]
        weights = [self.weights.get(b, 1.0) for b in candidates]
        chosen = random.choices(candidates, weights=weights, k=1)[0]
        self._configure_behavior(chosen)

    def trigger_hover_play(self) -> bool:
        """Immediately trigger a playful hover reaction (respecting cooldown)."""
        if self.hover_cooldown_ticks > 0:
            return False
        if self.ctx.behavior in HOVER_REACTIONS:
            return False
        candidates = [b for b in HOVER_REACTIONS if b != self.last_behavior]
        chosen = random.choice(candidates or list(HOVER_REACTIONS))
        self._configure_behavior(chosen)
        self.hover_cooldown_ticks = 75  # ~3.75s cooldown before re-triggering
        return True

    def step(self) -> Pose:
        if self.hover_cooldown_ticks > 0:
            self.hover_cooldown_ticks -= 1
        handler = ANIMATION_HANDLERS.get(self.ctx.behavior, animate_walk)
        pose, finished = handler(self.ctx)
        if finished:
            self.pick_next_behavior()
        return pose


# ---------------------------------------------------------------------------
# Crisp Pixel-Art Emote Drawing (Zero Font/Cairo Dependencies)
# ---------------------------------------------------------------------------


def draw_pixel_emote(
    canvas: Image.Image,
    emote: Optional[str],
    progress: float,
    facing_right: bool = True,
) -> None:
    """Draw small crisp pixel-art reaction emotes directly onto an RGBA canvas."""
    if not emote:
        return

    w, h = canvas.size
    p = min(1.0, max(0.0, progress))
    # Smooth fade-in then fade-out
    if p < 0.2:
        alpha = int(255 * (p / 0.2))
    elif p > 0.75:
        alpha = int(255 * max(0.0, (1.0 - p) / 0.25))
    else:
        alpha = 255
    if alpha <= 5:
        return

    draw = ImageDraw.Draw(canvas, "RGBA")

    if emote == "heart":
        # Tiny 7x6 pixel heart floating upward near top-right
        cx = int(w * 0.72 + math.sin(p * math.pi * 2) * 3)
        cy = int(22 - p * 14)
        px = 2
        pattern = (
            "0110110",
            "1111111",
            "1111111",
            "0111110",
            "0011100",
            "0001000",
        )
        color = (255, 78, 120, alpha)
        for ry, row in enumerate(pattern):
            for rx, ch in enumerate(row):
                if ch == "1":
                    x0 = cx + rx * px
                    y0 = cy + ry * px
                    draw.rectangle((x0, y0, x0 + px - 1, y0 + px - 1), fill=color)

    elif emote == "sparkle":
        # Two twinkling 4-point pixel stars
        stars = (
            (int(w * 0.74), int(18 - p * 10), (255, 224, 72, alpha)),
            (int(w * 0.22), int(24 - p * 12), (130, 230, 255, alpha)),
        )
        for sx, sy, col in stars:
            draw.rectangle((sx, sy - 4, sx + 1, sy + 5), fill=col)
            draw.rectangle((sx - 4, sy, sx + 5, sy + 1), fill=col)

    elif emote == "note":
        # Crisp pixel musical eighth-note drifting upward
        nx = int(w * 0.72 + math.sin(p * math.tau) * 4)
        ny = int(22 - p * 14)
        col = (95, 210, 255, alpha)
        draw.rectangle((nx, ny + 6, nx + 4, ny + 9), fill=col)     # note head
        draw.rectangle((nx + 3, ny - 2, nx + 4, ny + 8), fill=col) # stem
        draw.rectangle((nx + 4, ny - 2, nx + 9, ny), fill=col)     # flag

    elif emote == "zzz":
        # Tiny pixel 'z' drifting up and right
        zx = int(w * 0.68 + p * 8)
        zy = int(26 - p * 18)
        col = (180, 220, 255, alpha)
        draw.rectangle((zx, zy, zx + 7, zy + 1), fill=col)
        draw.rectangle((zx + 4, zy + 2, zx + 5, zy + 3), fill=col)
        draw.rectangle((zx + 2, zy + 4, zx + 3, zy + 5), fill=col)
        draw.rectangle((zx, zy + 6, zx + 7, zy + 7), fill=col)

    elif emote == "dust":
        # Small pixel dust puff behind running feet
        dx = int(w * (0.20 if facing_right else 0.74) + (-p * 8 if facing_right else p * 8))
        dy = int(h * 0.80 - p * 5)
        r = max(1, int(4 - p * 2))
        col = (225, 225, 225, int(alpha * 0.75))
        draw.ellipse((dx - r, dy - r, dx + r, dy + r), fill=col)
