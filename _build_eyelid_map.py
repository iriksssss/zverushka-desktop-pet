# -*- coding: utf-8 -*-
"""Найти глаза по бликам в неизменных PNG и записать локальные рамки век."""
from collections import deque
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / 'previews'
OUT.mkdir(exist_ok=True)

# В этих PNG глаза уже закрыты художником: локальные века не нужны.
CLOSED_EYES = {
    'cat': {'adv_eat_1', 'adv_eat_2', 'adv_lounge_0', 'adv_lounge_1',
            'react_06', 'react_08', 'sleep_0'},
    'hamster': {'adv_lounge_0', 'adv_lounge_1', 'sleep_0'},
    'terrier': {'adv_eat_1', 'adv_eat_2', 'adv_lounge_0', 'adv_lounge_1',
                'react_06', 'react_08', 'sleep_0'},
}
# У хомячка в профиль виден один глаз; второй блик принадлежит носу/контуру.
HAMSTER_PROFILE = {'sit_0', 'sit_3', 'walk_0', 'walk_7'}
# В этих кадрах большой глаз уже закрыт, а маленький дальний ещё открыт.
HAMSTER_SMALL_EYE = {'sit_1', 'sit_2'}


def components(mask):
    """Небольшие 8-связные компоненты без дополнительных зависимостей."""
    height, width = mask.shape
    seen = np.zeros(mask.shape, dtype=bool)
    result = []
    for y, x in zip(*np.where(mask)):
        if seen[y, x]:
            continue
        queue = deque([(int(y), int(x))])
        seen[y, x] = True
        points = []
        while queue:
            cy, cx = queue.popleft()
            points.append((cy, cx))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = cy + dy, cx + dx
                    if (0 <= ny < height and 0 <= nx < width
                            and mask[ny, nx] and not seen[ny, nx]):
                        seen[ny, nx] = True
                        queue.append((ny, nx))
        result.append(points)
    return result


def dark_component(mask, x, y, radius):
    height, width = mask.shape
    x0, x1 = max(0, int(x - radius)), min(width, int(x + radius + 1))
    y0, y1 = max(0, int(y - radius)), min(height, int(y + radius + 1))
    candidates = np.argwhere(mask[y0:y1, x0:x1])
    if not len(candidates):
        return None
    distances = ((candidates[:, 1] + x0 - x) ** 2
                 + (candidates[:, 0] + y0 - y) ** 2)
    sy, sx = candidates[int(np.argmin(distances))]
    start = (int(sy + y0), int(sx + x0))
    queue = deque([start])
    seen = {start}
    while queue:
        cy, cx = queue.popleft()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            point = (cy + dy, cx + dx)
            ny, nx = point
            if (0 <= ny < height and 0 <= nx < width and mask[ny, nx]
                    and point not in seen):
                seen.add(point)
                queue.append(point)
    return seen


