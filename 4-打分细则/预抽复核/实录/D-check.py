"""Python 3.9: python3 -I -B check.py (run beside both inputs).
Fixed transcription for these exact bytes. Never submit exam text to SQLite.
"""
import datetime
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict, namedtuple
from contextlib import closing
from pathlib import Path


def require(ok):
    if not ok:
        raise ValueError('Input or proof condition changed; review required')


def verify(name, digest):
    h = hashlib.sha256()
    with open(name, 'rb') as stream:
        for block in iter(lambda: stream.read(65536), b''):
            h.update(block)
    require(h.hexdigest() == digest)


verify('exam.json', '52e361f2a10fc5b33bba9336cdbb359ebc8bf202b5cac401cf03bdd9da212e28')
verify('base.sqlite', 'a9e7d92a47c0d247d76a7a4acd76a4764f430f4d711e9e6809f399a9bf72322d')
paper = json.loads(Path('exam.json').read_text('utf-8'))
School = namedtuple('School', 'name county charter magnet city offered served funding opened closed virtual number')
Food = namedtuple('Food', 'enroll age free meals provision low high district funding county kind subsidized')
Sat = namedtuple('Sat', 'high tested name math writing')


def index(rows, record):
    out = {}
    for code, *values in rows:
        require(type(code) is str and code not in out)
        out[code] = record(*values)
    return out


with closing(sqlite3.connect('file:base.sqlite?immutable=1&mode=ro', uri=True)) as db:
    S = index(db.execute('''SELECT CDSCode, School, County, Charter, Magnet, City,
        GSoffered, GSserved, FundingType, OpenDate, ClosedDate, Virtual, CharterNum FROM schools'''), School)
    F = index(db.execute('''SELECT CDSCode, [Enrollment (K-12)], [Enrollment (Ages 5-17)],
        [Free Meal Count (K-12)], [Free Meal Count (Ages 5-17)], [NSLP Provision Status],
        [Low Grade], [High Grade], [District Name], [Charter Funding Type], [County Name],
        [School Type], [FRPM Count (Ages 5-17)] FROM frpm'''), Food)
    T = index(db.execute('SELECT cds, NumGE1500, NumTstTakr, sname, AvgScrMath, AvgScrWrite FROM satscores'), Sat)

# PARSE_DECLTYPES lets us test the declared type without requesting any
# schema dump or applying predicates in SQLite. DATE has NUMERIC affinity.
# This second connection sees markers, not converted Python date objects.
date_marker = object()
sqlite3.register_converter('DATE', lambda raw: date_marker)
with closing(sqlite3.connect('file:base.sqlite?immutable=1&mode=ro', uri=True,
                             detect_types=sqlite3.PARSE_DECLTYPES)) as types_db:
    check_dates = list(types_db.execute('SELECT OpenDate, ClosedDate FROM schools'))
    for column in zip(*check_dates):
        require(any(x is date_marker for x in column) and all(x is None or x is date_marker for x in column))
print('declared DATE; non-NULL open/closed', *(sum(x is date_marker for x in column) for column in zip(*check_dates)))
print('unique keys S/F/T', len(S), len(F), len(T))
for field in ['enroll', 'age', 'free', 'meals', 'subsidized']:
    vals = [getattr(f, field) for f in F.values()]
    require(all(v is None or type(v) is float for v in vals))
    print(field, 'REAL/NULL', len(vals) - vals.count(None), vals.count(None))
for t in T.values():
    require(all(v is None or type(v) is int for v in (t.high, t.tested, t.math, t.writing)))
for s in S.values():
    require(all(v is None or type(v) is int for v in (s.magnet, s.charter)))
    for date in (s.opened, s.closed):
        if date is not None:
            require(datetime.date.fromisoformat(date).isoformat() == date)
sf = [(i, S[i], f) for i, f in F.items() if i in S]
ft = [(i, f, T[i]) for i, f in F.items() if i in T]
st = [(i, s, T[i]) for i, s in S.items() if i in T]


def gt(x, threshold):
    return x is not None and x > threshold


def ratio(num, den, scale=1.0):
    if num is not None and den:
        return float(num) * scale / den
    return None


def bag(rows):
    return Counter(tuple(round(v, 6) if type(v) is float else v for v in row) for row in rows)


seen = set()
points = [0, 0]


def assess(n, gold, j, k, by_id=False):
    # For identical ordered projections, same joined keys imply same projected bag;
    # different cardinalities suffice to refute equality. Never infer failure from
    # different keys alone. No street, ZIP or telephone values are needed.
    require(str(n) not in seen)
    seen.add(str(n))
    g = bag(gold)
    result = []
    for side, candidate in enumerate((j, k)):
        same = g == bag(candidate)
        require(not by_id or same or len(gold) != len(candidate))
        points[side] += int(same)
        result.append('=' if same else '!=')
    print(n, 'rows G/J/K', len(gold), len(j), len(k), 'J/K', *result)


local = [(i, f.enroll - f.age) for i, s, f in sf if s.funding == 'Locally funded' and f.age is not None]
mean = sum(v for _, v in local) / len(local)
print('28 non-NULL count, mean', len(local), mean)
rows = [(i,) for i, v in local if v > mean]
assess(28, rows, rows, rows, True)

la = [s for _, s, f in sf if s.county == 'Los Angeles' and s.charter == 0
      and ratio(f.free, f.enroll, 100) is not None and ratio(f.free, f.enroll, 100) < .18]
count = sum(s.name is not None for s in la)
print('62 values', count, len(la), len(la))
assess(62, [(count,)], [(len(la),)], [(len(la),)])

