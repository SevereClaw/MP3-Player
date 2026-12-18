# -*- coding: utf-8 -*-
"""«Моя волна»: цикл «Микса», разрядка исполнителей, настоящее «Забытое» и настроение сессии."""
import collections
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import library  # noqa: E402
import mywave as mw  # noqa: E402

fails = []


def check(name, ok, info=""):
    print(("OK  " if ok else "FAIL"), name, info)
    if not ok:
        fails.append(name)


TODAY = "2026-11-14"
items, stats = {}, {}
ARTISTS = [f"Artist{i}" for i in range(12)]
n = 0
for ai, a in enumerate(ARTISTS):
    for al in ("A", "B"):
        for k in range(5):                               # 12 исполнителей × 2 альбома × 5 треков = 120
            p = os.path.normpath(f"/m/{a}/{al}/{k}.mp3")
            items[p] = {"t": f"T{n}", "a": a, "al": f"{a} {al}", "d": 200.0}
            m = n % 3
            if m == 0:                                   # знакомое: слушал на днях
                stats[p] = {"plays": 5, "sec": 600.0, "last": "2026-11-10", "artist": a}
            elif m == 1:                                 # забытое: нравилось, но два месяца не звучало
                stats[p] = {"plays": 4, "sec": 500.0, "last": "2026-09-01", "artist": a}
            n += 1                                       # m == 2 — ни разу не играло


def kinds(paths):
    cut = mw._cutoff(TODAY)
    return [mw.kind_of(p, stats.get(p), set(), cut) for p in paths]


def artist(p):
    return items[p]["a"]


# ---------- виды треков
some = list(items)
k = collections.Counter(kinds(some))
check("виды: поровну знакомого, забытого и нового", k["known"] == k["old"] == k["new"] == 40, dict(k))
yesterday = {"plays": 9, "sec": 900.0, "last": "2026-11-13"}
check("слушал вчера — это не «забытое»", mw.kind_of("x", yesterday, set(), mw._cutoff(TODAY)) == "known")
check("29 дней назад — ещё не забытое",
      mw.kind_of("x", {"plays": 3, "sec": 300.0, "last": "2026-10-16"}, set(), mw._cutoff(TODAY)) == "known")
check("31 день назад — забытое",
      mw.kind_of("x", {"plays": 3, "sec": 300.0, "last": "2026-10-14"}, set(), mw._cutoff(TODAY)) == "old")
check("включил раз на 10 секунд и бросил — не «нравилось»",
      mw.kind_of("x", {"plays": 1, "sec": 10.0, "last": "2026-01-01"}, set(), mw._cutoff(TODAY)) == "known")

# ---------- «Микс»: два знакомых → новый → забытый
out = mw.pick(items, stats, set(), {}, [], "mix", n=20, rng=random.Random(1), today_iso=TODAY)
ks = kinds(out)
check("цикл «Микса»", ks == ["known", "known", "new", "old"] * 5, ks[:8])
more = mw.pick(items, stats, set(), {}, out[:6], "mix", n=4, rng=random.Random(2), today_iso=TODAY, slot=6)
check("цикл продолжается с того же места", kinds(more) == ["new", "old", "known", "known"], kinds(more))
check("без повторов", len(set(out)) == 20 and not set(out[:6]) & set(more))

# ---------- один исполнитель не чаще раза в пять треков
bad = 0
for seed in range(30):
    o = mw.pick(items, stats, set(), {}, [], "mix", n=40, rng=random.Random(seed), today_iso=TODAY)
    arts = [artist(p) for p in o]
    bad += sum(1 for i in range(len(arts)) if arts[i] in arts[max(0, i - 4):i])
check("разрядка исполнителей (30 волн по 40 треков)", bad == 0, f"нарушений: {bad}")
o = mw.pick(items, stats, set(), {}, [], "mix", n=3, rng=random.Random(5), today_iso=TODAY,
            recent_artists=["Artist1", "Artist2", "Artist3", "Artist4"])
check("учитывает, кто играл перед этим", not {artist(p) for p in o} & {"Artist1", "Artist2", "Artist3", "Artist4"})
two = {p: it for p, it in items.items() if it["a"] in ("Artist0", "Artist1")}
o = mw.pick(two, stats, set(), {}, [], "mix", n=20, rng=random.Random(3), today_iso=TODAY)
check("мало исполнителей — волна не встаёт", len(o) == 20)

