# -*- coding: utf-8 -*-
"""Диагностические листы исходных PNG для локальных век и укусов."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / 'previews'
OUT.mkdir(exist_ok=True)
NAMES = (
    'react_00', 'walk_2', 'walk_3', 'sleep_0', 'react_01', 'react_02',
    'react_03', 'react_05', 'react_06', 'react_07', 'react_08', 'react_14',
    'react_15', 'react_16', 'react_17', 'react_19',
    'adv_hang_side_0', 'adv_hang_bottom_0', 'adv_climb_0',
    'adv_lounge_0', 'adv_eat_0', 'adv_eat_2',
)
for pet in ('cat', 'hamster', 'terrier'):
    thumbs = []
    for name in NAMES:
        path = ROOT / 'assets' / 'sprites' / pet / (name + '.png')
        if not path.is_file():
            continue
        image = Image.open(path).convert('RGBA')
        print(pet, name, image.size, path.stat().st_size)
        image.thumbnail((180, 180), Image.Resampling.NEAREST)
        thumbs.append((name, image.copy()))
    width = 6 * 220
    height = ((len(thumbs) + 5) // 6) * 220
    sheet = Image.new('RGB', (width, height), (245, 241, 234))
    draw = ImageDraw.Draw(sheet)
    for index, (name, image) in enumerate(thumbs):
        x, y = (index % 6) * 220, (index // 6) * 220
        sheet.paste(image, (x + (220 - image.width) // 2, y + 5), image)
        draw.text((x + 8, y + 195), name, fill=(45, 35, 30))
    target = OUT / ('blink_sources_%s.png' % pet)
    sheet.save(target)
    print('saved', target, target.stat().st_size)
