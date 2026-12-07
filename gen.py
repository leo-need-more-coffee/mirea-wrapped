#!/usr/bin/env python3
"""Итоги года в универе по данным Пульса РТУ МИРЭА (pulse.mirea.ru).

Собирает data.js для index.html: посещаемость по каждой паре, оценки, пересдачи.
Нужны только Python 3.8+ и кука от Пульса (как её достать, см. README.md).

    python3 gen.py --cookie cookie.txt --out site

Ничего не отправляет, кроме запросов к pulse.mirea.ru с вашей кукой.
"""
import argparse, collections, datetime as dt, json, os, shutil, sys, time, urllib.request

ap = argparse.ArgumentParser(description='Итоги года по Пульсу РТУ МИРЭА')
ap.add_argument('--cookie', help='файл со значением куки Pulse.Auth.Cookie (можно с префиксом "Pulse.Auth.Cookie=")')
ap.add_argument('--cookie-env', help='имя переменной окружения с кукой (для серверного режима)')
ap.add_argument('--json-stdout', action='store_true', help='вернуть рассчитанные данные JSON в stdout, не создавая сайт')
ap.add_argument('--student', help='id студента (по умолчанию определяется сам)')
ap.add_argument('--out', default='site', help='папка сайта (туда же положите index.html и fonts/)')
_t = dt.date.today()
ap.add_argument('--year', type=int, default=_t.year if _t.month >= 7 else _t.year - 1, help='календарный год итогов (по умолчанию текущий, а до июля прошлый)')
ap.add_argument('--group', help='группа для плашки (по умолчанию из Пульса; пустая строка — без группы)')
ap.add_argument('--gender', choices=['m', 'f'], default='m', help='род в текстах: m — «пришёл», f — «пришла»')
ap.add_argument('--music', help='папка с mp3 (до 5 штук, «Исполнитель - Название.mp3», рядом можно .jpg с тем же именем)')
ap.add_argument('--skip', action='append', default=[], help='не считать дисциплину (можно несколько раз), Военная кафедра пропускается и так')
ap.add_argument('--with-military', action='store_true', help='считать и военную кафедру (по умолчанию её пары не учитываются)')
A = ap.parse_args()

if A.cookie_env:
    COOKIE = os.environ.get(A.cookie_env, '').strip()
elif A.cookie:
    COOKIE = open(A.cookie).read().strip()
else:
    ap.error('нужен --cookie или --cookie-env')
if not COOKIE:
    ap.error('кука пустая')
if not COOKIE.startswith('Pulse.Auth.Cookie='):
    COOKIE = 'Pulse.Auth.Cookie=' + COOKIE
OUT, YEAR = A.out, A.year
if not A.json_stdout:
    os.makedirs(OUT, exist_ok=True)
API = 'https://pulse.mirea.ru/'
MSK = dt.timezone(dt.timedelta(hours=3))
NOW = time.time()
Y0 = dt.datetime(YEAR, 1, 1, tzinfo=MSK).timestamp()
Y1 = dt.datetime(YEAR + 1, 1, 1, tzinfo=MSK).timestamp()


# ---------- protobuf без схемы (gRPC-web)
def varint(b, i):
    r = s = 0
    while True:
        x = b[i]; i += 1; r |= (x & 0x7f) << s; s += 7
        if x < 128: return r, i

def enc_varint(n):
    o = b''
    while True:
        x = n & 0x7f; n >>= 7
        if n: o += bytes([x | 0x80])
        else: return o + bytes([x])

def fields(b):
    i = 0; o = []
    while i < len(b):
        k, i = varint(b, i); f, t = k >> 3, k & 7
        if t == 0: v, i = varint(b, i)
        elif t == 2: l, i = varint(b, i); v = b[i:i + l]; i += l
        elif t == 1: v = b[i:i + 8]; i += 8
        elif t == 5: v = b[i:i + 4]; i += 4
        else: raise ValueError(t)
        o.append((f, v))
    return o

def g(b, f): return [v for k, v in fields(b) if k == f]
def g1(b, *path, default=None):
    for f in path:
        v = g(b, f) if isinstance(b, bytes) else []
        if not v: return default
        b = v[0]
    return b
def s(b): return b.decode() if isinstance(b, bytes) else b
def strf(f, v): v = v.encode(); return enc_varint(f << 3 | 2) + enc_varint(len(v)) + v
def msg(f, b): return enc_varint(f << 3 | 2) + enc_varint(len(b)) + b

