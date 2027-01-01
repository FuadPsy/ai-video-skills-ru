#!/usr/bin/env python3
"""priemka: готовит сырой клип генератора к осмотру. Вердикт выносит человек или Claude глазами.

  osmotr КЛИП [--etalon КАДР] [--konec КАДР] [--out ПАПКА]   листы кадров и замеры
  styk КЛИП_А КЛИП_Б [...] [--out ПАПКА]                     последний кадр А рядом с первым кадром Б
Нужны ffmpeg, ffprobe, numpy, Pillow. Сеть и видеокарта не нужны. Исходники не меняются.
"""
import argparse, json, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

W = 90            # ширина кадра для замеров
CELL_H = 520      # высота кадра на листе


def die(m):
    sys.exit('СТОП: ' + m)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode:
        die(cmd[0] + ': ' + r.stderr.decode('utf-8', 'replace')[-500:])
    return r.stdout


def sync():
    """До ffmpeg 5.1 ключ назывался -vsync, позже -fps_mode."""
    if not hasattr(sync, 'k'):
        r = subprocess.run(['ffmpeg', '-hide_banner', '-h', 'full'], capture_output=True)
        sync.k = ['-fps_mode' if b'-fps_mode' in r.stdout else '-vsync', 'passthrough']
    return sync.k


def probe(p):
    if not os.path.isfile(p):
        die('нет файла: ' + p)
    d = json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', p]))
    v = next((s for s in d['streams'] if s['codec_type'] == 'video'), None)
    if not v:
        die('нет видеодорожки: ' + p)
    a, b = (int(x) for x in v['avg_frame_rate'].split('/'))
    fps = a / b if a and b else 24.0
    dur = float(v.get('duration') or d['format'].get('duration') or 0)
    w, h = v['width'], v['height']
    rot = next((abs(int(s['rotation'])) for s in v.get('side_data_list', []) if 'rotation' in s), 0)
    if rot in (90, 270):
        w, h = h, w
    return dict(w=w, h=h, fps=fps, dur=dur, audio=any(s['codec_type'] == 'audio' for s in d['streams']))


def small(p, i):
    h = max(2, round(W * i['h'] / i['w']))
    raw = run(['ffmpeg', '-v', 'error', '-i', p, '-map', '0:v:0', *sync(),
               '-vf', f'scale={W}:{h}:flags=area,format=gray', '-f', 'rawvideo', '-'])
    return np.frombuffer(raw, np.uint8).reshape(-1, h, W).astype(np.float32)


def grabs(p, i, idx):
    """Кадры по номерам за один проход декодера."""
    idx = sorted(set(int(x) for x in idx))
    w = round(CELL_H * i['w'] / i['h'])
    sel = '+'.join(f'eq(n\\,{n})' for n in idx)
    raw = run(['ffmpeg', '-v', 'error', '-i', p, '-map', '0:v:0', '-vf',
               f"select='{sel}',scale={w}:{CELL_H},format=rgb24", *sync(), '-f', 'rawvideo', '-'])
    a = np.frombuffer(raw, np.uint8).reshape(-1, CELL_H, w, 3)
    return {n: Image.fromarray(f) for n, f in zip(idx, a)}


def font(s):
    for f in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 'C:/Windows/Fonts/arial.ttf'):
        if os.path.exists(f):
            return ImageFont.truetype(f, s)
    try:
        return ImageFont.load_default(s)
    except TypeError:      # Pillow старше 10.1
        return ImageFont.load_default()


