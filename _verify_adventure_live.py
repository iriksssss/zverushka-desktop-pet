# -*- coding: utf-8 -*-
"""Живая проверка оконного приключения без перемещения курсора."""
import ctypes
import os
import subprocess
import sys
import tempfile
import traceback
from ctypes import wintypes

sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QPointF, QRect, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

import app as app_module


class LiveCheck:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory()
        app_module.SETTINGS_PATH = os.path.join(self.temp.name, 'settings.json')
        # Живой тест не должен переписывать реальную автозагрузку пользователя.
        app_module.autostart_set = lambda *a, **k: None
        app_module.autostart_enabled = lambda *a, **k: True
        app_module.autostart_command_current = lambda *a, **k: ''
        self.app = QApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        self.win = app_module.PetWindow()
        self.win.show()
        self.dummy = None
        self.hwnd = None
        self.mode = None
        self.seen = set()
        self.shots = set()
        self.errors = []
        self.bottom_finished = False
        self.done = False
        self.timer = QTimer()
        self.timer.timeout.connect(self.drive)
        QTimer.singleShot(45000, lambda: self.finish(False, 'timeout'))

    def find_dummy(self):
        found = []
        user32 = ctypes.windll.user32
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, lp):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value == 'DummyTarget' and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
                return False
            return True

        user32.EnumWindows(proc(cb), 0)
        return found[0] if found else None

    def start(self):
        # Проверяем тот же launcher, который вызывается из меню ПКМ:
        # полный путь к Python и путь к скрипту передаются в кавычках.
        command = '"%s" "%s"' % (
            sys.executable, os.path.join(app_module.HERE, '_dummy_win.py'))
        self.dummy = app_module.launch_application(command)
        QTimer.singleShot(1800, self.start_side)

    def activate_dummy(self):
        """Дать тестовому окну фокус, при необходимости настоящим кликом."""
        user32 = ctypes.windll.user32
        rect = self.win._window_info(self.hwnd)
        user32.ShowWindow(self.hwnd, 9)
        user32.BringWindowToTop(self.hwnd)
        user32.SetForegroundWindow(self.hwnd)
        QApplication.processEvents()
        if self.win._is_foreground(self.hwnd) or not rect:
            return
        old = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(old))
        user32.SetCursorPos(int((rect[0] + rect[2]) / 2), int(rect[1] + 14))
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        user32.SetCursorPos(old.x, old.y)
        QApplication.processEvents()

    def start_side(self):
        self.hwnd = self.find_dummy()
        if not self.hwnd:
            self.finish(False, 'dummy window not found')
            return
        self.activate_dummy()
        if not self.win._is_foreground(self.hwnd):
            self.finish(False, 'dummy window is not foreground')
            return
        rect = self.win._window_info(self.hwnd)
        print('target', self.hwnd, rect, flush=True)
        self.win.floor_y = float(self.win._taskbar_top())
        self.win.pet.pos = QPointF(max(100, rect[0] - 300), self.win.floor_y)
        self.mode = 'side'
        self.seen.clear()
        if not self.win.start_window_adventure(self.hwnd, 'side'):
            self.finish(False, 'side scenario rejected')
            return
        self.timer.start(40)

    def start_bottom(self):
        self.activate_dummy()
        self.win._support = None
        self.win._walk_x = None
        self.win._fall = None
        self.win.floor_y = float(self.win._taskbar_top())
        rect = self.win._window_info(self.hwnd)
        self.win.pet.pos = QPointF((rect[0] + rect[2]) / 2, self.win.floor_y)
        self.win.brain.do('sit', 99.0, force=True)
        self.mode = 'bottom'
        self.seen.clear()
        self.shots.clear()
        if not self.win.start_window_adventure(self.hwnd, 'bottom'):
            self.finish(False, 'bottom scenario rejected')

    def shot(self, phase):
        if phase in self.shots:
            return
        self.shots.add(phase)
        QApplication.processEvents()
        screen = QGuiApplication.primaryScreen()
        image = screen.grabWindow(0).toImage()
        rect = self.win._window_info(self.hwnd)
        if rect:
            box = QRect(int(rect[0] - 180), int(rect[1] - 100),
                        int(rect[2] - rect[0] + 360),
                        int(rect[3] - rect[1] + 230))
            box = box.intersected(screen.geometry())
            image = image.copy(box)
        path = os.path.join(app_module.HERE, '_test_shots',
                            'live_%s_%s.png' % (self.mode, phase))
        image.save(path)
        print('shot', path, flush=True)

    def drive(self):
        try:
            a = self.win._adventure
            if a:
                phase = a['phase']
                self.seen.add(phase)
                if phase in ('jump', 'hang', 'climb', 'celebrate', 'eat'):
                    self.shot(phase)
                self.win._tick_adventure(0.05)
                return
            if self.mode == 'side':
                expected = {'approach', 'jump', 'hang', 'climb', 'celebrate', 'eat'}
                if not expected <= self.seen:
                    self.finish(False, 'side phases missing: ' + repr(self.seen))
                    return
                if self.win._support != self.hwnd:
                    self.finish(False, 'side scenario did not finish on window')
                    return
                print('side OK', flush=True)
                self.win.brain.do('sit', 99.0, force=True)  # исключить свой шаг
                before = self.win._window_info(self.hwnd)
                pet_x, pet_y = self.win.pet.pos.x(), self.win.pet.pos.y()
                moved = ctypes.windll.user32.SetWindowPos(
                    self.hwnd, None, int(before[0] + 60), int(before[1] + 40),
                    0, 0, 0x0001 | 0x0004 | 0x0010)
                QApplication.processEvents()
                self.win._check_support()
                after = self.win._window_info(self.hwnd)
                dx, dy = self.win.pet.pos.x() - pet_x, self.win.pet.pos.y() - pet_y
                frame_dx, frame_dy = after[0] - before[0], after[1] - before[1]
                if not moved or abs(dx - frame_dx) > 2 or abs(dy - frame_dy) > 2 or \
                        self.win._support != self.hwnd:
                    self.finish(False, 'window attachment failed: move=%s dx=%s/%s dy=%s/%s' %
                                (moved, dx, frame_dx, dy, frame_dy))
                    return
                print('window move attachment OK', flush=True)
                candidates = self.win._adventure_windows()
                if candidates != [(self.hwnd, after)]:
                    self.finish(False, 'foreground target filter failed: ' + repr(candidates))
                    return
                inside_x = (after[0] + after[2]) / 2
                inside_y = after[1] + (after[3] - after[1]) / 2
                if self.win._landing_support(inside_x, inside_y) is not None:
                    self.finish(False, 'drop inside foreground window found a hidden support')
                    return
                print('foreground-only landing OK', flush=True)
                self.start_bottom()
            elif self.mode == 'bottom' and not self.bottom_finished:
                if 'hang' not in self.seen:
                    self.finish(False, 'bottom hang missing: ' + repr(self.seen))
                    return
                self.bottom_finished = True
                print('bottom hang OK; falling', flush=True)
            elif self.mode == 'bottom' and not self.win._fall:
                self.finish(True, 'side and bottom scenarios passed')
        except Exception:
            self.errors.append(traceback.format_exc())
            self.finish(False, self.errors[-1])

    def finish(self, ok, message):
        if self.done:
            return
        self.done = True
        self.timer.stop()
        print(('PASS ' if ok else 'FAIL ') + message, flush=True)
        if self.dummy and self.dummy.poll() is None:
            self.dummy.terminate()
            try:
                self.dummy.wait(3)
            except subprocess.TimeoutExpired:
                self.dummy.kill()
        self.win.close()
        self.temp.cleanup()
        self.app.exit(0 if ok else 1)


if __name__ == '__main__':
    check = LiveCheck()
    check.start()
    sys.exit(check.app.exec())
