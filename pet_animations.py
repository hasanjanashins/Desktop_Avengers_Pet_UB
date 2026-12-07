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

from collections import deque
from dataclasses import dataclass
import math
import random
from typing import Deque, Dict, Optional, Tuple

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
    active_border_left_max_x: Optional[float] = None
    active_border_top_max_y: Optional[float] = None
    active_border_constrained: bool = False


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


def is_in_active_border(
    x: float,
    y: float,
    left_max_x: float,
    top_max_y: float,
) -> bool:
    """Return True if (x, y) lies inside the L-shaped top or left margin band."""
    return x <= left_max_x + 1e-6 or y <= top_max_y + 1e-6


def nearest_active_border_target(ctx: MotionContext) -> Tuple[float, float]:
    """Return the nearest target coordinate inside the top or left 5cm margin band."""
    assert ctx.active_border_left_max_x is not None
    assert ctx.active_border_top_max_y is not None
    left_max_x = ctx.active_border_left_max_x
    top_max_y = ctx.active_border_top_max_y
    dist_top = max(0.0, ctx.y - top_max_y)
    dist_left = max(0.0, ctx.x - left_max_x)
    if dist_top <= dist_left:
        target_y = (ctx.min_y + top_max_y) * 0.5
        target_x = min(max(ctx.x, ctx.min_x), ctx.max_x)
        return target_x, target_y
    target_x = (ctx.min_x + left_max_x) * 0.5
    target_y = min(max(ctx.y, ctx.min_y), ctx.max_y)
    return target_x, target_y


def pick_active_border_position(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    left_max_x: float,
    top_max_y: float,
) -> Tuple[float, float]:
    """Pick a random starting coordinate inside the L-shaped top/left border band."""
    top_span = max(1.0, max_x - min_x)
    left_span = max(1.0, max_y - min_y)
    if random.random() < top_span / (top_span + left_span):
        return (
            random.uniform(min_x, max_x),
            random.uniform(min_y, top_max_y),
        )
    return (
        random.uniform(min_x, left_max_x),
        random.uniform(min_y, max_y),
    )


def _advance_position_with_bounce(ctx: MotionContext) -> None:
    """Advance (x, y) by (dx, dy), bouncing smoothly off screen and active-border boundaries."""
    movement_speed = ctx.extra.get("movement_speed", 1.0) if ctx.extra is not None else 1.0
    prev_x = ctx.x
    prev_y = ctx.y
    raw_nx = prev_x + ctx.dx * movement_speed
    raw_ny = prev_y + ctx.dy * movement_speed
    nx = raw_nx
    ny = raw_ny

    border_constrained = (
        ctx.active_border_constrained
        and ctx.active_border_left_max_x is not None
        and ctx.active_border_top_max_y is not None
    )
    turned_corner = False
    if border_constrained:
        assert ctx.active_border_left_max_x is not None
        assert ctx.active_border_top_max_y is not None
        left_max_x = ctx.active_border_left_max_x
        top_max_y = ctx.active_border_top_max_y
        if raw_nx < ctx.min_x and raw_ny >= ctx.min_y and raw_ny <= top_max_y + 1e-6 and abs(ctx.dx) > abs(ctx.dy) and ctx.max_y > top_max_y:
            # Reached top-left corner from the top band: round the corner down the left band.
            speed = math.hypot(ctx.dx, ctx.dy)
            nx = ctx.min_x
            ny = min(max(raw_ny, ctx.min_y), ctx.max_y)
            ctx.dx = 0.0
            ctx.dy = speed
            ctx.curve_rate = 0.0
            turned_corner = True
        elif raw_ny < ctx.min_y and raw_nx >= ctx.min_x and raw_nx <= left_max_x + 1e-6 and abs(ctx.dy) > abs(ctx.dx) and ctx.max_x > left_max_x:
            # Reached top-left corner from the left band: round the corner along the top band.
            speed = math.hypot(ctx.dx, ctx.dy)
            nx = min(max(raw_nx, ctx.min_x), ctx.max_x)
            ny = ctx.min_y
            ctx.dx = speed
            ctx.dy = 0.0
            ctx.curve_rate = 0.0
            turned_corner = True

    if not turned_corner:
        if nx < ctx.min_x or nx > ctx.max_x:
            ctx.dx = -ctx.dx
            nx = min(max(nx, ctx.min_x), ctx.max_x)
        if ny < ctx.min_y or ny > ctx.max_y:
            ctx.dy = -ctx.dy
            ny = min(max(ny, ctx.min_y), ctx.max_y)

    if border_constrained:
        assert ctx.active_border_left_max_x is not None
        assert ctx.active_border_top_max_y is not None
        left_max_x = ctx.active_border_left_max_x
        top_max_y = ctx.active_border_top_max_y
        if nx > left_max_x and ny > top_max_y:
            was_in_top = prev_y <= top_max_y + 1e-6
            was_in_left = prev_x <= left_max_x + 1e-6
            if was_in_top and not was_in_left:
                ny = top_max_y
                ctx.dy = -abs(ctx.dy)
            elif was_in_left and not was_in_top:
                nx = left_max_x
                ctx.dx = -abs(ctx.dx)
            elif was_in_top and was_in_left:
                if (nx - left_max_x) <= (ny - top_max_y):
                    nx = left_max_x
                    ctx.dx = -abs(ctx.dx)
                else:
                    ny = top_max_y
                    ctx.dy = -abs(ctx.dy)
            else:
                if (ny - top_max_y) <= (nx - left_max_x):
                    ny = top_max_y
                    ctx.dy = -abs(ctx.dy)
                else:
                    nx = left_max_x
                    ctx.dx = -abs(ctx.dx)

    ctx.x = nx
    ctx.y = ny
    _update_3d_orientation(ctx)


def advance_sprite_frames(frames, frame_idx, elapsed_ms, tick_ms, frame_speed, animation_speed):
    if frame_speed == 0:
        return frame_idx, elapsed_ms

    delta = tick_ms * frame_speed
    if animation_speed != 1.0:
        cycle_ms = sum(frame[1] for frame in frames)
        scaled = delta * animation_speed
        if not math.isfinite(scaled):
            scaled = delta * (animation_speed % (cycle_ms / delta))
        delta = scaled % cycle_ms

    elapsed_ms += delta
    frame_count = len(frames)
    duration = frames[frame_idx % frame_count][1]
    while elapsed_ms >= duration:
        elapsed_ms -= duration
        frame_idx = (frame_idx + 1) % frame_count
        duration = frames[frame_idx][1]
    return frame_idx, elapsed_ms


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


POKEMON_POWER_MOVES: Dict[str, str] = {
    "ironman": "repulsor",
    "captainamerica": "shield_throw",
    "thor": "mjolnir_thunder",
    "hulk": "hulk_smash",
    "spiderman": "web_shot",
    "blackwidow": "widow_bite",
    "hawkeye": "arrow_volley",
    "doctorstrange": "eldritch_magic",
    "blackpanther": "vibranium_slash",
    "scarletwitch": "chaos_magic",
}


