# -*- coding: utf-8 -*-
"""Фазы, переходы и пружинное обновление числовых клипов."""
import math

from .clips import (
    CLIP_SPECS, ClipContext, clip_duration, neutral_target_pose, stride_for,
    target_pose,
)
from .maths import clamp, exponential_approach, frac, wrap_angle
from .pose import Pose


class MotionAnimator:
    """Преобразует выбранное действие в непрерывную последовательность ``Pose``.

    Класс не выбирает следующее действие и не меняет пространственные
    координаты питомца. Этим по-прежнему управляют ``Brain`` и ``app.py``.
    """

    def __init__(self, pet='cat'):
        self.pet = pet
        self.clip = 'idle'
        self.face = 'normal'
        self.time = 0.0
        self.t = 0.0
        self.phase = 0.0
        self.heading = 0.0
        self.velocity = 0.0
        self.push = 0.0
        self.turn_rate = 0.0
        self.pose = Pose.rest()
        self.motion = Pose.zero()
        # Нейтральная поза отвечает за смену действия, а этот канал — за
        # непрерывное дыхание, шаг, покачивание и вторичные элементы.
        self.dynamic = Pose.zero()
        self.dynamic_motion = Pose.zero()
        self.gait_strength = 0.0

    @property
    def duration(self):
        return clip_duration(self.clip)

    @property
    def finished(self):
        duration = self.duration
        return duration is not None and self.t >= duration - 1e-9

    @property
    def view_direction(self):
        """Направление после плавного поворота, а не мгновенное зеркаление."""
        return 1 if math.cos(self.heading) >= 0.0 else -1

    @property
    def turn_amount(self):
        """0 в профиль, 1 в середине поворота через суженный ракурс."""
        return clamp(1.0 - abs(math.cos(self.heading)), 0.0, 1.0)

    def request(self, clip, restart=False):
        if clip not in CLIP_SPECS:
            raise ValueError('Неизвестный клип: %s' % clip)
        if clip == self.clip and not restart:
            return

        # Небольшие скоростные импульсы переходов; позиция Pet не затрагивается.
        previous = self.clip
        if previous == 'run' and clip in ('idle', 'walk', 'sit'):
            self.motion.squash -= 1.8
        elif clip == 'run':
            self.motion.squash += 0.9
        elif clip in ('sit', 'sleep', 'crouch'):
            self.motion.squash -= 1.1
        elif clip in ('wake', 'stretch'):
            self.motion.squash += 1.0
        elif clip == 'jump':
            self.motion.squash -= 0.8
        self.motion.squash = clamp(self.motion.squash, -3.0, 3.0)

        self.clip = clip
        self.t = 0.0

    def set_face(self, face):
        """Сменить только лицо, не сбрасывая ``clip``, ``t`` или ``phase``."""
        self.face = face or 'normal'

    def reset(self):
        self.clip = 'idle'
        self.face = 'normal'
        self.time = 0.0
        self.t = 0.0
        self.phase = 0.0
        self.heading = 0.0
        self.velocity = 0.0
        self.push = 0.0
        self.turn_rate = 0.0
        self.pose = Pose.rest()
        self.motion = Pose.zero()
        # Нейтральная поза отвечает за смену действия, а этот канал — за
        # непрерывное дыхание, шаг, покачивание и вторичные элементы.
        self.dynamic = Pose.zero()
        self.dynamic_motion = Pose.zero()
        self.gait_strength = 0.0

    def _advance_heading(self, direction, dt):
        desired = 0.0 if direction > 0 else math.pi
        difference = wrap_angle(desired - self.heading)
        previous = self.heading
        max_step = 8.0 * dt
        self.heading = wrap_angle(
            self.heading + clamp(difference, -max_step, max_step))
        self.turn_rate = wrap_angle(self.heading - previous) / dt

    def update(self, state):
        """Обновить активный клип по ``VisualState`` и вернуть снимок позы."""
        raw_dt = float(state.dt)
        tempo = float(state.tempo)
        if (not math.isfinite(raw_dt) or not math.isfinite(tempo)
                or raw_dt <= 0.0 or tempo <= 0.0):
            return self.pose.copy()

        # Темп масштабирует и время, и пройденный путь; нулевой темп — пауза.
        dt = min(raw_dt * tempo, 0.05)
        if dt <= 0.0:
            return self.pose.copy()
        self.pet = state.pet
        self.set_face(state.face)

        self.time += dt
        self.t += dt
        duration = self.duration
        if duration is not None:
            self.t = min(self.t, duration)

        direction = -1 if state.direction < 0 else 1
        speed = abs(float(state.speed)) if math.isfinite(state.speed) else 0.0
        previous_velocity = self.velocity
        self.velocity = exponential_approach(
            self.velocity, direction * speed, 9.0, dt)
        acceleration = (self.velocity - previous_velocity) / dt
        self._advance_heading(direction, dt)
        target_push = clamp(acceleration / 500.0 + self.turn_rate * 0.04,
                            -1.0, 1.0)
        self.push = exponential_approach(self.push, target_push, 7.0, dt)

        if self.clip in ('walk', 'run', 'climb'):
            distance = float(state.distance)
            if math.isfinite(distance) and distance != 0.0:
                stride = stride_for(self.pet, self.clip, state.base_height)
                # distance уже фактический путь: темп в нём учтён в Pet.move().
                self.phase = frac(self.phase + abs(distance) / stride)
            movement_speed = speed
            if self.clip == 'climb' and raw_dt > 0.0 and math.isfinite(distance):
                movement_speed = max(movement_speed, abs(distance) / raw_dt)
            gait_goal = clamp(movement_speed / 28.0, 0.0, 1.0)
        else:
            gait_goal = 0.0
        self.gait_strength = exponential_approach(
            self.gait_strength, gait_goal, 12.0, dt)

        ctx = ClipContext(
            pet=self.pet, face=self.face, t=self.t, time=self.time,
            phase=self.phase, velocity=self.velocity,
            turn_rate=self.turn_rate, push=self.push,
            blink_suffix=state.blink_suffix, gait_strength=self.gait_strength,
        )
        goal = target_pose(self.clip, ctx)
        if self.clip in ('walk', 'run', 'climb'):
            rate = 34.0
        elif self.clip in ('jump', 'crouch'):
            rate = 32.0
        elif self.clip in ('sleep', 'sit', 'lounge'):
            rate = 11.0
        elif self.clip == 'carried':
            rate = 24.0
        else:
            rate = 19.0
        Pose.spring(self.pose, self.motion, goal, rate, dt)
        neutral = neutral_target_pose(self.clip, ctx)
        dynamic_goal = goal.delta_from(neutral)
        Pose.spring(self.dynamic, self.dynamic_motion, dynamic_goal, rate, dt)
        self.pose.clamp_safe()
        # Моргание — короткий явный сигнал, поэтому оно имеет приоритет уже в
        # текущем кадре, а не ждёт сходимости пружины века.
        if state.blink_suffix == 'half':
            self.pose.eye_open = min(self.pose.eye_open, 0.45)
            self.motion.eye_open = 0.0
        elif state.blink_suffix == 'blink':
            self.pose.eye_open = 0.0
            self.motion.eye_open = 0.0
        return self.pose.copy()
