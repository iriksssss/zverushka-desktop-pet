# -*- coding: utf-8 -*-
"""Живая Win32-проверка: курсор сам не таскает питомца, release не теряется."""
import ctypes
import os
import sys
import tempfile
import traceback
from ctypes import wintypes

sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QPointF, QTimer  # noqa: E402
from PySide6.QtGui import QCursor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import app as app_module  # noqa: E402
from brain import A_SIT  # noqa: E402


class DragLiveCheck:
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
        self.user32 = ctypes.windll.user32
        self.original_cursor = QCursor.pos()
        self.pets = ('cat', 'hamster', 'terrier')
        self.pet_index = -1
        self.stage = 0
        self.start = None
        self.target = None
        self.before_idle = None
        self.after_release_x = None
        self.done = False
        self.timer = QTimer()
        self.timer.timeout.connect(self.step)
        QTimer.singleShot(40000, lambda: self.finish(False, 'timeout'))

    def native_down(self):
        self.user32.mouse_event(0x0002, 0, 0, 0, 0)

    def native_up(self):
        self.user32.mouse_event(0x0004, 0, 0, 0, 0)

    def prepare_pet(self):
        self.pet_index += 1
        if self.pet_index >= len(self.pets):
            self.finish(True, 'все три питомца прошли живой перенос')
            return
        name = self.pets[self.pet_index]
        self.win._load_pet(name)
        self.win._cancel_adventure(False)
        self.win._fall = None
        self.win.dragging = False
        self.win._game_kind = None
        self.win.brain.tempo = 1.0
        self.win.brain.do(A_SIT, 999.0, force=True)
        g = self.win.geom
        x = max(g.left() + 300.0, min(g.right() - 300.0, g.center().x()))
        y = float(self.win._taskbar_top())
        self.win.floor_y = y
        self.win.pet.pos = QPointF(x, y)
        self.win.pet.reset_animation()
        self.win._update_click_through()
        QCursor.setPos(int(x - 260), int(y - 260))
        self.before_idle = QPointF(self.win.pet.pos)
        self.stage = 0
        print('CHECK %s: курсор без нажатия' % name, flush=True)
        self.timer.start(220)

    def step(self):
        if self.done:
            return
        self.timer.stop()
        try:
            name = self.pets[self.pet_index]
            pet = self.win.pet
            if self.stage == 0:
                QCursor.setPos(int(self.before_idle.x() + 230),
                               int(self.before_idle.y() - 230))
                self.stage = 1
                self.timer.start(220)
                return
            if self.stage == 1:
                if self.win.dragging or pet.pos != self.before_idle:
                    raise AssertionError('%s следует за курсором без нажатия: %r != %r' %
                                         (name, pet.pos, self.before_idle))
                print('PASS %s: без нажатия позиция неизменна' % name, flush=True)
                self.start = QPointF(pet.pos)
                QCursor.setPos(int(self.start.x()),
                               int(self.start.y() - pet.base_h * 0.5))
                self.win._update_click_through()
                QApplication.processEvents()
                self.native_down()
                self.stage = 2
                self.timer.start(450)
                return
            if self.stage == 2:
                if not self.win.dragging:
                    raise AssertionError('%s: native mouse down не начал перенос' % name)
                print('PASS %s: нажатие начало перенос' % name, flush=True)
                g = self.win.geom
                self.target = QPointF(
                    max(g.left() + 100.0, min(g.right() - 100.0,
                                             self.start.x() + 190.0)),
                    max(g.top() + pet.top_clearance(),
                        self.start.y() - 160.0))
                QCursor.setPos(int(self.target.x()), int(self.target.y()))
                self.stage = 3
                self.timer.start(700)
                return
            if self.stage == 3:
                if not self.win.dragging or \
                        abs(pet.pos.x() - self.target.x()) > 40.0:
                    raise AssertionError('%s: перенос не следует за захватом: %r -> %r' %
                                         (name, pet.pos, self.target))
                print('PASS %s: захваченный питомец перемещается' % name, flush=True)
                # Движение и release идут подряд, до следующего таймера приложения:
                # курсор уже далеко вне текущей фигурки.
                g = self.win.geom
                QCursor.setPos(int(g.right() - 30), int(g.top() + 40))
                self.native_up()
                self.stage = 4
                self.timer.start(300)
                return
            if self.stage == 4:
                if self.win.dragging:
                    self.native_up()
                    raise AssertionError('%s: release вне фигурки потерян' % name)
                self.after_release_x = float(pet.pos.x())
                g = self.win.geom
                QCursor.setPos(int(g.left() + 40), int(g.bottom() - 80))
                self.stage = 5
                self.timer.start(300)
                return
            if self.stage == 5:
                if self.win.dragging or abs(pet.pos.x() - self.after_release_x) > 0.01:
                    raise AssertionError('%s: после release питомец снова приклеился' % name)
                print('PASS %s: release завершён, повторного прилипания нет' % name,
                      flush=True)
                self.prepare_pet()
                return
        except Exception:
            self.finish(False, traceback.format_exc())

    def finish(self, ok, message):
        if self.done:
            return
        self.done = True
        self.timer.stop()
        self.native_up()
        QCursor.setPos(self.original_cursor)
        print(('PASS ' if ok else 'FAIL ') + message, flush=True)
        self.win.close()
        self.temp.cleanup()
        self.app.exit(0 if ok else 1)


if __name__ == '__main__':
    check = DragLiveCheck()
    QTimer.singleShot(400, check.prepare_pet)
    sys.exit(check.app.exec())