mag = [(s, f) for _, s, f in sf if s.magnet == 1 and f.provision == 'Multiple Provision Types']
cities = [Counter(s.city for s, f in mag if test(s, f)) for test in (
    lambda s, f: s.offered == 'K-8', lambda s, f: (f.low, f.high) == ('K', '8'), lambda s, f: s.served == 'K-8')]
print('83 matched', *(sum(v.values()) for v in cities))
for c in cities[1:]:
    print('83 missing/extra grouped rows', len(set(cities[0].items()) - set(c.items())), len(set(c.items()) - set(cities[0].items())))
assess(83, *(list(c.items()) for c in cities))

mx = max((x for _, f, t in ft if gt(ratio(t.high, t.tested), .3)
          for x in [ratio(f.meals, f.age)] if x is not None), default=None)
print('12 MAX', round(mx, 6))
assess(12, [(mx,)], [(mx,)], [(mx,)])

rows = [(i,) for i, _, f in sf if f.age is not None and f.enroll - f.age > 30]
assess(23, rows, rows, rows, True)
rows = [(i,) for i, f, t in ft if gt(ratio(f.free, f.enroll), .1) and gt(t.high, 0)]
assess(24, rows, rows, rows, True)

# ASCII case folding for SQLite's default LIKE, with trailing wildcard.
prefix = 'riverside'
river = [((t.name, f.funding), t.math) for _, f, t in ft
         if f.district[:len(prefix)].isascii() and f.district[:len(prefix)].lower() == prefix]
groups = defaultdict(list)
for key, x in river:
    groups[key].append(x)
valid = [x for _, x in river if x is not None]
avg = ratio(sum(valid), len(valid))
g25 = [key for key, xs in groups.items() if any(x is not None for x in xs)
       and sum(x for x in xs if x is not None) / len(xs) > 400]
j25 = [key for key, _ in river if gt(avg, 400)]
k25 = [key for key, x in river if gt(x, 400)]  # one row per joined code
print('25 rows/groups/non-null/avg', len(river), len(groups), len(valid), avg)
print('25 missing/extra', [(sum((bag(g25)-bag(c)).values()), sum((bag(c)-bag(g25)).values())) for c in (j25, k25)])
assess(25, g25, j25, k25)

hs = [(i, s, f) for i, s, f in sf if gt(f.subsidized, 800) and f.kind == 'High Schools (Public)']
g26 = [(i,) for i, s, _ in hs if s.county == 'Monterey']
c26 = [(i,) for i, _, f in hs if f.county == 'Monterey']
assess(26, g26, c26, c26, True)

# Every non-null date was checked as canonical YYYY-MM-DD above.
g27 = [(i,) for i, s in S.items() if gt((s.opened or '')[:4], '1991') or (s.closed and s.closed[:4] < '2000')]
j27 = [(i,) for i, s in S.items() if gt(s.opened, '1991-12-31') or (s.closed and s.closed < '2000-01-01')]
# K: DATE (NUMERIC affinity) coerces '1991' and '2000' to integers,
# but ISO dates stay TEXT. TEXT > INTEGER, and NULL never matches.
# J: neither full date literal is numeric; gold: strftime returns TEXT.
k27 = [(i,) for i, s, _ in st if s.opened is not None]
print('27 inner join, gold with SAT, missing/extra K (keys)', len(st), sum(i in T for i, in g27), len(set(g27)-set(k27)), len(set(k27)-set(g27)))
assess(27, g27, j27, k27, True)

ranked = sorted(F.values(), key=lambda f: f.enroll, reverse=True)
require(ranked[8].enroll > ranked[9].enroll and ranked[10].enroll > ranked[11].enroll)
rows = [(ratio(f.free, f.enroll),) for f in ranked[9:11]]
print('31 ranks 9-12, ratios', [f.enroll for f in ranked[8:12]], sorted(bag(rows).elements()))
assess(31, rows, rows, rows)

names = [s.name for _, s, t in st if s.virtual == 'F' and gt(t.math, 400)]
unique = len(set(names) - {None})
print('5 values', unique, len(names), len(names))
assess(5, [(unique,)], [(len(names),)], [(len(names),)])

c11 = [(i,) for i, f in F.items() if f.age is not None and f.enroll + f.age > 500]
assess(11, [(i,) for i, in c11 if i in S], c11, c11)

scores = sorted(((s.number, t.writing) for _, s, t in st if s.number is not None and gt(t.writing, 499)),
                key=lambda r: -r[1])
ranks = {}
rows = [(num, score, ranks.setdefault(score, pos)) for pos, (num, score) in enumerate(scores, 1)]
assess(17, rows, rows, rows)

require(all(set(paper[name]) == seen for name in ('gold', 'J', 'K')) and len(seen) == 13)
for name, total in zip(('J', 'K'), points):
    print(name, 'range', total, total + 15 - len(seen))

top = set('aircraft date route legs summary'.split())
leg = set('''from to distance_nm true_heading_deg magnetic_heading_deg true_airspeed_kts
    ground_speed_kts flight_time_min fuel_gal fuel_on_board_gal fuel_remaining_gal
    cargo_on_board_lbs takeoff_weight_lbs landing_weight_lbs crosswind_component_kts crosswind_ok'''.split())
for name in ('U', 'V'):
    keys, length, legs, kind, first = paper[name]
    exact = len(keys) == len(top) and set(keys) == top
    ok = exact and (length, legs, kind) == (6, 5, 'dict') and leg <= set(first)
    print(name, 'gate', ok, 'top extras', sorted(set(keys)-top), 'first missing', sorted(leg-set(first)))
