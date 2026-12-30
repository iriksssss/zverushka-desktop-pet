# -*- coding: utf-8 -*-
"""OpenGL skinned-PNG проверки; запускать с PET_RUN_GL_TESTS=1."""
import ctypes
import gc
import hashlib
import math
import os
import sys
import time
import unittest
from pathlib import Path

RUN_GL = os.environ.get('PET_RUN_GL_TESTS') == '1'
os.environ.setdefault('QT_QPA_PLATFORM', 'windows' if RUN_GL else 'offscreen')
sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from brain import Brain  # noqa: E402
from pet import Pet  # noqa: E402
from rendering import (  # noqa: E402
    FallbackVisualBackend, Pose, SkinDeformation, SpriteBackend,
    TexturedPetBackend, VisualState, create_backend,
)
from rendering.qt_skin_renderer import QtSkinRenderer  # noqa: E402
from rendering.skin_deformation import _FIELD_LIMITS  # noqa: E402
from sprites import PetSprites  # noqa: E402

app = QApplication.instance() or QApplication([])

PETS = ('cat', 'hamster', 'terrier')
ACTIONS = ('idle', 'walk', 'run', 'sit', 'sleep', 'jump', 'crouch', 'stretch',
           'grabbed', 'fall', 'hang', 'climb', 'lounge', 'eat')
FACES = ('normal', 'happy', 'loved', 'curious', 'surprised', 'shy',
         'lonely', 'angry', 'sleepy', 'content', 'playful', 'dragged')


def state(pet, action='sit', **changes):
    values = dict(pet=pet, action=action, face='normal', direction=1,
                  body_frame=0.0, base_height=142.0,
                  adventure_pose='bottom' if action == 'hang' else 'top',
                  dt=1.0 / 60.0, distance=0.0, speed=0.0, tempo=1.0)
    values.update(changes)
    return VisualState(**values)


def digest(image):
    return hashlib.sha256(image.constBits().tobytes()[:image.sizeInBytes()]).hexdigest()


def assert_same_image(test, expected, actual):
    test.assertEqual(expected.size(), actual.size())
    test.assertEqual(expected.format(), actual.format())
    a = expected.constBits().tobytes()[:expected.sizeInBytes()]
    b = actual.constBits().tobytes()[:actual.sizeInBytes()]
    test.assertEqual(a, b)


