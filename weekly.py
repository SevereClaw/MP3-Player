# -*- coding: utf-8 -*-
"""Итоги недели, месяца и года: что больше всего слушал — карточкой в личные сообщения Discord
(бот пишет тебе сам) и/или уведомлением Windows.

Бот — обычное приложение Discord с ботом (discord.com/developers). Ему нужны только
токен и твой ID; бот и ты должны быть на одном сервере (хоть на своём пустом).
Шлём через REST API: открыть личку (POST /users/@me/channels) и отправить
сообщение (POST /channels/{id}/messages) — без постоянного подключения."""
import base64
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

import stats

API = "https://discord.com/api/v10"
UA = "DiscordBot (https://github.com/SevereClaw/MP3-Player, 1.0) MP3Player"
DAYS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
DAYS_SHORT = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MONTHS = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "нояб", "дек"]


# ===================================================================== подсчёт
KIND_NAME = {"week": "недели", "month": "месяца", "year": "года"}
KIND_PREV = {"week": "к прошлой неделе", "month": "к прошлому месяцу", "year": "к прошлому году"}
MONTHS_FULL = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь",
               "ноябрь", "декабрь"]
MONTHS_IN = ["январе", "феврале", "марте", "апреле", "мае", "июне", "июле", "августе", "сентябре", "октябре",
             "ноябре", "декабре"]
MONTHS_SHORT = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
TOD = ["ночью", "утром", "днём", "вечером"]          # 0–6, 6–12, 12–18, 18–24 — как в stats.hp


def _artist_of(path, t):
    a = (t or {}).get("artist") or ""
    if not a:
        stem = os.path.splitext(os.path.basename(path))[0]
        a = stem.split(" - ", 1)[0].strip() if " - " in stem else ""
    return a


def _title_of(path, t):
    title = (t or {}).get("title")
    if title:
        return title
    if path.startswith("radio:"):
        return path[6:]
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem.split(" - ", 1)[1].strip() if " - " in stem else stem


def month_end(d):
    return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def bounds(kind, anchor):
    """Начало и конец периода, в который попадает день anchor."""
    if kind == "week":
        s = anchor - dt.timedelta(days=anchor.weekday())
        return s, s + dt.timedelta(days=6)
    if kind == "month":
        s = anchor.replace(day=1)
        return s, month_end(s)
    s = anchor.replace(month=1, day=1)
    return s, s.replace(month=12, day=31)


def _prev(kind, d0, d1):
    if kind == "month":
        p1 = d0 - dt.timedelta(days=1)
        return p1.replace(day=1), p1
    if kind == "year":
        return d0.replace(year=d0.year - 1), d1.replace(year=d1.year - 1)
    n = (d1 - d0).days + 1
    return d0 - dt.timedelta(days=n), d0 - dt.timedelta(days=1)


def _known(data, d0):
    """Есть ли статистика с дня d0: плеер уже считал тогда (since) и дни ещё в архиве."""
    since = data.get("since") or ""
    return bool(since) and since <= d0.isoformat() and stats.known_from(data) <= d0 + dt.timedelta(days=3)


