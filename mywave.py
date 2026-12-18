# -*- coding: utf-8 -*-
"""«Моя волна» — бесконечный поток из своей музыки, как в Яндекс Музыке.

Без интернета и чужих сервисов: подбор идёт по тому, что ты сам слушаешь —
сколько времени у каждого исполнителя, избранное (♥), что давно не играло,
и что ты пропускаешь («не то» и быстрые перелистывания — реже, а потом совсем нет).
"""
import math
import os
import random
import re

import library as libmod

MODES = {
    "mix": "МИКС",            # всего понемногу, с уклоном в то, что нравится
    "fav": "ЛЮБИМОЕ",         # то, что слушаешь больше всего, и ♥
    "new": "НЕЗНАКОМОЕ",      # ни разу не игравшее — сначала от любимых исполнителей
    "calm": "ЗАБЫТОЕ",        # нравилось, но не звучало месяц и больше
}

FORGOT_DAYS = 30               # столько не звучало — «забытое»
CYCLE = ("known", "known", "new", "old")   # «Микс»: два знакомых → новый → забытый
SEED_BOOST = 120               # «волна от трека»: во столько раз чаще исполнитель, с которого она началась
ARTIST_GAP = 4                 # один исполнитель — не чаще раза в пять треков
MIN_TRACK_SEC = 20             # короче — это звуки (уведомления, эффекты), а не песни: волна их не ставит


# ------------------------------------------------------------------ настройка волны (как в Яндекс Музыке)
ACTS = {"any": "ЛЮБОЕ", "wake": "ПРОСЫПАЮСЬ", "work": "РАБОТАЮ", "sport": "ТРЕНИРУЮСЬ",
        "road": "В ДОРОГЕ", "sleep": "ЗАСЫПАЮ"}
MOODS = {"any": "ЛЮБОЕ", "up": "БОДРОЕ", "fun": "ВЕСЁЛОЕ", "calm": "СПОКОЙНОЕ", "sad": "ГРУСТНОЕ"}
LANGS = {"any": "ЛЮБОЙ", "ru": "РУССКИЙ", "foreign": "ЗАРУБЕЖНЫЙ", "none": "БЕЗ СЛОВ"}
TUNE_KEYS = (("act", "ЗАНЯТИЕ", ACTS), ("mood", "НАСТРОЕНИЕ", MOODS), ("lang", "ЯЗЫК", LANGS))

# какой звук подходит: диапазоны «характера звука» (audiofeat): e — энергия, p — ударность, b — яркость, t — темп
PROFILES = {
    "wake":  {"e": (0.30, 0.70), "t": (85, 125)},
    "work":  {"e": (0.20, 0.60), "p": (0.0, 0.55)},
    "sport": {"e": (0.62, 1.0), "p": (0.45, 1.0), "t": (115, 185)},
    "road":  {"e": (0.40, 0.85)},
    "sleep": {"e": (0.0, 0.35), "p": (0.0, 0.35), "t": (0, 100)},
    "up":    {"e": (0.60, 1.0), "t": (110, 200)},
    "fun":   {"e": (0.45, 0.90), "b": (0.45, 1.0), "p": (0.35, 1.0)},
    "calm":  {"e": (0.0, 0.45), "p": (0.0, 0.45)},
    "sad":   {"e": (0.0, 0.50), "b": (0.0, 0.50), "t": (0, 110)},
}
# звук ещё не разобран — подсказка по названию
_SOFT = re.compile(r"(?<![a-zа-яё])(?:sleep|lullaby|piano|ambient|lo-?fi|chill|acoustic|calm|relax|rain|"
                   r"колыбельн\w*|пианино|спокойн\w*|сон|акустик\w*)(?![a-zа-яё])", re.I)
_HARD = re.compile(r"(?<![a-zа-яё])(?:remix|workout|gym|phonk|hardstyle|dnb|drum\s*(?:and|&|n)\s*bass|"
                   r"techno|metal|trap|rave|ремикс|фонк)(?![a-zа-яё])", re.I)
_CYR = re.compile(r"[а-яё]", re.I)
_WORDS_CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")


