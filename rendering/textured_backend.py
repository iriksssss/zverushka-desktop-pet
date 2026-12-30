# -*- coding: utf-8 -*-
"""Процедурное движение исходных PNG без замены их художественного рисунка."""
from dataclasses import replace

from PySide6.QtCore import QPointF

from .adapter import clip_for_action
from .animator import MotionAnimator
from .clips import ClipContext, target_pose
from .frame_cache import FrameCache
from .qt_skin_renderer import QtSkinRenderer
from .skin_deformation import SkinDeformation


class TexturedPetBackend:
    """Исходный sprite — текстура; MotionAnimator управляет только её сеткой."""

    def __init__(self, pet, sprite_backend, renderer=None):
        self.pet = pet
        self.sprites = sprite_backend
        self.animator = MotionAnimator(pet)
        self.renderer = renderer if renderer is not None else QtSkinRenderer()
        self.cache = FrameCache(capacity=128)
        self.rendered_frames = 0
        self.last_deformation = SkinDeformation.identity(pet=pet)

    def reset(self, pet):
        if pet != self.pet:
            raise ValueError('Текстурный backend нельзя сбросить в другой вид: %s' % pet)
        self.animator.reset()
        self.sprites.reset(pet)
        self.cache.clear()
        self.last_deformation = SkinDeformation.identity(pet=pet)

    def maximum_bounds(self, pet, height):
        # Пространственные границы и hit-test остаются прежними.
        return self.sprites.maximum_bounds(pet, height)

    def clear_cache(self):
        self.cache.clear()
        self.renderer.clear_cache()

    def dispose(self):
        self.cache.clear()
        self.renderer.dispose()

    def _deformation(self, state):
        if state.tempo <= 0.0:
            return SkinDeformation.identity(state.direction, self.pet)
        clip = ('idle' if state.action == 'idle'
                else clip_for_action(state.action, state.adventure_pose))
        self.animator.request(clip)
        pose = self.animator.update(state)
        # Базовая PNG уже содержит текущее действие и фазу. Деформируем только
        # отклонение пружины, дыхание и вторичное движение, а не абсолютную позу.
        reference = target_pose(clip, ClipContext(
            pet=self.pet, face=state.face, t=self.animator.t, time=0.0,
            phase=self.animator.phase, velocity=0.0, turn_rate=0.0, push=0.0,
            blink_suffix=state.blink_suffix,
        ))
        residual = SkinDeformation.between(
            pose, reference, self.animator.view_direction, self.pet)
        dynamic = SkinDeformation.from_dynamic(
            self.animator.dynamic, self.animator.view_direction, self.pet,
            self.animator.turn_amount,
        )
        return residual.merged(dynamic)

    def render(self, state):
        if state.pet != self.pet:
            raise ValueError('Текстурный backend поддерживает только %s' % self.pet)
        deformation = self._deformation(state)
        reference_state = state
        if state.tempo > 0.0 and deformation.direction != state.direction:
            reference_state = replace(state, direction=deformation.direction)
        reference = self.sprites.render(reference_state)
        self.last_deformation = deformation
        key = (self.pet, reference.name, state.action, state.face,
               deformation.direction,
               reference.image.width(), reference.image.height(),
               deformation.cache_key())
        image = self.cache.get(key)
        if image is None:
            image = self.renderer.render(reference.image, deformation)
            self.cache.put(key, image)
            self.rendered_frames += 1
        def moved(point):
            if point is None:
                return None
            x, y = deformation.transform(point.x(), point.y(),
                                         image.width(), image.height())
            return QPointF(x, y)

        paws = (tuple(moved(point) for point in reference.front_paws)
                if reference.front_paws is not None else None)
        supports = (tuple(moved(point) for point in reference.support_points)
                    if reference.support_points is not None else None)
        return replace(
            reference, name='%s_gl_%s' % (self.pet, state.action),
            image=image, legacy_motion=False, anchor=moved(reference.anchor),
            head_top=moved(reference.head_top), mouth=moved(reference.mouth),
            front_paws=paws, grab_point=moved(reference.grab_point),
            support_points=supports)
