#!/usr/bin/env python3
"""Партитура голоса: разбор, замер и сборка. Нужны Python 3.8+ и ffmpeg. Сеть и ключи не нужны.

  golos.py razbor  partitura.txt [--scenarij script.txt] [--out papka]
  golos.py zamer   dubl1.mp3 [dubl2.mp3 ...] [--tekst golos_chisto.txt]
  golos.py sborka  partitura.txt blok1.mp3 blok2.mp3 ... --out golos.wav

Партитура: обычный текст, теги в [скобках], между блоками строка «// 0.7» = тишина в секундах.
"""
import argparse, os, re, subprocess, sys

PAUZA = re.compile(r"^\s*//\s*(\d+(?:[.,]\d+)?)\s*$")
TEG = re.compile(r"\[[^\]\n]*\]")
SHUM = -45  # тише этого уровня считаем тишиной, дБ


def chitat(put):
    with open(put, encoding="utf-8-sig") as f:
        return f.read().replace("\r\n", "\n")


def bloki(tekst):
    """Список блоков и пауз между ними."""
    kuski, pauzy, tek = [], [], []
    for s in tekst.split("\n"):
        m = PAUZA.match(s)
        if m:
            if not "".join(tek).strip():
                sys.exit("Пауза стоит до текста или две паузы подряд: " + s)
            kuski.append("\n".join(tek).strip())
            pauzy.append(float(m.group(1).replace(",", ".")))
            tek = []
        elif s.strip().startswith("//"):
            sys.exit("Не понял строку паузы (нужно «// 0.7»): " + s)
        else:
            tek.append(s)
    if "".join(tek).strip():
        kuski.append("\n".join(tek).strip())
    elif pauzy:
        sys.exit("После последней паузы нет текста.")
    if not kuski:
        sys.exit("Партитура пустая.")
    return kuski, pauzy


def chisto(t):
    t = TEG.sub(" ", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" +([,.!?…:;])", r"\1", t)
    return "\n".join(x.strip() for x in t.split("\n")).strip()


def slova(t):
    # регистр не важен: ЗАГЛАВНЫЕ в партитуре это ударение; İ/I сводим для азербайджанского
    t = t.replace("İ", "i").replace("I", "ı").lower().replace("ı", "i").replace("ё", "е")
    return re.findall(r"[^\W_]+", t)