# ---------- «Забытое»
o = mw.pick(items, stats, set(), {}, [], "calm", n=30, rng=random.Random(4), today_iso=TODAY)
share = kinds(o).count("old") / len(o)
check("«Забытое» — почти только давно не звучавшее", share >= 0.9, f"{share:.0%}")

# ---------- настроение сессии
def share_of(mood, who, runs=40, first=8):
    c = tot = 0
    for seed in range(runs):
        o = mw.pick(items, stats, set(), {}, [], "mix", n=first, rng=random.Random(100 + seed),
                    today_iso=TODAY, mood=mood)
        c += sum(1 for p in o if artist(p) == who)
        tot += len(o)
    return c / tot


base = share_of(None, "Artist3")
down = share_of(mw.mood_note(mw.mood_note({}, "Artist3", "Artist3 A", -1), "Artist3", "Artist3 B", -1), "Artist3")
up = share_of(mw.mood_note(mw.mood_note({}, "Artist3", "Artist3 A", +1), "Artist3", "Artist3 A", +1), "Artist3")
check("переключил дважды — исполнитель реже", down < base * 0.5, f"{base:.1%} → {down:.1%}")
check("дослушал дважды — исполнитель чаще", up > base * 1.5, f"{base:.1%} → {up:.1%}")
m = {}
for _ in range(10):
    mw.mood_note(m, "Artist3", "Artist3 A", -1)
check("даже после десяти пропусков исполнитель не пропадает насовсем",
      0.0 < mw.mood_factor(m, library.norm("Artist3"), library.norm("Artist3 A")) < 0.2)
check("чужих настроение не трогает", mw.mood_factor(m, library.norm("Artist5"), library.norm("Artist5 A")) == 1.0)
check("«неизвестный исполнитель» не штрафуется скопом",
      "a" not in mw.mood_note({}, library.UNKNOWN_ARTIST, "", -1))

# ---------- плавные переходы: следующий трек похож на предыдущий по звуку
import audiofeat as af  # noqa: E402

frng = random.Random(7)
feat = {}
for i, p in enumerate(items):                            # половина исполнителей «тяжёлые», половина «тихие»
    heavy = ARTISTS.index(items[p]["a"]) % 2 == 0
    e = (0.82 if heavy else 0.25) + frng.uniform(-0.08, 0.08)
    feat[p] = {"e": e, "p": (0.85 if heavy else 0.3) + frng.uniform(-0.08, 0.08),
               "b": (0.6 if heavy else 0.25) + frng.uniform(-0.05, 0.05), "t": 150.0 if heavy else 0.0}
is_heavy = lambda p: feat[p]["e"] > 0.55                 # noqa: E731
heavy_seed = next(p for p in items if is_heavy(p))
calm_seed = next(p for p in items if not is_heavy(p))


def jumps(use_flow, runs=30, n=20):
    j = tot = 0
    for seed in range(runs):
        o = mw.pick(items, stats, set(), {}, [heavy_seed], "mix", n=n, rng=random.Random(500 + seed), today_iso=TODAY,
                    feats=feat.get if use_flow else None, prev_path=heavy_seed)
        chain = [heavy_seed] + o
        j += sum(1 for a_, b_ in zip(chain, chain[1:]) if is_heavy(a_) != is_heavy(b_))
        tot += len(o)
    return j / tot


plain, smooth = jumps(False), jumps(True)
check("резких переходов «тяжёлое ↔ тихое» стало в разы меньше", smooth < plain * 0.3, f"{plain:.0%} → {smooth:.0%}")
calm = tot = 0
for seed in range(30):
    o = mw.pick(items, stats, set(), {}, [calm_seed], "mix", n=6, rng=random.Random(700 + seed), today_iso=TODAY,
                feats=feat.get, prev_path=calm_seed)
    calm += sum(1 for p in o if not is_heavy(p))
    tot += len(o)
check("после тихого — тихое", calm / tot >= 0.85, f"{calm / tot:.0%} тихого в следующих шести")
o = mw.pick(items, stats, set(), {}, [], "mix", n=20, rng=random.Random(1), today_iso=TODAY,
            feats=feat.get, prev_path=heavy_seed)