def period_report(data, d0, d1, kind="week"):
    """Итоги за дни d0..d1 (включительно). data — Stats.data. kind: week / month / year."""
    today = dt.date.today()
    meta = data.get("tracks") or {}
    per = stats.period_tracks(data, d0, d1)
    per = {p: v for p, v in per.items() if v[0] >= 5 or v[1] > 0}
    days = stats.day_seconds(data, d0, min(d1, max(d0, today)))
    artists = {}
    for path, (s, p) in per.items():
        a = _artist_of(path, meta.get(path))
        if a and not path.startswith("radio:"):
            x = artists.setdefault(a, [0, 0.0, []])
            x[0] += p
            x[1] += s
            x[2].append((s, path))
    total = max(sum(s for _, s in days), sum(v[0] for v in per.values()))
    p0, p1 = _prev(kind, d0, d1)
    prev_total = None
    if _known(data, p0):
        prev_total = max(sum(s for _, s in stats.day_seconds(data, p0, p1)),
                         sum(v[0] for v in stats.period_tracks(data, p0, p1).values()))
    top = sorted(per.items(), key=lambda kv: (kv[1][1], kv[1][0]), reverse=True)
    best_day = max(days, key=lambda x: x[1]) if days else (d1, 0)

    # столбики: неделя — дни, месяц — недели, год — месяцы
    buckets = []
    if kind == "year":
        monthly = data.get("monthly") or {}
        kf = stats.known_from(data)
        for m in range(1, 13):
            m0 = dt.date(d0.year, m, 1)
            m1 = month_end(m0)
            sec = max(sum(s for _, s in stats.day_seconds(data, m0, min(m1, today))) if m0 <= today else 0.0,
                      sum(float(x.get("s", 0.0)) for x in (monthly.get(m0.isoformat()[:7]) or {}).values()))
            buckets.append({"label": MONTHS_SHORT[m - 1], "sec": sec, "d0": m0, "d1": m1,
                            "known": m0 > today or m1 >= kf, "future": m0 > today})
    elif kind == "month":
        w0 = d0
        while w0 <= d1:
            w1 = min(d1, w0 + dt.timedelta(days=6 - w0.weekday()))
            sec = sum(s for d, s in days if w0 <= d <= w1)
            buckets.append({"label": f"{w0.day}–{w1.day}" if w0 != w1 else str(w0.day), "sec": sec,
                            "d0": w0, "d1": w1, "known": True, "future": w0 > today})
            w0 = w1 + dt.timedelta(days=1)
    else:
        for d, s in stats.day_seconds(data, d0, d1):
            buckets.append({"label": DAYS_SHORT[d.weekday()], "sec": s, "d0": d, "d1": d, "known": True,
                            "future": d > today})
    best_bucket = max(buckets, key=lambda b: b["sec"]) if buckets else None

    # самая длинная серия дней с музыкой (от минуты в день)
    streak, cur, streak_end = 0, 0, None
    for d, s in days:
        cur = cur + 1 if s >= 60 else 0
        if cur > streak:
            streak, streak_end = cur, d
    # когда слушаешь: по профилю времени суток каждого трека
    tod = [0.0, 0.0, 0.0, 0.0]
    for path, (s, _p) in per.items():
        hp = (meta.get(path) or {}).get("hp")
        if isinstance(hp, list) and len(hp) == 4 and sum(hp) > 0:
            k = s / sum(hp)
            for i in range(4):
                tod[i] += hp[i] * k
    # репит, «Моя волна», рекорд за день — пишутся с обновления (extra_since)
    ex = stats.period_extra(data, d0, d1)
    rep_total = sum(int(v.get("r", 0)) for v in ex.values())
    rep_top = sorted(((p, int(v.get("r", 0))) for p, v in ex.items() if v.get("r")), key=lambda x: -x[1])[:3]
    chain = max(((p, int(v.get("rc", 0))) for p, v in ex.items() if v.get("rc")), key=lambda x: x[1],
                default=None)
    day_rec = max(((p, int(v.get("md", 0))) for p, v in ex.items() if v.get("md")), key=lambda x: x[1],
                  default=None)
    w_sec = sum(float(v.get("ws", 0)) for v in ex.values())
    w_top = max(((p, float(v.get("ws", 0))) for p, v in ex.items() if v.get("ws")), key=lambda x: x[1],
                default=None)
    extra_since = data.get("extra_since") or ""
    repeat = {"total": rep_total, "top": rep_top, "chain": chain, "day_record": day_rec}
    wave = {"sec": w_sec, "plays": sum(int(v.get("wp", 0)) for v in ex.values()),
            "new": sum(int(v.get("wn", 0)) for v in ex.values()), "top": w_top,
            "share": w_sec / total if total else 0.0}
    # как часто: дни с музыкой (из «days» — известно и за прошлое) и включения (с обновления)
    kf = max(d0, stats.known_from(data), dt.date.fromisoformat(data["since"]) if data.get("since") else d0)
    last = min(d1, today)
    span_days = [(d, s) for d, s in days if kf <= d <= last]
    with_music = sum(1 for _d, s in span_days if s >= 60)
    gap, cur_gap, seen = 0, 0, False
    for _d, s in span_days:
        if s >= 60:
            seen, cur_gap = True, 0
        elif seen:
            cur_gap += 1
            gap = max(gap, cur_gap)
    n_sess, hours, sess_days = stats.sessions(data, d0, d1)
    freq = {"days_with": with_music, "days": len(span_days), "from": kf, "longest_gap": gap,
            "sessions": n_sess, "sess_days": sess_days,
            "per_day": (n_sess / max(1, sum(1 for d, s in span_days if s >= 60 and d.isoformat() >= extra_since)))
            if n_sess else 0.0,
            "top_hour": max(hours, key=hours.get) if hours else None}
    extra_from = dt.date.fromisoformat(extra_since) if extra_since and extra_since > d0.isoformat() else None
    # открытия: исполнители, которых раньше не слушал (если есть хотя бы 3 месяца истории до периода)
    new_artists = None
    if kind != "week" and _known(data, d0 - dt.timedelta(days=90)):
        before = stats.period_tracks(data, stats.known_from(data), d0 - dt.timedelta(days=1))
        old = {_artist_of(p, meta.get(p)) for p, v in before.items() if v[0] >= 30}
        if (data.get("monthly_since") or "9") <= d0.isoformat():      # до архива — тоже «раньше»
            old |= {_artist_of(p, meta.get(p)) for p in stats.early(data)[0]}
        new_artists = sorted(((a, v[1]) for a, v in artists.items() if a not in old and v[1] >= 300),
                             key=lambda x: -x[1])
    # с какого дня итоги полные
    since = data.get("since") or ""
    since_m = data.get("monthly_since") or ""
    early_in = bool(since and since_m and since < since_m and d0.isoformat() <= since and d1.isoformat() >= since_m)
    full_from = None
    if since and since > d0.isoformat():
        full_from = dt.date.fromisoformat(since)
    elif not early_in and not _known(data, d0):
        full_from = stats.known_from(data)
    top_art = sorted(((a, p, s) for a, (p, s, _t) in artists.items()), key=lambda x: (x[2], x[1]), reverse=True)
    art_top_track = {}
    for a, (_p, _s, lst) in artists.items():
        lst.sort(reverse=True)
        art_top_track[a] = lst[0][1]
    return {
        "kind": kind, "start": d0, "end": d1,
        "total": total, "prev_total": prev_total,
        "plays": sum(p for _s, p in per.values()),
        "distinct": sum(1 for s, p in per.values() if s > 30),
        "artists_count": len(artists),
        "top_tracks": [(_title_of(pth, meta.get(pth)), _artist_of(pth, meta.get(pth)), p, s)
                       for pth, (s, p) in top[:5] if s > 0],
        "top_paths": [pth for pth, (s, p) in top[:5] if s > 0],
        "top_artists": top_art[:5],
        "artist_track": art_top_track,
        "per": per,
        "days": days, "best_day": best_day,
        "buckets": buckets, "best_bucket": best_bucket,
        "streak": streak, "streak_end": streak_end,
        "tod": tod, "new_artists": new_artists, "full_from": full_from,
        "repeat": repeat, "wave": wave, "freq": freq, "extra_from": extra_from,
        "names": {p: _title_of(p, meta.get(p)) for p in
                  [x[0] for x in rep_top] + [x[0] for x in (chain, day_rec, w_top) if x]},
    }


