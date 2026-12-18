"""flightwall: where is this aircraft going next?

Not straight on: arrivals are vectored round to the runway, departures turn on course, trainers fly circuits. But
traffic here follows the same corridors over and over, so the best predictor is what EARLIER aircraft did from the same
spot. Every pass is recorded (data/tracks-YYYY-MM.jsonl, positions in nm relative to home). To predict:

  1. candidates: every recorded pass that went through this position (within 1 nm) on this heading (25 deg) at this
     height (3,500 ft); of those, the 40 closest matches, the 20 most recent, any earlier pass with this callsign and
     the 20 whose destination lies most nearly the same way;
  2. each candidate is scored on how well it matches what this aircraft is doing: speed above all (an arrival slowing
     down and a departure accelerating share the same sky), then sideways offset, heading, height, turn rate, where both
     were one and three minutes ago, same kind of flight, same destination or one in the same direction (what sets
     departures apart), same callsign, how long ago. The weights
     (W below) were fitted on recorded passes: tools/paths-backtest.py fits and scores them;
  3. the five best are compared and the most central one is drawn: a path somebody really flew, not an average that
     nobody did. Its next five minutes are slid sideways onto the aircraft (the offset fades out) and stretched to the
     aircraft's own speed.

Measured with tools/paths-backtest.py on one site's passes (Portland, Oregon; fitted on 3 days, tested on the next 2):
against the first version (most central of the ten nearest matches by position, heading, height and age, among the
1,500 latest passes) the mean distance between the drawn line and the path really flown is 17% smaller over all
aircraft, 30% for airline flights and 37% for climbing departures; a path is found 99% of the time instead of 86%;
and the line moves less from one refresh to the next. History matters: with only 1,500 passes most of the gain
goes, and it had not levelled off at a week, so a month is kept in memory, and longer for the runway direction
that is seldom used.

Runway direction and weather were tested as matching signals (2026-12-07) and add nothing: an aircraft's position,
heading, height and speed already say which procedure it is flying. What the runway direction does decide is how
much matching history there is, hence prune().

Standard library only. All per-point data sits in flat arrays (about 30 bytes a point).
"""
import bisect
import json
import math
import os
import re
import time
from array import array

HIST_NM = 22            # record and match inside this radius
KEEP_DAYS = 30          # passes kept in memory
KEEP_RARE = 3000        # ... plus the latest this-many flown under each runway direction, however long ago that was
KEEP_RARE_DAYS = 180    # ... up to this age
KEEP_MAX = 60000        # ... and never more than this many in all
STEP = 15.0             # seconds between predicted points
NSTEP = 20              # 5 minutes ahead
R_NM, DH_DEG, DA_FT = 1.0, 25.0, 3500.0
M_GEO, M_RECENT, M_BRG, N_BEST, MIN_LEN = 40, 20, 20, 5, 4
KEEP_MARGIN = 0.0       # the track drawn last time is kept while its score is within this of the N_BEST-th best
                        # (0: while it is one of the N_BEST. Higher = steadier line, slightly less accurate)
FADE_S = 90.0           # the sideways offset to the old track fades out over about this long
SCALE_S = 90.0          # ... and so does the difference in speed
AIRLINE = re.compile(r'^[A-Z]{3}\d')

FEATS = ('xt', 'dh', 'da', 'v', 'w', 'vr', 'short', 'class_diff', 'dest_same', 'cs_same', 'age6', 'tr60', 'tr180', 'tr60_miss', 'tr180_miss',
         'dbrg', 'dbrg_far')
# Fitted by `tools/paths-backtest.py fit` on the passes of 2026-12-03..05 (ridge regression of log error on these,
# within each query). Positive = a bigger value makes a candidate worse.
W = (0.309, 0.282, 0.259, 0.575, 0.161, 0.083, 0.244, 0.190, -0.097, -0.118, 0.007, 0.034, 0.010, 0.204, 0.218, 0.424, 0.203)

main_airport = None     # set by the caller: (x, y, runway heading in degrees) of the airport whose runway direction
                        # decides the traffic pattern. Each pass is tagged with the direction in use at the time
                        # (Track.flow: 1 = along that heading, 2 = the opposite way, 0 = not known), worked out from
                        # the passes themselves: the majority of the last 12 landings and take-offs.
_flow = {'last': [], 'dir': 0}
bearing_of = None       # set by the caller: destination (IATA) -> its bearing from home in degrees, or None when that
                        # is unknown or the airport is local (an arrival: every arrival is "going the same way")
tracks = []             # Track, oldest first
grid = {}               # (floor x, floor y) -> array of indices into the flat arrays below
TS = array('f'); X = array('f'); Y = array('f'); ALT = array('f'); HDG = array('f')      # seconds since the track began, nm, nm, ft, deg
V = array('f'); VR = array('f'); TURN = array('f'); VU = array('f'); TI = array('I')      # nm/s, ft/min, deg/s, "no gap until", track index