check("цикл «Микса» и разрядка при этом сохраняются", kinds(o) == ["known", "known", "new", "old"] * 5
      and all(artist(o[i]) not in [artist(x) for x in o[max(0, i - 4):i]] for i in range(len(o))))
half = {p: (feat[p] if i % 2 else None) for i, p in enumerate(items)}
o = mw.pick(items, stats, set(), {}, [], "mix", n=40, rng=random.Random(2), today_iso=TODAY,
            feats=half.get, prev_path=heavy_seed)
check("неразобранные треки тоже попадают в волну", len(o) == 40 and any(half[p] is None for p in o))
only_calm = {p: it for p, it in items.items() if not is_heavy(p)}
o = mw.pick(only_calm, stats, set(), {}, [], "mix", n=10, rng=random.Random(3), today_iso=TODAY,
            feats=feat.get, prev_path=heavy_seed)
check("похожего нет — волна всё равно играет", len(o) == 10)

# ---------- время суток: утром одно, вечером другое (после двух недель истории)
tstats = {p: dict(v) for p, v in stats.items()}
for p, v in tstats.items():
    morning = ARTISTS.index(items[p]["a"]) < 6           # первых шестерых слушал утром, остальных вечером
    v["hp"] = [0.0, 3000.0, 0.0, 300.0] if morning else [0.0, 300.0, 0.0, 3000.0]
is_morning = lambda p: ARTISTS.index(items[p]["a"]) < 6  # noqa: E731


def morning_share(hour, since):
    c = tot = 0
    for seed in range(40):
        o = mw.pick(items, tstats, set(), {}, [], "fav", n=8, rng=random.Random(900 + seed), today_iso=TODAY,
                    hour=hour, tod_since=since)
        c += sum(1 for p in o if is_morning(p))
        tot += len(o)
    return c / tot


m_am, m_pm = morning_share(8, "2026-10-01"), morning_share(21, "2026-10-01")
check("утром — больше «утренних» исполнителей, вечером — меньше", m_am > 0.6 and m_pm < 0.4, f"{m_am:.0%} / {m_pm:.0%}")
young = morning_share(8, "2026-11-08")
check("истории меньше двух недель — время суток не влияет", abs(young - 0.5) < 0.1, f"{young:.0%}")
check("без статистики по часам — не влияет", mw.tod_table(items, stats, 8, "2026-10-01", TODAY) == {})

import stats as statsmod  # noqa: E402
import tempfile  # noqa: E402
import datetime as _d  # noqa: E402
st = statsmod.Stats(os.path.join(tempfile.mkdtemp(), "stats.json"))
st.add_time("x", 60.0, "T", "A", today=_d.date(2026, 11, 1), hour=7)
st.add_time("x", 30.0, "T", "A", today=_d.date(2026, 11, 2), hour=23)
check("статистика пишет время суток", st.data["tracks"]["x"]["hp"] == [0.0, 60.0, 0.0, 30.0]
      and st.data["hp_since"] == "2026-11-01", st.data["tracks"]["x"].get("hp"))

# ---------- подпись «почему этот трек»
why = {}
o = mw.pick(items, stats, {some[0]}, {}, [], "mix", n=40, rng=random.Random(11), today_iso=TODAY, reasons=why)
check("подпись есть у каждого трека", set(why) == set(o) and all(why.values()))
ko = dict(zip(o, kinds(o)))
check("у забытого — «давно не слушал»", all(why[p].startswith("давно не слушал") for p in o if ko[p] == "old"),
      next((why[p] for p in o if ko[p] == "old"), ""))
check("у нового — «новое…» или «ещё не слушал»",
      all(why[p] in ("новое от любимого исполнителя", "ещё не слушал") for p in o if ko[p] == "new"))
seedp = some[0]
mood = mw.mood_note({}, items[seedp]["a"], items[seedp]["al"], +2.0)
mood["seed"] = library.norm(items[seedp]["a"])
why = {}
o = mw.pick(items, stats, set(), {}, [seedp], "mix", n=10, rng=random.Random(12), today_iso=TODAY,
            mood=mood, recent_artists=[], reasons=why)
