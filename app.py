# -*- coding: utf-8 -*-
"""Зверушка на рабочем столе: прозрачное окно + win32 click-through."""
import json
import os
import shlex
import subprocess
import sys
import time

import ctypes
import math
import winreg
from ctypes import wintypes

# В исходниках зависимости разработчика лежат в C:\pylib. В frozen-сборке
# используем только упакованные модули: внешний Python не нужен и не должен
# незаметно подменять библиотеки standalone-версии на компьютере разработчика.
if not getattr(sys, 'frozen', False):
    sys.path.insert(0, r'C:\pylib')

from PySide6.QtCore import QPointF, QTimer, Qt, Signal
from PySide6.QtGui import (QAction, QActionGroup, QCursor, QIcon, QPainter,
                           QPixmap)
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QMessageBox, QPushButton,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from brain import (Brain, A_RUN, A_SIT, A_SLEEP, A_JUMP, A_FALL,
                   A_HANG, A_CLIMB, A_LOUNGE, A_EAT, A_WALK)
from pet import Pet
from progress import Progress, ACHIEVEMENTS
import sprites as sprites_mod
from sprites import (DEFAULT_PET, PetSprites, available_pets, icon_path,
                     pet_display_name)

HERE = os.path.dirname(os.path.abspath(__file__))
import sys as _sys


def _load_phrases():
    """Мотивационные фразы для облачка (assets/sprites/phrases.json)."""
    p = os.path.join(sprites_mod.SPRITES_ROOT, 'phrases.json')
    try:
        with open(p, encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError('phrases root must be an object')
        phrases = [s.strip()[:240] for s in data.get('phrases', [])[:500]
                   if isinstance(s, str) and s.strip()]
        if phrases:
            return phrases
    except Exception:
        pass
    return ['Ты молодец!', 'У тебя всё получится!', 'Ты супер!']


PHRASES = _load_phrases()

# Дразнящие реплики зверушки в «Догонялках» (после того, как её поймали)
TEASES = [
    'Не поймаешь!', 'Слишком медленно!', 'Я быстрее!',
    'Хи-хи, ещё разок!', 'Почти-почти!', 'Тут я, а тут меня нет!',
    'Догоняй-догоняй!', 'А вот и нет!',
]
WINDOW_TEASES = [
    'Твои окна теперь мои!', 'Под окном теплее!', 'Я тут главный по рамкам!',
    'Не закроешь — я держусь!', 'Вид снизу? Очень смешной!',
    'Работай, я пока повишу!', 'Это моя новая штанга!',
]

# Мини-игры: длительность, кулдаун, подсказки для меню и облачка
GAMES = {
    'tag': {
        'name': 'Догонялки', 'secs': 20.0, 'cooldown': 300.0,
        'menu': 'Играть в догонялки',
        'tip': '20 секунд: зверушка носится по всему экрану — поймай её кликом! Прервать — крестик в углу',
        'start': 'Догонялки! Поймай меня за %d секунд!',
        'unit': ('раз', 'раза', 'раз'),      # «поймано 7 раз»
        'result': 'Поймано %d %s! Рекорд: %d',
        'best_key': 'best_score',
    },
    'feed': {
        'name': 'Лакомства', 'secs': 30.0, 'cooldown': 300.0,
        'menu': 'Играть в лакомства',
        'tip': '30 секунд: кликай по светлой дорожке — зверушка добежит и съест! Прервать — крестик в углу',
        'start': 'Кликай по светлой дорожке внизу — я добегу и съем!',
        'unit': ('лакомство', 'лакомства', 'лакомств'),
        'result': 'Съедено %d %s! Рекорд: %d',
        'best_key': 'feed_best',
    },
    'bub': {
        'name': 'Пузырьки', 'secs': 30.0, 'cooldown': 300.0,
        'menu': 'Играть в пузырьки',
        'tip': '30 секунд: лопай пузырьки вокруг зверушки кликом! Прервать — крестик в углу',
        'start': 'Пузырьки! Лопай их кликом, сколько успеешь!',
        'unit': ('пузырёк', 'пузырька', 'пузырьков'),
        'result': 'Лопнуто %d %s! Рекорд: %d',
        'best_key': 'bub_best',
    },
}


def _days_word(n):
    """день/дня/дней для строки стрика."""
    if n % 10 == 1 and n % 100 != 11:
        return 'день'
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return 'дня'
    return 'дней'


def _score_word(n):
    """раз/раза для итога догонялок («поймано 1 раз / 3 раза / 7 раз»)."""
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return 'раза'
    return 'раз'


def _noun(n, forms):
    """Склонение существительного: _noun(5, ('пузырёк','пузырька','пузырьков')).

    forms = (форма для 1, форма для 2-4, форма для 5-20)."""
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return forms[1]
    return forms[2]


def _app_dir():
    """Каталог для данных: рядом с EXE (frozen) или с исходниками."""
    if getattr(_sys, 'frozen', False):
        d = os.path.dirname(_sys.executable)
        if os.access(d, os.W_OK):
            return d
        d = os.path.join(os.path.expanduser('~'), 'DesktopPet')
        os.makedirs(d, exist_ok=True)
        return d
    return HERE


SETTINGS_PATH = os.path.join(_app_dir(), 'settings.json')
# scale по умолчанию 0.4 — первая зверушка на чужом ПК маленькая и не
# мешает; увеличивается из меню (23.11, по просьбе пользователя)
# autostart по умолчанию ВКЛ (21.12): зверушка сама появляется после
# включения ПК; отключается галочкой в меню трея
DEFAULTS = {'scale': 0.4, 'speed': 1.0, 'pet': 'hamster',
            'pos_x': None, 'autostart': True}

# ---------- автозагрузка (HKCU\...\Run) ----------
_RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
_AUTOSTART_NAME = 'Zverushka'


def _autostart_command():
    """Команда автозапуска: exe в frozen-сборке, иначе pythonw+app.py."""
    if getattr(sys, 'frozen', False):
        return '"%s"' % sys.executable
    pyw = sys.executable
    base, exe = os.path.split(pyw)
    cand = os.path.join(base, 'pythonw.exe')
    if os.path.exists(cand):
        pyw = cand
    return '"%s" "%s"' % (pyw, os.path.join(HERE, 'app.py'))


def autostart_enabled(name=_AUTOSTART_NAME):
    """Есть ли запись в автозагрузке текущего пользователя."""
    return autostart_command_current(name) is not None


def autostart_command_current(name=_AUTOSTART_NAME):
    """Текущая команда автозапуска из реестра (None, если записи нет)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            val, _ = winreg.QueryValueEx(k, name)
        return val
    except OSError:
        return None


def autostart_set(on, name=_AUTOSTART_NAME):
    """Включает/выключает автозагрузку; ошибки реестра глушим —
    зверушка не должна падать из-за невозможности записи."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ,
                                  _autostart_command())
            else:
                try:
                    winreg.DeleteValue(k, name)
                except OSError:
                    pass
    except OSError:
        pass


