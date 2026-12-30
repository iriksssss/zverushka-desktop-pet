# -*- coding: utf-8 -*-
"""Сама зверюшка: позиция, движение, анимация, частицы, хит-тест."""
import math
import random

from PySide6.QtCore import QPointF, QRectF

from rendering import VisualState, create_backend
from sprites import _content_bbox, get, get_bitten_cookie

# Размер фигурки: рендер — ПО КОНТЕНТУ (get_aligned): высота не «плывёт»
# от кадра к кадру из-за разных прозрачных полей в файлах, низ контента —
# на линии пола. Для питомцев с разнородными сгенерированными позами
# (терьер, котик) действует ручная таблица масштабов POSE_SCALE
# (sprites.py): коэффициенты подобраны визуально по сетке _pose_grid.py
# так, чтобы фигурка выглядела одинакового размера во всех позах.


class Particle:
    __slots__ = ('x', 'y', 'vx', 'vy', 'life', 'age', 'name', 'size', 'flip')

    def __init__(self, x, y, vx, vy, life, name, size, flip=False):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.life, self.age = life, 0.0
        self.name, self.size, self.flip = name, size, flip

    def tick(self, dt):
        self.age += dt
        self.x += self.vx * dt
        self.y += self.vy * dt

    @property
    def alpha(self):
        t = self.age / self.life
        return 1.0 if t < 0.6 else max(0.0, 1.0 - (t - 0.6) / 0.4)