def call(method, body):
    req = urllib.request.Request(API + method, data=b'\0' + len(body).to_bytes(4, 'big') + body, method='POST',
                                 headers={'content-type': 'application/grpc-web+proto', 'x-grpc-web': '1', 'Cookie': COOKIE})
    try:
        raw = urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:
        print(f'  {method.split("/")[-1]}: {e}', file=sys.stderr)
        return None
    if len(raw) < 5 or raw[0] & 0x80:
        return None
    return raw[5:5 + int.from_bytes(raw[1:5], 'big')]


# кто я: id человека из GetMeInfo, по нему студенческие записи (берём активную)
STUDENT, GROUP = (A.student or '').strip(), A.group
if not STUDENT or GROUP is None:
    me = call('rtu_tc.rtu_attend.app.UserService/GetMeInfo', b'')
    if me and not g(me, 1) and g(me, 2): sys.exit('Кука протухла: Пульс просит войти заново. Запусти wrapped.py, он попросит логин и код.')
    hid = s(g1(me, 1, 1, 1, default=b'')) if me else ''
    st = call('rtu_tc.student.api.StudentService/GetStudentsOfHuman', strf(1, hid)) if hid else None
    recs = [(s(g1(r, 1, 2, default=b'')), s(g1(r, 2, 2, default=b'')), s(g1(r, 3, 2, default=b''))) for r in g(st, 1)] if st else []
    if not recs and not STUDENT:
        sys.exit('Пульс не отдал данные о студенте: кука протухла или это не студенческий аккаунт.')
    if recs:
        rec = next((r for r in recs if r[2] == 'активный'), recs[-1])
        if not STUDENT: STUDENT = rec[0]
        if GROUP is None: GROUP = rec[1]
GROUP = GROUP or ''

print('учебный план…')
terms = call('rtu_tc.student.api.StudentService/GetStudentTermPlansWithDisciplines', strf(1, STUDENT))
if not terms:
    sys.exit('Пульс не отдал учебный план: кука протухла или id студента неверный (см. README).')

STATUS = {'Present': 'p', 'Absent': 'a', 'ExcusedAbsence': 'e'}
lessons, results = [], []
ndisc = sum(len(g(t, 2)) for t in g(terms, 1)); k = 0
for t in g(terms, 1):
    sem = g1(t, 1)
    for d in g(t, 2):
        k += 1
        did = s(g1(d, 1, 1)); name = s(g1(d, 1, 2))
        print(f'\r  журналы {k}/{ndisc}', end='', file=sys.stderr)
        plan = next((X for X in g(d, 2) if g(X, 4) and g(X, 5)), None)
        for X in g(d, 2):
            for r in g(X, 3):
                date = g1(r, 5)
                results.append({
                    'sem': sem, 'name': name, 'grade': s(g1(r, 2, default=b'')), 'kind': s(g1(r, 4, 3, default=b'')),
                    'date': '%04d-%02d-%02d' % (g1(date, 1), g1(date, 2), g1(date, 3)) if date else None,
                    'teacher': s(g1(r, 7, 1, default=b'')), 'score': g1(r, 3, 1, default=0),
                    'ylab': s(g1(X, 4, 2, default=b'')),
                })
        if name in A.skip or (not A.with_military and name.lower().startswith(('военная кафедра', 'военный учебный центр', 'военная подготовка'))) or not plan:
            continue
        req = strf(1, STUDENT) + strf(2, did) + msg(4, strf(1, s(g1(plan, 4, 1))) + strf(2, s(g1(plan, 5, 1))))
        body = call('rtu_tc.attendance.api.AttendanceService/GetStudentAttendancesOfDisciplineInVisitingLog', req)
        if not body:
            continue
        for L in g(body, 4):
            les = g1(L, 2, 2, default=b'')
            st = s(g1(L, 1, 1, default=b'')).split('|')[-1]
            lessons.append((g1(les, 2, 1, default=0), g1(les, 3, 1, default=0), STATUS.get(st, 'n'),
                            s(g1(les, 10, 2, default=b'')), name, sem, s(g1(les, 1, default=b'')),
                            bool(g1(les, 7, default=0))))  # поле 7: isOnline, дистанционная пара
print(file=sys.stderr)

# у сквозных предметов одна и та же пара может прийти в двух семестрах
seen = set(); uniq = []
for l in sorted(lessons):
    if l[6] and l[6] in seen: continue
    seen.add(l[6]); uniq.append(l)
