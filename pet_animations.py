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
    "meowth": {
        "walk": 2.3, "sprint": 2.4, "depth_walk": 2.1,
        "happy_hop": 1.8, "spin_dance": 1.5, "look_around": 2.1,
        "wiggle_play": 2.2, "cozy_nap": 1.3,
    },
    "mew": {
        "walk": 2.0, "sprint": 2.1, "depth_walk": 2.5,
        "happy_hop": 2.4, "spin_dance": 2.6, "look_around": 1.6,
        "wiggle_play": 2.2, "cozy_nap": 0.8,
    },
    "squirtle": {
        "walk": 2.4, "sprint": 2.3, "depth_walk": 2.2,
        "happy_hop": 1.9, "spin_dance": 2.1, "look_around": 1.8,
        "wiggle_play": 1.8, "cozy_nap": 1.0,
    },
}


class BehaviorDirector:
    """Schedules non-predictable randomized movements and playful animations."""

    def __init__(self, pokemon_name: str, ctx: MotionContext, *, config=None):
        from pet_config import default_config, get_config_value

        if config is None:
            config = default_config()

        self.pokemon_name = pokemon_name
        self.ctx = ctx
        self.weights = PERSONALITY_WEIGHTS.get(
            pokemon_name, PERSONALITY_WEIGHTS["pikachu"]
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
                self._start_roam_into_screen()
            return

        if self.reduced_motion or self.ctx.behavior == "fall_and_lay":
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
            pool = PLAYFUL_BEHAVIORS
        elif self.consecutive_category >= 2:
            pool = (
                PLAYFUL_BEHAVIORS
                if self.last_category == "move"
                else MOVEMENT_BEHAVIORS
            )
        else:
            pool = MOVEMENT_BEHAVIORS + PLAYFUL_BEHAVIORS

        if (
            self.user_active
            and self.ctx.active_border_constrained
            and self.ctx.active_border_left_max_x is not None
            and self.ctx.x > self.ctx.active_border_left_max_x + 1e-6
        ):
            # In the narrow horizontal top band, skip vertical depth_walk for smooth patrolling.
            filtered = tuple(b for b in pool if b != "depth_walk")
            if filtered:
                pool = filtered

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

    def trigger_hover_play(self) -> bool:
        """Immediately trigger a playful hover reaction (respecting cooldown)."""
        if self.reduced_motion or not self.interaction_enabled:
            return False
        if self.ctx.behavior in ("retreat_to_border", "evade_pointer", "fall_and_lay"):
            return False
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
            and self.ctx.behavior not in ("retreat_to_border", "fall_and_lay")
            and not self._is_in_active_border()
        ):
            self._start_retreat_to_border()
        if self.hover_cooldown_ticks > 0:
            self.hover_cooldown_ticks -= 1
        prev_behavior = self.ctx.behavior
        handler = ANIMATION_HANDLERS.get(prev_behavior, animate_walk)
        pose, finished = handler(self.ctx)
        if prev_behavior != "fall_and_lay":
            self._check_velocity_change()
        if finished and self.ctx.behavior == prev_behavior:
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
    if emote == "dizzy":
        alpha = 255
    elif p < 0.2:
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

    elif emote == "dizzy":
        # Three crisp pixel stars orbiting smoothly in an ellipse above the fallen pet
        cx = w * 0.5
        cy = h * 0.24
        colors = (
            (255, 226, 68, 245),
            (255, 250, 190, 235),
            (130, 228, 255, 235),
        )
        for idx, col in enumerate(colors):
            angle = p * math.tau + idx * (math.tau / 3.0)
            sx = int(round(cx + math.cos(angle) * 18.0))
            sy = int(round(cy + math.sin(angle) * 5.5))
            draw.rectangle((sx, sy - 3, sx + 1, sy + 4), fill=col)
            draw.rectangle((sx - 3, sy, sx + 4, sy + 1), fill=col)