def week_report(data, end=None):
    """Итоги за 7 дней, заканчивая днём end (включительно)."""
    end = end or dt.date.today()
    return period_report(data, end - dt.timedelta(days=6), end, "week")


def month_report(data, anchor):
    d0, d1 = bounds("month", anchor)
    return period_report(data, d0, d1, "month")


def year_report(data, year):
    return period_report(data, dt.date(year, 1, 1), dt.date(year, 12, 31), "year")


def report(data, kind, anchor):
    """Итоги недели (7 дней до anchor), месяца или года, в который попадает anchor."""
    if kind == "week":
        return week_report(data, anchor)
    if kind == "month":
        return month_report(data, anchor)
    return year_report(data, anchor.year)


def hm(sec):
    sec = int(sec)
    h, m = sec // 3600, (sec % 3600) // 60
    if h and m:
        return f"{h} ч {m} мин"
    if h:
        return f"{h} ч"
    return f"{m} мин" if m else f"{sec} с"


def period(r):
    s, e = r["start"], r["end"]
    if r.get("kind") == "year":
        return f"{s.year}"
    if r.get("kind") == "month":
        return f"{MONTHS_FULL[s.month - 1]} {s.year}"
    if s.month == e.month:
        return f"{s.day}–{e.day} {MONTHS[e.month - 1]}"
    return f"{s.day} {MONTHS[s.month - 1]} – {e.day} {MONTHS[e.month - 1]}"