lessons = uniq
past = [l for l in lessons if l[0] < NOW]
yr = [l for l in past if Y0 <= l[0] < Y1]
if not yr:
    sys.exit(f'За {YEAR} год в журналах нет ни одной прошедшей пары.')
loc = lambda ts: dt.datetime.fromtimestamp(ts, MSK)
fmtd = lambda ts: loc(ts).strftime('%d.%m') if ts else None

def summ(ls):
    c = collections.Counter(l[2] for l in ls)
    return {'total': len(ls), 'present': c['p'], 'absent': c['a'], 'excused': c['e']}

Yr = summ(yr)
months = [[0, 0] for _ in range(12)]
for l in yr: months[loc(l[0]).month - 1][0 if l[2] == 'p' else 1] += 1
slots = collections.OrderedDict()
for l in sorted(yr, key=lambda l: loc(l[0]).strftime('%H:%M')):
    slots.setdefault(loc(l[0]).strftime('%H:%M'), [0, 0])[0 if l[2] == 'p' else 1] += 1
WD = ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс']
wdays = {w: [0, 0] for w in WD}
for l in yr: wdays[WD[loc(l[0]).weekday()]][0 if l[2] == 'p' else 1] += 1
types = collections.Counter((l[3], l[2] == 'p') for l in yr)

pres = [l for l in yr if l[2] == 'p']
first = pres[0] if pres else None
# серии рвём на каникулах: если между соседними учебными днями больше 3 недель,
# это уже другой семестр, и лето/зимние каникулы не склеивают два прогула в один
BREAK = 21
run = best = 0; best_end = None; prev = None
for l in yr:
    d = loc(l[0]).date()
    if prev and (d - prev).days > BREAK: run = 0
    prev = d
    if l[2] == 'p': run = 0
    else:
        run += 1
        if run > best: best, best_end = run, l[0]
alldays = sorted({loc(l[0]).date() for l in yr})
pdays = sorted({loc(l[0]).date() for l in pres})
# дни, когда ты был хотя бы на одной очной паре (дистант из дома в «доехал до универа» не считается)
pdays_off = sorted({loc(l[0]).date() for l in pres if not l[7]})
online = [l for l in yr if l[7]]
# самый длинный перерыв считаем в учебных днях (дни, когда в расписании были пары),
# чтобы каникулы и праздники не засчитывались как прогул
att = set(pdays); gap_run = []; cur = []; prev = None
for d in alldays:
    if prev and (d - prev).days > BREAK: cur = []
    prev = d
    if d in att: cur = []
    else:
        cur.append(d)
        if len(cur) > len(gap_run): gap_run = list(cur)
full_days = [d for d in alldays if all(l[2] == 'p' for l in yr if loc(l[0]).date() == d)]

by_disc = collections.defaultdict(lambda: [0, 0])
for l in yr:
    x = by_disc[(l[4], l[5])]; x[0] += l[2] == 'p'; x[1] += 1
subjects = sorted(([n, sem, p, t] for (n, sem), (p, t) in by_disc.items()), key=lambda x: (-x[2] / max(x[3], 1), -x[2]))
by_all = collections.defaultdict(lambda: [0, 0, set()])
for l in past:
    x = by_all[l[4]]; x[0] += l[2] == 'p'; x[1] += 1; x[2].add(l[5])
subjects_all = sorted(([n, sorted(v[2]), v[0], v[1]] for n, v in by_all.items()), key=lambda x: (-x[2] / max(x[3], 1), -x[2]))

sems = []
for sem in sorted({l[5] for l in past}):
    x = summ([l for l in past if l[5] == sem]); x['sem'] = sem
    x['from'] = min(loc(l[0]) for l in past if l[5] == sem).strftime('%m.%Y'); sems.append(x)

# весенний и осенний семестры этого года
def part(ls):
    if not ls: return None
    sem = collections.Counter(l[5] for l in ls).most_common(1)[0][0]
    x = summ([l for l in ls if l[5] == sem]); x['sem'] = sem; return x
spring = part([l for l in yr if loc(l[0]).month <= 7])
autumn = part([l for l in yr if loc(l[0]).month >= 8])

# оценки года; «в сессию» = зимняя до 7 февраля, летняя с 20 мая до 10 июля своего учебного года
def in_session(r):
    if not r['date'] or not r['ylab'] or '/' not in r['ylab']: return True
    y1, y2 = map(int, r['ylab'].split('/'))
    d = dt.date.fromisoformat(r['date'])
    if r['sem'] % 2: return dt.date(y1, 12, 1) <= d <= dt.date(y2, 2, 7)
    return dt.date(y2, 5, 20) <= d <= dt.date(y2, 7, 10)
