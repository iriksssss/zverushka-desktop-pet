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
foreground = {'hwnd': 777}
win._foreground_hwnd = lambda: foreground['hwnd']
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

print('== Перекрытие и сворачивание опоры ==')
cover = (new[0] - 80.0, new[1] - 220.0, new[2] + 80.0, new[3] + 80.0)
win._fall = None
win._attach_support(777, new)
win.pet.pos = QPointF(595.0, new[1])
foreground['hwnd'] = 888
win._window_info = lambda hwnd: new if hwnd == 777 else cover if hwnd == 888 else None
win._check_support()
check('перекрытие опоры начинает падение на панель задач',
      win._support is None and win._fall is not None and
      win.floor_y == float(win._taskbar_top()))
win._fall = None
win._attach_support(777, new)
win.pet.pos = QPointF(595.0, new[1])
win._window_info = lambda hwnd: new if hwnd == 777 else None
win._check_support()
check('без перекрывающего окна фигурка остаётся на опоре',
      win._support == 777 and win._fall is None)
win._window_info = lambda hwnd: None
win._check_support()
check('сворачивание опоры также начинает падение',
      win._support is None and win._fall is not None and
      win.floor_y == float(win._taskbar_top()))

print('== Только активное окно: прыжок и посадка ==')
front_rect = (300.0, top, 900.0, top + 400.0)
back_rect = (250.0, top + 220.0, 850.0, top + 620.0)
rects = {111: front_rect, 222: back_rect}
win._window_info = lambda hwnd: rects.get(hwnd)
foreground['hwnd'] = 111
check('в самостоятельный прыжок доступно только переднее окно',
      win._adventure_windows() == [(111, front_rect)])
win._fall = None
win.dragging = False
win._game_kind = None
win.brain.tempo = 1.0
win.brain.do(A_SIT, 99.0, force=True)
win.floor_y = float(win._taskbar_top())
win.pet.pos = QPointF(500, win.floor_y)
check('явно переданное фоновое окно отклонено',
      not win.start_window_adventure(222, 'side'))
check('переднее окно разрешено для приключения',
      win.start_window_adventure(111, 'side'))
check('пока окно активно, маршрут продолжается', win._adventure_rect_ok())
foreground['hwnd'] = 222
check('смена переднего окна отменяет маршрут', not win._adventure_rect_ok())
win._cancel_adventure(False)
foreground['hwnd'] = 111
# Переднее окно начинается ВЫШЕ точки отпускания, а фоновое — НИЖЕ.
# Старая реализация выбирала скрытую кромку back_rect и оставляла питомца
# висеть внутри переднего приложения.
check('скрытая кромка фонового окна не становится полом',
      win._landing_support(500.0, top + 100.0) is None)
check('можно сесть на видимую кромку переднего окна',
      win._landing_support(500.0, top - 80.0) == (111, front_rect))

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

print('== Запуск приложения в облачке ==')
check('отдельный QInputDialog больше не используется',
      not hasattr(app_module, 'QInputDialog'))
with patch('app.launch_application') as launcher:
    win._ask_launch_application(111)
    QApplication.processEvents()
    bubble = win._launch_bubble
    check('вопрос и поле ввода находятся в одном облачке',
          bubble.isVisible() and bubble.parent() is win and
          bubble.question.text() == 'Запустить приложение?' and
          bubble.input.parent() is bubble)
    bubble.input.setText('notepad.exe')
    bubble._accept()
    check('ОК в облачке запускает приложение и скрывает облачко',
          launcher.call_count == 1 and
          launcher.call_args.args[0] == 'notepad.exe' and
          not bubble.isVisible() and win.pet.bubble_text == 'Запускаю!')

win._ask_launch_application(111)
win._launch_application_from_bubble('')
check('пустая команда не закрывает облачко и показывает подсказку',
      win._launch_bubble.isVisible() and
      win._launch_bubble.error_label.isVisible() and
      'Введите' in win._launch_bubble.error_label.text())
win._close_launch_bubble()
with patch('app.launch_application', side_effect=OSError('not found')):
    win._ask_launch_application(111)
    win._launch_bubble.input.setText('missing-app.exe')
    win._launch_bubble._accept()
    check('ошибка запуска показана в том же облачке',
          win._launch_bubble.isVisible() and
          win._launch_bubble.error_label.isVisible() and
          'Проверьте' in win._launch_bubble.error_label.text())
point = win._launch_bubble.mapToGlobal(
    win._launch_bubble.input.geometry().center())
with patch('app.cursor_pos', return_value=point), \
        patch.object(win.pet, 'contains', return_value=False):
    win._click_through = True
    win._update_click_through()
    check('поле в облачке доступно для мыши, не click-through',
          not win._click_through)
win._close_launch_bubble()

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
    win._ask_launch_application(111)
    check('общее облачко запуска доступно: ' + pet_name,
          win._launch_bubble.isVisible() and
          win._launch_bubble.question.text() == 'Запустить приложение?')
    win._close_launch_bubble()

print('== Перенос: отпускание не теряется за пределами фигурки ==')
win.pet.pos = QPointF(500, 500)
win.dragging = False
press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(20, 20),
                    QPointF(500, 450), Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
release = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(20, 20),
                      QPointF(1100, 200), Qt.MouseButton.LeftButton,
                      Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
with patch.object(win, 'grabMouse') as grab, \
        patch.object(win, 'releaseMouse') as ungrab:
    win.mousePressEvent(press)
    check('перенос явно захватывает мышь', win.dragging and grab.call_count == 1)
    with patch('app.cursor_pos', return_value=QPointF(1100, 200)), \
            patch.object(win.pet, 'contains', return_value=False):
        win._click_through = True
        win._update_click_through()
        check('во время переноса окно не становится click-through',
              not win._click_through)
        win.mouseReleaseEvent(release)
        check('отпускание вне фигурки завершает перенос',
              not win.dragging and ungrab.call_count == 1)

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
    bite_stage = pet._cookie_bite_stage()
    pet.eat_progress = 1.0
    gone = pet._cookie_pose(500.0)
    check('печенька сначала между лапами: ' + pet_name,
          held is not None and abs(held[0] - 512.0) < 0.01 and
          held[3] == 1.0)
    check('печенька подносится ко рту: ' + pet_name,
          lifted is not None and lifted[1] < held[1])
    check('печенька сохраняет размер, откусывается и исчезает: ' + pet_name,
          bitten is not None and bitten[2] == held[2] and
          bitten[3] == 1.0 and bite_stage == 3 and gone is None)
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
    foreground['hwnd'] = 777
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
