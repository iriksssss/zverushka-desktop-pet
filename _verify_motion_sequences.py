# -*- coding: utf-8 -*-
"""Покадровый и числовой контроль естественности движения исходных PNG."""
import json
import sys
from pathlib import Path

sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication

from rendering import SpriteBackend, TexturedPetBackend, VisualState
from sprites import PetSprites

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / 'previews'
OUT.mkdir(exist_ok=True)
DT = 1.0 / 60.0
PETS = ('cat', 'hamster', 'terrier')
DEFORMATION_NAMES = (
    'squash', 'roll', 'head_roll', 'head_pitch', 'head_x', 'head_z',
    'chest_z', 'lift', 'tail', 'tail_side', 'front_swing', 'front_lift',
    'hind_swing', 'hind_lift', 'ear', 'beard', 'fur', 'turn',
)
ROWS = (
    ('sit', 'Покой / дыхание', 'normal'),
    ('walk', 'Шаг', 'normal'),
    ('run', 'Бег', 'normal'),
    ('grabbed', 'Перенос', 'surprised'),
    ('sleep', 'Сон', 'sleepy'),
    ('turn', 'Плавный разворот', 'normal'),
)


def make_state(pet, action, face, body_frame, frame, direction=1):
    moving = action in ('walk', 'run', 'turn')
    speed = (120.0 if action in ('walk', 'turn') else 180.0) if moving else 0.0
    return VisualState(
        pet=pet, action='walk' if action == 'turn' else action, face=face,
        direction=direction, body_frame=body_frame, base_height=96.0,
        dt=DT, distance=speed * DT, speed=speed, tempo=1.0,
    )


def draw_frame(painter, frame, center_x, floor_y):
    painter.drawImage(
        int(center_x - frame.center_x),
        int(floor_y - frame.height - frame.pad_bottom), frame.image)


def longest_plateau(values):
    rounded = [round(value, 6) for value in values]
    longest = current = 1
    for previous, value in zip(rounded, rounded[1:]):
        current = current + 1 if value == previous else 1
        longest = max(longest, current)
    return longest


def sequence(pet, action, face):
    sprites = SpriteBackend(PetSprites(pet))
    backend = TexturedPetBackend(pet, SpriteBackend(PetSprites(pet)))
    body_frame = 0.0
    captured = []
    track = []
    directions = []
    turns = []
    total_frames = 30 + (8 * 3 if action == 'turn' else 8 * 6)
    for index in range(total_frames + 1):
        direction = -1 if action == 'turn' and index >= 30 else 1
        current = make_state(pet, action, face, body_frame, index, direction)
        original = sprites.render(current)
        textured = backend.render(current)
        values = backend.last_deformation._motion_values()
        track.append(values)
        directions.append(backend.last_deformation.direction)
        turns.append(backend.last_deformation.turn)
        sample = index >= 30 and (
            (index - 30) % (3 if action == 'turn' else 6) == 0)
        if sample and len(captured) < 8:
            captured.append((original, textured))
        if action in ('walk', 'run', 'turn'):
            stride = 96.0 * (0.075 if action in ('walk', 'turn') else 0.16)
            body_frame += current.distance / stride
        else:
            body_frame += DT * 6.0
    backend.dispose()
    steady = track[30:]
    report = {
        'range': {
            name: max(values[i] for values in track)
                  - min(values[i] for values in track)
            for i, name in enumerate(DEFORMATION_NAMES)
        },
        'max_step': max(
            abs(b - a) for previous, current in zip(track, track[1:])
            for a, b in zip(previous, current)),
        'steady_max_step': max(
            abs(b - a) for previous, current in zip(steady, steady[1:])
            for a, b in zip(previous, current)),
        'plateaus': {
            name: longest_plateau([values[i] for values in steady])
            for i, name in enumerate(DEFORMATION_NAMES)
            if name in ('head_z', 'tail_side', 'front_swing', 'hind_swing')
        },
        'direction_changes': [
            [index, value] for index, value in enumerate(directions)
            if index == 0 or value != directions[index - 1]
        ],
        'turn_peak': max(turns),
    }
    if action in ('walk', 'run'):
        assert report['range']['front_swing'] > 0.5, (pet, action, report)
        assert report['range']['hind_swing'] > 0.5, (pet, action, report)
        assert report['steady_max_step'] < 2.5, (pet, action, report)
        for name in ('front_swing', 'hind_swing', 'head_z', 'tail_side'):
            assert report['plateaus'][name] <= 4, (pet, action, name, report)
    if action == 'sit':
        assert report['plateaus']['head_z'] <= 4, (pet, action, report)
    if action == 'turn':
        assert directions[:30] == [1] * 30, (pet, directions)
        assert -1 in directions and directions[30] == 1, (pet, directions)
        assert report['turn_peak'] > 0.95, (pet, report['turn_peak'])
    return captured, report


def sheet(pet, rows):
    cell_w, cell_h, header = 300, 176, 32
    width = cell_w * 8
    height = header + len(rows) * cell_h
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor('#f5f1ea'))
    painter = QPainter(image)
    painter.setFont(QFont('Segoe UI', 10))
    painter.setPen(QColor('#332b28'))
    painter.drawText(12, 22, '%s — слева исходный PNG, справа живой mesh; 60 Гц' % pet)
    painter.setFont(QFont('Segoe UI', 8))
    for row, (action, captured) in enumerate(rows):
        top = header + row * cell_h
        painter.setPen(QColor('#50443e'))
        painter.drawText(8, top + 15, ROWS[row][1])
        painter.setPen(QPen(QColor('#d4c9bd'), 1))
        painter.drawLine(0, top + 22, width, top + 22)
        for column, (original, textured) in enumerate(captured):
            left = column * cell_w
            floor = top + cell_h - 14
            painter.setPen(QPen(QColor('#d8cec4'), 1, Qt.PenStyle.DashLine))
            painter.drawLine(left + 5, floor, left + cell_w - 5, floor)
            painter.setPen(QPen(QColor('#e0d7ce'), 1))
            painter.drawLine(left + cell_w // 2, top + 27,
                             left + cell_w // 2, floor + 7)
            draw_frame(painter, original, left + 75, floor)
            draw_frame(painter, textured, left + 225, floor)
            painter.setPen(QColor('#756a63'))
            painter.drawText(left + 8, top + cell_h - 2, 'PNG')
            painter.drawText(left + 155, top + cell_h - 2, 'LIVE')
    painter.end()
    path = OUT / ('motion_natural_%s.png' % pet)
    if not image.save(str(path)):
        raise RuntimeError('Не удалось сохранить %s' % path)
    return path


def main():
    app = QApplication.instance() or QApplication([])
    reports = {}
    for pet in PETS:
        rows = []
        reports[pet] = {}
        for action, _, face in ROWS:
            captured, report = sequence(pet, action, face)
            reports[pet][action] = report
            rows.append((action, captured))
        path = sheet(pet, rows)
        print(path)
    report_path = OUT / 'motion_natural_metrics.json'
    report_path.write_text(json.dumps(reports, ensure_ascii=False, indent=2),
                           encoding='utf-8')
    print(report_path)


if __name__ == '__main__':
    main()