res_y = [dict(r, late=not in_session(r)) for r in results if r['date'] and r['date'].startswith(str(YEAR))]
debts = [r for r in results if r['grade'] and not r['score'] and r['kind'] != 'КР'
         and not any(x['name'] == r['name'] and x['kind'] == r['kind'] and x['score'] and (x['date'] or '') > (r['date'] or '') for x in results)]
retakes = []
rb = call('rtu_tc.student.api.StudentService/GetStudentDebtRetakes', b'')
if rb:
    for r in g(rb, 1):
        ts = g1(r, 3, 1, 1, default=0); te = g1(r, 3, 2, 1, default=0)
        retakes.append({'name': s(g1(r, 2)), 'at': loc(ts).strftime('%d.%m.%Y %H:%M') if ts else None,
                        'end': loc(te).strftime('%H:%M') if te else None, 'room': s(g1(r, 3, 3, default=b''))})
KS = ('Э', 'ЗАЧ', 'ЗД')
exams = []
for sem in sorted({r['sem'] for r in results}):
    ex = [r for r in results if r['sem'] == sem and r['kind'] in KS]
    ok = [r for r in ex if r['score']]
    if ok or ex and any(r['grade'] for r in ex):
        exams.append({'sem': sem, 'total': len([r for r in ex if r['grade']]), 'session': sum(in_session(r) for r in ok),
                      'late': sum(not in_session(r) for r in ok), 'noshow': len([r for r in ex if r['grade'] and not r['score']])})
ex_late = [r for r in results if r['kind'] in KS and r['score'] and not in_session(r)]
latest = None
if ex_late:
    def lag(r):
        y2 = int(r['ylab'].split('/')[1]); end = dt.date(y2, 1, 31) if r['sem'] % 2 else dt.date(y2, 6, 30)
        return (dt.date.fromisoformat(r['date']) - end).days
    r = max(ex_late, key=lag)
    latest = {'name': r['name'], 'kind': r['kind'], 'date': r['date'], 'sem': r['sem'], 'grade': r['grade'], 'days': lag(r)}

# музыка (необязательно)
clips = {}
if A.music and os.path.isdir(A.music):
    os.makedirs(os.path.join(OUT, 'clips'), exist_ok=True)
    for i, f in enumerate(sorted(x for x in os.listdir(A.music) if x.lower().endswith('.mp3'))[:5]):
        base = f[:-4]; artist, _, title = base.partition(' - ')
        if not title: artist, title = '', base
        shutil.copy(os.path.join(A.music, f), os.path.join(OUT, 'clips', f't{i}.mp3'))
        cover = None
        for ext in ('.jpg', '.jpeg', '.png'):
            if os.path.exists(os.path.join(A.music, base + ext)):
                cover = f'clips/t{i}{ext}'; shutil.copy(os.path.join(A.music, base + ext), os.path.join(OUT, cover)); break
        clips[f't{i}'] = {'src': f'clips/t{i}.mp3', 'title': title, 'artist': artist, 'cover': cover}

# «Мой пропуск»: турникеты. Пульс отдаёт по дням первый вход, последний выход и часы внутри;
# запрашиваем помесячно (большие диапазоны сервер режет). Истории обычно с осени 2024.
def acs_stats():
    import struct
    me = call('rtu_tc.rtu_attend.app.UserService/GetMeInfo', b'')
    hid = s(g1(me, 1, 1, 1, default=b'')) if me else ''
    if not hid: return None
    ts = lambda f, v: msg(f, enc_varint(1 << 3) + enc_varint(v))
    first_sem = min((l[0] for l in lessons), default=Y0)
    y, m = loc(first_sem).year, loc(first_sem).month
    days = []
    while dt.datetime(y, m, 1, tzinfo=MSK).timestamp() < NOW:
        a = int(dt.datetime(y, m, 1, tzinfo=MSK).timestamp()); y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        b = int(dt.datetime(y, m, 1, tzinfo=MSK).timestamp()) - 1
        r = call('rtu_tc.rtu_attend.humanpass.HumanPassService/GetHumanAcsAttendanceStats', strf(1, hid) + msg(2, ts(1, a) + ts(2, b)) + enc_varint(3 << 3) + enc_varint(1))
        for d in (g(r, 3) if r else []):
            st, en = g1(d, 1, 1), g1(d, 2, 1)
            hv = g1(d, 3)
            if st and en: days.append((st, en, struct.unpack('<d', hv)[0] if isinstance(hv, bytes) and len(hv) == 8 else (en - st) / 3600))
    if not days: return None
    days.sort()
    dy = [d for d in days if Y0 <= d[0] < Y1]
    inside = [l for l in yr if l[2] == 'a' and not l[7] and any(st <= l[0] + 900 and en >= l[1] - 900 for st, en, _ in dy)]
    longest = max(dy, key=lambda d: d[2]) if dy else None
    early = min(dy, key=lambda d: loc(d[0]).time()) if dy else None
    late_ = max(dy, key=lambda d: loc(d[1]).time()) if dy else None
    gset = set(gap_run)
    return {'days': len(dy), 'hours': round(sum(d[2] for d in dy)), 'inside_skips': len(inside), 'gap_days': sum(loc(d[0]).date() in gset for d in dy),
            'longest': longest and {'date': loc(longest[0]).strftime('%d.%m'), 'hours': round(longest[2], 1)},
            'earliest': early and loc(early[0]).strftime('%H:%M'), 'latest': late_ and loc(late_[1]).strftime('%H:%M'),
            'all_days': len(days), 'all_hours': round(sum(d[2] for d in days)), 'since': loc(days[0][0]).strftime('%m.%Y')}

