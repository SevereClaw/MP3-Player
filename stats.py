# -*- coding: utf-8 -*-
"""Статистика прослушивания: сколько слушал каждый трек и каждый день."""
import datetime as _dt
import json
import os
import time

DAY_NAMES = ["ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС"]


def fmt_dur(sec):
    sec = int(sec)
    h, m = sec // 3600, (sec % 3600) // 60
    if h:
        return f"{h}Ч {m:02d}М"
    if m:
        return f"{m}М"
    return f"{sec}С"


class Stats:
    def __init__(self, path):
        self.path = path
        self.data = {"tracks": {}, "days": {}, "daily": {}, "since": _dt.date.today().isoformat()}
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                self.data.update(d)
        except Exception:
            pass
        self.dirty = False
        self._saved_at = time.monotonic()
        self._repair_daily()
        self._init_monthly()

    def _repair_daily(self):
        """Сборки 11–14 теряли время трека за день (округляли каждый кусочек до 0,1 с).
        Восстанавливаем примерно: включения × средняя длительность прослушивания трека."""
        if self.data.get("daily_fix") == 1:
            return
        tracks = self.data.get("tracks") or {}
        for day, items in (self.data.get("daily") or {}).items():
            for path, d in items.items():
                t = tracks.get(path) or {}
                plays = max(1, int(t.get("plays") or 0))
                avg = float(t.get("sec") or 0.0) / plays
                est = int(d.get("p", 0)) * avg
                if est > float(d.get("s", 0.0)):
                    d["s"] = est
        self.data["daily_fix"] = 1
        self.dirty = True

    def _init_monthly(self):
        """Помесячный архив (что слушал за месяц) — для итогов месяца и года: потрековые «daily»
        живут только 10 недель. Первый раз собираем его из того, что ещё есть в «daily»;
        всё, что слушал раньше, остаётся только в общих суммах — см. early()."""
        if not self.data.get("extra_since"):          # с этого дня — репит, волна и включения музыки
            self.data["extra_since"] = _dt.date.today().isoformat()
            self.dirty = True
        if isinstance(self.data.get("monthly"), dict) and self.data.get("monthly_since"):
            if self.data.get("monthly_v", 1) < 2:     # рекорд «раз за день» — из того, что есть в daily
                for day, items in (self.data.get("daily") or {}).items():
                    for path, d in items.items():
                        m = self._monthly(day, path)
                        m["md"] = max(int(m.get("md", 0)), int(d.get("p", 0)))
                self.data["monthly_v"] = 2
                self.dirty = True
            return
        monthly = {}
        daily = self.data.get("daily") or {}
        for day, items in daily.items():
            mo = monthly.setdefault(day[:7], {})
            for path, d in items.items():
                m = mo.setdefault(path, {})
                if d.get("s"):
                    m["s"] = m.get("s", 0.0) + float(d["s"])
                if d.get("p"):
                    m["p"] = m.get("p", 0) + int(d["p"])
                    m["md"] = max(int(m.get("md", 0)), int(d["p"]))   # больше всего раз за один день
        self.data["monthly"] = monthly
        self.data["monthly_v"] = 2
        self.data["monthly_since"] = min(daily) if daily else _dt.date.today().isoformat()
        self.dirty = True

    def _monthly(self, day, track):
        return self.data.setdefault("monthly", {}).setdefault(day[:7], {}).setdefault(track, {})

    # ------------------------------------------------------------ запись
    def add_time(self, track, sec, title="", artist="", today=None, hour=None, wave=False):
        if not track or sec <= 0:
            return
        t = self.data["tracks"].setdefault(track, {"sec": 0.0, "plays": 0})
        t["sec"] = t.get("sec", 0.0) + sec
        # когда слушал: ночь / утро / день / вечер — «Моя волна» утром ставит одно, ночью другое
        hp = t.get("hp")
        if not isinstance(hp, list) or len(hp) != 4:
            hp = t["hp"] = [0.0, 0.0, 0.0, 0.0]
        hp[(_dt.datetime.now().hour if hour is None else int(hour)) % 24 // 6] += sec
        if not self.data.get("hp_since"):
            self.data["hp_since"] = (today or _dt.date.today()).isoformat()
        if title:
            t["title"] = title
        if artist:
            t["artist"] = artist
        day = (today or _dt.date.today()).isoformat()
        self.data["days"][day] = self.data["days"].get(day, 0.0) + sec
        d = self._daily(day, track)                  # для итогов недели: что слушал в этот день
        d["s"] = d.get("s", 0.0) + sec               # без округления: кусочки по 0,02 с иначе теряются
        m = self._monthly(day, track)                # для итогов месяца и года
        m["s"] = m.get("s", 0.0) + sec
        if wave:                                     # играло в «Моей волне»
            d["ws"] = d.get("ws", 0.0) + sec
            m["ws"] = m.get("ws", 0.0) + sec
        self.dirty = True

    def touch(self, now=None, hour=None, gap=1800):
        """Музыка играет. Если перед этим полчаса тишины — это новое «включение музыки» (для итогов: как часто
        и в котором часу включаешь)."""
        now = time.time() if now is None else now
        if now - float(self.data.get("last_play_at") or 0) > gap:
            dt_ = _dt.datetime.fromtimestamp(now)
            ss = self.data.setdefault("sess", {}).setdefault(dt_.date().isoformat(), {"n": 0, "h": {}})
            ss["n"] += 1
            h = str(dt_.hour if hour is None else hour)
            ss["h"][h] = ss["h"].get(h, 0) + 1
            self.dirty = True
        self.data["last_play_at"] = now
    def _daily(self, day, track):
        return self.data.setdefault("daily", {}).setdefault(day, {}).setdefault(track, {})

    def add_play(self, track, wave=False, today=None):
        if track:
            day = (today or _dt.date.today()).isoformat()
            t = self.data["tracks"].setdefault(track, {"sec": 0.0, "plays": 0})
            first = int(t.get("plays", 0)) == 0
            t["plays"] = t.get("plays", 0) + 1
            t["last"] = day                                 # для «Давно не слушал»
            d = self._daily(day, track)
            d["p"] = d.get("p", 0) + 1
            m = self._monthly(day, track)
            m["p"] = m.get("p", 0) + 1
            m["md"] = max(int(m.get("md", 0)), d["p"])     # больше всего раз за один день
            # репит: тот же трек сразу ещё раз (повтор трека, «назад» в начало, включил снова)
            chain = int(self.data.get("chain") or 0) + 1 if self.data.get("last_play") == track else 1
            self.data["last_play"], self.data["chain"] = track, chain
            if chain >= 2:
                for x in (d, m):
                    x["r"] = x.get("r", 0) + 1
                    x["rc"] = max(int(x.get("rc", 0)), chain)
                t["r"] = t.get("r", 0) + 1
            if wave:
                for x in (d, m):
                    x["wp"] = x.get("wp", 0) + 1
                    if first:                               # волна нашла трек, который ни разу не играл
                        x["wn"] = 1
                if first:
                    t["wf"] = 1                             # «твоя находка из волны» — для самой волны
            if t.get("sk"):                                 # дослушал — прошлые перелистывания понемногу прощаются
                t["sk"] = max(0.0, round(float(t["sk"]) - 1.0, 1)) or None
                if t["sk"] is None:
                    t.pop("sk")
            self.dirty = True

    def skip(self, track):
        """Перелистнул трек в первые секунды (где угодно, не только в волне) — волна будет давать его реже."""
        if track:
            t = self.data["tracks"].setdefault(track, {"sec": 0.0, "plays": 0})
            t["sk"] = min(6.0, round(float(t.get("sk") or 0) + 1.0, 1))
            self.dirty = True

    def save(self, min_gap=0.0):
        """min_gap — не переписывать файл чаще, чем раз в столько секунд: он бывает в несколько мегабайт."""
        if not self.dirty or time.monotonic() - self._saved_at < min_gap:
            return
        # «days» (одно число на день) не обрезаем: это итоги года и графики «по месяцам».
        daily = self.data.get("daily") or {}
        for k in sorted(daily)[:-70]:            # потреково — последние 10 недель
            daily.pop(k, None)
        for items in daily.values():             # в файл — с точностью до 0,1 с
            for d in items.values():
                if "s" in d:
                    d["s"] = round(d["s"], 1)
        for items in (self.data.get("monthly") or {}).values():
            for d in items.values():
                if "s" in d:
                    d["s"] = round(d["s"], 1)
                if "ws" in d:
                    d["ws"] = round(d["ws"], 1)
        for items in daily.values():
            for d in items.values():
                if "ws" in d:
                    d["ws"] = round(d["ws"], 1)
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
            self.dirty = False
            self._saved_at = time.monotonic()
        except Exception as e:
            print("stats save:", e)

    # ------------------------------------------------------------ итоги
    def week(self, today=None):
        """[(подпись дня, секунды, это сегодня?)] за последние 7 дней."""
        today = today or _dt.date.today()
        out = []
        for i in range(6, -1, -1):
            d = today - _dt.timedelta(days=i)
            out.append((DAY_NAMES[d.weekday()], self.data["days"].get(d.isoformat(), 0.0), i == 0))
        return out

    def week_total(self, today=None):
        return sum(s for _, s, _ in self.week(today))

    def _name(self, path, t):
        title = t.get("title") or os.path.splitext(os.path.basename(path))[0]
        return title

    def top_tracks(self, n=6):
        items = sorted(self.data["tracks"].items(),
                       key=lambda kv: (kv[1].get("plays", 0), kv[1].get("sec", 0)), reverse=True)
        return [(self._name(p, t), t.get("artist", ""), t.get("plays", 0), t.get("sec", 0.0))
                for p, t in items[:n] if t.get("sec", 0) > 0]

    def top_artists(self, n=3):
        agg = {}
        for p, t in self.data["tracks"].items():
            a = t.get("artist") or ""
            if not a:
                stem = os.path.splitext(os.path.basename(p))[0]
                a = stem.split(" - ", 1)[0].strip() if " - " in stem else ""
            if a:
                s = agg.setdefault(a, [0, 0.0])
                s[0] += t.get("plays", 0)
                s[1] += t.get("sec", 0.0)
        items = sorted(agg.items(), key=lambda kv: (kv[1][1], kv[1][0]), reverse=True)
        return [(a, v[0], v[1]) for a, v in items[:n]]

    def totals(self, today=None):
        today = today or _dt.date.today()
        tr = self.data["tracks"]
        return {
            "all_sec": sum(t.get("sec", 0.0) for t in tr.values()),
            "plays": sum(t.get("plays", 0) for t in tr.values()),
            "tracks": sum(1 for t in tr.values() if t.get("plays", 0) > 0),
            "today": self.data["days"].get(today.isoformat(), 0.0),
            "since": self.data.get("since", ""),
        }


# ================================================================ выборки за период (без Qt — и для weekly.py)
def _iso(d):
    return d.isoformat() if hasattr(d, "isoformat") else str(d)


def early(data):
    """То, что слушал до помесячного архива: {путь: [сек, включений]} и с какого дня архив.
    Это разница между общими суммами трека и суммой его месяцев."""
    since_m = data.get("monthly_since") or ""
    sums = {}
    for items in (data.get("monthly") or {}).values():
        for path, m in items.items():
            v = sums.setdefault(path, [0.0, 0])
            v[0] += float(m.get("s", 0.0))
            v[1] += int(m.get("p", 0))
    out = {}
    for path, t in (data.get("tracks") or {}).items():
        a = sums.get(path, [0.0, 0])
        s_ = float(t.get("sec", 0.0)) - a[0]
        p_ = int(t.get("plays", 0)) - a[1]
        if s_ > 1 or p_ > 0:
            out[path] = [max(0.0, s_), max(0, p_)]
    return out, since_m


def known_from(data):
    """С какого дня статистика известна по дням (раньше — только общие суммы)."""
    cands = [min(data["days"])] if data.get("days") else []
    if data.get("monthly_since"):
        cands.append(data["monthly_since"])
    return _dt.date.fromisoformat(min(cands)) if cands else _dt.date.today()


def period_tracks(data, d0, d1):
    """{путь: [сек, включений]} за дни d0..d1 включительно.
    Дни, для которых ещё есть потрековые «daily», — из них; целые месяцы раньше — из «monthly»;
    а если период целиком накрывает время до архива (статистика началась в этом году) — и оно."""
    daily = data.get("daily") or {}
    monthly = data.get("monthly") or {}
    per = {}

    def add(path, s_, p_):
        v = per.setdefault(path, [0.0, 0])
        v[0] += s_
        v[1] += p_
    daily_from = min(daily) if daily else "9999"
    d = d0
    while d <= d1:
        for path, x in (daily.get(d.isoformat()) or {}).items():
            add(path, float(x.get("s", 0.0)), int(x.get("p", 0)))
        d += _dt.timedelta(days=1)
    # месяцы, куда «daily» уже не достаёт: месяц минус его дни, которые ещё есть в «daily»
    m = d0.replace(day=1)
    while m <= d1:
        nxt = (m.replace(day=28) + _dt.timedelta(days=4)).replace(day=1)
        m_end = nxt - _dt.timedelta(days=1)
        key = m.isoformat()[:7]
        if m >= d0 and m_end <= d1 and key in monthly and m.isoformat() < daily_from:
            covered = {}
            dd = m
            while dd <= m_end:
                for path, x in (daily.get(dd.isoformat()) or {}).items():
                    c = covered.setdefault(path, [0.0, 0])
                    c[0] += float(x.get("s", 0.0))
                    c[1] += int(x.get("p", 0))
                dd += _dt.timedelta(days=1)
            for path, x in monthly[key].items():
                c = covered.get(path, [0.0, 0])
                s_ = float(x.get("s", 0.0)) - c[0]
                p_ = int(x.get("p", 0)) - c[1]
                if s_ > 0.5 or p_ > 0:
                    add(path, max(0.0, s_), max(0, p_))
        m = nxt
    since = data.get("since") or ""
    since_m = data.get("monthly_since") or ""
    if since and since_m and since < since_m and d0.isoformat() <= since and d1.isoformat() >= since_m:
        for path, (s_, p_) in early(data)[0].items():
            add(path, s_, p_)
    return per


def day_seconds(data, d0, d1):
    """[(дата, секунды)] по дням."""
    days = data.get("days") or {}
    out, d = [], d0
    while d <= d1:
        out.append((d, float(days.get(d.isoformat(), 0.0))))
        d += _dt.timedelta(days=1)
    return out


EXTRA = ("r", "rc", "ws", "wp", "wn", "md")       # репит, рекорд подряд, волна: сек / включений / новых, рекорд за день


def period_extra(data, d0, d1):
    """{путь: {r, rc, ws, wp, wn, md}} за d0..d1. Целые месяцы — из «monthly», иначе по дням из «daily»
    (там md — сколько раз за день). rc и md — максимум, остальное — сумма."""
    out = {}

    def add(path, x, md=None):
        v = out.setdefault(path, {})
        for k in ("r", "ws", "wp", "wn"):
            if x.get(k):
                v[k] = v.get(k, 0) + x[k]
        for k, val in (("rc", x.get("rc")), ("md", x.get("md") if md is None else md)):
            if val:
                v[k] = max(v.get(k, 0), val)
    nxt = (d1.replace(day=28) + _dt.timedelta(days=4)).replace(day=1)
    if d0.day == 1 and d1 == nxt - _dt.timedelta(days=1):
        monthly = data.get("monthly") or {}
        m = d0
        while m <= d1:
            for path, x in (monthly.get(m.isoformat()[:7]) or {}).items():
                add(path, x)
            m = (m.replace(day=28) + _dt.timedelta(days=4)).replace(day=1)
    else:
        daily = data.get("daily") or {}
        d = d0
        while d <= d1:
            for path, x in (daily.get(d.isoformat()) or {}).items():
                add(path, x, md=int(x.get("p", 0)))
            d += _dt.timedelta(days=1)
    return out


def sessions(data, d0, d1):
    """(сколько раз включал музыку, {час: раз}, дней с записью включений) за d0..d1."""
    ss = data.get("sess") or {}
    n, hours, known = 0, {}, 0
    d = d0
    while d <= d1:
        x = ss.get(d.isoformat())
        if x:
            n += int(x.get("n", 0))
            for h, c in (x.get("h") or {}).items():
                hours[int(h)] = hours.get(int(h), 0) + int(c)
        d += _dt.timedelta(days=1)
    since = data.get("extra_since") or ""
    if since:
        a = max(d0, _dt.date.fromisoformat(since))
        b = min(d1, _dt.date.today())
        known = max(0, (b - a).days + 1)
    return n, hours, known
