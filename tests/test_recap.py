# -*- coding: utf-8 -*-
"""Итоги недели / месяца / года: помесячный архив статистики, подсчёт и карточка Discord."""
import datetime as dt
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stats  # noqa: E402
import weekly  # noqa: E402

TODAY = dt.date.today()
fails = []


def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


def make(since, daily_days=70, days_days=120):
    """Файл статистики «как у старой сборки»: дни за 120 дней, потреково — за 70, общие суммы больше."""
    tracks = {}
    daily = {}
    days = {}
    paths = [f"C:\\Music\\Artist{i % 4} - Song{i}.mp3" for i in range(12)]
    for k in range(days_days):
        d = (TODAY - dt.timedelta(days=k)).isoformat()
        days[d] = 1800.0
    for k in range(daily_days):
        d = (TODAY - dt.timedelta(days=k)).isoformat()
        daily[d] = {}
        for j, p in enumerate(paths[:6]):
            daily[d][p] = {"s": 300.0, "p": 1}
    for j, p in enumerate(paths):
        s = sum(daily[d].get(p, {}).get("s", 0) for d in daily)
        pl = sum(daily[d].get(p, {}).get("p", 0) for d in daily)
        tracks[p] = {"sec": s + 5000.0 * (j + 1), "plays": pl + 10, "artist": f"Artist{j % 4}", "title": f"Song{j}",
                     "hp": [1, 2, 3, 10]}
    return {"tracks": tracks, "days": days, "daily": daily, "since": since, "daily_fix": 1}


