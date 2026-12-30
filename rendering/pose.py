# -*- coding: utf-8 -*-
"""Числовая поза и устойчивые демпфированные пружины.

Модуль не знает об изображениях и Qt. Координаты суставов заданы в локальном
пространстве животного: x — вперёд, y — вбок, z — вверх.
"""
from dataclasses import dataclass, field
import math
from typing import ClassVar, Dict, Tuple

from .maths import clamp, clamp01, finite, wrap_angle, Vec3


@dataclass
class Pose:
    """Поза тела и значения её скоростей.

    ``Pose()`` создаёт позу покоя, ``Pose.zero()`` — нулевую позу, удобную для
    хранения скоростей. Все векторы создаются отдельно для каждого экземпляра.
    """

    hip: Vec3 = field(default_factory=lambda: Vec3(-17.0, 0.0, 33.0))
    chest: Vec3 = field(default_factory=lambda: Vec3(11.0, 0.0, 34.0))
    head: Vec3 = field(default_factory=lambda: Vec3(23.0, 0.0, 58.0))
    front_left: Vec3 = field(default_factory=lambda: Vec3(13.0, 7.0, 5.0))
    front_right: Vec3 = field(default_factory=lambda: Vec3(13.0, -7.0, 5.0))
    hind_left: Vec3 = field(default_factory=lambda: Vec3(-20.0, 7.5, 5.0))
    hind_right: Vec3 = field(default_factory=lambda: Vec3(-20.0, -7.5, 5.0))
    tail_base: Vec3 = field(default_factory=lambda: Vec3(-11.0, 0.0, 7.0))

    head_yaw: float = 0.0
    head_pitch: float = 0.24
    head_roll: float = 0.0
    ear_back: float = 0.0
    tail_up: float = 0.98
    tail_curl: float = 0.135
    tail_side: float = 0.0
    tail_side_curl: float = 0.0
    roll_x: float = 0.0
    roll_y: float = 0.0
    lift: float = 0.0
    hip_radius: float = 14.5
    chest_radius: float = 13.5
    eye_open: float = 1.0
    mouth: float = 0.0
    tuck: float = 0.0
    squash: float = 0.0
    tail_wave: float = 0.1
    # Медленные вторичные элементы терьера. Они являются полноценными
    # пружинными параметрами, а не жёстко привязаны к текущей голове.
    beard_pitch: float = 0.0
    beard_roll: float = 0.0
    fur_swing: float = 0.0

    VECTOR_FIELDS: ClassVar[Tuple[str, ...]] = (
        'hip', 'chest', 'head', 'front_left', 'front_right',
        'hind_left', 'hind_right', 'tail_base',
    )
    SCALAR_FIELDS: ClassVar[Tuple[str, ...]] = (
        'head_yaw', 'head_pitch', 'head_roll', 'ear_back', 'tail_up',
        'tail_curl', 'tail_side', 'tail_side_curl', 'roll_x', 'roll_y',
        'lift', 'hip_radius', 'chest_radius', 'eye_open', 'mouth', 'tuck',
        'squash', 'tail_wave', 'beard_pitch', 'beard_roll', 'fur_swing',
    )

    # Относительные частоты: лапы и голова отзывчивее, хвост заметно мягче.
    RATE_SCALE: ClassVar[Dict[str, float]] = {
        'hip': 1.0, 'chest': 1.0, 'head': 0.82,
        'front_left': 1.5, 'front_right': 1.5,
        'hind_left': 1.5, 'hind_right': 1.5, 'tail_base': 0.9,
        'head_yaw': 0.8, 'head_pitch': 0.8, 'head_roll': 0.7,
        'ear_back': 0.95, 'tail_up': 0.55, 'tail_curl': 0.42,
        'tail_side': 0.5, 'tail_side_curl': 0.4,
        'roll_x': 0.8, 'roll_y': 0.8, 'lift': 1.0,
        'hip_radius': 1.0, 'chest_radius': 1.0, 'eye_open': 2.0,
        'mouth': 1.4, 'tuck': 1.2, 'squash': 0.9, 'tail_wave': 0.6,
        'beard_pitch': 0.34, 'beard_roll': 0.32, 'fur_swing': 0.38,
    }
    DAMPING: ClassVar[Dict[str, float]] = {
        'hip': 0.68, 'chest': 0.68, 'head': 0.55,
        'front_left': 1.0, 'front_right': 1.0,
        'hind_left': 1.0, 'hind_right': 1.0, 'tail_base': 0.85,
        'head_yaw': 0.6, 'head_pitch': 0.5, 'head_roll': 0.5,
        'ear_back': 0.35, 'tail_up': 0.75, 'tail_curl': 0.7,
        'tail_side': 0.5, 'tail_side_curl': 0.55,
        'roll_x': 0.8, 'roll_y': 1.0, 'lift': 0.8,
        'hip_radius': 0.6, 'chest_radius': 0.6, 'eye_open': 1.0,
        'mouth': 0.7, 'tuck': 1.0, 'squash': 0.34, 'tail_wave': 1.0,
        'beard_pitch': 0.58, 'beard_roll': 0.62, 'fur_swing': 0.72,
    }

    @classmethod
    def rest(cls):
        return cls()

    @classmethod
    def zero(cls):
        result = cls()
        for name in cls.VECTOR_FIELDS:
            setattr(result, name, Vec3())
        for name in cls.SCALAR_FIELDS:
            setattr(result, name, 0.0)
        return result

    def copy(self):
        result = Pose.zero()
        for name in self.VECTOR_FIELDS:
            setattr(result, name, getattr(self, name).copy())
        for name in self.SCALAR_FIELDS:
            setattr(result, name, float(getattr(self, name)))
        return result

    def delta_from(self, reference):
        """Независимая разность поз для отдельной пружины живого движения."""
        result = self.copy()
        for name in self.VECTOR_FIELDS:
            setattr(result, name, getattr(self, name) - getattr(reference, name))
        for name in self.SCALAR_FIELDS:
            setattr(result, name, getattr(self, name) - getattr(reference, name))
        return result

    def is_finite(self):
        return (all(getattr(self, name).is_finite() for name in self.VECTOR_FIELDS)
                and finite(*(getattr(self, name) for name in self.SCALAR_FIELDS)))

    @staticmethod
    def _spring_value(x, v, goal, omega, damping, h, steps):
        # Повреждённое значение не должно отравлять все последующие кадры.
        if not math.isfinite(x):
            x = goal if math.isfinite(goal) else 0.0
            v = 0.0
        if not math.isfinite(v):
            v = 0.0
        if not math.isfinite(goal):
            goal = x
        if omega <= 0.0 or not math.isfinite(omega):
            return x, v
        acceleration = omega * omega
        drag = 2.0 * damping * omega
        for _ in range(steps):
            v = (v + acceleration * h * (goal - x)) / (1.0 + drag * h)
            x += v * h
        return x, v

    @classmethod
    def spring(cls, current, motion, goal, rate, dt):
        """Продвинуть ``current`` и ``motion`` к ``goal`` и вернуть ``current``.

        Большой кадр делится на подшаги не длиннее примерно 1/240 секунды.
        Продолжительность кадра ограничена 50 мс, чтобы сворачивание окна не
        превращалось в резкий скачок всего скелета.
        """
        if not math.isfinite(dt) or dt <= 0.0:
            return current
        dt_safe = min(dt, 0.05)
        steps = max(1, int(math.ceil(dt_safe * 240.0)))
        h = dt_safe / steps
        base_rate = max(0.0, float(rate)) if math.isfinite(rate) else 0.0

        for name in cls.VECTOR_FIELDS:
            vector = getattr(current, name)
            velocity = getattr(motion, name)
            target = getattr(goal, name)
            omega = base_rate * cls.RATE_SCALE.get(name, 1.0)
            damping = cls.DAMPING.get(name, 0.8)
            values = []
            for axis in ('x', 'y', 'z'):
                value, speed = cls._spring_value(
                    getattr(vector, axis), getattr(velocity, axis),
                    getattr(target, axis), omega, damping, h, steps,
                )
                setattr(velocity, axis, speed)
                values.append(value)
            vector.set(*values)

        for name in cls.SCALAR_FIELDS:
            value, speed = cls._spring_value(
                float(getattr(current, name)), float(getattr(motion, name)),
                float(getattr(goal, name)),
                base_rate * cls.RATE_SCALE.get(name, 1.0),
                cls.DAMPING.get(name, 0.8), h, steps,
            )
            setattr(current, name, value)
            setattr(motion, name, speed)
        return current

    @staticmethod
    def _limit_vector(vector, low=-180.0, high=180.0):
        vector.set(*(clamp(component, low, high)
                     for component in vector.components()))

    @staticmethod
    def _limit_distance(joint, anchor, maximum):
        delta = joint - anchor
        distance = delta.length()
        if distance > maximum and distance > 0.0:
            limited = anchor + delta * (maximum / distance)
            joint.set(*limited.components())

    def clamp_safe(self):
        """Ограничить параметры и предельное взаимное удаление суставов."""
        if not self.is_finite():
            # Обычно сюда попасть нельзя: spring очищает отдельные компоненты.
            # Полный сброс — последний барьер перед будущим renderer'ом.
            fallback = Pose.rest()
            for name in self.VECTOR_FIELDS:
                if not getattr(self, name).is_finite():
                    setattr(self, name, getattr(fallback, name).copy())
            for name in self.SCALAR_FIELDS:
                if not math.isfinite(float(getattr(self, name))):
                    setattr(self, name, getattr(fallback, name))

        for name in self.VECTOR_FIELDS:
            self._limit_vector(getattr(self, name))

        self.head_yaw = wrap_angle(self.head_yaw)
        self.head_roll = wrap_angle(self.head_roll)
        self.roll_x = wrap_angle(self.roll_x)
        self.roll_y = wrap_angle(self.roll_y)
        self.head_pitch = clamp(self.head_pitch, -1.2, 1.2)
        self.ear_back = clamp(self.ear_back, -0.15, 1.0)
        self.tail_up = clamp(self.tail_up, -1.4, 1.5)
        self.tail_curl = clamp(self.tail_curl, -0.2, 1.2)
        self.tail_side = clamp(self.tail_side, -1.2, 1.2)
        self.tail_side_curl = clamp(self.tail_side_curl, -1.0, 1.0)
        self.lift = clamp(self.lift, -30.0, 60.0)
        self.hip_radius = clamp(self.hip_radius, 4.0, 32.0)
        self.chest_radius = clamp(self.chest_radius, 4.0, 32.0)
        self.eye_open = clamp01(self.eye_open)
        self.mouth = clamp01(self.mouth)
        self.tuck = clamp01(self.tuck)
        self.squash = clamp(self.squash, -0.22, 0.2)
        self.tail_wave = clamp(self.tail_wave, -1.5, 1.5)
        self.beard_pitch = clamp(self.beard_pitch, -0.6, 0.6)
        self.beard_roll = clamp(self.beard_roll, -0.5, 0.5)
        self.fur_swing = clamp(self.fur_swing, -0.7, 0.7)

        self._limit_distance(self.chest, self.hip, 90.0)
        self._limit_distance(self.head, self.chest, 80.0)
        self._limit_distance(self.front_left, self.chest, 100.0)
        self._limit_distance(self.front_right, self.chest, 100.0)
        self._limit_distance(self.hind_left, self.hip, 100.0)
        self._limit_distance(self.hind_right, self.hip, 100.0)
        self._limit_distance(self.tail_base, self.hip, 70.0)
        return self