def animate_power_move(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Play an Avenger's signature power gesture with custom body motion and cel-shaded VFX."""
    ctx.dx = 0.0
    ctx.dy = 0.0
    ctx.view = "front"
    t = ctx.tick / max(1, ctx.total_ticks)
    power = ctx.emote_kind or "sparkle"
    sign = 1.0 if ctx.facing_right else -1.0
    depth = compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y)

    offset_x = 0.0
    offset_y = 0.0
    scale_x = 1.0
    scale_y = 1.0
    tilt_deg = 0.0
    frame_speed = 1.35

    if power == "repulsor":
        # Hover-charge then palm-repulsor recoil brace
        if t < 0.25:
            p = t / 0.25
            offset_y = -4.0 * p
            tilt_deg = -sign * 6.0 * p
            scale_x, scale_y = 0.96, 1.04
        else:
            buzz = math.sin(ctx.tick * 1.9)
            offset_x = -sign * (3.5 + buzz * 1.2)
            offset_y = -5.0 + buzz * 1.5
            tilt_deg = -sign * (5.0 + buzz * 2.0)
            frame_speed = 1.65
    elif power == "shield_throw":
        # Wind-up twist back -> forward shield sling & catch follow-through
        if t < 0.22:
            p = t / 0.22
            tilt_deg = -sign * 13.0 * p
            offset_x = -sign * 4.5 * p
        elif t < 0.72:
            p = (t - 0.22) / 0.50
            swing = math.sin(min(1.0, p * 2.0) * math.pi * 0.5)
            tilt_deg = sign * 11.0 * swing
            offset_x = sign * 6.0 * swing
            offset_y = -math.sin(p * math.pi) * 4.5
            frame_speed = 1.6
        else:
            p = (t - 0.72) / 0.28
            tilt_deg = sign * 6.0 * (1.0 - p)
            offset_x = -sign * 2.5 * math.sin(p * math.pi)
    elif power == "mjolnir_thunder":
        # Leap skyward summoning thunder, then slam down with lightning
        if t < 0.38:
            p = t / 0.38
            offset_y = -math.sin(p * math.pi * 0.5) * 14.0
            tilt_deg = -sign * 8.0 * p
            scale_x, scale_y = 0.95, 1.07
        else:
            p = (t - 0.38) / 0.62
            drop = max(0.0, 1.0 - p * 3.0)
            offset_y = -drop * 14.0
            offset_x = math.sin(ctx.tick * 2.4) * 2.8
            scale_x = 1.08 if p < 0.3 else 1.0
            scale_y = 0.92 if p < 0.3 else 1.0
            frame_speed = 1.85
    elif power == "hulk_smash":
        # Heavy leap up followed by seismic ground slam and quake tremor
        if t < 0.35:
            p = t / 0.35
            offset_y = -math.sin(p * math.pi * 0.5) * 16.0
            scale_x, scale_y = 0.94, 1.08
        elif t < 0.52:
            p = (t - 0.35) / 0.17
            offset_y = -(1.0 - p) * 16.0
            scale_x, scale_y = 1.0 + 0.16 * p, 1.0 - 0.14 * p
        else:
            decay = max(0.0, 1.0 - (t - 0.52) / 0.48)
            offset_x = math.sin(ctx.tick * 2.8) * 4.2 * decay
            offset_y = abs(math.sin(ctx.tick * 2.2)) * 2.0 * decay
            scale_x = 1.0 + 0.10 * decay
            scale_y = 1.0 - 0.08 * decay
            frame_speed = 1.5
    elif power == "web_shot":
        # Agile spider-crouch then crisp wrist-flick thwip lunge
        if t < 0.20:
            p = t / 0.20
            scale_x, scale_y = 1.0 + 0.10 * p, 1.0 - 0.10 * p
            offset_y = 2.0 * p
        else:
            p = (t - 0.20) / 0.80
            lunge = math.sin(min(1.0, p * 1.6) * math.pi)
            offset_x = sign * lunge * 6.5
            offset_y = -lunge * 5.0
            tilt_deg = sign * lunge * 10.0
            frame_speed = 1.75
    elif power == "widow_bite":
        # Acrobatic flip-dash hop firing twin electric wrist blasts
        hop = abs(math.sin(t * math.pi * 2.0))
        offset_x = sign * math.sin(t * math.pi) * 6.0
        offset_y = -hop * 7.5
        tilt_deg = sign * math.sin(t * math.pi * 2.0) * 11.0
        frame_speed = 1.8
    elif power == "arrow_volley":
        # Draw bow back steadily, then snap release recoil
        if t < 0.32:
            p = t / 0.32
            offset_x = -sign * 4.5 * p
            tilt_deg = -sign * 7.0 * p
            scale_x, scale_y = 0.96, 1.04
        else:
            p = (t - 0.32) / 0.68
            snap = math.sin(min(1.0, p * 2.4) * math.pi)
            offset_x = sign * snap * 4.5
            tilt_deg = sign * snap * 6.0
            frame_speed = 1.6
    elif power == "eldritch_magic":
        # Mystic levitating hover sway conjuring spinning mandalas
        sway = math.sin(ctx.tick * 0.26)
        offset_y = -4.5 - math.sin(t * math.pi) * 4.0
        offset_x = sway * 2.5
        tilt_deg = sway * 5.5
        frame_speed = 1.3
    elif power == "vibranium_slash":
        # Fierce pounce and double vibranium claw swipe
        slash_wave = math.sin(t * math.pi * 4.0)
        lunge = max(0.0, slash_wave)
        offset_x = sign * lunge * 9.5
        offset_y = -abs(slash_wave) * 7.0
        tilt_deg = sign * slash_wave * 12.0
        scale_x = 1.0 + lunge * 0.08
        scale_y = 1.0 - lunge * 0.05
        frame_speed = 1.9
    elif power == "chaos_magic":
        # Floating chaos-magic surge with rhythmic levitation pulse
        pulse = math.sin(ctx.tick * 0.32)
        offset_y = -5.5 - math.sin(t * math.pi) * 5.0 + pulse * 1.5
        offset_x = math.cos(ctx.tick * 0.22) * 2.5
        tilt_deg = pulse * 7.0
        scale_x = 1.0 + 0.04 * pulse
        scale_y = 1.0 - 0.04 * pulse
        frame_speed = 1.45

    pose = Pose(
        view="front",
        facing_right=ctx.facing_right,
        offset_x=offset_x,
        offset_y=offset_y,
        scale_x=scale_x,
        scale_y=scale_y,
        tilt_deg=tilt_deg,
        depth_scale=depth,
        frame_speed=frame_speed,
        emote=power,
        emote_progress=t,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_jump(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Joyful high-arc jump gesture using dedicated jump sprite when available."""
    ctx.view = "jump"
    t = ctx.tick / max(1, ctx.total_ticks)
    emote = ctx.emote_kind or "sparkle"

    if emote in ("brick_mushroom", "brick_1up"):
        # Leap up to bonk the overhead ? block around t=0.35, then land while mushroom pops out.
        if t < 0.72:
            jp = t / 0.72
            jump = math.sin(jp * math.pi)
        else:
            jump = 0.0
        squash = (0.28 - jump) * 0.18 if t < 0.72 else 0.0
        pose = Pose(
            view="jump" if t < 0.74 else "front",
            facing_right=ctx.facing_right,
            offset_x=0.0,
            offset_y=-jump * 13.0,
            scale_x=1.0 + squash,
            scale_y=1.0 - squash,
            tilt_deg=0.0,
            depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
            frame_speed=1.35,
            emote=emote,
            emote_progress=t,
        )
        ctx.tick += 1
        return pose, ctx.tick >= ctx.total_ticks

    hops = ctx.extra.get("hops", 2.0) if ctx.extra else 2.0
    hop_phase = t * hops * math.pi
    jump = abs(math.sin(hop_phase))
    squash = (0.30 - jump) * 0.20

    pose = Pose(
        view="jump",
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=-jump * 22.0,
        scale_x=1.0 + squash,
        scale_y=1.0 - squash,
        tilt_deg=0.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.35,
        emote=emote,
        emote_progress=min(1.0, t * 1.1),
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_jump_turn(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Quick mid-air jump to turn into a new escape direction on mouse nudge."""
    ctx.view = "jump"
    extra = ctx.extra or {}
    t = ctx.tick / max(1, ctx.total_ticks)
    arc = math.sin(min(1.0, t) * math.pi)
    if t >= 0.35 and "next_facing_right" in extra:
        ctx.facing_right = bool(extra["next_facing_right"])
    squash = (0.28 - arc) * 0.18

    pose = Pose(
        view="jump",
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=-arc * 24.0,
        scale_x=1.0 + squash,
        scale_y=1.0 - squash,
        tilt_deg=0.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.6,
        emote="sparkle" if t >= 0.35 else "dust",
        emote_progress=t,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_dance(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Energetic character dance gesture using dedicated dance sprite when available."""
    ctx.view = "dance"
    t = ctx.tick / max(1, ctx.total_ticks)
    beat = math.sin(ctx.tick * 0.45)
    hop = abs(math.sin(ctx.tick * 0.32))
    # Periodically turn left/right mid-dance for extra flair.
    facing_right = (ctx.tick // 22) % 2 == 0

    pose = Pose(
        view="dance",
        facing_right=facing_right,
        offset_x=beat * 4.5,
        offset_y=-hop * 5.0,
        scale_x=1.0 + abs(beat) * 0.04,
        scale_y=1.0 - abs(beat) * 0.03,
        tilt_deg=beat * 5.5,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.35,
        emote=ctx.emote_kind or "note",
        emote_progress=t,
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


def animate_retreat_to_border(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Briskly trot to the nearest top or left 5cm border when user activity resumes."""
    extra = ctx.extra or {}
    movement_speed = extra.get("movement_speed", 1.0)
    if (
        ctx.active_border_left_max_x is None
        or ctx.active_border_top_max_y is None
    ):
        pose = Pose(
            view=ctx.view,
            facing_right=ctx.facing_right,
            depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
            frame_speed=1.0,
        )
        return pose, True

    target_x = extra.get("target_x")
    target_y = extra.get("target_y")
    if target_x is None or target_y is None:
        target_x, target_y = nearest_active_border_target(ctx)
        if ctx.extra is None:
            ctx.extra = {}
        ctx.extra["target_x"] = target_x
        ctx.extra["target_y"] = target_y

    vx = target_x - ctx.x
    vy = target_y - ctx.y
    dist = math.hypot(vx, vy)
    base_speed = 7.5
    step_dist = base_speed * movement_speed

    arrived = dist <= step_dist or dist <= 1e-6
    if arrived:
        ctx.x = min(max(target_x, ctx.min_x), ctx.max_x)
        ctx.y = min(max(target_y, ctx.min_y), ctx.max_y)
        ctx.dx = 0.0
        ctx.dy = 0.0
        ctx.active_border_constrained = True
    else:
        ctx.dx = (vx / dist) * base_speed
        ctx.dy = (vy / dist) * base_speed
        ctx.x = min(max(ctx.x + ctx.dx * movement_speed, ctx.min_x), ctx.max_x)
        ctx.y = min(max(ctx.y + ctx.dy * movement_speed, ctx.min_y), ctx.max_y)
        _update_3d_orientation(ctx, depth_threshold=0.2)

    phase = ctx.tick * ctx.phase_speed
    step_wave = abs(math.sin(phase))
    waddle = math.sin(phase)
    squash = (0.5 - step_wave) * 0.11
    dust_cycle = (ctx.tick % 12) / 12.0
    pose = Pose(
        view=ctx.view,
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=-step_wave * 9.5,
        scale_x=1.0 + squash,
        scale_y=1.0 - squash,
        tilt_deg=waddle * 6.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.65,
        emote="dust",
        emote_progress=dust_cycle,
    )
    ctx.tick += 1
    return pose, arrived


POINTER_AVOID_RADIUS = 115.0
POINTER_AVOID_SPEED = 8.5
TICKS_PER_SECOND = 20.0
FALL_FALL_TICKS = 14
FALL_GETUP_TICKS = 12
_MOVEMENT_CHANGE_COS_THRESHOLD = 0.766  # ~40 degrees direction turn


def animate_fall_and_lay(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Tumble onto one side, lay down dizzy/resting, then shake off and stand back up."""
    ctx.dx = 0.0
    ctx.dy = 0.0
    ctx.view = "front"
    extra = ctx.extra or {}
    fall_dir = float(extra.get("fall_dir", 1.0))
    fall_ticks = max(1, int(extra.get("fall_ticks", FALL_FALL_TICKS)))
    lay_ticks = max(1, int(extra.get("lay_ticks", 70)))
    getup_ticks = max(1, int(extra.get("getup_ticks", FALL_GETUP_TICKS)))
    tick = ctx.tick
    depth = compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y)

    if tick < fall_ticks:
        p = tick / fall_ticks
        tilt_deg = fall_dir * (88.0 * p * p)
        stumble = -7.0 * math.sin(min(1.0, p / 0.65) * math.pi) if p < 0.65 else 0.0
        offset_y = stumble + 10.0 * p * p
        if p >= 0.75:
            scale_x, scale_y = 1.12, 0.88
            emote = "dust"
            emote_progress = (p - 0.75) / 0.25
        else:
            scale_x, scale_y = 1.0, 1.0
            emote = None
            emote_progress = 0.0
        pose = Pose(
            view="front",
            facing_right=ctx.facing_right,
            offset_x=fall_dir * 4.0 * p,
            offset_y=offset_y,
            scale_x=scale_x,
            scale_y=scale_y,
            tilt_deg=tilt_deg,
            depth_scale=depth,
            frame_speed=0.6,
            emote=emote,
            emote_progress=emote_progress,
        )
    elif tick < fall_ticks + lay_ticks:
        local = tick - fall_ticks
        lay_progress = local / lay_ticks
        breath = math.sin(local * 0.16)
        if lay_progress < 0.6:
            emote = "dizzy"
            emote_progress = (local % 24) / 24.0
        else:
            emote = "zzz"
            emote_progress = (local % 36) / 36.0
        pose = Pose(
            view="front",
            facing_right=ctx.facing_right,
            offset_x=fall_dir * 4.0,
            offset_y=10.0 + breath * 1.2,
            scale_x=1.0 + breath * 0.04,
            scale_y=1.0 - breath * 0.04,
            tilt_deg=fall_dir * (88.0 + breath * 1.8),
            depth_scale=depth,
            frame_speed=0.0,
            emote=emote,
            emote_progress=emote_progress,
        )
    else:
        gp = min(1.0, (tick - fall_ticks - lay_ticks) / getup_ticks)
        inv = 1.0 - gp
        hop = math.sin(gp * math.pi)
        pose = Pose(
            view="front",
            facing_right=ctx.facing_right,
            offset_x=fall_dir * 4.0 * inv,
            offset_y=10.0 * inv - 5.0 * hop,
            scale_x=1.0 - 0.06 * hop,
            scale_y=1.0 + 0.08 * hop,
            tilt_deg=fall_dir * 88.0 * inv * inv,
            depth_scale=depth,
            frame_speed=1.0,
            emote="sparkle" if gp > 0.4 else None,
            emote_progress=(gp - 0.4) / 0.6 if gp > 0.4 else 0.0,
        )

    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


def animate_evade_pointer(ctx: MotionContext) -> Tuple[Pose, bool]:
    """Playfully scurry away from the mouse pointer while obeying active roaming bounds."""
    _advance_position_with_bounce(ctx)
    phase = ctx.tick * ctx.phase_speed
    step_wave = abs(math.sin(phase))
    waddle = math.sin(phase)
    squash = (0.5 - step_wave) * 0.12
    dust_cycle = (ctx.tick % 10) / 10.0

    pose = Pose(
        view=ctx.view,
        facing_right=ctx.facing_right,
        offset_x=0.0,
        offset_y=-step_wave * 10.5,
        scale_x=1.0 + squash,
        scale_y=1.0 - squash,
        tilt_deg=waddle * 7.0,
        depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
        frame_speed=1.7,
        emote="dust",
        emote_progress=dust_cycle,
    )
    ctx.tick += 1
    return pose, ctx.tick >= ctx.total_ticks


ANIMATION_HANDLERS = {
    "walk": animate_walk,
    "sprint": animate_sprint,
    "depth_walk": animate_depth_walk,
    "retreat_to_border": animate_retreat_to_border,
    "evade_pointer": animate_evade_pointer,
    "fall_and_lay": animate_fall_and_lay,
    "dance": animate_dance,
    "jump": animate_jump,
    "jump_turn": animate_jump_turn,
    "power_move": animate_power_move,
    "happy_hop": animate_happy_hop,
    "spin_dance": animate_spin_dance,
    "look_around": animate_look_around,
    "wiggle_play": animate_wiggle_play,
    "cozy_nap": animate_cozy_nap,
}

MOVEMENT_BEHAVIORS = ("walk", "sprint", "depth_walk")
PLAYFUL_BEHAVIORS = ("happy_hop", "spin_dance", "look_around", "wiggle_play", "cozy_nap", "power_move")
HOVER_REACTIONS = ("happy_hop", "spin_dance", "wiggle_play", "power_move")

# Per-character personality weights (every behavior stays possible for unpredictability!)
PERSONALITY_WEIGHTS: Dict[str, Dict[str, float]] = {
    "ironman": {
        "walk": 2.1, "sprint": 2.7, "depth_walk": 2.3, "power_move": 3.4,
        "happy_hop": 1.8, "spin_dance": 1.6, "look_around": 1.4,
        "wiggle_play": 1.5, "cozy_nap": 0.6,
    },
    "captainamerica": {
        "walk": 2.5, "sprint": 2.2, "depth_walk": 2.3, "power_move": 3.2,
        "happy_hop": 1.7, "spin_dance": 1.3, "look_around": 1.8,
        "wiggle_play": 1.4, "cozy_nap": 0.8,
    },
    "thor": {
        "walk": 2.1, "sprint": 2.1, "depth_walk": 2.0, "power_move": 3.6,
        "happy_hop": 1.9, "spin_dance": 1.5, "look_around": 1.4,
        "wiggle_play": 1.5, "cozy_nap": 0.9,
    },
    "hulk": {
        "walk": 2.2, "sprint": 1.6, "depth_walk": 2.1, "power_move": 3.8,
        "happy_hop": 1.8, "spin_dance": 0.9, "look_around": 1.5,
        "wiggle_play": 1.2, "cozy_nap": 1.6,
    },
    "spiderman": {
        "walk": 2.0, "sprint": 2.8, "depth_walk": 2.2, "power_move": 3.3,
        "happy_hop": 2.7, "spin_dance": 2.2, "look_around": 1.9,
        "wiggle_play": 2.2, "cozy_nap": 0.6,
    },
    "blackwidow": {
        "walk": 2.3, "sprint": 2.6, "depth_walk": 2.2, "power_move": 3.2,
        "happy_hop": 1.8, "spin_dance": 1.7, "look_around": 2.1,
        "wiggle_play": 1.6, "cozy_nap": 0.7,
    },
    "hawkeye": {
        "walk": 2.4, "sprint": 2.1, "depth_walk": 2.2, "power_move": 3.3,
        "happy_hop": 1.5, "spin_dance": 1.2, "look_around": 2.6,
        "wiggle_play": 1.5, "cozy_nap": 0.9,
    },
    "doctorstrange": {
        "walk": 2.0, "sprint": 1.5, "depth_walk": 2.4, "power_move": 3.5,
        "happy_hop": 1.3, "spin_dance": 2.0, "look_around": 2.3,
        "wiggle_play": 1.6, "cozy_nap": 1.0,
    },
    "blackpanther": {
        "walk": 2.2, "sprint": 2.8, "depth_walk": 2.3, "power_move": 3.4,
        "happy_hop": 2.1, "spin_dance": 1.4, "look_around": 2.0,
        "wiggle_play": 1.5, "cozy_nap": 0.8,
    },
    "scarletwitch": {
        "walk": 2.0, "sprint": 1.7, "depth_walk": 2.3, "power_move": 3.6,
        "happy_hop": 1.6, "spin_dance": 2.1, "look_around": 1.9,
        "wiggle_play": 1.8, "cozy_nap": 0.9,
    },
    "mario": {
        "walk": 2.2, "sprint": 2.5, "depth_walk": 2.0,
        "happy_hop": 2.6, "spin_dance": 1.8, "look_around": 1.3,
        "wiggle_play": 1.7, "cozy_nap": 0.7,
    },
    "luigi": {
        "walk": 2.3, "sprint": 2.0, "depth_walk": 2.1,
        "happy_hop": 2.5, "spin_dance": 1.5, "look_around": 2.2,
        "wiggle_play": 1.6, "cozy_nap": 0.9,
    },
    "dexter": {
        "walk": 2.5, "sprint": 1.9, "depth_walk": 2.2,
        "happy_hop": 1.4, "spin_dance": 1.4, "look_around": 2.6,
        "wiggle_play": 1.7, "cozy_nap": 0.8,
    },
    "johnnybravo": {
        "walk": 2.2, "sprint": 2.2, "depth_walk": 1.8,
        "dance": 3.4, "happy_hop": 1.6, "spin_dance": 1.8,
        "look_around": 1.4, "wiggle_play": 2.0, "cozy_nap": 0.7,
    },
}

DANCE_CAPABLE_CHARACTERS = frozenset({"mario", "luigi", "johnnybravo"})
SEQUENCED_ACTION_CHARACTERS = frozenset({"mario", "luigi", "johnnybravo"})
ACTION_SEQUENCE = ("sprint", "dance", "jump")
STATIONARY_ACTION_SEQUENCE = ("dance", "jump")
POKEMON_ACTION_SEQUENCE = ("move", "power_move", "play")
POKEMON_STATIONARY_SEQUENCE = ("power_move", "happy_hop", "spin_dance", "wiggle_play")
MOUSE_REACTION_SEQUENCES: Dict[str, Tuple[str, ...]] = {
    "ironman": ("power_move",),
    "captainamerica": ("power_move",),
    "thor": ("power_move",),
    "hulk": ("power_move",),
    "spiderman": ("power_move",),
    "blackwidow": ("power_move",),
    "hawkeye": ("power_move",),
    "doctorstrange": ("power_move",),
    "blackpanther": ("power_move",),
    "scarletwitch": ("power_move",),
    "mario": ("jump", "dance"),
    "luigi": ("jump", "dance"),
    "johnnybravo": ("dance", "jump"),
    "dexter": ("spin_dance", "wiggle_play", "happy_hop"),
}
MOUSE_REACTION_TICKS: Dict[str, int] = {
    "jump": 14,
    "dance": 28,
    "power_move": 28,
    "spin_dance": 22,
    "wiggle_play": 22,
    "happy_hop": 20,
}
JUMP_TURN_CHARACTERS = SEQUENCED_ACTION_CHARACTERS | frozenset(POKEMON_POWER_MOVES.keys())
JUMP_TURN_TICKS = 10
POKEMON_JUMP_TURN_TICKS = 7


class BehaviorDirector:
    """Schedules non-predictable randomized movements and playful animations."""

    def __init__(self, pokemon_name: str, ctx: MotionContext, *, config=None):
        from pet_config import default_config, get_config_value

        if config is None:
            config = default_config()

        self.pokemon_name = pokemon_name
        self.ctx = ctx
        self.weights = PERSONALITY_WEIGHTS.get(
            pokemon_name, PERSONALITY_WEIGHTS["ironman"]
        )
        self.last_behavior: Optional[str] = None
        self.consecutive_category: int = 0
        self.last_category: Optional[str] = None
        self.hover_cooldown_ticks: int = 0
        self.movement_speed = config["movement_speed"]
        self.roaming_enabled = config["roaming_enabled"]
        self.reduced_motion = config["reduced_motion"]
        self.interaction_enabled = config["interaction_enabled"]
        self.fall_enabled = bool(get_config_value(config, "fall_enabled"))
        self.fall_change_threshold = int(get_config_value(config, "fall_change_threshold"))
        self.fall_window_ticks = max(
            1, round(float(get_config_value(config, "fall_window_seconds")) * TICKS_PER_SECOND)
        )
        self.fall_lay_ticks = max(
            1, round(float(get_config_value(config, "fall_lay_seconds")) * TICKS_PER_SECOND)
        )
        self.pointer_avoid_enabled = bool(get_config_value(config, "pointer_avoid_enabled"))
        self.pointer_avoid_radius = float(get_config_value(config, "pointer_avoid_radius"))
        self.user_active: bool = False
        self._sequence_index: int = 0
        self._reaction_index: int = 0
        self._pending_evade: Optional[Tuple[float, float]] = None
        self._elapsed_ticks: int = 0
        self._movement_change_ticks: Deque[int] = deque()
        self._last_change_tick: int = -1
        self._last_motion_dir: Optional[Tuple[float, float]] = None
        self.pick_next_behavior()

    def _start_fall_and_lay(self) -> None:
        ctx = self.ctx
        fall_dir = 1.0 if ctx.facing_right else -1.0
        ctx.behavior = "fall_and_lay"
        ctx.tick = 0
        ctx.dx = 0.0
        ctx.dy = 0.0
        ctx.curve_rate = 0.0
        ctx.emote_kind = None
        ctx.extra = {
            "fall_dir": fall_dir,
            "fall_ticks": float(FALL_FALL_TICKS),
            "lay_ticks": float(self.fall_lay_ticks),
            "getup_ticks": float(FALL_GETUP_TICKS),
        }
        if self.movement_speed != 1.0:
            ctx.extra["movement_speed"] = self.movement_speed
        ctx.total_ticks = FALL_FALL_TICKS + self.fall_lay_ticks + FALL_GETUP_TICKS
        self._pending_evade = None
        self._movement_change_ticks.clear()
        self._last_motion_dir = None

    def _record_movement_change(self) -> bool:
        """Record a movement change and trigger fall_and_lay if > threshold within window."""
        if (
            not self.fall_enabled
            or self.reduced_motion
            or self.ctx.behavior == "fall_and_lay"
        ):
            return False
        now = self._elapsed_ticks
        if self._last_change_tick == now:
            return False
        self._last_change_tick = now
        self._movement_change_ticks.append(now)
        cutoff = now - self.fall_window_ticks
        while self._movement_change_ticks and self._movement_change_ticks[0] < cutoff:
            self._movement_change_ticks.popleft()
        if len(self._movement_change_ticks) > self.fall_change_threshold:
            self._start_fall_and_lay()
            return True
        return False

    def _check_velocity_change(self) -> bool:
        """Detect sharp direction changes (bounces, corner turns, dodge reversals)."""
        speed = math.hypot(self.ctx.dx, self.ctx.dy)
        if speed <= 1e-6:
            return False
        new_dir = (self.ctx.dx / speed, self.ctx.dy / speed)
        prev = self._last_motion_dir
        self._last_motion_dir = new_dir
        if prev is not None:
            dot = prev[0] * new_dir[0] + prev[1] * new_dir[1]
            if dot < _MOVEMENT_CHANGE_COS_THRESHOLD:
                return self._record_movement_change()
        return False

    def _has_active_border(self) -> bool:
        return (
            self.ctx.active_border_left_max_x is not None
            and self.ctx.active_border_top_max_y is not None
        )

    def _is_in_active_border(self) -> bool:
        if not self._has_active_border():
            return True
        assert self.ctx.active_border_left_max_x is not None
        assert self.ctx.active_border_top_max_y is not None
        return is_in_active_border(
            self.ctx.x,
            self.ctx.y,
            self.ctx.active_border_left_max_x,
            self.ctx.active_border_top_max_y,
        )

    def _start_retreat_to_border(self) -> None:
        ctx = self.ctx
        ctx.behavior = "retreat_to_border"
        ctx.tick = 0
        ctx.curve_rate = 0.0
        ctx.emote_kind = None
        ctx.active_border_constrained = False
        target_x, target_y = nearest_active_border_target(ctx)
        ctx.extra = {"target_x": target_x, "target_y": target_y}
        if self.movement_speed != 1.0:
            ctx.extra["movement_speed"] = self.movement_speed
        ctx.phase_speed = 0.56
        vx = target_x - ctx.x
        vy = target_y - ctx.y
        dist = math.hypot(vx, vy)
        if dist > 1e-6:
            ctx.dx = (vx / dist) * 7.5
            ctx.dy = (vy / dist) * 7.5
            _update_3d_orientation(ctx, depth_threshold=0.2)

    def _start_roam_into_screen(self) -> None:
        """Immediately steer out of the top/left 5cm margin across the full screen."""
        ctx = self.ctx
        ctx.active_border_constrained = False
        if self.reduced_motion or not self.roaming_enabled:
            if ctx.behavior == "retreat_to_border":
                self.pick_next_behavior()
            return

        left_max_x = ctx.active_border_left_max_x
        top_max_y = ctx.active_border_top_max_y
        if left_max_x is None or top_max_y is None:
            self.pick_next_behavior()
            return

        span_x = max(0.0, ctx.max_x - ctx.min_x)
        span_y = max(0.0, ctx.max_y - ctx.min_y)
        interior_min_x = min(ctx.max_x, max(left_max_x + 64.0, ctx.min_x + span_x * 0.25))
        interior_max_x = max(interior_min_x, ctx.min_x + span_x * 0.85)
        interior_min_y = min(ctx.max_y, max(top_max_y + 64.0, ctx.min_y + span_y * 0.25))
        interior_max_y = max(interior_min_y, ctx.min_y + span_y * 0.85)
        target_x = random.uniform(interior_min_x, interior_max_x)
        target_y = random.uniform(interior_min_y, interior_max_y)
        angle = math.atan2(target_y - ctx.y, target_x - ctx.x)
        behavior = random.choice(("walk", "sprint"))
        self._configure_behavior(behavior)
        speed = math.hypot(ctx.dx, ctx.dy)
        if speed <= 1e-6:
            speed = 3.6
        ctx.dx = math.cos(angle) * speed
        ctx.dy = math.sin(angle) * speed
        dist = math.hypot(target_x - ctx.x, target_y - ctx.y)
        needed_ticks = int(dist / max(1.0, speed * self.movement_speed))
        ctx.total_ticks = max(ctx.total_ticks, min(140, needed_ticks))
        _update_3d_orientation(ctx)

    def set_user_active(self, active: bool) -> None:
        """Toggle active-user border confinement (top & left 5cm margin band)."""
        was_active = self.user_active
        active = bool(active)
        self.user_active = active
        if not self._has_active_border():
            return

        if not active:
            self.ctx.active_border_constrained = False
            if was_active or self.ctx.behavior == "retreat_to_border":
                self._pending_evade = None
                self._start_roam_into_screen()
            return

        if self.reduced_motion or self.ctx.behavior == "fall_and_lay" or self._pending_evade is not None:
            return

        if not self._is_in_active_border():
            if self.ctx.behavior != "retreat_to_border":
                self._start_retreat_to_border()
            return

        self.ctx.active_border_constrained = True
        assert self.ctx.active_border_left_max_x is not None
        if (
            self.ctx.behavior == "depth_walk"
            and self.ctx.x > self.ctx.active_border_left_max_x + 1e-6
        ):
            self.pick_next_behavior()

    def _pick_border_angle(self) -> float:
        ctx = self.ctx
        assert ctx.active_border_left_max_x is not None
        assert ctx.active_border_top_max_y is not None
        left_max_x = ctx.active_border_left_max_x
        top_max_y = ctx.active_border_top_max_y
        in_top = ctx.y <= top_max_y + 1e-6
        in_left = ctx.x <= left_max_x + 1e-6

        if in_top and not in_left:
            if ctx.x >= ctx.max_x - 32.0:
                base = math.pi
            else:
                base = random.choice((0.0, math.pi))
            jitter = random.uniform(-0.22, 0.22) if top_max_y > ctx.min_y + 1.0 else 0.0
            return base + jitter

        if in_left and not in_top:
            if ctx.y >= ctx.max_y - 32.0:
                base = -math.pi * 0.5
            else:
                base = random.choice((math.pi * 0.5, -math.pi * 0.5))
            jitter = random.uniform(-0.22, 0.22) if left_max_x > ctx.min_x + 1.0 else 0.0
            return base + jitter

        # Inside top-left overlap: patrol either along the top band or down the left band.
        if random.random() < 0.5:
            jitter = random.uniform(-0.20, 0.20) if top_max_y > ctx.min_y + 1.0 else 0.0
            return jitter
        jitter = random.uniform(-0.20, 0.20) if left_max_x > ctx.min_x + 1.0 else 0.0
        return math.pi * 0.5 + jitter

    def _configure_behavior(self, behavior: str) -> None:
        ctx = self.ctx
        prev_behavior = ctx.behavior
        ctx.behavior = behavior
        ctx.tick = 0
        ctx.curve_rate = 0.0
        ctx.emote_kind = None
        ctx.extra = {}
        if self.movement_speed != 1.0:
            ctx.extra["movement_speed"] = self.movement_speed
        border_active = self.user_active and ctx.active_border_constrained and self._has_active_border()

        if behavior == "walk":
            speed = random.uniform(2.4, 4.4)
            angle = self._pick_border_angle() if border_active else random.uniform(0, math.tau)
            ctx.dx = math.cos(angle) * speed
            ctx.dy = math.sin(angle) * speed
            ctx.total_ticks = random.randint(45, 110)
            ctx.phase_speed = random.uniform(0.36, 0.48)
            _update_3d_orientation(ctx)

        elif behavior == "sprint":
            speed = random.uniform(6.8, 9.6)
            angle = self._pick_border_angle() if border_active else random.uniform(0, math.tau)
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
            if border_active:
                assert ctx.active_border_left_max_x is not None
                has_lateral_room = ctx.active_border_left_max_x > ctx.min_x + 2.0
                ctx.dx = random.uniform(-1.0, 1.0) if has_lateral_room else 0.0
                ctx.curve_rate = random.choice((0.0, 0.08, -0.08)) if has_lateral_room else 0.0
            else:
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

        elif behavior == "dance":
            ctx.dx = 0.0
            ctx.dy = 0.0
            ctx.total_ticks = random.randint(48, 84)
            ctx.emote_kind = random.choice(("note", "sparkle", "heart"))

        elif behavior == "jump":
            ctx.dx = 0.0
            ctx.dy = 0.0
            if self.pokemon_name == "mario":
                ctx.emote_kind = "brick_mushroom"
                ctx.total_ticks = 26
            elif self.pokemon_name == "luigi":
                ctx.emote_kind = "brick_1up"
                ctx.total_ticks = 26
            else:
                hops = random.choice((2, 3))
                ctx.extra["hops"] = float(hops)
                ctx.total_ticks = hops * 16
                ctx.emote_kind = "sparkle"

        elif behavior == "wiggle_play":
            ctx.dx = 0.0
            ctx.dy = 0.0
            ctx.total_ticks = random.randint(36, 58)
            ctx.emote_kind = random.choice(("note", "heart", "sparkle"))

        elif behavior == "power_move":
            ctx.dx = 0.0
            ctx.dy = 0.0
            power = POKEMON_POWER_MOVES.get(self.pokemon_name, "sparkle")
            ctx.emote_kind = power
            if power == "snore":
                ctx.total_ticks = random.randint(68, 96)
            else:
                ctx.total_ticks = random.randint(44, 66)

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
        if self._elapsed_ticks > 0 and behavior in MOVEMENT_BEHAVIORS:
            if not self._check_velocity_change() and prev_behavior != behavior:
                self._record_movement_change()

    def pick_next_behavior(self) -> None:
        # Avoid exact repeats and, when roaming, more than two of either category.
        if self.reduced_motion:
            self.ctx.behavior = "still"
            self.ctx.dx = 0.0
            self.ctx.dy = 0.0
            return

        if self.user_active and self._has_active_border():
            if not self._is_in_active_border():
                self._start_retreat_to_border()
                return
            self.ctx.active_border_constrained = True

        if not self.roaming_enabled:
            if self.pokemon_name in SEQUENCED_ACTION_CHARACTERS:
                chosen = STATIONARY_ACTION_SEQUENCE[
                    self._sequence_index % len(STATIONARY_ACTION_SEQUENCE)
                ]
                self._sequence_index = (self._sequence_index + 1) % len(
                    STATIONARY_ACTION_SEQUENCE
                )
                self._configure_behavior(chosen)
                return
            if self.pokemon_name in POKEMON_POWER_MOVES:
                chosen = POKEMON_STATIONARY_SEQUENCE[
                    self._sequence_index % len(POKEMON_STATIONARY_SEQUENCE)
                ]
                self._sequence_index = (self._sequence_index + 1) % len(
                    POKEMON_STATIONARY_SEQUENCE
                )
                self._configure_behavior(chosen)
                return
            pool = PLAYFUL_BEHAVIORS
            candidates = [b for b in pool if b != self.last_behavior] or list(pool)
            weights = [self.weights.get(b, 1.0) for b in candidates]
            chosen = random.choices(candidates, weights=weights, k=1)[0]
            self._configure_behavior(chosen)
            return

        # Autonomous roaming stays focused on running/moving; non-running gestures
        # (Pokemon powers, Mario/Luigi jump & dance, Johnny Bravo dance & jump)
        # trigger on mouse-driven direction changes.
        if self.pokemon_name in SEQUENCED_ACTION_CHARACTERS:
            self._configure_behavior("sprint")
            return

        pool = MOVEMENT_BEHAVIORS
        if (
            self.user_active
            and self.ctx.active_border_constrained
            and self.ctx.active_border_left_max_x is not None
            and self.ctx.x > self.ctx.active_border_left_max_x + 1e-6
        ):
            # In the narrow horizontal top band, skip vertical depth_walk for smooth patrolling.
            pool = ("walk", "sprint")

        candidates = [b for b in pool if b != self.last_behavior]
        if not candidates:
            candidates = list(pool)
        weights = [self.weights.get(b, 1.0) for b in candidates]
        chosen = random.choices(candidates, weights=weights, k=1)[0]
        self._configure_behavior(chosen)

    def evade_pointer(
        self,
        px: float,
        py: float,
        *,
        canvas_size: float = 128.0,
        radius: Optional[float] = None,
    ) -> bool:
        """Steer the pet away from (px, py) while strictly obeying current roaming rules."""
        if (
            self.reduced_motion
            or not self.interaction_enabled
            or not self.roaming_enabled
            or not self.pointer_avoid_enabled
        ):
            return False

        ctx = self.ctx
        if ctx.behavior in ("retreat_to_border", "fall_and_lay"):
            return False

        effective_radius = self.pointer_avoid_radius if radius is None else radius
        pet_cx = ctx.x + canvas_size * 0.5
        pet_cy = ctx.y + canvas_size * 0.5
        vx = pet_cx - px
        vy = pet_cy - py
        dist = math.hypot(vx, vy)
        if dist > effective_radius:
            return False

        speed = POINTER_AVOID_SPEED
        border_constrained = (
            self.user_active
            and ctx.active_border_constrained
            and self._has_active_border()
        )
        if border_constrained:
            assert ctx.active_border_left_max_x is not None
            assert ctx.active_border_top_max_y is not None
            left_max_x = ctx.active_border_left_max_x
            top_max_y = ctx.active_border_top_max_y
            in_top = ctx.y <= top_max_y + 1e-6
            in_left = ctx.x <= left_max_x + 1e-6

            if in_top and not in_left:
                # Top 5cm band: scurry horizontally away from cursor along the top edge.
                go_right = vx >= 0.0
                if go_right and ctx.x >= ctx.max_x - 24.0:
                    go_right = False
                dx = speed if go_right else -speed
                dy = 0.0
                if top_max_y > ctx.min_y + 2.0 and abs(vy) > 1.0:
                    dy = math.copysign(min(1.6, speed * 0.2), vy)
                    if (dy < 0.0 and ctx.y <= ctx.min_y + 2.0) or (
                        dy > 0.0 and ctx.y >= top_max_y - 2.0
                    ):
                        dy = 0.0
            elif in_left and not in_top:
                # Left 5cm band: scurry vertically away from cursor along the left edge.
                go_down = vy >= 0.0
                if go_down and ctx.y >= ctx.max_y - 24.0:
                    go_down = False
                dy = speed if go_down else -speed
                dx = 0.0
                if left_max_x > ctx.min_x + 2.0 and abs(vx) > 1.0:
                    dx = math.copysign(min(1.6, speed * 0.2), vx)
                    if (dx < 0.0 and ctx.x <= ctx.min_x + 2.0) or (
                        dx > 0.0 and ctx.x >= left_max_x - 2.0
                    ):
                        dx = 0.0
            else:
                # Top-left overlap: pick whichever border arm increases distance from pointer.
                can_top = ctx.max_x > left_max_x + 1.0
                can_left = ctx.max_y > top_max_y + 1.0
                top_dist = math.hypot((pet_cx + 80.0) - px, pet_cy - py) if can_top else -1.0
                left_dist = math.hypot(pet_cx - px, (pet_cy + 80.0) - py) if can_left else -1.0
                if top_dist >= left_dist:
                    dx, dy = speed, 0.0
                else:
                    dx, dy = 0.0, speed
        else:
            if dist < 1e-3:
                mid_x = (ctx.min_x + ctx.max_x) * 0.5
                mid_y = (ctx.min_y + ctx.max_y) * 0.5
                vx = mid_x - ctx.x
                vy = mid_y - ctx.y
                dist = math.hypot(vx, vy)
                if dist < 1e-3:
                    vx, vy, dist = 1.0, 0.0, 1.0
            ux = vx / dist
            uy = vy / dist
            # Avoid getting pinned flat against outer screen edges.
            if (ctx.x <= ctx.min_x + 8.0 and ux < 0.0) or (
                ctx.x >= ctx.max_x - 8.0 and ux > 0.0
            ):
                ux = -ux * 0.35
                if abs(uy) < 0.35:
                    uy = -1.0 if ctx.y > (ctx.min_y + ctx.max_y) * 0.5 else 1.0
            if (ctx.y <= ctx.min_y + 8.0 and uy < 0.0) or (
                ctx.y >= ctx.max_y - 8.0 and uy > 0.0
            ):
                uy = -uy * 0.35
                if abs(ux) < 0.35:
                    ux = -1.0 if ctx.x > (ctx.min_x + ctx.max_x) * 0.5 else 1.0
            norm = math.hypot(ux, uy) or 1.0
            dx = (ux / norm) * speed
            dy = (uy / norm) * speed

        already_evading = ctx.behavior == "evade_pointer"
        already_reacting = self._pending_evade is not None
        prev_dx, prev_dy = ctx.dx, ctx.dy
        prev_speed = math.hypot(prev_dx, prev_dy)
        new_speed = math.hypot(dx, dy)
        direction_changed = True
        if prev_speed > 1e-6 and new_speed > 1e-6:
            dot = (prev_dx * dx + prev_dy * dy) / (prev_speed * new_speed)
            direction_changed = dot < 0.70

        next_facing_right = (
            True if dx > 0.25 else (False if dx < -0.25 else ctx.facing_right)
        )
        if already_reacting:
            # Let the triggered power/jump/dance finish while tracking reversals for fall detection.
            assert self._pending_evade is not None
            prev_pdx, prev_pdy = self._pending_evade
            prev_pspeed = math.hypot(prev_pdx, prev_pdy)
            self._pending_evade = (dx, dy)
            ctx.facing_right = next_facing_right
            if prev_pspeed > 1e-6 and new_speed > 1e-6:
                pdot = (prev_pdx * dx + prev_pdy * dy) / (prev_pspeed * new_speed)
                if pdot < 0.50:
                    self._last_motion_dir = (dx / new_speed, dy / new_speed)
                    self._record_movement_change()
            return True

        reaction_seq = MOUSE_REACTION_SEQUENCES.get(self.pokemon_name)
        if reaction_seq and ((not already_evading) or direction_changed):
            reaction = reaction_seq[self._reaction_index % len(reaction_seq)]
            self._reaction_index = (self._reaction_index + 1) % len(reaction_seq)
            self._pending_evade = (dx, dy)
            ctx.facing_right = next_facing_right
            if new_speed > 1e-6:
                self._last_motion_dir = (dx / new_speed, dy / new_speed)
            if self._record_movement_change():
                return True
            self._configure_behavior(reaction)
            ctx.facing_right = next_facing_right
            if reaction == "jump":
                if self.pokemon_name in ("mario", "luigi"):
                    ctx.total_ticks = 26
                else:
                    ctx.extra["hops"] = 1.0
                    ctx.total_ticks = MOUSE_REACTION_TICKS.get(reaction, 14)
            else:
                ctx.total_ticks = MOUSE_REACTION_TICKS.get(reaction, 24)
            return True

        ctx.behavior = "evade_pointer"
        ctx.dx = dx
        ctx.dy = dy
        ctx.curve_rate = 0.0
        ctx.emote_kind = None
        ctx.extra = {}
        if self.movement_speed != 1.0:
            ctx.extra["movement_speed"] = self.movement_speed
        ctx.phase_speed = 0.60
        if already_evading:
            ctx.total_ticks = ctx.tick + 20
        else:
            ctx.tick = 0
            ctx.total_ticks = 26
        _update_3d_orientation(ctx, depth_threshold=0.2)
        if not self._check_velocity_change() and not already_evading:
            self._record_movement_change()
        return True

    def _finish_pending_evade(self) -> None:
        """Transition from mouse-triggered power/jump/dance straight into running in the new direction."""
        ctx = self.ctx
        dx, dy = self._pending_evade or (POINTER_AVOID_SPEED, 0.0)
        self._pending_evade = None
        ctx.behavior = "evade_pointer"
        ctx.dx = dx
        ctx.dy = dy
        ctx.curve_rate = 0.0
        ctx.emote_kind = None
        ctx.extra = {}
        if self.movement_speed != 1.0:
            ctx.extra["movement_speed"] = self.movement_speed
        ctx.phase_speed = 0.60
        ctx.tick = 0
        ctx.total_ticks = 24
        _update_3d_orientation(ctx, depth_threshold=0.2)

    def trigger_hover_play(self) -> bool:
        """Immediately trigger a playful hover reaction (respecting cooldown)."""
        if self.reduced_motion or not self.interaction_enabled:
            return False
        if (
            self._pending_evade is not None
            or self.ctx.behavior in ("retreat_to_border", "evade_pointer", "fall_and_lay", "jump_turn")
        ):
            return False
        if self.hover_cooldown_ticks > 0:
            return False
        hover_pool = (
            HOVER_REACTIONS + ("dance",)
            if self.pokemon_name in DANCE_CAPABLE_CHARACTERS
            else HOVER_REACTIONS
        )
        if self.ctx.behavior in hover_pool:
            return False
        candidates = [b for b in hover_pool if b != self.last_behavior]
        chosen = random.choice(candidates or list(hover_pool))
        self._configure_behavior(chosen)
        self.hover_cooldown_ticks = 75  # ~3.75s cooldown before re-triggering
        return True

    def step(self) -> Pose:
        if self.reduced_motion:
            ctx = self.ctx
            return Pose(
                view="front",
                facing_right=ctx.facing_right,
                depth_scale=compute_depth_scale(ctx.y, ctx.min_y, ctx.max_y),
                frame_speed=0.0,
            )
        self._elapsed_ticks += 1
        if (
            self.user_active
            and self._has_active_border()
            and self._pending_evade is None
            and self.ctx.behavior not in ("retreat_to_border", "fall_and_lay", "jump_turn")
            and not self._is_in_active_border()
        ):
            self._start_retreat_to_border()
        if self.hover_cooldown_ticks > 0:
            self.hover_cooldown_ticks -= 1
        prev_behavior = self.ctx.behavior
        handler = ANIMATION_HANDLERS.get(prev_behavior, animate_walk)
        pose, finished = handler(self.ctx)
        if (
            self.pokemon_name in DANCE_CAPABLE_CHARACTERS
            and prev_behavior in ("wiggle_play", "happy_hop")
            and pose.view == "front"
        ):
            pose.view = "dance"
        if prev_behavior not in ("fall_and_lay", "jump_turn") and self._pending_evade is None:
            self._check_velocity_change()
        if finished and self.ctx.behavior == prev_behavior:
            if self._pending_evade is not None:
                self._finish_pending_evade()
            else:
                self.pick_next_behavior()
        return pose


# ---------------------------------------------------------------------------
# Crisp Pixel-Art Emote Drawing (Zero Font/Cairo Dependencies)
# ---------------------------------------------------------------------------


def _scale_rgba(col: Tuple[int, int, int, int], alpha_factor: float) -> Tuple[int, int, int, int]:
    return (col[0], col[1], col[2], max(0, min(255, int(round(col[3] * alpha_factor)))))


def _draw_cartoon_star(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    points: int,
    rotation: float,
    fill: Tuple[int, int, int, int],
    outline: Tuple[int, int, int, int],
    outline_w: float,
    S: int,
    highlight: Optional[Tuple[int, int, int, int]] = None,
) -> None:
    """Draw a smooth outlined 4-point or 5-point cartoon star on a supersampled canvas."""
    verts = []
    total = points * 2
    for idx in range(total):
        ang = rotation + idx * (math.pi / points) - math.pi / 2.0
        rad = outer_r if idx % 2 == 0 else inner_r
        verts.append(((cx + math.cos(ang) * rad) * S, (cy + math.sin(ang) * rad) * S))
    draw.polygon(verts, fill=fill)
    if highlight is not None and inner_r >= 1.5:
        hr = inner_r * 0.58
        draw.ellipse(
            ((cx - hr) * S, (cy - hr) * S, (cx + hr) * S, (cy + hr) * S),
            fill=highlight,
        )
    if outline[3] > 0 and outline_w > 0:
        closed = verts + [verts[0]]
        draw.line(closed, fill=outline, width=max(1, int(round(outline_w * S))), joint="curve")


def _draw_cartoon_z(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    size: float,
    fill: Tuple[int, int, int, int],
    outline: Tuple[int, int, int, int],
    S: int,
) -> None:
    """Draw a bold comic-style outlined 'Z'."""
    pts = [
        (x * S, y * S),
        ((x + size) * S, (y - size * 0.08) * S),
        ((x + size * 0.10) * S, (y + size * 0.95) * S),
        ((x + size * 1.05) * S, (y + size * 0.88) * S),
    ]
    outer_w = max(2, int(round(size * 0.36 * S)))
    inner_w = max(1, int(round(size * 0.20 * S)))
    draw.line(pts, fill=outline, width=outer_w, joint="curve")
    for px, py in pts:
        r = outer_w * 0.48
        draw.ellipse((px - r, py - r, px + r, py + r), fill=outline)
    draw.line(pts, fill=fill, width=inner_w, joint="curve")
    for px, py in pts:
        r = inner_w * 0.48
        draw.ellipse((px - r, py - r, px + r, py + r), fill=fill)


def _draw_cartoon_note(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    scale: float,
    fill: Tuple[int, int, int, int],
    outline: Tuple[int, int, int, int],
    S: int,
    beamed: bool = False,
) -> None:
    """Draw a smooth cel-shaded cartoon musical note (single eighth or double beamed)."""
    ink_w = max(1, int(round(1.3 * scale * S)))
    stem_w = max(1, int(round(2.1 * scale * S)))
    head_rx = 3.4 * scale
    head_ry = 2.5 * scale

    def _head(hx: float, hy: float) -> None:
        # Slightly tilted cartoon oval note head
        pts = []
        tilt = -0.35
        ct, st = math.cos(tilt), math.sin(tilt)
        for i in range(18):
            a = i * (math.tau / 18.0)
            lx = math.cos(a) * head_rx
            ly = math.sin(a) * head_ry
            px = hx + lx * ct - ly * st
            py = hy + lx * st + ly * ct
            pts.append((px * S, py * S))
        draw.polygon(pts, fill=fill)
        draw.line(pts + [pts[0]], fill=outline, width=ink_w, joint="curve")
        # Glossy white catchlight dot
        gx = (hx - head_rx * 0.28) * S
        gy = (hy - head_ry * 0.26) * S
        gr = max(1.0, 0.85 * scale * S)
        draw.ellipse((gx - gr, gy - gr, gx + gr, gy + gr), fill=(255, 255, 255, min(230, fill[3])))

    if beamed:
        h1x, h1y = x, y + 8.0 * scale
        h2x, h2y = x + 8.5 * scale, y + 6.4 * scale
        s1_top = ((h1x + head_rx * 0.78) * S, (y - 1.0 * scale) * S)
        s1_bot = ((h1x + head_rx * 0.78) * S, (h1y - 0.5 * scale) * S)
        s2_top = ((h2x + head_rx * 0.78) * S, (y - 2.6 * scale) * S)
        s2_bot = ((h2x + head_rx * 0.78) * S, (h2y - 0.5 * scale) * S)
        # Outlined stems & slanted top beam
        beam = [
            (s1_top[0] - 0.6 * S, s1_top[1] - 0.6 * S),
            (s2_top[0] + 0.6 * S, s2_top[1] - 0.6 * S),
            (s2_top[0] + 0.6 * S, s2_top[1] + 2.6 * scale * S),
            (s1_top[0] - 0.6 * S, s1_top[1] + 2.6 * scale * S),
        ]
        draw.line([s1_bot, s1_top], fill=outline, width=stem_w + ink_w * 2)
        draw.line([s2_bot, s2_top], fill=outline, width=stem_w + ink_w * 2)
        draw.polygon(beam, fill=fill)
        draw.line(beam + [beam[0]], fill=outline, width=ink_w, joint="curve")
        draw.line([s1_bot, s1_top], fill=fill, width=stem_w)
        draw.line([s2_bot, s2_top], fill=fill, width=stem_w)
        _head(h1x, h1y)
        _head(h2x, h2y)
    else:
        hx, hy = x, y + 8.0 * scale
        sx = hx + head_rx * 0.78
        s_top = (sx * S, (y - 1.6 * scale) * S)
        s_bot = (sx * S, (hy - 0.5 * scale) * S)
        flag_pts = [
            (sx * S, (y - 1.6 * scale) * S),
            ((sx + 5.0 * scale) * S, (y + 0.6 * scale) * S),
            ((sx + 5.8 * scale) * S, (y + 4.4 * scale) * S),
            ((sx + 3.2 * scale) * S, (y + 2.2 * scale) * S),
            (sx * S, (y + 1.4 * scale) * S),
        ]
        draw.line([s_bot, s_top], fill=outline, width=stem_w + ink_w * 2)
        draw.polygon(flag_pts, fill=fill)
        draw.line(flag_pts + [flag_pts[0]], fill=outline, width=ink_w, joint="curve")
        draw.line([s_bot, s_top], fill=fill, width=stem_w)
        _head(hx, hy)


def _draw_cartoon_teardrop(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    angle: float,
    fill: Tuple[int, int, int, int],
    outline: Tuple[int, int, int, int],
    S: int,
) -> None:
    """Draw a pointed glossy anime teardrop oriented along `angle` (0 = pointing up)."""
    pts = []
    ca, sa = math.cos(angle), math.sin(angle)
    for i in range(24):
        t = i * (math.tau / 24.0)
        # Smooth teardrop curve: pointed at top (-ry), plump at bottom (+ry)
        lx = math.sin(t) * (0.55 + 0.45 * math.sin(t * 0.5)) * rx * 1.25
        # Use standard teardrop parameterization: x = sin(t)*(1-cos(t))/2, y = -cos(t)
        lx = math.sin(t) * ((1.0 - math.cos(t)) * 0.62) * rx
        ly = -math.cos(t) * ry
        px = cx + lx * ca - ly * sa
        py = cy + lx * sa + ly * ca
        pts.append((px * S, py * S))
    draw.polygon(pts, fill=fill)
    draw.line(pts + [pts[0]], fill=outline, width=max(1, int(round(1.1 * S))), joint="curve")
    # Glossy white catchlight on the plump lower belly
    gx = cx + (-rx * 0.25) * ca - (ry * 0.25) * sa
    gy = cy + (-rx * 0.25) * sa + (ry * 0.25) * ca
    gr = max(1.0, min(rx, ry) * 0.28 * S)
    draw.ellipse((gx * S - gr, gy * S - gr, gx * S + gr, gy * S + gr), fill=(248, 254, 255, min(245, fill[3])))


def _draw_cartoon_heart(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    fill: Tuple[int, int, int, int],
    hi_fill: Tuple[int, int, int, int],
    outline: Tuple[int, int, int, int],
    S: int,
) -> None:
    """Draw a smooth glossy cartoon heart."""
    pts = []
    for i in range(32):
        t = i * (math.tau / 32.0)
        hx = 16.0 * (math.sin(t) ** 3)
        hy = -(13.0 * math.cos(t) - 5.0 * math.cos(2 * t) - 2.0 * math.cos(3 * t) - math.cos(4 * t))
        pts.append(((cx + hx * (size / 16.0)) * S, (cy + hy * (size / 16.0)) * S))
    draw.polygon(pts, fill=fill)
    # Glossy top-left shine dot
    draw.ellipse(
        (
            (cx - size * 0.52) * S,
            (cy - size * 0.48) * S,
            (cx - size * 0.18) * S,
            (cy - size * 0.18) * S,
        ),
        fill=hi_fill,
    )
    draw.line(pts + [pts[0]], fill=outline, width=max(1, int(round(1.4 * S))), joint="curve")


def _draw_tapered_ribbon(
    draw: ImageDraw.ImageDraw,
    spine: list,
    max_half_w: float,
    fill: Tuple[int, int, int, int],
    S: int,
) -> None:
    """Draw a smooth tapered anime crescent/slash polygon along a polyline spine."""
    if len(spine) < 2:
        return
    left_pts = []
    right_pts = []
    n = len(spine)
    for i, (px, py) in enumerate(spine):
        frac = i / max(1, n - 1)
        # Taper smoothly to razor points at both ends
        hw = max_half_w * math.sin(frac * math.pi)
        if i == 0:
            tx, ty = spine[1][0] - px, spine[1][1] - py
        elif i == n - 1:
            tx, ty = px - spine[i - 1][0], py - spine[i - 1][1]
        else:
            tx, ty = spine[i + 1][0] - spine[i - 1][0], spine[i + 1][1] - spine[i - 1][1]
        mag = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / mag, tx / mag
        left_pts.append(((px + nx * hw) * S, (py + ny * hw) * S))
        right_pts.append(((px - nx * hw) * S, (py - ny * hw) * S))
    poly = left_pts + list(reversed(right_pts))
    draw.polygon(poly, fill=fill)


def _draw_cartoon_brick_mushroom(
    overlay: Image.Image,
    draw: ImageDraw.ImageDraw,
    w: int,
    h: int,
    p: float,
    is_1up: bool,
    S: int,
) -> None:
    """Draw a smooth cel-shaded cartoon ? Question Block bumped from below -> Mushroom pops out!"""
    hit_t = 0.35
    was_hit = p >= hit_t
    bump_y = 0.0
    squash_x = 0.0
    if hit_t <= p <= 0.56:
        bp = (p - hit_t) / (0.56 - hit_t)
        bump_wave = math.sin(bp * math.pi)
        bump_y = -bump_wave * 7.5
        squash_x = bump_wave * 1.4

    bw = 25.0 + squash_x * 2.0
    bh = 24.0 - squash_x * 0.9
    bx = w * 0.5 - bw * 0.5
    by = 20.5 + bump_y
    block_top_px = int(round(by * S))

    # 1. Draw the Cartoon Mushroom on a cropped layer clipped cleanly at the block top edge!
    if p >= 0.40:
        mp = min(1.0, (p - 0.40) / 0.36)
        hop_out = (
            math.sin(min(1.0, max(0.0, (p - 0.76) / 0.24)) * math.pi) * 3.4
            if p > 0.76
            else 0.0
        )
        # Subtle cartoon bounce stretch as the mushroom pops out
        pop_scale_x = 1.0 + (math.sin(mp * math.pi) * 0.06 if mp < 1.0 else 0.0)
        mx = w * 0.5
        my = max(1.0, by + 2.5 - mp * 19.0 - hop_out)

        m_layer = Image.new("RGBA", overlay.size, (0, 0, 0, 0))
        mdraw = ImageDraw.Draw(m_layer, "RGBA")
        ink = (34, 22, 18, 255)
        ink_w = max(2, int(round(1.55 * S)))

        # Colors: Red Super Mushroom (Mario) vs Emerald 1-Up Mushroom (Luigi)
        if not is_1up:
            cap_base = (238, 42, 42, 255)
            cap_shade = (186, 20, 28, 255)
            cap_hi = (255, 118, 108, 185)
        else:
            cap_base = (44, 202, 68, 255)
            cap_shade = (22, 148, 44, 255)
            cap_hi = (140, 245, 145, 185)
        stem_base = (255, 232, 194, 255)
        stem_shade = (238, 196, 148, 255)

        # Plump rounded cartoon stem
        st_rx = 6.2 * pop_scale_x
        st_top = my + 8.5
        st_bot = my + 18.0
        mdraw.rounded_rectangle(
            ((mx - st_rx) * S, st_top * S, (mx + st_rx) * S, st_bot * S),
            radius=int(round(3.8 * S)),
            fill=stem_base,
        )
        # Warm shadow band along stem top (cast by cap overhang) & bottom right
        mdraw.rectangle(
            ((mx - st_rx + 0.8) * S, st_top * S, (mx + st_rx - 0.8) * S, (st_top + 2.5) * S),
            fill=stem_shade,
        )
        mdraw.rounded_rectangle(
            ((mx - st_rx) * S, st_top * S, (mx + st_rx) * S, st_bot * S),
            radius=int(round(3.8 * S)),
            outline=ink,
            width=ink_w,
        )
        # Cute rosy cartoon cheeks + expressive vertical oval eyes with white catchlights
        for side in (-1, 1):
            cx_cheek = mx + side * 3.8
            cy_cheek = my + 14.5
            mdraw.ellipse(
                ((cx_cheek - 1.3) * S, (cy_cheek - 0.8) * S, (cx_cheek + 1.3) * S, (cy_cheek + 0.8) * S),
                fill=(255, 152, 152, 175),
            )
            ex = mx + side * 2.1
            ey = my + 13.0
            mdraw.ellipse(
                ((ex - 1.05) * S, (ey - 1.95) * S, (ex + 1.05) * S, (ey + 1.95) * S),
                fill=ink,
            )
            mdraw.ellipse(
                ((ex - 0.55) * S, (ey - 1.35) * S, (ex + 0.25) * S, (ey - 0.35) * S),
                fill=(255, 255, 255, 245),
            )

        # Plump cel-shaded Mushroom dome cap
        cap_rx = 10.6 * pop_scale_x
        cap_top = my
        cap_bot = my + 12.2
        # Build smooth dome silhouette (wide rounded dome + slightly flatter tucked underside)
        cap_pts = []
        for i in range(28):
            a = i * (math.tau / 28.0)
            ca, sa = math.cos(a), math.sin(a)
            if sa < 0:
                px = mx + ca * cap_rx
                py = my + 7.2 + sa * 7.2
            else:
                px = mx + ca * (cap_rx * 0.96)
                py = my + 7.2 + sa * 4.4
            cap_pts.append((px * S, py * S))
        mdraw.polygon(cap_pts, fill=cap_base)
        # Cel-shaded darker lower rim crescent
        mdraw.chord(
            ((mx - cap_rx * 0.96) * S, (my + 2.5) * S, (mx + cap_rx * 0.96) * S, (my + 11.6) * S),
            start=14,
            end=166,
            fill=cap_shade,
        )
        # Soft warm highlight dome crescent at top-left
        mdraw.ellipse(
            ((mx - cap_rx * 0.72) * S, (cap_top + 1.0) * S, (mx + cap_rx * 0.38) * S, (cap_top + 6.4) * S),
            fill=cap_hi,
        )
        # Classic plump white cartoon spots (center + curved left/right spots)
        mdraw.ellipse(
            ((mx - 3.6) * S, (cap_top + 1.8) * S, (mx + 3.6) * S, (cap_top + 8.0) * S),
            fill=(255, 255, 255, 255),
        )
        mdraw.ellipse(
            ((mx - cap_rx + 0.8) * S, (cap_top + 4.4) * S, (mx - cap_rx + 5.2) * S, (cap_top + 9.4) * S),
            fill=(255, 255, 255, 255),
        )
        mdraw.ellipse(
            ((mx + cap_rx - 5.2) * S, (cap_top + 4.4) * S, (mx + cap_rx - 0.8) * S, (cap_top + 9.4) * S),
            fill=(255, 255, 255, 255),
        )
        # Glossy white curved specular shine on upper-left cap
        mdraw.ellipse(
            ((mx - 6.8) * S, (cap_top + 1.6) * S, (mx - 3.6) * S, (cap_top + 3.6) * S),
            fill=(255, 255, 255, 220),
        )
        # Crisp dark cartoon outline around cap
        mdraw.line(cap_pts + [cap_pts[0]], fill=ink, width=ink_w, joint="curve")

        # Clip everything below block_top_px so mushroom emerges seamlessly out of the brick!
        if block_top_px < overlay.height:
            clear_box = (0, max(0, block_top_px + int(1.0 * S)), overlay.width, overlay.height)
            mdraw.rectangle(clear_box, fill=(0, 0, 0, 0))
        overlay.alpha_composite(m_layer)

        # Twinkling celebration sparkles once mushroom has mostly emerged
        if p >= 0.62:
            sp = (p - 0.62) / 0.38
            s_alpha = int(255 * math.sin(min(1.0, sp) * math.pi))
            if s_alpha > 15:
                for sx, sy, sr in ((mx - 13.5, my + 3.0, 3.6), (mx + 14.0, my + 5.5, 3.2)):
                    _draw_cartoon_star(
                        draw,
                        sx,
                        sy,
                        sr,
                        sr * 0.35,
                        4,
                        sp * 0.8,
                        (255, 246, 130, s_alpha),
                        (180, 115, 20, s_alpha),
                        0.9,
                        S,
                        highlight=(255, 255, 240, s_alpha),
                    )

    # 2. Draw the Cartoon ? Question Block (cel-shaded rounded block)
    ink = (42, 24, 14, 255)
    ink_w = max(2, int(round(1.8 * S)))
    rad = int(round(4.0 * S))
    x0, y0 = bx * S, by * S
    x1, y1 = (bx + bw) * S, (by + bh) * S

    # Soft cartoon drop shadow behind block
    draw.rounded_rectangle(
        (x0 + 1.2 * S, y0 + 2.0 * S, x1 + 1.2 * S, y1 + 2.0 * S),
        radius=rad,
        fill=(20, 14, 10, 62),
    )

    if not was_hit:
        base_col = (252, 192, 34, 255)
        hi_col = (255, 232, 118, 255)
        sh_col = (212, 130, 18, 255)
        rivet_col = (146, 82, 14, 255)
    else:
        base_col = (182, 118, 64, 255)
        hi_col = (218, 162, 108, 255)
        sh_col = (132, 78, 38, 255)
        rivet_col = (94, 52, 24, 255)

    # Base rounded block
    draw.rounded_rectangle((x0, y0, x1, y1), radius=rad, fill=base_col)
    # Bottom & right cel-shaded shadow band
    draw.rounded_rectangle(
        (x0 + 2.2 * S, y0 + (bh - 5.2) * S, x1 - 1.2 * S, y1 - 1.0 * S),
        radius=max(1, int(round(2.0 * S))),
        fill=sh_col,
    )
    draw.rounded_rectangle(
        (x0 + (bw - 4.4) * S, y0 + 2.2 * S, x1 - 1.0 * S, y1 - 1.2 * S),
        radius=max(1, int(round(2.0 * S))),
        fill=sh_col,
    )
    # Top & left glossy cel-shaded highlight band
    draw.rounded_rectangle(
        (x0 + 1.6 * S, y0 + 1.4 * S, x1 - 3.6 * S, y0 + 4.4 * S),
        radius=max(1, int(round(1.6 * S))),
        fill=hi_col,
    )
    draw.rounded_rectangle(
        (x0 + 1.4 * S, y0 + 1.6 * S, x0 + 4.0 * S, y1 - 3.6 * S),
        radius=max(1, int(round(1.6 * S))),
        fill=hi_col,
    )
    # Crisp dark cartoon outline
    draw.rounded_rectangle((x0, y0, x1, y1), radius=rad, outline=ink, width=ink_w)

    # 4 smooth shaded corner rivets
    inset = 4.2
    for rx, ry in (
        (bx + inset, by + inset),
        (bx + bw - inset, by + inset),
        (bx + inset, by + bh - inset),
        (bx + bw - inset, by + bh - inset),
    ):
        rr = 1.35 * S
        draw.ellipse((rx * S - rr, ry * S - rr, rx * S + rr, ry * S + rr), fill=rivet_col, outline=ink, width=max(1, int(0.6 * S)))
        draw.ellipse((rx * S - rr * 0.55, ry * S - rr * 0.55, rx * S, ry * S), fill=(255, 244, 195, 210))

    if not was_hit:
        # Smooth rounded cartoon '?' mark (curved hook + stem + round dot, with warm drop shadow!)
        cx_q = bx + bw * 0.5
        cy_q = by + bh * 0.45
        hook_pts = []
        # Smooth circular arc from 205 deg clockwise around top to 40 deg, then curving inward to stem
        for deg in range(205, 396, 15):
            a = math.radians(deg)
            hook_pts.append((cx_q + math.cos(a) * 3.8, cy_q - 2.3 + math.sin(a) * 3.5))
        hook_pts.extend([
            (cx_q + 1.6, cy_q + 0.8),
            (cx_q + 0.1, cy_q + 2.2),
            (cx_q + 0.1, cy_q + 3.6),
        ])
        for ox, oy, col, w_mul in (
            (1.0, 1.1, (118, 62, 12, 235), 1.28),
            (0.0, 0.0, ink, 1.25),
            (0.0, 0.0, (255, 253, 240, 255), 0.78),
        ):
            s_pts = [((px + ox) * S, (py + oy) * S) for px, py in hook_pts]
            lw = max(2, int(round(3.0 * w_mul * S)))
            draw.line(s_pts, fill=col, width=lw, joint="curve")
            cap_r = lw * 0.48
            for ep in (s_pts[0], s_pts[-1]):
                draw.ellipse((ep[0] - cap_r, ep[1] - cap_r, ep[0] + cap_r, ep[1] + cap_r), fill=col)
            # Round '?' dot
            dot_x = (cx_q + 0.1 + ox) * S
            dot_y = (cy_q + 7.2 + oy) * S
            dot_r = 1.65 * w_mul * S
            draw.ellipse((dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r), fill=col)
    elif hit_t <= p <= 0.60:
        # Cartoon bonk impact: starbursts + golden radial action lines!
        ip = (p - hit_t) / (0.60 - hit_t)
        fade = 1.0 - max(0.0, (ip - 0.55) / 0.45)
        alpha = int(255 * fade)
        if alpha > 12:
            burst_cx = bx + bw * 0.5
            burst_cy = by + bh * 0.5
            for deg in (-155, -25, -90, 200, 340):
                a = math.radians(deg)
                r0 = 15.5 + ip * 4.0
                r1 = 20.5 + ip * 8.0
                p0 = ((burst_cx + math.cos(a) * r0) * S, (burst_cy + math.sin(a) * r0) * S)
                p1 = ((burst_cx + math.cos(a) * r1) * S, (burst_cy + math.sin(a) * r1) * S)
                draw.line([p0, p1], fill=(255, 230, 96, alpha), width=max(2, int(round(2.0 * S))))
            for sx, sy, sr in (
                (bx - 6.5 - ip * 3.0, by + 11.0, 4.4),
                (bx + bw + 6.5 + ip * 3.0, by + 9.0, 4.0),
                (bx + bw * 0.5, by - 7.0 - ip * 3.5, 4.6),
            ):
                _draw_cartoon_star(
                    draw,
                    sx,
                    sy,
                    sr,
                    sr * 0.36,
                    4,
                    ip * 1.1,
                    (255, 238, 92, alpha),
                    (178, 96, 16, alpha),
                    1.0,
                    S,
                    highlight=(255, 255, 242, alpha),
                )


def draw_pixel_emote(
    canvas: Image.Image,
    emote: Optional[str],
    progress: float,
    facing_right: bool = True,
) -> None:
    """Draw smooth, cel-shaded 4x-supersampled cartoon reaction & power animations onto an RGBA canvas."""
    if not emote:
        return

    out_w, out_h = canvas.size
    # Render cartoon effects in a canonical 128x128 virtual coordinate space at 4x supersampling,
    # then LANCZOS-resample cleanly to the target canvas size (e.g. 128, 154, 156, 178).
    w, h = 128, 128
    p = min(1.0, max(0.0, progress))
    # Smooth fade-in then fade-out for ambient emotes; full vivid presence for powers & brick hits
    if emote in (
        "dizzy",
        "repulsor",
        "shield_throw",
        "mjolnir_thunder",
        "hulk_smash",
        "web_shot",
        "widow_bite",
        "arrow_volley",
        "eldritch_magic",
        "vibranium_slash",
        "chaos_magic",
        "brick_mushroom",
        "brick_1up",
    ):
        alpha = 255
    elif p < 0.18:
        alpha = int(255 * (p / 0.18))
    elif p > 0.78:
        alpha = int(255 * max(0.0, (1.0 - p) / 0.22))
    else:
        alpha = 255
    if alpha <= 5:
        return

    S = 4
    overlay = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")
    af = alpha / 255.0

    if emote == "heart":
        cx = w * 0.75 + math.sin(p * math.tau) * 3.5
        cy = 24.0 - p * 14.0
        _draw_cartoon_heart(
            draw,
            cx,
            cy,
            7.2,
            (255, 76, 128, alpha),
            (255, 196, 218, int(alpha * 0.9)),
            (132, 22, 62, alpha),
            S,
        )

    elif emote == "sparkle":
        stars = (
            (w * 0.75, 20.0 - p * 10.0, 6.2, (255, 228, 74, alpha), (176, 108, 16, alpha)),
            (w * 0.23, 25.0 - p * 12.0, 4.8, (118, 228, 255, alpha), (28, 102, 162, alpha)),
        )
        for sx, sy, sr, col, out in stars:
            _draw_cartoon_star(
                draw,
                sx,
                sy,
                sr,
                sr * 0.34,
                4,
                p * 1.2,
                col,
                out,
                1.0,
                S,
                highlight=(255, 255, 245, alpha),
            )

    elif emote == "note":
        nx = w * 0.72 + math.sin(p * math.tau) * 4.0
        ny = 20.0 - p * 13.0
        _draw_cartoon_note(
            draw,
            nx,
            ny,
            1.15,
            (92, 212, 255, alpha),
            (24, 78, 138, alpha),
            S,
            beamed=False,
        )

    elif emote == "zzz":
        zx = w * 0.67 + p * 9.0
        zy = 25.0 - p * 16.0
        _draw_cartoon_z(
            draw,
            zx,
            zy,
            8.5,
            (176, 226, 255, alpha),
            (36, 72, 132, alpha),
            S,
        )

    elif emote == "dust":
        dx = w * (0.22 if facing_right else 0.76) + (-p * 9.0 if facing_right else p * 9.0)
        dy = h * 0.81 - p * 5.5
        r = max(1.8, 5.2 - p * 2.5)
        col = (242, 238, 232, int(alpha * 0.78))
        out = (165, 156, 146, int(alpha * 0.62))
        for ox, oy, mul in ((-r * 0.6, r * 0.15, 0.72), (r * 0.55, r * 0.2, 0.68), (0.0, -r * 0.12, 0.95)):
            rr = r * mul
            draw.ellipse(
                ((dx + ox - rr) * S, (dy + oy - rr) * S, (dx + ox + rr) * S, (dy + oy + rr) * S),
                fill=col,
                outline=out,
                width=max(1, int(0.8 * S)),
            )

    elif emote == "dizzy":
        cx = w * 0.5
        cy = h * 0.24
        # Soft cartoon swirl ellipse path
        draw.ellipse(
            ((cx - 21.0) * S, (cy - 6.5) * S, (cx + 21.0) * S, (cy + 6.5) * S),
            outline=(255, 245, 195, 115),
            width=max(2, int(1.3 * S)),
        )
        star_specs = (
            ((255, 228, 66, 255), (172, 98, 12, 255), 5.6),
            ((128, 228, 255, 255), (28, 96, 158, 255), 5.0),
            ((255, 154, 212, 255), (156, 38, 102, 255), 4.8),
        )
        for idx, (col, out, sr) in enumerate(star_specs):
            angle = p * math.tau + idx * (math.tau / 3.0)
            sx = cx + math.cos(angle) * 20.0
            sy = cy + math.sin(angle) * 6.2
            depth_mul = 0.82 + 0.28 * ((math.sin(angle) + 1.0) * 0.5)
            _draw_cartoon_star(
                draw,
                sx,
                sy,
                sr * depth_mul,
                sr * 0.46 * depth_mul,
                5,
                angle * 0.7,
                col,
                out,
                1.0,
                S,
                highlight=(255, 255, 240, 235),
            )

    elif emote == "repulsor":
        # Glowing cyan-white Iron Man repulsor beam + pulsing arc reactor ring
        direction = 1.0 if facing_right else -1.0
        ox = w * (0.64 if facing_right else 0.36)
        oy = h * 0.54
        ring_r = 7.0 + math.sin(p * math.tau * 3.0) * 2.5
        draw.ellipse(
            ((ox - ring_r) * S, (oy - ring_r) * S, (ox + ring_r) * S, (oy + ring_r) * S),
            outline=(118, 242, 255, 220),
            width=max(2, int(2.2 * S)),
        )
        if p >= 0.16:
            bp = (p - 0.16) / 0.84
            beam_len = min(48.0, bp * 76.0)
            pts = [(ox, oy), (ox + direction * beam_len * 0.5, oy), (ox + direction * beam_len, oy)]
            _draw_tapered_ribbon(draw, pts, 7.2, (56, 198, 255, 110), S)
            _draw_tapered_ribbon(draw, pts, 4.4, (118, 242, 255, 235), S)
            _draw_tapered_ribbon(draw, pts, 2.0, (242, 255, 255, 255), S)
            tx = ox + direction * beam_len
            _draw_cartoon_star(
                draw, tx, oy, 7.5, 2.6, 4, p * 4.0,
                (172, 248, 255, 250), (42, 168, 238, 235), 0.9, S,
                highlight=(255, 255, 255, 255),
            )

    elif emote == "shield_throw":
        # Captain America's spinning red-white-blue vibranium shield flying in an arc
        if p >= 0.12:
            sp = (p - 0.12) / 0.88
            direction = 1.0 if facing_right else -1.0
            out_arc = math.sin(sp * math.pi)
            sx = w * (0.56 if facing_right else 0.44) + direction * out_arc * 44.0
            sy = h * 0.48 - math.sin(sp * math.tau) * 8.5
            # Motion blur streak trail
            trail = [
                (sx - direction * 18.0 * (1.0 - sp * 0.5), sy + 2.0),
                (sx - direction * 8.0, sy),
                (sx, sy),
            ]
            _draw_tapered_ribbon(draw, trail, 3.8, (118, 206, 255, 160), S)
            # Shield concentric circles
            for rad, col, out_col in (
                (10.5, (218, 36, 44, 255), (120, 16, 24, 255)),
                (7.6, (245, 248, 255, 255), None),
                (4.8, (34, 88, 186, 255), None),
            ):
                draw.ellipse(
                    ((sx - rad) * S, (sy - rad) * S, (sx + rad) * S, (sy + rad) * S),
                    fill=col,
                    outline=out_col,
                    width=max(2, int(1.3 * S)) if out_col else 0,
                )
            _draw_cartoon_star(
                draw, sx, sy, 3.6, 1.5, 5, sp * math.tau * 3.0,
                (250, 252, 255, 255), (28, 66, 146, 220), 0.6, S,
            )

    elif emote == "mjolnir_thunder":
        # Thor's spinning Mjolnir & crackling Asgardian blue/white lightning bolts
        flicker = int(p * 18) % 2
        glow_col = (56, 178, 255, 110)
        edge_col = (28, 128, 242, 240)
        body_col = (146, 236, 255, 255)
        core_col = (248, 255, 255, 255)
        bolts = (
            [(22, 10), (35, 30), (24, 46), (38, 66), (26, 86)] if flicker == 0
            else [(28, 10), (17, 32), (32, 48), (20, 68), (34, 88)],
            [(106, 10), (92, 32), (104, 48), (88, 68), (100, 88)] if flicker == 0
            else [(98, 10), (110, 34), (94, 50), (106, 70), (92, 88)],
        )
        for pts in bolts:
            _draw_tapered_ribbon(draw, pts, 5.4, glow_col, S)
            _draw_tapered_ribbon(draw, pts, 3.0, edge_col, S)
            _draw_tapered_ribbon(draw, pts, 1.8, body_col, S)
            _draw_tapered_ribbon(draw, pts, 0.85, core_col, S)
        # Orbiting Mjolnir strike emblem overhead
        direction = 1.0 if facing_right else -1.0
        mx = w * 0.5 + direction * math.sin(p * math.pi) * 26.0
        my = 22.0 + math.cos(p * math.pi * 2.0) * 6.0
        # Handle + silver hammer head
        draw.line(
            [((mx - direction * 7.0) * S, (my + 7.0) * S), (mx * S, my * S)],
            fill=(136, 82, 38, 255),
            width=max(2, int(2.6 * S)),
        )
        draw.rectangle(
            ((mx - 7.5) * S, (my - 5.0) * S, (mx + 7.5) * S, (my + 4.5) * S),
            fill=(196, 208, 226, 255),
            outline=(58, 70, 92, 255),
            width=max(2, int(1.3 * S)),
        )

    elif emote == "hulk_smash":
        # Hulk seismic emerald shockwave rings + jagged ground cracks & flying rubble
        cx = w * 0.5
        cy = h * 0.84
        if p >= 0.35:
            sp = (p - 0.35) / 0.65
            for ring in range(2):
                rp = (sp * 1.4 + ring * 0.35) % 1.0
                rx = 16.0 + rp * 38.0
                ry = 5.5 + rp * 11.0
                ra = int(245 * (1.0 - rp))
                if ra > 12:
                    box = ((cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S)
                    draw.ellipse(box, outline=(86, 232, 76, int(ra * 0.55)), width=max(3, int(4.4 * S)))
                    draw.ellipse(box, outline=(192, 255, 168, ra), width=max(2, int(2.0 * S)))
            # Jagged ground fissure lines + flying emerald-lit rock chunks
            for side in (-1.0, 1.0):
                crack = [
                    (cx + side * 6.0, cy),
                    (cx + side * 18.0, cy - 3.0),
                    (cx + side * 28.0, cy + 2.0),
                    (cx + side * 42.0, cy - 2.0),
                ]
                _draw_tapered_ribbon(draw, crack, 2.4, (44, 152, 46, 235), S)
                _draw_tapered_ribbon(draw, crack, 1.1, (204, 255, 176, 245), S)
                for idx in range(3):
                    rx_p = cx + side * (12.0 + sp * (24.0 + idx * 8.0))
                    ry_p = cy - math.sin(min(1.0, sp * 1.2) * math.pi) * (20.0 + idx * 7.0)
                    rr = 3.2 - idx * 0.5
                    draw.rectangle(
                        ((rx_p - rr) * S, (ry_p - rr) * S, (rx_p + rr) * S, (ry_p + rr) * S),
                        fill=(108, 122, 106, 245),
                        outline=(40, 56, 40, 245),
                        width=max(1, int(1.0 * S)),
                    )

    elif emote == "web_shot":
        # Crisp white Spider-Man web strands shooting out + web burst fan
        if p >= 0.16:
            wp = (p - 0.16) / 0.84
            direction = 1.0 if facing_right else -1.0
            ox = w * (0.62 if facing_right else 0.38)
            oy = h * 0.52
            web_len = min(48.0, wp * 72.0)
            tx = ox + direction * web_len
            ty = oy - web_len * 0.28
            # Main web strand with subtle sine wiggle
            pts = []
            for i in range(9):
                u = i / 8.0
                wx = ox + (tx - ox) * u
                wy = oy + (ty - oy) * u + math.sin(u * math.tau * 2.0 - p * 12.0) * 1.4
                pts.append((wx, wy))
            spts = [(x * S, y * S) for x, y in pts]
            draw.line(spts, fill=(138, 166, 198, 225), width=max(2, int(3.6 * S)), joint="curve")
            draw.line(spts, fill=(250, 252, 255, 255), width=max(2, int(2.0 * S)), joint="curve")
            # Mini spider-web burst at target end
            if wp > 0.25:
                r_web = 11.0 * min(1.0, (wp - 0.25) / 0.45)
                spokes = []
                for k in range(6):
                    ang = k * (math.tau / 6.0) + 0.2
                    spokes.append((tx + math.cos(ang) * r_web, ty + math.sin(ang) * r_web))
                    draw.line(
                        [(tx * S, ty * S), (spokes[-1][0] * S, spokes[-1][1] * S)],
                        fill=(248, 252, 255, 245),
                        width=max(1, int(1.4 * S)),
                    )
                for ring_mul in (0.48, 0.85):
                    ring_pts = [
                        ((tx + (sx - tx) * ring_mul) * S, (ty + (sy - ty) * ring_mul) * S)
                        for sx, sy in spokes
                    ]
                    draw.line(
                        ring_pts + [ring_pts[0]],
                        fill=(230, 242, 255, 230),
                        width=max(1, int(1.2 * S)),
                    )

    elif emote == "widow_bite":
        # Twin electric-cyan Widow's Bite energy darts & crackling arcs
        direction = 1.0 if facing_right else -1.0
        ox = w * (0.60 if facing_right else 0.40)
        for idx, y_off in enumerate((-8.0, 6.0)):
            dp = (p * 1.45 - idx * 0.14)
            if dp <= 0.0 or dp > 1.0:
                continue
            dx_b = ox + direction * dp * 46.0
            dy_b = h * 0.50 + y_off + math.sin(dp * 18.0 + idx) * 2.2
            trail = [
                (dx_b - direction * 16.0, dy_b),
                (dx_b - direction * 7.0, dy_b + math.sin(p * 30.0) * 2.0),
                (dx_b, dy_b),
            ]
            _draw_tapered_ribbon(draw, trail, 4.0, (36, 186, 255, 160), S)
            _draw_tapered_ribbon(draw, trail, 2.0, (182, 250, 255, 255), S)
            _draw_cartoon_star(
                draw, dx_b, dy_b, 4.6, 1.5, 4, p * 6.0 + idx,
                (146, 244, 255, 255), (28, 128, 218, 240), 0.75, S,
                highlight=(255, 255, 255, 255),
            )

    elif emote == "arrow_volley":
        # Sleek purple-fletched Hawkeye arrows streaking forward with wind trails
        if p >= 0.20:
            ap = (p - 0.20) / 0.80
            direction = 1.0 if facing_right else -1.0
            ox = w * (0.58 if facing_right else 0.42)
            oy = h * 0.48
            for idx, y_off in enumerate((-7.0, 0.0, 7.0)):
                lp = (ap * 1.35 - idx * 0.12)
                if lp <= 0.0 or lp > 1.0:
                    continue
                ax = ox + direction * lp * 48.0
                ay = oy + y_off
                tail_x = ax - direction * 18.0
                # Wind trail
                _draw_tapered_ribbon(
                    draw, [(tail_x - direction * 10.0, ay), (tail_x, ay)], 2.2, (196, 120, 255, 150), S
                )
                # Shaft
                draw.line(
                    [(tail_x * S, ay * S), (ax * S, ay * S)],
                    fill=(46, 36, 62, 255),
                    width=max(2, int(2.0 * S)),
                )
                # Purple fletching feathers
                draw.polygon(
                    [
                        (tail_x * S, ay * S),
                        ((tail_x - direction * 4.0) * S, (ay - 3.2) * S),
                        ((tail_x + direction * 2.0) * S, (ay - 0.5) * S),
                    ],
                    fill=(176, 72, 242, 255),
                )
                # Glowing silver/violet arrowhead
                tip = [
                    ((ax + direction * 5.2) * S, ay * S),
                    ((ax - direction * 1.5) * S, (ay - 2.8) * S),
                    ((ax - direction * 1.5) * S, (ay + 2.8) * S),
                ]
                draw.polygon(tip, fill=(226, 234, 248, 255))

    elif emote == "eldritch_magic":
        # Doctor Strange spinning golden-orange Tao Mandala magic circles
        direction = 1.0 if facing_right else -1.0
        mx = w * (0.68 if facing_right else 0.32)
        my = h * 0.48
        rad = 15.0 + math.sin(p * math.pi) * 6.0
        # Outer glowing mandala rings
        draw.ellipse(
            ((mx - rad) * S, (my - rad) * S, (mx + rad) * S, (my + rad) * S),
            outline=(255, 138, 24, 150),
            width=max(3, int(3.8 * S)),
        )
        draw.ellipse(
            ((mx - rad) * S, (my - rad) * S, (mx + rad) * S, (my + rad) * S),
            outline=(255, 224, 96, 250),
            width=max(2, int(1.6 * S)),
        )
        # Rotating inscribed square + rotated square (8-point mystic mandala star)
        for rot_off in (0.0, math.pi / 4.0):
            sq = []
            for k in range(4):
                ang = p * math.tau * 1.5 + rot_off + k * (math.pi / 2.0)
                sq.append(((mx + math.cos(ang) * rad * 0.86) * S, (my + math.sin(ang) * rad * 0.86) * S))
            draw.line(sq + [sq[0]], fill=(255, 198, 66, 240), width=max(2, int(1.4 * S)))
        # Inner core glyph ring
        ir = rad * 0.48
        draw.ellipse(
            ((mx - ir) * S, (my - ir) * S, (mx + ir) * S, (my + ir) * S),
            outline=(255, 246, 178, 245),
            width=max(1, int(1.3 * S)),
        )
        # Orbiting golden sparks
        for idx in range(4):
            ang = -p * math.tau * 2.0 + idx * (math.pi / 2.0)
            sx = mx + math.cos(ang) * (rad + 4.5)
            sy = my + math.sin(ang) * (rad + 4.5)
            _draw_cartoon_star(
                draw, sx, sy, 3.6, 1.2, 4, ang,
                (255, 232, 112, 250), (224, 118, 20, 235), 0.7, S,
            )

    elif emote == "vibranium_slash":
        # Triple glowing purple vibranium kinetic claw slashes
        cycle = (p * 2.5) % 1.0
        direction = 1.0 if facing_right else -1.0
        base_x = w * (0.72 if facing_right else 0.28)
        base_y = h * 0.56
        span = 16.0 + 26.0 * min(1.0, cycle * 1.6)
        fade = 1.0 if cycle < 0.78 else max(0.0, (1.0 - cycle) / 0.22)
        a_int = int(255 * fade)
        if a_int > 12:
            for idx, offset in enumerate((-11.5, 0.0, 11.5)):
                x0 = base_x - direction * 9.0 + offset
                y0 = base_y - 21.0 + abs(offset) * 0.45
                spine = []
                for step in range(13):
                    u = step / 12.0
                    bow = math.sin(u * math.pi) * (6.5 * direction)
                    sx = x0 + direction * span * u + bow
                    sy = y0 + span * u - abs(bow) * 0.25
                    spine.append((sx, sy))
                _draw_tapered_ribbon(draw, spine, 4.4, (132, 46, 236, int(a_int * 0.75)), S)
                _draw_tapered_ribbon(draw, spine, 2.7, (198, 120, 255, int(a_int * 0.94)), S)
                _draw_tapered_ribbon(draw, spine, 1.4, (248, 238, 255, a_int), S)
                if idx == 1 and cycle > 0.20:
                    tip_x, tip_y = spine[-2]
                    _draw_cartoon_star(
                        draw, tip_x, tip_y, 5.2, 1.4, 4, 0.4,
                        (248, 240, 255, a_int), (156, 68, 246, a_int), 0.8, S,
                    )

    elif emote == "chaos_magic":
        # Scarlet Witch swirling crimson-magenta chaos energy wisps & hex aura
        cx = w * 0.5
        cy = h * 0.46
        for ring in range(2):
            rp = (p * 1.8 + ring * 0.5) % 1.0
            rad = 18.0 + rp * 26.0
            ra = int(210 * (1.0 - rp))
            if ra > 10:
                draw.ellipse(
                    ((cx - rad) * S, (cy - rad * 0.78) * S, (cx + rad) * S, (cy + rad * 0.78) * S),
                    outline=(255, 42, 112, ra),
                    width=max(2, int(3.0 * S)),
                )
        for arm in range(3):
            pts = []
            base_ang = p * math.tau * 2.2 + arm * (math.tau / 3.0)
            for step in range(10):
                u = step / 9.0
                ang = base_ang + u * 2.2
                r_arm = 10.0 + u * 28.0
                pts.append((cx + math.cos(ang) * r_arm, cy + math.sin(ang) * r_arm * 0.75))
            _draw_tapered_ribbon(draw, pts, 3.8, (226, 26, 86, 175), S)
            _draw_tapered_ribbon(draw, pts, 1.8, (255, 168, 206, 245), S)
            tx, ty = pts[-1]
            _draw_cartoon_star(
                draw, tx, ty, 4.4, 1.4, 4, base_ang,
                (255, 118, 172, 250), (176, 18, 66, 235), 0.75, S,
                highlight=(255, 238, 246, 255),
            )

    elif emote in ("brick_mushroom", "brick_1up"):
        _draw_cartoon_brick_mushroom(overlay, draw, w, h, p, emote == "brick_1up", S)

    else:
        return

    downsampled = overlay.resize((out_w, out_h), Image.Resampling.LANCZOS)
    canvas.alpha_composite(downsampled)
