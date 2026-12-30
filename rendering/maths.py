# -*- coding: utf-8 -*-
"""Небольшие числовые примитивы для движения без зависимости от Qt."""
from dataclasses import dataclass
import math

PI = math.pi
TAU = math.pi * 2.0


def clamp(value, low, high):
    return max(low, min(high, value))


def clamp01(value):
    return clamp(value, 0.0, 1.0)


def lerp(a, b, t):
    return a + (b - a) * t


def frac(value):
    return value - math.floor(value)


def smooth(value):
    """Плавная S-образная функция на отрезке [0, 1]."""
    t = clamp01(value)
    return t * t * (3.0 - 2.0 * t)


def wrap_angle(value):
    """Нормализовать угол в [-pi, pi) без потери направления поворота."""
    return (value + PI) % TAU - PI


def exponential_approach(current, target, rate, dt):
    """Фрейм-независимое экспоненциальное сглаживание."""
    return current + (target - current) * (1.0 - math.exp(-rate * dt))


def finite(*values):
    return all(math.isfinite(float(v)) for v in values)


@dataclass
class Vec3:
    """Изменяемый вектор; каждая Pose владеет собственными экземплярами."""

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0

    def copy(self):
        return Vec3(self.x, self.y, self.z)

    def components(self):
        return (self.x, self.y, self.z)

    def set(self, x, y, z):
        self.x, self.y, self.z = float(x), float(y), float(z)
        return self

    def is_finite(self):
        return finite(self.x, self.y, self.z)

    def length(self):
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)

    def __add__(self, other):
        return Vec3(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vec3(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, value):
        return Vec3(self.x * value, self.y * value, self.z * value)

    __rmul__ = __mul__