def title(r):
    k = r.get("kind", "week")
    if k == "year":
        return f"Итоги {r['start'].year} года"
    return f"Итоги {KIND_NAME[k]} · {period(r)}"


def plays_word(n):
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return "раз"
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return "раза"
    return "раз"


def days_word(n):
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return "день"
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return "дня"
    return "дней"


def tod_text(r):
    tod = r.get("tod") or [0, 0, 0, 0]
    if sum(tod) < 600:
        return ""
    i = max(range(4), key=lambda k: tod[k])
    return f"чаще всего {TOD[i]} ({round(100 * tod[i] / sum(tod))} %)"


def compare_text(r):
    pt = r.get("prev_total")
    if pt is None or pt < 60:
        return ""
    diff = r["total"] - pt
    return f"{'+' if diff >= 0 else '−'}{hm(abs(diff))} {KIND_PREV[r.get('kind', 'week')]}"


# ===================================================================== карточка
def build_embed(r, thumb=None):
    kind = r.get("kind", "week")
    head = f"🎧 {title(r)}"
    if r["total"] < 60:
        empty = {"week": "На этой неделе", "month": "В этом месяце", "year": "В этом году"}[kind]
        return {"title": head, "description": f"{empty} музыки почти не было. Самое время что-нибудь включить 🙂",
                "color": 0x2FD3FF, "footer": {"text": "MP3 Плеер"}}
    cmp = compare_text(r)
    desc = (f"Слушал **{hm(r['total'])}**" + (f" ({cmp})" if cmp else "") + "\n"
            f"Включений: **{r['plays']}** · разных треков: **{r['distinct']}**"
            + (f" · исполнителей: **{r['artists_count']}**" if kind != "week" else ""))
    if r.get("full_from"):
        ff = r["full_from"]
        desc += f"\n_Считаю с {ff.day} {MONTHS[ff.month - 1]} {ff.year}_"
    fields = []
    if kind != "week" and r["top_artists"]:
        a, p, s = r["top_artists"][0]
        share = round(100 * s / r["total"]) if r["total"] else 0
        fields.append({"name": f"Исполнитель {KIND_NAME[kind]}",
                       "value": f"**{a[:80]}** — {hm(s)} · {share} % всей музыки", "inline": False})
    if r["top_tracks"]:
        medals = ["🥇", "🥈", "🥉", "4.", "5."]
        lines = []
        for i, (t, artist, p, s) in enumerate(r["top_tracks"]):
            who = f" — {artist}" if artist else ""
            lines.append(f"{medals[i]} **{t[:60]}**{who[:40]}\n {p} {plays_word(p)} · {hm(s)}")
        fields.append({"name": f"Треки {KIND_NAME[kind]}", "value": "\n".join(lines)[:1024], "inline": False})
    if r["top_artists"]:
        lines = [f"**{a[:50]}** — {hm(s)}" for a, p, s in r["top_artists"][:3 if kind == "week" else 5]]
        fields.append({"name": "Исполнители", "value": "\n".join(lines)[:1024], "inline": True})
    bk = [b for b in r.get("buckets") or [] if not b.get("future")]
    if bk:
        mx = max((b["sec"] for b in bk), default=0) or 1
        bars = []
        w = max(len(b["label"]) for b in bk)
        for b in bk:
            n = int(round(8 * b["sec"] / mx)) if b["sec"] else 0
            val = hm(b["sec"]) if b["sec"] else ("—" if b.get("known", True) else "нет данных")
            bars.append(f"`{b['label']:<{w}} {'█' * n}{'·' * (8 - n)}` {val}")
        name = {"week": "По дням", "month": "По неделям", "year": "По месяцам"}[kind]
        fields.append({"name": name, "value": "\n".join(bars)[:1024], "inline": True})
    extra = []
    bd, bs = r["best_day"]
    if bs > 0:
        extra.append(f"Самый музыкальный день — **{DAYS[bd.weekday()].lower()}, {bd.day} {MONTHS[bd.month - 1]}**"
                     f" ({hm(bs)})")
    if kind == "year" and r.get("best_bucket") and r["best_bucket"]["sec"] > 0:
        bb = r["best_bucket"]
        extra.append(f"Самый музыкальный месяц — **{MONTHS_FULL[bb['d0'].month - 1]}** ({hm(bb['sec'])})")
    if kind != "week" and r.get("streak", 0) >= 3:
        extra.append(f"Музыка без перерыва — **{r['streak']} {days_word(r['streak'])} подряд**")
    tt = tod_text(r)
    if tt:
        extra.append(f"Слушаешь {tt}")
    rp = r.get("repeat") or {}
    meta_t = lambda p: _title_of(p, None) if p else ""
    if rp.get("chain") and rp["chain"][1] >= 3:
        p, n = rp["chain"]
        extra.append(f"На репите: **{r.get('names', {}).get(p) or meta_t(p)}** — {n} раз подряд")
    elif rp.get("day_record") and rp["day_record"][1] >= 4:
        p, n = rp["day_record"]
        extra.append(f"Рекорд дня: **{r.get('names', {}).get(p) or meta_t(p)}** — {n} {plays_word(n)} за день")
    wv = r.get("wave") or {}
    if wv.get("sec", 0) >= 600:
        line = f"Моя волна: **{hm(wv['sec'])}** ({round(100 * wv['share'])} % музыки)"
        if wv.get("new"):
            line += f" · нашла **{wv['new']}** новых трек."
        extra.append(line)
    fq = r.get("freq") or {}
    if fq.get("days", 0) >= 3:
        line = f"Музыка звучала **{fq['days_with']} {days_word(fq['days_with'])}** из {fq['days']}"
        if fq.get("sessions") and fq.get("per_day"):
            line += f" · включаешь ~**{fq['per_day']:.1f}** раза в день".replace(".", ",")
        extra.append(line)
    if r.get("new_artists"):
        na = r["new_artists"]
        extra.append(f"Открытия: **{len(na)}** новых исполнителей — " + ", ".join(a for a, _s in na[:3]))
    if extra:
        fields.append({"name": "Ещё", "value": "\n".join(extra)[:1024], "inline": False})
    e = {"title": head, "description": desc, "color": 0x2FD3FF,
         "fields": fields, "footer": {"text": "MP3 Плеер"}}
    if thumb:
        e["thumbnail"] = {"url": thumb}
    return e


