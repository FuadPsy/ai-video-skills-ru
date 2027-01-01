#!/usr/bin/env python3
"""kamera: проверка превиза ДО рендера и сверка клипа с ним ПОСЛЕ генерации.

  proverka scene.json                числа: длина, стыки, герой в кадре, камера не в стене, скорость
  sverka PREVIZ.mp4 KLIP.mp4 [--ot С] [--do С]   пошла ли камера туда же
Для sverka нужны opencv и numpy. Сеть и видеокарта не нужны. Исходники не меняются.
"""
import argparse, json, math, sys

ERR, WARN = [], []


def smooth(p):
    return p * p * (3 - 2 * p)


def mix(a, b, p):
    return [x + (y - x) * p for x, y in zip(a, b)]


def camera(shot, t):
    p = smooth(min(1, max(0, (t - shot['t0']) / (shot['t1'] - shot['t0']))))
    a, b = shot['from'], shot['to']
    look, pos = mix(a['look'], b['look'], p), mix(a['pos'], b['pos'], p)
    if shot.get('path') == 'arc':
        def polar(k):
            x, z = k['pos'][0] - k['look'][0], k['pos'][2] - k['look'][2]
            return math.atan2(z, x), math.hypot(x, z)
        (a0, r0), (a1, r1) = polar(a), polar(b)
        d = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        an, r = a0 + d * p, r0 + (r1 - r0) * p
        pos = [look[0] + r * math.cos(an), pos[1], look[2] + r * math.sin(an)]
    return pos, look


def where(it, t):
    k = it.get('keys')
    if not k:
        return it['pos']
    if t <= k[0]['t']:
        return k[0]['pos']
    for a, b in zip(k, k[1:]):
        if t <= b['t']:
            return mix(a['pos'], b['pos'], smooth((t - a['t']) / (b['t'] - a['t'])))
    return k[-1]['pos']


def dims(it):
    if it.get('kind') == 'person':
        h = it.get('height', 1.7)
        return [h * .3, h, h * .3]
    if it.get('kind') == 'ball':
        return [it['size'][0]] * 3
    return it.get('size', [1, 1, 1])


def bounds(it, t, pad=0.0):
    """Коробка вокруг предмета; поворот учтён с запасом."""
    p, (x, y, z) = where(it, t), dims(it)
    turns = [it.get('turn', 0)] + [k.get('turn', it.get('turn', 0)) for k in it.get('keys', [])]
    if any(a % 180 for a in turns):
        x = z = math.hypot(x, z)
    return ([p[0] - x / 2 - pad, p[1] - pad, p[2] - z / 2 - pad],
            [p[0] + x / 2 + pad, p[1] + y + pad, p[2] + z / 2 + pad])


def sub(a, b): return [x - y for x, y in zip(a, b)]
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]
def norm(a):
    n = math.sqrt(dot(a, a)) or 1e-9
    return [x / n for x in a]


def project(pos, look, lens, w, h, pt):
    """Точка мира -> доли полукадра: края это -1 и 1."""
    f = norm(sub(look, pos)); r = norm(cross(f, [0, 1, 0])); u = cross(r, f)
    d = sub(pt, pos); z = dot(d, f)
    if z <= 0.05:
        return None
    sv = 36 if h > w else 36 * h / w
    sh = sv * w / h
    return dot(d, r) / z * lens / (sh / 2), dot(d, u) / z * lens / (sv / 2)


def hits(a, b, lo, hi):
    """Отрезок a-b проходит через коробку?"""
    t0, t1 = 0.0, 1.0
    for i in range(3):
        d = b[i] - a[i]
        if abs(d) < 1e-9:
            if not lo[i] <= a[i] <= hi[i]:
                return False
            continue
        x, y = sorted(((lo[i] - a[i]) / d, (hi[i] - a[i]) / d))
        t0, t1 = max(t0, x), min(t1, y)
    return t0 < t1


def proverka(path):
    s = json.load(open(path, encoding='utf-8-sig'))
    w, h, items, shots = s['w'], s['h'], s['items'], s['shots']
    ids = {i['id']: i for i in items}
    if len(ids) != len(items):
        ERR.append('у двух предметов одинаковый id')
    total = shots[-1]['t1']
    if not 3 <= total <= 10:
        ERR.append(f'длина {total} с: нужно 3-10 с, длиннее режь на клипы')
    if shots[0]['t0'] != 0:
        ERR.append('первый план начинается не с нуля')
    for a, b in zip(shots, shots[1:]):
        if abs(a['t1'] - b['t0']) > 1e-6:
            ERR.append(f"дыра или нахлёст на {a['t1']} с")
    if len(shots) > 1:
        WARN.append('больше одного плана: надёжнее один клип на одно движение')
    if len(items) > 20:
        WARN.append(f'{len(items)} предметов: чем подробнее превиз, тем охотнее его копируют')
    for n, sh in enumerate(shots, 1):
        tag = f'план {n}'
        if sh['t1'] <= sh['t0']:
            ERR.append(f'{tag}: нулевая длина'); continue
        it = ids.get(sh['focus'])
        if not it:
            ERR.append(f"{tag}: нет предмета «{sh['focus']}»"); continue
        prev, top, seen, dt = None, 0, set(), 1 / 12
        steps = int((sh['t1'] - sh['t0']) / dt)
        for i in range(steps + 1):
            t = sh['t0'] + i * dt
            pos, look = camera(sh, t)
            if prev:
                top = max(top, math.dist(pos, prev) / dt)
            prev = pos
            if pos[1] < 0.05 and 'floor' not in seen:
                seen.add('floor'); ERR.append(f'{tag}: камера под полом на {t:.1f} с')
            for o in items:
                lo, hi = bounds(o, t, 0.12)
                if all(l <= c <= m for l, c, m in zip(lo, pos, hi)) and o['id'] not in seen:
                    seen.add(o['id']); ERR.append(f"{tag}: камера внутри «{o['id']}» на {t:.1f} с")
            p, d = where(it, t), dims(it)
            aim = [p[0], p[1] + d[1] * (.92 if it.get('kind') == 'person' else .5), p[2]]
            q = project(pos, look, sh['lens'], w, h, aim)
            if (q is None or max(abs(q[0]), abs(q[1])) > .92) and 'out' not in seen:
                seen.add('out'); ERR.append(f"{tag}: «{it['id']}» уходит из кадра на {t:.1f} с")
            for o in items:
                if o is not it and hits(pos, aim, *bounds(o, t)) and ('h', o['id']) not in seen:
                    seen.add(('h', o['id'])); WARN.append(f"{tag}: «{o['id']}» закрывает «{it['id']}» на {t:.1f} с")
        if top > 1.5:
            WARN.append(f'{tag}: камера до {top:.1f} м/с, для спокойного ролика быстро')
        way = math.dist(sh['from']['pos'], sh['to']['pos'])
        if way < .05 and sh['move'] != 'покой':
            WARN.append(f"{tag}: заявлен «{sh['move']}», а камера стоит")
        print(f"{tag}: {sh['move']}, {sh['lens']} мм, путь {way:.2f} м, пик {top:.2f} м/с")
    for m in ERR: print('ОШИБКА ', m)
    for m in WARN: print('СМОТРИ ', m)
    print('ИТОГ:', 'рендерить нельзя' if ERR else 'можно рендерить')
    sys.exit(bool(ERR))


