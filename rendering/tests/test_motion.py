# -*- coding: utf-8 -*-
"""Расчётные проверки этапа 2 без подключения процедурной графики."""
from dataclasses import replace
import math
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from rendering import (  # noqa: E402
    CLIP_SPECS, DesktopMotionAdapter, MotionAnimator, Pose, Vec3,
    VisualState, clip_for_action, stride_for,
)
from rendering.maths import exponential_approach, smooth, wrap_angle  # noqa: E402
from rendering.clips import ClipContext, target_pose  # noqa: E402


def state_for(pet='cat', action='walk', **changes):
    values = dict(
        pet=pet, action=action, face='normal', direction=1,
        body_frame=0.0, base_height=142.0, dt=1.0 / 60.0,
        distance=0.0, speed=0.0, tempo=1.0,
    )
    values.update(changes)
    return VisualState(**values)


class MathsAndPoseTest(unittest.TestCase):
    def test_angles_smoothing_and_vectors(self):
        self.assertAlmostEqual(wrap_angle(3.0 * math.pi), -math.pi)
        self.assertAlmostEqual(wrap_angle(-3.0 * math.pi), -math.pi)
        self.assertAlmostEqual(wrap_angle(0.4), 0.4)
        self.assertEqual(smooth(-1.0), 0.0)
        self.assertEqual(smooth(2.0), 1.0)
        self.assertAlmostEqual(smooth(0.5), 0.5)
        a = Vec3(1.0, 2.0, 3.0)
        b = Vec3(-2.0, 1.0, 0.5)
        self.assertEqual((a + b).components(), (-1.0, 3.0, 3.5))
        self.assertEqual((a - b).components(), (3.0, 1.0, 2.5))
        self.assertEqual((a * 2.0).components(), (2.0, 4.0, 6.0))
        self.assertAlmostEqual(a.length(), math.sqrt(14.0))
        copied = a.copy()
        copied.x = 99.0
        self.assertEqual(a.x, 1.0)

    def test_exponential_approach_is_frame_independent(self):
        one = exponential_approach(0.0, 10.0, 9.0, 0.2)
        two = exponential_approach(0.0, 10.0, 9.0, 0.1)
        two = exponential_approach(two, 10.0, 9.0, 0.1)
        self.assertAlmostEqual(one, two, places=12)
        self.assertGreater(one, 0.0)
        self.assertLess(one, 10.0)

    def test_pose_copy_owns_all_vectors(self):
        original = Pose.rest()
        copied = original.copy()
        for name in Pose.VECTOR_FIELDS:
            self.assertIsNot(getattr(original, name), getattr(copied, name))
        copied.head.x += 20.0
        copied.front_left.z = -100.0
        self.assertNotEqual(original.head.x, copied.head.x)
        self.assertEqual(original.front_left.z, 5.0)
        self.assertNotEqual(Pose.zero().head.z, Pose.rest().head.z)

    def test_pose_delta_is_complete_and_owns_its_vectors(self):
        reference = Pose.rest()
        changed = reference.copy()
        changed.head.x += 7.0
        changed.front_left.z -= 3.0
        changed.tail_side += 0.4
        delta = changed.delta_from(reference)
        self.assertAlmostEqual(delta.head.x, 7.0)
        self.assertAlmostEqual(delta.head.z, 0.0)
        self.assertAlmostEqual(delta.front_left.z, -3.0)
        self.assertAlmostEqual(delta.tail_side, 0.4)
        for name in Pose.VECTOR_FIELDS:
            self.assertIsNot(getattr(delta, name), getattr(changed, name))
            self.assertIsNot(getattr(delta, name), getattr(reference, name))
        delta.head.x = 99.0
        self.assertEqual(changed.head.x, reference.head.x + 7.0)
        self.assertNotEqual(reference.head.x, 99.0)

    def test_spring_converges_without_shared_motion(self):
        current = Pose.zero()
        motion = Pose.zero()
        goal = Pose.rest()
        for _ in range(360):
            Pose.spring(current, motion, goal, 19.0, 1.0 / 60.0)
            current.clamp_safe()
        self.assertTrue(current.is_finite())
        self.assertTrue(motion.is_finite())
        for name in Pose.VECTOR_FIELDS:
            for actual, expected in zip(getattr(current, name).components(),
                                        getattr(goal, name).components()):
                self.assertAlmostEqual(actual, expected, delta=0.03)
        for name in Pose.SCALAR_FIELDS:
            self.assertAlmostEqual(getattr(current, name), getattr(goal, name),
                                   delta=0.03)

    def test_large_dt_and_nonfinite_motion_remain_safe(self):
        current = Pose.rest()
        motion = Pose.zero()
        goal = Pose.rest()
        goal.head.set(90.0, 40.0, 100.0)
        goal.squash = 4.0
        goal.eye_open = -3.0
        for index in range(100):
            if index == 10:
                motion.head.x = float('nan')
            Pose.spring(current, motion, goal, 34.0, 5.0)
            current.clamp_safe()
            self.assertTrue(current.is_finite())
            self.assertTrue(motion.is_finite())
            self.assertGreaterEqual(current.eye_open, 0.0)
            self.assertLessEqual(current.eye_open, 1.0)
            self.assertGreaterEqual(current.squash, -0.22)
            self.assertLessEqual(current.squash, 0.2)

    def test_zero_dt_does_not_integrate(self):
        current = Pose.rest()
        motion = Pose.zero()
        before = current.copy()
        Pose.spring(current, motion, Pose.zero(), 20.0, 0.0)
        self.assertEqual(current, before)
        self.assertEqual(motion, Pose.zero())