def detect(image, pet, name=''):
    rgba = np.asarray(image.convert('RGBA'))
    alpha = rgba[:, :, 3]
    ys, xs = np.where(alpha > 8)
    if not len(xs):
        return [], (0, 0, image.width - 1, image.height - 1)
    x0, y0, x1, y1 = (int(xs.min()), int(ys.min()),
                      int(xs.max()), int(ys.max()))
    rgb = rgba[:, :, :3].astype(np.int16)
    content_h, content_w = y1 - y0 + 1, x1 - x0 + 1
    white = ((alpha > 180) & (rgb.min(axis=2) > 218)
             & ((rgb.max(axis=2) - rgb.min(axis=2)) < 45))
    dark = (alpha > 180) & (rgb.max(axis=2) < (115 if pet != 'terrier' else 95))
    candidates = []
    for points in components(white):
        area = len(points)
        if area < 3 or area > content_w * content_h * 0.0015:
            continue
        py = np.fromiter((p[0] for p in points), dtype=np.int32)
        px = np.fromiter((p[1] for p in points), dtype=np.int32)
        cx, cy = float(px.mean()), float(py.mean())
        bw, bh = int(px.max() - px.min() + 1), int(py.max() - py.min() + 1)
        if not (y0 <= cy <= y0 + content_h * 0.86):
            continue
        if bw > content_h * 0.075 or bh > content_h * 0.075:
            continue
        radius = max(4.0, content_h * 0.040)
        lx0, lx1 = max(0, int(cx - radius)), min(image.width, int(cx + radius + 1))
        ly0, ly1 = max(0, int(cy - radius)), min(image.height, int(cy + radius + 1))
        local_dark = float(dark[ly0:ly1, lx0:lx1].mean())
        candidates.append([cx, cy, area, local_dark])
    # Несколько бликов одного глаза объединяются, соседние глаза — нет.
    clusters = []
    for candidate in sorted(candidates, key=lambda item: -item[2]):
        for cluster in clusters:
            if math_distance(candidate, cluster[0]) < content_h * 0.035:
                cluster.append(candidate)
                break
        else:
            clusters.append([candidate])
    eyes = []
    for cluster in clusters:
        weight = sum(item[2] for item in cluster)
        cx = sum(item[0] * item[2] for item in cluster) / weight
        cy = sum(item[1] * item[2] for item in cluster) / weight
        score = sum(item[3] * item[2] for item in cluster) / weight
        eyes.append({'cx': cx, 'cy': cy, 'score': score, 'weight': weight})
    pairs = []
    for i, first in enumerate(eyes):
        for second in eyes[i + 1:]:
            dx = abs(first['cx'] - second['cx'])
            dy = abs(first['cy'] - second['cy'])
            if dx < content_w * 0.10 or dy > content_h * 0.065:
                continue
            if pet == 'terrier':
                # Нос терьера тоже тёмный и имеет белый блик. В обычных позах
                # глаза выше носа, а в перевёрнутом висении — ниже него.
                if first['score'] < 0.75 or second['score'] < 0.75:
                    continue
                direction = 1.0 if name.startswith('adv_hang_bottom_') else -1.0
                score = (direction * (first['cy'] + second['cy']) / (2.0 * content_h)
                         + dx / content_w * 0.03)
            else:
                score = first['score'] + second['score'] - dy / content_h
            pairs.append((score, first, second))
    if pet == 'hamster' and name in HAMSTER_SMALL_EYE and eyes:
        selected = [max(eyes, key=lambda eye: eye['cx'])]
    elif pet == 'hamster' and name in HAMSTER_PROFILE and eyes:
        selected = [max(eyes, key=lambda eye: eye['score'] + eye['weight'] * 0.0001)]
    elif pairs:
        _, first, second = max(pairs, key=lambda item: item[0])
        selected = [first, second]
    elif eyes:
        selected = [max(eyes, key=lambda eye: eye['score'] + eye['weight'] * 0.0001)]
    else:
        selected = []
    boxes = []
    for eye in selected:
        cx, cy = eye['cx'], eye['cy']
        fixed_profile = (pet == 'terrier' or
                         (pet == 'hamster' and
                          name in (HAMSTER_PROFILE | HAMSTER_SMALL_EYE)))
        component = None if fixed_profile else dark_component(
            dark, cx, cy, content_h * 0.055)
        box = None
        if fixed_profile:
            if pet == 'terrier':
                width, height = content_h * 0.130, content_h * 0.160
            elif name in HAMSTER_SMALL_EYE:
                width, height = content_h * 0.065, content_h * 0.105
            else:
                width, height = content_h * 0.115, content_h * 0.150
            box = [cx, cy, width, height]
        if box is None and component:
            py = np.fromiter((p[0] for p in component), dtype=np.int32)
            px = np.fromiter((p[1] for p in component), dtype=np.int32)
            bw = int(px.max() - px.min() + 1)
            bh = int(py.max() - py.min() + 1)
            if (3 <= len(component) <= content_w * content_h * 0.035
                    and bw < content_w * 0.28 and bh < content_h * 0.28
                    and px.min() <= cx <= px.max() and py.min() <= cy <= py.max()):
                pad_x, pad_y = bw * 0.18 + 1.0, bh * 0.15 + 1.0
                box = [(float(px.min()) + float(px.max()) + 1) / 2,
                       (float(py.min()) + float(py.max()) + 1) / 2,
                       bw + 2 * pad_x, bh + 2 * pad_y]
        if box is None:
            if pet == 'hamster':
                width, height = content_h * 0.110, content_h * 0.145
            elif pet == 'terrier':
                width, height = content_h * 0.072, content_h * 0.085
                cy += content_h * 0.012
            else:
                width, height = content_h * 0.105, content_h * 0.125
            box = [cx, cy, width, height]
        boxes.append(box)
    boxes.sort(key=lambda box: box[0])
    normalized = [[(cx - x0) / content_w, (cy - y0) / content_h,
                   width / content_w, height / content_h]
                  for cx, cy, width, height in boxes]
    return normalized, (x0, y0, x1, y1)