@unittest.skipUnless(RUN_GL, 'Реальный GL прогоняется отдельно под Windows')
class TexturedGLTest(unittest.TestCase):
    def test_every_static_action_face_direction_is_pixel_identical(self):
        comparisons = 0
        for pet in PETS:
            backend = TexturedPetBackend(pet, SpriteBackend(PetSprites(pet)))
            for action in ACTIONS:
                for face in FACES:
                    for direction in (-1, 1):
                        current = state(pet, action, face=face,
                                        direction=direction, tempo=0.0,
                                        body_frame=1.7)
                        expected = backend.sprites.render(current)
                        actual = backend.render(current)
                        with self.subTest(pet=pet, action=action, face=face,
                                          direction=direction):
                            assert_same_image(self, expected.image, actual.image)
                            self.assertEqual(actual.name, '%s_gl_%s' % (pet, action))
                            self.assertFalse(actual.legacy_motion)
                            self.assertEqual(actual.anchor, expected.anchor)
                            self.assertEqual(actual.support_points,
                                             expected.support_points)
                        comparisons += 1
            backend.dispose()
        print('Pixel-identical textured frames:', comparisons)

    def test_all_animated_actions_render_without_fallback(self):
        for pet in PETS:
            backend = create_backend(pet, 'procedural')
            self.assertIsInstance(backend, FallbackVisualBackend)
            self.assertIsInstance(backend.primary, TexturedPetBackend)
            for action in ACTIONS:
                for index in range(6):
                    frame = backend.render(state(
                        pet, action, body_frame=float(index),
                        distance=2.0 if action in ('walk', 'run') else 0.0,
                        speed=120.0 if action in ('walk', 'run') else 0.0))
                    self.assertEqual(frame.name, '%s_gl_%s' % (pet, action))
                    self.assertFalse(frame.image.isNull())
                self.assertFalse(backend.failed, (pet, action))
            backend.dispose()

    def test_spring_deformation_changes_pixels_not_artwork_source(self):
        for pet in PETS:
            backend = TexturedPetBackend(pet, SpriteBackend(PetSprites(pet)))
            changed = False
            for index in range(45):
                current = state(pet, 'walk', body_frame=index * 0.25,
                                distance=2.0, speed=120.0)
                expected = backend.sprites.render(current)
                actual = backend.render(current)
                changed |= digest(expected.image) != digest(actual.image)
            with self.subTest(pet=pet):
                self.assertTrue(changed)
                self.assertNotEqual(backend.last_deformation.cache_key(),
                                    SkinDeformation.identity().cache_key())
            backend.dispose()

    def test_walk_has_visible_continuous_body_and_separate_leg_motion(self):
        for pet in PETS:
            backend = TexturedPetBackend(pet, SpriteBackend(PetSprites(pet)))
            tracks = {name: [] for name in
                      ('front_swing', 'hind_swing', 'head_z', 'tail_side')}
            for index in range(120):
                backend.render(state(pet, 'walk', body_frame=index * 0.25,
                                     distance=2.0, speed=120.0))
                for name in tracks:
                    tracks[name].append(getattr(backend.last_deformation, name))
            with self.subTest(pet=pet):
                for name, values in tracks.items():
                    self.assertTrue(all(math.isfinite(value) for value in values))
                    self.assertGreater(max(values) - min(values), 0.05, name)
                self.assertGreater(max(tracks['front_swing'])
                                   - min(tracks['front_swing']), 0.5)
                self.assertGreater(max(tracks['hind_swing'])
                                   - min(tracks['hind_swing']), 0.5)
            backend.dispose()

    def test_dynamic_skin_is_softly_limited_and_turn_is_continuous(self):
        motion = Pose.zero()
        for name in Pose.VECTOR_FIELDS:
            getattr(motion, name).set(10000.0, -10000.0, 10000.0)
        for name in Pose.SCALAR_FIELDS:
            setattr(motion, name, 10000.0)
        deformation = SkinDeformation.from_dynamic(
            motion, direction=-1, pet='terrier', turn=0.5)
        self.assertTrue(all(math.isfinite(value)
                            for value in deformation._motion_values()))
        for name, limit in _FIELD_LIMITS.items():
            self.assertLessEqual(abs(getattr(deformation, name)), limit)
        self.assertEqual(deformation.turn, 0.5)
        self.assertEqual(deformation.direction, -1)
        self.assertEqual(SkinDeformation.identity(-1, 'terrier').turn, 0.0)
        first = SkinDeformation.from_dynamic(Pose.zero(), turn=0.49)
        second = SkinDeformation.from_dynamic(Pose.zero(), turn=0.50)
        a = first.transform(30.0, 70.0, 120.0, 140.0)
        b = second.transform(30.0, 70.0, 120.0, 140.0)
        self.assertGreater(math.dist(a, b), 0.0)
        self.assertLess(math.dist(a, b), 0.06)

    def test_secondary_fields_reach_skin_and_pause_is_identity(self):
        pose = Pose.rest()
        reference = Pose.rest()
        pose.front_left.x += 7.0
        pose.front_right.x += 5.0
        pose.hind_left.z += 4.0
        pose.hind_right.z += 6.0
        pose.ear_back = 0.5
        pose.tail_side = 0.4
        pose.beard_pitch = 0.3
        pose.fur_swing = -0.25
        deformation = SkinDeformation.between(pose, reference, pet='terrier')
        for name in ('front_swing', 'hind_lift', 'ear', 'tail_side',
                     'beard', 'fur'):
            self.assertNotEqual(getattr(deformation, name), 0.0, name)
        moved = deformation.transform(30.0, 80.0, 120.0, 140.0)
        self.assertNotEqual(moved, (30.0, 80.0))
        identity = SkinDeformation.identity(direction=-1, pet='terrier')
        self.assertEqual(identity.transform(30.0, 80.0, 120.0, 140.0),
                         (30.0, 80.0))
        # Самая нижняя опора не смещается даже при сильной позе.
        floor = deformation.transform(60.0, 140.0, 120.0, 140.0)
        self.assertAlmostEqual(floor[0], 60.0)
        self.assertAlmostEqual(floor[1], 140.0)

    def test_scales_and_dpi_are_pixel_identical_in_bind_pose(self):
        for pet in PETS:
            backend = TexturedPetBackend(pet, SpriteBackend(PetSprites(pet)))
            for height in (56.8, 142.0, 355.0, 142.0, 177.5, 213.0, 284.0):
                current = state(pet, 'sit', face='happy', tempo=0.0,
                                base_height=height)
                expected = backend.sprites.render(current)
                actual = backend.render(current)
                with self.subTest(pet=pet, height=height):
                    assert_same_image(self, expected.image, actual.image)
            backend.dispose()

    def test_light_dark_alpha_and_premultiplied_channels(self):
        for pet in PETS:
            backend = TexturedPetBackend(pet, SpriteBackend(PetSprites(pet)))
            frame = backend.render(state(pet, 'sit', tempo=0.0))
            self.assertEqual(frame.image.format(),
                             QImage.Format.Format_ARGB32_Premultiplied)
            raw = frame.image.constBits().tobytes()[:frame.image.sizeInBytes()]
            for offset in range(0, len(raw), 4):
                b, g, r, a = raw[offset:offset + 4]
                self.assertLessEqual(max(b, g, r), a + 1)
            backend.dispose()

    def test_cache_fbo_reuse_and_idempotent_dispose(self):
        backend = TexturedPetBackend('cat', SpriteBackend(PetSprites('cat')))
        paused = state('cat', 'sit', tempo=0.0)
        first = backend.render(paused)
        second = backend.render(paused)
        self.assertEqual(backend.cache.hits, 1)
        self.assertEqual(backend.rendered_frames, 1)
        second.image.fill(Qt.GlobalColor.transparent)
        third = backend.render(paused)
        assert_same_image(self, first.image, third.image)
        renderer = backend.renderer
        fbo = renderer.fbo
        program_id = renderer.program.programId()
        renderer.render(first.image, SkinDeformation.identity())
        self.assertIs(renderer.fbo, fbo)
        self.assertEqual(renderer.program.programId(), program_id)
        backend.dispose()
        backend.dispose()
        with self.assertRaises(RuntimeError):
            renderer.render(first.image, SkinDeformation.identity())

    def test_factory_switch_does_not_touch_brain_or_position(self):
        brain = Brain()
        brain.action = 'sit'
        brain.face = 'happy'
        pet = Pet(brain)
        pet.sprites = PetSprites('cat')
        pet.pos = QPointF(230.0, 310.0)
        pet.px_walked = 17.0
        before = (brain.action, brain.face, pet.pos, pet.px_walked)
        backend = pet.visual_backend
        self.assertEqual(pet.visual_mode, 'procedural')
        self.assertIsInstance(backend, FallbackVisualBackend)
        frame = backend.render(pet._visual_state())
        self.assertEqual(frame.name, 'cat_gl_sit')
        self.assertEqual((brain.action, brain.face, pet.pos, pet.px_walked), before)
        for action in ('fall', 'hang', 'climb', 'lounge', 'eat'):
            brain.action = action
            frame = backend.render(pet._visual_state())
            self.assertEqual(frame.name, 'cat_gl_' + action)
            self.assertFalse(backend.failed)
        pet.set_visual_mode('sprites')
        self.assertIsInstance(pet.visual_backend, SpriteBackend)

    def test_release_eat_progress_is_preserved_in_textured_mode(self):
        expected_names = ('adv_eat_0', 'adv_eat_0', 'adv_eat_1',
                          'adv_eat_2', 'adv_eat_3', 'adv_eat_3')
        for pet in PETS:
            backend = create_backend(pet, 'procedural')
            self.assertIsInstance(backend, FallbackVisualBackend)
            for progress, expected_name in zip(
                    (None, 0.0, 0.2, 0.75, 0.9, 1.0), expected_names):
                current = state(pet, 'eat', face='happy', tempo=0.0,
                                eat_progress=progress)
                reference = backend.fallback.render(current)
                actual = backend.render(current)
                with self.subTest(pet=pet, progress=progress):
                    self.assertEqual(reference.name, expected_name)
                    assert_same_image(self, reference.image, actual.image)
                    self.assertFalse(backend.failed)
                active = backend.render(state(
                    pet, 'eat', face='happy', eat_progress=progress))
                self.assertFalse(active.image.isNull())
                self.assertFalse(backend.failed)
            backend.dispose()

    def test_release_pet_paint_integration_and_overlays(self):
        for pet_name in PETS:
            brain = Brain()
            pet = Pet(brain)
            pet.sprites = PetSprites(pet_name)
            pet.base_h = 142.0
            backend = pet.set_visual_mode('procedural')
            self.assertIsInstance(backend, FallbackVisualBackend)
            for action in ACTIONS:
                brain.action = action
                brain.face = 'happy'
                pet.adventure_pose = 'bottom' if action == 'hang' else None
                pet.eat_progress = 0.75 if action == 'eat' else None
                pet.pos = QPointF(250.0, 250.0 if action == 'hang' else 400.0)
                pet.say('Проверка', 5.0)
                image = QImage(500, 500, QImage.Format.Format_ARGB32_Premultiplied)
                image.fill(Qt.GlobalColor.transparent)
                painter = QPainter(image)
                pet.paint(painter)
                painter.end()
                with self.subTest(pet=pet_name, action=action):
                    raw = image.constBits().tobytes()[:image.sizeInBytes()]
                    self.assertTrue(any(raw[3::4]))
                    self.assertFalse(backend.failed)
            pet.set_visual_mode('sprites')

    def test_repeated_pet_switching_has_bounded_resources(self):
        from ctypes import wintypes

        class MemoryCounters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD),
                        ('PageFaultCount', wintypes.DWORD)] + [
                            (name, ctypes.c_size_t) for name in (
                                'PeakWorkingSetSize', 'WorkingSetSize',
                                'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage',
                                'QuotaPeakNonPagedPoolUsage',
                                'QuotaNonPagedPoolUsage', 'PagefileUsage',
                                'PeakPagefileUsage')]

        def working_set():
            counters = MemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            get_current = ctypes.windll.kernel32.GetCurrentProcess
            get_current.restype = wintypes.HANDLE
            get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
            get_memory.restype = wintypes.BOOL
            get_memory.argtypes = [wintypes.HANDLE,
                                   ctypes.POINTER(MemoryCounters), wintypes.DWORD]
            ok = get_memory(get_current(), ctypes.byref(counters), counters.cb)
            self.assertTrue(ok)
            return counters.WorkingSetSize

        brain = Brain()
        pet = Pet(brain)
        pet.sprites = PetSprites('cat')
        pet.set_visual_mode('procedural')
        samples = []
        for cycle in range(30):
            for pet_name in PETS:
                pet.sprites = PetSprites(pet_name)
                backend = pet.visual_backend
                self.assertIsInstance(backend, FallbackVisualBackend)
                for action in ('sit', 'walk', 'sleep', 'eat'):
                    frame = backend.render(state(
                        pet_name, action, body_frame=float(cycle),
                        eat_progress=0.5 if action == 'eat' else None,
                        distance=2.0 if action == 'walk' else 0.0,
                        speed=120.0 if action == 'walk' else 0.0))
                    self.assertFalse(frame.image.isNull())
                    self.assertFalse(backend.failed)
                primary = backend.primary
                self.assertLessEqual(len(primary.cache), 128)
                self.assertLessEqual(len(primary.renderer.textures), 24)
                del backend, primary
            gc.collect()
            if cycle >= 5:
                samples.append(working_set() / (1024.0 * 1024.0))
            backends = sum(isinstance(obj, TexturedPetBackend)
                           for obj in gc.get_objects())
            renderers = sum(isinstance(obj, QtSkinRenderer)
                            for obj in gc.get_objects())
            self.assertEqual(backends, 1)
            self.assertEqual(renderers, 1)
        # Сравниваем медианы половин после прогрева: одноразовые аллокации Qt
        # не считаются утечкой, но устойчивый рост должен остановить релиз.
        middle = len(samples) // 2
        first = sorted(samples[:middle])[middle // 2]
        second = sorted(samples[middle:])[(len(samples) - middle) // 2]
        print('Texture switch working set: %.1f -> %.1f MiB; samples=%d'
              % (first, second, len(samples)))
        self.assertLess(second - first, 24.0)
        pet.set_visual_mode('sprites')

    def test_frame_time_p95_is_reported(self):
        for pet in PETS:
            backend = TexturedPetBackend(pet, SpriteBackend(PetSprites(pet)))
            samples = []
            for index in range(100):
                current = state(pet, 'walk', body_frame=index * 0.25,
                                distance=2.0, speed=120.0)
                started = time.perf_counter()
                backend.render(current)
                samples.append((time.perf_counter() - started) * 1000.0)
            samples.sort()
            p95 = samples[int(len(samples) * 0.95) - 1]
            print('Textured GL p95 %s: %.3f ms; mean: %.3f ms'
                  % (pet, p95, sum(samples) / len(samples)))
            self.assertLess(p95, 8.0)
            backend.dispose()


if __name__ == '__main__':
    unittest.main()
