# -*- coding: utf-8 -*-
"""Окно «Итоги»: что присылать (неделя, месяц, год), куда (уведомление, Discord) и когда.
В стиле медиатеки (P3R): тёмно-синий фон, скошенные плашки, переключатели."""
from PySide6.QtCore import Qt, QTime
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit, QComboBox,
                               QTimeEdit, QWidget, QFrame, QPushButton)

import weekly
from library_ui import P3Toggle, P3Action, bg_pixmap, NAVY, CYAN, CYAN_D, WHITE, DIM, FONT

HELP = (
    "<ol style='margin-left:-22px; margin-top:2px'>"
    "<li>Открой <a style='color:#2fd3ff' href='https://discord.com/developers/applications'>"
    "discord.com/developers/applications</a> → «New Application» (или своё приложение от Music → Discord).</li>"
    "<li>Слева <b>Bot</b> → <b>Reset Token</b> → скопируй токен и вставь сюда.</li>"
    "<li>Слева <b>OAuth2</b> → URL Generator → отметь <b>bot</b> → открой ссылку внизу и добавь бота "
    "на любой свой сервер (можно создать пустой). Без общего сервера бот не сможет написать.</li>"
    "<li>Твой ID: Discord → Настройки → Расширенные → включи <b>Режим разработчика</b>, "
    "потом правый клик по своему нику → <b>Копировать ID</b>.</li></ol>"
)

KINDS = (("week", "ИТОГИ НЕДЕЛИ", "топ треков и время по дням"),
         ("month", "ИТОГИ МЕСЯЦА", "1-го числа — за прошлый месяц"),
         ("year", "ИТОГИ ГОДА", "31 декабря — исполнитель года, топы, лучший месяц, серия"))


def _style():
    c, w, d = CYAN.name(), WHITE.name(), DIM.name()
    return f"""
        QDialog {{ background:{NAVY.name()}; }}
        QWidget {{ color:{w}; font-family:'{FONT}'; }}
        #h1 {{ font-size:32px; font-weight:900; font-style:italic; }}
        #sub {{ font-size:13px; font-style:italic; color:{d}; }}
        #sec {{ font-size:17px; font-weight:900; font-style:italic; color:{c}; letter-spacing:1px; }}
        #stitle {{ font-size:15px; font-weight:bold; font-style:italic; }}
        #shint {{ font-size:12px; font-style:italic; color:{d}; }}
        #help {{ font-size:12px; color:#c9dcf5; }}
        #status {{ font-size:13px; font-weight:bold; font-style:italic; color:{c}; }}
        #last {{ font-size:12px; font-style:italic; color:{d}; }}
        #box {{ background:rgba(3,10,31,150); border:1px solid {CYAN_D.name()}; }}
        #lbl {{ font-size:13px; font-weight:bold; font-style:italic; color:{d}; }}
        QLineEdit, QComboBox, QTimeEdit {{ background:#0e2350; border:2px solid {CYAN_D.name()}; border-radius:0;
                     padding:3px 9px; min-height:26px; font-size:14px; font-style:italic; color:{w};
                     selection-background-color:{c}; selection-color:{NAVY.name()}; }}
        QLineEdit:focus, QComboBox:focus, QTimeEdit:focus {{ border-color:{c}; }}
        QLineEdit:disabled, QComboBox:disabled, QTimeEdit:disabled {{ color:{d}; border-color:#1b3570; }}
        QComboBox::drop-down {{ border:none; width:22px; }}
        QComboBox QAbstractItemView {{ background:#0b1d45; color:{w}; border:1px solid {c};
                     selection-background-color:{c}; selection-color:{NAVY.name()}; outline:0; }}
        QTimeEdit::up-button, QTimeEdit::down-button {{ width:0; border:none; }}
        #eye, #fold {{ background:transparent; border:none; color:{c}; font-size:13px; font-weight:bold;
                       font-style:italic; padding:2px 4px; text-align:left; }}
        #eye:hover, #fold:hover {{ color:{w}; }}
    """


