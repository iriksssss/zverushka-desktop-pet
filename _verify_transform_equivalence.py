# -*- coding: utf-8 -*-
"""Временная побитовая сверка оптимизированной деформации с исходной."""
from dataclasses import fields
from pathlib import Path
import random
import sys
import types
import zipfile

sys.path.insert(0, r'C:\pylib')
sys.path.insert(0, str(Path(__file__).resolve().parent))

from rendering.skin_deformation import SkinDeformation


archive = Path(__file__).resolve().parent.parent / 'Zverushka_v1.2.1_textured_motion.zip'
with zipfile.ZipFile(archive) as package:
    source_name = next(name for name in package.namelist()
                       if name.endswith('rendering/skin_deformation.py'))
    source = package.read(source_name).decode('utf-8')
source = source.replace('from .maths import clamp', 'from rendering.maths import clamp')
old_module = types.ModuleType('_original_skin_deformation')
sys.modules[old_module.__name__] = old_module
exec(compile(source, source_name, 'exec'), old_module.__dict__)
OriginalDeformation = old_module.SkinDeformation

assert [field.name for field in fields(OriginalDeformation)] == [
    field.name for field in fields(SkinDeformation)]
names = [field.name for field in fields(SkinDeformation)
         if field.name not in ('direction', 'pet')]
rng = random.Random(20261229)
comparisons = 0
for sample in range(120):
    values = {name: rng.uniform(-2.5, 2.5) for name in names}
    values['squash'] = rng.uniform(-0.055, 0.055)
    values['roll'] = rng.uniform(-0.055, 0.055)
    values['head_roll'] = rng.uniform(-0.08, 0.08)
    values['direction'] = -1 if sample % 2 else 1
    values['pet'] = ('cat', 'hamster', 'terrier')[sample % 3]
    original = OriginalDeformation(**values)
    optimized = SkinDeformation(**values)
    width = (52, 120, 142, 355)[sample % 4]
    height = (52, 140, 142, 355)[sample % 4]
    for row in range(13):
        y = height * row / 12
        xs = [width * column / 16 for column in range(17)]
        expected = [original.transform(x, y, width, height) for x in xs]
        actual = optimized.transform_row(xs, y, width, height)
        for x, wanted, received in zip(xs, expected, actual):
            assert received == wanted, (sample, x, y, wanted, received)
            assert optimized.transform(x, y, width, height) == wanted
            comparisons += 1
print('Побитово совпали координаты деформации:', comparisons)
