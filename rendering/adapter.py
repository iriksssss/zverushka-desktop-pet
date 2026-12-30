# -*- coding: utf-8 -*-
"""Адаптер существующих действий ``Brain`` к числовым клипам."""
from .animator import MotionAnimator


ACTION_TO_CLIP = {
    'walk': 'walk',
    'run': 'run',
    'sit': 'sit',
    'sleep': 'sleep',
    'jump': 'jump',
    'crouch': 'crouch',
    'stretch': 'stretch',
    'grabbed': 'carried',
    'fall': 'airborne',
    'climb': 'climb',
    'lounge': 'lounge',
    'eat': 'eat',
}


def clip_for_action(action, adventure_pose=None):
    """Перевести действие проекта в имя клипа, не меняя решение ``Brain``."""
    if action == 'hang':
        return 'hang_bottom' if adventure_pose == 'bottom' else 'hang_side'
    try:
        return ACTION_TO_CLIP[action]
    except KeyError as exc:
        raise ValueError('Неизвестное действие питомца: %s' % action) from exc


class DesktopMotionAdapter:
    """Тонкий входной адаптер, пригодный для будущего procedural backend."""

    def __init__(self, pet='cat', animator=None):
        self.animator = animator if animator is not None else MotionAnimator(pet)

    def update(self, state):
        self.animator.request(clip_for_action(state.action, state.adventure_pose))
        return self.animator.update(state)

    def reset(self):
        self.animator.reset()
