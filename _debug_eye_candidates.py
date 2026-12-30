# -*- coding: utf-8 -*-
"""Временная диагностика бликов для ручной проверки карт век."""
import sys
from pathlib import Path
from PIL import Image
import _build_eyelid_map as mapper

ROOT = Path(__file__).resolve().parent


def trace(frame, event, arg):
    if frame.f_code is mapper.detect.__code__ and event == 'return':
        eyes = frame.f_locals.get('eyes')
        if eyes:
            print('candidates:', [(round(e['cx'], 2), round(e['cy'], 2),
                                   round(e['score'], 3), e['weight']) for e in eyes])
    return trace


for pet, names in {
    'terrier': ['adv_hang_bottom_0', 'react_14', 'react_17'],
    'cat': ['sit_0', 'react_06'],
    'hamster': ['sit_0', 'sit_1', 'sleep_0'],
}.items():
    for name in names:
        print('\n', pet, name)
        image = Image.open(ROOT / 'assets' / 'sprites' / pet / (name + '.png'))
        print('source:', image.size)
        sys.settrace(trace)
        result = mapper.detect(image, pet)
        sys.settrace(None)
        print('selected:', result)
