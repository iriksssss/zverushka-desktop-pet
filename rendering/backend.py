# -*- coding: utf-8 -*-
"""Фабрика backend'ов и локальный PNG fallback."""
import logging

from PySide6.QtCore import QRectF

from sprites import PetSprites
from .sprite_backend import SpriteBackend
from .textured_backend import TexturedPetBackend

logger = logging.getLogger(__name__)
TEXTURED_PETS = frozenset(('hamster', 'cat', 'terrier'))


class FallbackVisualBackend:
    """Выполнить процедурный кадр, а при ошибке сохранить PNG-рендер.

    Ожидаемо ещё не перенесённые действия используют PNG только на этот кадр.
    Настоящая ошибка отключает повреждённый backend до явного ``reset`` —
    повторных неудачных попыток инициализации каждый кадр не происходит.
    """

    def __init__(self, primary, fallback):
        self.primary = primary
        self.fallback = fallback
        self.failed = False

    def reset(self, pet):
        self.fallback.reset(pet)
        try:
            self.primary.reset(pet)
            self.failed = False
        except Exception:
            self.failed = True
            logger.exception('Не удалось перезапустить procedural backend для %s', pet)

    def render(self, state):
        if self.failed:
            return self.fallback.render(state)
        try:
            return self.primary.render(state)
        except NotImplementedError:
            # На этапе 3 остальные действия продолжают работать через PNG.
            return self.fallback.render(state)
        except Exception:
            self.failed = True
            logger.exception('Ошибка procedural backend; включён PNG fallback')
            return self.fallback.render(state)

    def maximum_bounds(self, pet, height):
        if self.failed:
            return self.fallback.maximum_bounds(pet, height)
        try:
            return self.primary.maximum_bounds(pet, height)
        except Exception:
            self.failed = True
            logger.exception('Ошибка габаритов procedural backend; включён PNG fallback')
            return self.fallback.maximum_bounds(pet, height)

    def clear_cache(self):
        self.primary.clear_cache()
        self.fallback.clear_cache()

    def dispose(self):
        self.primary.dispose()
        self.fallback.dispose()

    # Совместимость старых диагностических методов Pet.
    def pose_scale(self, name):
        return self.fallback.pose_scale(name)

    def pick_sheet(self, state):
        return self.fallback.pick_sheet(state)

    def pick_base_sheet(self, state):
        return self.fallback.pick_base_sheet(state)


def create_backend(pet, mode='procedural', sprites=None):
    """Создать активный текстурный rig или исходный ``sprites`` fallback."""
    if mode not in ('sprites', 'procedural'):
        raise ValueError('Неизвестный визуальный режим: %s' % mode)
    sprites = sprites if sprites is not None else PetSprites(pet)
    fallback = SpriteBackend(sprites)
    if mode == 'sprites':
        return fallback
    if pet not in TEXTURED_PETS:
        logger.warning('Процедурный rig для %s ещё не готов; используется PNG', pet)
        return fallback
    try:
        return FallbackVisualBackend(TexturedPetBackend(pet, fallback), fallback)
    except Exception:
        logger.exception('Не удалось создать procedural backend; используется PNG')
        return fallback