def sheet(cells, cols, out):
    pad, top = 8, 30
    w = max(c[1].width for c in cells)
    rows = -(-len(cells) // cols)
    im = Image.new('RGB', (cols * (w + pad) + pad, rows * (CELL_H + top + pad) + pad), (24, 24, 24))
    d, f = ImageDraw.Draw(im), font(20)
    for k, (t, c) in enumerate(cells):
        x, y = pad + (k % cols) * (w + pad), pad + (k // cols) * (CELL_H + top + pad)
        d.text((x, y + 2), t, fill=(240, 240, 240), font=f)
        im.paste(c, (x, y + top))
    im.save(out, quality=90)


def still(p):
    if not os.path.isfile(p):
        die('нет файла: ' + p)
    im = ImageOps.exif_transpose(Image.open(p)).convert('RGB')
    return im.resize((round(CELL_H * im.width / im.height), CELL_H), Image.LANCZOS)


def runs(mask):
    out, s = [], None
    for k, m in enumerate(list(mask) + [False]):
        if m and s is None:
            s = k
        if not m and s is not None:
            out.append((s, k)); s = None
    return out


def osmotr(a):
    i = probe(a.klip)
    g = small(a.klip, i)
    n, fps = len(g), i['fps']
    if n < 6:
        die('в клипе меньше шести кадров')
    os.makedirs(a.out, exist_ok=True)
    base = os.path.splitext(os.path.basename(a.klip))[0]

    step = max(1, round(fps * a.shag))
    idx = list(range(0, n - 1, step)) + [n - 1]
    fr = grabs(a.klip, i, idx)
    cells = [('ЭТАЛОН начала', still(a.etalon))] if a.etalon else []
    cells += [(f'{k / fps:.2f} с', fr[k]) for k in idx if k in fr]
    if a.konec:
        cells.append(('ЭТАЛОН конца', still(a.konec)))
    lists = []
    for k in range(0, len(cells), 18):          # больше 18 кадров на листе глазами не читается
        lists.append(os.path.join(a.out, f'{base}_list{k // 18 + 1}.jpg'))
        sheet(cells[k:k + 18], 6, lists[-1])

    tail = np.unique(np.linspace(max(0, n - 1 - round(1.5 * fps)), n - 1, 6).round().astype(int))
    ft = grabs(a.klip, i, tail)
    p2 = os.path.join(a.out, base + '_hvost.jpg')
    sheet([(f'{k / fps:.2f} с', ft[k]) for k in tail if k in ft], 6, p2)

    d = np.abs(np.diff(g, axis=0))
    m = d.mean((1, 2))
    med = np.array([np.median(m[max(0, k - 6):k + 7]) for k in range(len(m))])
    jumps = [k + 1 for k in range(len(m)) if m[k] > 6 and m[k] > 4 * med[k] + 1]
    stops = [(s, e) for s, e in runs(m < 0.12) if e - s >= fps * 0.4]

    gap = max(1, round(fps / 2))
    far = np.abs(g[gap:] - g[:-gap]) if n > gap else d
    H = g.shape[1]
    cy, cx = 6, 4
    move = np.array([[far[:, r * H // cy:(r + 1) * H // cy, c * W // cx:(c + 1) * W // cx].mean()
                      for c in range(cx)] for r in range(cy)])
    lum = g.mean((1, 2))

    print(f"{os.path.basename(a.klip)}: {i['w']}x{i['h']}, {fps:.2f} к/с, {n / fps:.2f} с, звук {'есть' if i['audio'] else 'нет'}")
    print('Резкая смена кадра или света: ' + (', '.join(f'{k / fps:.2f} с' for k in jumps) or 'не найдены'))
    print('Полные остановки: ' + (', '.join(f'{s / fps:.2f}-{e / fps:.2f} с' for s, e in stops) or 'не найдены'))
    print(f'Яркость: начало {lum[:3].mean():.0f}, конец {lum[-3:].mean():.0f}, размах {lum.max() - lum.min():.0f} (из 255)')
    print('Движение по участкам кадра за полсекунды (сверху вниз, слева направо; меньше 1 почти замерло):')
    for r in move:
        print('  ' + ' '.join(f'{x:5.1f}' for x in r))
    print('Листы: ' + ' ; '.join(lists + [p2]))
    print('Это подсказки, куда смотреть. Лицо, пальцы, вещи и смысл скрипт НЕ проверяет.')


def styk(a):
    if len(a.klipy) < 2:
        die('нужно минимум два клипа')
    os.makedirs(a.out, exist_ok=True)
    e = []
    for p in a.klipy:
        i = probe(p)
        n = len(small(p, i))
        f = grabs(p, i, [0, n - 1])
        e.append((os.path.splitext(os.path.basename(p))[0][:14], f[0], f[n - 1]))
    cells = []
    for x, y in zip(e, e[1:]):
        cells += [(x[0] + ' конец', x[2]), (y[0] + ' начало', y[1])]
    p = os.path.join(a.out, 'styki.jpg')
    sheet(cells, 6, p)
    print('Стыки парами: ' + p)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest='c', required=True)
    o = s.add_parser('osmotr')
    o.add_argument('klip'); o.add_argument('--etalon'); o.add_argument('--konec'); o.add_argument('--shag', type=float, default=0.5, help='секунд между кадрами листа'); o.add_argument('--out', default='_priemka')
    t = s.add_parser('styk')
    t.add_argument('klipy', nargs='+'); t.add_argument('--out', default='_priemka')
    a = ap.parse_args()
    (osmotr if a.c == 'osmotr' else styk)(a)