class Track:
    __slots__ = ('t0', 'tend', 'cs', 'dest', 'air', 'o', 'n', 'brg', 'flow')


def _wrap(d):
    return (d + 180.0) % 360.0 - 180.0


def add(rec):
    """File one recorded pass: {'t0', 'cs', 'dest', 'pts': [(seconds, x, y, alt, track), ...]}."""
    pts = rec['pts'][:1000]
    n = len(pts)
    if n < 8:
        return
    T = Track()
    T.t0 = float(rec['t0']); T.tend = T.t0 + pts[-1][0]; T.cs = rec.get('cs') or ''; T.dest = rec.get('dest') or None
    T.air = bool(AIRLINE.match(T.cs)); T.o = len(TS); T.n = n
    T.brg = bearing_of(T.dest) if (bearing_of and T.dest) else None
    if main_airport:
        ax, ay, rwy = main_airport
        for q in (pts[0], pts[-1]):                     # it began or ended low over the airport: a take-off or a landing
            if q[3] < 1800 and math.hypot(q[1] - ax, q[2] - ay) < 4.0:
                d = 1 if abs(_wrap(q[4] - rwy)) <= 40 else 2 if abs(_wrap(q[4] - rwy - 180.0)) <= 40 else 0
                if d:
                    _flow['last'] = (_flow['last'] + [d])[-12:]
                    _flow['dir'] = 1 if _flow['last'].count(1) * 2 >= len(_flow['last']) else 2
    T.flow = _flow['dir']
    ti = len(tracks)
    tracks.append(T)
    vu = [0.0] * n
    cur = pts[-1][0]
    for j in range(n - 1, -1, -1):
        if j < n - 1 and pts[j + 1][0] - pts[j][0] > 40:
            cur = pts[j][0]
        vu[j] = cur
    for i, p in enumerate(pts):
        lo, hi = pts[max(i - 1, 0)], pts[min(i + 1, n - 1)]
        dt = max(hi[0] - lo[0], 1e-6)
        grid.setdefault((math.floor(p[1]), math.floor(p[2])), array('I')).append(len(TS))
        TS.append(p[0]); X.append(p[1]); Y.append(p[2]); ALT.append(p[3]); HDG.append(p[4])
        V.append(math.hypot(hi[1] - lo[1], hi[2] - lo[2]) / dt); VR.append((hi[3] - lo[3]) / dt * 60.0)
        TURN.append(_wrap(hi[4] - lo[4]) / dt); VU.append(vu[i]); TI.append(ti)


def prune(now):
    """Forget old passes. Kept: everything from the last KEEP_DAYS, and beyond that the latest KEEP_RARE passes flown
    under each runway direction (so the direction that is seldom in use still has something to match against when
    it comes back: with a day of history instead of a week, departures were predicted 40% worse). Rebuilds the
    arrays and the index, a few seconds at most. Returns how many were dropped."""
    n = len(tracks)
    keep = [False] * n
    newer = {}
    kept = 0
    for i in range(n - 1, -1, -1):
        T = tracks[i]
        age = now - T.tend
        c = newer.get(T.flow, 0)
        if kept < KEEP_MAX and (age <= KEEP_DAYS * 86400 or (c < KEEP_RARE and age <= KEEP_RARE_DAYS * 86400)):
            keep[i] = True
            kept += 1
        newer[T.flow] = c + 1
    if kept == n:
        return 0
    cols = (TS, X, Y, ALT, HDG, V, VR, TURN, VU)
    new = [array('f') for _ in cols]
    nti = array('I')
    left = []
    for i, T in enumerate(tracks):
        if not keep[i]:
            continue
        o = T.o
        T.o = len(new[0])
        for a, b in zip(cols, new):
            b.extend(a[o:o + T.n])
        nti.extend(array('I', [len(left)]) * T.n)
        left.append(T)
    for a, b in zip(cols, new):
        a[:] = b
    TI[:] = nti
    tracks[:] = left
    grid.clear()
    for i in range(len(TS)):
        grid.setdefault((math.floor(X[i]), math.floor(Y[i])), array('I')).append(i)
    return n - kept


def clear():
    del tracks[:]
    grid.clear()
    _flow['last'] = []; _flow['dir'] = 0
    for a in (TS, X, Y, ALT, HDG, V, VR, TURN, VU, TI):
        del a[:]


