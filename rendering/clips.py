# -*- coding: utf-8 -*-
"""Числовые клипы движения, общие для всех трёх питомцев.

Здесь формируются только целевые позы. Сглаживание и переходы выполняет
``MotionAnimator``, а окончательную анатомию задаст следующий этап rig'ов.
"""
from dataclasses import dataclass, replace
import math
from typing import Dict, Optional

from .maths import clamp, clamp01, frac, smooth, Vec3
from .pose import Pose


MODEL_HEIGHT = 92.0
STANCE_DUTY = 0.56
SPECIES_GAIT_SCALE = {'hamster': 0.78, 'cat': 1.0, 'terrier': 1.05}
GAIT_AMPLITUDE = {'walk': 7.0, 'run': 11.5}


@dataclass(frozen=True)
class ClipSpec:
    name: str
    duration: Optional[float] = None

    @property
    def loop(self):
        return self.duration is None


@dataclass(frozen=True)
class ClipContext:
    pet: str
    face: str
    t: float
    time: float
    phase: float
    velocity: float = 0.0
    turn_rate: float = 0.0
    push: float = 0.0
    blink_suffix: str = ''
    # 0 — лапы плавно возвращаются на опору, 1 — полный цикл движения.
    gait_strength: float = 1.0


CLIP_SPECS: Dict[str, ClipSpec] = {
    name: ClipSpec(name, duration)
    for name, duration in (
        ('idle', None), ('walk', None), ('run', None), ('sit', None),
        ('sleep', None), ('wake', 0.9), ('stretch', 0.9),
        ('carried', None), ('airborne', None), ('crouch', 0.6),
        ('jump', 1.0), ('hang_side', None), ('hang_bottom', None),
        ('climb', None), ('lounge', None), ('eat', None),
    )
}


def clip_duration(name):
    return CLIP_SPECS[name].duration


def stride_for(pet, name, base_height):
    """Пиксельный цикл шага, согласованный с размахом опорной лапы.

    За опорную долю цикла лапа проходит назад ``2 * amplitude`` в единицах
    модели. Такой же путь корпуса вперёд делает её мировую позицию неподвижной.
    """
    height = max(1.0, float(base_height))
    if name in GAIT_AMPLITUDE:
        amplitude = (GAIT_AMPLITUDE[name]
                     * SPECIES_GAIT_SCALE.get(pet, 1.0))
        return 2.0 * amplitude / STANCE_DUTY * height / MODEL_HEIGHT
    if name == 'climb':
        return {'hamster': 28.0, 'cat': 36.0, 'terrier': 38.0}.get(pet, 36.0) \
            * height / 142.0
    raise ValueError('Для клипа %r нет цикла пройденного пути' % name)


def _blend(a, b, amount):
    """Смешать числовые позы, не создавая общих векторов."""
    t = clamp01(amount)
    result = a.copy()
    for name in Pose.VECTOR_FIELDS:
        av = getattr(a, name)
        bv = getattr(b, name)
        setattr(result, name, av + (bv - av) * t)
    for name in Pose.SCALAR_FIELDS:
        setattr(result, name, getattr(a, name)
                + (getattr(b, name) - getattr(a, name)) * t)
    return result


def _idle_pose(ctx):
    p = Pose.rest()
    breath = math.sin(ctx.time * 2.4)
    p.chest.z += breath * 0.45
    p.head.z += breath * 0.75
    p.tail_up += math.sin(ctx.time * 1.7) * 0.12
    p.tail_curl += math.sin(ctx.time * 1.7 - 0.8) * 0.08
    p.tail_side = math.sin(ctx.time * 1.1) * 0.28
    return p


def _sit_pose(ctx):
    p = Pose.rest()
    p.hip.set(-12.0, 0.0, 22.0)
    p.chest.set(5.0, 0.0, 38.0)
    p.head.set(13.0, 0.0, 59.0)
    p.front_left.set(15.0, 7.0, 5.0)
    p.front_right.set(15.0, -7.0, 5.0)
    p.hind_left.set(-7.0, 10.0, 5.0)
    p.hind_right.set(-7.0, -10.0, 5.0)
    p.tail_base.set(-13.0, 0.0, 5.0)
    p.tail_up = 0.38
    p.tail_curl = 0.58
    p.chest.z += math.sin(ctx.time * 2.0) * 0.35
    return p