same = [p for p in o if items[p]["a"] == items[seedp]["a"]]
check("волна от трека: тот же исполнитель идёт сразу и ещё раз позже", artist(o[0]) == artist(seedp) and len(same) >= 2,
      [artist(p) for p in o])
check("…и подписан «тот же исполнитель»", all(why[p] == "тот же исполнитель" for p in same))
check("…но не только он", len({artist(p) for p in o}) >= 5)
why = {}
o = mw.pick(items, tstats, set(), {}, [], "fav", n=10, rng=random.Random(13), today_iso=TODAY, hour=8,
            tod_since="2026-10-01", reasons=why)
check("подпись про время суток", any(v == "обычно слушаешь утром" for v in why.values()), sorted(set(why.values())))

# ---------- «не то» дважды — трек больше не попадается
ban = next(iter(items))
o = mw.pick(items, stats, set(), {ban: 2}, [], "mix", n=120, rng=random.Random(9), today_iso=TODAY)
check("дважды «не то» — навсегда из волны", ban not in o and len(o) == 119)
o = mw.pick(items, stats, set(), {}, list(items), "mix", n=10, rng=random.Random(9), today_iso=TODAY)
check("всё переслушано — круг начинается заново", len(o) == 10)

# ---------- короткие звуки (уведомления, эффекты) волна не ставит
snd = dict(items)
shorts = [os.path.normpath(f"/m/sfx/{k}.wav") for k in range(30)]
for k, p in enumerate(shorts):
    snd[p] = {"t": f"beep{k}", "a": "SFX", "al": "", "d": 2.0}
snd[os.path.normpath("/m/new/unknown.mp3")] = {"t": "U", "a": "New", "al": "", "d": 0}
o = mw.pick(snd, stats, set(), {}, [], "new", n=200, rng=random.Random(5), today_iso=TODAY)
check("звуки по 2 с в волну не попадают", not set(shorts) & set(o), len(o))
check("длительность ещё не известна — трек не выкидывается", os.path.normpath("/m/new/unknown.mp3") in o)
check("короткое — только меньше 20 с", mw.too_short({"d": 2.0}) and mw.too_short({"d": 19.9})
      and not mw.too_short({"d": 20.0}) and not mw.too_short({}) and not mw.too_short(None))

# ---------- настройка: занятие, настроение, язык
check("настройка: неизвестное — «любое»", mw.tune_of({"act": "zzz", "mood": "up"}) == {"act": "any", "mood": "up", "lang": "any"})
check("подпись настройки", mw.tune_text({"act": "sport", "mood": "up", "lang": "ru"}) == "ТРЕНИРУЮСЬ · БОДРОЕ · РУССКИЙ"
      and mw.tune_text({}) == "" and not mw.tune_active(None) and mw.tune_active({"lang": "none"}))
loud = {"e": 0.85, "p": 0.8, "b": 0.6, "t": 140.0}
quiet = {"e": 0.15, "p": 0.1, "b": 0.3, "t": 0.0}
check("спорт: громкое подходит, тихое — нет", mw.sound_fit("sport", loud) > 0.9 and mw.sound_fit("sport", quiet) < 0.1,
      (mw.sound_fit("sport", loud), mw.sound_fit("sport", quiet)))
check("сон: наоборот", mw.sound_fit("sleep", quiet) > 0.9 and mw.sound_fit("sleep", loud) < 0.1)
check("темп вдвое (70 вместо 140) — то же самое", mw.sound_fit("sport", dict(loud, t=70.0)) > 0.9)
check("звук не разобран — по названию", mw.sound_fit("sleep", None, "Rain Piano") > mw.sound_fit("sleep", None, "Song")
      > mw.sound_fit("sleep", None, "Phonk Remix"))
check("язык", mw.lang_of("Кукушка", "Кино") == "ru" and mw.lang_of("Numb", "Linkin Park") == "foreign"
      and mw.lang_of("Theme (Instrumental)", "X") == "none" and mw.lang_of("Song", "Ария") == "ru")

tu = dict(items)
feat = {}
for i, p in enumerate(list(items)):
    feat[p] = loud if i % 2 else quiet
o = mw.pick(tu, stats, set(), {}, [], "mix", n=30, rng=random.Random(3), today_iso=TODAY,
            mood={"tune": {"act": "sport"}}, feats=feat.get)
