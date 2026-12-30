# -*- coding: utf-8 -*-
"""Малая пружинная деформация исходного пиксельного изображения."""
from dataclasses import dataclass
import math

from .maths import clamp


def _soft_limit(value, limit):
    """Ограничение без плоских участков и излома скорости на границе."""
    return limit * math.tanh(value / limit)


_FIELD_LIMITS = {
    'squash': 0.07, 'roll': 0.085, 'head_roll': 0.13, 'head_pitch': 0.15,
    'head_x': 3.8, 'head_z': 3.4, 'chest_z': 2.8, 'lift': 4.0,
    'tail': 0.18, 'tail_side': 4.0, 'front_swing': 4.5,
    'front_lift': 3.2, 'hind_swing': 4.5, 'hind_lift': 3.2,
    'ear': 3.0, 'beard': 1.8, 'fur': 1.7,
}


@dataclass(frozen=True)
class SkinDeformation:
    """Отклонение от исходной PNG-позы, а не новая абсолютная поза.

    PNG остаётся единственным источником рисунка. Скалярные смещения ниже
    выражены в пикселях готового кадра, кроме безразмерных ``squash``, ``roll``
    и ``tail``. Нулевое отклонение всегда даёт исходную сетку без искажений.
    """

    squash: float = 0.0
    roll: float = 0.0
    head_roll: float = 0.0
    head_x: float = 0.0
    head_z: float = 0.0
    chest_z: float = 0.0
    tail: float = 0.0
    direction: int = 1
    lift: float = 0.0
    head_pitch: float = 0.0
    tail_side: float = 0.0
    front_swing: float = 0.0
    front_lift: float = 0.0
    hind_swing: float = 0.0
    hind_lift: float = 0.0
    ear: float = 0.0
    beard: float = 0.0
    fur: float = 0.0
    turn: float = 0.0
    pet: str = 'cat'

    @classmethod
    def identity(cls, direction=1, pet='cat'):
        return cls(direction=-1 if direction < 0 else 1, pet=pet)

    @classmethod
    def between(cls, pose, reference, direction=1, pet='cat'):
        def delta(name, axis=None):
            if axis is None:
                return getattr(pose, name) - getattr(reference, name)
            return (getattr(getattr(pose, name), axis)
                    - getattr(getattr(reference, name), axis))

        def pair_delta(left, right, axis):
            return (delta(left, axis) + delta(right, axis)) * 0.5

        return cls(
            squash=clamp(delta('squash') * 0.45, -0.055, 0.055),
            roll=clamp(delta('roll_y') * 0.32, -0.055, 0.055),
            head_roll=clamp(delta('head_roll') * 0.4, -0.08, 0.08),
            head_pitch=clamp(delta('head_pitch') * 0.35, -0.10, 0.10),
            head_x=clamp(delta('head', 'x') * 0.16, -2.6, 2.6),
            head_z=clamp(delta('head', 'z') * 0.16, -2.6, 2.6),
            chest_z=clamp(delta('chest', 'z') * 0.12, -1.5, 1.5),
            lift=clamp(delta('lift') * 0.10, -1.5, 3.0),
            tail=clamp(delta('tail_up') * 0.09 + delta('tail_wave') * 0.05,
                       -0.09, 0.09),
            tail_side=clamp(delta('tail_side') * 2.2
                            + delta('tail_side_curl') * 1.1, -2.6, 2.6),
            front_swing=clamp(pair_delta('front_left', 'front_right', 'x')
                              * 0.13, -2.6, 2.6),
            front_lift=clamp(pair_delta('front_left', 'front_right', 'z')
                             * 0.11, -1.2, 2.4),
            hind_swing=clamp(pair_delta('hind_left', 'hind_right', 'x')
                             * 0.13, -2.6, 2.6),
            hind_lift=clamp(pair_delta('hind_left', 'hind_right', 'z')
                            * 0.11, -1.2, 2.4),
            ear=clamp(delta('ear_back') * 2.2, -2.0, 2.0),
            beard=clamp(delta('beard_pitch') * 2.4
                        + delta('beard_roll') * 1.2, -1.6, 1.6)
            if pet == 'terrier' else 0.0,
            fur=clamp(delta('fur_swing') * 2.0, -1.5, 1.5)
            if pet == 'terrier' else 0.0,
            direction=-1 if direction < 0 else 1,
            pet=pet,
        )

    @classmethod
    def from_dynamic(cls, motion, direction=1, pet='cat', turn=0.0):
        """Перенести непрерывную часть позы в заметное, но мягкое смещение.

        В отличие от ``between`` здесь входом является уже вычисленная разность
        активной и нейтральной поз. Ближняя передняя и задняя лапы берутся
        раздельно: усреднение противофазных лап раньше обнуляло сам шаг.
        """
        return cls(
            squash=_soft_limit(motion.squash * 0.85, _FIELD_LIMITS['squash']),
            roll=_soft_limit(motion.roll_y * 0.65 + motion.roll_x * 0.50,
                             _FIELD_LIMITS['roll']),
            head_roll=_soft_limit(motion.head_roll * 0.85,
                                  _FIELD_LIMITS['head_roll']),
            head_pitch=_soft_limit(motion.head_pitch * 0.55,
                                   _FIELD_LIMITS['head_pitch']),
            head_x=_soft_limit(motion.head.x * 0.65, _FIELD_LIMITS['head_x']),
            head_z=_soft_limit(motion.head.z * 0.95, _FIELD_LIMITS['head_z']),
            chest_z=_soft_limit((motion.chest.z + motion.hip.z) * 0.32,
                                _FIELD_LIMITS['chest_z']),
            lift=_soft_limit(motion.lift * 0.35, _FIELD_LIMITS['lift']),
            tail=_soft_limit(motion.tail_up * 0.55 + motion.tail_wave * 0.24,
                             _FIELD_LIMITS['tail']),
            tail_side=_soft_limit(
                motion.tail_side * 1.5 + motion.tail_side_curl * 0.8,
                _FIELD_LIMITS['tail_side']),
            front_swing=_soft_limit(motion.front_left.x * 0.42,
                                    _FIELD_LIMITS['front_swing']),
            front_lift=_soft_limit(motion.front_left.z * 0.28,
                                   _FIELD_LIMITS['front_lift']),
            hind_swing=_soft_limit(motion.hind_left.x * 0.42,
                                   _FIELD_LIMITS['hind_swing']),
            hind_lift=_soft_limit(motion.hind_left.z * 0.28,
                                  _FIELD_LIMITS['hind_lift']),
            ear=_soft_limit(motion.ear_back * 1.8, _FIELD_LIMITS['ear']),
            beard=_soft_limit(motion.beard_pitch * 2.4 + motion.beard_roll * 1.2,
                              _FIELD_LIMITS['beard']) if pet == 'terrier' else 0.0,
            fur=_soft_limit(motion.fur_swing * 2.0, _FIELD_LIMITS['fur'])
            if pet == 'terrier' else 0.0,
            direction=-1 if direction < 0 else 1,
            turn=clamp(turn, 0.0, 1.0),
            pet=pet,
        )

    def merged(self, dynamic):
        """Сложить переход и живое движение с общим мягким ограничением."""
        values = {
            name: _soft_limit(getattr(self, name) + getattr(dynamic, name), limit)
            for name, limit in _FIELD_LIMITS.items()
        }
        return SkinDeformation(
            **values, direction=dynamic.direction, pet=self.pet,
            turn=max(self.turn, dynamic.turn),
        )

    def _motion_values(self):
        return (
            self.squash, self.roll, self.head_roll, self.head_pitch,
            self.head_x, self.head_z, self.chest_z, self.lift,
            self.tail, self.tail_side, self.front_swing, self.front_lift,
            self.hind_swing, self.hind_lift, self.ear, self.beard, self.fur,
            self.turn,
        )

    def cache_key(self):
        return tuple(round(value * 10000.0) for value in self._motion_values()) \
            + (self.direction, self.pet)

    def transform(self, x, y, width, height):
        return self.transform_row((x,), y, width, height)[0]

    def transform_row(self, xs, y, width, height):
        """Деформировать строку узлов, повторно используя общие параметры.

        Формулы каждой точки совпадают с исходным ``transform``. Значения,
        зависящие только от Y, вычисляются один раз для всей строки сетки.
        """
        values = self._motion_values()
        if not any(values):
            return [(float(x), float(y)) for x in xs]
        (squash, roll, head_roll, head_pitch, head_x, head_z, chest_z, lift,
         tail, tail_side, front_swing, front_lift, hind_swing, hind_lift,
         ear, beard, fur, turn) = values
        direction = self.direction
        anchor_x = width * 0.5
        anchor_y = float(height)
        safe_width = max(width, 1.0)
        turn_scale = 1.0 - 0.18 * turn
        ny = (anchor_y - y) / max(height, 1.0)
        ground = max(0.0, min(1.0, (ny - 0.02) / 0.16))
        upper = max(0.0, min(1.0, (ny - 0.38) / 0.42))

        # Общие для строки коэффициенты корпуса и головы.
        squash_x = 1.0 - squash * ground
        squash_y = 1.0 + squash * 0.45 * ground
        lift_ground = lift * ground
        angle = roll * ground
        angle_cos, angle_sin = math.cos(angle), math.sin(angle)
        head_offset_x = direction * head_x * upper
        head_offset_y = head_z * upper + chest_z * ground
        head_angle = head_roll * upper
        head_cos, head_sin = math.cos(head_angle), math.sin(head_angle)
        pivot_y = height * 0.34
        head_pitch_scale = head_pitch * height * 0.04
        ear_weight = max(0.0, min(1.0, (ny - 0.68) / 0.24))
        ear_offset_x = direction * ear * ear_weight
        ear_offset_y = abs(ear) * 0.20 * ear_weight
        tail_row = max(0.0, min(1.0, ny / 0.12))
        tail_upper = 0.35 + 0.65 * upper
        tail_scale = tail * height * 0.55
        beard_row = max(0.0, min(1.0, (ny - 0.34) / 0.20))
        beard_cap = 1.0 - max(0.0, min(1.0, (ny - 0.82) / 0.15))
        fur_row = max(0.0, min(1.0, (ny - 0.12) / 0.25))
        fur_upper = 1.0 - upper * 0.4
        legs = max(0.0, min(1.0, (0.52 - ny) / 0.34)) \
            * max(0.0, min(1.0, ny / 0.07))

        transformed = []
        for x in xs:
            source_x = anchor_x + (x - anchor_x) * turn_scale
            nx = (source_x - anchor_x) / safe_width
            forward = nx * direction
            front = max(0.0, min(1.0, (forward + 0.02) / 0.38))
            rear = max(0.0, min(1.0, (-forward + 0.02) / 0.38))

            # Ограниченный squash, подъём и наклон корпуса. Цвета не меняются.
            px = anchor_x + (source_x - anchor_x) * squash_x
            py = anchor_y + (y - anchor_y) * squash_y
            py -= lift_ground
            dx = px - anchor_x
            dy = py - anchor_y
            px = anchor_x + dx * angle_cos - dy * angle_sin
            py = anchor_y + dx * angle_sin + dy * angle_cos

            # Голова движется как часть того же растрового рисунка.
            px += head_offset_x
            py -= head_offset_y
            dx = px - anchor_x
            dy = py - pivot_y
            px = anchor_x + dx * head_cos - dy * head_sin * 0.35
            py = pivot_y + dx * head_sin * 0.35 + dy
            py += head_pitch_scale * front * upper

            # Уши отклоняются назад с задержкой пружины, не сдвигая всё тело.
            px -= ear_offset_x
            py += ear_offset_y

            # Хвост: мягкая задняя область, усиленная ближе к кончику.
            tail_weight = rear * tail_row * tail_upper
            px += direction * tail_side * tail_weight
            py -= tail_scale * tail_weight

            # Борода и клочки шерсти терьера имеют собственные медленные пружины.
            beard_weight = front * beard_row * beard_cap
            px += direction * beard * 0.20 * beard_weight
            py += beard * beard_weight
            fur_weight = (0.30 + 0.70 * rear) * fur_row * fur_upper
            px -= direction * fur * 0.35 * fur_weight
            py += abs(fur) * 0.25 * fur_weight

            # Нижний конец опоры неподвижен; движение плавно нарастает выше него.
            px += direction * front_swing * front * legs
            py -= front_lift * front * legs
            px += direction * hind_swing * rear * legs
            py -= hind_lift * rear * legs
            transformed.append((px, py))
        return transformed