def _loaf_pose(ctx):
    p = Pose.rest()
    p.hip.set(-8.0, 0.0, 16.0)
    p.chest.set(5.0, 0.0, 18.0)
    p.head.set(11.0, 0.0, 25.0)
    p.front_left.set(10.0, 5.0, 5.0)
    p.front_right.set(10.0, -5.0, 5.0)
    p.hind_left.set(-5.0, 6.0, 4.5)
    p.hind_right.set(-5.0, -6.0, 4.5)
    p.tail_base.set(-12.0, 0.0, 4.0)
    p.hip_radius = 17.0
    p.chest_radius = 16.0
    p.head_pitch = 0.42
    p.tail_up = 0.12
    p.tail_curl = 0.72
    p.eye_open = 0.0
    p.tuck = 0.75
    p.chest.z += math.sin(ctx.time * 1.5) * 0.25
    return p


def _bow_pose(ctx):
    p = Pose.rest()
    p.hip.set(-18.0, 0.0, 34.0)
    p.chest.set(12.0, 0.0, 25.0)
    p.head.set(29.0, 0.0, 30.0)
    p.front_left.set(37.0, 7.0, 5.0)
    p.front_right.set(37.0, -7.0, 5.0)
    p.hind_left.set(-20.0, 7.5, 5.0)
    p.hind_right.set(-20.0, -7.5, 5.0)
    p.head_pitch = -0.42
    p.tail_up = 1.2
    p.tail_curl = 0.18
    p.squash = 0.055
    return p


def _foot_cycle(phase, amplitude, height):
    """Опорная часть шага линейна, перенос лапы — плавная дуга."""
    p = frac(phase)
    if p < STANCE_DUTY:
        return amplitude * (1.0 - 2.0 * p / STANCE_DUTY), 0.0
    q = (p - STANCE_DUTY) / (1.0 - STANCE_DUTY)
    return (amplitude * (-1.0 + 2.0 * smooth(q)),
            height * math.sin(math.pi * q))


def _add_foot(p, name, phase, amplitude, height, amount=1.0):
    dx, dz = _foot_cycle(phase, amplitude, height)
    foot = getattr(p, name)
    foot.x += dx * amount
    foot.z += dz * amount


def _gait_pose(ctx, running):
    p = Pose.rest()
    strength = clamp01(ctx.gait_strength)
    species_scale = SPECIES_GAIT_SCALE.get(ctx.pet, 1.0)
    amplitude = GAIT_AMPLITUDE['run' if running else 'walk'] * species_scale
    # Передние и задние лапы имеют одинаковый горизонтальный размах опоры.
    # Небольшой сдвиг фаз диагональных пар убирает механическую синхронность.
    hind_amplitude = amplitude
    front_lift = (13.0 if running else 7.5) * species_scale
    hind_lift = (11.0 if running else 6.5) * species_scale
    wave = ctx.phase * math.tau
    bob = math.sin(wave * 2.0) * strength
    p.hip.z += bob * (2.2 if running else 1.25)
    p.chest.z -= bob * (1.65 if running else 0.8)
    p.head.z += math.sin(wave * 2.0 + 0.65) * strength \
        * (1.55 if running else 0.8)
    p.head.x += math.sin(wave * 2.0 + 0.4) * strength \
        * (1.2 if running else 0.75)
    p.roll_x = math.sin(wave) * strength * (0.065 if running else 0.032)
    p.roll_y = clamp(-ctx.velocity * (0.0012 if running else 0.0007), -0.2, 0.2)
    p.squash = ((0.045 + bob * 0.04) if running else bob * 0.016) * strength
    if running:
        p.lift = max(0.0, math.sin(wave)) * 4.0 * strength
    _add_foot(p, 'front_left', ctx.phase, amplitude, front_lift, strength)
    _add_foot(p, 'hind_right', ctx.phase + 0.06, hind_amplitude, hind_lift, strength)
    _add_foot(p, 'front_right', ctx.phase + 0.5, amplitude, front_lift, strength)
    _add_foot(p, 'hind_left', ctx.phase + 0.56, hind_amplitude, hind_lift, strength)
    p.ear_back = clamp01(abs(ctx.velocity) / 240.0 + abs(ctx.push) * 0.25)
    p.tail_side = clamp(-ctx.turn_rate * 0.09
                        + math.sin(wave + 0.35) * 0.26 * strength
                        + math.sin(ctx.time * 2.1) * 0.08 * strength,
                        -0.65, 0.65)
    p.tail_side_curl = clamp(-ctx.turn_rate * 0.06, -0.45, 0.45)
    p.tail_up = (0.82 if running else 0.98) \
        + math.sin(wave * 2.0 + 0.4) * 0.08 * strength
    p.tail_wave = (0.3 if running else 0.16) * strength \
        * (0.8 + 0.2 * math.sin(wave - 0.6))
    p.head_roll = math.sin(wave) * 0.045 * strength
    return p