def motion(path, t0, t1):
    """Суммарный сдвиг и масштаб картинки. Возвращает x, y в долях кадра, масштаб, долю удачных шагов."""
    import cv2, numpy as np
    c = cv2.VideoCapture(path)
    if not c.isOpened():
        sys.exit('СТОП: не открылся ' + path)
    fps = c.get(cv2.CAP_PROP_FPS) or 24
    step = max(1, round(fps / 8))
    prev, M, ok, n, i = None, np.eye(3), 0, 0, 0
    W = H = 0
    while True:
        good, f = c.read()
        if not good:
            break
        t = i / fps; i += 1
        if t < t0 or (t1 and t > t1) or (i - 1) % step:
            continue
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        k = 480 / max(g.shape)
        g = cv2.resize(g, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        g = cv2.createCLAHE(3, (8, 8)).apply(g)
        H, W = g.shape
        if prev is not None:
            n += 1
            a = cv2.goodFeaturesToTrack(prev, 500, .005, 6)
            if a is not None and len(a) >= 8:
                b, st, _ = cv2.calcOpticalFlowPyrLK(prev, g, a, None, winSize=(25, 25), maxLevel=4)
                back, st2, _ = cv2.calcOpticalFlowPyrLK(g, prev, b, None, winSize=(25, 25), maxLevel=4)
                keep = (st.ravel() == 1) & (st2.ravel() == 1) & (np.abs(a - back).reshape(-1, 2).max(1) < 1)
                mid = np.array([W / 2, H / 2], np.float32)
                if keep.sum() >= 8:
                    A, inl = cv2.estimateAffinePartial2D(a[keep].reshape(-1, 2) - mid, b[keep].reshape(-1, 2) - mid,
                                                         ransacReprojThreshold=2)
                    if A is not None and inl.mean() > .35:
                        M = np.vstack([A, [0, 0, 1]]) @ M; ok += 1
        prev = g
    if not n:
        sys.exit('СТОП: в выбранном отрезке нет кадров: ' + path)
    return M[0, 2] / W, M[1, 2] / H, math.hypot(M[0, 0], M[1, 0]), ok / n


def sverka(a, b, t0, t1):
    A, B = motion(a, t0, t1), motion(b, t0, t1)
    print(f"{'':22}{'превиз':>9}{'клип':>9}")
    for name, i in (('сдвиг вбок, кадра', 0), ('сдвиг вверх-вниз', 1), ('масштаб', 2), ('доля точных шагов', 3)):
        print(f'{name:22}{A[i]:9.2f}{B[i]:9.2f}')
    if min(A[3], B[3]) < .6:
        print('ИТОГ: замеру не верить, мало опорных точек. Сверять глазами по кадрам.'); return
    bad = 0
    for name, x, y, eps in (('вбок', A[0], B[0], .06), ('вверх-вниз', A[1], B[1], .06),
                            ('масштаб', math.log(A[2]), math.log(B[2]), .06)):
        if abs(x) < eps:
            if abs(y) > 2.5 * eps:
                bad += 1; print(f'{name}: в превизе покой, в клипе движение')
            continue
        r = y / x
        v = 'в другую сторону' if r < -.25 else 'почти стоит' if r < .35 else 'совпало' if r < 1.8 else 'слишком сильно'
        bad += v != 'совпало'
        print(f'{name}: {v} ({r:.0%} от превиза)')
    print('ИТОГ:', 'камера не та, смотреть глазами' if bad else 'камера идёт как в превизе')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='c', required=True)
    x = s.add_parser('proverka'); x.add_argument('scene')
    x = s.add_parser('sverka'); x.add_argument('previz'); x.add_argument('klip')
    x.add_argument('--ot', type=float, default=0); x.add_argument('--do', type=float, default=0)
    a = p.parse_args()
    proverka(a.scene) if a.c == 'proverka' else sverka(a.previz, a.klip, a.ot, a.do)