def load(data):
    f = os.path.join(tempfile.mkdtemp(), "stats.json")
    with open(f, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    return stats.Stats(f)


# 1. архив собирается из «daily», остальное — «до архива»
data = make(since=TODAY.replace(month=1, day=1).isoformat())
st = load(data)
d = st.data
check(isinstance(d.get("monthly"), dict) and d["monthly"], "помесячный архив создан")
check(d["monthly_since"] == min(d["daily"]), "архив — с первого дня в daily")
early, _ = stats.early(d)
p0 = next(iter(d["tracks"]))
check(abs(early[p0][0] - 5000.0) < 1 and early[p0][1] == 10, "до архива: разница общих сумм и архива")

# 2. запись идёт и в архив; save() не обрезает дни
before = len(d["days"])
st.add_time("C:\\Music\\New - Track.mp3", 120.0, "Track", "New")
st.add_play("C:\\Music\\New - Track.mp3")
m = d["monthly"][TODAY.isoformat()[:7]]["C:\\Music\\New - Track.mp3"]
check(m.get("s") == 120.0 and m.get("p") == 1, "новое прослушивание попало в архив месяца")
d["days"]["2020-01-01"] = 60.0
st.save()
check("2020-01-01" in d["days"] and len(d["days"]) >= before, "дни больше не обрезаются при сохранении")

# 3. итоги года: статистика началась в этом году — всё до архива тоже в году
if TODAY.month > 3:
    r = weekly.year_report(d, TODAY.year)
    tot_tracks = sum(t["sec"] for t in d["tracks"].values())
    check(abs(sum(v[0] for v in r["per"].values()) - tot_tracks) < 5, "год = все прослушивания (с начала статистики)")
    check(r["full_from"] is None, "весь год учтён — без отметки «считаю с»")
    check(r["top_artists"][0][0] == "Artist3", "исполнитель года — у кого больше всего времени")
    check(len(r["buckets"]) == 12, "12 месяцев на графике")

# 4. статистика с прошлого года: в год не попадает то, что было до архива
data2 = make(since=(TODAY.replace(month=1, day=1) - dt.timedelta(days=200)).isoformat())
st2 = load(data2)
r2 = weekly.year_report(st2.data, TODAY.year)
arch = sum(float(x.get("s", 0)) for mo, items in st2.data["monthly"].items() if mo.startswith(str(TODAY.year))
           for x in items.values())
check(abs(sum(v[0] for v in r2["per"].values()) - arch) < 5, "год без старого остатка = архив за год")
check(r2["full_from"] == stats.known_from(st2.data), "отметка: подробно — с начала архива")
check(r2["prev_total"] is None, "прошлый год неизвестен — сравнения нет")

# 5. месяц и неделя
rm = weekly.month_report(d, TODAY)
check(rm["kind"] == "month" and rm["start"].day == 1 and 4 <= len(rm["buckets"]) <= 6, "месяц: недели на графике")
rw = weekly.week_report(d, TODAY)
check(len(rw["days"]) == 7 and rw["total"] > 0, "неделя: 7 дней")
check(rw["prev_total"] is not None, "неделя: есть сравнение с прошлой")
check(abs(rw["total"] - 7 * 1800) < 1 or rw["total"] >= 7 * 1800, "неделя: время из «days»")

# 6. карточка Discord в лимитах (поле ≤ 1024, всё ≤ 6000)
for rr in (rw, rm, weekly.year_report(d, TODAY.year)):
    e = weekly.build_embed(rr, None)
    tot = len(e["title"]) + len(e.get("description", "")) + sum(len(f["name"]) + len(f["value"])
                                                                for f in e.get("fields", []))
    check(all(len(f["value"]) <= 1024 for f in e.get("fields", [])) and tot <= 6000,
          f"карточка «{e['title']}» в лимитах Discord ({tot} симв.)")
    check(weekly.short_text(rr), "текст уведомления " + rr["kind"])

# 7. расписание
now = dt.datetime(2026, 12, 18, 12, 0)
check(weekly.last_due_month(now, 20, 0) == dt.datetime(2026, 12, 1, 20, 0), "месяц: 1-го числа")
check(weekly.last_due_month(dt.datetime(2026, 12, 1, 10, 0), 20, 0) == dt.datetime(2026, 11, 1, 20, 0),
      "месяц: 1-го, но ещё рано — прошлое 1-е")
check(weekly.last_due_year(now, 20, 0) == dt.datetime(2025, 12, 31, 20, 0), "год: до 31 декабря — прошлый")
check(weekly.last_due_year(dt.datetime(2026, 12, 31, 21, 0), 20, 0) == dt.datetime(2026, 12, 31, 20, 0),
      "год: 31 декабря вечером")
t, anchor = weekly.due("month", now, {"time": "20:00"})
check(anchor == dt.date(2026, 11, 30), "итоги месяца 1 декабря — за ноябрь")
check(weekly.period(weekly.month_report(d, dt.date(2026, 11, 5))) == "ноябрь 2026", "подпись месяца")

# 8. старый файл без «since»: не падает
data3 = make(since="")
data3.pop("since")
st3 = load(data3)
weekly.year_report(st3.data, TODAY.year)
check(True, "файл без since читается")

# 9. репит, волна, включения музыки (пишутся с обновления)
st9 = load(make(since=TODAY.replace(day=1).isoformat(), daily_days=3, days_days=3))
A, B = "C:\\Music\\Rep - One.mp3", "C:\\Music\\Wave - New.mp3"
for _ in range(5):                          # репит: 5 раз подряд
    st9.add_play(A)
st9.add_play(B, wave=True)                  # волна нашла новый трек
st9.add_time(B, 900.0, "New", "Wave", wave=True)
st9.add_play(A)                             # снова A — цепочка началась заново
t0 = 1_800_000_000.0
st9.touch(now=t0, hour=21)
st9.touch(now=t0 + 60)                      # музыка продолжается — не новое включение
st9.touch(now=t0 + 4000, hour=22)           # после часа тишины — новое
dd = st9.data
check(dd["tracks"][A].get("r") == 4, "репит: 4 повтора после первого")
day_s = dd["daily"][TODAY.isoformat()]
check(day_s[A].get("rc") == 5 and day_s[A].get("r") == 4, "рекорд подряд — 5")
check(day_s[B].get("wn") == 1 and day_s[B].get("wp") == 1 and day_s[B].get("ws") == 900.0, "волна: новый трек и время")
ses = list(dd["sess"].values())
check(sum(x["n"] for x in ses) == 2, "включения: два (полчаса тишины — новое)")
rr = weekly.month_report(dd, TODAY)
check(rr["repeat"]["chain"] == (A, 5) and rr["repeat"]["total"] == 4, "итоги: репит")
check(rr["repeat"]["day_record"][1] >= 6, "итоги: рекорд за день (из md)")
check(rr["wave"]["new"] == 1 and abs(rr["wave"]["sec"] - 900) < 1, "итоги: волна")
check(rr["freq"]["days_with"] >= 1 and rr["freq"]["days"] >= 1, "итоги: дни с музыкой")
e9 = weekly.build_embed(rr)
txt = "\n".join(f["value"] for f in e9["fields"])
check("На репите" in txt and "Rep - One" not in txt and "One" in txt, "Discord: строка репита с названием")
check("Моя волна" in txt, "Discord: строка волны")

# волна: находки и перелистывания
st = load({"tracks": {}, "days": {}, "daily": {}, "since": "2026-12-01"})
st.add_play("/w/new.mp3", wave=True, today=dt.date(2026, 12, 10))
check(st.data["tracks"]["/w/new.mp3"].get("wf") == 1, "волна нашла новый трек — помечен как находка")
st.add_play("/w/old.mp3", today=dt.date(2026, 12, 10))
st.add_play("/w/old.mp3", wave=True, today=dt.date(2026, 12, 10))
check(not st.data["tracks"]["/w/old.mp3"].get("wf"), "знакомый трек из волны — не находка")
st.skip("/w/s.mp3")
st.skip("/w/s.mp3")
check(st.data["tracks"]["/w/s.mp3"]["sk"] == 2.0, "быстрые перелистывания копятся")
st.add_play("/w/s.mp3", today=dt.date(2026, 12, 10))
check(st.data["tracks"]["/w/s.mp3"]["sk"] == 1.0, "дослушал — одно прощено")
st.add_play("/w/s.mp3", today=dt.date(2026, 12, 10))
check("sk" not in st.data["tracks"]["/w/s.mp3"], "…и ещё одно — метка исчезает")

print("ИТОГО:", "ошибок нет" if not fails else f"{len(fails)} ошибок")
sys.exit(1 if fails else 0)