def _carried_pose(ctx):
    p = Pose.rest()
    sway = math.sin(ctx.time * 3.0)
    p.hip.set(-12.0, 0.0, 34.0)
    p.chest.set(9.0, 0.0, 31.0)
    p.head.set(20.0, 0.0, 48.0)
    p.front_left.set(23.0 + sway, 8.0, 24.0)
    p.front_right.set(23.0 - sway, -8.0, 24.0)
    p.hind_left.set(-12.0, 8.0, 15.0 + sway)
    p.hind_right.set(-12.0, -8.0, 15.0 - sway)
    p.head_pitch = -0.18
    p.head_roll = sway * 0.06
    p.ear_back = 0.75
    p.tail_up = 0.15
    p.tail_curl = 0.4
    p.tail_side = sway * 0.22
    p.tuck = 0.35
    return p


def _airborne_pose(ctx):
    p = Pose.rest()
    spread = math.sin(ctx.time * 7.0) * 1.5
    p.hip.z = 31.0
    p.chest.z = 32.0
    p.head.set(27.0, 0.0, 50.0)
    p.front_left.set(21.0 + spread, 10.0, 20.0)
    p.front_right.set(21.0 - spread, -10.0, 20.0)
    p.hind_left.set(-23.0 - spread, 10.0, 18.0)
    p.hind_right.set(-23.0 + spread, -10.0, 18.0)
    p.head_pitch = -0.35
    p.ear_back = 0.65
    p.tail_up = 0.5
    p.tail_curl = 0.08
    p.tail_side = math.sin(ctx.time * 4.0) * 0.3
    p.tuck = 0.45
    return p


def _crouch_pose(ctx):
    p = Pose.rest()
    amount = smooth(ctx.t / 0.6)
    p.hip.z -= 11.0 * amount
    p.chest.z -= 12.0 * amount
    p.head.z -= 10.0 * amount
    p.chest.x += 3.0 * amount
    p.head.x += 4.0 * amount
    p.squash = -0.14 * amount
    p.ear_back = 0.25 * amount
    p.tail_up -= 0.35 * amount
    return p


def _jump_pose(ctx):
    p = Pose.rest()
    u = clamp01(ctx.t / 1.0)
    if u < 0.18:
        crouch = _crouch_pose(ctx)
        return _blend(p, crouch, smooth(u / 0.18))
    air = math.sin(math.pi * (u - 0.18) / 0.82)
    p.lift = max(0.0, air) * 10.0
    p.hip.z += air * 3.0
    p.chest.z += air * 4.0
    p.head.z += air * 4.0
    p.squash = 0.11 * air - 0.07 * smooth((u - 0.82) / 0.18)
    p.tuck = air * 0.65
    p.front_left.z += air * 11.0
    p.front_right.z += air * 11.0
    p.hind_left.z += air * 9.0
    p.hind_right.z += air * 9.0
    p.tail_up += air * 0.25
    p.ear_back = air * 0.35
    return p


def _hang_pose(ctx, bottom=False, climbing=False):
    p = Pose.rest()
    if bottom:
        p.hip.set(-12.0, 0.0, 19.0)
        p.chest.set(7.0, 0.0, 27.0)
        p.head.set(17.0, 0.0, 40.0)
        p.front_left.set(16.0, 8.0, 60.0)
        p.front_right.set(16.0, -8.0, 60.0)
        p.hind_left.set(-14.0, 8.0, 5.0)
        p.hind_right.set(-14.0, -8.0, 5.0)
        p.head_pitch = -0.4
        p.tail_up = -0.25
    else:
        p.hip.set(-8.0, 0.0, 24.0)
        p.chest.set(3.0, 0.0, 42.0)
        p.head.set(10.0, 0.0, 62.0)
        p.front_left.set(11.0, 7.0, 76.0)
        p.front_right.set(11.0, -7.0, 72.0)
        p.hind_left.set(-9.0, 8.0, 5.0)
        p.hind_right.set(-9.0, -8.0, 5.0)
        p.roll_y = -0.2
        p.head_roll = 0.12
        p.tail_up = 0.3
    if climbing:
        strength = clamp01(ctx.gait_strength)
        wave = math.sin(ctx.phase * math.tau)
        p.front_left.z += max(0.0, wave) * 8.0 * strength
        p.front_right.z += max(0.0, -wave) * 8.0 * strength
        p.hind_left.z += max(0.0, -wave) * 6.0 * strength
        p.hind_right.z += max(0.0, wave) * 6.0 * strength
        p.head.y = wave * 1.5 * strength
    else:
        p.head_roll += math.sin(ctx.time * 1.8) * 0.04
    p.ear_back = 0.45
    p.tail_side = math.sin(ctx.time * 2.0) * 0.25
    return p