def razbor(a):
    kuski, pauzy = bloki(chitat(a.partitura))
    chist = [chisto(k) for k in kuski]
    zam = []
    for i, (k, c) in enumerate(zip(kuski, chist), 1):
        gde = f"блок {i}: "
        if "[" in TEG.sub("", k) or "]" in TEG.sub("", k):
            zam.append(gde + "незакрытая скобка тега")
        if re.search(r"<[^>]+>", k):
            zam.append(gde + "разметка <...> в v4 не работает, паузу ставить строкой //")
        if re.search(r"\d", c):
            zam.append(gde + "цифры, написать словами")
        if re.search(r"[—–]|\s-\s", c):
            zam.append(gde + "тире, заменить запятой или точкой")
        if re.search(r"[%№$€₼&+=/]", c):
            zam.append(gde + "символ, написать словом")
        fraz = max(1, len(re.findall(r"[.!?…]+(?:\s|$)", c)))
        n = len(TEG.findall(k))
        if n > 1 and n > fraz / 2:
            zam.append(gde + f"тегов {n} на {fraz} фраз, многовато")
        if re.search(r"\]\s*$", k):
            zam.append(gde + "тег в самом конце блока, управлять ему нечем")
        if len(c) < 100:
            zam.append(gde + f"всего {len(c)} знаков: короткий блок звучит нестабильно, сделать 3 дубля или присоединить к соседнему")
    papka = a.out or os.path.dirname(os.path.abspath(a.partitura))
    os.makedirs(papka, exist_ok=True)
    for i, k in enumerate(kuski, 1):
        with open(os.path.join(papka, f"blok_{i:02d}.txt"), "w", encoding="utf-8") as f:
            f.write(k + "\n")
    with open(os.path.join(papka, "golos_chisto.txt"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(chist) + "\n")
    print(f"Блоков {len(kuski)}, паузы {pauzy}, знаков с тегами {sum(map(len, kuski))}")
    print("Записаны blok_NN.txt (вставлять в ElevenLabs) и golos_chisto.txt (для субтитров).")
    if a.scenarij:
        x, y = slova(chitat(a.scenarij)), slova(" ".join(chist))
        if x == y:
            print(f"Слова совпадают со сценарием: {len(x)}.")
        else:
            j = next((n for n, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            print(f"СЛОВА РАЗОШЛИСЬ на {j + 1}-м: в сценарии «{' '.join(x[j:j+5])}», в партитуре «{' '.join(y[j:j+5])}»")
    print("\n".join("! " + z for z in zam) or "Замечаний нет.")


def ff(args):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-nostdin"] + args, capture_output=True, text=True, errors="replace")
    if r.returncode:
        sys.exit("ffmpeg: " + r.stderr[-500:])
    return r.stderr


def dlina(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f], capture_output=True, text=True)
    if r.returncode or not r.stdout.strip():
        sys.exit("Не читается файл: " + f)
    return float(r.stdout)


def tishina(f, d):
    out = ff(["-i", f, "-af", f"silencedetect=n={SHUM}dB:d={d}", "-f", "null", "-"])
    nach = [max(0.0, float(x)) for x in re.findall(r"silence_start: (-?[\d.]+)", out)]
    kon = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", out)]
    if len(kon) < len(nach):
        kon.append(dlina(f))
    return list(zip(nach, kon))


def kraya(f):
    """Где начинается и кончается речь."""
    dl = dlina(f)
    s = []
    for x, y in tishina(f, 0.02):
        if s and x - s[-1][1] < 0.06:  # щелчок короче 60 мс речью не считаем
            s[-1] = (s[-1][0], y)
        else:
            s.append((x, y))
    a = s[0][1] if s and s[0][0] < 0.06 else 0.0
    b = s[-1][0] if s and s[-1][1] > dl - 0.12 else dl
    if b <= a:
        sys.exit("В файле нет речи: " + f)
    return a, b, dl


def gromkost(f):
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", ff(["-i", f, "-af", "ebur128", "-f", "null", "-"]))
    return float(m[-1]) if m else float("nan")


def zamer(a):
    n = len(slova(chisto(chitat(a.tekst)))) if a.tekst else 0
    for f in a.fajly:
        x, y, dl = kraya(f)
        p = [(s, e - s) for s, e in tishina(f, 0.15) if s > x and e < y]
        dol = 100 * sum(d for _, d in p) / (y - x)
        t = f", {n / (y - x):.2f} слова/с" if n else ""
        print(f"\n{f}: {dl:.1f} с, {gromkost(f):.1f} LUFS{t}")
        print(f"  пауз от 0,15 с: {len(p)}, тишины {dol:.0f}%, самая длинная {max([d for _, d in p] or [0]):.2f} с")
        for s, d in sorted(sorted(p, key=lambda z: -z[1])[:6]):
            print(f"    {int(s // 60)}:{s % 60:05.2f}  {d:.2f} с")


def sborka(a):
    kuski, pauzy = bloki(chitat(a.partitura))
    if len(a.fajly) != len(kuski):
        sys.exit(f"В партитуре блоков {len(kuski)}, а файлов {len(a.fajly)}.")
    if os.path.abspath(a.out) in map(os.path.abspath, a.fajly):
        sys.exit("Готовый файл нельзя писать поверх блока.")
    if os.path.exists(a.out):
        sys.exit("Файл уже есть, выбрать другое имя: " + a.out)
    vh, fl, urov, t, metki = [], [], [], 0.0, []
    for i, f in enumerate(a.fajly):
        x, y, dl = kraya(f)
        # края не режем впритык: оставляем до 60 мс вдоха и 120 мс хвоста
        nz = 0.0 if i == 0 else max(0.0, x - 0.06)
        kz = min(dl, y + 0.12)
        hvost, vdoh = kz - y, x - nz
        if i:
            dob = max(0.0, pauzy[i - 1] - hvost_pr - vdoh)
            fl[-1] += f",apad=pad_dur={dob:.3f}[a{i-1}]"
            t += dob
            metki.append((t - dob - hvost_pr, dob + hvost_pr + vdoh))
        vh += ["-i", f]
        d = kz - nz
        fl.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=mono,atrim={nz:.3f}:{kz:.3f},asetpts=PTS-STARTPTS,"
                  f"afade=t=in:d=0.01,afade=t=out:st={max(0, d - 0.02):.3f}:d=0.02")
        t += d
        hvost_pr = hvost
        urov.append(gromkost(f))
    n = len(a.fajly)
    fl[-1] += f"[a{n-1}]"
    fl.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[o]")
    ff(vh + ["-filter_complex", ";".join(fl), "-map", "[o]", "-ar", "48000", a.out])
    print(f"Готово: {a.out}, {dlina(a.out):.2f} с")
    for s, d in metki:
        print(f"  стык {int(s // 60)}:{s % 60:05.2f}, тишина {d:.2f} с")
    print("  громкость блоков, LUFS: " + ", ".join(f"{u:.1f}" for u in urov))
    if max(urov) - min(urov) > 3:
        print("  ! Разница больше 3 LUFS: если тихий блок так не задуман, перегенерировать его.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="k", required=True)
    r = s.add_parser("razbor"); r.add_argument("partitura"); r.add_argument("--scenarij"); r.add_argument("--out"); r.set_defaults(f=razbor)
    z = s.add_parser("zamer"); z.add_argument("fajly", nargs="+"); z.add_argument("--tekst"); z.set_defaults(f=zamer)
    b = s.add_parser("sborka"); b.add_argument("partitura"); b.add_argument("fajly", nargs="+"); b.add_argument("--out", required=True); b.set_defaults(f=sborka)
    a = p.parse_args(); a.f(a)


if __name__ == "__main__":
    main()
