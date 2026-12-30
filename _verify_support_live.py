# -*- coding: utf-8 -*-
"""Живая Win32-проверка падения при перекрытии и сворачивании опоры."""
import ctypes
import os
import subprocess
import sys
import tempfile
import traceback
from ctypes import wintypes

sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QPointF, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import app as app_module  # noqa: E402


class SupportLiveCheck:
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
        self.processes = []
        self.support = None
        self.cover = None
        self.stage = 0
        self.done = False
        self.user32 = ctypes.windll.user32
        QTimer.singleShot(20000, lambda: self.finish(False, 'timeout'))

    def spawn(self, script):
        command = '"%s" "%s"' % (
            sys.executable, os.path.join(app_module.HERE, script))
        self.processes.append(app_module.launch_application(command))

    def find_window(self, title):
        found = []
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def callback(hwnd, _):
            text = ctypes.create_unicode_buffer(256)
            self.user32.GetWindowTextW(hwnd, text, 256)
            if text.value == title and self.user32.IsWindowVisible(hwnd):
                found.append(hwnd)
                return False
            return True

        self.user32.EnumWindows(callback_type(callback), 0)
        return found[0] if found else None

    def activate(self, hwnd):
        self.user32.ShowWindow(hwnd, 9)
        self.user32.BringWindowToTop(hwnd)
        self.user32.SetForegroundWindow(hwnd)
        QApplication.processEvents()
        if self.win._is_foreground(hwnd):
            return
        rect = self.win._window_info(hwnd)
        if rect is None:
            return
        old = wintypes.POINT()
        self.user32.GetCursorPos(ctypes.byref(old))
        self.user32.SetCursorPos(int((rect[0] + rect[2]) / 2),
                                 int(rect[1] + 14))
        self.user32.mouse_event(0x0002, 0, 0, 0, 0)
        self.user32.mouse_event(0x0004, 0, 0, 0, 0)
        self.user32.SetCursorPos(old.x, old.y)
        QApplication.processEvents()

    def attach(self):
        rect = self.win._window_info(self.support)
        if rect is None:
            raise AssertionError('Окно-опора недоступно')
        self.activate(self.support)
        self.win._fall = None
        self.win._attach_support(self.support, rect)
        self.win.pet.pos = QPointF((rect[0] + rect[2]) / 2.0, rect[1])
        self.win.brain.do('sit', 99.0, force=True)

    def assert_falling(self, label):
        self.win._check_support()
        QApplication.processEvents()
        if self.win._support is not None or self.win._fall is None or \
                self.win.floor_y != float(self.win._taskbar_top()):
            raise AssertionError(
                '%s: support=%r fall=%r floor=%r taskbar=%r' %
                (label, self.win._support, self.win._fall,
                 self.win.floor_y, self.win._taskbar_top()))
        print('PASS ' + label, flush=True)

    def start(self):
        self.spawn('_dummy_win.py')
        self.spawn('_dummy_cover_win.py')
        QTimer.singleShot(1800, self.step)

    def step(self):
        try:
            if self.stage == 0:
                self.support = self.find_window('DummyTarget')
                self.cover = self.find_window('DummyCover')
                if not self.support or not self.cover:
                    raise AssertionError('Тестовые окна не найдены')
                self.attach()
                if self.win._support != self.support:
                    raise AssertionError('Не удалось установить опору')
                print('PASS опора установлена на реальном окне', flush=True)
                self.stage = 1
                QTimer.singleShot(200, self.step)
                return
            if self.stage == 1:
                self.activate(self.cover)
                if not self.win._is_foreground(self.cover):
                    raise AssertionError('Перекрывающее окно не стало передним')
                self.assert_falling('перекрытие запускает падение на панель задач')
                self.user32.ShowWindow(self.cover, 6)
                self.stage = 2
                QTimer.singleShot(300, self.step)
                return
            if self.stage == 2:
                self.attach()
                self.user32.ShowWindow(self.support, 6)
                QApplication.processEvents()
                self.assert_falling('сворачивание опоры запускает падение')
                self.finish(True, 'реальные перекрытие и сворачивание обработаны')
        except Exception:
            self.finish(False, traceback.format_exc())

    def finish(self, ok, message):
        if self.done:
            return
        self.done = True
        print(('PASS ' if ok else 'FAIL ') + message, flush=True)
        for process in self.processes:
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
    check = SupportLiveCheck()
    check.start()
    sys.exit(check.app.exec())