class AnimatorTest(unittest.TestCase):
    def assert_safe_pose(self, pose):
        self.assertTrue(pose.is_finite())
        self.assertGreaterEqual(pose.eye_open, 0.0)
        self.assertLessEqual(pose.eye_open, 1.0)
        self.assertGreaterEqual(pose.tuck, 0.0)
        self.assertLessEqual(pose.tuck, 1.0)
        self.assertGreaterEqual(pose.squash, -0.22)
        self.assertLessEqual(pose.squash, 0.2)
        for joint, anchor, limit in (
            ('chest', 'hip', 90.0), ('head', 'chest', 80.0),
            ('front_left', 'chest', 100.0),
            ('front_right', 'chest', 100.0),
            ('hind_left', 'hip', 100.0), ('hind_right', 'hip', 100.0),
            ('tail_base', 'hip', 70.0),
        ):
            distance = (getattr(pose, joint) - getattr(pose, anchor)).length()
            self.assertLessEqual(distance, limit + 1e-7)

    def test_repeated_request_and_restart(self):
        animator = MotionAnimator('cat')
        animator.request('walk')
        animator.update(state_for(distance=8.0, speed=80.0))
        phase = animator.phase
        t = animator.t
        animator.request('walk')
        self.assertEqual(animator.phase, phase)
        self.assertEqual(animator.t, t)
        animator.update(state_for(distance=0.0, speed=80.0))
        self.assertEqual(animator.phase, phase)
        self.assertGreater(animator.t, t)
        animator.request('walk', restart=True)
        self.assertEqual(animator.t, 0.0)
        self.assertEqual(animator.phase, phase)  # разворот не ломает цикл лап

    def test_tempo_zero_freezes_pose_phase_time_and_springs(self):
        animator = MotionAnimator('hamster')
        animator.request('run')
        animator.update(state_for(pet='hamster', action='run',
                                  distance=4.0, speed=150.0))
        snapshot = (animator.pose.copy(), animator.motion.copy(),
                    animator.dynamic.copy(), animator.dynamic_motion.copy(),
                    animator.time, animator.t, animator.phase, animator.velocity,
                    animator.heading, animator.turn_rate, animator.push,
                    animator.gait_strength)
        for _ in range(10):
            frozen = animator.update(state_for(
                pet='hamster', action='run', distance=100.0, speed=500.0,
                tempo=0.0, face='happy', blink_suffix='blink'))
            self.assertEqual(frozen, snapshot[0])
        current = (animator.pose, animator.motion, animator.dynamic,
                   animator.dynamic_motion, animator.time, animator.t,
                   animator.phase, animator.velocity, animator.heading,
                   animator.turn_rate, animator.push, animator.gait_strength)
        self.assertEqual(current, snapshot)

    def test_walk_phase_uses_actual_distance(self):
        still = MotionAnimator('cat')
        moving = MotionAnimator('cat')
        still.request('walk')
        moving.request('walk')
        still.update(state_for(distance=0.0, speed=100.0))
        stride = stride_for('cat', 'walk', 142.0)
        moving.update(state_for(distance=stride / 2.0, speed=100.0))
        self.assertEqual(still.phase, 0.0)
        self.assertAlmostEqual(moving.phase, 0.5)
        phase = moving.phase
        for _ in range(5):
            moving.update(state_for(distance=0.0, speed=0.0))
            self.assertEqual(moving.phase, phase)

    def test_stopping_settles_feet_without_resetting_phase(self):
        animator = MotionAnimator('cat')
        animator.request('run')
        for _ in range(90):
            animator.update(state_for(action='run', distance=3.0, speed=180.0))
        phase = animator.phase
        self.assertGreater(animator.gait_strength, 0.9)
        for _ in range(120):
            animator.update(state_for(action='run', distance=0.0, speed=0.0))
            self.assertTrue(animator.dynamic.is_finite())
            self.assertTrue(animator.dynamic_motion.is_finite())
        self.assertEqual(animator.phase, phase)
        self.assertAlmostEqual(animator.gait_strength, 0.0, places=5)
        for name in ('front_left', 'front_right', 'hind_left', 'hind_right'):
            self.assertAlmostEqual(getattr(animator.pose, name).z, 5.0, delta=0.03)
            self.assertAlmostEqual(getattr(animator.dynamic, name).z, 0.0, delta=0.03)

    def test_actual_distance_is_not_scaled_by_tempo_twice(self):
        normal = MotionAnimator('cat')
        slowed = MotionAnimator('cat')
        normal.request('walk')
        slowed.request('walk')
        normal.update(state_for(distance=12.0, tempo=1.0, dt=0.02))
        slowed.update(state_for(distance=12.0, tempo=0.5, dt=0.02))
        self.assertAlmostEqual(slowed.phase, normal.phase)
        self.assertAlmostEqual(slowed.time, normal.time * 0.5)

    def test_direction_change_preserves_phase_and_limits_turn(self):
        animator = MotionAnimator('terrier')
        animator.request('run')
        for _ in range(30):
            animator.update(state_for(pet='terrier', action='run', direction=1,
                                      distance=3.0, speed=180.0))
        phase = animator.phase
        for _ in range(60):
            animator.update(state_for(pet='terrier', action='run', direction=-1,
                                      distance=3.0, speed=180.0))
            self.assertLessEqual(abs(animator.turn_rate), 8.0 + 1e-7)
            self.assertTrue(math.isfinite(animator.heading))
        expected_phase = (phase + 60 * 3.0
                          / stride_for('terrier', 'run', 142.0)) % 1.0
        self.assertAlmostEqual(animator.phase, expected_phase)
        self.assertAlmostEqual(animator.heading, -math.pi, delta=1e-7)

    def test_turn_has_intermediate_view_instead_of_instant_flip(self):
        animator = MotionAnimator('cat')
        animator.request('walk')
        for _ in range(30):
            animator.update(state_for(direction=1, distance=2.0, speed=100.0))
        phase = animator.phase
        animator.update(state_for(direction=-1, distance=2.0, speed=100.0))
        self.assertEqual(animator.view_direction, 1)
        maximum_turn = animator.turn_amount
        directions = {animator.view_direction}
        for _ in range(30):
            animator.update(state_for(direction=-1, distance=2.0, speed=100.0))
            maximum_turn = max(maximum_turn, animator.turn_amount)
            directions.add(animator.view_direction)
            self.assertLessEqual(abs(animator.turn_rate), 8.0 + 1e-7)
        self.assertGreater(maximum_turn, 0.95)
        self.assertEqual(directions, {-1, 1})
        self.assertEqual(animator.view_direction, -1)
        expected = (phase + 31 * 2.0 / stride_for('cat', 'walk', 142.0)) % 1.0
        self.assertAlmostEqual(animator.phase, expected)

    def test_face_and_blink_do_not_restart_action(self):
        adapter = DesktopMotionAdapter('cat')
        for _ in range(10):
            adapter.update(state_for(action='sit'))
        animator = adapter.animator
        t = animator.t
        phase = animator.phase
        pose = adapter.update(state_for(action='sit', face='happy',
                                        blink_suffix='half'))
        self.assertEqual(animator.clip, 'sit')
        self.assertGreater(animator.t, t)
        self.assertEqual(animator.phase, phase)
        self.assertLessEqual(pose.eye_open, 0.45)
        before_face_t = animator.t
        animator.set_face('angry')
        self.assertEqual(animator.t, before_face_t)

    def test_breathing_is_present_in_every_clip_and_after_one_shots(self):
        for pet in ('hamster', 'cat', 'terrier'):
            for name, spec in CLIP_SPECS.items():
                with self.subTest(pet=pet, clip=name):
                    context = ClipContext(
                        pet=pet, face='sleepy' if name == 'sleep' else 'normal',
                        t=spec.duration or 0.3, time=0.20, phase=0.0)
                    first = target_pose(name, context)
                    second = target_pose(name, replace(context, time=0.80))
                    self.assertNotAlmostEqual(first.chest.z, second.chest.z)
                    self.assertNotAlmostEqual(first.head.z, second.head.z)
                    self.assertNotAlmostEqual(first.chest_radius,
                                              second.chest_radius)

    def test_all_desktop_actions_all_pets_are_finite(self):
        actions = ('walk', 'run', 'sit', 'sleep', 'jump', 'crouch', 'stretch',
                   'grabbed', 'fall', 'climb', 'lounge', 'eat')
        cases = [(action, None) for action in actions]
        cases.extend((('hang', 'side'), ('hang', 'bottom')))
        for pet in ('hamster', 'cat', 'terrier'):
            for action, adventure_pose in cases:
                with self.subTest(pet=pet, action=action, pose=adventure_pose):
                    adapter = DesktopMotionAdapter(pet)
                    for frame in range(90):
                        face = 'happy' if frame >= 35 else 'normal'
                        blink = 'half' if frame == 50 else ''
                        pose = adapter.update(state_for(
                            pet=pet, action=action, face=face,
                            adventure_pose=adventure_pose,
                            direction=-1 if frame > 45 else 1,
                            dt=0.2 if frame % 17 == 0 else 1.0 / 60.0,
                            distance=2.0 if action in ('walk', 'run', 'climb') else 0.0,
                            speed=120.0 if action in ('walk', 'run') else 0.0,
                            blink_suffix=blink,
                        ))
                        self.assert_safe_pose(pose)
                        self.assertTrue(adapter.animator.dynamic.is_finite())
                        self.assertTrue(adapter.animator.dynamic_motion.is_finite())
                        self.assertTrue(math.isfinite(adapter.animator.gait_strength))
                    expected = clip_for_action(action, adventure_pose)
                    self.assertEqual(adapter.animator.clip, expected)

    def test_one_shot_durations_finish_and_clamp(self):
        for name in ('jump', 'crouch', 'stretch', 'wake'):
            with self.subTest(clip=name):
                animator = MotionAnimator('cat')
                animator.request(name)
                for _ in range(100):
                    pose = animator.update(state_for(action='sit', dt=0.05))
                    self.assert_safe_pose(pose)
                self.assertTrue(animator.finished)
                self.assertEqual(animator.t, CLIP_SPECS[name].duration)

    def test_adapter_special_mappings_and_unknown_action(self):
        self.assertEqual(clip_for_action('grabbed'), 'carried')
        self.assertEqual(clip_for_action('fall'), 'airborne')
        self.assertEqual(clip_for_action('hang', 'side'), 'hang_side')
        self.assertEqual(clip_for_action('hang', 'bottom'), 'hang_bottom')
        with self.assertRaises(ValueError):
            clip_for_action('not-an-action')
        with self.assertRaises(ValueError):
            MotionAnimator().request('not-a-clip')

    def test_returned_pose_is_an_independent_snapshot(self):
        animator = MotionAnimator('cat')
        first = animator.update(state_for(action='sit'))
        first.head.x = 999.0
        second = animator.update(state_for(action='sit'))
        self.assertNotEqual(second.head.x, 999.0)
        self.assertNotEqual(animator.pose.head.x, 999.0)


if __name__ == '__main__':
    unittest.main()