def short_text(r):
    """Для уведомления Windows."""
    kind = r.get("kind", "week")
    if r["total"] < 60:
        return {"week": "На этой неделе", "month": "В этом месяце", "year": "В этом году"}[kind] + \
            " музыки почти не было."
    t = f"Слушал {hm(r['total'])}, включений {r['plays']}."
    if r["top_tracks"]:
        tt, artist, p, _s = r["top_tracks"][0]
        t += f"\nТрек {KIND_NAME[kind]}: {tt}" + (f" — {artist}" if artist else "") + f" ({p} {plays_word(p)})"
    if r["top_artists"]:
        t += f"\nИсполнитель {KIND_NAME[kind]}: {r['top_artists'][0][0]}"
    return t


def itunes_art(artist, title):
    """Обложка трека недели для карточки (iTunes) или None."""
    try:
        q = urllib.parse.quote(f"{artist} {title}".strip())
        with urllib.request.urlopen(f"https://itunes.apple.com/search?term={q}&entity=song&limit=1",
                                    timeout=6) as r:
            res = json.loads(r.read().decode()).get("results") or []
        if res and res[0].get("artworkUrl100"):
            return res[0]["artworkUrl100"].replace("100x100", "300x300")
    except Exception:
        pass
    return None


# ===================================================================== отправка
class DiscordError(Exception):
    pass