check("«тренируюсь» — почти всё громкое", sum(feat[p] is loud for p in o) >= 27, sum(feat[p] is loud for p in o))
o = mw.pick(tu, stats, set(), {}, [], "mix", n=30, rng=random.Random(3), today_iso=TODAY,
            mood={"tune": {"mood": "calm"}}, feats=feat.get)
check("«спокойное» — почти всё тихое", sum(feat[p] is quiet for p in o) >= 27, sum(feat[p] is quiet for p in o))
ru = dict(items)
rus = [os.path.normpath(f"/m/ru/{k}.mp3") for k in range(8)]
for k, p in enumerate(rus):
    ru[p] = {"t": f"Песня {k}", "a": "Группа", "al": "", "d": 200.0}
o = mw.pick(ru, stats, set(), {}, [], "mix", n=8, rng=random.Random(4), today_iso=TODAY, mood={"tune": {"lang": "ru"}})
check("язык «русский» — только русское", sorted(o) == sorted(rus), o)
o = mw.pick(items, stats, set(), {}, [], "mix", n=5, rng=random.Random(4), today_iso=TODAY, mood={"tune": {"lang": "ru"}})
check("русского нет совсем — волна не молчит", len(o) == 5)

# ---------- репит, находки, перелистывания
base = {"plays": 5, "sec": 600.0, "last": "2026-11-10"}
aff = {}
w0 = mw.weight("x", {}, "mix", {"x": base}, aff, set(), {}, TODAY)
wr = mw.weight("x", {}, "mix", {"x": dict(base, r=8)}, aff, set(), {}, TODAY)
wf = mw.weight("x", {}, "mix", {"x": dict(base, wf=1)}, aff, set(), {}, TODAY)
wf1 = mw.weight("x", {}, "mix", {"x": {"plays": 1, "sec": 40.0, "last": "2026-11-10", "wf": 1}}, aff, set(), {}, TODAY)
ws = mw.weight("x", {}, "mix", {"x": dict(base, sk=3)}, aff, set(), {}, TODAY)
check("на репите — чаще", wr > w0 * 1.5, (w0, wr))
check("находка волны, которую дослушиваешь — чаще", wf > w0 * 1.4)
check("находка, которую раз послушал и бросил — не считается",
      not mw.found({"plays": 1, "sec": 40.0, "wf": 1}) and mw.found({"plays": 2, "sec": 40.0, "wf": 1}))
check("часто перелистываешь — реже", ws < w0 * 0.4, (w0, ws))
why = {}
rp = next(iter(items))
rst = dict(stats)
rst[rp] = dict(stats.get(rp) or {}, plays=9, sec=2000.0, r=5, last="2026-11-12")
mw.pick({rp: items[rp]}, rst, set(), {}, [], "fav", n=1, rng=random.Random(1), today_iso=TODAY, reasons=why)
check("подпись «крутил на репите»", why.get(rp) == "крутил на репите", why)

# ---------- волна от исполнителя / альбома / плейлиста
al_paths = [p for p in items if items[p]["al"] == "Artist3 A"]
o = mw.pick(items, stats, set(), {}, [], "mix", n=12, rng=random.Random(2), today_iso=TODAY,
            mood={"seeds": ["artist3"], "seed_al": ["artist3 a"]}, reasons=(why := {}))
check("волна от альбома: его исполнитель через каждые 2–3 трека, треки альбома тоже",
      sum(p in al_paths for p in o) >= 2 and sum(artist(p) == "Artist3" for p in o) >= 4, [artist(p) for p in o])
check("…подпись «с того же альбома»", any(why[p] == "с того же альбома" for p in o if p in al_paths))
seeds = ["artist1", "artist5", "artist9"]
o = mw.pick(items, stats, set(), {}, [], "mix", n=20, rng=random.Random(2), today_iso=TODAY, mood={"seeds": seeds})
hit = sum(library.norm(artist(p)) in seeds for p in o)
check("волна от плейлиста: его исполнители часто, но не только они", 8 <= hit < 20, hit)

print("ИТОГ:", "ошибок нет" if not fails else f"ошибки: {fails}")
sys.exit(1 if fails else 0)