class WeeklyDialog(QDialog):
    def __init__(self, cfg, on_save, on_test, on_show=None, anchor_fn=None):
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Итоги — MP3 Плеер")
        self.on_save, self.on_test, self.on_show = on_save, on_test, on_show
        self.anchor_fn = anchor_fn
        self.setStyleSheet(_style())
        w = cfg.get("weekly") or {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 20, 26, 18)
        lay.setSpacing(6)

        h = QLabel("ИТОГИ")
        h.setObjectName("h1")
        lay.addWidget(h)
        sub = QLabel("Что ты слушал — за неделю, месяц и год. Плеер сам посчитает и пришлёт, "
                     "а посмотреть слайдами можно в любой момент.")
        sub.setObjectName("sub")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        # ---------------- что присылать
        self._section(lay, "ЧТО ПРИСЫЛАТЬ")
        self.kind_sw = {}
        for kind, title, hint in KINDS:
            row = self._row(lay, title, hint)
            if kind == "week":
                self.day = QComboBox()
                self.day.addItems(weekly.DAYS)
                self.day.setCurrentIndex(int(w.get("day", 6)))
                self.day.setFixedWidth(150)
                row.addWidget(self.day)
            if on_show is not None:
                b = P3Action("▶ СМОТРЕТЬ")
                b.setToolTip("Показать итоги слайдами в медиатеке")
                b.clicked.connect(lambda _=False, k=kind: self.on_show(k))
                row.addWidget(b)
            sw = P3Toggle()
            sw.set_on(bool(w.get(kind, True)))
            sw.toggled.connect(lambda s=sw: (s.set_on(not s.on), self._sync()))
            row.addWidget(sw)
            self.kind_sw[kind] = sw
        row = self._row(lay, "ВО СКОЛЬКО", "одно время для всех итогов")
        hh, mm = (w.get("time") or "20:00").split(":")
        self.time = QTimeEdit(QTime(int(hh), int(mm)))
        self.time.setDisplayFormat("HH:mm")
        self.time.setFixedWidth(90)
        row.addWidget(self.time)

        # ---------------- куда
        self._section(lay, "КУДА")
        row = self._row(lay, "УВЕДОМЛЕНИЕ WINDOWS", "клик по уведомлению — открыть итоги слайдами")
        self.sw_toast = P3Toggle()
        self.sw_toast.set_on(bool(w.get("toast", True)))
        self.sw_toast.toggled.connect(lambda: (self.sw_toast.set_on(not self.sw_toast.on), self._sync()))
        row.addWidget(self.sw_toast)
        row = self._row(lay, "DISCORD", "бот пришлёт карточку тебе в личку")
        self.sw_dc = P3Toggle()
        self.sw_dc.set_on(bool(w.get("discord")))
        self.sw_dc.toggled.connect(lambda: (self.sw_dc.set_on(not self.sw_dc.on), self._sync()))
        row.addWidget(self.sw_dc)

        # ---------------- Discord: токен и ID
        self.dc_box = QFrame()
        self.dc_box.setObjectName("box")
        bl = QVBoxLayout(self.dc_box)
        bl.setContentsMargins(16, 12, 16, 12)
        bl.setSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        lb = QLabel("ТОКЕН БОТА")
        lb.setObjectName("lbl")
        self.token = QLineEdit(weekly.unprotect(w.get("token", "")))
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("вставь токен из Discord Developer Portal")
        self.eye = QPushButton("ПОКАЗАТЬ")
        self.eye.setObjectName("eye")
        self.eye.setCursor(Qt.CursorShape.PointingHandCursor)
        self.eye.clicked.connect(self._toggle_eye)
        grid.addWidget(lb, 0, 0)
        grid.addWidget(self.token, 0, 1)
        grid.addWidget(self.eye, 0, 2)
        lb = QLabel("ТВОЙ ID")
        lb.setObjectName("lbl")
        self.user = QLineEdit(str(w.get("user", "")))
        self.user.setPlaceholderText("например 123456789012345678")
        grid.addWidget(lb, 1, 0)
        grid.addWidget(self.user, 1, 1, 1, 2)
        grid.setColumnStretch(1, 1)
        bl.addLayout(grid)
        self.fold = QPushButton()
        self.fold.setObjectName("fold")
        self.fold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fold.clicked.connect(lambda: self._set_help(not self.help.isVisible()))
        bl.addWidget(self.fold)
        self.help = QLabel(HELP)
        self.help.setObjectName("help")
        self.help.setWordWrap(True)
        self.help.setOpenExternalLinks(True)
        self.help.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(self.help)
        note = QLabel("Токен хранится зашифрованным (средствами Windows) и уходит только в Discord.")
        note.setObjectName("shint")
        note.setWordWrap(True)
        bl.addWidget(note)
        lay.addWidget(self.dc_box)
        self._set_help(not self.token.text().strip() or not self.user.text().strip())
        self.user.textChanged.connect(lambda: self._sync())
        self.token.textChanged.connect(lambda: self._sync())

        # ---------------- прислать сейчас
        self._section(lay, "ПРИСЛАТЬ СЕЙЧАС")
        tr = QHBoxLayout()
        tr.setSpacing(6)
        self.test_btns = []
        for kind, name in (("week", "НЕДЕЛЮ"), ("month", "МЕСЯЦ"), ("year", "ГОД")):
            b = P3Action(name)
            b.clicked.connect(lambda _=False, k=kind: self.test(k))
            tr.addWidget(b)
            self.test_btns.append(b)
        tr.addStretch(1)
        lay.addLayout(tr)
        self.msg = QLabel("Если компьютер в это время выключен — пришлю, как только включишь.")
        self.msg.setObjectName("shint")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        if w.get("last_result"):
            last = QLabel("Последний раз: " + w["last_result"])
            last.setObjectName("last")
            last.setWordWrap(True)
            lay.addWidget(last)

        lay.addSpacing(8)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = P3Action("ОТМЕНА")
        cancel.clicked.connect(self.reject)
        save = P3Action("СОХРАНИТЬ")
        save.setChecked(True)
        save.setCheckable(True)
        save.clicked.connect(lambda: (save.setChecked(True), self.save()))
        row.addWidget(cancel)
        row.addWidget(save)
        lay.addLayout(row)
        self._sync()
        self.setFixedWidth(640)

    # ---------------------------------------------------------------- вёрстка
    def _section(self, lay, title):
        lay.addSpacing(10)
        lb = QLabel(title)
        lb.setObjectName("sec")
        lay.addWidget(lb)
        line = QFrame()
        line.setFixedHeight(2)
        line.setStyleSheet(f"background:qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {CYAN.name()}, "
                           f"stop:0.6 rgba(47,211,255,40), stop:1 transparent);")
        lay.addWidget(line)

    def _row(self, lay, title, hint=""):
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(4, 3, 0, 3)
        hl.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel(title)
        t.setObjectName("stitle")
        col.addWidget(t)
        if hint:
            hh = QLabel(hint)
            hh.setObjectName("shint")
            col.addWidget(hh)
        hl.addLayout(col, 1)
        lay.addWidget(row)
        return hl

    def paintEvent(self, e):
        p = QPainter(self)
        p.drawPixmap(e.rect(), bg_pixmap(self.width(), self.height()), e.rect())
        p.end()

    def _toggle_eye(self):
        hidden = self.token.echoMode() == QLineEdit.EchoMode.Password
        self.token.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self.eye.setText("СКРЫТЬ" if hidden else "ПОКАЗАТЬ")

    def _set_help(self, on):
        self.help.setVisible(on)
        self._fit()
        self.fold.setText(("▾" if on else "▸") + "  КАК ЗАВЕСТИ БОТА (один раз, 3 минуты)")
        self.adjustSize()

    def _fit(self):
        """Перенос строк в длинных подписях: высота — по настоящей ширине, иначе текст наползает."""
        if not hasattr(self, "msg"):
            return
        if self.help.isVisible():
            self.layout().activate()
            wd = self.help.width() if self.help.width() > 100 else 640 - 2 * 26 - 36
            self.help.setFixedHeight(self.help.heightForWidth(wd) + 4)
        self.adjustSize()

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_fitting", False):
            return
        self._fitting = True
        try:
            for lb in (self.help,):
                if lb.isVisible() and lb.width() > 100:
                    h = lb.heightForWidth(lb.width()) + 4
                    if h != lb.height():
                        lb.setFixedHeight(h)
        finally:
            self._fitting = False

    def _sync(self):
        dc = self.sw_dc.on
        self.dc_box.setVisible(dc)
        self.day.setEnabled(self.kind_sw["week"].on)
        any_where = dc or self.sw_toast.on
        for b in self.test_btns:
            b.setEnabled(any_where)
        if not any_where:
            self.msg.setText("Сейчас итоги никуда не приходят — включи уведомление или Discord. "
                             "Смотреть слайдами можно и так.")
        elif dc and not self._discord_ok():
            self.msg.setText("Для Discord нужны токен бота и твой ID (только цифры).")
        else:
            self.msg.setText("Если компьютер в это время выключен — пришлю, как только включишь.")
        self._fit()

    def _discord_ok(self):
        return bool(self.token.text().strip()) and self.user.text().strip().isdigit()

    # ---------------------------------------------------------------- значения
    def values(self):
        t = self.time.time()
        v = {"discord": self.sw_dc.on, "toast": self.sw_toast.on,
             "token": weekly.protect(self.token.text().strip()) if self.token.text().strip() else "",
             "user": self.user.text().strip(), "day": self.day.currentIndex(),
             "time": f"{t.hour():02d}:{t.minute():02d}"}
        for kind, sw in self.kind_sw.items():
            v[kind] = sw.on
        return v

    def save(self):
        v = self.values()
        if v["discord"] and not self._discord_ok():
            self.msg.setText("Для Discord нужны токен бота и твой ID (только цифры).")
            self._set_help(True)
            return
        self.on_save(v)
        self.accept()

    def test(self, kind):
        v = self.values()
        if v["discord"] and not self._discord_ok():
            self.msg.setText("Для Discord нужны токен бота и твой ID (только цифры).")
            return
        self.msg.setText("Отправляю…")
        self.on_test(v, kind, self.show_result)

    def show_result(self, ok, text):
        try:
            self.msg.setText(("✓ " if ok else "✗ ") + text)
            self._fit()
        except RuntimeError:
            pass
