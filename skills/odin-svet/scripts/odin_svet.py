#!/usr/bin/env python3
"""odin_svet: подгоняет цвет клипа или картинки к эталонному кадру по одному и тому же предмету.

Нужны ffmpeg, ffprobe, numpy, Pillow. Сеть и видеокарта не нужны.
  zamer  ФАЙЛ[@сек] ... --box x,y,w,h            таблица цвета участка
  podgon --etalon ФАЙЛ[@сек] --etalon-box ... --klip ФАЙЛ[@сек] --box ... --out ФАЙЛ
Участки задаются долями кадра от 0 до 1: левый край, верх, ширина, высота.
Идея «померить, поправить, перемерить» взята из isaacrowntree/color-grade-ai (MIT); код свой.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw

IMG = ('.png', '.jpg', '.jpeg', '.webp')
LUM = np.array([0.2126, 0.7152, 0.0722])
MAX_GAIN = 1.45          # сильнее не красим: такой кадр честнее перегенерировать
GAMMA = (0.65, 1.55)


def die(msg):
    sys.exit('СТОП: ' + msg)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, **kw)
    if r.returncode:
        die(f'{cmd[0]}: ' + r.stderr.decode('utf-8', 'replace')[-600:])
    return r.stdout


def split_time(spec):
    if '@' in os.path.basename(spec) and not os.path.exists(spec):
        path, t = spec.rsplit('@', 1)
        try:
            return path, float(t)
        except ValueError:
            pass
    return spec, None


def is_img(path):
    return path.lower().endswith(IMG)


def probe(path):
    d = json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path]))
    v = next((s for s in d['streams'] if s['codec_type'] == 'video'), None)
    if not v:
        die('нет видеодорожки: ' + path)
    if v.get('color_transfer') in ('smpte2084', 'arib-std-b67'):
        die('это HDR, скил работает только с обычным видео: ' + path)
    v['_dur'] = float(v.get('duration') or d['format'].get('duration') or 0)
    return v


def matrix(v):
    """Клипы генераторов часто без метки цвета. HD без метки считаем bt709, как браузер."""
    cs = v.get('color_space', 'unknown')
    if cs in ('smpte170m', 'bt470bg'):
        return 'bt601'
    if cs in ('unknown', 'bt709', 'gbr', None):
        return 'bt709'
    die('непривычная цветовая матрица: ' + str(cs))


def frame(spec):
    path, t = split_time(spec)
    if not os.path.isfile(path):
        die('нет файла: ' + path)
    if is_img(path):
        return np.asarray(Image.open(path).convert('RGB'), float) / 255
    v = probe(path)
    t = v['_dur'] / 2 if t is None else t
    if t > v['_dur']:
        die(f'в {os.path.basename(path)} только {v["_dur"]:.1f} с')
    raw = run(['ffmpeg', '-v', 'error', '-ss', f'{t:.3f}', '-i', path, '-frames:v', '1', '-vf',
               f'scale=in_color_matrix={matrix(v)},format=rgb24', '-f', 'image2pipe', '-c:v', 'png', '-'])
    if not raw:
        die('не удалось достать кадр: ' + spec)
    import io
    return np.asarray(Image.open(io.BytesIO(raw)).convert('RGB'), float) / 255


def parse_box(s):
    try:
        b = [float(x) for x in s.split(',')]
        assert len(b) == 4 and min(b) >= 0 and b[2] > 0 and b[3] > 0
        assert b[0] + b[2] <= 1.0001 and b[1] + b[3] <= 1.0001
        return b
    except (ValueError, AssertionError):
        die('участок задаётся четырьмя долями 0..1: x,y,ширина,высота')


def crop(a, b):
    h, w = a.shape[:2]
    x, y = int(b[0] * w), int(b[1] * h)
    c = a[y:max(y + 1, int((b[1] + b[3]) * h)), x:max(x + 1, int((b[0] + b[2]) * w))]
    if c.shape[0] * c.shape[1] < 400:
        die('участок слишком мал, нужно хотя бы 20 на 20 точек')
    return c.reshape(-1, 3)


def to_lin(c):
    return np.where(c <= .04045, c / 12.92, ((np.maximum(c, 0) + .055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(c, 0, None)
    return np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055)


def lab(rgb):
    m = np.array([[.4124, .3576, .1805], [.2126, .7152, .0722], [.0193, .1192, .9505]])
    x = to_lin(np.asarray(rgb, float)) @ m.T / np.array([.95047, 1, 1.08883])
    f = np.where(x > .008856, np.cbrt(x), 7.787 * x + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def med(a, b):
    return np.median(crop(a, b), axis=0)


def de(a, b):
    return float(np.linalg.norm(lab(a) - lab(b)))


def grade(rgb, gain, gamma):
    """Сначала оттенок (в линейном свете, яркость сохраняем), потом свет кривой с закреплёнными краями."""
    rgb = np.clip(np.asarray(rgb, float), 0, 1)
    lin = to_lin(rgb)
    y0 = lin @ LUM
    out = lin * gain
    y1 = out @ LUM
    out = out * (y0 / np.maximum(y1, 1e-6))[..., None]
    # у самых белых точек оттенок не трогаем, иначе бумага и блики окрасятся
    top = np.clip((rgb.min(-1) - .85) / .15, 0, 1)
    top = (top * top * (3 - 2 * top))[..., None]
    out = to_srgb(out * (1 - top) + lin * top)
    return np.clip(np.clip(out, 0, 1) ** gamma, 0, 1)


def fit(ref, src, color, light):
    lr, ls = to_lin(ref), to_lin(src)
    if min(lr.min(), ls.min()) < .002:
        die('участок почти чёрный, цвет по нему не измерить. Возьми стену, ткань или кожу')
    if max(ref.min(), src.min()) > .93:
        die('участок пересвечен. Возьми место потемнее')
    g = (lr / (lr @ LUM)) / (ls / (ls @ LUM))
    need = float(np.max(np.maximum(g, 1 / g)))
    gain = g ** color
    mid = grade(src[None], gain, 1.0)[0]
    a, b = to_srgb(to_lin(ref) @ LUM), to_srgb(to_lin(mid) @ LUM)
    full = np.log(a) / np.log(b)
    gamma = float(np.exp(np.log(full) * light))
    return gain, gamma, need, float(full)


def write_cube(path, gain, gamma, n=33):
    ax = np.linspace(0, 1, n)
    b, g, r = np.meshgrid(ax, ax, ax, indexing='ij')      # в .cube красный бежит быстрее всех
    t = grade(np.stack([r, g, b], -1).reshape(-1, 3), gain, gamma)
    with open(path, 'w') as f:
        f.write(f'TITLE "odin_svet"\nLUT_3D_SIZE {n}\n')
        f.writelines('%.6f %.6f %.6f\n' % tuple(p) for p in t)


def apply_video(src, out, cube):
    v = probe(src)
    m = matrix(v)
    src, out = os.path.abspath(src), os.path.abspath(out)
    with tempfile.TemporaryDirectory() as d:
        shutil.copyfile(cube, os.path.join(d, 'l.cube'))   # имя без «:» и кириллицы: фильтр ffmpeg на них ломается
        vf = (f'scale=in_color_matrix={m}:flags=accurate_rnd+full_chroma_int,format=gbrp,lut3d=l.cube:interp=tetrahedral,'
              'scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p')
        run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-map', '0:v:0', '-map', '0:a?', '-vf', vf,
             '-c:v', 'libx264', '-preset', 'fast', '-crf', '14', '-g', '12', '-bf', '0',
             '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
             '-c:a', 'copy', '-movflags', '+faststart', out], cwd=d)


def panel(images, boxes, path, h=900):
    ims = []
    for a, b in zip(images, boxes):
        im = Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype('uint8'))
        w0, h0 = im.size
        dr = ImageDraw.Draw(im)
        dr.rectangle([b[0] * w0, b[1] * h0, (b[0] + b[2]) * w0, (b[1] + b[3]) * h0], outline='white', width=max(2, h0 // 400))
        ims.append(im.resize((round(w0 * h / h0), h), Image.LANCZOS))
    s = Image.new('RGB', (sum(i.width for i in ims) + 12 * (len(ims) - 1), h), 'black')
    x = 0
    for i in ims:
        s.paste(i, (x, 0))
        x += i.width + 12
    s.save(path, quality=92)


def cmd_zamer(a):
    b = parse_box(a.box)
    first = None
    print(f'{"кадр":44s} {"светлота":>8s} {"зел-кр":>7s} {"син-жёл":>7s} {"разница":>8s}')
    for spec in a.files:
        path, t = split_time(spec)
        specs = [spec]
        if t is None and not is_img(path) and os.path.isfile(path):
            d = probe(path)['_dur']
            specs = [f'{path}@{d * k:.2f}' for k in (.05, .5, .92)]
        for s in specs:
            c = med(frame(s), b)
            first = c if first is None else first
            L = lab(c)
            print(f'{os.path.basename(s)[-44:]:44s} {L[0]:8.1f} {L[1]:7.1f} {L[2]:7.1f} {de(c, first):8.1f}')


def cmd_podgon(a):
    eb, kb = parse_box(a.etalon_box), parse_box(a.box)
    kp, kt = split_time(a.klip)
    if os.path.abspath(kp) == os.path.abspath(a.out):
        die('исходник не перезаписываю, задай другое имя')
    if os.path.exists(a.out) and not a.overwrite:
        die('файл уже есть: ' + a.out + ' (добавь --overwrite)')
    if is_img(kp) != is_img(a.out):
        die('картинка сохраняется в картинку, клип в .mp4')
    E, K = frame(a.etalon), frame(a.klip)
    ref, src = med(E, eb), med(K, kb)
    gain, gamma, need, full = fit(ref, src, a.color, a.light)
    before = de(ref, src)
    print(f'разница до: {before:.1f}')
    if (need > MAX_GAIN or not GAMMA[0] <= gamma <= GAMMA[1]) and not a.force:
        die(f'кадры слишком разные (оттенок ×{need:.2f}, свет ^{gamma:.2f}). Перегенерируй кадр с эталоном в референсах '
            'или проверь, что участки на одном предмете. --force, если уверен')
    base = os.path.splitext(a.out)[0]
    cube = base + '.cube'
    write_cube(cube, gain, gamma)
    if is_img(kp):
        Image.fromarray((grade(K, gain, gamma) * 255 + .5).astype('uint8')).save(a.out, quality=96)
        R = frame(a.out)
    else:
        apply_video(kp, a.out, cube)
        R = frame(a.out if kt is None else f'{a.out}@{kt}')
        p, q = probe(kp), probe(a.out)
        if abs(p['_dur'] - q['_dur']) > .1:
            die(f'длина изменилась: {p["_dur"]:.2f} и {q["_dur"]:.2f} с')
    print(f'разница после (по готовому файлу): {de(ref, med(R, kb)):.1f}')
    if a.koja:
        s = parse_box(a.koja)
        x, y = lab(med(K, s)), lab(med(R, s))
        print(f'лицо сдвинулось: светлота {y[0] - x[0]:+.1f}, зел-кр {y[1] - x[1]:+.1f}, син-жёл {y[2] - x[2]:+.1f}')
    panel([E, K, R], [eb, kb, kb], base + '_sravnenie.jpg')
    print('готово:', a.out, '|', cube, '|', base + '_sravnenie.jpg (эталон, было, стало)')


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sp = p.add_subparsers(dest='c', required=True)
z = sp.add_parser('zamer'); z.add_argument('files', nargs='+'); z.add_argument('--box', required=True); z.set_defaults(f=cmd_zamer)
g = sp.add_parser('podgon')
for n in ('etalon', 'etalon-box', 'klip', 'box', 'out'):
    g.add_argument('--' + n, required=True)
g.add_argument('--color', type=float, default=.6, help='сила оттенка 0..1')
g.add_argument('--light', type=float, default=.3, help='сила света 0..1')
g.add_argument('--koja', help='участок лица для контроля')
g.add_argument('--force', action='store_true'); g.add_argument('--overwrite', action='store_true')
g.set_defaults(f=cmd_podgon)
if __name__ == '__main__':
    a = p.parse_args()
    if a.c == 'podgon' and not (0 <= a.color <= 1 and 0 <= a.light <= 1):
        die('--color и --light от 0 до 1')
    a.f(a)