def tune_of(cfg_tune):
    """Настройка из конфига → {"act","mood","lang"} (неизвестное — «любое»)."""
    t = cfg_tune if isinstance(cfg_tune, dict) else {}
    return {k: (t.get(k) if t.get(k) in names else "any") for k, _n, names in TUNE_KEYS}


def tune_active(tune):
    return any(v != "any" for v in tune_of(tune).values())


def tune_text(tune):
    """«ТРЕНИРУЮСЬ · БОДРОЕ · РУССКИЙ» или ''."""
    t = tune_of(tune)
    return " · ".join(names[t[k]] for k, _n, names in TUNE_KEYS if t[k] != "any")


def _range_dist(v, lo, hi, scale):
    return (lo - v) / scale if v < lo else (v - hi) / scale if v > hi else 0.0


def sound_fit(key, f, title=""):
    """0.03..1 — насколько звук трека подходит под занятие или настроение key."""
    prof = PROFILES.get(key)
    if not prof:
        return 1.0
    if not f:                                           # ещё не разобран — по названию, иначе «середина»
        soft, hard = bool(_SOFT.search(title or "")), bool(_HARD.search(title or ""))
        if key in ("sleep", "calm", "work", "sad"):
            return 0.9 if soft else 0.1 if hard else 0.35
        if key in ("sport", "up", "fun"):
            return 0.9 if hard else 0.1 if soft else 0.35
        return 0.35
    d = 0.0
    for k, (lo, hi) in prof.items():
        if k == "t":
            t = float(f.get("t") or 0.0)
            if t <= 0:                                   # ритма не слышно
                d += (lo / 25.0) ** 2 if lo > 0 else 0.0
                continue
            # темп часто определяется вдвое: 70 или 140 — это одно и то же
            d += min(_range_dist(x, lo, hi, 25.0) ** 2 for x in (t, t * 2, t / 2))
        else:
            d += _range_dist(float(f.get(k) or 0.0), lo, hi, 0.18) ** 2
    return max(0.03, math.exp(-d))


def lang_of(title, artist, path=""):
    """ru — русское, none — без слов (инструментал), foreign — остальное."""
    try:
        import lyrics_online
        if lyrics_online.is_instrumental(title, path):
            return "none"
    except Exception:
        pass
    if _CYR.search(title or "") or _CYR.search(artist or ""):
        return "ru"
    return "foreign"


def tune_factor(tune, f, title=""):
    """Множитель веса трека для занятия и настроения."""
    t = tune_of(tune)
    return sound_fit(t["act"], f, title) * sound_fit(t["mood"], f, title)


def too_short(it):
    """Трек короче MIN_TRACK_SEC. Длительность ещё не известна (0 / нет) — не короткий."""
    try:
        d = float((it or {}).get("d") or 0)
    except (TypeError, ValueError):
        return False
    return 0 < d < MIN_TRACK_SEC


# ------------------------------------------------------------------ настроение сессии
def mood_note(mood, artist, album, delta):
    """Реакция на трек в этой волне: delta < 0 — переключил в начале / «не то», > 0 — дослушал / вернул в начало.
    mood — словарь, живёт до конца волны: {"a": {исполнитель: балл}, "al": {альбом: балл}}."""
    for key, name in (("a", artist), ("al", album)):
        k = libmod.norm(name or "")
        if not k or (key == "a" and k == libmod.norm(libmod.UNKNOWN_ARTIST)):
            continue
        d = mood.setdefault(key, {})
        d[k] = max(-3.0, min(3.0, d.get(k, 0.0) + delta))
    return mood


def mood_factor(mood, artist_key, album_key):
    """Во сколько раз чаще (или реже) давать трек при таком настроении сессии."""
    if not mood:
        return 1.0
    s = 0.9 * (mood.get("a") or {}).get(artist_key, 0.0) + 0.6 * (mood.get("al") or {}).get(album_key, 0.0)
    return max(0.08, min(4.0, 2.0 ** s))


# ------------------------------------------------------------------ время суток
PARTS = ("ночью", "утром", "днём", "вечером")          # 0–6, 6–12, 12–18, 18–24
TOD_DAYS = 14                  # столько дней истории нужно, чтобы верить «утром одно, вечером другое»