def _number(value, default, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or \
            not math.isfinite(value):
        return default
    return max(lo, min(float(value), hi))


def _validated_settings(data):
    out = dict(DEFAULTS)
    if not isinstance(data, dict):
        return out
    out['scale'] = _number(data.get('scale'), DEFAULTS['scale'], 0.4, 2.5)
    out['speed'] = _number(data.get('speed'), DEFAULTS['speed'], 0.2, 3.0)
    pet = data.get('pet')
    if isinstance(pet, str) and pet in available_pets():
        out['pet'] = pet
    pos_x = data.get('pos_x')
    if pos_x is not None:
        value = _number(pos_x, None, -100000.0, 100000.0)
        out['pos_x'] = value
    if isinstance(data.get('progress'), dict):
        out['progress'] = data['progress']
    return out


def _read_settings():
    try:
        with open(SETTINGS_PATH, encoding='utf-8') as f:
            return _validated_settings(json.load(f))
    except (OSError, ValueError, TypeError):
        return dict(DEFAULTS)


# Подсказка «как общаться со зверушкой» (пункт меню трея)
HINTS_TEXT = (
    '• Клик — радуется\n'
    '• Клик во сне — просыпается с потягушками\n'
    '• 5+ кликов подряд — злится (дым из ушей)\n'
    '• Двойной клик — смущается и подпрыгивает\n'
    '• Навести курсор на 3 секунды — умиляется, сердечки\n'
    '• Перетащить мышью — висит «в руке»; отпустить над окном —\n'
    '  сядет на его кромку, над столом — вернётся на панель задач\n'
    '• ПКМ по зверушке — «Запустить приложение?» с полем команды\n'
    '• Без внимания: через ~4 минуты засыпает на подушке,\n'
    '  через 10 минут — скучает\n'
    '• Примерно раз в час — облачко с тёплой фразой\n'
    '• Иногда прыгает на маленькое обычное окно: висит, карабкается,\n'
    '  радостно подпрыгивает наверху и ест печеньку из лапок\n'
    '• Игры — в меню «Игры»: догонялки, лакомства, пузырьки\n'
    '• Прогресс, уровни и ачивки — в меню «Прогресс»'
)

# ---------- win32 ----------
user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008


def _exstyle(hwnd):
    return user32.GetWindowLongW(hwnd, GWL_EXSTYLE)


def _set_exstyle(hwnd, style):
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def set_topmost(hwnd, on=True):
    style = _exstyle(hwnd)
    style = (style & ~WS_EX_TOPMOST) | (WS_EX_TOPMOST if on else 0)
    _set_exstyle(hwnd, style)


def cursor_pos():
    g = QCursor.pos()
    return g


def application_command_parts(command):
    """Разобрать команду Windows, сохранив пробелы в кавычках.

    shlex в не-POSIX режиме не съедает обратные слэши в путях Windows;
    внешние кавычки затем убираем, а Popen сам правильно экранирует
    аргументы при обратной сборке командной строки CreateProcess.
    """
    command = str(command).strip()
    if not command:
        raise ValueError('Пустая команда')
    if os.path.isfile(command):
        return [command]
    try:
        raw = shlex.split(command, posix=False)
    except ValueError as exc:
        raise ValueError('Проверьте кавычки в команде') from exc
    parts = []
    for part in raw:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in ('"', "'"):
            part = part[1:-1]
        parts.append(part)
    if not parts or not parts[0].strip():
        raise ValueError('Не указано приложение')
    return parts


def launch_application(command):
    """Запустить приложение без блокировки цикла зверушки.

    Popen использует обычный Windows CreateProcess: работают имена из PATH
    (notepad.exe), полные пути в кавычках и аргументы командной строки.
    Ошибка «файл не найден» возвращается вызывающему коду для сообщения.
    """
    return subprocess.Popen(application_command_parts(command), close_fds=True)


class LaunchBubble(QFrame):
    """Интерактивное облачко запуска в стиле обычных реплик зверушки."""
    accepted = Signal(str)
    cancelled = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(370, 150)
        self.setObjectName('launchBubble')
        self._tail_x = self.width() / 2
        self.setStyleSheet("""
            QLabel { color: #3C281C; background: transparent; }
            QLabel#launchQuestion { font: bold 10pt 'Segoe UI'; }
            QLabel#launchError { color: #A13228; font: 9pt 'Segoe UI'; }
            QLineEdit {
                color: #3C281C; background: #FFFFFA;
                border: 1px solid #A68C7B; border-radius: 5px;
                padding: 4px 8px; font: 10pt 'Segoe UI';
            }
            QLineEdit:focus { border: 2px solid #7B5D49; }
            QPushButton {
                color: #3C281C; background: #F4E9D8;
                border: 1px solid #7B5D49; border-radius: 5px;
                padding: 4px 14px; font: 10pt 'Segoe UI'; min-width: 64px;
            }
            QPushButton:hover { background: #E9D7BD; }
            QPushButton:pressed { background: #DCC5A5; }
        """)
        self.question = QLabel('Запустить приложение?')
        self.question.setObjectName('launchQuestion')
        self.input = QLineEdit()
        self.input.setPlaceholderText('Имя или путь к приложению')
        self.input.setClearButtonEnabled(True)
        self.error_label = QLabel()
        self.error_label.setObjectName('launchError')
        self.error_label.hide()
        ok = QPushButton('ОК')
        cancel = QPushButton('Отмена')
        ok.setDefault(True)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(ok)
        buttons.addWidget(cancel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 17)
        layout.setSpacing(6)
        layout.addWidget(self.question)
        layout.addWidget(self.input)
        layout.addWidget(self.error_label)
        layout.addLayout(buttons)
        ok.clicked.connect(self._accept)
        self.input.returnPressed.connect(self._accept)
        cancel.clicked.connect(self.cancelled.emit)

    def _accept(self):
        self.accepted.emit(self.input.text().strip())

    def show_error(self, text):
        self.error_label.setText(text)
        self.error_label.show()
        self.input.setFocus()

    def clear_error(self):
        self.error_label.clear()
        self.error_label.hide()

    def set_tail_x(self, x):
        self._tail_x = max(18.0, min(float(x), self.width() - 18.0))
        self.update()

    def paintEvent(self, event):
        from PySide6.QtCore import QRectF, QPointF
        from PySide6.QtGui import QColor, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(70, 45, 30), 2))
        p.setBrush(QColor(255, 255, 250))
        bottom = self.height() - 12.0
        p.drawRoundedRect(QRectF(1.0, 1.0, self.width() - 2.0,
                                 bottom - 1.0), 9, 9)
        p.drawPolygon([QPointF(self._tail_x - 7.0, bottom - 1.0),
                       QPointF(self._tail_x + 7.0, bottom - 1.0),
                       QPointF(self._tail_x, self.height() - 2.0)])
        p.end()


# ---------- один экземпляр ----------
k32 = ctypes.windll.kernel32
k32.CreateMutexW.restype = ctypes.c_void_p   # полный 64-битный handle
_SINGLETON_MUTEX = None


def _already_running():
    """Именованный мьютекс win32: True, если зверушка уже запущена."""
    global _SINGLETON_MUTEX
    m = k32.CreateMutexW(None, False, 'DesktopPet_Zverushka_Singleton')
    if not m:
        return False   # мьютекс не создан — не блокируем запуск
    _SINGLETON_MUTEX = m   # держим, пока жив процесс
    return k32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


class PetWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = self._load_settings()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint |
                            Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        screen = QApplication.primaryScreen()
        self.geom = screen.geometry()
        self.resize(self.geom.size())
        self.move(self.geom.topLeft())

        # Старт — всегда на панели задач: «пол» = верхний край панели
        # (или низ экрана, если панель не найдена / не снизу).
        self.floor_y = self._taskbar_top()
        self.brain = Brain()
        self.pet = Pet(self.brain)
        self.pet.base_h = 130.0 * self.settings['scale']
        self.pet.speed = 60.0 * self.settings['speed']
        px = self.settings['pos_x']
        if px is None:
            px = self.geom.center().x()
        px = max(self.geom.left() + 20, min(px, self.geom.right() - 20))
        self.pet.pos = QPointF(px, self.floor_y)

        self._hwnd = int(self.winId())
        style = _exstyle(self._hwnd)
        style |= WS_EX_TOOLWINDOW | WS_EX_TOPMOST
        _set_exstyle(self._hwnd, style)
        self._click_through = True

        self.dragging = False
        self.drag_off = (0, 0)
        self._drag_moved = 0.0
        self._suppress_dbl_release = False  # второй release двойного клика
        self._tick_n = 0
        self._last_face = None
        # опора под зверушкой: None = панель задач/уровень, иначе hwnd окна,
        # на чьей верхней кромке она стоит; _walk_x — границы прогулки
        self._support = None
        self._support_rect = None        # последняя рамка окна для слежения
        self._walk_x = None               # None = весь экран
        self._fall = None                 # {'vy': float} во время падения
        # мини-игры: вид активной игры, её конец и счёт, кулдауны по видам
        self._game_kind = None              # None | 'tag' | 'feed' | 'bub'
        self._game_end = 0.0
        self._game_score = 0
        self._game_cd = {k: 0.0 for k in GAMES}
        self._game_pause = 0.0              # пауза-умиление после поимки
        self._tag_target = None             # цель бега (x, y) в догонялках
        self._treats = []                   # лакомства: [{'x', 'bob'}]
        self._feed_eat_until = 0.0          # зверушка жуёт (не дёргать её)
        self._bubbles = []                  # пузырьки: [{'x','y','r','vy','t'}]
        self._pops = []                     # вспышки лопнувших пузырьков
        self._bubble_spawn = 0.0
        self._adventure = None
        self._next_adventure = time.time() + self.pet.rng.uniform(35.0, 70.0)
        # прогресс (XP/уровни/ачивки/стрик) — хранится в settings.json
        self.progress = Progress(self.settings.get('progress'))
        self._tray = self._make_tray()
        self._load_pet(self.settings.get('pet', DEFAULT_PET))
        # Вопрос и ввод команды — внутри облачка рядом со зверушкой,
        # без отдельного модального диалога поверх рабочего стола.
        self._launch_previous_hwnd = None
        self._launch_bubble = LaunchBubble(self)
        self._launch_bubble.accepted.connect(self._launch_application_from_bubble)
        self._launch_bubble.cancelled.connect(self._close_launch_bubble)
        self._launch_bubble.hide()
        self._progress_events(self.progress.on_new_day())
        self._progress_events(self.progress.on_pet_seen(
            self.settings['pet'], available_pets(), time.time()))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(16)  # ~60 fps для непрерывной процедурной анимации
        self._last_t = None

        # автозагрузка: реестр приводим к настройке (по умолчанию ВКЛ —
        # при первом запуске запись в Run создаётся сама); если exe
        # переехал (другая папка/сборка) — команду обновляем
        try:
            want = bool(self.settings.get('autostart', True))
            have = autostart_enabled()
            if want != have:
                autostart_set(want)
            elif want and autostart_command_current() != \
                    _autostart_command():
                autostart_set(True)
            self._m_autostart.setChecked(autostart_enabled())
        except Exception:
            pass

    def ground_y(self):
        return self.floor_y

    @staticmethod
    def _taskbar_rect():
        """Прямоугольник панели задач (x, y, x2, y2) через win32."""
        try:
            from ctypes import wintypes
            hwnd = user32.FindWindowW('Shell_TrayWnd', None)
            if not hwnd:
                return None
            r = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            return (r.left, r.top, r.right, r.bottom)
        except Exception:
            return None

    def _taskbar_top(self):
        """Y «пола» на панели задач: верхняя кромка панели, если она снизу
        и попадает в границы экрана (иначе — низ экрана)."""
        bar = self._taskbar_rect()
        if bar:
            top = bar[1]
            if self.geom.top() <= top <= self.geom.bottom() and \
                    top > self.geom.bottom() - 120:
                return top
        return self.geom.bottom() - 4

    def _clear_support(self):
        """Отвязать зверушку от окна-опоры."""
        self._support = None
        self._support_rect = None
        self._walk_x = None

    def _attach_support(self, hwnd, rect):
        """Запомнить опору и исходную рамку для последующего слежения."""
        rect = tuple(map(float, rect))
        self._support = hwnd
        self._support_rect = rect
        self._walk_x = (rect[0], rect[2])
        self.floor_y = rect[1]

    def go_to_taskbar(self):
        """Вернуть зверушку на панель задач (пункт меню трея)."""
        had_adventure = self._adventure is not None
        self._cancel_adventure(False)
        y = self._taskbar_top()
        if abs(self.floor_y - y) < 2 and not had_adventure:
            return  # уже там
        self._clear_support()
        self._fall = None
        self.floor_y = y
        self.pet.pos.setY(y)
        self.brain.dropped()  # радостный прыжок «я вернулся!»
        self.save_settings()
        self.update()

    # ---------- опора под зверушкой: край окна или панель задач ----------
    # служебные окна, которые нельзя считать «опорой»
    _SKIP_CLASSES = ('Shell_TrayWnd', 'Shell_SecondaryTrayWnd',
                     'Progman', 'WorkerW')

    @staticmethod
    def _window_info(hwnd):
        """Видимые границы окна (left, top, right, bottom) или None,
        если окно не годится в опору (скрыто / свёрнуто / наше /
        служебное / слишком мелкое)."""
        try:
            if not hwnd or not user32.IsWindow(hwnd):
                return None
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return None
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid():
                return None          # наши собственные окна
            buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, buf, 256)
            if buf.value in PetWindow._SKIP_CLASSES:
                return None
            r = wintypes.RECT()
            # DWMWA_EXTENDED_FRAME_BOUNDS (9): видимая рамка окна без
            # невидимых теневых полей Win10/11 (GetWindowRect их включает,
            # и зверушка «висела бы» в ~7 px над видимой кромкой)
            try:
                if ctypes.windll.dwmapi.DwmGetWindowAttribute(
                        hwnd, 9, ctypes.byref(r),
                        ctypes.sizeof(r)) != 0:
                    user32.GetWindowRect(hwnd, ctypes.byref(r))
            except Exception:
                user32.GetWindowRect(hwnd, ctypes.byref(r))
            rect = (r.left, r.top, r.right, r.bottom)
            if rect[2] - rect[0] < 60 or rect[3] - rect[1] < 40:
                return None
            return rect
        except Exception:
            return None

    @staticmethod
    def _foreground_hwnd():
        """HWND активного приложения; 0, если Windows его не сообщила."""
        try:
            return int(user32.GetForegroundWindow() or 0)
        except Exception:
            return 0

    def _is_foreground(self, hwnd):
        return bool(hwnd) and self._foreground_hwnd() == int(hwnd)

    def _good_support(self, hwnd, rect):
        """Годится ли окно в опору для посадки.

        НЕ годится: ① развёрнутое на весь экран (IsZoomed) — его верхняя
        кромка совпадает с верхом экрана, и зверушка оказалась бы ЗА
        экраном («пропадает», баг 23.11); ② почти полноэкранное окно без
        системного флага maximized (так делают некоторые borderless-приложения);
        ③ окно, чья кромка настолько близко к верху экрана, что фигурка
        над ней не помещается."""
        try:
            if user32.IsZoomed(hwnd):
                return False
        except Exception:
            pass
        width, height = rect[2] - rect[0], rect[3] - rect[1]
        # Только маленькие оконные приложения: широкие/высокие окна на
        # весь рабочий стол исключаем по ФАКТИЧЕСКОЙ геометрии, а не только
        # по IsZoomed. Порог 90% отсекает и borderless fullscreen, у которого
        # системный флаг развёртывания может быть снят.
        if width >= self.geom.width() * 0.90 or \
                height >= self.geom.height() * 0.90:
            return False
        return rect[1] >= self.geom.top() + self.pet.top_clearance()

    def _edge_below(self, hwnd, x, y):
        """rect окна hwnd, если его верхняя кромка НИЖЕ точки (x, y)
        (+6 px допуск), накрывает её по X и окно — годная опора;
        иначе None."""
        rect = self._window_info(hwnd)
        if rect and rect[0] <= x <= rect[2] and rect[1] > y + 6 \
                and self._good_support(hwnd, rect):
            return rect
        return None

    def _landing_support(self, x, y):
        """Единственная возможная посадка — верхняя кромка АКТИВНОГО окна.

        Раньше EnumWindows находил и фоновые окна. Их кромка могла быть
        полностью закрыта передним приложением: зверушка тогда «приземлялась»
        на невидимую опору и оставалась висеть внутри окна на переднем плане.
        Если активное окно начинается выше точки отпускания, скрытые опоры не
        рассматриваются — зверушка падает на панель задач.
        """
        hwnd = self._foreground_hwnd()
        rect = self._edge_below(hwnd, x, y) if hwnd else None
        return (hwnd, rect) if rect else None

    def _begin_fall(self):
        """Падение (или короткий подскок вверх) к текущей опоре floor_y."""
        dy = self.floor_y - self.pet.pos.y()
        if abs(dy) < 6:
            self.pet.pos.setY(self.floor_y)
            self.brain.dropped()      # уже на месте — просто радость
        else:
            self._fall = {'vy': 0.0}
            self.brain.falling()      # удивлённая «воздушная» поза
        self.update()

    def _tick_fall(self, dt):
        """Физика падения: вниз — с ускорением, вверх — плавный подскок."""
        if not self._fall:
            return
        y = self.pet.pos.y()
        target = self.floor_y
        dy = target - y
        if dy >= 0:
            f = self._fall
            f['vy'] = min(f['vy'] + 2600.0 * dt, 1400.0)
            y += f['vy'] * dt
            if y >= target:
                self._land()
                return
        else:   # опора выше текущей точки — короткий ease-подскок
            y += dy * min(1.0, dt * 10.0)
            if y - target > -2:
                self._land()
                return
        self.pet.pos.setY(y)
        self.update()

    def _land(self):
        """Коснулась опоры: закрепиться и радостно подпрыгнуть."""
        self.pet.pos.setY(self.floor_y)
        self._fall = None
        self.brain.landed()
        self.update()

    def _support_covered(self):
        """Переднее окно действительно закрывает фигурку на текущей опоре."""
        foreground = self._foreground_hwnd()
        if not foreground or int(foreground) == int(self._support or 0):
            return False
        rect = self._window_info(foreground)
        if rect is None:
            return False
        x = self.pet.pos.x()
        y = self.pet.pos.y() - self.pet.body_height() * 0.45
        return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]

    def _check_support(self):
        """Удерживать зверушку на окне-опоре при каждом его перемещении.

        Сдвиг рамки целиком переносится в позицию фигурки: она едет вместе
        с окном по X и Y, а не падает и не остаётся в воздухе. Проверка
        вызывается на каждом тике, поэтому привязка не отстаёт от мыши.
        """
        rect = self._window_info(self._support)
        if rect is None or not self._good_support(self._support, rect):
            self._clear_support()
            self.floor_y = float(self._taskbar_top())
            self._begin_fall()
            return
        rect = tuple(map(float, rect))
        previous = self._support_rect
        if previous is not None:
            dx = rect[0] - previous[0]
            dy = rect[1] - previous[1]
            if dx or dy:
                self.pet.pos.setX(self.pet.pos.x() + dx)
                self.pet.pos.setY(self.pet.pos.y() + dy)
        self._support_rect = rect
        self._walk_x = (rect[0], rect[2])
        self.floor_y = rect[1]
        if self._support_covered():
            self._clear_support()
            self.floor_y = float(self._taskbar_top())
            self._begin_fall()

    # ---------- самостоятельное приключение на рамке окна ----------
    def _adventure_windows(self):
        """Только открытое неполноэкранное приложение на переднем плане."""
        hwnd = self._foreground_hwnd()
        rect = self._window_info(hwnd) if hwnd else None
        if rect and self._good_support(hwnd, rect):
            return [(hwnd, rect)]
        return []

    def _adventure_target(self, hwnd, rect, edge):
        h = self.pet.base_h
        left, top, right, bottom = map(float, rect)
        if right <= self.geom.left() + 30 or left >= self.geom.right() - 30:
            return None
        if edge == 'bottom':
            if bottom + h > self.geom.bottom() - 4 or \
                    bottom > self.floor_y - 0.35 * h:
                return None
            lo, hi = left + 0.6 * h, right - 0.6 * h
            if hi <= lo:
                return None
            x = max(lo, min(self.pet.pos.x(), hi))
            return {'hwnd': hwnd, 'rect': tuple(map(float, rect)),
                    'edge': edge, 'phase': 'approach', 't': 0.0,
                    'check': 0.25, 'approach_x': x, 'target': (x, bottom)}
        if edge != 'side' or bottom - top < 1.35 * h:
            return None
        side = 'left' if self.pet.pos.x() <= (left + right) / 2 else 'right'
        direction = 1 if side == 'left' else -1
        x = left - 0.38 * h if side == 'left' else right + 0.38 * h
        pad = self.pet.edge_pad()
        if not self.geom.left() + pad <= x <= self.geom.right() - pad:
            return None
        lo, hi = top + 1.02 * h, bottom - 0.08 * h
        if hi <= lo:
            return None
        y = max(lo, min(self.floor_y - 1.4 * h, hi))
        return {'hwnd': hwnd, 'rect': tuple(map(float, rect)),
                'edge': edge, 'side': side, 'direction': direction,
                'phase': 'approach', 't': 0.0, 'check': 0.25,
                'approach_x': x, 'target': (x, y)}

    def start_window_adventure(self, hwnd=None, edge=None):
        """Начать подход к обычному окну; False, если сейчас нельзя."""
        if self._adventure or self.dragging or self.game_active() or \
                self._launch_bubble.isVisible() or self.brain.tempo <= 0 or \
                self._fall or not self.isVisible() or \
                self.brain.action not in (A_WALK, A_RUN, A_SIT):
            return False
        choices = []
        if hwnd is not None:
            rect = self._window_info(hwnd)
            if rect and self._is_foreground(hwnd) and \
                    self._good_support(hwnd, rect):
                choices = [(hwnd, rect)]
        else:
            choices = self._adventure_windows()
        self.pet.rng.shuffle(choices)
        for wh, rect in choices:
            edges = [edge] if edge else ['side', 'bottom']
            self.pet.rng.shuffle(edges)
            for ed in edges:
                target = self._adventure_target(wh, rect, ed)
                if target is None:
                    continue
                self._clear_support()
                self._adventure = target
                self.pet.adventure_pose = None
                self.pet.eat_progress = None
                self.brain.direction = 1 if target['approach_x'] >= self.pet.pos.x() else -1
                self.brain.set_face('happy', 3.0)
                self.brain.do(A_RUN, 9999, force=True)
                if abs(target['approach_x'] - self.pet.pos.x()) < 10:
                    self._begin_adventure_jump()
                self.update()
                return True
        return False

    def _cancel_adventure(self, fall=True):
        if self._adventure is None:
            return
        self._adventure = None
        self.pet.adventure_pose = None
        self.pet.eat_progress = None
        self._next_adventure = time.time() + self.pet.rng.uniform(120.0, 240.0)
        if not fall and self.brain.action in (A_HANG, A_CLIMB, A_LOUNGE, A_EAT):
            self.brain.do(A_SIT, 4.0, force=True)
            self.brain.set_face('normal', 0.1, force=True)
        if fall:
            self._clear_support()
            self.floor_y = float(self._taskbar_top())
            self._begin_fall()
        self.update()

    def _adventure_rect_ok(self):
        a = self._adventure
        rect = self._window_info(a['hwnd'])
        if rect is None or not self._is_foreground(a['hwnd']) or \
                not self._good_support(a['hwnd'], rect):
            return False
        return max(abs(float(rect[i]) - a['rect'][i]) for i in range(4)) <= 3.0

    def _begin_adventure_jump(self):
        a = self._adventure
        if a is None:
            return
        self.pet.pos.setX(a['approach_x'])
        a['phase'] = 'jump'
        a['t'] = 0.0
        a['duration'] = 0.78
        a['start'] = (self.pet.pos.x(), self.pet.pos.y())
        self.brain.direction = a.get('direction', self.brain.direction)
        self.brain.set_face('surprised', 2.0, force=True)
        self.brain.do(A_JUMP, 9999, force=True)
        self.pet.body_frame = 0.0
        self.pet.burst('jump')

    def _finish_adventure(self):
        a = self._adventure
        rect = a['rect']
        self._attach_support(a['hwnd'], rect)
        self.pet.pos.setY(rect[1])
        self.pet.eat_progress = None
        self.pet.adventure_pose = None
        self._adventure = None
        self._next_adventure = time.time() + self.pet.rng.uniform(120.0, 240.0)
        self.brain.set_face('loved', 3.5, force=True)
        self.brain.do(A_SIT, 8.0, force=True)
        self.pet.burst('hearts')
        self.update()

    def _tick_adventure(self, dt):
        a = self._adventure
        if a is None or self.brain.tempo <= 0 or not self.isVisible():
            return
        dt *= self.brain.tempo
        a['t'] += dt
        a['check'] -= dt
        if a['check'] <= 0:
            a['check'] = 0.25
            if not self._adventure_rect_ok():
                self._cancel_adventure(True)
                return
        phase = a['phase']
        if phase == 'approach':
            dx = a['approach_x'] - self.pet.pos.x()
            if abs(dx) < 8:
                self._begin_adventure_jump()
                return
            self.brain.direction = 1 if dx > 0 else -1
            step = math.copysign(min(abs(dx), self.pet.speed * 1.8 * dt), dx)
            self.pet.pos.setX(self.pet.pos.x() + step)
            self.pet.body_frame += abs(step) / max(7.0, self.pet.base_h * 0.16)
            self.pet.px_walked += abs(step)
            return
        if phase == 'jump':
            u = min(1.0, a['t'] / a['duration'])
            sx, sy = a['start']
            tx, ty = a['target']
            arc = min(190.0, abs(ty - sy) * 0.28 + self.pet.base_h * 0.65)
            self.pet.pos.setX(sx + (tx - sx) * u)
            self.pet.pos.setY(sy + (ty - sy) * u - math.sin(math.pi * u) * arc)
            if u >= 1.0:
                a['phase'] = 'hang'
                a['t'] = 0.0
                self.pet.adventure_pose = a['edge']
                self.brain.do(A_HANG, 9999, force=True)
                self.brain.set_face('playful', 3.0, force=True)
                if a['edge'] == 'bottom':
                    self.pet.say(self.pet.rng.choice(WINDOW_TEASES), 3.0)
                else:
                    self.pet.say('Пф-ф… сейчас взберусь!', 1.5)
            return
        if phase == 'hang':
            if a['edge'] == 'bottom' and a['t'] >= 3.2:
                self._cancel_adventure(True)
            elif a['edge'] == 'side' and a['t'] >= 1.1:
                rect = a['rect']
                a['phase'] = 'climb'
                a['t'] = 0.0
                a['duration'] = max(3.0, min(7.0,
                    (self.pet.pos.y() - rect[1]) / 38.0))
                a['start'] = (self.pet.pos.x(), self.pet.pos.y())
                a['sweat'] = 0.0
                self.brain.do(A_CLIMB, 9999, force=True)
                self.brain.set_face('surprised', a['duration'], force=True)
            return
        if phase == 'climb':
            u = min(1.0, a['t'] / a['duration'])
            steps = u * 8.0
            progress = (math.floor(steps) + min(1.0, (steps % 1.0) * 1.45)) / 8.0
            sx, sy = a['start']
            self.pet.pos.setY(sy + (a['rect'][1] - sy) * progress)
            self.pet.pos.setX(sx + math.sin(steps * math.pi) * self.pet.base_h * 0.035)
            a['sweat'] -= dt
            if a['sweat'] <= 0:
                a['sweat'] = 0.48
                self.pet.add_particle('sweat', dx=0.25 * a['direction'], dy=-0.85,
                                      vx=12 * a['direction'], vy=-25,
                                      life=0.8, size=self.pet.base_h * 0.20)
            if u >= 1.0:
                rect = a['rect']
                x = rect[0] + self.pet.base_h * 0.72 if a['side'] == 'left' \
                    else rect[2] - self.pet.base_h * 0.72
                self.pet.pos.setX(x)
                self.pet.pos.setY(rect[1])
                self.pet.adventure_pose = 'top'
                a['phase'] = 'celebrate'
                a['t'] = 0.0
                a['duration'] = 1.15
                a['arc'] = min(self.pet.base_h * 0.42, max(0.0,
                    rect[1] - self.geom.top() - self.pet.top_clearance()))
                self.brain.do(A_JUMP, 9999, force=True)
                self.brain.set_face('happy', 2.0, force=True)
                self.pet.body_frame = 0.0
                self.pet.burst('jump')
            return
        if phase == 'celebrate':
            u = min(1.0, a['t'] / a['duration'])
            self.pet.pos.setY(a['rect'][1] - math.sin(math.pi * u) * a['arc'])
            if u >= 1.0:
                self.pet.pos.setY(a['rect'][1])
                a['phase'] = 'eat'
                a['t'] = 0.0
                self.pet.eat_progress = 0.0
                self.brain.do(A_EAT, 9999, force=True)
                self.brain.set_face('happy', 4.2, force=True)
                self.pet.body_frame = 0.0
                self.pet.say('Лакомство за тяжёлый подъём!', 2.8)
            return
        if phase == 'eat':
            self.pet.eat_progress = min(1.0, a['t'] / 4.2)
            if a['t'] >= 4.2:
                self._finish_adventure()

    def _load_pet(self, pet):
        """Привязать спрайты питомца (папка assets/sprites/<pet>)."""
        pets = available_pets()
        if pet not in pets:
            pet = DEFAULT_PET if DEFAULT_PET in pets else pets[0]
        self.settings['pet'] = pet
        self.pet.sprites = PetSprites(pet)
        self.pet.reset_animation()
        ip = icon_path(pet)
        if os.path.isfile(ip):
            app_icon = QIcon(ip)
            QApplication.setWindowIcon(app_icon)
            self._tray.setIcon(app_icon)
        self._tray.setToolTip(pet_display_name(pet))
        self.update()

    def set_pet(self, pet):
        self._cancel_adventure(False)
        self._load_pet(pet)
        self._progress_events(self.progress.on_pet_seen(
            pet, available_pets(), time.time()))
        self.save_settings()

    def _make_tray(self):
        icon = QApplication.windowIcon()
        tray = QSystemTrayIcon(icon, self)
        menu = QMenu()
        pause = QAction('Пауза', menu, checkable=True)
        pause.toggled.connect(self.toggle_pause)
        menu.addAction(pause)
        menu.addSeparator()
        a = QAction('Спрятать', menu)
        a.triggered.connect(lambda: self.setVisible(False))
        menu.addAction(a)
        a = QAction('Показать', menu)
        a.triggered.connect(lambda: self.setVisible(True))
        menu.addAction(a)
        a = QAction('Автозагрузка', menu, checkable=True)
        a.setToolTip('Запускать зверушку вместе с Windows')
        a.setChecked(autostart_enabled())
        a.toggled.connect(self._toggle_autostart)
        menu.addAction(a)
        self._m_autostart = a
        a = QAction('На панель задач', menu)
        a.setToolTip('Вернуть зверушку бегать по панели задач')
        a.triggered.connect(self.go_to_taskbar)
        menu.addAction(a)
        a = QAction('Подбодри меня', menu)
        a.setToolTip('Зверушка скажет что-нибудь тёплое')
        a.triggered.connect(self.cheer_me)
        menu.addAction(a)
        a = QAction('Что умеет зверушка…', menu)
        a.setToolTip('Какие действия вызывают эмоции и реакции')
        a.triggered.connect(self._show_hints)
        menu.addAction(a)
        self._m_games = QMenu('Игры', menu)
        self._m_game = {}                   # kind -> QAction
        for kind, g in GAMES.items():
            act = QAction(g['menu'], self._m_games)
            act.setToolTip(g['tip'])
            act.triggered.connect(
                lambda _=False, k=kind: self.start_game(k))
            self._m_games.addAction(act)
            self._m_game[kind] = act
        menu.addMenu(self._m_games)
        menu.addSeparator()
        # --- прогресс (RPG-lite) ---
        self._m_info = QAction('', menu)
        self._m_info.setEnabled(False)
        menu.addAction(self._m_info)
        self._m_progress = QMenu('Прогресс', menu)
        menu.addMenu(self._m_progress)
        menu.addSeparator()
        a = QAction('Уменьшить фигурку', menu)
        a.triggered.connect(lambda: self.scale_pet(0.85))
        menu.addAction(a)
        a = QAction('Увеличить фигурку', menu)
        a.triggered.connect(lambda: self.scale_pet(1.15))
        menu.addAction(a)
        menu.addSeparator()
        # выбор питомца (эксклюзивная группа: галочка всегда одна)
        pets = available_pets()
        if len(pets) > 1:
            sub = QMenu('Питомец', menu)
            grp = QActionGroup(sub)
            grp.setExclusive(True)
            for p in pets:
                act = QAction(pet_display_name(p), sub, checkable=True)
                act.setChecked(p == self.settings.get('pet', DEFAULT_PET))
                act.triggered.connect(lambda _=False, pp=p: self.set_pet(pp))
                grp.addAction(act)
                sub.addAction(act)
            menu.addMenu(sub)
        menu.addSeparator()
        a = QAction('Выход', menu)
        a.triggered.connect(self.quit_app)
        menu.addAction(a)
        tray.setContextMenu(menu)
        tray.setToolTip('Зверушка')
        tray.show()
        menu.aboutToShow.connect(self._refresh_progress_menu)
        return tray

    # ---------- прогресс (RPG-lite) ----------
    def _toggle_autostart(self, on):
        """Галочка «Автозагрузка» в трее: пишем реестр + настройку."""
        autostart_set(on)
        self.settings['autostart'] = bool(on)
        self.save_settings()
        self._m_autostart.setChecked(autostart_enabled())

    def _show_hints(self):
        """Подсказка «Что умеет зверушка» — сводка действий и реакций.
        Окно поверх всех (наш fullscreen-пол — topmost)."""
        box = QMessageBox(QMessageBox.Information, 'Что умеет зверушка',
                          HINTS_TEXT, QMessageBox.Ok, self)
        box.setWindowFlags(box.windowFlags() | Qt.WindowStaysOnTopHint)
        box.exec()

    def cheer_me(self):
        """«Подбодри меня» из меню: облачко по требованию (+XP)."""
        self.pet.say(self.pet.rng.choice(PHRASES))
        self._progress_events(self.progress.on_phrase(time.time(), manual=True))

    # ---------- мини-игры ----------
    def game_active(self):
        return self._game_kind is not None and time.time() < self._game_end

    def start_game(self, kind):
        """Запуск мини-игры (вид kind из GAMES)."""
        now = time.time()
        if kind not in GAMES:
            return
        g = GAMES[kind]
        if self.game_active() or now < self._game_cd[kind]:
            return
        if self.brain.tempo <= 0:
            self.pet.say('Сними меня с паузы — тогда поиграем!')
            return
        self._cancel_adventure(False)
        self._game_kind = kind
        self._game_end = now + g['secs']
        self._game_score = 0
        self._game_pause = 0.0
        self._tag_target = None
        self._treats = []
        self._bubbles = []
        self._pops = []
        self._feed_eat_until = 0.0
        self._bubble_spawn = 0.0
        self._fall = None               # игра прерывает падение
        if kind == 'tag':
            # догонялки — бег по ВСЕМУ экрану: оконная опора снимается
            self._clear_support()
        self.brain.set_face('happy', 3.0)
        if kind == 'tag':
            self.brain.do(A_RUN, g['secs'] + 5.0, force=True)
        else:
            self.brain.do(A_SIT, g['secs'] + 5.0, force=True)
        start = g['start']
        self.pet.say(start % g['secs'] if '%d' in start else start, 3.5)
        self.update()

    def _game_hit(self):
        """Поймали зверушку в догонялках: она замирает, умиляется,
        дразнится — и через пару секунд снова убегает."""
        now = time.time()
        if now < self._game_pause:
            return  # уже поймана, дожидаемся возобновления
        self._game_score += 1
        self._game_pause = now + 1.8
        self.brain.do(A_SIT, 2.0, force=True)
        self.brain.set_face('loved', 1.6, force=True)
        self.pet.burst('hearts')
        self.pet.say(self.pet.rng.choice(TEASES), 1.8)
        self.update()

    def _end_game(self):
        now = time.time()
        kind = self._game_kind
        g = GAMES[kind]
        self._game_kind = None
        self._game_end = 0.0
        self._game_cd[kind] = now + g['cooldown']
        self._treats = []
        self._bubbles = []
        self._pops = []
        self._tag_target = None
        if kind == 'tag':
            # после догонялок зверушка остаётся на том уровне, где бегала
            self.floor_y = self.pet.pos.y()
        score = self._game_score
        self.brain.do(A_SIT, 3.0, force=True)
        # сначала события прогресса (level-up/ачивки), потом итог игры —
        # он важнее для игрока и должен остаться в облачке последним
        self._progress_events(self.progress.on_game_end(score, now, kind))
        best = self.progress.d[GAMES[kind].get('best_key', 'best_score')]
        self.pet.say(g['result'] % (score, _noun(score, g['unit']), best), 6.0)
        self.save_settings()
        self.update()

    def _tick_game(self, dt):
        """Логика активной игры на каждом тике."""
        if not self.game_active():
            if self._game_kind is not None:
                self._end_game()
            return
        kind = self._game_kind
        if kind == 'tag':
            self._tick_game_tag(dt)
        elif kind == 'feed':
            self._tick_game_feed(dt)
        elif kind == 'bub':
            self._tick_game_bub(dt)

    # --- догонялки: убегать по ВСЕМУ экрану к случайным точкам ---
    def _tick_game_tag(self, dt):
        now = time.time()
        if now < self._game_pause:
            return  # поймана: сидит и умиляется
        if self.brain.action != A_RUN:
            self.brain.do(A_RUN, 5.0, force=True)
        pet, rng = self.pet, self.pet.rng
        # выбор новой цели: случайная точка экрана, желательно далеко
        if self._tag_target is None:
            pad = pet.edge_pad()
            top = self.geom.top() + pet.top_clearance()
            bot = self.geom.bottom() - 8
            tx, ty = pet.pos.x(), pet.pos.y()
            for _ in range(10):
                tx = rng.uniform(self.geom.left() + pad,
                                 self.geom.right() - pad)
                ty = rng.uniform(top, bot)
                if ((tx - pet.pos.x()) ** 2 +
                        (ty - pet.pos.y()) ** 2) ** 0.5 > 3 * pet.base_h:
                    break
            self._tag_target = (tx, ty)
        tx, ty = self._tag_target
        dx, dy = tx - pet.pos.x(), ty - pet.pos.y()
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < 12:
            self._tag_target = None
            return
        # бег к цели: скорость как у обычного бега (×3.0), кадры от пути
        step = min(dist, pet.speed * 3.0 * dt * self.brain.tempo)
        pet.pos.setX(pet.pos.x() + dx / dist * step)
        pet.pos.setY(pet.pos.y() + dy / dist * step)
        self.brain.direction = 1 if dx >= 0 else -1
        pet.body_frame += step / max(7.0, pet.body_height() * 0.16)
        pet.px_walked += step

    # --- лакомства: бежать к ближайшему лакомству и съедать ---
    def _game_close_rect(self):
        """Кнопка-крестик «прервать игру» — правый верхний угол экрана."""
        from PySide6.QtCore import QRectF
        r = 20.0
        cx, cy = self.geom.right() - 52.0, self.geom.top() + 52.0
        return QRectF(cx - r, cy - r, 2 * r, 2 * r)

    def _game_zone_contains(self, p):
        """Игровая зона кликов вне тела зверушки (нужна для click-through)."""
        if not self.game_active():
            return False
        if self._game_close_rect().contains(p):
            return True
        if self._game_kind == 'feed':
            return abs(p.y() - self.floor_y) < 70
        if self._game_kind == 'bub':
            return any((b['x'] - p.x()) ** 2 + (b['y'] - p.y()) ** 2
                       <= (b['r'] + 6) ** 2 for b in self._bubbles)
        return False

    def _place_treat(self, x):
        """Поставить лакомство на дорожку (не больше 3 одновременно)."""
        if len(self._treats) >= 3:
            return
        x = max(self.geom.left() + 30, min(x, self.geom.right() - 30))
        self._treats.append({'x': float(x), 'bob': self.pet.rng.random() * 6.28})
        self.update()

    def _tick_game_feed(self, dt):
        now = time.time()
        if now < self._feed_eat_until:
            return  # жуёт
        if not self._treats:
            if self.brain.action not in (A_SIT,):
                self.brain.do(A_SIT, 5.0, force=True)
            return
        # ближайшее лакомство
        tx = min(self._treats, key=lambda t: abs(t['x'] - self.pet.pos.x()))['x']
        dx = tx - self.pet.pos.x()
        if abs(dx) < self.pet.base_h * 0.28:
            # дошёл — съесть
            self._treats = [t for t in self._treats if abs(t['x'] - tx) > 1]
            self._game_score += 1
            self._feed_eat_until = now + 1.1
            self.brain.do(A_SIT, 1.2, force=True)
            self.brain.set_face('loved', 1.2, force=True)
            self.pet.burst('hearts')
            self.update()
            return
        self.brain.direction = 1 if dx > 0 else -1
        if self.brain.action != A_RUN:
            self.brain.do(A_RUN, 5.0, force=True)

    # --- пузырьки: спавн, всплытие, лопанье кликом ---
    def _pop_bubble(self, b):
        self._bubbles.remove(b)
        self._game_score += 1
        self._pops.append({'x': b['x'], 'y': b['y'], 'age': 0.0})
        # зверушка радуется лопнувшему пузырьку
        if self.pet.rng.random() < 0.4:
            self.brain.do(A_JUMP, force=True)
        self.brain.set_face('happy', 1.2)
        self.update()

    def _tick_game_bub(self, dt):
        rng = self.pet.rng
        # спавн: пузырёк каждые ~0.9 с, не больше 8 одновременно
        self._bubble_spawn -= dt
        if self._bubble_spawn <= 0 and len(self._bubbles) < 8:
            self._bubble_spawn = 0.9
            x = self.pet.pos.x() + rng.uniform(-4.5, 4.5) * self.pet.base_h
            x = max(self.geom.left() + 40, min(x, self.geom.right() - 40))
            self._bubbles.append({
                'x': x,
                'y': self.floor_y + rng.uniform(10, 40),
                'r': rng.uniform(13, 24),
                'vy': rng.uniform(55, 95),
                't': rng.uniform(0, 6.28),
            })
        top = max(self.geom.top() + 40, self.floor_y - 5.5 * self.pet.base_h)
        for b in list(self._bubbles):
            b['t'] += dt * 3.0
            b['y'] -= b['vy'] * dt
            b['x'] += 22.0 * dt * math.sin(b['t'])
            if b['y'] < top:
                self._bubbles.remove(b)
        for p in list(self._pops):
            p['age'] += dt
            if p['age'] > 0.35:
                self._pops.remove(p)
        # зверушка не дремлет во время игры
        if self.brain.action in (A_SLEEP,):
            self.brain.do(A_SIT, 3.0, force=True)

    def _progress_events(self, events):
        """Показать результаты прогресса: level-up, ачивки, фокус-бонус."""
        if not events:
            return
        for ev in events:
            if isinstance(ev, tuple) and ev[0] == 'level_up':
                lvl = ev[1]
                self.pet.say('Уровень %d — %s! ✨' % (lvl, self.progress.title()), 6.0)
                self.pet.burst('jump')
            elif isinstance(ev, tuple) and ev[0] == 'achievement':
                name = ACHIEVEMENTS.get(ev[1], (ev[1], ''))[0]
                self.pet.say('Достижение: %s! 🏆' % name, 6.0)
                self.pet.burst('hearts')
            elif isinstance(ev, tuple) and ev[0] == 'focus_bonus':
                self.pet.say('Ты так сосредоточенно работаешь — я горжусь!', 6.0)
        self.save_settings()

    def _refresh_progress_menu(self):
        """Обновить динамические пункты меню перед показом."""
        lvl, cur, need = self.progress.level_progress()
        self._m_info.setText('Ур. %d · %s · %d/%d XP' % (
            lvl, self.progress.title(), cur, need))
        # мини-игры: доступность по кулдауну каждого вида
        now = time.time()
        for kind, g in GAMES.items():
            act = self._m_game[kind]
            if self.game_active() and self._game_kind == kind:
                act.setEnabled(False)
                act.setText('%s: игра идёт!' % g['name'])
            elif self.game_active():
                act.setEnabled(False)
                act.setText(g['menu'])
            elif now < self._game_cd[kind]:
                act.setEnabled(False)
                left = int((self._game_cd[kind] - now) / 60) + 1
                act.setText('%s (отдохнёт ~%d мин)' % (g['name'], left))
            else:
                act.setEnabled(True)
                act.setText(g['menu'])
        # журнал достижений
        self._m_progress.clear()
        got = self.progress.d['achievements']
        streak = self.progress.d['streak']
        s = self._m_progress.addAction(
            'Стрик: %d %s подряд · путь лапами: %.0f пx' % (
                streak, _days_word(streak), self.progress.d['walk_px']))
        s.setEnabled(False)
        g = self._m_progress.addAction(
            'Догонялки: %d игр · рекорд %d · всего попаданий %d' % (
                self.progress.d['games'], self.progress.d['best_score'],
                self.progress.d['catches_total']))
        g.setEnabled(False)
        g = self._m_progress.addAction(
            'Лакомства: %d игр · рекорд %d · всего съедено %d' % (
                self.progress.d['feed_games'], self.progress.d['feed_best'],
                self.progress.d['feed_total']))
        g.setEnabled(False)
        g = self._m_progress.addAction(
            'Пузырьки: %d игр · рекорд %d · всего лопнуто %d' % (
                self.progress.d['bub_games'], self.progress.d['bub_best'],
                self.progress.d['bub_total']))
        g.setEnabled(False)
        self._m_progress.addSeparator()
        for key, (name, desc) in ACHIEVEMENTS.items():
            if key in got:
                a = self._m_progress.addAction('✓ %s — %s' % (name, desc))
            else:
                a = self._m_progress.addAction('· %s — %s' % (name, desc))
                a.setEnabled(False)

    # ---------- тик ----------
    def _on_tick(self):
        now = time.time()
        dt = min(0.25, max(0.005, now - (self._last_t or now)))
        self._last_t = now
        self._tick_n += 1
        # в догонялках зверушкой движет игра (бег по всему экрану) —
        # обычное горизонтальное move() и «пол» не применяем
        tag_2d = self.game_active() and self._game_kind == 'tag'
        adventure = self._adventure is not None
        if self._support and not self.dragging and not self._fall and \
                not tag_2d and not adventure:
            self._check_support()
        if not tag_2d and not adventure:
            self.pet.move(dt)
        floor = self.pet.pos.y() if (self.dragging or tag_2d or self._fall or
                                    adventure) else self.ground_y()
        # границы прогулки: весь экран или ширина окна-опоры
        wl, wr = self._walk_x or (self.geom.left(), self.geom.right())
        self.pet.tick(dt, floor, wl, wr)
        self._tick_fall(dt)
        self._handle_drag()
        self._handle_events()
        self._tick_game(dt)
        self._tick_adventure(dt)
        self._position_launch_bubble()
        if self._adventure is None and not self.game_active() and \
                not self.dragging and not self._fall and \
                not self._launch_bubble.isVisible() and \
                self.brain.action not in (A_SLEEP, 'grabbed', 'fall') and \
                now >= self._next_adventure:
            if not self.start_window_adventure():
                self._next_adventure = now + 20.0
        self._update_hover(dt)
        self._update_click_through()
        # прогресс: пройденный путь + аптайм/фокус-бонус
        if self.pet.px_walked > 0:
            px, self.pet.px_walked = self.pet.px_walked, 0.0
            self._progress_events(self.progress.on_walk(px, now))
        if not self.dragging:
            self._progress_events(
                self.progress.on_tick(dt, self.brain.idle, now))
        if self._tick_n % 50 == 0:
            set_topmost(self._hwnd, True)  # Windows иногда отнимает topmost
        a = self.brain.action
        idle = a in ('sit', 'sleep') and not self.pet.particles \
            and not self.pet.blink_active() \
            and not self.pet.bubble_active() and not self.game_active() \
            and not self._treats and not self._bubbles and not self._pops
        if (idle and self.pet.visual_mode != 'procedural'
                and self._tick_n % 5 != 0 and self._last_face == self.brain.face):
            return  # старые статичные PNG в покое не требуют частой перерисовки
        self._last_face = self.brain.face
        self.update()

    def _handle_drag(self):
        if not self.dragging:
            return
        pos = cursor_pos()
        tx = pos.x() - self.drag_off[0]
        ty = pos.y() - self.drag_off[1]
        dist = ((tx - self.pet.pos.x()) ** 2 +
                (ty - self.pet.pos.y()) ** 2) ** 0.5
        self._drag_moved += dist
        pad = self.pet.edge_pad()
        self.pet.pos.setX(min(max(tx, self.geom.left() + pad),
                              self.geom.right() - pad))
        # вертикаль: макушка самой высокой позы не должна уходить за верх
        self.pet.pos.setY(min(max(ty, self.geom.top() +
                                  self.pet.top_clearance()),
                              self.geom.bottom() - 8))
        if self._drag_moved > 12:
            # Лапки перебирают ОТ ПЕРЕМЕЩЕНИЯ курсора (кадр на ~половину
            # роста фигурки), а не от тиков таймера: держишь неподвижно —
            # зверёк висит спокойно, несёшь — слегка дрыгает лапками.
            self.pet.body_frame += dist / max(20.0, self.pet.base_h * 0.5)
            self.update()

    def _handle_events(self):
        b = self.brain
        now = time.time()
        for ev in b.events:
            kind = ev[0]
            if kind == 'hearts':
                self.pet.burst('hearts')
                self._progress_events(self.progress.on_loved(now))
            elif kind == 'pyoo':
                self._progress_events(self.progress.on_click(now))
            elif kind == 'jump':
                self.pet.burst('jump')
                self._progress_events(self.progress.on_click(now, double=True))
            elif kind == 'angry':
                self.pet.burst('angry')
            elif kind == 'drop':
                self.pet.burst('drop')
            elif kind == 'curious':
                self.pet.burst('curious')
                b.set_face('curious', 2.5)
            elif kind == 'wake':
                b.set_face('surprised', 2.0)
            elif kind == 'zzz_start':
                self._progress_events(self.progress.on_zzz(now))
            elif kind == 'phrase':
                if not self._launch_bubble.isVisible():
                    self.pet.say(self.pet.rng.choice(PHRASES))
                    self._progress_events(self.progress.on_phrase(now))
        b.events.clear()

    def _update_hover(self, dt):
        """Наведение курсора: копим время ховера для умиления.

        Реакция испуга на резкое движение курсора УБРАНА по требованию
        пользователя (23.11): подвод курсора — это всегда намеренное
        внимание, зверушка не должна пугаться или грустить."""
        cur = cursor_pos()
        over = self.pet.contains(QPointF(cur.x(), cur.y()))
        self.brain.hover_tick(dt, over)

    def _update_click_through(self):
        cur = cursor_pos()
        p = QPointF(cur.x(), cur.y())
        launch_over = self._launch_bubble.isVisible() and \
            self._launch_bubble.geometry().contains(
                self.mapFromGlobal(p.toPoint()))
        # Во время переноса окно обязано получать release даже если курсор
        # вышел за hit-test или за экранную границу. Иначе WS_EX_TRANSPARENT
        # проглатывает отпускание и dragging навсегда остаётся включённым.
        over = self.dragging or self.pet.contains(p) or \
            self._game_zone_contains(p) or launch_over
        ct = not over
        if ct == self._click_through:
            return
        self._click_through = ct
        style = _exstyle(self._hwnd)
        style = (style | WS_EX_TRANSPARENT) if ct else (style & ~WS_EX_TRANSPARENT)
        _set_exstyle(self._hwnd, style)

    # ---------- мышь ----------
    def _position_launch_bubble(self):
        """Держать облачко над текущей позой и внутри экрана."""
        bubble = self._launch_bubble
        if not bubble.isVisible():
            return
        local_x = self.pet.pos.x() - self.geom.left()
        local_y = self.pet.pos.y() - self.geom.top()
        x = max(8.0, min(local_x - bubble.width() / 2,
                         self.width() - bubble.width() - 8.0))
        y = local_y - self.pet.top_clearance() - bubble.height() - 10.0
        if y < 6.0:
            y = local_y + 10.0
        y = max(6.0, min(y, self.height() - bubble.height() - 8.0))
        bubble.move(int(x), int(y))
        bubble.set_tail_x(local_x - x)

    def _ask_launch_application(self, previous_hwnd=None):
        """Показать немодальное облачко запуска для любой зверушки."""
        bubble = self._launch_bubble
        if bubble.isVisible():
            bubble.input.setFocus()
            return
        if self._adventure is not None:
            self._cancel_adventure(True)
        foreground = previous_hwnd or self._foreground_hwnd()
        self._launch_previous_hwnd = foreground \
            if foreground and foreground != self._hwnd else self._support
        self.pet.bubble_left = 0.0
        bubble.clear_error()
        self._position_launch_bubble()
        bubble.show()
        self._position_launch_bubble()
        bubble.raise_()
        # Пока облачко открыто, его поле и кнопки не должны становиться
        # «сквозными» для мыши вместе с прозрачным полноэкранным окном.
        if self._click_through:
            self._click_through = False
            _set_exstyle(self._hwnd, _exstyle(self._hwnd) & ~WS_EX_TRANSPARENT)
        self.activateWindow()
        bubble.input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.update()

    def _close_launch_bubble(self):
        """Скрыть облачко и вернуть фокус приложению, если он у зверушки."""
        bubble = self._launch_bubble
        if not bubble.isVisible():
            return
        bubble.hide()
        bubble.input.clear()
        bubble.clear_error()
        previous = self._launch_previous_hwnd
        self._launch_previous_hwnd = None
        try:
            if previous and previous != self._hwnd and \
                    self._foreground_hwnd() == self._hwnd and \
                    user32.IsWindow(previous) and user32.IsWindowVisible(previous):
                user32.SetForegroundWindow(previous)
        except Exception:
            pass
        self._update_click_through()
        self.update()

    def _launch_application_from_bubble(self, command):
        """Запустить команду, оставляя ошибку в том же облачке."""
        if not command:
            self._launch_bubble.show_error('Введите имя или путь к приложению.')
            return
        try:
            launch_application(command)
        except (OSError, ValueError):
            self._launch_bubble.show_error(
                'Не удалось запустить. Проверьте имя или путь.')
            return
        self._close_launch_bubble()
        self.pet.say('Запускаю!', 1.5)

    def _show_pet_context_menu(self, global_pos):
        foreground = self._foreground_hwnd()
        menu = QMenu(self)
        launch = menu.addAction('Запустить приложение?')
        if menu.exec(global_pos) == launch:
            self._ask_launch_application(foreground)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            p = e.globalPosition().toPoint()
            if self.pet.contains(QPointF(p.x(), p.y())):
                self._show_pet_context_menu(p)
                e.accept()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            p = e.globalPosition().toPoint()
            # мини-игры: клики по игровым объектам (лакомства, пузырьки)
            if self.game_active():
                if self._game_close_rect().contains(QPointF(p.x(), p.y())):
                    self._end_game()      # крестик — прервать игру досрочно
                    e.accept()
                    return
                if self._game_kind == 'bub':
                    for b in list(self._bubbles):
                        if ((b['x'] - p.x()) ** 2 +
                                (b['y'] - p.y()) ** 2) <= (b['r'] + 6) ** 2:
                            self._pop_bubble(b)
                            e.accept()
                            return
                elif self._game_kind == 'feed' and \
                        not self.pet.contains(QPointF(p.x(), p.y())):
                    self._place_treat(p.x())
                    e.accept()
                    return
            if self.pet.contains(QPointF(p.x(), p.y())):
                self._cancel_adventure(False)
                self.dragging = True
                self._drag_moved = 0.0
                self.drag_off = (p.x() - int(self.pet.pos.x()),
                                 p.y() - int(self.pet.pos.y()))
                self.brain.grabbed()
                # Удерживаем мышь до release, включая курсор за пределами
                # фигурки. Без этого отпускание могло уйти другому окну.
                self.grabMouse()
                self._update_click_through()
                e.accept()

    def mouseDoubleClickEvent(self, e):
        self.brain.click(double=True)
        self.pet.body_frame = 0.0
        # следующий release — «хвост» двойного клика: не превращать его
        # в ещё один одиночный клик (перекрывал бы реакцию на дабл-клик)
        self._suppress_dbl_release = True

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        # Qt шлёт дабл-клик как press → release → dblclick → release:
        # последний release приходит при dragging=False, флаг «хвоста»
        # дабл-клика надо снять и здесь, иначе он проглотит СЛЕДУЮЩИЙ клик.
        if not self.dragging:
            self._suppress_dbl_release = False
            return
        self.dragging = False
        self.releaseMouse()
        self._update_click_through()
        if self._drag_moved > 12:
            # ПОСАДКА: зверушка ВСЕГДА падает вниз. Если под ногами
            # (строго ниже точки отпускания) есть верхняя кромка окна —
            # приземляется на неё и гуляет в пределах окна; если её
            # отпустили НА ФОНЕ окна (кромка выше точки отпускания) или
            # над рабочим столом — падает на панель задач
            land = self._landing_support(self.pet.pos.x(),
                                         self.pet.pos.y())
            if land:
                self._attach_support(land[0], land[1])
            else:
                self._clear_support()
                self.floor_y = float(self._taskbar_top())
            self.brain.released_grabbed()   # тихо выйти из позы «в руках»
            self._begin_fall()              # и падать на опору
            self.save_settings()
        elif self.game_active() and self._game_kind == 'tag':
            self.brain.released_grabbed()  # выйти из позы «в руках»...
            self._game_hit()               # ...и засчитать попадание
        elif self._suppress_dbl_release:
            self._suppress_dbl_release = False
            self.brain.released_grabbed()  # просто выйти из позы «в руках»
        else:
            self.brain.click()
        self.pet.body_frame = 0.0
        e.accept()

    # ---------- трей ----------
    def toggle_pause(self, paused):
        self.brain.tempo = 0.0 if paused else 1.0
        self.save_settings()

    def quit_app(self):
        """Настоящий выход: сохранить настройки и завершить ПРОЦЕСС.

        Просто self.close() недостаточно: setQuitOnLastWindowClosed(False),
        и приложение оставалось бы жить без окна и трея («зомби»)."""
        self.save_settings()
        QApplication.quit()

    def scale_pet(self, k):
        self.settings['scale'] = min(2.5, max(0.4, self.settings['scale'] * k))
        self.pet.base_h = 130.0 * self.settings['scale']
        self.save_settings()

    # ---------- paint ----------
    def paintEvent(self, e):
        p = QPainter(self)
        self.pet.paint(p)
        self._paint_game(p)
        p.end()

    def _paint_game(self, p):
        """Объекты мини-игр: лакомства на дорожке, пузырьки, вспышки."""
        from PySide6.QtGui import QPen, QColor, QBrush
        from PySide6.QtCore import QRectF
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        now = time.time()
        # лакомства: ВИДИМАЯ «дорожка» вдоль пола (по ней кликают),
        # пока лакомств нет — пульсирующие подсказки, куда ставить
        if self.game_active() and self._game_kind == 'feed':
            band_h = 46.0
            rect = QRectF(self.geom.left() + 18, self.floor_y - band_h / 2,
                          self.geom.width() - 36, band_h)
            p.setPen(QPen(QColor(150, 110, 60, 170), 2,
                          Qt.PenStyle.DashLine))
            p.setBrush(QColor(255, 240, 200, 55))
            p.drawRoundedRect(rect, 12, 12)
            if not self._treats:
                pulse = 0.5 + 0.5 * math.sin(now * 5.0)
                alpha = int(90 + 120 * pulse)
                p.setPen(QPen(QColor(150, 110, 60, alpha), 2))
                p.setBrush(QColor(255, 235, 190, int(alpha * 0.45)))
                cx = self.pet.pos.x()
                for hx in (cx - 170, cx + 170, cx - 340, cx + 340):
                    if rect.left() + 24 < hx < rect.right() - 24:
                        r = 9 + 3 * pulse
                        hy = self.floor_y
                        p.drawEllipse(QRectF(hx - r, hy - r, 2 * r, 2 * r))
        # лакомства: печенька, чуть «дышит» на месте
        for t in self._treats:
            r = self.pet.base_h * 0.13
            bob = math.sin(now * 4.0 + t['bob']) * r * 0.15
            x, y = t['x'], self.floor_y - r + bob
            p.setPen(QPen(QColor(90, 55, 25), 2))
            p.setBrush(QColor(198, 134, 66))
            p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(80, 45, 20))
            for ox, oy in ((-0.4, -0.2), (0.25, 0.1), (-0.05, 0.4)):
                p.drawEllipse(QRectF(x + ox * r - r * 0.16,
                                     y + oy * r - r * 0.16,
                                     r * 0.32, r * 0.32))
        # пузырьки: полупрозрачная сфера с бликом
        for b in self._bubbles:
            r = b['r']
            p.setPen(QPen(QColor(255, 255, 255, 190), 2))
            p.setBrush(QColor(200, 225, 255, 70))
            p.drawEllipse(QRectF(b['x'] - r, b['y'] - r, 2 * r, 2 * r))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 200))
            p.drawEllipse(QRectF(b['x'] - r * 0.55, b['y'] - r * 0.6,
                                 r * 0.42, r * 0.30))
        # вспышки лопнувших: расходящееся колечко
        for pop in self._pops:
            t01 = pop['age'] / 0.35
            r = 8 + 26 * t01
            p.setPen(QPen(QColor(255, 255, 255, int(220 * (1 - t01))), 3))
            p.setBrush(QBrush())
            p.drawEllipse(QRectF(pop['x'] - r, pop['y'] - r, 2 * r, 2 * r))
        # крестик «прервать игру» — правый верхний угол, всегда под рукой
        if self.game_active():
            rect = self._game_close_rect()
            cx, cy = rect.center().x(), rect.center().y()
            r = rect.width() / 2
            p.setPen(QPen(QColor(120, 60, 50, 220), 2))
            p.setBrush(QColor(255, 235, 230, 200))
            p.drawEllipse(rect)
            p.setPen(QPen(QColor(150, 50, 40, 230), 3))
            d = r * 0.42
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx - d, cy + d), QPointF(cx + d, cy - d))
        p.restore()

    # ---------- settings ----------
    def _load_settings(self):
        return _read_settings()

    def save_settings(self):
        self.settings['pos_x'] = int(self.pet.pos.x())
        # pos_y намеренно НЕ сохраняем: при запуске зверушка всегда
        # возвращается на панель задач.
        self.settings.pop('pos_y', None)
        self.settings['progress'] = self.progress.d
        tmp = SETTINGS_PATH + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, SETTINGS_PATH)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def closeEvent(self, e):
        self.save_settings()
        if self.pet.visual_backend is not None:
            self.pet.visual_backend.dispose()
        super().closeEvent(e)


def main():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName('DesktopPet')
    # защита от двойного запуска: зверушка живёт в трее, и второй запуск
    # просто рисует второго хомяка поверх первого
    if _already_running():
        QMessageBox.information(
            None, 'Зверушка уже запущена',
            'Зверушка уже работает — посмотрите в системный трей '
            '(иконка рядом с часами, возможно, в свёрнутых иконках).')
        return
    # иконка выбранного питомца (до создания окна)
    s = _read_settings()
    pets = available_pets()
    pet = s.get('pet', DEFAULT_PET)
    if pet not in pets:
        pet = DEFAULT_PET if DEFAULT_PET in pets else pets[0]
    app.setWindowIcon(QIcon(icon_path(pet)))
    win = PetWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()