def _lounge_pose(ctx):
    p = Pose.rest()
    p.hip.set(-14.0, 0.0, 15.0)
    p.chest.set(8.0, 0.0, 16.0)
    p.head.set(22.0, 0.0, 26.0)
    p.front_left.set(31.0, 7.0, 5.0)
    p.front_right.set(31.0, -7.0, 5.0)
    p.hind_left.set(-17.0, 8.0, 5.0)
    p.hind_right.set(-17.0, -8.0, 5.0)
    p.head_pitch = 0.35
    p.tail_up = 0.25
    p.tail_curl = 0.55
    p.tail_side = math.sin(ctx.time * 1.2) * 0.22
    p.eye_open = 0.55
    p.chest.z += math.sin(ctx.time * 1.7) * 0.35
    return p


def _eat_pose(ctx):
    p = _sit_pose(ctx)
    bite = (math.sin(ctx.time * 8.0) + 1.0) * 0.5
    p.head.x += 5.0
    p.head.z -= 7.0 + bite * 2.0
    p.head_pitch = 0.5
    p.front_left.set(24.0, 5.0, 19.0 + bite * 2.0)
    p.front_right.set(24.0, -5.0, 19.0 + bite * 2.0)
    p.mouth = 0.15 + bite * 0.65
    return p


def _apply_face(p, ctx):
    face = ctx.face
    if face == 'happy':
        p.eye_open = 0.62
        p.mouth = max(p.mouth, 0.45)
        p.chest.z += 0.8
        p.head_pitch -= 0.06
    elif face == 'loved':
        p.eye_open = 0.0
        p.mouth = max(p.mouth, 0.35)
        p.head_roll += 0.08
    elif face == 'curious':
        p.head_roll += 0.18
        p.ear_back = min(p.ear_back, -0.08)
    elif face in ('surprised', 'dragged'):
        p.eye_open = 1.0
        p.mouth = max(p.mouth, 0.65)
        p.ear_back = max(p.ear_back, 0.45)
        p.head_pitch -= 0.12
    elif face == 'shy':
        p.eye_open = min(p.eye_open, 0.55)
        p.mouth = max(p.mouth, 0.15)
        p.head_pitch += 0.25
        p.head_roll -= 0.12
    elif face == 'lonely':
        p.eye_open = min(p.eye_open, 0.45)
        p.head.z -= 4.0
        p.head_pitch += 0.35
        p.ear_back = max(p.ear_back, 0.5)
    elif face == 'angry':
        p.eye_open = min(p.eye_open, 0.42)
        p.mouth = max(p.mouth, 0.12)
        p.ear_back = max(p.ear_back, 0.8)
        p.head_pitch += 0.18
    elif face == 'sleepy':
        p.eye_open = min(p.eye_open, 0.18)
        p.head_pitch += 0.16
    elif face == 'content':
        p.eye_open = min(p.eye_open, 0.08)
        p.mouth = max(p.mouth, 0.25)
        p.head_roll += math.sin(ctx.time * 1.4) * 0.04
    elif face == 'playful':
        p.eye_open = max(p.eye_open, 0.9)
        p.mouth = max(p.mouth, 0.4)
        p.head_roll += math.sin(ctx.time * 4.0) * 0.06
        p.tail_wave += 0.35

    # Явный кадр моргания важнее эмоции, но не перезапускает клип тела.
    if ctx.blink_suffix == 'half':
        p.eye_open = min(p.eye_open, 0.45)
    elif ctx.blink_suffix == 'blink':
        p.eye_open = 0.0
    p.eye_open = clamp01(p.eye_open)
    p.mouth = clamp01(p.mouth)
    return p