def load(data_dir, now, lock=None):
    """Read the recorded passes from data_dir (they are on file in the order they ended): everything recent enough
    for prune() to possibly keep, then prune().
    Returns how many. With `lock`, it is taken for a few dozen passes at a time, so the caller's other threads carry
    on while a long history loads."""
    names = sorted(n for n in os.listdir(data_dir) if n.startswith('tracks-') and n.endswith('.jsonl'))
    batch = []

    def flush():
        if lock:
            with lock:
                for r in batch:
                    add(r)
        else:
            for r in batch:
                add(r)
        del batch[:]
    for name in names[-(KEEP_RARE_DAYS // 28 + 2):]:
        with open(os.path.join(data_dir, name)) as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if now - rec['t0'] < KEEP_RARE_DAYS * 86400 and len(rec.get('pts') or ()) >= 8:
                    batch.append(rec)
                    if len(batch) >= 50:
                        flush()
    flush()
    if lock:
        with lock:
            prune(now)
    else:
        prune(now)
    return len(tracks)


def _at(T, trel):
    """Position on track T at `trel` seconds after it began."""
    o, n = T.o, T.n
    i = bisect.bisect_right(TS, trel, o, o + n)
    if i <= o:
        return X[o], Y[o]
    if i >= o + n:
        return X[o + n - 1], Y[o + n - 1]
    t1, t2 = TS[i - 1], TS[i]
    k = (trel - t1) / (t2 - t1) if t2 > t1 else 0.0
    return X[i - 1] + (X[i] - X[i - 1]) * k, Y[i - 1] + (Y[i] - Y[i - 1]) * k


def state(path, cs='', dest=None, gs=None):
    """The query for an aircraft from its own recorded path [(time, x, y, alt, track), ...] (newest last)."""
    p = path[-1]
    q = {'t': p[0], 'x': p[1], 'y': p[2], 'a': p[3], 'h': p[4], 'cs': cs or '', 'dest': dest or None, 'air': bool(AIRLINE.match(cs or '')),
         'v': None, 'w': 0.0, 'vr': 0.0, 'path': path, 'brg': bearing_of(dest) if (bearing_of and dest) else None}
    if len(path) >= 2:
        b = path[-2]
        q['v'] = math.hypot(p[1] - b[1], p[2] - b[2]) / max(p[0] - b[0], 1e-6)
    if len(path) >= 3:
        c = path[-3]
        dt = max(p[0] - c[0], 1e-6)
        q['w'] = _wrap(p[4] - c[4]) / dt
        q['vr'] = (p[3] - c[3]) / dt * 60.0
    if gs:
        q['v'] = gs / 3600.0
    return q


def _back(path, t):
    """Where the aircraft itself was at time t (None before its path begins)."""
    if t < path[0][0]:
        return None
    lo, hi = 0, len(path) - 1
    while hi - lo > 1:
        m = (lo + hi) // 2
        if path[m][0] <= t:
            lo = m
        else:
            hi = m
    a, b = path[lo], path[hi]
    k = (t - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
    return a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k


def candidates(q, now=None, before=None):
    """Past passes that match q. Returns [(score, continuation, track index, features), ...], best first; a
    continuation is [(x, y), ...] every STEP seconds for as far as that pass was recorded.
    `before`: only passes that ended before this time (the backtest's "what was known then")."""
    x, y, a, h, v = q['x'], q['y'], q['a'], q['h'], q['v']
    if v is None or v <= 0:
        return []
    now = q['t'] if now is None else now
    cx, cy = math.floor(x), math.floor(y)
    R2 = R_NM * R_NM
    best = {}
    for gx in (cx - 1, cx, cx + 1):
        for gy in (cy - 1, cy, cy + 1):
            cell = grid.get((gx, gy))
            if not cell:
                continue
            for e in cell:
                dx = X[e] - x
                if dx > R_NM or dx < -R_NM:
                    continue
                dy = Y[e] - y
                d2 = dx * dx + dy * dy
                if d2 > R2:
                    continue
                dh = abs((HDG[e] - h + 180.0) % 360.0 - 180.0)
                if dh > DH_DEG:
                    continue
                da = abs(ALT[e] - a)
                if da > DA_FT:
                    continue
                c = math.sqrt(d2) + dh / 25.0 + da / 3500.0
                ti = TI[e]
                b = best.get(ti)
                if b is None or c < b[0]:
                    best[ti] = (c, e)
    if before is not None:
        best = {ti: b for ti, b in best.items() if tracks[ti].tend < before}
    if not best:
        return []
    items = sorted(best.items(), key=lambda kv: kv[1][0])
    pick = dict(items[:M_GEO])
    for ti, b in sorted(items, key=lambda kv: -tracks[kv[0]].tend)[:M_RECENT]:
        pick[ti] = b
    cs = q['cs']
    if cs:
        for ti, b in items:
            if tracks[ti].cs == cs:
                pick[ti] = b
    qbrg = q.get('brg')
    if qbrg is not None:              # a departure or an overflight with a known destination: add those headed the same way
        near = sorted((abs(_wrap(tracks[ti].brg - qbrg)), ti) for ti, b in items if tracks[ti].brg is not None)
        for dd, ti in near[:M_BRG]:
            if dd < 30.0:
                pick[ti] = best[ti]
    path = q['path']
    back = [(_back(path, q['t'] - T_) if path else None) for T_ in (60.0, 180.0)]
    back = [None if p is None else (p[0] - x, p[1] - y) for p in back]
    out = []
    for ti, (c, e) in pick.items():
        T = tracks[ti]
        o, n = T.o, T.n
        # the nearest point ON the old track (between two of its samples), so the leftover offset is purely sideways
        tm, fx, fy = TS[e], X[e], Y[e]
        bestd = None
        for g1, g2 in ((e - 1, e), (e, e + 1)):
            if g1 < o or g2 >= o + n or TS[g2] - TS[g1] > 40:
                continue
            sx, sy = X[g2] - X[g1], Y[g2] - Y[g1]
            L2 = sx * sx + sy * sy
            if L2 < 1e-9:
                continue
            u = min(1.0, max(0.0, ((x - X[g1]) * sx + (y - Y[g1]) * sy) / L2))
            px, py = X[g1] + u * sx, Y[g1] + u * sy
            dd = math.hypot(x - px, y - py)
            if bestd is None or dd < bestd:
                bestd, tm, fx, fy = dd, TS[g1] + u * (TS[g2] - TS[g1]), px, py
        vh = V[e]
        rr = min(1.5, max(0.67, v / vh)) if vh > 1e-4 else 1.0
        limit = VU[e]
        ox, oy = x - fx, y - fy
        cont = []
        for i in range(1, NSTEP + 1):
            tau = i * STEP
            tt = tm + tau + (rr - 1.0) * SCALE_S * (1.0 - math.exp(-tau / SCALE_S))
            if tt > limit:
                break
            px, py = _at(T, tt)
            f = math.exp(-tau / FADE_S)
            cont.append((px + ox * f, py + oy * f))
        if len(cont) < MIN_LEN:
            continue
        tr = []; miss = []
        for T_, bq in zip((60.0, 180.0), back):
            if bq is None or tm - T_ < 0:
                tr.append(0.0); miss.append(1.0 if bq is not None else 0.0)
            else:
                px, py = _at(T, tm - T_)
                tr.append(math.hypot(px - fx - bq[0], py - fy - bq[1])); miss.append(0.0)
        db = abs(_wrap(T.brg - qbrg)) if (qbrg is not None and T.brg is not None) else None
        f = (math.hypot(ox, oy), abs((HDG[e] - h + 180.0) % 360.0 - 180.0) / 25.0, abs(ALT[e] - a) / 3500.0,
             min(abs(vh - v) / max(v, 1e-3), 1.0), min(abs(TURN[e] - q['w']) / 1.5, 2.0), min(abs(VR[e] - q['vr']) / 1500.0, 2.0),
             1.0 - len(cont) / float(NSTEP), 1.0 if q['air'] != T.air else 0.0,
             1.0 if (T.dest and q['dest'] and T.dest == q['dest']) else 0.0, 1.0 if (cs and T.cs == cs) else 0.0,
             min(max(now - T.tend, 0.0) / 21600.0, 3.0), tr[0], tr[1], miss[0], miss[1],
             min(db / 90.0, 2.0) if db is not None else 0.0, 1.0 if (db is not None and db > 45.0) else 0.0)
        s = 0.0
        for wv, fv in zip(W, f):
            s += wv * fv
        out.append((s, cont, ti, f))
    out.sort(key=lambda r: r[0])
    return out


def choose(cands, prefer=None):
    """The most central of the N_BEST best-scored continuations. `prefer`: the track index drawn last time for this
    aircraft; it is kept while it is still among the best, so the line does not flip between look-alikes."""
    top = cands[:N_BEST]
    if not top:
        return None
    if prefer is not None:
        for c in cands:
            if c[2] == prefer:
                if c[0] <= top[-1][0] + KEEP_MARGIN:
                    return c
                break
    if len(top) == 1:
        return top[0]
    bestc, bests = None, None
    for c in top:
        tot = 0.0
        for o in top:
            if o is c:
                continue
            n = min(len(c[1]), len(o[1]))
            tot += sum(math.hypot(c[1][i][0] - o[1][i][0], c[1][i][1] - o[1][i][1]) for i in range(n)) / n
        if bests is None or tot < bests:
            bestc, bests = c, tot
    return bestc


def predict(q, now=None, prefer=None):
    """([[x, y], ...] every STEP seconds, track index used) or (None, None)."""
    c = choose(candidates(q, now), prefer)
    if not c:
        return None, None
    out = []
    for px, py in c[1]:
        if math.hypot(px, py) > HIST_NM:
            break
        out.append([round(px, 2), round(py, 2)])
    return (out, c[2]) if len(out) >= MIN_LEN else (None, None)
