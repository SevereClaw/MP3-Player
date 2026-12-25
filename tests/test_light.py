# -*- coding: utf-8 -*-
"""Плеер не разрастается в памяти и не греет процессор: кэш обложек с потолком, замер громкости с отдыхом."""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtGui import QImage, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication(sys.argv)
import library_ui as ui  # noqa: E402
import loudness  # noqa: E402
import stats  # noqa: E402

fails = []


def check(name, ok):
    print("ok  " if ok else "FAIL", name)
    if not ok:
        fails.append(name)


def pic(color=0xff336699, side=360):
    im = QImage(side, side, QImage.Format.Format_RGB32)
    im.fill(color)
    return im


# ---- кэш картинок
ONE = 360 * 360 * 4
c = ui.ImageLRU(10 * ONE)
c.GRACE = 0.0
c["нет обложки"] = None
for i in range(200):
    c[i] = pic()
    c.get(0)                                             # нулевая нужна всё время
check("кэш не больше потолка", c.bytes <= 10 * ONE and len(c) <= 12)
check("нужная всё время — осталась", c.get(0) is not None)
check("«обложки нет» помним", "нет обложки" in c and c.get("нет обложки", 1) is None)
c[0] = pic()
check("замена не считается дважды", c.bytes == sum(e[1] for e in c._d.values()))
c.drop_images()
check("освободили всё", c.bytes == 0 and "нет обложки" in c)
c.GRACE = 60.0
for i in range(30):
    c[i] = pic()
check("только что показанные не вытесняют друг друга", all(c.get(i) is not None for i in range(30)))

# ---- готовые картинки: исходник выброшен — картинка та же; поставили другую — обновилась
cov = ui.CoverCache(tempfile.mkdtemp())
cov.put("a.mp3", pic(0xffff0000))
pm = ui.cover_pixmap(cov, "a.mp3", 64)
cov.free()
check("исходная обложка больше не нужна", ui.cover_pixmap(cov, "a.mp3", 64) is pm)
cov.put("a.mp3", pic(0xff00ff00))
new = ui.cover_pixmap(cov, "a.mp3", 64)
check("сменили обложку — видна новая", isinstance(new, QPixmap) and new.toImage().pixelColor(5, 5).green() == 255)

# ---- замер громкости: список — с отдыхом, текущий трек — сразу, во время игры — ждём
d = tempfile.mkdtemp()
files = []
for i in range(8):
    files.append(os.path.join(d, f"{i}.wav"))
    open(files[-1], "wb").close()
seen, game = [], [False]
loudness.replaygain_lufs = lambda p: None


def slow(p):
    seen.append(os.path.basename(p))
    time.sleep(0.1)
    return -14.0


loudness.decode_lufs = slow
wk = loudness.make_worker(loudness.LoudnessCache(os.path.join(d, "l.json")), hold=lambda: game[0], rest=9.0)
wk.start()
wk.enqueue(files[:6])
time.sleep(1.6)                                          # 0,1 с работы + 0,9 с отдыха
check(f"список меряется не спеша: {seen}", 1 <= len(seen) <= 3)
game[0] = True
time.sleep(1.2)
n = len(seen)
wk.enqueue([files[7]], front=True)
time.sleep(0.6)
check(f"текущий трек — сразу, даже в игре: {seen[n:]}", seen[n:] == ["7.wav"])
time.sleep(1.2)
check("остальные во время игры ждут", len(seen) == n + 1)
wk.stop()
check("поток останавливается", wk.wait(3000))

# ---- статистика: большой файл не переписываем каждые полминуты, но при выходе — обязательно
f = os.path.join(d, "stats.json")
st = stats.Stats(f)
st.add_time("x", 5.0)
st.save(min_gap=120.0)
check("рано — не пишем", not os.path.exists(f))
st.save()
check("при выходе — пишем", stats.Stats(f).data["tracks"]["x"]["sec"] == 5.0)

if fails:
    print("FAIL:", fails)
    sys.exit(1)
print("OK")
