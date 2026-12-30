# -*- coding: utf-8 -*-
"""Существующий PNG-рендер, выделенный в самостоятельный backend.

Логика выбора, масштаба и выравнивания намеренно совпадает с прежней
реализацией Pet: этот модуль является базой для поэтапной замены графики,
а не новым визуальным режимом.
"""
from PySide6.QtCore import QPointF, QRectF

from sprites import (PetSprites, POSE_SCALE, _content_bbox, base_pose_name,
                     clear_caches, get_aligned)
from .contracts import BodyFrame


class SpriteBackend:
    """Выбирает и подготавливает PNG-кадр выбранного питомца."""

    def __init__(self, sprites):
        self.sprites = sprites

    def reset(self, pet):
        if pet != self.sprites.pet:
            self.sprites = PetSprites(pet)

    def maximum_bounds(self, pet, height):
        """Максимальные габариты PNG в координатах относительно опоры."""
        if pet != self.sprites.pet:
            return SpriteBackend(PetSprites(pet)).maximum_bounds(pet, height)
        S = self.sprites
        names = set(S.WALK + S.SIT + S.SLEEP + S.REACT_ALL +
                    S.ADVENTURE_ALL + S.BLINK_ALL)
        max_width = 32.0
        max_height = float(height)
        for name in names:
            x0, y0, x1, y1 = _content_bbox(S.pet, name)
            source_h = max(1, y1 - y0 + 1)
            scale = self.pose_scale(name)
            max_width = max(max_width, (x1 - x0 + 1) / source_h * height * scale)
            max_height = max(max_height, height * scale)
        return QRectF(-max_width / 2.0, -max_height, max_width, max_height)

    def clear_cache(self):
        clear_caches()

    def dispose(self):
        # QImage и общий кэш принадлежат sprites.py; отдельных ресурсов нет.
        pass

    def pose_scale(self, name):
        """Вернуть прежнюю визуальную поправку размера конкретной позы."""
        scales = POSE_SCALE.get(self.sprites.pet, {})
        return scales.get(base_pose_name(self.sprites.pet, name), 1.0)

    def pick_base_sheet(self, state):
        return self._pick_base_sheet(state)

    def pick_sheet(self, state):
        """Поза тела не меняется при моргании: веки рисуются локально."""
        return self._pick_base_sheet(state)

    def _pick_base_sheet(self, state):
        """Выбрать полное тело; эмоция по-прежнему вшита в позу PNG."""
        S = self.sprites
        a = state.action
        f = state.face
        n = int(state.body_frame)
        if a in ('walk', 'run'):
            sheet = S.GAIT
            return sheet, n % len(sheet)
        if a == 'sleep':
            return S.SLEEP, n % len(S.SLEEP)
        if a == 'fall':
            return S.FALL, n % len(S.FALL)
        if a == 'hang':
            sheet = S.ADVENTURE['hang_bottom' if state.adventure_pose == 'bottom'
                                else 'hang_side']
            return sheet, n % len(sheet)
        if a in ('climb', 'lounge'):
            sheet = S.ADVENTURE[a]
            return sheet, n % len(sheet)
        if a == 'eat':
            sheet = S.ADVENTURE['eat']
            if state.eat_progress is None:
                return sheet, n % len(sheet)
            # Направленная последовательность v1.2.1: взять, держать,
            # поднести ко рту и съесть; не зацикливать новую печеньку.
            t = max(0.0, min(1.0, state.eat_progress))
            if t < 0.12:
                idx = 0
            elif t < 0.62:
                idx = min(1, len(sheet) - 1)
            elif t < 0.80:
                idx = min(2, len(sheet) - 1)
            else:
                idx = len(sheet) - 1
            return sheet, idx
        if a in S.REACT:
            sheet = S.REACT[a]
            return sheet, n % len(sheet)
        if a in ('lonely', 'shy'):
            sheet = S.SIDE.get(f) or S.SIDE.get('lonely') or S.SIT
            return sheet, n % len(sheet)
        if a == 'sit':
            if f in S.FRONT:
                sheet = S.FRONT[f]
            elif f in S.SIDE:
                sheet = S.SIDE[f]
            else:
                sheet = S.SIT
                return sheet, [0, min(1, len(sheet) - 1)][n % 2]
            return sheet, n % len(sheet)
        return S.SIT, 0

    def render(self, state):
        """Вернуть кадр с прежними размером, центром и базовой линией."""
        sheet, idx = self._pick_base_sheet(state)
        name = sheet[idx]
        body_h = state.base_height * self.pose_scale(name)
        image, center_x, pad_bottom = get_aligned(
            self.sprites.pet, name, int(body_h), state.direction < 0,
            blink=state.blink_suffix)
        direction = -1 if state.direction < 0 else 1
        return BodyFrame(
            name=name, image=image, center_x=center_x, height=body_h,
            pad_bottom=pad_bottom,
            anchor=QPointF(center_x, body_h + pad_bottom),
            bounds=QRectF(0.0, 0.0, image.width(), image.height()),
            head_top=QPointF(center_x, 0.0),
            # Геометрические ориентиры в локальных координатах текущего PNG.
            # Pet использует их для печеньки, поэтому она следует за позой,
            # а не вычисляется независимо от выбранного изображения.
            mouth=QPointF(center_x + direction * body_h * 0.31, body_h * 0.32),
            front_paws=(QPointF(center_x + direction * body_h * 0.10,
                                body_h * 0.62),
                        QPointF(center_x + direction * body_h * 0.14,
                                body_h * 0.62)),
            grab_point=QPointF(center_x, body_h * 0.45),
            support_points=(QPointF(center_x, body_h),),
            legacy_motion=True,
        )