def _hamster_technical_pose(name, p, ctx):
    """Двуногая интерпретация шести базовых клипов для хомячка."""
    p.hip_radius = 20.0
    p.chest_radius = 18.0
    p.tail_base.set(-16.0, 0.0, 23.0)
    p.tail_up = 0.08
    p.tail_curl = 0.0
    p.tail_side *= 0.15
    p.tail_side_curl = 0.0
    p.tail_wave = 0.0

    if name in ('walk', 'run'):
        running = name == 'run'
        strength = clamp01(ctx.gait_strength)
        amplitude = GAIT_AMPLITUDE[name] * SPECIES_GAIT_SCALE['hamster']
        lift = (7.0 if running else 4.0) * SPECIES_GAIT_SCALE['hamster']
        bob = math.sin(ctx.phase * math.tau * 2.0) * strength
        p.hip.set(-4.0, 0.0, 28.0 + bob * (1.25 if running else 0.65))
        p.chest.set(2.0, 0.0, 44.0 - bob * 0.45)
        p.head.set(7.0, 0.0, 61.0 + bob * 0.4)
        # Ступни идут в противофазе; руки остаются около туловища.
        for foot_name, foot_phase in (('hind_right', ctx.phase),
                                      ('hind_left', ctx.phase + 0.5)):
            dx, dz = _foot_cycle(foot_phase, amplitude, lift)
            foot = getattr(p, foot_name)
            foot.set(-2.0 + dx * strength,
                     6.5 if foot_name == 'hind_left' else -6.5,
                     5.0 + dz * strength)
        wave = math.sin(ctx.phase * math.tau) * strength
        p.front_left.set(13.0 + wave, 8.0, 36.0 - wave * 1.5)
        p.front_right.set(13.0 - wave, -8.0, 36.0 + wave * 1.5)
        p.roll_x = wave * (0.035 if running else 0.022)
        p.roll_y = clamp(-ctx.velocity * (0.0009 if running else 0.0004), -0.12, 0.12)
    elif name == 'idle':
        breath = math.sin(ctx.time * 2.4)
        p.hip.set(-4.0, 0.0, 27.0)
        p.chest.set(1.0, 0.0, 42.0 + breath * 0.4)
        p.head.set(5.0, 0.0, 59.0 + breath * 0.65)
        p.front_left.set(13.0, 8.0, 35.0)
        p.front_right.set(13.0, -8.0, 35.0)
        p.hind_left.set(1.0, 7.0, 5.0)
        p.hind_right.set(1.0, -7.0, 5.0)
    elif name == 'sit':
        breath = math.sin(ctx.time * 2.0)
        # Единая вертикальная груша: голова не отделена от корпуса шеей.
        p.hip.set(-5.0, 0.0, 25.0)
        p.chest.set(0.0, 0.0, 39.0 + breath * 0.3)
        p.head.set(7.0, 0.0, 54.0 + breath * 0.4)
        p.front_left.set(16.0, 8.0, 28.0)
        p.front_right.set(16.0, -8.0, 28.0)
        p.hind_left.set(5.0, 8.0, 5.0)
        p.hind_right.set(-3.0, -8.0, 5.0)
        p.tail_base.set(-20.0, 0.0, 18.0)
    elif name == 'sleep':
        breath = math.sin(ctx.time * 1.5)
        # Широкий лежачий силуэт; живот и короткие лапы находятся внизу.
        p.hip.set(-10.0, 0.0, 23.0 + breath * 0.2)
        p.chest.set(3.0, 0.0, 25.0 + breath * 0.25)
        p.head.set(18.0, 0.0, 30.0 + breath * 0.25)
        p.front_left.set(22.0, 6.0, 7.0)
        p.front_right.set(15.0, -6.0, 7.0)
        p.hind_left.set(-9.0, 7.0, 5.0)
        p.hind_right.set(-17.0, -7.0, 5.0)
        p.tail_base.set(-25.0, 0.0, 20.0)
        p.head_pitch = 0.2
        p.eye_open = 0.0
        p.tuck = 0.7
    elif name == 'stretch':
        p.hip.set(-4.0, 0.0, 29.0)
        p.chest.set(4.0, 0.0, 48.0)
        p.head.set(10.0, 0.0, 66.0)
        p.front_left.set(17.0, 8.0, 53.0)
        p.front_right.set(17.0, -8.0, 53.0)
        p.hind_left.set(-1.0, 7.0, 5.0)
        p.hind_right.set(-1.0, -7.0, 5.0)
        p.head_pitch = -0.25
        p.squash = 0.05
    return p


