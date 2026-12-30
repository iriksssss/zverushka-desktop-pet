# -*- coding: utf-8 -*-
"""Общие контракты визуальных backend'ов.

Backend получает неизменяемое состояние и возвращает один готовый кадр тела.
Частицы, облачко и игровые объекты остаются в Pet.paint().
"""
from dataclasses import dataclass
from typing import Optional, Protocol, Tuple

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage


@dataclass(frozen=True)
class VisualState:
    """Состояние, необходимое для выбора или построения одного кадра."""

    pet: str
    action: str
    face: str
    direction: int
    body_frame: float
    base_height: float
    adventure_pose: Optional[str] = None
    blink_suffix: str = ''             # '', 'half' или 'blink'
    eat_progress: Optional[float] = None  # направленная последовательность v1.2.1
    dt: float = 1.0 / 60.0
    distance: float = 0.0              # фактически пройденный путь за кадр
    speed: float = 0.0                 # горизонтальная скорость, px/s
    tempo: float = 1.0                 # 0 — полная пауза движения


@dataclass(frozen=True)
class BodyFrame:
    """Готовое тело и его геометрия в системе координат Pet."""

    name: str
    image: QImage
    center_x: float
    height: float
    pad_bottom: int = 0
    anchor: Optional[QPointF] = None
    bounds: Optional[QRectF] = None
    head_top: Optional[QPointF] = None
    mouth: Optional[QPointF] = None
    front_paws: Optional[Tuple[QPointF, QPointF]] = None
    grab_point: Optional[QPointF] = None
    support_points: Optional[Tuple[QPointF, ...]] = None
    # True: Pet.paint() применяет прежние bob/rotation. False: движение уже
    # содержится в числовой позе и не должно применяться второй раз.
    legacy_motion: bool = True


# Имя из ТЗ сохранено как псевдоним совместимого контракта первого этапа.
RenderedFrame = BodyFrame


class PetVisualBackend(Protocol):
    """Полный интерфейс визуального backend и жизненного цикла ресурсов."""

    def reset(self, pet: str) -> None:
        ...

    def render(self, state: VisualState) -> BodyFrame:
        ...

    def maximum_bounds(self, pet: str, height: float) -> QRectF:
        ...

    def clear_cache(self) -> None:
        ...

    def dispose(self) -> None:
        ...


VisualBackend = PetVisualBackend
