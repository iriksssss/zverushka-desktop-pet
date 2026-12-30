# -*- coding: utf-8 -*-
"""Живая проверка переднего окна и интерактивного облачка запуска."""
import ctypes
import os
import subprocess
import sys
import tempfile
import traceback
from ctypes import wintypes

sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QPointF, QRect, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import app as app_module


class LaunchBubbleLiveCheck:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory()
        app_module.SETTINGS_PATH = os.path.join(self.temp.name, 'settings.json')
        app_module.autostart_set = lambda *a, **k: None
        app_module.autostart_enabled = lambda *a, **k: True
        app_module.autostart_command_current = lambda *a, **k: ''
        self.app = QApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        self.win = app_module.PetWindow()
        self.win.show()
        self.spawned = []
        self.done = False
        self.real_launch = app_module.launch_application
        app_module.launch_application = self.capture_launch
        QTimer.singleShot(20000, lambda: self.finish(False, 'timeout'))

    def capture_launch(self, command):
        process = self.real_launch(command)
        self.spawned.append(process)
        return process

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
        command = '"%s" "%s"' % (
            sys.executable, os.path.join(app_module.HERE, '_dummy_win.py'))
        self.capture_launch(command)
        QTimer.singleShot(1600, self.check)

    def activate(self, hwnd, rect):
        """Активировать тестовое окно, при необходимости настоящим кликом."""
        user32 = ctypes.windll.user32
        user32.ShowWindow(hwnd, 9)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        QApplication.processEvents()
        if self.win._is_foreground(hwnd):
            return
        old = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(old))
        user32.SetCursorPos(int((rect[0] + rect[2]) / 2), int(rect[1] + 14))
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        user32.SetCursorPos(old.x, old.y)
        QApplication.processEvents()

    def check(self):
        try:
            hwnd = self.find_dummy()
            if not hwnd:
                self.finish(False, 'dummy window not found')
                return
            rect = self.win._window_info(hwnd)
            self.activate(hwnd, rect)
            rect = self.win._window_info(hwnd)
            candidates = self.win._adventure_windows()
            if not self.win._is_foreground(hwnd) or candidates != [(hwnd, rect)]:
                self.finish(False, 'foreground check failed: hwnd=%s fg=%s rect=%r candidates=%r' %
                            (hwnd, self.win._foreground_hwnd(), rect, candidates))
                return
            inside = ((rect[0] + rect[2]) / 2,
                      rect[1] + (rect[3] - rect[1]) / 2)
            if self.win._landing_support(*inside) is not None:
                self.finish(False, 'hidden background support selected')
                return
            print('PASS foreground-only window and landing', flush=True)
            self.win.floor_y = float(self.win._taskbar_top())
            self.win.pet.pos = QPointF(inside[0], self.win.floor_y)
            self.win.brain.do('sit', 99.0, force=True)
            self.win._ask_launch_application(hwnd)
            QApplication.processEvents()
            field = self.win._launch_bubble.input
            QTest.mouseClick(field, Qt.MouseButton.LeftButton,
                             pos=field.rect().center())
            QTest.keyClicks(field, 'notepad.exe')
            if field.text() != 'notepad.exe':
                self.finish(False, 'keyboard input did not reach bubble')
                return
            print('PASS real mouse focus and keyboard input', flush=True)
            self.shot()
            QTimer.singleShot(350, self.launch_from_bubble)
        except Exception:
            self.finish(False, traceback.format_exc())

    def shot(self):
        QApplication.processEvents()
        bubble = self.win._launch_bubble
        top_left = bubble.mapToGlobal(bubble.rect().topLeft())
        screen = QGuiApplication.primaryScreen()
        image = screen.grabWindow(0).toImage()
        height = int(self.win.pet.pos.y() - top_left.y() + 70)
        box = QRect(top_left.x() - 35, top_left.y() - 35,
                    bubble.width() + 70, height + 35)
        image = image.copy(box.intersected(screen.geometry()))
        directory = os.path.join(app_module.HERE, '_test_shots')
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, 'launch_bubble_live.png')
        if not image.save(path):
            raise RuntimeError('Не удалось сохранить живой снимок: ' + path)
        print('shot ' + path, flush=True)

    def launch_from_bubble(self):
        try:
            command = '"%s" "%s"' % (
                sys.executable, os.path.join(app_module.HERE, '_dummy_win.py'))
            bubble = self.win._launch_bubble
            bubble.input.setText(command)
            before = len(self.spawned)
            bubble._accept()
            QApplication.processEvents()
            if len(self.spawned) != before + 1 or \
                    self.spawned[-1].poll() is not None or bubble.isVisible():
                self.finish(False, 'bubble OK did not launch the real application')
                return
            print('PASS real application launched from bubble', flush=True)
            self.finish(True, 'all live follow-up checks passed')
        except Exception:
            self.finish(False, traceback.format_exc())

    def finish(self, ok, message):
        if self.done:
            return
        self.done = True
        print(('PASS ' if ok else 'FAIL ') + message, flush=True)
        app_module.launch_application = self.real_launch
        for process in self.spawned:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(3)
                except subprocess.TimeoutExpired:
                    process.kill()
        self.win.close()
        self.temp.cleanup()
        self.app.exit(0 if ok else 1)


if __name__ == '__main__':
    check = LaunchBubbleLiveCheck()
    check.start()
    sys.exit(check.app.exec())
