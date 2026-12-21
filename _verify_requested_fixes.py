# -*- coding: utf-8 -*-
"""Регрессионные проверки исправлений 21.12: окна, ПКМ и анимации."""
import os
import sys
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import app as app_module  # noqa: E402
from app import (PetWindow, application_command_parts,  # noqa: E402
                 launch_application)
from brain import A_EAT, A_JUMP, A_SIT, Brain  # noqa: E402
from pet import Pet  # noqa: E402
from sprites import PetSprites, available_pets  # noqa: E402

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
app_module.autostart_set = lambda *a, **k: None
app_module.autostart_enabled = lambda *a, **k: True
app_module.autostart_command_current = lambda *a, **k: ''
win = PetWindow()
win.show()
fails = []


def check(name, condition, extra=''):
    print(('  OK  ' if condition else ' FAIL ') + name +
          (f'  [{extra}]' if extra and not condition else ''))
    if not condition:
        fails.append(name)


print('== Только маленькие неполноразмерные окна ==')
g = win.geom
top = g.top() + win.pet.top_clearance() + 20
check('borderless fullscreen отклонён по фактической ширине',
      not win._good_support(9001, (g.left(), top, g.right(), g.bottom())))
check('окно почти на всю высоту отклонено',
      not win._good_support(9002, (g.left() + 100, top,
                                   g.left() + 700, top + g.height() * 0.95)))
check('маленькое оконное приложение разрешено',
      win._good_support(9003, (300.0, top, 900.0, top + 400.0)))

print('== Привязка к движущемуся окну ==')
old = (300.0, top, 900.0, top + 400.0)
new = (old[0] + 45.0, old[1] + 25.0,
       old[2] + 45.0, old[3] + 25.0)
win._fall = None
win._attach_support(777, old)
win.pet.pos = QPointF(550.0, old[1])
win._window_info = lambda hwnd: new if hwnd == 777 else None
win._check_support()
check('зверушка следует за окном по X', abs(win.pet.pos.x() - 595.0) < 0.01,
      str(win.pet.pos.x()))
check('зверушка следует за окном по Y', abs(win.pet.pos.y() - new[1]) < 0.01,
      str(win.pet.pos.y()))
check('пол и границы прогулки обновлены без падения',
      win.floor_y == new[1] and win._walk_x == (new[0], new[2]) and
      win._fall is None)
win._check_support()
check('неподвижное окно не даёт повторного сдвига',
      abs(win.pet.pos.x() - 595.0) < 0.01)
win._window_info = lambda hwnd: (g.left(), g.top(), g.right(), g.bottom())
win._check_support()
check('развёрнутая опора отвязывает зверушку', win._support is None and
      win._support_rect is None)

print('== Команда запуска приложения ==')
parts = application_command_parts(
    r'"C:\Program Files\Zverushka\tool.exe" --title "two words"')
check('путь Windows и аргументы с пробелами разбираются правильно',
      parts == [r'C:\Program Files\Zverushka\tool.exe', '--title', 'two words'],
      repr(parts))
with patch('app.subprocess.Popen') as popen:
    launch_application('notepad.exe "two words.txt"')
    check('запуск не блокирует приложение и передаёт команду в Windows',
          popen.call_count == 1 and
          popen.call_args.args[0] == ['notepad.exe', 'two words.txt'] and
          popen.call_args.kwargs.get('close_fds') is True)

print('== ПКМ по каждому питомцу ==')
for pet_name in available_pets():
    win.pet.sprites = PetSprites(pet_name)
    win.pet.pos = QPointF(500, 500)
    win.dragging = False
    calls = []
    win._show_pet_context_menu = lambda pos: calls.append(pos)
    event = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(20, 20),
                        QPointF(500, 450), Qt.MouseButton.RightButton,
                        Qt.MouseButton.RightButton,
                        Qt.KeyboardModifier.NoModifier)
    win.mousePressEvent(event)
    check('ПКМ открывает меню: ' + pet_name,
          len(calls) == 1 and not win.dragging)

print('== Печенька: в лапках, ко рту, исчезает ==')
for pet_name in available_pets():
    brain = Brain()
    pet = Pet(brain)
    pet.sprites = PetSprites(pet_name)
    pet.base_h = 100.0
    pet.pos = QPointF(500, 500)
    brain.direction = 1
    brain.do(A_EAT, 99.0, force=True)
    pet.eat_progress = 0.20
    held = pet._cookie_pose(500.0)
    pet.eat_progress = 0.75
    lifted = pet._cookie_pose(500.0)
    pet.eat_progress = 0.90
    bitten = pet._cookie_pose(500.0)
    pet.eat_progress = 1.0
    gone = pet._cookie_pose(500.0)
    check('печенька сначала между лапами: ' + pet_name,
          held is not None and abs(held[0] - 512.0) < 0.01 and
          held[3] == 1.0)
    check('печенька подносится ко рту: ' + pet_name,
          lifted is not None and lifted[1] < held[1])
    check('печенька уменьшается и исчезает: ' + pet_name,
          bitten is not None and bitten[2] < held[2] and
          bitten[3] < 1.0 and gone is None)
    pet.eat_progress = 0.50
    pet.body_frame = 0.0
    first = pet._pick_base_sheet()
    pet.body_frame = 99.0
    second = pet._pick_base_sheet()
    check('кадр еды зависит от прогресса, а не зациклен: ' + pet_name,
          first == second)

print('== Подъём: боковой цикл и радостный прыжок ==')
for pet_name in ('cat', 'terrier'):
    sprites = PetSprites(pet_name)
    check('боковой цикл перебирания лапами: ' + pet_name,
          sprites.ADVENTURE['climb'] == sprites.GAIT and
          sprites.ADVENTURE['climb'] != ['adv_climb_%d' % i for i in range(4)])

for pet_name in available_pets():
    win._load_pet(pet_name)
    win._adventure = None
    win._fall = None
    win.dragging = False
    win._game_kind = None
    win.brain.tempo = 1.0
    win.brain.do(A_SIT, 99.0, force=True)
    win._clear_support()
    win.floor_y = float(win._taskbar_top())
    win.pet.pos = QPointF(500, win.floor_y)
    rect = (300.0, win.geom.top() + win.pet.top_clearance() + 30.0,
            900.0, win.geom.bottom() - 250.0)
    win._window_info = lambda hwnd: rect if hwnd == 777 else None
    started = win.start_window_adventure(777, 'side')
    seen = set()
    celebrate_jump = False
    for _ in range(800):
        a = win._adventure
        if a is None:
            break
        phase = a['phase']
        seen.add(phase)
        if phase == 'celebrate':
            celebrate_jump = win.brain.action == A_JUMP
        win._tick_adventure(0.05)
    check('полный новый сценарий: ' + pet_name,
          started and seen == {'approach', 'jump', 'hang', 'climb',
                               'celebrate', 'eat'}, str(seen))
    check('довольство наверху — прыжок, не сон: ' + pet_name,
          celebrate_jump and 'lounge' not in seen)
    check('после еды зверушка остаётся привязанной: ' + pet_name,
          win._support == 777 and win._support_rect == tuple(map(float, rect)) and
          win.brain.action == A_SIT)

win.close()
print()
if fails:
    print('ПРОВАЛЕНО:', ', '.join(fails))
    sys.exit(1)
print('ВСЕ НОВЫЕ РЕГРЕССИОННЫЕ ПРОВЕРКИ ПРОШЛИ')