def math_distance(first, second):
    return ((first[0] - second[0]) ** 2 + (first[1] - second[1]) ** 2) ** 0.5


def main():
    maps = {}
    for pet in ('cat', 'hamster', 'terrier'):
        folder = ROOT / 'assets' / 'sprites' / pet
        frames = {}
        overlay_data = []
        for path in sorted(folder.glob('*.png')):
            name = path.stem
            if (name.startswith('part_') or name in ('icon',)
                    or name.endswith(('_blink', '_half'))):
                continue
            image = Image.open(path).convert('RGBA')
            if name in CLOSED_EYES.get(pet, set()):
                eyes, bbox = [], (0, 0, image.width - 1, image.height - 1)
            else:
                eyes, bbox = detect(image, pet, name)
            if eyes:
                frames[name] = eyes
            overlay_data.append((name, image, eyes, bbox))
        maps[pet] = frames
        target = folder / 'eyelids.json'
        target.write_text(json.dumps({'version': 1, 'frames': frames},
                                     ensure_ascii=False, indent=2), encoding='utf-8')
        cell_w = cell_h = 230
        sheet = Image.new('RGB', (cell_w * 6, cell_h * ((len(overlay_data) + 5) // 6)),
                          (245, 241, 234))
        draw = ImageDraw.Draw(sheet)
        for index, (name, source, eyes, bbox) in enumerate(overlay_data):
            x, y = (index % 6) * cell_w, (index // 6) * cell_h
            thumb = source.copy()
            thumb.thumbnail((205, 195), Image.Resampling.NEAREST)
            scale = thumb.width / source.width
            sheet.paste(thumb, (x + (cell_w - thumb.width) // 2, y + 3), thumb)
            ox = x + (cell_w - thumb.width) // 2
            x0, y0, x1, y1 = bbox
            cw, ch = x1 - x0 + 1, y1 - y0 + 1
            for cx, cy, width, height in eyes:
                rect = (ox + (x0 + (cx - width / 2) * cw) * scale,
                        y + 3 + (y0 + (cy - height / 2) * ch) * scale,
                        ox + (x0 + (cx + width / 2) * cw) * scale,
                        y + 3 + (y0 + (cy + height / 2) * ch) * scale)
                draw.rectangle(rect, outline=(230, 45, 55), width=2)
            draw.text((x + 6, y + 207), '%s: %d' % (name, len(eyes)),
                      fill=(45, 35, 30))
        preview = OUT / ('eyelid_boxes_%s.png' % pet)
        sheet.save(preview)
        print(pet, 'frames with eyes:', len(frames), 'preview:', preview,
              preview.stat().st_size)
    (OUT / 'eyelid_map_summary.json').write_text(
        json.dumps(maps, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