def _terrier_technical_pose(name, p, ctx):
    """Короткие лапы, компактный корпус и крупная голова терьера."""
    p.hip_radius = 16.0
    p.chest_radius = 15.0
    p.tail_up = min(p.tail_up, 1.05)
    p.tail_curl *= 0.35
    p.tail_wave *= 0.45

    if name in ('walk', 'run'):
        running = name == 'run'
        strength = clamp01(ctx.gait_strength)
        amplitude = GAIT_AMPLITUDE[name] * SPECIES_GAIT_SCALE['terrier']
        front_lift = (9.0 if running else 5.0) * SPECIES_GAIT_SCALE['terrier']
        hind_lift = (8.0 if running else 4.5) * SPECIES_GAIT_SCALE['terrier']
        bob = math.sin(ctx.phase * math.tau * 2.0) * strength
        p.hip.set(-12.0, 0.0, 26.0 + bob * (1.8 if running else 0.9))
        p.chest.set(7.0, 0.0, 28.0 - bob * (1.35 if running else 0.65))
        p.head.set(16.0 + math.sin(ctx.phase * math.tau * 2.0 + 0.4)
                   * 0.55 * strength, 0.0, 49.0 + bob * 0.55)
        cycles = (('front_left', ctx.phase, 10.0, front_lift),
                  ('hind_right', ctx.phase + 0.06, -14.0, hind_lift),
                  ('front_right', ctx.phase + 0.5, 10.0, front_lift),
                  ('hind_left', ctx.phase + 0.56, -14.0, hind_lift))
        for foot_name, foot_phase, base_x, foot_lift in cycles:
            dx, dz = _foot_cycle(foot_phase, amplitude, foot_lift)
            foot = getattr(p, foot_name)
            foot.set(base_x + dx * strength, foot.y, 5.0 + dz * strength)
    elif name == 'idle':
        p.hip.set(-12.0, 0.0, 26.0)
        p.chest.set(7.0, 0.0, 28.0 + math.sin(ctx.time * 2.4) * 0.4)
        p.head.set(16.0, 0.0, 49.0 + math.sin(ctx.time * 2.4) * 0.65)
        p.front_left.set(10.0, 7.0, 5.0)
        p.front_right.set(10.0, -7.0, 5.0)
        p.hind_left.set(-14.0, 7.5, 5.0)
        p.hind_right.set(-14.0, -7.5, 5.0)
        p.tail_base.set(-18.0, 0.0, 28.0)
    elif name == 'sit':
        p.hip.set(-9.0, 0.0, 19.0)
        p.chest.set(4.0, 0.0, 32.0)
        p.head.set(10.0, 0.0, 52.0)
        p.front_left.set(12.0, 6.0, 5.0)
        p.front_right.set(12.0, -6.0, 5.0)
        p.hind_left.set(-5.0, 9.0, 5.0)
        p.hind_right.set(-5.0, -9.0, 5.0)
        p.tail_base.set(-14.0, 0.0, 8.0)
        p.chest.z += math.sin(ctx.time * 2.0) * 0.35
    elif name == 'sleep':
        p.hip.set(-8.0, 0.0, 15.0)
        p.chest.set(4.0, 0.0, 18.0)
        p.head.set(12.0, 0.0, 26.0)
        p.front_left.set(15.0, 5.0, 5.0)
        p.front_right.set(15.0, -5.0, 5.0)
        p.hind_left.set(-5.0, 6.0, 5.0)
        p.hind_right.set(-5.0, -6.0, 5.0)
        p.tail_base.set(-13.0, 0.0, 7.0)
        p.head_pitch = 0.4
        p.tail_up = 0.18
        p.eye_open = 0.0
        p.tuck = 0.72
        p.chest.z += math.sin(ctx.time * 1.5) * 0.25
    elif name == 'stretch':
        p.hip.set(-12.0, 0.0, 29.0)
        p.chest.set(9.0, 0.0, 22.0)
        p.head.set(22.0, 0.0, 28.0)
        p.front_left.set(30.0, 7.0, 5.0)
        p.front_right.set(30.0, -7.0, 5.0)
        p.hind_left.set(-15.0, 7.5, 5.0)
        p.hind_right.set(-15.0, -7.5, 5.0)
        p.head_pitch = -0.35
        p.tail_up = 1.05
        p.squash = 0.045
    return p


