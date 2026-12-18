# -*- coding: utf-8 -*-
"""Итоги года / месяца / недели как показ: полноэкранные слайды поверх медиатеки в стиле P3R.

Клик, пробел, → — дальше; ←, правый клик — назад; Esc — закрыть. На последнем слайде —
карточка «главное за период», её можно сохранить картинкой или отправить в Discord.
Считает weekly.period_report (те же цифры, что уходят в Discord); названия и альбомы —
из медиатеки, как на странице «Итоги»."""
import datetime as _dt
import os
import time

from PySide6.QtCore import Qt, QRectF, QPointF, QRect, QTimer
from PySide6.QtGui import (QPainter, QColor, QFontMetrics, QPen, QLinearGradient, QPainterPath, QImage,
                           QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QWidget, QFileDialog

import library as libmod
import weekly
from library_ui import (P3Action, pfont, skew_poly, paint_bg, cover_pixmap, sfx,
                        NAVY, DEEP, CYAN, CYAN_D, ICE, WHITE, DIM)

TOD_NAMES = ["НОЧЬ", "УТРО", "ДЕНЬ", "ВЕЧЕР"]
TOD_HINT = ["0–6", "6–12", "12–18", "18–24"]
KIND_UP = {"week": "НЕДЕЛИ", "month": "МЕСЯЦА", "year": "ГОДА"}
MONTHS_UP = ["ЯНВАРЬ", "ФЕВРАЛЬ", "МАРТ", "АПРЕЛЬ", "МАЙ", "ИЮНЬ", "ИЮЛЬ", "АВГУСТ", "СЕНТЯБРЬ", "ОКТЯБРЬ",
             "НОЯБРЬ", "ДЕКАБРЬ"]


def plural(n, one, few, many):
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return few
    return many


def big_time(sec):
    """(число, слово) — «143», «ЧАСА» / «35», «МИНУТ»."""
    if sec >= 3600:
        h = int(sec // 3600)
        return f"{h:,}".replace(",", " "), plural(h, "ЧАС", "ЧАСА", "ЧАСОВ")
    m = max(0, int(sec // 60))
    return str(m), plural(m, "МИНУТА", "МИНУТЫ", "МИНУТ")


def ease(a):
    a = max(0.0, min(1.0, a))
    return 1 - (1 - a) ** 3


def period_up(r):
    k = r["kind"]
    if k == "year":
        return str(r["start"].year)
    if k == "month":
        return f"{MONTHS_UP[r['start'].month - 1]} {r['start'].year}"
    return weekly.period(r).upper()


# ===================================================================== данные для показа
def build(win, kind, anchor):
    """Итоги + то, что знает только медиатека: настоящие названия, исполнители и альбомы."""
    st = getattr(win.owner, "stats", None)
    data = st.data if st is not None else {}
    if st is not None and hasattr(st, "save"):
        try:
            st.save()
        except Exception:
            pass
    if kind == "week":
        d0, d1 = weekly.bounds("week", anchor)
        r = weekly.period_report(data, d0, d1, "week")
    else:
        r = weekly.report(data, kind, anchor)
    meta = data.get("tracks") or {}
    sp = getattr(win, "stats_page", None)

    def artist_of(p):
        if p.startswith("radio:"):
            return (meta.get(p) or {}).get("artist") or "радио"
        if sp is not None:
            return sp._artist_of(p, meta.get(p) or {})
        return weekly._artist_of(p, meta.get(p)) or libmod.UNKNOWN_ARTIST

    def title_of(p):
        if sp is not None:
            return sp._title_of(p, meta.get(p) or {})
        return weekly._title_of(p, meta.get(p))

    per = r["per"]
    order = sorted(per.items(), key=lambda kv: (-kv[1][1], -kv[1][0]))
    tracks = [{"path": p, "title": title_of(p), "artist": artist_of(p), "sec": s, "plays": pl,
               "cover": None if p.startswith("radio:") else p}
              for p, (s, pl) in order if s > 0][:5]
    arts = {}
    for p, (s, pl) in per.items():
        if p.startswith("radio:"):
            continue
        a = artist_of(p)
        if not a or a == libmod.UNKNOWN_ARTIST:
            continue
        v = arts.setdefault(a, {"name": a, "sec": 0.0, "plays": 0, "best": (0.0, p)})
        v["sec"] += s
        v["plays"] += pl
        if s > v["best"][0]:
            v["best"] = (s, p)
    artists = sorted(arts.values(), key=lambda v: -v["sec"])[:5]
    for a in artists:
        a["cover"] = a["best"][1]
        a["top_title"] = title_of(a["best"][1])
    albums = []
    by_path = {p: al for al in (getattr(win, "albums", None) or []) for p in al["tracks"]}
    if by_path:
        albs = {}
        for p, (s, pl) in per.items():
            al = by_path.get(p)
            if al is None:
                continue
            v = albs.setdefault(al["key"], {"title": al["title"], "artist": al["artist"], "sec": 0.0,
                                            "cover": al.get("cover_path"), "n": 0, "of": len(al["tracks"])})
            v["sec"] += s
            v["n"] += 1
        albums = sorted(albs.values(), key=lambda v: -v["sec"])[:5]
    r["ui_tracks"], r["ui_artists"], r["ui_albums"] = tracks, artists, albums
    # названия для репита и волны — как в медиатеке
    paths = [p for p, _n in r["repeat"]["top"]] + [x[0] for x in (r["repeat"]["chain"], r["repeat"]["day_record"],
                                                                     r["wave"]["top"]) if x]
    r["ui_names"] = {p: (title_of(p), artist_of(p)) for p in paths}
    return r


# ===================================================================== показ
class RecapShow(QWidget):
    """Слайды поверх окна медиатеки. Рисуется сам, анимирует только появление слайда."""

    def __init__(self, win, kind="year", anchor=None):
        super().__init__(win)
        self.win = win
        self.kind = kind
        self.anchor = anchor or _dt.date.today()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.r = build(win, kind, self.anchor)
        self.slides = self._plan()
        self.i = 0
        self.t0 = time.monotonic()
        self._anim = QTimer(self, interval=16)
        self._anim.timeout.connect(self._step)
        self._hover_close = False
        self.btns = []
        for text, fn in (("💾  СОХРАНИТЬ КАРТИНКОЙ", self.save_png), ("📨  В DISCORD", self.send_discord),
                         ("↺  СНАЧАЛА", lambda: self.go(0)), ("✕  ЗАКРЫТЬ", self.close_show)):
            b = P3Action(text)
            b.setFixedHeight(38)
            b.clicked.connect(fn)
            b.hide()
            b.setParent(self)
            self.btns.append(b)
        self.msg = ""
        cov = getattr(win, "covers", None)
        if cov is not None:
            cov.ready.connect(self._cover_ready)
        win.installEventFilter(self)
        self.setGeometry(win.rect())

    # ---------------------------------------------------------------- план слайдов
    def _plan(self):
        r = self.r
        if r["total"] < 60:
            return ["empty"]
        s = ["intro", "time"]
        if self.kind != "week" and r["freq"]["days"] >= 7:
            s.append("freq")
        if r["ui_artists"]:
            s.append("artist")
        if r["ui_tracks"]:
            s.append("tracks")
        if self._repeat_main():
            s.append("repeat")
        if len(r["ui_artists"]) > 1:
            s.append("artists")
        if self.kind != "week" and r["ui_albums"]:
            s.append("albums")
        if r["wave"]["sec"] >= 600:
            s.append("wave")
        s.append("chart")
        if sum(r.get("tod") or []) >= 600 or r.get("streak", 0) >= 2:
            s.append("habits")
        if r.get("new_artists"):
            s.append("new")
        s.append("card")
        return s

    def _repeat_main(self):
        """Главный трек «на репите»: (путь, число, подпись) — рекорд подряд или рекорд за день."""
        rp = self.r["repeat"]
        if rp["chain"] and rp["chain"][1] >= 3:
            return rp["chain"][0], rp["chain"][1], "РАЗ ПОДРЯД"
        if rp["day_record"] and rp["day_record"][1] >= 4:
            n = rp["day_record"][1]
            return rp["day_record"][0], n, plural(n, "РАЗ", "РАЗА", "РАЗ") + " ЗА ОДИН ДЕНЬ"
        return None

    # ---------------------------------------------------------------- управление
    def start(self):
        self.show()
        self.raise_()
        self.setFocus()
        self.go(0)

    def go(self, i):
        i = max(0, min(len(self.slides) - 1, i))
        if i != self.i:
            sfx("select")
        self.i = i
        self.t0 = time.monotonic()
        self.msg = ""
        self._anim.start()
        self._place_buttons()
        self.update()

    def close_show(self):
        self._anim.stop()
        try:
            self.win.removeEventFilter(self)
        except RuntimeError:
            pass
        self.hide()
        self.deleteLater()
        getattr(self.win, "setFocus", lambda: None)()

    def _step(self):
        if time.monotonic() - self.t0 > 1.4:
            self._anim.stop()
        self.update()

    def _cover_ready(self, _path):
        if self.isVisible():
            self.update()

    def eventFilter(self, obj, e):
        if obj is self.win and e.type() == e.Type.Resize:
            self.setGeometry(self.win.rect())
            self._place_buttons()
        return False

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self.close_show()
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_PageDown):
            self.go(self.i + 1)
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Backspace, Qt.Key.Key_PageUp):
            self.go(self.i - 1)
        elif k == Qt.Key.Key_Home:
            self.go(0)
        else:
            super().keyPressEvent(e)

    def _close_rect(self):
        u = self.u()
        return QRectF(self.width() - 64 * u, 18 * u, 40 * u, 40 * u)

    def mousePressEvent(self, e):
        if self._close_rect().contains(e.position()):
            self.close_show()
        elif e.button() == Qt.MouseButton.RightButton:
            self.go(self.i - 1)
        elif e.button() == Qt.MouseButton.LeftButton:
            if self.slides[self.i] == "card":
                return
            # левая треть — назад, остальное — дальше (как в историях)
            self.go(self.i - 1 if e.position().x() < self.width() * 0.25 and self.i > 0 else self.i + 1)

    def mouseMoveEvent(self, e):
        h = self._close_rect().contains(e.position())
        if h != self._hover_close:
            self._hover_close = h
            self.update()

    def wheelEvent(self, e):
        self.go(self.i + (1 if e.angleDelta().y() < 0 else -1))

    def _place_buttons(self):
        on = self.slides[self.i] == "card" if self.slides else False
        u = self.u()
        y = self.height() - 70 * u
        x = self.width() * 0.5 + 40 * u
        has_dc = bool(((getattr(self.win.owner, "cfg", None) or {}).get("weekly") or {}).get("token"))
        col = 0
        for b in self.btns:
            show = on and (b is not self.btns[1] or has_dc)
            b.setVisible(show)
            if show:
                b.setFixedWidth(int(max(190, 250 * u)))
                b.move(int(x + (col % 2) * (b.width() + 12)), int(y - (1 - col // 2) * 50 * u))
                b.raise_()
                col += 1

    # ---------------------------------------------------------------- действия на последнем слайде
    def save_png(self):
        r = self.r
        name = {"year": f"Итоги {r['start'].year}", "month": f"Итоги {weekly.period(r)}",
                "week": f"Итоги недели {r['start'].isoformat()}"}[self.kind]
        start = os.path.join(os.path.expanduser("~"), "Pictures", name + ".png")
        f, _ = QFileDialog.getSaveFileName(self, "Сохранить итоги картинкой", start, "PNG (*.png)")
        if not f:
            return
        img = QImage(1080, 1350, QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        paint_card(p, QRectF(0, 0, 1080, 1350), r, self.win.covers)
        p.end()
        ok = img.save(f, "PNG")
        self.msg = "✓ Сохранено: " + os.path.basename(f) if ok else "✗ Не получилось сохранить"
        self.update()

    def send_discord(self):
        fn = getattr(self.win.owner, "send_recap_now", None)
        if fn is None:
            return
        self.msg = "Отправляю в Discord…"
        self.update()

        def done(ok, text):
            try:
                self.msg = ("✓ " if ok else "✗ ") + text
                self.update()
            except RuntimeError:
                pass
        fn(self.kind, self.anchor, done)

    # ---------------------------------------------------------------- рисование
    def u(self):
        return max(0.6, min(self.width() / 1280, self.height() / 800))

    def fx(self, n):
        """Появление n-го элемента слайда: (сдвиг, прозрачность)."""
        a = ease((time.monotonic() - self.t0 - 0.07 * n) / 0.5)
        return (1 - a) * 70 * self.u(), a

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        paint_bg(p, self.rect())
        self._glow(p, r)
        u = self.u()
        kind = self.slides[self.i]
        getattr(self, "s_" + kind)(p, r, u)
        self._chrome(p, r, u)
        p.end()

    def _glow(self, p, r):
        g = QRadialGradient(QPointF(r.width() * 0.78, r.height() * 0.35), r.width() * 0.55)
        g.setColorAt(0, QColor(47, 211, 255, 60))
        g.setColorAt(1, QColor(47, 211, 255, 0))
        p.fillRect(r, g)

    def _chrome(self, p, r, u):
        # ярлык сверху слева
        lab = f"ИТОГИ {KIND_UP[self.kind]}" if self.kind != "year" else f"ИТОГИ {self.r['start'].year}"
        p.setFont(pfont(15 * u))
        fm = QFontMetrics(p.font())
        tr = QRectF(28 * u, 22 * u, fm.horizontalAdvance(lab) + 44 * u, 32 * u)
        g = QLinearGradient(tr.topLeft(), tr.topRight())
        g.setColorAt(0, WHITE)
        g.setColorAt(1, CYAN)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawPolygon(skew_poly(tr, 10 * u))
        p.setPen(NAVY)
        p.drawText(tr, Qt.AlignmentFlag.AlignCenter, lab)
        # полоски прогресса — как в историях
        n = len(self.slides)
        if n > 1:
            x0, x1 = tr.right() + 24 * u, r.width() - 90 * u
            w = (x1 - x0 - (n - 1) * 6 * u) / n
            for k in range(n):
                br = QRectF(x0 + k * (w + 6 * u), 36 * u, w, 4 * u)
                p.fillRect(br, QColor(255, 255, 255, 50))
                if k <= self.i:
                    p.fillRect(br, CYAN if k == self.i else ICE)
        # закрыть
        cr = self._close_rect()
        p.setPen(QPen(CYAN if self._hover_close else DIM, 3 * u))
        m = 12 * u
        p.drawLine(cr.topLeft() + QPointF(m, m), cr.bottomRight() - QPointF(m, m))
        p.drawLine(QPointF(cr.right() - m, cr.top() + m), QPointF(cr.left() + m, cr.bottom() - m))
        # подсказка снизу
        if self.slides[self.i] != "card":
            p.setFont(pfont(12 * u, bold=False))
            p.setPen(DIM)
            p.drawText(QRectF(0, r.height() - 34 * u, r.width() - 28 * u, 24 * u),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{self.i + 1} / {len(self.slides)}   ·   клик / → — дальше   ·   ← — назад   ·   Esc — закрыть")
        full_from = self.r.get("full_from")
        if full_from and self.slides[self.i] in ("time", "chart", "card"):
            p.setFont(pfont(12 * u, bold=False))
            p.setPen(DIM)
            p.drawText(QRectF(28 * u, r.height() - 34 * u, r.width() * 0.6, 24 * u),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"Плеер считает подробно с {full_from.day} {weekly.MONTHS[full_from.month - 1]} "
                       f"{full_from.year} — раньше статистики нет")

    # -------- помощники
    def text(self, p, rect, s, size, color=WHITE, n=0, align=Qt.AlignmentFlag.AlignLeft, bold=True, italic=True):
        dx, a = self.fx(n)
        p.save()
        p.setOpacity(a)
        p.setFont(pfont(size, bold=bold, italic=italic))
        p.setPen(color)
        rr = QRectF(rect).translated(dx, 0)
        fm = QFontMetrics(p.font())
        s = fm.elidedText(s, Qt.TextElideMode.ElideRight, int(rr.width()))
        p.drawText(rr, align | Qt.AlignmentFlag.AlignVCenter, s)
        p.restore()

    def plate(self, p, rect, n=0, fill=None, line=CYAN):
        dx, a = self.fx(n)
        p.save()
        p.setOpacity(a)
        rr = QRectF(rect).translated(dx, 0)
        if fill is None:
            g = QLinearGradient(rr.topLeft(), rr.bottomRight())
            g.setColorAt(0, QColor(47, 211, 255, 50))
            g.setColorAt(1, QColor(3, 10, 31, 200))
            fill = g
        p.setBrush(fill)
        p.setPen(QPen(line, 2))
        p.drawPolygon(skew_poly(rr, min(18.0, rr.height() * 0.3)))
        p.restore()
        return rr

    def cover(self, p, rect, path, seed, n=0, round_=False, artist=None):
        dx, a = self.fx(n)
        cov = getattr(self.win, "covers", None)
        rr = QRectF(rect).translated(dx, 0)
        side = int(rr.width())
        if cov is not None:
            img = cov.get_artist(artist) if artist else None
            if img is not None:
                pm = cover_pixmap_img(img, side)
            else:
                pm = cover_pixmap(cov, path, side, seed)
        else:
            pm = cover_pixmap(type("C", (), {"get": lambda s, x: None})(), None, side, seed)
        p.save()
        p.setOpacity(a)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 120))
        if round_:
            p.drawEllipse(rr.translated(8, 8))
            path_ = QPainterPath()
            path_.addEllipse(rr)
            p.setClipPath(path_)
            p.drawPixmap(rr.toRect(), pm)
            p.setClipping(False)
            p.setPen(QPen(CYAN, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(rr)
        else:
            p.drawRect(rr.translated(8, 8))
            p.drawPixmap(rr.toRect(), pm)
            p.setPen(QPen(CYAN, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(rr)
        p.restore()

    # -------- слайды
    def s_empty(self, p, r, u):
        L = 90 * u
        self.text(p, QRectF(L, r.height() * 0.3, r.width() - 2 * L, 70 * u), f"ИТОГИ {KIND_UP[self.kind]}", 54 * u, CYAN)
        self.text(p, QRectF(L, r.height() * 0.3 + 80 * u, r.width() - 2 * L, 60 * u),
                  "Музыки почти не было.", 40 * u, WHITE, 1)
        self.text(p, QRectF(L, r.height() * 0.3 + 140 * u, r.width() - 2 * L, 40 * u),
                  "Самое время что-нибудь включить — итоги посчитаются сами.", 20 * u, DIM, 2, bold=False)

    def s_intro(self, p, r, u):
        L = 90 * u
        cy = r.height() * 0.5
        self.text(p, QRectF(L, cy - 150 * u, r.width(), 50 * u), "ТВОИ ИТОГИ", 34 * u, ICE, 0)
        big = str(self.r["start"].year) if self.kind == "year" else (
            MONTHS_UP[self.r["start"].month - 1] if self.kind == "month" else "НЕДЕЛЯ")
        self.text(p, QRectF(L - 6 * u, cy - 110 * u, r.width(), 190 * u), big, (180 if self.kind == "year" else 110) * u,
                  WHITE, 1)
        sub = {"year": "Что звучало весь год — по-честному, по твоей статистике.",
               "month": f"{self.r['start'].year} · что звучало весь месяц.",
               "week": weekly.period(self.r)}[self.kind]
        self.text(p, QRectF(L, cy + 85 * u, r.width() - 2 * L, 40 * u), sub, 22 * u, ICE, 2, bold=False)
        dx, a = self.fx(3)
        p.save()
        p.setOpacity(a * 0.9)
        p.setPen(Qt.PenStyle.NoPen)
        g = QLinearGradient(QPointF(L, 0), QPointF(L + 520 * u, 0))
        g.setColorAt(0, CYAN)
        g.setColorAt(1, QColor(47, 211, 255, 0))
        p.setBrush(g)
        p.drawPolygon(skew_poly(QRectF(L + dx, cy + 140 * u, 520 * u, 10 * u), 6 * u))
        p.restore()
        self.text(p, QRectF(L, cy + 170 * u, r.width(), 30 * u), "нажми, чтобы начать  ▶", 18 * u, CYAN, 4)

    def s_time(self, p, r, u):
        rr = self.r
        L = 90 * u
        top = r.height() * 0.2
        self.text(p, QRectF(L, top, r.width(), 44 * u), "ТЫ СЛУШАЛ МУЗЫКУ", 30 * u, CYAN, 0)
        num, word = big_time(rr["total"])
        p.setFont(pfont(170 * u))
        nw = QFontMetrics(p.font()).horizontalAdvance(num)
        self.text(p, QRectF(L - 6 * u, top + 40 * u, nw + 40 * u, 200 * u), num, 170 * u, WHITE, 1)
        self.text(p, QRectF(L + nw + 30 * u, top + 110 * u, 500 * u, 90 * u), word, 64 * u, ICE, 2)
        y = top + 250 * u
        days = rr["total"] / 86400
        line = ""
        if days >= 1:
            dn = int(days)
            line = f"Это {dn} {plural(dn, 'сутки', 'суток', 'суток')} музыки без перерыва"
        elif rr["total"] >= 3600:
            line = f"Это {int(rr['total'] // 60)} минут — целый сериал из песен"
        cmp = weekly.compare_text(rr)
        if cmp:
            line = (line + "   ·   " if line else "") + cmp
        if line:
            self.text(p, QRectF(L, y, r.width() - 2 * L, 36 * u), line, 22 * u, WHITE, 3, bold=False)
        y += 70 * u
        cards = [("ВКЛЮЧЕНИЙ", str(rr["plays"])), ("РАЗНЫХ ТРЕКОВ", str(rr["distinct"])),
                 ("ИСПОЛНИТЕЛЕЙ", str(len(rr.get("ui_artists_all", [])) or rr["artists_count"]))]
        span = max(1, (min(rr["end"], _dt.date.today()) - rr["start"]).days + 1)
        cards.append(("В СРЕДНЕМ В ДЕНЬ", weekly.hm(rr["total"] / span)))
        w = min(250 * u, (r.width() - 2 * L - 3 * 16 * u) / 4)
        for k, (cap, val) in enumerate(cards):
            box = self.plate(p, QRectF(L + k * (w + 16 * u), y, w, 110 * u), 4 + k)
            self.text(p, QRectF(box.left() + 26 * u, box.top() + 14 * u, box.width() - 40 * u, 26 * u), cap,
                      14 * u, CYAN, 4 + k)
            self.text(p, QRectF(box.left() + 22 * u, box.top() + 42 * u, box.width() - 40 * u, 56 * u), val,
                      40 * u, WHITE, 4 + k)

    def s_artist(self, p, r, u):
        rr = self.r
        a = rr["ui_artists"][0]
        side = min(r.height() * 0.56, r.width() * 0.34)
        cx = r.width() * 0.08
        cy = (r.height() - side) / 2 + 10 * u
        self.cover(p, QRectF(cx, cy, side, side), a["cover"], a["name"], 0, round_=True, artist=a["name"])
        x = cx + side + 60 * u
        w = r.width() - x - 60 * u
        self.text(p, QRectF(x, cy + side * 0.12, w, 40 * u), f"ИСПОЛНИТЕЛЬ {KIND_UP[self.kind]}", 28 * u, CYAN, 1)
        size = 84 * u
        p.setFont(pfont(size))
        while size > 40 * u and QFontMetrics(p.font()).horizontalAdvance(a["name"].upper()) > w:
            size -= 4 * u
            p.setFont(pfont(size))
        self.text(p, QRectF(x - 4 * u, cy + side * 0.12 + 44 * u, w, size * 1.3), a["name"].upper(), size, WHITE, 2)
        y = cy + side * 0.12 + 50 * u + size * 1.3
        share = round(100 * a["sec"] / rr["total"]) if rr["total"] else 0
        self.text(p, QRectF(x, y, w, 36 * u), f"{weekly.hm(a['sec'])} · {share} % всей твоей музыки", 26 * u, ICE, 3)
        self.text(p, QRectF(x, y + 44 * u, w, 30 * u),
                  f"{a['plays']} {weekly.plays_word(a['plays'])} включал", 20 * u, WHITE, 4, bold=False)
        box = self.plate(p, QRectF(x, y + 96 * u, min(w, 560 * u), 64 * u), 5)
        self.text(p, QRectF(box.left() + 28 * u, box.top() + 6 * u, box.width() - 50 * u, 22 * u),
                  "ЧАЩЕ ВСЕГО", 13 * u, CYAN, 5)
        self.text(p, QRectF(box.left() + 26 * u, box.top() + 28 * u, box.width() - 50 * u, 30 * u),
                  a["top_title"], 22 * u, WHITE, 5)

    def _rows(self, p, r, u, head, rows, round_=False):
        L = 90 * u
        top = r.height() * 0.13
        self.text(p, QRectF(L, top, r.width(), 50 * u), head, 40 * u, WHITE, 0)
        avail = r.height() - top - 70 * u - 60 * u
        h = min(104 * u, avail / max(1, len(rows)))
        side = h - 16 * u
        for k, row in enumerate(rows):
            y = top + 70 * u + k * h
            first = k == 0
            box = self.plate(p, QRectF(L + 54 * u, y, r.width() - 2 * L - 54 * u, h - 10 * u), k + 1,
                             line=CYAN if first else CYAN_D)
            self.text(p, QRectF(L - 20 * u, y, 70 * u, h - 10 * u), str(k + 1), (54 if first else 40) * u,
                      CYAN if first else ICE, k + 1, align=Qt.AlignmentFlag.AlignRight)
            self.cover(p, QRectF(box.left() + 30 * u, y + 3 * u, side - 6 * u, side - 6 * u),
                       row.get("cover"), row["title"], k + 1, round_=round_, artist=row.get("artist_photo"))
            tx = box.left() + 30 * u + side + 14 * u
            tw = box.right() - tx - 320 * u
            self.text(p, QRectF(tx, y + 6 * u, tw, (h - 10 * u) * 0.5), row["title"], (24 if first else 21) * u,
                      WHITE, k + 1)
            self.text(p, QRectF(tx, y + (h - 10 * u) * 0.5, tw, (h - 10 * u) * 0.42), row["sub"], 15 * u, ICE,
                      k + 1, bold=False)
            self.text(p, QRectF(box.right() - 330 * u, y, 300 * u, h - 10 * u), row["val"], 20 * u,
                      CYAN if first else WHITE, k + 1, align=Qt.AlignmentFlag.AlignRight)

    def s_tracks(self, p, r, u):
        rows = [{"title": t["title"], "sub": t["artist"], "cover": t["cover"],
                 "val": f"{t['plays']} {weekly.plays_word(t['plays'])} · {weekly.hm(t['sec'])}"}
                for t in self.r["ui_tracks"]]
        self._rows(p, r, u, f"ТРЕКИ {KIND_UP[self.kind]}", rows)

    def s_artists(self, p, r, u):
        rows = [{"title": a["name"], "sub": f"чаще всего: {a['top_title']}", "cover": a["cover"],
                 "artist_photo": a["name"], "val": weekly.hm(a["sec"])} for a in self.r["ui_artists"]]
        self._rows(p, r, u, "ТОП ИСПОЛНИТЕЛЕЙ", rows, round_=True)

    def s_albums(self, p, r, u):
        rows = [{"title": a["title"], "sub": f"{a['artist']} · {a['n']} из {a['of']} трек.", "cover": a["cover"],
                 "val": weekly.hm(a["sec"])} for a in self.r["ui_albums"]]
        self._rows(p, r, u, f"АЛЬБОМЫ {KIND_UP[self.kind]}", rows)

    def s_chart(self, p, r, u):
        rr = self.r
        L = 90 * u
        top = r.height() * 0.13
        head = {"year": "ГОД ПО МЕСЯЦАМ", "month": "МЕСЯЦ ПО НЕДЕЛЯМ", "week": "НЕДЕЛЯ ПО ДНЯМ"}[self.kind]
        self.text(p, QRectF(L, top, r.width(), 50 * u), head, 40 * u, WHITE, 0)
        bk = rr["buckets"]
        chart = QRectF(L, top + 80 * u, r.width() - 2 * L, r.height() * 0.42)
        mx = max((b["sec"] for b in bk), default=0) or 1
        n = len(bk)
        gap = 14 * u if n <= 7 else 10 * u
        bw = (chart.width() - gap * (n - 1)) / n
        best = rr.get("best_bucket")
        dx, a = self.fx(1)
        grow = ease((time.monotonic() - self.t0 - 0.15) / 0.8)
        p.save()
        p.setOpacity(a)
        for k, b in enumerate(bk):
            x = chart.left() + k * (bw + gap)
            h = (chart.height() - 30 * u) * (b["sec"] / mx) * grow
            bar = QRectF(x, chart.bottom() - 30 * u - h, bw, h)
            is_best = best is not None and b is best and b["sec"] > 0
            if b.get("future"):
                p.setPen(QPen(QColor(255, 255, 255, 40), 1, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(x, chart.bottom() - 36 * u, bw, 6 * u))
            elif not b.get("known", True):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 25))
                p.drawRect(QRectF(x, chart.bottom() - 36 * u, bw, 6 * u))
            elif h > 0:
                g = QLinearGradient(bar.topLeft(), bar.bottomLeft())
                g.setColorAt(0, WHITE if is_best else CYAN)
                g.setColorAt(1, CYAN_D if is_best else QColor(22, 128, 201, 140))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawPolygon(QPolygonF([QPointF(bar.left() + min(8 * u, bw * 0.2), bar.top()),
                                         QPointF(bar.right(), bar.top()), QPointF(bar.right(), bar.bottom()),
                                         QPointF(bar.left(), bar.bottom())]))
                if b["sec"] > 0 and (is_best or n <= 7):
                    p.setFont(pfont(13 * u))
                    p.setPen(WHITE)
                    p.drawText(QRectF(x - 20 * u, bar.top() - 24 * u, bw + 40 * u, 20 * u),
                               Qt.AlignmentFlag.AlignCenter, weekly.hm(b["sec"]))
            p.setFont(pfont(14 * u))
            p.setPen(CYAN if is_best else (DIM if not b.get("known", True) or b.get("future") else ICE))
            p.drawText(QRectF(x - 10 * u, chart.bottom() - 26 * u, bw + 20 * u, 24 * u), Qt.AlignmentFlag.AlignCenter,
                       b["label"].upper())
        p.restore()
        y = chart.bottom() + 24 * u
        plates = []
        if best is not None and best["sec"] > 0:
            if self.kind == "year":
                plates.append(("САМЫЙ МУЗЫКАЛЬНЫЙ МЕСЯЦ", MONTHS_UP[best["d0"].month - 1], weekly.hm(best["sec"])))
            elif self.kind == "month":
                plates.append(("САМАЯ МУЗЫКАЛЬНАЯ НЕДЕЛЯ", best["label"] + " " + weekly.MONTHS[best["d0"].month - 1],
                               weekly.hm(best["sec"])))
        bd, bs = rr["best_day"]
        if bs > 0:
            plates.append(("САМЫЙ МУЗЫКАЛЬНЫЙ ДЕНЬ", f"{bd.day} {weekly.MONTHS[bd.month - 1]}, "
                                                    f"{weekly.DAYS_SHORT[bd.weekday()]}", weekly.hm(bs)))
        w = min(420 * u, (chart.width() - 20 * u) / max(1, len(plates)))
        for k, (cap, val, sub) in enumerate(plates):
            box = self.plate(p, QRectF(L + k * (w + 20 * u), y, w, 96 * u), 3 + k)
            self.text(p, QRectF(box.left() + 28 * u, box.top() + 10 * u, box.width() - 40 * u, 22 * u), cap,
                      13 * u, CYAN, 3 + k)
            self.text(p, QRectF(box.left() + 24 * u, box.top() + 32 * u, box.width() - 40 * u, 38 * u), val,
                      30 * u, WHITE, 3 + k)
            self.text(p, QRectF(box.left() + 22 * u, box.top() + 68 * u, box.width() - 40 * u, 22 * u), sub,
                      15 * u, ICE, 3 + k, bold=False)

    def s_habits(self, p, r, u):
        rr = self.r
        L = 90 * u
        top = r.height() * 0.13
        self.text(p, QRectF(L, top, r.width(), 50 * u), "КОГДА ТЫ СЛУШАЕШЬ", 40 * u, WHITE, 0)
        tod = rr.get("tod") or [0, 0, 0, 0]
        tot = sum(tod) or 1
        top_share = max(tod) / tot or 1
        best = max(range(4), key=lambda k: tod[k])
        y = top + 90 * u
        w = (r.width() - 2 * L) * 0.55
        for k in range(4):
            share = tod[k] / tot
            yy = y + k * 72 * u
            self.text(p, QRectF(L, yy, 150 * u, 56 * u), TOD_NAMES[k], 26 * u, CYAN if k == best else WHITE, k + 1)
            self.text(p, QRectF(L, yy + 40 * u, 150 * u, 20 * u), TOD_HINT[k], 13 * u, DIM, k + 1, bold=False)
            dx, a = self.fx(k + 1)
            grow = ease((time.monotonic() - self.t0 - 0.2 - 0.07 * k) / 0.7)
            bar = QRectF(L + 170 * u + dx, yy + 12 * u, max(4 * u, (w - 250 * u) * share / top_share * grow), 34 * u)
            p.save()
            p.setOpacity(a)
            g = QLinearGradient(bar.topLeft(), bar.topRight())
            g.setColorAt(0, WHITE if k == best else CYAN_D)
            g.setColorAt(1, CYAN)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawPolygon(skew_poly(bar, 10 * u))
            p.setFont(pfont(18 * u))
            p.setPen(WHITE)
            p.drawText(QRectF(bar.right() + 12 * u, bar.top(), 120 * u, bar.height()), Qt.AlignmentFlag.AlignVCenter,
                       f"{round(100 * share)} %")
            p.restore()
        x = L + w + 60 * u
        cw = r.width() - x - L
        if sum(tod) >= 600:
            box = self.plate(p, QRectF(x, y, cw, 130 * u), 5)
            self.text(p, QRectF(box.left() + 30 * u, box.top() + 12 * u, box.width() - 50 * u, 24 * u),
                      "ТВОЁ ВРЕМЯ", 14 * u, CYAN, 5)
            word = {0: "СОВА", 1: "ЖАВОРОНОК", 2: "ДНЕВНОЙ", 3: "ВЕЧЕРНИЙ"}[best]
            self.text(p, QRectF(box.left() + 26 * u, box.top() + 40 * u, box.width() - 50 * u, 50 * u), word,
                      40 * u, WHITE, 5)
            self.text(p, QRectF(box.left() + 24 * u, box.top() + 90 * u, box.width() - 50 * u, 26 * u),
                      "больше всего музыки " + weekly.TOD[best], 16 * u, ICE, 5, bold=False)
        if rr.get("streak", 0) >= 2:
            box = self.plate(p, QRectF(x, y + 150 * u, cw, 130 * u), 6)
            self.text(p, QRectF(box.left() + 30 * u, box.top() + 12 * u, box.width() - 50 * u, 24 * u),
                      "СЕРИЯ БЕЗ ПЕРЕРЫВА", 14 * u, CYAN, 6)
            n = rr["streak"]
            self.text(p, QRectF(box.left() + 26 * u, box.top() + 40 * u, box.width() - 50 * u, 50 * u),
                      f"{n} {plural(n, 'ДЕНЬ', 'ДНЯ', 'ДНЕЙ').upper()}", 40 * u, WHITE, 6)
            se = rr.get("streak_end")
            if se:
                ss = se - _dt.timedelta(days=n - 1)
                self.text(p, QRectF(box.left() + 24 * u, box.top() + 90 * u, box.width() - 50 * u, 26 * u),
                          f"подряд с музыкой: {ss.day} {weekly.MONTHS[ss.month - 1]} – {se.day} "
                          f"{weekly.MONTHS[se.month - 1]}", 16 * u, ICE, 6, bold=False)

    def s_new(self, p, r, u):
        rr = self.r
        na = rr["new_artists"]
        L = 90 * u
        top = r.height() * 0.16
        self.text(p, QRectF(L, top, r.width(), 44 * u), "ОТКРЫТИЯ", 30 * u, CYAN, 0)
        n = len(na)
        self.text(p, QRectF(L - 4 * u, top + 40 * u, r.width(), 150 * u),
                  f"{n} {plural(n, 'НОВЫЙ ИСПОЛНИТЕЛЬ', 'НОВЫХ ИСПОЛНИТЕЛЯ', 'НОВЫХ ИСПОЛНИТЕЛЕЙ')}",
                  min(96 * u, (r.width() - 2 * L) / 14), WHITE, 1)
        self.text(p, QRectF(L, top + 190 * u, r.width() - 2 * L, 30 * u),
                  "которых раньше у тебя не звучало", 22 * u, ICE, 2, bold=False)
        y = top + 250 * u
        for k, (a, s) in enumerate(na[:5]):
            box = self.plate(p, QRectF(L + k * 26 * u, y + k * 62 * u, min(700 * u, r.width() - 2 * L - k * 26 * u),
                                       52 * u), 3 + k, line=CYAN if k == 0 else CYAN_D)
            self.text(p, QRectF(box.left() + 30 * u, box.top(), box.width() - 200 * u, box.height()), a, 22 * u,
                      WHITE, 3 + k)
            self.text(p, QRectF(box.right() - 190 * u, box.top(), 160 * u, box.height()), weekly.hm(s), 18 * u,
                      CYAN, 3 + k, align=Qt.AlignmentFlag.AlignRight)

    def _since_note(self, p, r, u, key="extra_from"):
        ef = self.r.get(key)
        if ef:
            self.text(p, QRectF(90 * u, r.height() - 70 * u, r.width() * 0.6, 24 * u),
                      f"плеер записывает это с {ef.day} {weekly.MONTHS[ef.month - 1]} {ef.year}", 13 * u, DIM, 6,
                      bold=False)

    def s_repeat(self, p, r, u):
        rr = self.r
        path, n, word = self._repeat_main()
        title, artist = rr["ui_names"].get(path, ("", ""))
        side = min(r.height() * 0.5, r.width() * 0.3)
        cx = r.width() * 0.08
        cy = (r.height() - side) / 2 - 10 * u
        # «пластинка крутится»: несколько колец за обложкой
        dx, a = self.fx(0)
        p.save()
        p.setOpacity(a * 0.6)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for k in range(4):
            p.setPen(QPen(QColor(47, 211, 255, 160 - k * 35), 2))
            m = 14 * u * (k + 1)
            p.drawEllipse(QRectF(cx + dx - m, cy - m, side + 2 * m, side + 2 * m))
        p.restore()
        self.cover(p, QRectF(cx, cy, side, side), None if path.startswith("radio:") else path, title, 0)
        x = cx + side + 70 * u
        w = r.width() - x - 60 * u
        self.text(p, QRectF(x, cy, w, 40 * u), "НА РЕПИТЕ", 30 * u, CYAN, 1)
        self.text(p, QRectF(x - 4 * u, cy + 44 * u, w, 70 * u), title.upper(), 54 * u, WHITE, 2)
        self.text(p, QRectF(x, cy + 112 * u, w, 30 * u), artist, 22 * u, ICE, 2, bold=False)
        p.setFont(pfont(120 * u))
        nw = QFontMetrics(p.font()).horizontalAdvance(str(n))
        self.text(p, QRectF(x - 6 * u, cy + 150 * u, nw + 30 * u, 140 * u), str(n), 120 * u, WHITE, 3)
        self.text(p, QRectF(x + nw + 20 * u, cy + 200 * u, w - nw, 60 * u), word, 36 * u, CYAN, 3)
        rp = rr["repeat"]
        y = cy + 300 * u
        plates = []
        if rp["total"]:
            plates.append(("ВСЕГО ПОВТОРОВ", f"{rp['total']} {plural(rp['total'], 'раз', 'раза', 'раз')}"))
        dr = rp["day_record"]
        if dr and dr[0] != path and dr[1] >= 3:
            plates.append(("РЕКОРД ДНЯ", f"{rr['ui_names'][dr[0]][0]} — {dr[1]}×"))
        elif rp["top"] and rp["top"][0][0] != path:
            t0 = rp["top"][0]
            plates.append(("ЧАЩЕ ВСЕГО НА ПОВТОР", f"{rr['ui_names'][t0[0]][0]} — {t0[1]}×"))
        pw = min(360 * u, (w - 16 * u) / max(1, len(plates)))
        for k, (cap, val) in enumerate(plates):
            box = self.plate(p, QRectF(x + k * (pw + 16 * u), y, pw, 76 * u), 4 + k)
            self.text(p, QRectF(box.left() + 28 * u, box.top() + 8 * u, box.width() - 46 * u, 22 * u), cap,
                      13 * u, CYAN, 4 + k)
            self.text(p, QRectF(box.left() + 24 * u, box.top() + 32 * u, box.width() - 46 * u, 34 * u), val,
                      22 * u, WHITE, 4 + k)
        self._since_note(p, r, u)

    def s_wave(self, p, r, u):
        import math
        rr = self.r
        wv = rr["wave"]
        L = 90 * u
        top = r.height() * 0.16
        # сама волна: несколько синусоид через весь слайд
        dx, a = self.fx(0)
        ph = (time.monotonic() - self.t0) * 0.6
        p.save()
        p.setOpacity(a)
        for k, (amp, alpha) in enumerate(((34, 200), (22, 120), (48, 60))):
            path_ = QPainterPath()
            y0 = r.height() * 0.62
            for i in range(0, 121):
                xx = r.width() * i / 120
                yy = y0 + amp * u * math.sin(i / 120 * math.pi * (3 + k) + ph + k) * math.sin(i / 120 * math.pi)
                path_.moveTo(xx, yy) if i == 0 else path_.lineTo(xx, yy)
            p.setPen(QPen(QColor(47, 211, 255, alpha), (3 - k * 0.7) * u))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path_)
        p.restore()
        self.text(p, QRectF(L, top, r.width(), 44 * u), "МОЯ ВОЛНА", 30 * u, CYAN, 0)
        num, word = big_time(wv["sec"])
        p.setFont(pfont(130 * u))
        nw = QFontMetrics(p.font()).horizontalAdvance(num)
        self.text(p, QRectF(L - 6 * u, top + 36 * u, nw + 30 * u, 150 * u), num, 130 * u, WHITE, 1)
        self.text(p, QRectF(L + nw + 24 * u, top + 90 * u, 600 * u, 70 * u), word + " В ВОЛНЕ", 48 * u, ICE, 2)
        self.text(p, QRectF(L, top + 180 * u, r.width() - 2 * L, 30 * u),
                  f"{round(100 * wv['share'])} % всей твоей музыки — волна подбирала сама", 22 * u, WHITE, 3,
                  bold=False)
        plates = []
        if wv["new"]:
            plates.append(("НАШЛА НОВОГО", f"{wv['new']} {plural(wv['new'], 'трек', 'трека', 'треков')}"))
        if wv["plays"]:
            plates.append(("ВКЛЮЧЕНИЙ ИЗ ВОЛНЫ", str(wv["plays"])))
        if wv["top"]:
            plates.append(("ЛЮБИМОЕ В ВОЛНЕ", rr["ui_names"].get(wv["top"][0], ("", ""))[0]))
        y = r.height() * 0.72
        pw = min(380 * u, (r.width() - 2 * L - 32 * u) / max(1, len(plates)))
        for k, (cap, val) in enumerate(plates):
            box = self.plate(p, QRectF(L + k * (pw + 16 * u), y, pw, 86 * u), 4 + k)
            self.text(p, QRectF(box.left() + 28 * u, box.top() + 10 * u, box.width() - 46 * u, 22 * u), cap,
                      13 * u, CYAN, 4 + k)
            self.text(p, QRectF(box.left() + 24 * u, box.top() + 36 * u, box.width() - 46 * u, 38 * u), val,
                      26 * u, WHITE, 4 + k)
        if self._anim.isActive() is False and self.isVisible():
            QTimer.singleShot(33, self.update)            # волна плывёт, пока открыт этот слайд
        self._since_note(p, r, u)

    def s_freq(self, p, r, u):
        rr = self.r
        fq = rr["freq"]
        L = 90 * u
        top = r.height() * 0.12
        self.text(p, QRectF(L, top, r.width(), 40 * u), "КАК ЧАСТО ЗВУЧИТ МУЗЫКА", 28 * u, CYAN, 0)
        n = fq["days_with"]
        num = str(n)
        p.setFont(pfont(110 * u))
        nw = QFontMetrics(p.font()).horizontalAdvance(num)
        self.text(p, QRectF(L - 6 * u, top + 30 * u, nw + 30 * u, 130 * u), num, 110 * u, WHITE, 1)
        self.text(p, QRectF(L + nw + 24 * u, top + 62 * u, 700 * u, 50 * u),
                  plural(n, "ДЕНЬ", "ДНЯ", "ДНЕЙ") + " С МУЗЫКОЙ", 40 * u, ICE, 2)
        self.text(p, QRectF(L + nw + 26 * u, top + 108 * u, 700 * u, 30 * u),
                  f"из {fq['days']} — это {round(100 * n / max(1, fq['days']))} %", 20 * u, WHITE, 2, bold=False)
        # календарь: каждый день — клеточка, ярче — больше музыки
        days = [(d, s) for d, s in rr["days"]]
        cal = QRectF(L, top + 175 * u, r.width() - 2 * L, r.height() * 0.32)
        mx = max((s for _d, s in days), default=0) or 1
        kf = fq["from"]
        dx, a = self.fx(3)
        p.save()
        p.setOpacity(a)
        if self.kind == "year":
            first = rr["start"] - _dt.timedelta(days=rr["start"].weekday())
            cols = 53
            cell = min(cal.width() / cols, cal.height() / 7.6)
            for d, s in days:
                k = (d - first).days
                cx, cy = cal.left() + (k // 7) * cell + dx, cal.top() + (d.weekday()) * cell
                self._cell(p, QRectF(cx, cy, cell - 2.5 * u, cell - 2.5 * u), s, mx, d < kf)
            p.setFont(pfont(12 * u))
            p.setPen(DIM)
            for m in range(12):
                k = (_dt.date(rr["start"].year, m + 1, 1) - first).days // 7
                p.drawText(QPointF(cal.left() + k * cell + dx, cal.top() + 7 * cell + 16 * u),
                           weekly.MONTHS_SHORT[m].upper())
        else:
            cell = min((r.height() - cal.top() - 60 * u) / 6.6, 64 * u)
            first = rr["start"]
            known = dict(days)
            p.setFont(pfont(12 * u))
            p.setPen(DIM)
            for k, wd in enumerate(weekly.DAYS_SHORT):
                p.drawText(QRectF(cal.left() + k * (cell + 6 * u) + dx, cal.top() - 4 * u, cell, 18 * u),
                           Qt.AlignmentFlag.AlignCenter, wd.upper())
            d = first
            while d <= rr["end"]:
                k = (d - first).days + first.weekday()
                cx, cy = cal.left() + (k % 7) * (cell + 6 * u) + dx, cal.top() + 18 * u + (k // 7) * (cell + 6 * u)
                rc = QRectF(cx, cy, cell, cell)
                if d in known:
                    s_ = known[d]
                    self._cell(p, rc, s_, mx, d < kf)
                    light = s_ >= 60 and d >= kf and (s_ / mx) ** 0.6 > 0.55
                    p.setPen(NAVY if light else WHITE)
                else:                                         # ещё впереди
                    p.setPen(QPen(QColor(255, 255, 255, 40), 1, Qt.PenStyle.DashLine))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(rc)
                    p.setPen(DIM)
                p.setFont(pfont(13 * u))
                p.drawText(rc.adjusted(0, 0, -6 * u, -4 * u), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                           str(d.day))
                d += _dt.timedelta(days=1)
        p.restore()
        plates = []
        if fq["sessions"] and fq["per_day"]:
            v = f"{fq['per_day']:.1f}".replace(".", ",").replace(",0", "")
            plates.append(("ВКЛЮЧАЕШЬ МУЗЫКУ", f"~{v} раза в день"))
        if fq["top_hour"] is not None:
            plates.append(("ЧАЩЕ ВСЕГО ВКЛЮЧАЕШЬ", f"в {fq['top_hour']:02d}:00"))
        if fq["longest_gap"]:
            g = fq["longest_gap"]
            plates.append(("САМЫЙ ДЛИННЫЙ ПЕРЕРЫВ", f"{g} {plural(g, 'день', 'дня', 'дней')}"))
        elif n == fq["days"]:
            plates.append(("БЕЗ ПЕРЕРЫВОВ", "каждый день с музыкой"))
        if self.kind == "year":
            y = cal.top() + 7.6 * min(cal.width() / 53, cal.height() / 7.6) + 30 * u
        else:
            y = cal.bottom() + 16 * u
        pw = min(360 * u, (r.width() - 2 * L - 32 * u) / max(1, len(plates)))
        x0 = L if self.kind == "year" else L + 7 * (cell + 6 * u) + 40 * u
        if self.kind != "year":                       # месяц: плашки справа от календаря
            pw = min(420 * u, r.width() - x0 - L)
            for k, (cap, val) in enumerate(plates):
                box = self.plate(p, QRectF(x0, cal.top() + 18 * u + k * 96 * u, pw, 82 * u), 4 + k)
                self.text(p, QRectF(box.left() + 28 * u, box.top() + 10 * u, box.width() - 46 * u, 22 * u), cap,
                          13 * u, CYAN, 4 + k)
                self.text(p, QRectF(box.left() + 24 * u, box.top() + 34 * u, box.width() - 46 * u, 36 * u), val,
                          24 * u, WHITE, 4 + k)
        else:
            for k, (cap, val) in enumerate(plates):
                box = self.plate(p, QRectF(L + k * (pw + 16 * u), y, pw, 82 * u), 4 + k)
                self.text(p, QRectF(box.left() + 28 * u, box.top() + 10 * u, box.width() - 46 * u, 22 * u), cap,
                          13 * u, CYAN, 4 + k)
                self.text(p, QRectF(box.left() + 24 * u, box.top() + 34 * u, box.width() - 46 * u, 36 * u), val,
                          24 * u, WHITE, 4 + k)
        if fq["sessions"]:
            self._since_note(p, r, u)

    def _cell(self, p, rect, s, mx, unknown):
        p.setPen(Qt.PenStyle.NoPen)
        if unknown:
            p.setBrush(QColor(255, 255, 255, 12))
        elif s < 60:
            p.setBrush(QColor(255, 255, 255, 28))
        else:
            t = min(1.0, (s / mx) ** 0.6)
            c = QColor(int(22 + (191 - 22) * t), int(128 + (244 - 128) * t), int(201 + (255 - 201) * t))
            p.setBrush(c)
        p.drawRect(rect)

    def s_card(self, p, r, u):
        h = r.height() - 130 * u
        w = h * 1080 / 1350
        if w > r.width() * 0.46:
            w = r.width() * 0.46
            h = w * 1350 / 1080
        card = QRectF(r.width() * 0.5 - w - 20 * u, (r.height() - h) / 2 + 20 * u, w, h)
        dx, a = self.fx(0)
        p.save()
        p.setOpacity(a)
        p.translate(card.left() + dx, card.top())
        p.scale(w / 1080, h / 1350)
        paint_card(p, QRectF(0, 0, 1080, 1350), self.r, getattr(self.win, "covers", None))
        p.restore()
        x = r.width() * 0.5 + 40 * u
        self.text(p, QRectF(x, card.top() + 20 * u, r.width() - x - 40 * u, 50 * u), "ГЛАВНОЕ", 44 * u, WHITE, 1)
        self.text(p, QRectF(x, card.top() + 74 * u, r.width() - x - 40 * u, 30 * u),
                  "Сохрани карточкой и покажи друзьям.", 20 * u, ICE, 2, bold=False)
        rr = self.r
        facts = []
        if self.kind == "year" and rr.get("best_bucket") and rr["best_bucket"]["sec"] > 0:
            facts.append(("ЛУЧШИЙ МЕСЯЦ", MONTHS_UP[rr["best_bucket"]["d0"].month - 1]))
        bd, bs = rr["best_day"]
        if bs > 0:
            facts.append(("ЛУЧШИЙ ДЕНЬ", f"{bd.day} {weekly.MONTHS[bd.month - 1]} · {weekly.hm(bs)}"))
        if rr.get("streak", 0) >= 2:
            n = rr["streak"]
            facts.append(("СЕРИЯ", f"{n} {plural(n, 'день', 'дня', 'дней')} подряд"))
        tod = rr.get("tod") or []
        if sum(tod) >= 600:
            k = max(range(4), key=lambda i: tod[i])
            facts.append(("ЧАЩЕ ВСЕГО", weekly.TOD[k] + f" · {round(100 * tod[k] / sum(tod))} %"))
        fq = rr["freq"]
        if fq["days"] >= 7:
            facts.append(("ДНЕЙ С МУЗЫКОЙ", f"{fq['days_with']} из {fq['days']}"))
        rm = self._repeat_main()
        if rm:
            facts.append(("НА РЕПИТЕ", f"{rr['ui_names'][rm[0]][0]} · {rm[1]}×"))
        if rr["wave"]["sec"] >= 600:
            facts.append(("МОЯ ВОЛНА", f"{weekly.hm(rr['wave']['sec'])} · {round(100 * rr['wave']['share'])} %"))
        facts.append(("ИСПОЛНИТЕЛЕЙ", str(rr["artists_count"])))
        if rr.get("new_artists"):
            facts.append(("ОТКРЫТИЙ", str(len(rr["new_artists"]))))
        y = card.top() + 130 * u
        fw = r.width() - x - 60 * u
        for k, (cap, val) in enumerate(facts[:7]):
            box = self.plate(p, QRectF(x, y + k * 62 * u, fw, 52 * u), 2 + k, line=CYAN_D)
            self.text(p, QRectF(box.left() + 28 * u, box.top(), 190 * u, box.height()), cap, 14 * u, CYAN, 2 + k)
            self.text(p, QRectF(box.left() + 220 * u, box.top(), box.width() - 250 * u, box.height()), val, 20 * u,
                      WHITE, 2 + k)
        if self.msg:
            self.text(p, QRectF(x, r.height() - 200 * u, r.width() - x - 40 * u, 30 * u), self.msg, 16 * u,
                      CYAN, 0, bold=False)


def cover_pixmap_img(img, side):
    from PySide6.QtGui import QPixmap
    return QPixmap.fromImage(img.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation)).copy(0, 0, side, side)


# ===================================================================== карточка «поделиться» (1080×1350)
def paint_card(p, R, r, covers):
    """Карточка итогов: рисуется в координатах 1080×1350 (масштабируется снаружи)."""
    p.save()
    paint_bg(p, QRect(0, 0, int(R.width()), int(R.height())))
    g = QRadialGradient(QPointF(820, 300), 700)
    g.setColorAt(0, QColor(47, 211, 255, 70))
    g.setColorAt(1, QColor(47, 211, 255, 0))
    p.fillRect(R, g)
    p.setPen(QPen(CYAN, 6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(R.adjusted(3, 3, -3, -3))

    def t(rect, s, size, color=WHITE, bold=True, align=Qt.AlignmentFlag.AlignLeft):
        p.setFont(pfont(size, bold=bold))
        p.setPen(color)
        s = QFontMetrics(p.font()).elidedText(s, Qt.TextElideMode.ElideRight, int(rect.width()))
        p.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, s)

    kind = r["kind"]
    head = QRectF(70, 70, 560, 64)
    gg = QLinearGradient(head.topLeft(), head.topRight())
    gg.setColorAt(0, WHITE)
    gg.setColorAt(1, CYAN)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gg)
    p.drawPolygon(skew_poly(head, 22))
    t(head.adjusted(40, 0, 0, 0), f"ИТОГИ {KIND_UP[kind]}", 36, NAVY)
    t(QRectF(70, 150, 940, 120), period_up(r), 104 if kind == "year" else 70)
    num, word = big_time(r["total"])
    t(QRectF(70, 290, 940, 40), "СЛУШАЛ МУЗЫКУ", 28, CYAN)
    t(QRectF(66, 330, 940, 130), f"{num} {word}", 96)
    sub = f"{r['plays']} включений · {r['distinct']} треков"
    cmp = weekly.compare_text(r)
    t(QRectF(70, 460, 940, 40), sub + (f" · {cmp}" if cmp else ""), 26, ICE, bold=False)
    more = []
    fq = r.get("freq") or {}
    if fq.get("days", 0) >= 7:
        more.append(f"{fq['days_with']} {plural(fq['days_with'], 'день', 'дня', 'дней')} с музыкой")
    rp = (r.get("repeat") or {}).get("chain")
    if rp and rp[1] >= 3:
        more.append(f"на репите — {rp[1]} раз подряд")
    if (r.get("wave") or {}).get("sec", 0) >= 600:
        more.append(f"в волне {round(100 * r['wave']['share'])} %")
    if more:
        t(QRectF(70, 494, 940, 34), " · ".join(more), 22, CYAN, bold=False)
    # исполнитель
    y = 540
    arts = r.get("ui_artists") or []
    if arts:
        a = arts[0]
        side = 200
        cr = QRectF(70, y, side, side)
        img = covers.get_artist(a["name"]) if covers is not None else None
        if img is not None:
            pm = cover_pixmap_img(img, side)
        elif covers is not None:
            pm = cover_pixmap(covers, a["cover"], side, a["name"])
        else:
            pm = None
        if pm is not None:
            path = QPainterPath()
            path.addEllipse(cr)
            p.save()
            p.setClipPath(path)
            p.drawPixmap(cr.toRect(), pm)
            p.restore()
        p.setPen(QPen(CYAN, 5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(cr)
        t(QRectF(310, y + 30, 700, 40), f"ИСПОЛНИТЕЛЬ {KIND_UP[kind]}", 26, CYAN)
        t(QRectF(306, y + 74, 710, 80), a["name"].upper(), 58)
        share = round(100 * a["sec"] / r["total"]) if r["total"] else 0
        t(QRectF(310, y + 150, 700, 40), f"{weekly.hm(a['sec'])} · {share} % музыки", 26, ICE, bold=False)
        y += 250
    # треки
    tr = r.get("ui_tracks") or []
    if tr:
        t(QRectF(70, y, 940, 44), f"ТРЕКИ {KIND_UP[kind]}", 30, CYAN)
        y += 56
        for k, x in enumerate(tr[:5]):
            row = QRectF(70, y + k * 82, 940, 72)
            p.setPen(QPen(CYAN if k == 0 else CYAN_D, 2))
            gr = QLinearGradient(row.topLeft(), row.topRight())
            gr.setColorAt(0, QColor(47, 211, 255, 70 if k == 0 else 35))
            gr.setColorAt(1, QColor(3, 10, 31, 160))
            p.setBrush(gr)
            p.drawPolygon(skew_poly(row, 20))
            t(QRectF(row.left() + 30, row.top(), 50, row.height()), str(k + 1), 40, CYAN if k == 0 else ICE)
            if covers is not None and x.get("cover"):
                cp = QRectF(row.left() + 86, row.top() + 8, 56, 56)
                p.drawPixmap(cp.toRect(), cover_pixmap(covers, x["cover"], 56, x["title"]))
            t(QRectF(row.left() + 160, row.top() + 4, 560, 36), x["title"], 28)
            t(QRectF(row.left() + 160, row.top() + 38, 560, 28), x["artist"], 20, ICE, bold=False)
            t(QRectF(row.right() - 230, row.top(), 200, row.height()),
              f"{x['plays']} {weekly.plays_word(x['plays'])}", 24, WHITE, align=Qt.AlignmentFlag.AlignRight)
        y += 82 * min(5, len(tr))
    t(QRectF(70, 1350 - 80, 940, 40), "MP3 ПЛЕЕР", 24, DIM)
    p.restore()