class Pet:
    def __init__(self, brain):
        self.brain = brain
        self.rng = random.Random()
        self._sprites = None          # PetSprites — задаётся из app.py
        self.visual_mode = 'procedural'  # исходные PNG + пружинная сетка; PNG — fallback
        self.visual_backend = None
        self.pos = QPointF(0, 0)      # центр низа зверушки (на «полу»)
        self._last_tick_position = None
        self._frame_dt = 1.0 / 60.0
        self._frame_distance = 0.0
        self._frame_speed = 0.0
        self.base_h = 120.0             # базовая высота (scale в настройках)
        self.body_frame = 0.0
        self._hit_size = None            # реальные width/height последнего BodyFrame
        self.blink_in = self.rng.uniform(2.0, 6.0)
        self.blink_left = 0.0
        self.blink_total = 0.0
        self.blink_double = False
        self.adventure_pose = None
        self.eat_progress = None          # 0..1: печенька в лапах -> съедена
        self.particles = []
        self.zzz_timer = 0.0
        self.speed = 60.0               # px/сек хода (базово)
        self.px_walked = 0.0            # путь с прошлого тика (для прогресса)
        # облачко с фразой (мотивашка): текст + сколько секунд осталось
        self.bubble_text = None
        self.bubble_left = 0.0
        self.bubble_dur = 5.0
        self._edge_pad = {}             # (pet, base_h) -> отступ от края

    @property
    def sprites(self):
        return self._sprites

    @sprites.setter
    def sprites(self, value):
        """Сохранить прежнее назначение PetSprites и освобождать старый backend."""
        previous = self.visual_backend
        self._sprites = value
        self.visual_backend = (create_backend(value.pet, self.visual_mode, value)
                               if value is not None else None)
        self._edge_pad.clear()
        if previous is not None and previous is not self.visual_backend:
            previous.dispose()

    def set_visual_mode(self, mode):
        """Переключить backend на лету, не меняя Brain, pos или прогресс."""
        if mode not in ('sprites', 'procedural'):
            raise ValueError('Неизвестный визуальный режим: %s' % mode)
        self.visual_mode = mode
        if self.sprites is not None:
            previous = self.visual_backend
            self.visual_backend = create_backend(mode=mode, pet=self.sprites.pet,
                                                 sprites=self.sprites)
            self._edge_pad.clear()
            if previous is not None:
                previous.dispose()
        return self.visual_backend

    # ---------- размеры ----------
    def body_height(self):
        """Базовая высота тела. РЕНДЕР конкретного кадра дополнительно
        умножается на _pose_scale (таблица POSE_SCALE) — фигурка
        выглядит одинаковой, а не растёт/уменьшается от позы к позе."""
        return self.base_h

    def _pose_scale(self, name):
        """Совместимая обёртка для старых проверок и _pose_grid.py."""
        if self.visual_backend is None:
            return 1.0
        return self.visual_backend.pose_scale(name)

    def top_clearance(self):
        """Максимальная высота рендера среди всех кадров: на столько
        выше «пола» может подниматься макушка (для клэмпа переноса —
        чтобы позы не обрезались верхним краем экрана)."""
        if self.sprites is None:
            return self.base_h
        if self.visual_mode == 'procedural':
            bounds = self.visual_backend.maximum_bounds(self.sprites.pet, self.base_h)
            return max(self.base_h, -bounds.top())
        key = (self.sprites.pet, int(self.base_h), 'top')
        val = self._edge_pad.get(key)
        if val is None:
            S = self.sprites
            names = set(S.WALK + S.SIT + S.SLEEP + S.REACT_ALL +
                        S.ADVENTURE_ALL + S.BLINK_ALL)
            val = self.base_h * max(1.0, max(
                self._pose_scale(n) for n in names))
            self._edge_pad[key] = val
        return val

    def edge_pad(self):
        """Половина ширины самого широкого кадра при текущем масштабе.

        pos.x — ЦЕНТР фигурки, поэтому без этого отступа широкие позы
        (лёжа, испуг) наполовину уходят за край экрана и обрезаются."""
        if self.sprites is None:
            return 16.0
        if self.visual_mode == 'procedural':
            bounds = self.visual_backend.maximum_bounds(self.sprites.pet, self.base_h)
            return max(16.0, abs(bounds.left()), abs(bounds.right()))
        key = (self.sprites.pet, int(self.base_h))
        pad = self._edge_pad.get(key)
        if pad is None:
            pad = 16.0
            S = self.sprites
            names = set(S.WALK + S.SIT + S.SLEEP + S.REACT_ALL +
                        S.ADVENTURE_ALL + S.BLINK_ALL)
            for n in names:
                x0, y0, x1, y1 = _content_bbox(S.pet, n)
                w, hh = (x1 - x0 + 1), max(1, y1 - y0 + 1)
                pad = max(pad, w / hh * self.base_h *
                          self._pose_scale(n) * 0.5)
            self._edge_pad[key] = pad
        return pad

    def footprint(self):
        """Габариты последней реально отрисованной позы для простого захвата."""
        h = self.body_height()
        if self._hit_size is None:
            w, h = h * 0.85, h
        else:
            w, h = self._hit_size
        top = self.pos.y() if self.adventure_pose == 'bottom' else self.pos.y() - h
        return QRectF(self.pos.x() - w / 2.0, top, w, h)

    def contains(self, p, margin=None):
        if margin is None:
            margin = max(16.0, self.base_h * 0.12)
        return self.footprint().adjusted(-margin, -margin, margin, margin).contains(p)

    # ---------- обновление ----------
    def tick(self, dt, ground_y, screen_left, screen_right, margin=16.0):
        b = self.brain
        # move() вызывается до tick(), а игровые/оконные перемещения после
        # предыдущего tick(): так измеряется фактический путь за весь кадр.
        current_position = QPointF(self.pos)
        if self._last_tick_position is None:
            dx = dy = 0.0
        else:
            dx = current_position.x() - self._last_tick_position.x()
            dy = current_position.y() - self._last_tick_position.y()
        self._frame_dt = max(0.0, float(dt))
        self._frame_distance = math.hypot(dx, dy)
        self._frame_speed = abs(dx) / dt if dt > 0 else 0.0
        self._last_tick_position = current_position
        dts = dt * b.tempo
        if dts <= 0:
            return
        # отступ от краёв — по реальной ширине самого широкого кадра:
        # широкие позы не должны обрезаться краем экрана
        margin = max(margin, self.edge_pad())
        left = screen_left + margin
        right = screen_right - margin
        if right < left:
            # окно-опора уже фигурки: стоим по центру опоры
            left = right = (left + right) / 2.0
        self.pos = QPointF(max(left, min(right, self.pos.x())), ground_y)
        b.tick_face(dt)
        b.tick_action(dts, self.pos.x(), left, right)
        self._tick_blink(dts)
        # В движении (walk/run) кадры переключаются от ПРОЙДЕННОГО ПУТИ
        # (см. move) — так лапы не «проскальзывают» и темп анимации всегда
        # совпадает со скоростью. В остальных действиях — от времени.
        if b.action not in ('walk', 'run'):
            self.body_frame += dts * self._anim_speed()
        for p in list(self.particles):
            p.tick(dts)
            if p.age >= p.life:
                self.particles.remove(p)
        if self.bubble_left > 0:
            self.bubble_left = max(0.0, self.bubble_left - dts)
        # пыль из-под лап на бегу
        if b.action == 'run' and self.rng.random() < dts * 8.0:
            self.add_particle('dust', dx=-0.30 * b.direction, dy=-0.02,
                              vx=-22 * b.direction, vy=-7,
                              life=0.55, size=self.base_h * 0.15)
        if b.action == 'sleep':
            self.zzz_timer -= dts
            if self.zzz_timer <= 0:
                self.zzz_timer = 1.6
                self.add_particle('zzz', dx=0.1, dy=-1.0, vx=14, vy=-24,
                                  life=2.2, size=self.base_h * 0.26)
        if b.face == 'angry' and self.rng.random() < dts * 3.0:
            self.add_particle('smoke', dx=self.rng.uniform(-0.1, 0.1), dy=-1.02,
                              vx=self.rng.uniform(-6, 6), vy=-28,
                              life=1.0, size=self.base_h * 0.14)

    def _tick_blink(self, dt):
        # Таймер работает во всех действиях. Для поз с уже закрытыми глазами
        # карта век пуста, поэтому дополнительная отрисовка не меняет PNG.
        if self.blink_left > 0:
            self.blink_left = max(0.0, self.blink_left - dt)
            if self.blink_left == 0:
                if self.blink_double:
                    self.blink_double = False
                    self.blink_left = self.blink_total = 0.16
                else:
                    self.blink_in = self.rng.uniform(2.0, 6.0)
            return
        self.blink_in -= dt
        if self.blink_in <= 0:
            self.blink_left = self.blink_total = 0.20
            self.blink_double = self.rng.random() < 0.18

    def blink_active(self):
        return self.blink_left > 0

    def reset_animation(self):
        self.body_frame = 0.0
        self.blink_left = 0.0
        self.blink_double = False
        self.blink_in = self.rng.uniform(2.0, 6.0)
        self.adventure_pose = None
        self.eat_progress = None
        self._last_tick_position = QPointF(self.pos)
        self._frame_distance = 0.0
        self._frame_speed = 0.0
        if self.visual_backend is not None:
            self.visual_backend.reset(self.sprites.pet)

    def _anim_speed(self):
        a = self.brain.action
        return {'sit': 0.8, 'sleep': 1.0, 'jump': 8.0, 'crouch': 12.0,
                'stretch': 3.0, 'grabbed': 4.0, 'fall': 2.0,
                'hang': 2.2, 'climb': 5.0, 'lounge': 0.8,
                'eat': 2.2}.get(a, 1.0)

    def move(self, dt):
        b = self.brain
        if b.tempo <= 0:
            return
        if b.action in ('walk', 'run'):
            # бег заметно быстрее ходьбы (×3.0), но кадры переключаются
            # от ПРОЙДЕННОГО ПУТИ — лапы перебирают ровно с той скоростью,
            # с которой фигурка едет по экрану, без «скольжения» и без
            # мельтешения (stride подобран так, чтобы на бегу было
            # ~9-10 кадров/с: перебор лап виден, но не рябит).
            # Формула одинакова для всех зверушек — скорости равны.
            k = 3.0 if b.action == 'run' else 1.0
            dx = b.direction * self.speed * k * dt * b.tempo
            self.pos.setX(self.pos.x() + dx)
            stride = max(7.0, self.body_height() *
                         (0.075 if b.action == 'walk' else 0.16))
            self.body_frame += abs(dx) / stride
            self.px_walked += abs(dx)   # суммарный путь лапами (прогресс)

    # ---------- частицы ----------
    def add_particle(self, name, dx=0.0, dy=-1.0, vx=0.0, vy=-20.0,
                     life=1.4, size=None, flip=False):
        size = size or self.base_h * 0.2
        if len(self.particles) >= 64:
            del self.particles[0]
        self.particles.append(Particle(
            self.pos.x() + dx * self.base_h, self.pos.y() + dy * self.base_h,
            vx, vy, life, name, size, flip))

    def burst(self, kind):
        h = self.base_h
        r = self.rng
        if kind == 'hearts':
            for _ in range(5):
                self.add_particle(r.choice(['heart_s', 'heart_b']),
                                  dx=r.uniform(-0.3, 0.3), dy=-1.0,
                                  vx=r.uniform(-24, 24), vy=r.uniform(-46, -30),
                                  life=r.uniform(1.2, 2.0), size=h * 0.15)
        elif kind in ('jump', 'drop'):
            self.add_particle('star', dx=0.2, dy=-1.05, vx=18, vy=-38, life=1.0, size=h * 0.2)
            self.add_particle('dust', dx=-0.28, dy=-0.02, vx=-16, vy=-8, life=0.7, size=h * 0.2)
            self.add_particle('dust', dx=0.28, dy=-0.02, vx=16, vy=-8, life=0.7, size=h * 0.2)
        elif kind == 'angry':
            for _ in range(3):
                self.add_particle('smoke', dx=r.uniform(-0.15, 0.15), dy=-1.02,
                                  vx=r.uniform(-8, 8), vy=-32, life=1.0, size=h * 0.14)
        elif kind == 'curious':
            self.add_particle('star', dx=0.15 * self.brain.direction, dy=-1.05,
                              vx=6 * self.brain.direction, vy=-20, life=0.9, size=h * 0.15)

    # ---------- отрисовка ----------
    def _visual_state(self):
        """Снять неизменяемый снимок состояния для визуального backend."""
        blink_suffix = ''
        if self.blink_active():
            age = self.blink_total - self.blink_left
            blink_suffix = 'half' if age < 0.05 or self.blink_left < 0.05 else 'blink'
        return VisualState(
            pet=self.sprites.pet,
            action=self.brain.action,
            face=self.brain.face,
            direction=self.brain.direction,
            body_frame=self.body_frame,
            base_height=self.body_height(),
            adventure_pose=self.adventure_pose,
            blink_suffix=blink_suffix,
            eat_progress=self.eat_progress,
            dt=self._frame_dt,
            distance=self._frame_distance,
            speed=self._frame_speed,
            tempo=self.brain.tempo)

    def _pick_sheet(self):
        """Совместимость со старыми проверками; выбор выполняет backend."""
        return self.visual_backend.pick_sheet(self._visual_state())

    def _pick_base_sheet(self):
        return self.visual_backend.pick_base_sheet(self._visual_state())

    def say(self, text, dur=5.0):
        """Показать облачко с фразой над головой на dur секунд."""
        self.bubble_text = str(text)[:240]
        self.bubble_left = max(0.1, min(float(dur), 30.0))
        self.bubble_dur = self.bubble_left

    def bubble_active(self):
        return bool(self.bubble_text) and self.bubble_left > 0

    # ---------- отрисовка ----------
    def _cookie_pose(self, floor_line, frame=None):
        """Позиция/размер/прозрачность печеньки во время одной трапезы.

        До 62% действия печенька лежит между передними лапками; затем
        подносится ко рту. Размер и непрозрачность остаются постоянными:
        съеденные части вырезаются отдельными укусами в sprites.py.
        """
        if self.eat_progress is None:
            return None
        t = max(0.0, min(1.0, self.eat_progress))
        if t >= 0.985:
            return None
        lift = max(0.0, min(1.0, (t - 0.62) / 0.24))
        lift = lift * lift * (3.0 - 2.0 * lift)  # smoothstep
        direction = self.brain.direction
        hold_x = self.pos.x() + direction * self.base_h * 0.12
        mouth_x = self.pos.x() + direction * self.base_h * 0.31
        hold_y = floor_line - self.base_h * (0.38 + 0.012 * math.sin(t * 8 * math.pi))
        mouth_y = floor_line - self.base_h * 0.68
        if frame is not None and frame.front_paws and frame.mouth is not None:
            # BodyFrame хранит точки в координатах изображения. Переводим их в
            # экранные ровно тем же преобразованием, которым рисуется тело.
            bx = self.pos.x() - frame.center_x
            by = floor_line - frame.height - frame.pad_bottom
            first, second = frame.front_paws
            hold_x = bx + (first.x() + second.x()) * 0.5
            hold_y = by + (first.y() + second.y()) * 0.5 \
                - self.base_h * 0.012 * math.sin(t * 8 * math.pi)
            mouth_x = bx + frame.mouth.x()
            mouth_y = by + frame.mouth.y()
        x = hold_x + (mouth_x - hold_x) * lift
        y = hold_y + (mouth_y - hold_y) * lift
        return x, y, self.base_h * 0.23, 1.0

    def _cookie_bite_stage(self):
        if self.eat_progress is None:
            return 0
        t = max(0.0, min(1.0, self.eat_progress))
        thresholds = (0.70, 0.77, 0.84, 0.91, 0.955)
        return sum(t >= threshold for threshold in thresholds)

    def paint(self, painter):
        if self.sprites is None:
            return
        b = self.brain
        h = self.base_h
        a = b.action
        # покачивание в такт шагу: два «приземления» за цикл из 6 кадров
        amp = {'walk': 0.016, 'run': 0.022}.get(a, 0.0)
        bob = math.sin(self.body_frame * math.pi / 3.0) * amp * h
        if a in ('sleep', 'lounge'):
            # медленное «дыхание» (позиционный bob, размер не меняется)
            bob = math.sin(self.body_frame * 1.2) * 0.008 * h
        elif a == 'sit':
            bob = math.sin(b.time * 1.7) * 0.0035 * h
        elif a == 'climb':
            bob = math.sin(self.body_frame * math.pi) * 0.008 * h
        # подскок при прыжке
        squash = 0.0
        if a == 'jump':
            squash = -abs(math.sin(min(self.body_frame, math.pi))) * 0.16 * h

        # Тело рисуется ОДНИМ кадром без кроссфейдов. Текстурный backend
        # использует тот же PNG, центр и базовую линию; меняется только сетка.
        frame = self.visual_backend.render(self._visual_state())
        body_h = frame.height
        img = frame.image
        self._hit_size = (float(img.width()), float(body_h))
        cx_off = frame.center_x
        pad_bottom = frame.pad_bottom
        if not frame.legacy_motion:
            bob = 0.0
            squash = 0.0
        floor_line = self.pos.y() + bob + squash
        if a == 'run' and frame.legacy_motion:
            # наклон корпуса вперёд на бегу (вокруг точки опоры)
            painter.save()
            painter.translate(self.pos.x(), floor_line)
            painter.rotate(6.0 * b.direction)
            painter.drawImage(int(-cx_off), int(-body_h - pad_bottom), img)
            painter.restore()
        elif a == 'grabbed' and frame.legacy_motion:
            # перенос: вместо мельтешения кадрами — плавное покачивание
            # всей фигурки (как зверёк, висящий в руке): лёгкий маятник
            # от времени + отклик на движение мыши (body_frame растёт
            # от пройденного курсором пути, см. app._handle_drag).
            sway = math.sin(b.time * 2.2) * 1.6 + \
                math.sin(self.body_frame * 0.9) * 3.5
            painter.save()
            painter.translate(self.pos.x(), floor_line)
            painter.rotate(sway)
            painter.drawImage(int(-cx_off), int(-body_h - pad_bottom), img)
            painter.restore()
        elif a in ('hang', 'climb') and self.adventure_pose != 'bottom' \
                and frame.legacy_motion:
            scramble = a == 'climb' and self.sprites.pet in ('cat', 'terrier')
            # Кот и собака карабкаются БОКОМ: обычный цикл лап повёрнут
            # к стене, корпус покачивается от перебирания. Раньше оба
            # использовали узкую фронтальную «висячую» позу почти без хода.
            tilt = -62.0 if scramble else (-3.0 if a == 'climb' else 1.5)
            sway = tilt * b.direction + math.sin(self.body_frame * 1.4) * \
                (4.0 if scramble else (2.0 if a == 'climb' else 1.0))
            painter.save()
            painter.translate(self.pos.x(), floor_line)
            painter.rotate(sway)
            painter.drawImage(int(-cx_off), int(-body_h - pad_bottom), img)
            painter.restore()
        elif a == 'hang' and self.adventure_pose == 'bottom':
            painter.drawImage(int(self.pos.x() - cx_off),
                              int(floor_line + pad_bottom), img)
        else:
            bx = int(self.pos.x() - cx_off)
            by = int(floor_line - body_h - pad_bottom)
            painter.drawImage(bx, by, img)

        cookie_pose = self._cookie_pose(floor_line, frame) if a == 'eat' else None
        if cookie_pose and self.sprites.has(self.sprites.PART['cookie']):
            cx, cy, size, alpha = cookie_pose
            cookie = get_bitten_cookie(
                self.sprites.pet, self.sprites.PART['cookie'], int(size),
                self._cookie_bite_stage(), b.direction)
            painter.drawImage(int(cx - cookie.width() / 2),
                              int(cy - cookie.height() / 2), cookie)

        # частицы (с затуханием через opacity)
        painter.save()
        for p in self.particles:
            alpha = p.alpha
            if alpha <= 0.02:
                continue
            img = get(self.sprites.pet, self.sprites.PART.get(p.name, 'part_star'),
                      int(p.size), p.flip)
            painter.setOpacity(alpha)
            painter.drawImage(int(p.x) - img.width() // 2,
                              int(p.y) - img.height() // 2, img)
        painter.restore()

        if self.bubble_active():
            self._paint_bubble(painter, body_h)

    def _paint_bubble(self, painter, body_h):
        """Облачко с фразой: белое скруглённое + хвостик к голове.

        Плавно появляется и гаснет (0.3 с). Положение — над головой,
        с зажимом в границы экрана, чтобы не улетать за край."""
        from PySide6.QtGui import QFont, QFontMetrics, QPen, QColor
        from PySide6.QtCore import QRectF, QPointF, Qt

        font = QFont('Segoe UI', max(9, int(self.base_h * 0.085)))
        font.setBold(True)
        fm = QFontMetrics(font)
        text = self.bubble_text
        tw = fm.horizontalAdvance(text)
        th = fm.height()
        pad_x, pad_y = 10, 7
        bw, bh = tw + 2 * pad_x, th + 2 * pad_y
        dev_w = painter.device().width()
        x = min(max(8.0, self.pos.x() - bw / 2), dev_w - bw - 8.0)
        # низ облачка — над головой с небольшим зазором
        y = self.pos.y() - body_h - 10 - bh
        if y < 6:
            y = self.pos.y() + 6  # совсем у края экрана — покажем снизу

        # плавность появления/исчезновения
        fade = min(1.0, (self.bubble_dur - self.bubble_left) / 0.3,
                   self.bubble_left / 0.3)
        painter.save()
        painter.setOpacity(max(0.0, fade))
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(70, 45, 30), 2))
        painter.setBrush(QColor(255, 255, 250))
        painter.drawRoundedRect(QRectF(x, y, bw, bh), 9, 9)
        # хвостик
        tail_cx = min(max(x + 14, self.pos.x()), x + bw - 14)
        painter.drawPolygon([QPointF(tail_cx - 6, y + bh - 1),
                             QPointF(tail_cx + 6, y + bh - 1),
                             QPointF(self.pos.x(), y + bh + 9)])
        painter.setPen(QColor(60, 40, 28))
        painter.setFont(font)
        painter.drawText(QRectF(x + pad_x, y + pad_y, tw, th),
                         Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

