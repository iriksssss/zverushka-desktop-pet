# -*- coding: utf-8 -*-
"""Проверки первого этапа: PNG backend не меняет существующий рендер."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from brain import Brain  # noqa: E402
from pet import Pet  # noqa: E402
from rendering import SpriteBackend, VisualState  # noqa: E402
from sprites import PetSprites, get_aligned, get_bitten_cookie  # noqa: E402

app = QApplication.instance() or QApplication([])


def alpha_area(image):
    alpha = image.convertToFormat(QImage.Format.Format_Alpha8)
    data = bytes(alpha.constBits())
    stride = alpha.bytesPerLine()
    return sum(data[y * stride + x] > 8
               for y in range(alpha.height()) for x in range(alpha.width()))


class SpriteBackendTest(unittest.TestCase):
    def test_direct_render_and_pet_compatibility_match(self):
        actions = ('walk', 'run', 'sit', 'sleep', 'jump', 'crouch',
                   'stretch', 'grabbed', 'fall', 'hang', 'climb', 'lounge', 'eat')
        faces = ('normal', 'happy', 'loved', 'curious', 'surprised', 'shy',
                 'lonely', 'angry', 'sleepy', 'content', 'playful')
        for pet_name in ('hamster', 'cat', 'terrier'):
            with self.subTest(pet=pet_name):
                brain = Brain()
                pet = Pet(brain)
                pet.set_visual_mode('sprites')
                pet.sprites = PetSprites(pet_name)
                pet.base_h = 142.0
                backend = SpriteBackend(pet.sprites)
                for action in actions:
                    for face in faces:
                        brain.action, brain.face = action, face
                        pet.adventure_pose = 'bottom' if action == 'hang' else None
                        state = pet._visual_state()
                        frame = backend.render(state)
                        sheet, idx = pet._pick_sheet()
                        self.assertEqual(frame.name, sheet[idx])
                        self.assertEqual(frame.image.height(), int(frame.height))
                        self.assertGreater(frame.image.width(), 0)
                        self.assertEqual(frame.pad_bottom, 0)

    def test_blink_preserves_body_frame_and_changes_open_eyes(self):
        for pet_name in ('hamster', 'cat', 'terrier'):
            with self.subTest(pet=pet_name):
                backend = SpriteBackend(PetSprites(pet_name))
                base = VisualState(pet_name, 'sit', 'normal', 1, 0, 120.0)
                half = VisualState(pet_name, 'sit', 'normal', 1, 0, 120.0,
                                   blink_suffix='half')
                closed = VisualState(pet_name, 'sit', 'normal', 1, 0, 120.0,
                                     blink_suffix='blink')
                base_frame = backend.render(base)
                half_frame = backend.render(half)
                closed_frame = backend.render(closed)
                self.assertEqual(half_frame.name, base_frame.name)
                self.assertEqual(closed_frame.name, base_frame.name)
                self.assertNotEqual(half_frame.image, base_frame.image)
                self.assertNotEqual(closed_frame.image, base_frame.image)
                self.assertNotEqual(half_frame.image, closed_frame.image)
                sleeping = VisualState(pet_name, 'sleep', 'sleepy', 1, 0, 120.0,
                                       blink_suffix='blink')
                sleeping_base = VisualState(pet_name, 'sleep', 'sleepy',
                                            1, 0, 120.0)
                self.assertEqual(backend.render(sleeping).image,
                                 backend.render(sleeping_base).image)

    def test_blink_timer_runs_for_every_action(self):
        pet = Pet(Brain())
        pet.sprites = PetSprites('hamster')
        for action in ('walk', 'run', 'sit', 'sleep', 'jump', 'crouch',
                       'stretch', 'grabbed', 'fall', 'hang', 'climb',
                       'lounge', 'eat'):
            with self.subTest(action=action):
                pet.brain.action = action
                pet.blink_left = 0.0
                pet.blink_in = 0.001
                pet._tick_blink(0.01)
                self.assertTrue(pet.blink_active())

    def test_cookie_bites_are_cumulative_without_scaling(self):
        for pet_name in ('hamster', 'cat', 'terrier'):
            with self.subTest(pet=pet_name):
                images = [get_bitten_cookie(pet_name, 'part_cookie', 40, stage)
                          for stage in range(6)]
                self.assertTrue(all(image.size() == images[0].size()
                                    for image in images))
                areas = [alpha_area(image) for image in images]
                self.assertTrue(all(later < earlier
                                    for earlier, later in zip(areas, areas[1:])),
                                areas)

    def test_hit_test_uses_actual_wide_frame_and_generous_margin(self):
        pet = Pet(Brain())
        pet.base_h = 100.0
        pet.pos = QPointF(300.0, 500.0)
        pet._hit_size = (180.0, 70.0)
        self.assertTrue(pet.contains(QPointF(300.0 + 90.0 + 15.0, 465.0)))
        self.assertFalse(pet.contains(QPointF(500.0, 465.0)))
        pet.adventure_pose = 'bottom'
        self.assertEqual(pet.footprint().top(), 500.0)
        self.assertTrue(pet.contains(QPointF(300.0, 565.0)))

    def test_cookie_uses_current_frame_mouth_and_paws(self):
        for pet_name in ('hamster', 'cat', 'terrier'):
            with self.subTest(pet=pet_name):
                brain = Brain()
                brain.action = 'eat'
                brain.direction = 1
                pet = Pet(brain)
                pet.set_visual_mode('sprites')
                pet.sprites = PetSprites(pet_name)
                pet.base_h = 142.0
                pet.pos = QPointF(300.0, 400.0)
                pet.eat_progress = 0.20
                frame = pet.visual_backend.render(pet._visual_state())
                held = pet._cookie_pose(400.0, frame)
                bx = pet.pos.x() - frame.center_x
                by = 400.0 - frame.height - frame.pad_bottom
                paw_x = (frame.front_paws[0].x() + frame.front_paws[1].x()) / 2
                self.assertAlmostEqual(held[0], bx + paw_x)
                pet.eat_progress = 0.86
                frame = pet.visual_backend.render(pet._visual_state())
                lifted = pet._cookie_pose(400.0, frame)
                bx = pet.pos.x() - frame.center_x
                by = 400.0 - frame.height - frame.pad_bottom
                self.assertAlmostEqual(lifted[0], bx + frame.mouth.x())
                self.assertAlmostEqual(lifted[1], by + frame.mouth.y())

    def test_assigning_sprites_rebinds_backend(self):
        pet = Pet(Brain())
        pet.set_visual_mode('sprites')
        pet.sprites = PetSprites('hamster')
        first = pet.visual_backend
        pet.sprites = PetSprites('cat')
        self.assertIsInstance(pet.visual_backend, SpriteBackend)
        self.assertIsNot(pet.visual_backend, first)
        self.assertEqual(pet.visual_backend.sprites.pet, 'cat')
        self.assertEqual(pet._visual_state().pet, 'cat')


if __name__ == '__main__':
    unittest.main()
