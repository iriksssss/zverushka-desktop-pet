# -*- coding: utf-8 -*-
"""Полнота контракта backend, переключение и фактические данные движения."""
import os
import sys
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from brain import Brain  # noqa: E402
from pet import Pet  # noqa: E402
from rendering import (  # noqa: E402
    FallbackVisualBackend, SpriteBackend, VisualState, create_backend,
)
from sprites import PetSprites  # noqa: E402

app = QApplication.instance() or QApplication([])


def visual_state(action='sit'):
    return VisualState('cat', action, 'normal', 1, 0.0, 142.0,
                       dt=1 / 60, distance=0.0, speed=0.0)


class BackendFactoryTest(unittest.TestCase):
    def test_pet_defaults_to_procedural_mode(self):
        pet = Pet(Brain())
        self.assertEqual(pet.visual_mode, 'procedural')

    def test_sprite_backend_has_full_lifecycle_and_frame_contract(self):
        backend = create_backend('cat', 'sprites')
        self.assertIsInstance(backend, SpriteBackend)
        frame = backend.render(visual_state())
        for field in ('anchor', 'bounds', 'head_top', 'mouth', 'front_paws',
                      'grab_point', 'support_points'):
            self.assertIsNotNone(getattr(frame, field), field)
        self.assertTrue(frame.legacy_motion)
        bounds = backend.maximum_bounds('cat', 142.0)
        self.assertLess(bounds.left(), 0.0)
        self.assertGreater(bounds.right(), 0.0)
        self.assertLess(bounds.top(), 0.0)
        backend.reset('cat')
        backend.clear_cache()
        backend.dispose()

    def test_procedural_request_uses_png_when_opengl_is_unavailable(self):
        brain = Brain()
        brain.action = 'sit'
        brain.face = 'happy'
        pet = Pet(brain)
        pet.sprites = PetSprites('cat')
        pet.pos = QPointF(230.0, 310.0)
        pet.px_walked = 17.0
        before = (brain.action, brain.face, pet.pos, pet.px_walked)

        with self.assertLogs('rendering.backend', level='ERROR'):
            backend = pet.set_visual_mode('procedural')
        self.assertIsInstance(backend, SpriteBackend)
        frame = backend.render(pet._visual_state())
        self.assertTrue(frame.legacy_motion)
        self.assertIsNotNone(frame.support_points)
        self.assertEqual((brain.action, brain.face, pet.pos, pet.px_walked), before)
        self.assertGreater(pet.edge_pad(), 16.0)
        self.assertGreaterEqual(pet.top_clearance(), pet.base_h)

        brain.action = 'fall'
        fallback = backend.render(pet._visual_state())
        self.assertTrue(fallback.legacy_motion)
        self.assertEqual(brain.action, 'fall')
        self.assertEqual(pet.pos, before[2])

        brain.action = 'sit'
        sprite = pet.set_visual_mode('sprites')
        self.assertIsInstance(sprite, SpriteBackend)
        self.assertEqual((brain.action, brain.face, pet.pos, pet.px_walked), before)

    def test_all_species_fall_back_to_png_without_opengl(self):
        for pet_name in ('hamster', 'cat', 'terrier'):
            with self.subTest(pet=pet_name):
                with self.assertLogs('rendering.backend', level='ERROR'):
                    backend = create_backend(pet_name, 'procedural')
                self.assertIsInstance(backend, SpriteBackend)
                state = VisualState(pet_name, 'sit', 'happy', 1, 0.0, 142.0,
                                    dt=1 / 60, distance=0.0, speed=0.0)
                frame = backend.render(state)
                self.assertTrue(frame.legacy_motion)
                self.assertIsNotNone(frame.support_points)

    def test_artificially_broken_gl_initialization_returns_png(self):
        def broken_factory():
            raise RuntimeError('искусственный сбой OpenGL')

        with mock.patch('rendering.backend.TexturedPetBackend',
                        side_effect=broken_factory):
            with self.assertLogs('rendering.backend', level='ERROR'):
                backend = create_backend('cat', 'procedural')
        self.assertIsInstance(backend, SpriteBackend)
        self.assertTrue(backend.render(visual_state()).legacy_motion)

    def test_unavailable_species_uses_sprite_fallback(self):
        with self.assertLogs('rendering.backend', level='WARNING'):
            backend = create_backend('unknown', 'procedural')
        self.assertIsInstance(backend, SpriteBackend)

    def test_unexpected_error_is_logged_and_not_retried_every_frame(self):
        class BrokenBackend:
            def __init__(self):
                self.calls = 0

            def render(self, state):
                self.calls += 1
                raise RuntimeError('test renderer failure')

            def reset(self, pet):
                pass

            def maximum_bounds(self, pet, height):
                raise RuntimeError('test bounds failure')

            def clear_cache(self):
                pass

            def dispose(self):
                pass

        broken = BrokenBackend()
        backend = FallbackVisualBackend(broken, SpriteBackend(PetSprites('cat')))
        with self.assertLogs('rendering.backend', level='ERROR'):
            first = backend.render(visual_state())
        second = backend.render(visual_state())
        self.assertEqual(broken.calls, 1)
        self.assertTrue(backend.failed)
        self.assertEqual(first.name, second.name)
        self.assertIsNotNone(backend.maximum_bounds('cat', 142.0))

    def test_visual_state_contains_actual_dt_distance_speed_and_tempo(self):
        brain = Brain()
        brain.action = 'walk'
        brain.tempo = 0.5
        pet = Pet(brain)
        pet.sprites = PetSprites('cat')
        pet.base_h = 142.0
        pet.speed = 60.0
        pet.pos = QPointF(200.0, 300.0)
        pet.reset_animation()
        pet.move(0.1)
        pet.tick(0.1, 300.0, 0.0, 500.0)
        state = pet._visual_state()
        self.assertAlmostEqual(state.dt, 0.1)
        self.assertAlmostEqual(state.distance, 3.0)
        self.assertAlmostEqual(state.speed, 30.0)
        self.assertEqual(state.tempo, 0.5)

    def test_invalid_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            create_backend('cat', 'unknown')


if __name__ == '__main__':
    unittest.main()
