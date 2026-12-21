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
        self.dummy = subprocess.Popen([
            sys.executable, os.path.join(app_module.HERE, '_dummy_win.py')])
        QTimer.singleShot(1800, self.start_side)

    def start_side(self):
        self.hwnd = self.find_dummy()
        if not self.hwnd:
            self.finish(False, 'dummy window not found')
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
                if phase in ('jump', 'hang', 'climb', 'lounge', 'eat'):
                    self.shot(phase)
                self.win._tick_adventure(0.05)
                return
            if self.mode == 'side':
                expected = {'approach', 'jump', 'hang', 'climb', 'lounge', 'eat'}
                if not expected <= self.seen:
                    self.finish(False, 'side phases missing: ' + repr(self.seen))
                    return
                if self.win._support != self.hwnd:
                    self.finish(False, 'side scenario did not finish on window')
                    return
                print('side OK', flush=True)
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
