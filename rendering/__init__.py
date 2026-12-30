# -*- coding: utf-8 -*-
"""Движение Cat Cursor поверх неизменных исходных PNG питомцев."""

from .contracts import BodyFrame, PetVisualBackend, RenderedFrame, VisualState
from .sprite_backend import SpriteBackend
from .maths import Vec3
from .pose import Pose
from .clips import CLIP_SPECS, ClipContext, ClipSpec, stride_for
from .animator import MotionAnimator
from .adapter import DesktopMotionAdapter, clip_for_action
from .textured_backend import TexturedPetBackend
from .skin_deformation import SkinDeformation
from .backend import FallbackVisualBackend, create_backend

__all__ = [
    'BodyFrame', 'RenderedFrame', 'VisualState', 'PetVisualBackend',
    'SpriteBackend', 'Vec3', 'Pose', 'CLIP_SPECS', 'ClipContext', 'ClipSpec',
    'stride_for', 'MotionAnimator', 'DesktopMotionAdapter', 'clip_for_action',
    'TexturedPetBackend', 'SkinDeformation', 'FallbackVisualBackend',
    'create_backend',
]