def tod_table(items, stats_tracks, hour, since_iso, today_iso):
    """Исполнитель → множитель для этого времени суток (0.6..1.6). Пусто, пока истории мало."""
    if hour is None or not since_iso:
        return {}
    import datetime
    try:
        day = datetime.date.fromisoformat(today_iso) if today_iso else datetime.date.today()
        if (day - datetime.date.fromisoformat(since_iso)).days < TOD_DAYS:
            return {}
    except ValueError:
        return {}
    part = int(hour) % 24 // 6
    by, total = {}, [0.0, 0.0, 0.0, 0.0]
    for path, t in stats_tracks.items():
        hp = t.get("hp")
        if not isinstance(hp, list) or len(hp) != 4:
            continue
        it = items.get(path)
        k = libmod.norm(libmod.track_view(path, it)[1] if it else (t.get("artist") or ""))
        if not k:
            continue
        acc = by.setdefault(k, [0.0, 0.0, 0.0, 0.0])
        for i in range(4):
            acc[i] += hp[i]
            total[i] += hp[i]
    if sum(total) < 5 * 3600:                           # меньше пяти часов музыки — рано делать выводы
        return {}
    base = total[part] / sum(total)
    out = {}
    for k, acc in by.items():
        if sum(acc) < 20 * 60:                          # исполнителя почти не слушал — не судим
            continue
        ratio = (acc[part] / sum(acc) + 0.1) / (base + 0.1)
        out[k] = max(0.6, min(1.6, ratio))
    return out