def _adapt_technical_species(name, p, ctx):
    if ctx.pet == 'hamster':
        return _hamster_technical_pose(name, p, ctx)
    if ctx.pet == 'terrier':
        return _terrier_technical_pose(name, p, ctx)
    return p


def _apply_secondary_targets(p, ctx):
    """Цели бороды и шерсти следуют за родителем через свои пружины.

    Частота и затухание этих параметров ниже, чем у головы и корпуса, поэтому
    запаздывание создаёт ``MotionAnimator`` так же, как у хвоста Cat Cursor.
    """
    if ctx.pet != 'terrier':
        p.beard_pitch = 0.0
        p.beard_roll = 0.0
        p.fur_swing = 0.0
        return p
    p.beard_pitch = clamp(
        -ctx.push * 0.16 + (p.head_pitch - Pose.rest().head_pitch) * 0.22,
        -0.5, 0.5)
    p.beard_roll = clamp(p.head_roll * 0.45 - ctx.turn_rate * 0.018,
                         -0.4, 0.4)
    gait_sway = math.sin(ctx.phase * math.tau) * min(
        1.0, abs(ctx.velocity) / 180.0) * 0.08
    p.fur_swing = clamp(-ctx.velocity * 0.0008 - ctx.turn_rate * 0.025
                        + gait_sway, -0.6, 0.6)
    return p


def _apply_breath(p, ctx):
    """Непрерывное спокойное дыхание во всех позах и после one-shot клипов."""
    frequency = 1.45 if ctx.face == 'sleepy' else 2.05
    wave = math.sin(ctx.time * frequency)
    p.chest.z += wave * 0.18
    p.head.z += wave * 0.26
    p.chest_radius += wave * 0.14
    return p


def target_pose(name, ctx):
    """Построить целевую позу активного клипа для текущего кадра."""
    if name not in CLIP_SPECS:
        raise ValueError('Неизвестный клип: %s' % name)

    if name == 'idle':
        p = _idle_pose(ctx)
    elif name == 'walk':
        p = _gait_pose(ctx, running=False)
    elif name == 'run':
        p = _gait_pose(ctx, running=True)
    elif name == 'sit':
        p = _sit_pose(ctx)
    elif name == 'sleep':
        p = _sit_pose(ctx) if ctx.t < 0.45 else _loaf_pose(ctx)
    elif name == 'wake':
        if ctx.t < 0.12:
            p = _loaf_pose(ctx)
        else:
            amount = smooth((ctx.t - 0.12) / 0.65)
            p = _blend(_loaf_pose(ctx), _bow_pose(ctx), amount)
            p.eye_open = 0.0 if ctx.t < 0.55 else 1.0
    elif name == 'stretch':
        p = _bow_pose(ctx)
        p.tail_up += math.sin(ctx.time * 6.0) * 0.1
        p.eye_open = 0.15 if 0.25 < ctx.t < 0.72 else 1.0
    elif name == 'carried':
        p = _carried_pose(ctx)
    elif name == 'airborne':
        p = _airborne_pose(ctx)
    elif name == 'crouch':
        p = _crouch_pose(ctx)
    elif name == 'jump':
        p = _jump_pose(ctx)
    elif name == 'hang_side':
        p = _hang_pose(ctx, bottom=False)
    elif name == 'hang_bottom':
        p = _hang_pose(ctx, bottom=True)
    elif name == 'climb':
        p = _hang_pose(ctx, bottom=False, climbing=True)
    elif name == 'lounge':
        p = _lounge_pose(ctx)
    else:  # eat
        p = _eat_pose(ctx)
    p = _adapt_technical_species(name, p, ctx)
    p = _apply_face(p, ctx)
    p = _apply_breath(p, ctx)
    return _apply_secondary_targets(p, ctx).clamp_safe()


def neutral_target_pose(name, ctx):
    """Та же поза действия без дыхания, шага, наклона и покачивания.

    Разность обычной и нейтральной целей — чистое живое движение. Оно идёт
    через собственную пружину и не смешивает статические переходы PNG-поз.
    """
    neutral = replace(ctx, time=0.0, phase=0.0, velocity=0.0,
                      turn_rate=0.0, push=0.0, gait_strength=0.0)
    return target_pose(name, neutral)
