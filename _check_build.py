# -*- coding: utf-8 -*-
"""Проверка свежести onedir-сборки и наличия новых ресурсов."""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(BASE, 'dist', 'Zverushka', 'Zverushka.exe')
SOURCES = ('app.py', 'brain.py', 'pet.py', 'sprites.py', 'progress.py')


def main():
    if not os.path.isfile(EXE):
        print('FAIL: нет', EXE)
        return 1
    exe_time = os.path.getmtime(EXE)
    stale = [name for name in SOURCES
             if os.path.getmtime(os.path.join(BASE, name)) > exe_time]
    if stale:
        print('FAIL: EXE старше исходников:', ', '.join(stale))
        return 1
    missing = []
    for pet in ('hamster', 'cat', 'terrier'):
        for name in ('react_00_half.png', 'react_00_blink.png',
                     'adv_climb_0.png', 'adv_hang_bottom_0.png',
                     'adv_lounge_0.png', 'adv_eat_0.png',
                     'part_cookie.png', 'part_sweat.png'):
            path = os.path.join(BASE, 'dist', 'Zverushka', 'assets',
                                'sprites', pet, name)
            if not os.path.isfile(path):
                missing.append(pet + '/' + name)
    if missing:
        print('FAIL: в сборке нет ресурсов:', ', '.join(missing))
        return 1
    print('OK: onedir EXE свежий, новые спрайты всех питомцев включены')
    return 0


if __name__ == '__main__':
    sys.exit(main())