def _why(c, stats_tracks, aff, favs, mood, tod, hour, flow_now, cutoff_iso, today_iso):
    """Короткое «почему этот трек» — для подписи на экране."""
    path, ak, kind = c[0], c[1], c[2]
    t = stats_tracks.get(path) or {}
    m = (mood or {}).get("a", {}).get(ak, 0.0)
    if (mood or {}).get("seed") == ak and ak:
        return "тот же исполнитель"
    if (mood or {}).get("seed_al") and c[7] in mood["seed_al"]:
        return "с того же альбома"
    if ak and ak in ((mood or {}).get("seeds") or ()):
        return "как то, с чего началась волна"
    tt = tune_of((mood or {}).get("tune"))
    if (tt["act"] != "any" or tt["mood"] != "any") and c[8] >= 0.8:
        return "под настрой: " + tune_text(tt).lower()
    if m >= 1:
        return "тебе сейчас это заходит"
    if float(t.get("r") or 0) >= 3:
        return "крутил на репите"
    if found(t):
        return "твоя находка из волны"
    if kind == "old":
        last = t.get("last") or ""
        try:
            import datetime
            days = (datetime.date.fromisoformat(today_iso) - datetime.date.fromisoformat(last)).days
            ago = f" · {days // 30} мес." if days >= 60 else " · больше месяца"
        except ValueError:
            ago = ""
        return "давно не слушал" + ago
    if kind == "new":
        return "новое от любимого исполнителя" if aff.get(ak, 0.0) >= 0.4 else "ещё не слушал"
    if path in favs:
        return "в избранном ♥"
    if hour is not None and tod.get(ak, 1.0) >= 1.25:
        return "обычно слушаешь " + PARTS[int(hour) % 24 // 6]
    if float(t.get("sec") or 0.0) >= 900:
        return "часто слушаешь"
    if flow_now is not None and flow_now >= 0.8:
        return "похоже по звучанию на предыдущий"
    if aff.get(ak, 0.0) >= 0.5:
        return "любимый исполнитель"
    return "из твоей музыки"


def kind_of(path, t, favs, cutoff_iso):
    """Что это за трек для слушателя: new — ни разу не играл, old — нравился, но давно не звучал, known — остальное."""
    plays = int((t or {}).get("plays") or 0)
    if plays == 0:
        return "new"
    last = (t or {}).get("last") or ""
    liked = float((t or {}).get("sec") or 0.0) >= 120 or path in favs
    if liked and cutoff_iso and (not last or last <= cutoff_iso):
        return "old"
    return "known"


def _cutoff(today_iso):
    import datetime
    try:
        day = datetime.date.fromisoformat(today_iso) if today_iso else datetime.date.today()
    except ValueError:
        day = datetime.date.today()
    return (day - datetime.timedelta(days=FORGOT_DAYS)).isoformat()




def _artist_affinity(items, tracks):
    """Исполнитель → 0..1: доля времени, которое ты его слушал (относительно самого любимого)."""
    by = {}
    for path, t in tracks.items():
        it = items.get(path)
        artist = libmod.track_view(path, it)[1] if it else (t.get("artist") or "")
        k = libmod.norm(artist)
        if k:
            by[k] = by.get(k, 0.0) + float(t.get("sec") or 0.0)
    top = max(by.values()) if by else 0.0
    return {k: (v / top) ** 0.5 for k, v in by.items()} if top > 0 else {}


def weight(path, it, mode, stats_tracks, aff, favs, dislikes, today_iso="", kind=None, slot=None):
    """Вес трека в розыгрыше. kind — из kind_of(); slot — какое место цикла «Микса» заполняем."""
    t = stats_tracks.get(path) or {}
    plays = int(t.get("plays") or 0)
    sec = float(t.get("sec") or 0.0)
    liked = min(1.0, sec / 900.0)                      # 15 минут прослушивания — «очень нравится»
    a = aff.get(libmod.norm(libmod.track_view(path, it)[1]), 0.0)
    fav = 1.0 if path in favs else 0.0
    dis = float(dislikes.get(path, 0) or 0)
    if dis >= 2:
        return 0.0
    rep = min(1.0, float(t.get("r") or 0) / 6.0)       # крутил на репите — очень нравится
    if kind is None:
        kind = kind_of(path, t, favs, _cutoff(today_iso))
    if mode == "fav":
        w = 0.15 + 3.0 * liked + 2.5 * fav + 1.5 * a + 2.0 * rep
    elif mode == "new":
        w = (2.5 if plays == 0 else 0.15) * (0.4 + 1.6 * a)
    elif mode == "calm":
        w = (2.5 if kind == "old" else 0.05) * (0.5 + liked + fav)
    elif slot == "new":
        w = 0.4 + 1.6 * a                              # новое — сначала от любимых исполнителей
    elif slot == "old":
        w = 0.5 + liked + fav
    else:
        w = 1.0 + 1.3 * a + 1.0 * fav + 0.8 * liked + 1.2 * rep
    if found(t):
        w *= 1.6                                       # волна нашла, тебе зашло — пусть звучит
    sk = min(6.0, float(t.get("sk") or 0))             # часто перелистываешь в первые секунды — реже
    return w * (0.25 ** dis) * (0.7 ** sk)


def found(t):
    """Трек, который нашла волна, и ты его потом дослушивал или повторял."""
    t = t or {}
    return bool(t.get("wf")) and (int(t.get("plays") or 0) >= 2 or float(t.get("sec") or 0.0) >= 300)


def pick(items, stats_tracks, favs, dislikes, history, mode="mix", n=20, last_artist="", rng=None, today_iso="",
         mood=None, recent_artists=None, slot=0, feats=None, prev_path=None,
         hour=None, tod_since="", reasons=None):
    """n следующих треков. history — что уже звучало в этой волне (не повторять).
    hour — который час (для «утром одно, ночью другое»; работает после двух недель истории, tod_since —
    с какого дня она копится); reasons — словарь, куда сложить подпись «почему этот трек» для каждого пути.
    feats — функция путь → «характер звука» (audiofeat) или None; prev_path — после какого трека подбираем:
    следующий берётся похожим по энергии и темпу, дальше — по цепочке, так что поток меняется плавно.
    mood — настроение сессии (mood_note); recent_artists — кто играл последним (для разрядки исполнителей);
    slot — сколько треков волна уже выдала (чтобы цикл «Микса» продолжался, а не начинался заново)."""
    rng = rng or random.Random()
    aff = _artist_affinity(items, stats_tracks)
    cutoff = _cutoff(today_iso)
    unknown = libmod.norm(libmod.UNKNOWN_ARTIST)
    tod = tod_table(items, stats_tracks, hour, tod_since, today_iso)
    seen = {os.path.normcase(p) for p in history}
    mood = mood or {}
    seeds = set(mood.get("seeds") or ())
    if mood.get("seed"):
        seeds.add(mood["seed"])
    seed_al = set(mood.get("seed_al") or ())
    # волна от трека или исполнителя — он при каждой возможности; от альбома или плейлиста — их исполнители часто
    boost = SEED_BOOST if len(seeds) <= 1 and not seed_al else max(6.0, SEED_BOOST / (3.0 * len(seeds) or 1))
    tune = tune_of(mood.get("tune"))
    tuned = tune["act"] != "any" or tune["mood"] != "any"
    lang = tune["lang"]
    pool, other = [], []                                # other — не тот язык (если своего языка не осталось)
    for p, it in items.items():
        if os.path.normcase(p) in seen or float(dislikes.get(p, 0) or 0) >= 2 or too_short(it):
            continue
        title, artist, album = libmod.track_view(p, it)[:3]
        ak, alk = libmod.norm(artist), libmod.norm(album)
        mf = mood_factor(mood, ak, alk) * tod.get(ak, 1.0)
        if ak in seeds:
            mf *= boost
        if alk and alk in seed_al:
            mf *= 3.0
        f = feats(p) if (feats is not None and tuned) else None
        tf = tune_factor(tune, f, title) if tuned else 1.0
        c = [p, ak, kind_of(p, stats_tracks.get(p), favs, cutoff), mf * tf, it, None, None, alk, tf]
        if lang != "any" and lang_of(title, artist, p) != lang:
            other.append(c)
        else:
            pool.append(c)
    if not pool and history:                            # всё переслушано — начинаем круг заново
        return pick(items, stats_tracks, favs, dislikes, [], mode, n, last_artist, rng, today_iso,
                    mood, recent_artists, slot, feats, prev_path, hour, tod_since, reasons)
    if not pool:                                        # такой музыки нет совсем — не молчим, играем остальное
        pool = other
    recent = [libmod.norm(a) for a in (recent_artists or ([last_artist] if last_artist else []))][-ARTIST_GAP:]
    out = []
    flow = None
    if feats is not None:
        import audiofeat
        flow = audiofeat.flow_factor
    for c in pool:
        c[5] = feats(c[0]) if flow else None            # c[5] — характер звука (или None, если ещё не разобран)
        c[6] = {}                                       # c[6] — уже посчитанные веса; c[7] — альбом; c[8] — под настрой
    pf = feats(prev_path) if (feats is not None and prev_path) else None
    while pool and len(out) < n:
        want = CYCLE[(slot + len(out)) % len(CYCLE)] if mode == "mix" else None
        cand = [c for c in pool if c[2] == want] if want else pool
        if not cand:                                    # такого вида не осталось — берём из всех
            cand, want = pool, None
        # один исполнитель — не чаще раза в пять треков; мало исполнителей — правило мягко отступает
        for gap in (ARTIST_GAP, 2, 1, 0):
            block = {a for a in recent[-gap:] if a and a != unknown} if gap else set()
            if seeds:                                   # волна от альбома/плейлиста: их исполнители — через два трека
                block -= {a for a in seeds if a not in recent[-2:]}
            free = [c for c in cand if c[1] not in block]
            if free:
                cand = free
                break
        ws = []
        for c in cand:                                  # вес трека для этого места цикла считаем один раз
            w = c[6].get(want)
            if w is None:
                w = c[6][want] = weight(c[0], c[4], mode, stats_tracks, aff, favs, dislikes, today_iso,
                                        c[2], want) * c[3]
            ws.append(w)
        fl = None
        if flow is not None and pf:                     # плавность: похожее на предыдущий трек — намного вероятнее
            fl = [flow(pf, c[5]) for c in cand]
            ws = [w * f for w, f in zip(ws, fl)]
        total = sum(ws)
        if total <= 0:
            choice = cand[0]
        else:
            x = rng.random() * total
            choice = cand[-1]
            for c, w in zip(cand, ws):
                x -= w
                if x <= 0:
                    choice = c
                    break
        pool.remove(choice)
        out.append(choice[0])
        if reasons is not None:
            f_now = fl[cand.index(choice)] if (fl is not None and choice[5]) else None
            reasons[choice[0]] = _why(choice, stats_tracks, aff, favs, mood, tod, hour, f_now, cutoff,
                                      today_iso or __import__("datetime").date.today().isoformat())
        recent = (recent + [choice[1]])[-ARTIST_GAP:]
        if flow is not None and choice[5]:
            pf = choice[5]
    return out
