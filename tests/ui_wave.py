# -*- coding: utf-8 -*-
"""Снимки «Моей волны»: панель с настройкой, окно настройки, кнопка «Волна» у альбома, живая волна.
Аргумент — папка для PNG; без него — в журнал как base64 (SHOTPART)."""
import base64
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "ui_library.py"), encoding="utf-8").read()
setup = src.split("\ndef dump(name):")[0]
OUT = sys.argv[1] if len(sys.argv) > 1 else None
sys.argv = sys.argv[:1]
exec(compile(setup, "ui_library_setup", "exec"))   # медиатека-заглушка из ui_library.py: owner, w, app, lib

import mywave  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402

fails = []


def check(name, ok, info=""):
    print(("OK  " if ok else "FAIL"), name, info, flush=True)
    if not ok:
        fails.append(name)


def settle(sec=0.9):
    import time as _tm
    end = _tm.monotonic() + sec
    while _tm.monotonic() < end:
        app.processEvents()
        w.tick()
        _tm.sleep(0.02)


def save(name, widget):
    for _ in range(5):
        app.processEvents()
    pm = widget.grab()
    if OUT:
        os.makedirs(OUT, exist_ok=True)
        pm.save(os.path.join(OUT, name.replace(".jpg", ".png")), "PNG")
        return
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pm.save(buf, "JPG", 82)
    b = base64.b64encode(bytes(buf.data())).decode()
    for k in range(0, len(b), 20000):
        print("SHOTPART", name, k // 20000, b[k:k + 20000], flush=True)


# плеер-заглушка: волна играет, настройка сохраняется, спектр «бьёт»
state = {"wave": True, "calls": []}
owner.cfg["smart"] = "wave"
owner.cfg["wave_mode"] = "mix"
owner.wave_active = lambda: state["wave"]


def set_wave_tune(key, val):
    t = mywave.tune_of(owner.cfg.get("wave_tune"))
    t[key] = val
    owner.cfg["wave_tune"] = t
    state["calls"].append((key, val))


owner.set_wave_tune = set_wave_tune
owner.start_wave_from = lambda paths, label="": state["calls"].append(("from", len(paths), label))


class Spec:
    available = True
    bands = [0.2] * 12

    def recent(self, max_age=0.35):
        return True


owner.spectrum = Spec()

# 1. главная: панель волны с кнопкой «Настроить»
w.go("home")
for _ in range(10):
    app.processEvents()
wave = w.home.wave
check("кнопка «Настроить» есть", wave.tune_btn.isVisible() and "НАСТРОИТЬ" in wave.tune_btn.text())
owner.set_wave_tune("act", "sport")
owner.set_wave_tune("mood", "up")
wave.sync()
check("подпись настройки рядом с режимами", wave.tune_lbl.text() == "⚙ ТРЕНИРУЮСЬ · БОДРОЕ", wave.tune_lbl.text())
check("после настройки кнопка — «Настроено»", "НАСТРОЕНО" in wave.tune_btn.text(), wave.tune_btn.text())
w.tick()
save("wave_home.jpg", w)

# 1б. одно нажатие — один щелчок, а не два; повторное нажатие закрывает окно
import library_ui as _lu  # noqa: E402
from PySide6.QtCore import Qt as _Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
heard = []
_lu._SFX["obj"] = type("S", (), {"play": lambda self, k: heard.append(k)})()
QTest.mouseClick(wave.tune_btn, _Qt.MouseButton.LeftButton)
app.processEvents()
pops = [x for x in app.topLevelWidgets() if isinstance(x, _lu.WaveTune) and x.isVisible()]
check("«Настроено»: один щелчок на нажатие", heard.count("select") == 1, heard)
check("…и окно открылось", len(pops) == 1)
heard.clear()
pops[0].chips[("mood", "calm")].click()
app.processEvents()
check("вариант в окне: один щелчок", heard.count("select") == 1, heard)
owner.set_wave_tune("mood", "up")
pops[0].close()                                   # так Qt закрывает окно нажатием мимо него
QTest.mouseClick(wave.tune_btn, _Qt.MouseButton.LeftButton)
app.processEvents()
check("нажал, пока окно было открыто, — оно закрылось, а не открылось снова",
      not [x for x in app.topLevelWidgets() if isinstance(x, _lu.WaveTune) and x.isVisible()])
wave._tune_closed = 0.0
_lu._SFX["obj"] = None

# 2. окно настройки
from library_ui import WaveTune  # noqa: E402
pop = WaveTune(owner, wave.sync)
pop.adjustSize()
pop.show()
check("в окне все варианты", len(pop.chips) == len(mywave.ACTS) + len(mywave.MOODS) + len(mywave.LANGS))
check("выбранное отмечено", pop.chips[("act", "sport")].isChecked() and pop.chips[("mood", "up")].isChecked()
      and pop.chips[("lang", "any")].isChecked())
pop.chips[("lang", "ru")].click()
check("клик по варианту — настройка меняется", mywave.tune_of(owner.cfg["wave_tune"])["lang"] == "ru")
save("wave_tune.jpg", pop)
pop.reset()
check("«Сбросить» — всё «любое»", not mywave.tune_active(owner.cfg["wave_tune"]))
pop.close()
owner.set_wave_tune("act", "sport")
owner.set_wave_tune("lang", "ru")
wave.sync()

# 3. альбом: кнопка «Волна»
al = next(a for a in w.albums if a["title"] == "Persona 3 Reload OST")
w.open_album(al)
settle()
save("wave_album.jpg", w)
h = w.detail.header
state["calls"].clear()
h.wave.emit()
check("кнопка «Волна» у альбома запускает волну от него", state["calls"] and state["calls"][-1][0] == "from"
      and state["calls"][-1][1] == len(al["tracks"]), state["calls"])

# 4. «Сейчас играет»: волна вздрагивает на ударе басов
w.go("now")
settle()
nw = w.now.wave
import time as _t  # noqa: E402
quiet_amp = []
for i in range(30):
    Spec.bands = [0.15] * 12
    nw._listen(0.033, True)
    _t.sleep(0.001)
base_kick = nw.kick
Spec.bands = [0.9, 0.9, 0.8] + [0.5] * 9
nw._kick_t = 0.0
nw._listen(0.033, True)
check("удар басов — волна вздрагивает", nw.kick > 0.5 and nw.kick > base_kick, (base_kick, nw.kick))
check("громче — уровень выше", nw.lvl > 0.2, nw.lvl)
nw.amp = 1.2
w.now.update()
save("wave_now.jpg", w)

print("ИТОГ:", "ошибок нет" if not fails else f"ошибки: {fails}", flush=True)
sys.exit(1 if fails else 0)
