# -*- coding: utf-8 -*-
"""Создаёт кадры оконного приключения из нативного арта каждого питомца."""
import os
import sys

sys.path.insert(0, r'C:\pylib')

from PIL import Image, ImageDraw

BASE = os.path.dirname(os.path.abspath(__file__))
SPRITES = os.path.join(BASE, 'assets', 'sprites')
BLINK_BASES = {
    'hamster': ('react_00', 'react_03', 'react_02', 'react_19', 'react_08'),
    'cat': ('react_00', 'react_02', 'react_19'),
    'terrier': ('react_00', 'react_02', 'react_19'),
}
CLOSED_POSE = {'hamster': 'sit_1', 'cat': 'react_08', 'terrier': 'react_08'}


def load(pet, name):
    return Image.open(os.path.join(SPRITES, pet, name + '.png')).convert('RGBA')


def save(img, pet, name):
    img.save(os.path.join(SPRITES, pet, name + '.png'))


def cookie():
    im = Image.new('RGBA', (128, 128), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((8, 8, 120, 120), fill=(75, 40, 24, 255))
    d.ellipse((15, 13, 115, 113), fill=(211, 145, 70, 255))
    d.ellipse((25, 22, 92, 63), fill=(235, 177, 94, 255))
    for box in ((37, 35, 51, 49), (76, 31, 91, 47), (72, 72, 90, 89),
                (34, 77, 49, 92), (51, 57, 62, 68)):
        d.ellipse(box, fill=(83, 45, 29, 255))
    return im


def sweat():
    im = Image.new('RGBA', (64, 96), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.polygon([(32, 3), (10, 50), (54, 50)], fill=(55, 105, 145, 255))
    d.ellipse((9, 35, 55, 88), fill=(55, 105, 145, 255))
    d.polygon([(32, 12), (17, 51), (47, 51)], fill=(150, 220, 245, 255))
    d.ellipse((16, 42, 48, 80), fill=(150, 220, 245, 255))
    d.ellipse((24, 45, 33, 58), fill=(235, 252, 255, 230))
    return im


def reference_sheet(generated):
    thumbs = []
    for pet, name in generated:
        im = load(pet, name)
        im.thumbnail((150, 150), Image.Resampling.LANCZOS)
        thumbs.append((pet, name, im))
    cols = 6
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * 190, rows * 195), (245, 242, 236))
    d = ImageDraw.Draw(sheet)
    for i, (pet, name, im) in enumerate(thumbs):
        x, y = (i % cols) * 190, (i // cols) * 195
        sheet.paste(im, (x + (190 - im.width) // 2, y + 5), im)
        d.text((x + 5, y + 160), pet + '/' + name, fill=(45, 35, 30))
    out = os.path.join(BASE, '_gen', 'adventure_references.png')
    sheet.save(out)
    print('reference:', out)


def main():
    generated = []
    for pet, sources in BLINK_BASES.items():
        closed = load(pet, CLOSED_POSE[pet])
        for source in sources:
            for suffix in ('_half', '_blink'):
                name = source + suffix
                save(closed, pet, name)
                generated.append((pet, name))

        normal = load(pet, 'react_00')
        held = load(pet, 'react_02')
        rest = load(pet, 'sleep_0')
        happy = load(pet, 'react_08' if pet != 'terrier' else 'react_06')
        for i in range(3):
            name = 'adv_hang_side_%d' % i
            save(held, pet, name)
            generated.append((pet, name))
            name = 'adv_hang_bottom_%d' % i
            save(held.rotate(180), pet, name)
            generated.append((pet, name))
        for i in range(4):
            name = 'adv_climb_%d' % i
            save(held, pet, name)
            generated.append((pet, name))
        for i in range(2):
            name = 'adv_lounge_%d' % i
            save(rest, pet, name)
            generated.append((pet, name))
        for i, frame in enumerate((normal, happy, happy, normal)):
            name = 'adv_eat_%d' % i
            save(frame, pet, name)
            generated.append((pet, name))
        save(cookie(), pet, 'part_cookie')
        save(sweat(), pet, 'part_sweat')
    reference_sheet(generated)
    print('created', len(generated), 'native character frames + cookie/sweat')


if __name__ == '__main__':
    main()
