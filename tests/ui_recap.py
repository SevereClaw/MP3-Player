# -*- coding: utf-8 -*-
"""Снимки показа «Итоги года / месяца» (слайды и карточка) — в журнал как base64 JPEG.
С аргументом-папкой — сохраняет PNG туда."""
import base64, datetime as dt, os, random, sys, tempfile, types, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter, QColor, QLinearGradient, QFont
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)
import library, library_ui, recap_ui, weekly, stats
from lyrics import Lyrics

OUT = sys.argv[1] if len(sys.argv) > 1 else None
tmp = tempfile.mkdtemp()
lib = library.Library(os.path.join(tmp, "lib.json"))
data = [
    ("Persona 3 Reload OST", "Atlus Sound Team", ["Full Moon Full Life", "It's Going Down Now", "Color Your Night",
                                                  "Mass Destruction -Reload-"], "#1d4fd8"),
    ("Группа крови", "Кино", ["Группа крови", "Закрой за мной дверь", "Война", "Спокойная ночь"], "#b3261e"),
    ("Unravel", "TK from 凛として時雨", ["unravel"], "#6b21a8"),
    ("Gosick OST", "Komine Lisa", ["Destin Histoire", "Resuscitated Hope"], "#c58b17"),
    ("Burn My Dread", "Yumi Kawamura", ["Burn My Dread", "Want To Be Close"], "#0e7490"),
    ("Ado", "Ado", ["唱", "新時代"], "#334155"),
]
covers = {}
for al, ar, tracks, col in data:
    for n, t in enumerate(tracks, 1):
        p = f"C:\\Music\\{al}\\{n:02d}. {ar} - {t}.flac"
        lib.items[p] = {"s": 30_000_000, "m": 1, "t": t, "a": ar, "al": al, "n": n, "d": 240}
        img = QImage(360, 360, QImage.Format.Format_RGB32)
        pt = QPainter(img)
        g = QLinearGradient(0, 0, 360, 360)
        g.setColorAt(0, QColor(col).lighter(150)); g.setColorAt(1, QColor(col).darker(200))
        pt.fillRect(img.rect(), g)
        pt.setPen(QColor(255, 255, 255, 220)); f = QFont("Segoe UI"); f.setPixelSize(54); f.setBold(True); pt.setFont(f)
        pt.drawText(img.rect().adjusted(20, 20, -20, -20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom | Qt.TextFlag.TextWordWrap, al[:14])
        pt.end()
        covers[p] = img
lib._rebuild_hay()
ps = list(lib.items)

# статистика «за год»: архив по месяцам с марта, дни, профиль времени суток
random.seed(7)
today = dt.date.today()
weights = {p: (len(ps) - i) ** 1.4 for i, p in enumerate(ps)}
days, daily, monthly, tr, sess = {}, {}, {}, {}, {}
d = dt.date(today.year, 3, 4)
while d <= today:
    mood = 0.5 + 0.5 * random.random()
    if random.random() < 0.12:
        d += dt.timedelta(days=1); continue
    sess[d.isoformat()] = {"n": random.randint(1, 5), "h": {str(random.choice([8, 13, 21, 21, 22, 23])): 1}}
    prev = None
    for p in random.choices(ps, weights=[weights[x] for x in ps], k=random.randint(4, 14)):
        s = random.randint(150, 260) * mood
        wave_ = random.random() < 0.3
        days[d.isoformat()] = days.get(d.isoformat(), 0) + s
        m = monthly.setdefault(d.isoformat()[:7], {}).setdefault(p, {"s": 0.0, "p": 0})
        m["s"] += s; m["p"] += 1
        if wave_:
            m["ws"] = m.get("ws", 0) + s; m["wp"] = m.get("wp", 0) + 1
            if random.random() < 0.05: m["wn"] = 1
        if p == prev:
            m["r"] = m.get("r", 0) + 1; m["rc"] = max(m.get("rc", 0), random.randint(2, 9))
        prev = p
        if (today - d).days < 70:
            x = daily.setdefault(d.isoformat(), {}).setdefault(p, {"s": 0.0, "p": 0})
            x["s"] += s; x["p"] += 1
        m["md"] = max(m.get("md", 0), random.randint(1, 4))
        t = tr.setdefault(p, {"sec": 0.0, "plays": 0, "hp": [0, 0, 0, 0]})
        t["sec"] += s; t["plays"] += 1
        t["hp"][random.choices([0, 1, 2, 3], weights=[3, 1, 3, 6])[0]] += s
    d += dt.timedelta(days=1)
sdata = {"days": days, "daily": daily, "monthly": monthly, "monthly_since": f"{today.year}-03-04",
         "since": f"{today.year}-03-04", "tracks": tr, "sess": sess, "extra_since": f"{today.year}-03-04"}
monthly[f"{today.year}-07"][ps[6]]["rc"] = 14            # «Группа крови» 14 раз подряд


CROSSFADES = {"Выключен": 0, "2 сек": 2000, "4 сек": 4000}
SIZES = {"Маленький": 0.6, "Средний": 0.8, "Большой": 1.0}
THEMES = {"ГОЛУБАЯ": 0}
SFX_LEVELS = {"Тихо": 0.25, "Средне": 0.5, "Громко": 0.85}
HOTKEYS = []


class Autostart:
    @staticmethod
    def enabled():
        return True


class FakeOwner:
    NORM_MODES = {"off": ("Выключено", None), "spotify": ("Как Spotify (−14 LUFS)", -14.0)}

    def __init__(self):
        self.library, self.player = lib, types.SimpleNamespace(position=lambda: 0, duration=lambda: 1, volume=lambda: .5)
        self.cfg = {"folders": ["C:\\Music"], "weekly": {"token": "x"}}
        self.stats = types.SimpleNamespace(data=sdata)
        self.data_dir = tmp
        self.lyrics = Lyrics([], [])
        self.title = self.artist = self.album = ""
        self._cover, self.loaded_path = None, None
        self.shuffle, self.repeat, self.skin_id, self.scale_f, self.on_desktop, self.build = False, "all", "flash", .8, True, 1
        self.keeper = types.SimpleNamespace(ok=True)
        self.spectrum = types.SimpleNamespace(available=True)

    def __getattr__(self, name):
        return lambda *a, **k: None

    def is_playing(self): return False
    def queue_upcoming(self, limit=300): return []
    def is_fav(self, p): return False
    def auto_scale_here(self): return 1.0
    def find_skins(self): return {"flash": ("", {"name": "Флешка"})}


w = library_ui.LibraryWindow(FakeOwner(), os.path.join(tmp, "covers"))
for p, img in covers.items():
    w.covers.put(p, img)
w.resize(1280, 800)
w.open()
w.set_items(dict(lib.items)) if hasattr(w, "set_items") else None
for _ in range(10):
    app.processEvents()


def dump(widget, name):
    for _ in range(3):
        app.processEvents()
    pm = widget.grab()
    if OUT:
        pm.save(os.path.join(OUT, name.replace(".jpg", ".png")), "PNG")
        return
    buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); pm.save(buf, "JPG", 80)
    b = base64.b64encode(bytes(buf.data())).decode()
    for k in range(0, len(b), 20000):
        print("SHOTPART", name, k // 20000, b[k:k + 20000], flush=True)


w.go("stats")
for _ in range(40):
    app.processEvents(); time.sleep(0.03)
w.stats_page._go("year", today.replace(month=1, day=1)); w.tick() if hasattr(w, "tick") else None
dump(w, "recap_stats_year.jpg")
check_btn = w.stats_page.show_btn
print("кнопка:", check_btn.isVisible(), check_btn.text(), flush=True)
for kind in ("year", "month"):
    w.show_recap(kind, today)
    show = w._recap
    print(kind, "слайды:", show.slides, flush=True)
    for i in range(len(show.slides)):
        show.go(i)
        show.t0 -= 5                       # без анимации — сразу готовый слайд
        dump(w, f"recap_{kind}_{i:02d}_{show.slides[i]}.jpg")
    show.close_show()
# карточка 1080×1350
r = recap_ui.build(w, "year", today)
img = QImage(1080, 1350, QImage.Format.Format_ARGB32_Premultiplied)
pt = QPainter(img); pt.setRenderHint(QPainter.RenderHint.Antialiasing)
recap_ui.paint_card(pt, recap_ui.QRectF(0, 0, 1080, 1350), r, w.covers); pt.end()
if OUT:
    img.save(os.path.join(OUT, "recap_card.png"))
# пустой период
sdata_empty = {"days": {}, "tracks": {}, "daily": {}, "monthly": {}, "since": today.isoformat()}
w.owner.stats = types.SimpleNamespace(data=sdata_empty)
w.show_recap("month", today); w._recap.t0 -= 5; dump(w, "recap_empty.jpg"); w._recap.close_show()
print("ok", flush=True)
# окно «Итоги» (настройки): новое и с заполненным Discord
import weekly_ui
for name, cfgw in (("recap_dialog_new.jpg", {}),
                   ("recap_dialog_discord.jpg", {"discord": True, "toast": True, "token": weekly.protect("abc"),
                                                 "user": "123456789012345678", "month": True, "year": True,
                                                 "last_result": "07.12 20:00 · недели · отправил тебе в личку Discord"}),
                   ("recap_dialog_help.jpg", {"discord": True})):
    dlg = weekly_ui.WeeklyDialog({"weekly": cfgw}, lambda v: None, lambda v, k, cb: cb(True, "показал уведомлением"),
                                 lambda k: None)
    dlg.show()
    for _ in range(5):
        app.processEvents()
    dlg.adjustSize()
    dump(dlg, name)
    v = dlg.values()
    assert set(("week", "month", "year", "discord", "toast", "time", "day")) <= set(v), v
    dlg.close()
print("dialog ok", flush=True)
