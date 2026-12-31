# -*- coding: utf-8 -*-
"""Новые .lrc складываются в одну папку (без интернета)."""
import os
import sys
import tempfile
import time
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)
import doulander_link  # noqa: E402
import library_ui  # noqa: E402
import lrc_maker  # noqa: E402
import lyrics  # noqa: E402
import lyrics_online as L  # noqa: E402
import mp3player  # noqa: E402

fails = []


def check(name, ok, info=""):
    print(("OK  " if ok else "FAIL"), name, info)
    if not ok:
        fails.append(name)


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


root = tempfile.mkdtemp()
common = os.path.join(root, "LRC")


def track(album, name="01.mp3"):
    p = os.path.join(root, album, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").close()
    return p


t1, t2 = track("A"), track("B")
TEXT = "[00:01.00]раз\n[00:02.00]два"

# --- сохранение найденного в сети
a = L.save(TEXT, t1, "Кино", "Пачка сигарет", save_dir=common)
b = L.save(TEXT, t2, "Ария", "Штиль", save_dir=common)
check("общая папка создаётся", a == os.path.join(common, "01.lrc") and os.path.isfile(a), a)
check("другая песня с тем же именем файла — рядом, не вместо", b == os.path.join(common, "01 (2).lrc"), b)
check("та же песня — тот же файл", L.save("[00:09.00]x", t1, "Кино", "Пачка сигарет", save_dir=common) == a
      and "раз" in read(a))
check("без папки — рядом с треком", L.save(TEXT, t1, "Кино", "Пачка сигарет") == os.path.join(root, "A", "01.lrc"))
os.remove(os.path.join(root, "A", "01.lrc"))
busy = os.path.join(root, "busy")
open(busy, "w").close()                                      # вместо папки файл — писать нельзя
check("папка недоступна — запасная", L.save(TEXT, t1, "Кино", "Пачка сигарет", fallback_dir=os.path.join(root, "fb"),
                                            save_dir=busy) == os.path.join(root, "fb", "01.lrc"))

# --- сам плеер
w = mp3player.Mp3Widget(os.path.join(root, "cfg", "settings.json"), skip_restore=True)
check("по умолчанию — Музыка/LRC", os.path.basename(w.lrc_save_dir()) == "LRC", w.lrc_save_dir())
w.cfg["lrc_save_dir"] = common
w.loaded_path, w.title, w.artist, w.album = t2, "Штиль", "Ария", ""
L.fetch = lambda *_a: (TEXT, "lrclib.net")
w.fetch_lyrics_online(manual=True)
end = time.time() + 5
while w.lyrics is None and time.time() < end:
    app.processEvents()
    time.sleep(0.01)
check("плеер нашёл, привязал и показывает", w.lyrics is not None and w.lyrics.source == b,
      w.lyrics and w.lyrics.source)

# --- разметка вручную
t3 = track("C", "Своя.mp3")
m = lrc_maker.LrcMakerWindow(w, t3, "Своя", "Я", "")
m.saved.connect(lambda p: w.on_lrc_made(t3, p))
m.session = lrc_maker.LrcSession(["строка"], 0)
m.session.stamp(1000)
m.save()
check("созданный вручную", os.path.isfile(os.path.join(common, "Своя.lrc"))
      and w.cfg["lrc_links"].get(t3) == os.path.join(common, "Своя.lrc"))

# --- вставка из буфера: прежний файл не затирается
w.loaded_path, w.title, w.artist = t3, "Своя", "Я"
page = types.SimpleNamespace(scroll=None, win=types.SimpleNamespace(
    owner=w, toast=print, covers=types.SimpleNamespace(dir=os.path.join(root, "covers"))))
cls = next(c for c in vars(library_ui).values() if isinstance(c, type) and "set_lyrics_text" in vars(c))
cls.set_lyrics_text(page, t3, TEXT)
check("вставленный", w.lyrics and w.lyrics.source == os.path.join(common, "Своя (2).lrc")
      and "строка" in read(os.path.join(common, "Своя.lrc")))

# --- скачанный вместе с треком
t4 = track("D", "Клип.mp3")
with open(os.path.join(root, "D", "Клип.ru.lrc"), "w", encoding="utf-8") as f:
    f.write(TEXT)
w.dl.new_lrc[t4] = doulander_link.tidy_lyrics(t4)
w.collect_new_lrc(t4)
check("скачанный с треком", os.listdir(os.path.join(root, "D")) == ["Клип.mp3"]
      and w.load_lyrics(t4).source == os.path.join(common, "Клип.lrc"))

# --- трек перенесли: текст находится по исполнителю и названию
def forget():
    lyrics.SHARED.listed = 0.0


t5 = track("E", "совсем другое имя.mp3")
w.album = ""
forget()
got = w.load_lyrics(t5, "Штиль", "Ария")
check("перенесённый трек", got and got.source == b, got and got.source)
check("та же песня другого исполнителя — не берём", w.load_lyrics(t5, "Штиль", "Другой") is None)
check("название без исполнителя — не берём", lyrics.SHARED.find(common, t5, "", "Штиль") is None)
w.loaded_path, w.title, w.artist = t5, "Штиль", "Ария"
w.bind_lrc(t5, b)
w.unlink_lrc()
check("отвязанный сам не возвращается", w.lyrics is None and w.lrc_link(t5) == "")

# --- собрать старые
def put(*parts):
    p = os.path.join(root, *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(TEXT)
    return p


t6, t6b, t7, t8, t9 = (track("F", "01.mp3"), track("F", "01.flac"), track("G", "Песня.mp3"),
                       track("H", "Ручная.mp3"), track("I", "Служебная.mp3"))
put("F", "01.lrc"), put("G", "Lyrics", "Песня.lrc"), put("H", "Ручная.lrc")
mine = put("мои", "важный.lrc")
w.cfg["lrc_links"][t8] = mine
w.cfg["lrc_links"][t9] = put("cfg", "lyrics_user", "abc.lrc")
w.files = [t6, t6b, t7, t8]
asked = []
Q = mp3player.QMessageBox
Q.question = lambda *a, **k: (asked.append(a[2]), answer)[1]


def collect():
    w.collect_old_lrc()
    end = time.time() + 5
    while w._lrc_collecting and time.time() < end:
        app.processEvents()
        time.sleep(0.01)


before = read(a)
answer = Q.StandardButton.No
collect()
check("отказ — ничего не тронуто", os.path.isfile(os.path.join(root, "F", "01.lrc")) and "4" in asked[0], asked)
answer = Q.StandardButton.Yes
collect()
links = w.cfg["lrc_links"]
check("перенесены, прежнее не затёрто", not os.path.exists(os.path.join(root, "F", "01.lrc")) and read(a) == before
      and links[t6] == links[t6b] == os.path.join(common, "01 (3).lrc"), links.get(t6))
check("из подпапки Lyrics", links.get(t7) == os.path.join(common, "Песня.lrc"))
check("ручная привязка сохранена", links[t8] == mine and os.path.isfile(mine))
check("из служебной папки — с именем трека", links[t9] == os.path.join(common, "Служебная.lrc"))
n = len(asked)
collect()
check("второй раз собирать нечего", len(asked) == n)

w.lrc_dir_near_track()
check("можно вернуть «рядом с треком»", w.lrc_save_dir() == "")
w.build_lyrics_menu()
check("меню", any("рядом с треком" in x.text() for x in w.lyrics_menu.actions()))
print("ошибок:", len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