def _call(method, path, token, body=None, proxy=None, timeout=15):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode("utf-8") if body is not None else None,
                                 headers={"Authorization": "Bot " + token.strip(), "User-Agent": UA,
                                          "Content-Type": "application/json"})
    opener = urllib.request.build_opener(
        *( [urllib.request.ProxyHandler({"http": proxy, "https": proxy})] if proxy else []))
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("message", "")
        except Exception:
            msg = ""
        hints = {400: "Discord не принял твой ID — проверь его (и что бот с тобой на одном сервере)",
                 401: "неверный токен бота",
                 403: "бот не может тебе написать: добавь его на сервер, где есть ты, "
                      "и проверь, что в настройках приватности сервера разрешены личные сообщения",
                 404: "не нашёл пользователя — проверь свой ID",
                 429: "Discord просит подождать — попробуй через минуту"}
        raise DiscordError(hints.get(e.code, f"Discord ответил {e.code}") + (f" ({msg})" if msg else ""))


def send_dm(token, user_id, embed, content="", proxy=None):
    """Открыть личку с пользователем и отправить карточку."""
    uid = str(user_id).strip()
    if not token.strip() or not uid.isdigit():
        raise DiscordError("нужны токен бота и твой ID (только цифры)")
    ch = _call("POST", "/users/@me/channels", token, {"recipient_id": uid}, proxy)
    if not ch.get("id"):
        raise DiscordError("Discord не открыл личные сообщения")
    _call("POST", f"/channels/{ch['id']}/messages", token,
          {"content": content, "embeds": [embed], "allowed_mentions": {"parse": []}}, proxy)


# ===================================================================== когда отправлять
def last_due(now, weekday, hour, minute):
    """Самый поздний момент «день недели + время», не позже now."""
    d = now.date() - dt.timedelta(days=(now.weekday() - weekday) % 7)
    t = dt.datetime.combine(d, dt.time(hour, minute))
    if t > now:
        t -= dt.timedelta(days=7)
    return t


def last_due_month(now, hour, minute):
    """Итоги месяца — 1-го числа в это время (за прошлый месяц). Самый поздний такой момент не позже now."""
    t = dt.datetime(now.year, now.month, 1, hour, minute)
    if t > now:
        p = t.date() - dt.timedelta(days=1)
        t = dt.datetime(p.year, p.month, 1, hour, minute)
    return t


def last_due_year(now, hour, minute):
    """Итоги года — 31 декабря в это время (за уходящий год)."""
    t = dt.datetime(now.year, 12, 31, hour, minute)
    if t > now:
        t = dt.datetime(now.year - 1, 12, 31, hour, minute)
    return t


def due(kind, now, w):
    """Когда последний раз полагалось прислать итоги kind и за какой день-якорь (для report)."""
    h, m = map(int, (w.get("time") or "20:00").split(":"))
    if kind == "month":
        t = last_due_month(now, h, m)
        return t, t.date() - dt.timedelta(days=1)          # прошлый месяц
    if kind == "year":
        t = last_due_year(now, h, m)
        return t, t.date()
    t = last_due(now, int(w.get("day", 6)), h, m)
    return t, t.date()


# ===================================================================== токен (шифруем средствами Windows)
def protect(text):
    """Зашифровать для текущего пользователя Windows (DPAPI). Не Windows — base64."""
    raw = text.encode("utf-8")
    if sys.platform == "win32":
        try:
            enc = _dpapi(raw, True)
            return "dpapi:" + base64.b64encode(enc).decode()
        except Exception:
            pass
    return "b64:" + base64.b64encode(raw).decode()


def unprotect(stored):
    if not stored:
        return ""
    try:
        kind, data = stored.split(":", 1)
        raw = base64.b64decode(data)
        if kind == "dpapi":
            raw = _dpapi(raw, False)
        return raw.decode("utf-8")
    except Exception:
        return ""


def _dpapi(data, encrypt):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    inp = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)
