# -*- coding: utf-8 -*-
"""Визуальный регресс локальных век и поэтапных укусов печеньки."""
import os
from pathlib import Path
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from sprites import get_aligned, get_bitten_cookie

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / 'previews'
OUT.mkdir(exist_ok=True)
app = QApplication.instance() or QApplication([])

frames = ('react_00', 'walk_1', 'sit_0', 'sit_1', 'react_05',
          'adv_hang_bottom_0', 'adv_eat_0', 'sleep_0')
for pet in ('cat', 'hamster', 'terrier'):
    cell_w, cell_h = 210, 205
    sheet = QImage(cell_w * 3, cell_h * len(frames),
                   QImage.Format.Format_ARGB32)
    sheet.fill(QColor(245, 241, 234))
    painter = QPainter(sheet)
    painter.setFont(QFont('Segoe UI', 9))
    for row, name in enumerate(frames):
        for column, blink in enumerate(('', 'half', 'blink')):
            image, _, _ = get_aligned(pet, name, 155, blink=blink)
            x = column * cell_w + (cell_w - image.width()) // 2
            y = row * cell_h + 25 + (155 - image.height()) // 2
            painter.drawImage(x, y, image)
            painter.setPen(QColor(45, 35, 30))
            painter.drawText(column * cell_w + 5, row * cell_h + 16,
                             '%s / %s' % (name, blink or 'base'))
    painter.end()
    target = OUT / ('blink_applied_%s.png' % pet)
    sheet.save(str(target))
    print(target, target.stat().st_size)

sheet = QImage(180 * 7, 190 * 3, QImage.Format.Format_ARGB32)
sheet.fill(QColor(245, 241, 234))
painter = QPainter(sheet)
painter.setFont(QFont('Segoe UI', 10))
for row, pet in enumerate(('cat', 'hamster', 'terrier')):
    for stage in range(6):
        image = get_bitten_cookie(pet, 'part_cookie', 125, stage)
        x = stage * 180 + (180 - image.width()) // 2
        y = row * 190 + 30 + (125 - image.height()) // 2
        painter.drawImage(x, y, image)
        painter.setPen(QColor(45, 35, 30))
        painter.drawText(stage * 180 + 8, row * 190 + 20,
                         '%s / укус %d' % (pet, stage))
    painter.drawText(6 * 180 + 40, row * 190 + 90, 'съедено')
painter.end()
target = OUT / 'cookie_bites_v122.png'
sheet.save(str(target))
print(target, target.stat().st_size)