print('турникеты…')
try: acs = acs_stats()
except Exception as e: print(f'  турникеты не получились: {e}', file=sys.stderr); acs = None

W = {
    'year': YEAR, 'generated': dt.datetime.now(MSK).strftime('%d.%m.%Y %H:%M'), 'group': GROUP, 'gender': A.gender,
    'year_att': Yr, 'hours_present': round(sum(l[1] - l[0] for l in pres) / 3600, 1),
    'hours_absent': round(sum(l[1] - l[0] for l in yr if l[2] != 'p') / 3600),
    'months': months, 'slots': [[k, *v] for k, v in slots.items()], 'wdays': [[k, *v] for k, v in wdays.items()],
    'types': {'lk': [types[('ЛК', True)], types[('ЛК', True)] + types[('ЛК', False)]],
              'pr': [types[('ПР', True)], types[('ПР', True)] + types[('ПР', False)]]},
    'first': first and {'name': first[4], 'at': loc(first[0]).strftime('%d.%m %H:%M'), 'type': first[3], 'online': first[7]},
    'absent_run': best, 'gap_study': len(gap_run), 'gap_from': gap_run[0].strftime('%d.%m') if gap_run else None,
    'gap_to': gap_run[-1].strftime('%d.%m') if gap_run else None, 'gap_from_start': bool(gap_run) and gap_run[0] == alldays[0],
    'present_days': len(pdays), 'present_days_off': len(pdays_off),
    'hours_present_off': round(sum(l[1] - l[0] for l in pres if not l[7]) / 3600, 1),
    'online': {'total': len(online), 'present': sum(l[2] == 'p' for l in online), 'lk': sum(l[3] == 'ЛК' for l in online)}, 'study_days': len(alldays), 'full_days': len(full_days),
    'subjects': subjects, 'subjects_all': subjects_all, 'sems': sems, 'spring': spring, 'autumn': autumn,
    'results': sorted(res_y, key=lambda r: r['date']), 'debts': debts, 'retakes': retakes,
    'marks_y': {m: ''.join(l[2] for l in yr if loc(l[0]).month == m) for m in range(1, 13) if any(loc(l[0]).month == m for l in yr)},
    'all_time': summ(past), 'acs': acs, 'exams': exams, 'exam_latest': latest, 'clips': clips,
}
if A.json_stdout:
    print('WRAPPED_JSON=' + json.dumps(W, ensure_ascii=False, separators=(',', ':')))
else:
    open(os.path.join(OUT, 'data.js'), 'w', encoding='utf-8').write('window.W=' + json.dumps(W, ensure_ascii=False) + ';\n')
    here = os.path.dirname(os.path.abspath(__file__))
    for f in ('index.html',):
        if os.path.abspath(OUT) != here: shutil.copy(os.path.join(here, f), os.path.join(OUT, f))
    if os.path.abspath(OUT) != here:
        shutil.copytree(os.path.join(here, 'fonts'), os.path.join(OUT, 'fonts'), dirs_exist_ok=True)
    print(f'готово: {OUT}/  ·  {YEAR}: {Yr["present"]} из {Yr["total"]} пар  ·  за всё время: {W["all_time"]["present"]} из {W["all_time"]["total"]}')
