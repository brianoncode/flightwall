#!/usr/bin/env python3
"""Score (and refit) flightwall's path prediction against the recorded passes. Standard library only.

  python3 tools/paths-backtest.py DATA_DIR eval --from 12-06 --to 12-08
  python3 tools/paths-backtest.py DATA_DIR fit  --from 12-03 --to 12-06
  python3 tools/paths-backtest.py DATA_DIR steady --from 12-06 --to 12-08

Walk-forward: every query is a moment in a recorded pass ("the aircraft is here, doing this: where will it be in
15 s ... 5 min?") and the predictor may only use passes that had ended LAG seconds before that moment. Scored against
what the aircraft then did, three ways on the same queries: a straight line, the first version of the predictor (v1,
kept here for comparison) and paths.py as it is now.

  path error:  how far the true position lies from the drawn LINE and the drawn points from the true path (shape; no
               timing). This is what the map shows.
  point error: distance between predicted and true position at the same moment (shape and timing).
  Past the end of a learned path the page draws nothing; for scoring the line carries on straight from its last point.

`fit` prints new weights for paths.W: ridge regression of log(error of each candidate's line) on the features,
centred within each query, so it learns what separates good candidates from bad ones for the same aircraft.
`steady` replays whole passes every ~16 s and reports how much the drawn line moves between refreshes, with and
without keeping the previously drawn track.
"""
import argparse
import json
import math
import os
import random
import sys
import time
import multiprocessing

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'custom_components', 'flightwall'))
import paths  # noqa: E402

LAG = 300.0
NS = paths.NSTEP
HZ = (3, 7, 11, 15, 19)                 # 60, 120, 180, 240, 300 s
HZA = tuple(range(1, NS, 2))            # every 30 s
RECS = []


def bearings(data_dir, home):
    """paths.bearing_of from the collector's airport table (data/cache.json) and the home position."""
    try:
        ap = json.load(open(os.path.join(data_dir, 'cache.json')))['airports']
    except Exception:
        ap = {}
    la0, lo0 = math.radians(home[0]), math.radians(home[1])

    def brg(iata):
        p = ap.get(iata)
        if not p:
            return None
        la, dl = math.radians(p[0]), math.radians(p[1]) - lo0
        h = math.sin((la - la0) / 2) ** 2 + math.cos(la0) * math.cos(la) * math.sin(dl / 2) ** 2
        if 2 * 3440.065 * math.asin(math.sqrt(h)) < 25:
            return None                    # a local airport: an arrival
        return math.degrees(math.atan2(math.sin(dl) * math.cos(la), math.cos(la0) * math.sin(la) - math.sin(la0) * math.cos(la) * math.cos(dl))) % 360
    paths.bearing_of = brg
    try:                                   # the airport whose runway direction is tracked (config.json: "runway_deg")
        cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(paths.__file__)), 'config.json')))
        a = next(a for a in cfg['airports'] if 'runway_deg' in a)
        paths.main_airport = ((a['lon'] - home[1]) * 60 * math.cos(la0), (a['lat'] - home[0]) * 60, float(a['runway_deg']))
    except Exception:
        pass


def load(data_dir):
    recs = []
    for name in sorted(n for n in os.listdir(data_dir) if n.startswith('tracks-') and n.endswith('.jsonl')):
        with open(os.path.join(data_dir, name)) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if len(r.get('pts') or ()) >= 8:
                    recs.append(r)
    recs.sort(key=lambda r: r['t0'] + r['pts'][-1][0])
    paths.KEEP_DAYS = 10 ** 6
    paths.KEEP_MAX = 10 ** 9
    paths.clear()
    for r in recs:
        paths.add(r)
    RECS[:] = [r for r in recs if len(r['pts'][:1000]) >= 8]
    assert len(RECS) == len(paths.tracks)


def when(s, year):
    m, d = s.split('-')
    return time.mktime((year, int(m), int(d), 0, 0, 0, 0, 0, -1))


def queries(t_from, t_to, step=5, limit=None, seed=0, max_nm=15.6):
    out = []
    for ti, T in enumerate(paths.tracks):
        if not (t_from <= T.t0 < t_to):
            continue
        o = T.o
        for i in range(4, T.n - 2, step):
            g = o + i
            if math.hypot(paths.X[g], paths.Y[g]) > max_nm or paths.TS[g] - paths.TS[g - 1] > 40 or paths.TS[g - 1] - paths.TS[g - 2] > 40:
                continue
            v = math.hypot(paths.X[g] - paths.X[g - 1], paths.Y[g] - paths.Y[g - 1]) / max(paths.TS[g] - paths.TS[g - 1], 1e-6)
            if v * 3600 < 60 or paths.TS[g] + 30 > paths.VU[g]:
                continue
            out.append((ti, i))
    if limit and len(out) > limit:
        out = sorted(random.Random(seed).sample(out, limit))
    return out


def setup(ti, i):
    """(query, truth [(x, y) or None] * NS, straight line [(x, y)] * NS)"""
    T = paths.tracks[ti]
    o = T.o
    path = [(T.t0 + paths.TS[o + j], paths.X[o + j], paths.Y[o + j], paths.ALT[o + j], paths.HDG[o + j]) for j in range(i + 1)]
    q = paths.state(path, T.cs, T.dest)
    g = o + i
    truth = []
    for s in range(1, NS + 1):
        tt = paths.TS[g] + s * paths.STEP
        truth.append(paths._at(T, tt) if tt <= paths.VU[g] else None)
    hr = math.radians(q['h'])
    dr = [(q['x'] + q['v'] * math.sin(hr) * s * paths.STEP, q['y'] + q['v'] * math.cos(hr) * s * paths.STEP) for s in range(1, NS + 1)]
    return q, truth, dr


def shown(cont, dr):
    """The line as scored: the learned continuation, then straight on from its last point."""
    if not cont:
        return list(dr)
    out = list(cont[:NS])
    n = len(out)
    for s in range(n, NS):
        out.append((out[n - 1][0] + dr[s][0] - dr[n - 1][0], out[n - 1][1] + dr[s][1] - dr[n - 1][1]))
    return out


def seg_dist(p, line):
    best = 1e9
    for a, b in zip(line, line[1:]):
        sx, sy = b[0] - a[0], b[1] - a[1]
        L2 = sx * sx + sy * sy
        u = 0.0 if L2 < 1e-12 else min(1.0, max(0.0, ((p[0] - a[0]) * sx + (p[1] - a[1]) * sy) / L2))
        d = math.hypot(p[0] - a[0] - u * sx, p[1] - a[1] - u * sy)
        if d < best:
            best = d
    return best


def errors(q, line, truth):
    """(point error per step, path error per step); None where the recording has ended."""
    last = max((s for s in range(NS) if truth[s] is not None), default=-1)
    pe = [None] * NS; sh = [None] * NS
    if last < 0:
        return pe, sh
    o = (q['x'], q['y'])
    drawn = [o] + line
    flown = [o] + [truth[s] for s in range(last + 1) if truth[s] is not None]
    for s in range(last + 1):
        if truth[s] is None:
            continue
        pe[s] = math.hypot(line[s][0] - truth[s][0], line[s][1] - truth[s][1])
        a = seg_dist(truth[s], drawn)
        sh[s] = a if s >= last - 1 else (a + seg_dist(line[s], flown)) / 2
    return pe, sh


def v1(q, before):
    """The first predictor (2026-11-30), for comparison: 1,500 latest passes, best match by position, heading, height
    and age; same-destination passes preferred; the most central of the ten best, slid over with a 45 s fade."""
    x, y, a, h = q['x'], q['y'], q['a'], q['h']
    done = [ti for ti in range(len(paths.tracks)) if paths.tracks[ti].tend < before]      # (tracks are in tend order)
    newest = len(done)
    oldest = max(0, newest - 1500)
    best = {}
    cx, cy = math.floor(x), math.floor(y)
    for gx in (cx - 1, cx, cx + 1):
        for gy in (cy - 1, cy, cy + 1):
            for e in paths.grid.get((gx, gy), ()):
                ti = paths.TI[e]
                if ti < oldest or ti >= newest:
                    continue
                dh = abs((paths.HDG[e] - h + 180) % 360 - 180)
                if dh > 25 or abs(paths.ALT[e] - a) > 3500:
                    continue
                d = math.hypot(paths.X[e] - x, paths.Y[e] - y)
                if d > 1.0:
                    continue
                c = d + dh / 25.0 + abs(paths.ALT[e] - a) / 3500.0 + min((q['t'] - paths.tracks[ti].t0) / 86400.0, 3.0)
                if ti not in best or c < best[ti][0]:
                    best[ti] = (c, e)
    if len(best) < 3:
        return None
    same = {ti: b for ti, b in best.items() if q['dest'] and paths.tracks[ti].dest == q['dest']}
    if len(same) >= 3:
        best = same
    conts = []
    for ti, (c, e) in sorted(best.items(), key=lambda kv: kv[1][0])[:10]:
        T = paths.tracks[ti]
        cc = []
        for s in range(1, NS + 1):
            tt = paths.TS[e] + s * paths.STEP
            if tt > paths.VU[e]:
                break
            cc.append(paths._at(T, tt))
        if len(cc) >= 6:
            conts.append((cc, e))
    if len(conts) < 3:
        return None

    def apart(p, r):
        n = min(len(p), len(r))
        return sum(math.hypot(p[i][0] - r[i][0], p[i][1] - r[i][1]) for i in range(n)) / n
    cc, e = min(conts, key=lambda ce: sum(apart(ce[0], o[0]) for o in conts))
    ox, oy = x - paths.X[e], y - paths.Y[e]
    return [(p[0] + ox * math.exp(-(i + 1) * paths.STEP / 45.0), p[1] + oy * math.exp(-(i + 1) * paths.STEP / 45.0)) for i, p in enumerate(cc)]


_V1_NEWEST = {}


def one_eval(arg):
    ti, i = arg
    q, truth, dr = setup(ti, i)
    before = q['t'] - LAG
    res = []
    c2 = paths.choose(paths.candidates(q, before=before))
    for cont in (None, v1(q, before), c2[1] if c2 else None):
        pe, sh = errors(q, shown(cont, dr), truth)
        res.append((pe, sh, len(cont) if cont else 0))
    return res, paths.tracks[ti].air, q['brg'] is not None, q['vr'] > 500, paths.tracks[ti].flow


def med(v):
    v = sorted(v)
    return v[len(v) // 2] if v else float('nan')


def table(rows, title):
    print(title)
    for name, k in (('straight line', 0), ('v1', 1), ('paths.py', 2)):
        cov = sum(1 for r in rows if r[k][2]) / max(len(rows), 1)
        ln = [r[k][2] for r in rows if r[k][2]]
        sh = [[r[k][1][h] for r in rows if r[k][1][h] is not None] for h in HZ]
        pe = [[r[k][0][h] for r in rows if r[k][0][h] is not None] for h in HZ]
        mean = lambda cols: sum(sum(c) for c in cols) / max(sum(len(c) for c in cols), 1)
        print('  %-14s path found %3.0f%% (%3.0f s) | path error, median at 1..5 min: %s  mean %.2f | point error, median: %s  mean %.2f' % (
            name, 100 * cov, paths.STEP * (sum(ln) / len(ln) if ln else 0), ' '.join('%.2f' % med(c) for c in sh), mean(sh),
            ' '.join('%.2f' % med(c) for c in pe), mean(pe)))


def one_fit(arg):
    ti, i = arg
    q, truth, dr = setup(ti, i)
    cands = paths.candidates(q, before=q['t'] - LAG)
    rows = []
    for s, cont, tj, f in cands:
        pe, _ = errors(q, shown(cont, dr), truth)
        e = [pe[h] for h in HZA if pe[h] is not None]
        if e:
            rows.append((f, math.log(0.1 + sum(e) / len(e))))
    nf = len(paths.FEATS)
    if len(rows) < 3:
        return None
    fm = [sum(r[0][k] for r in rows) / len(rows) for k in range(nf)]
    ym = sum(r[1] for r in rows) / len(rows)
    A = [[0.0] * nf for _ in range(nf)]; b = [0.0] * nf; yy = 0.0
    for f, yv in rows:
        d = [f[k] - fm[k] for k in range(nf)]
        yc = yv - ym
        yy += yc * yc
        for k in range(nf):
            dk = d[k]
            b[k] += dk * yc
            if dk:
                Ak = A[k]
                for m in range(nf):
                    Ak[m] += dk * d[m]
    return A, b, yy, len(rows)


def solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c and M[r][c]:
                k = M[r][c] / M[c][c]
                for m in range(c, n + 1):
                    M[r][m] -= k * M[c][m]
    return [M[i][n] / M[i][i] for i in range(n)]


def one_steady(arg):
    """Replay one pass every other sample; returns per mode (keep / no keep): [(jitter, path error at 2 min)]"""
    ti, keep = arg
    T = paths.tracks[ti]
    out = []
    prev = None; prev_t = None; prefer = None
    for i in range(4, T.n - 2, 2):
        g = T.o + i
        if math.hypot(paths.X[g], paths.Y[g]) > 15.6 or paths.TS[g] + 30 > paths.VU[g]:
            prev = None; prefer = None
            continue
        q, truth, dr = setup(ti, i)
        if q['v'] * 3600 < 60:
            prev = None; prefer = None
            continue
        if keep is not False and keep != 'v1':
            paths.KEEP_MARGIN = keep
        if keep == 'v1':
            c = None; line = shown(v1(q, q['t'] - LAG), dr)
        else:
            c = paths.choose(paths.candidates(q, before=q['t'] - LAG), prefer if keep is not False else None)
            line = shown(c[1] if c else None, dr)
        prefer = c[2] if c else None
        pe, sh = errors(q, line, truth)
        jit = None
        if prev is not None and q['t'] - prev_t < 40:
            # how far the line now drawn lies from the line drawn last time (shape: the first 4 minutes of it)
            ds = [seg_dist(p, prev) for p in line[:16]]
            jit = sum(ds) / len(ds)
        out.append((jit, sh[7], pe[7]))
        prev, prev_t = [(q['x'], q['y'])] + line, q['t']
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data_dir'); ap.add_argument('mode', choices=['eval', 'fit', 'steady'])
    ap.add_argument('--from', dest='t_from', default='01-01'); ap.add_argument('--to', dest='t_to', default='12-31')
    ap.add_argument('--year', type=int, default=time.localtime().tm_year)
    ap.add_argument('--n', type=int, default=6000); ap.add_argument('--seed', type=int, default=1); ap.add_argument('--procs', type=int, default=os.cpu_count())
    ap.add_argument('--home', default=os.environ.get('FW_HOME', ''), help='LAT,LON of home (or FW_HOME_LAT / FW_HOME_LON in the environment): needed for the destination-direction feature')
    ap.add_argument('--w', help='try these weights instead of paths.W (comma-separated, in the order of paths.FEATS)')
    a = ap.parse_args()
    if a.w:
        paths.W = tuple(float(v) for v in a.w.split(','))
    home = [float(v) for v in a.home.split(',')] if a.home else [float(os.environ[k]) for k in ('FW_HOME_LAT', 'FW_HOME_LON') if k in os.environ]
    if len(home) == 2:
        bearings(a.data_dir, home)
    else:
        print('no home position given: the destination-direction feature is off (scores will be slightly worse than live)')
    t = time.time()
    load(a.data_dir)
    print('%d passes, %d points (%.0f s)' % (len(paths.tracks), len(paths.TS), time.time() - t), flush=True)
    Q = queries(when(a.t_from, a.year), when(a.t_to, a.year), limit=a.n, seed=a.seed)
    print('%d queries from passes that began %s .. %s' % (len(Q), a.t_from, a.t_to), flush=True)
    t = time.time()
    with multiprocessing.get_context("fork").Pool(a.procs) as pool:      # fork: the workers share the loaded passes
        if a.mode == 'eval':
            res = pool.map(one_eval, Q, chunksize=32)
            print('%.0f s' % (time.time() - t))
            table([r[0] for r in res], 'all aircraft')
            table([r[0] for r in res if r[1]], 'airline flights')
            table([r[0] for r in res if not r[1]], 'everything else')
            table([r[0] for r in res if r[2]], 'known destination elsewhere (departures, overflights)')
            table([r[0] for r in res if r[1] and r[3]], 'airline flights climbing')
            fl = [T.flow for T in paths.tracks]
            for d in (1, 2):
                rows = [r[0] for r in res if r[1] and r[4] == d]
                if rows:
                    table(rows, 'airline flights while the main airport ran %s its runway heading (%d passes on record flew under that direction, %d queries)' % (
                        'along' if d == 1 else 'opposite to', fl.count(d), len(rows)))
        elif a.mode == 'fit':
            nf = len(paths.FEATS)
            A = [[0.0] * nf for _ in range(nf)]; b = [0.0] * nf; yy = 0.0; n = 0
            for r in pool.imap_unordered(one_fit, Q, chunksize=32):
                if not r:
                    continue
                for k in range(nf):
                    b[k] += r[1][k]
                    for m in range(nf):
                        A[k][m] += r[0][k][m]
                yy += r[2]; n += r[3]
            sd = [math.sqrt(A[k][k] / n) + 1e-9 for k in range(nf)]
            lam = 50.0
            As = [[A[k][m] / (sd[k] * sd[m]) + (lam if k == m else 0.0) for m in range(nf)] for k in range(nf)]
            u = solve(As, [b[k] / sd[k] for k in range(nf)])
            w = [u[k] / sd[k] for k in range(nf)]
            fit_ss = sum(w[k] * b[k] for k in range(nf)) * 2 - sum(w[k] * A[k][m] * w[m] for k in range(nf) for m in range(nf))
            print('%.0f s, %d candidate rows, explains %.0f%% of the within-query spread' % (time.time() - t, n, 100 * fit_ss / yy))
            for k in sorted(range(nf), key=lambda k: -abs(w[k] * sd[k])):
                print('   %-11s %+7.3f   (effect per sd %+.3f)' % (paths.FEATS[k], w[k], w[k] * sd[k]))
            print('W = (' + ', '.join('%.3f' % x for x in w) + ')')
        else:
            tis = sorted({ti for ti, _ in Q})
            random.Random(a.seed).shuffle(tis)
            tis = tis[:600]
            for keep in ('v1', False, 0.0, 0.15, 0.3, 99.0):
                rows = [r for rr in pool.map(one_steady, [(ti, keep) for ti in tis], chunksize=4) for r in rr]
                j = [r[0] for r in rows if r[0] is not None]; s2 = [r[1] for r in rows if r[1] is not None]; p2 = [r[2] for r in rows if r[2] is not None]
                print('%-28s refresh-to-refresh movement of the line: median %.3f nm, mean %.3f, 90th pct %.3f | path error at 2 min: median %.2f mean %.2f | point: median %.2f mean %.2f (%d refreshes)' % (
                    'v1' if keep == 'v1' else ('keep, margin %.2f' % keep) if keep is not False else 'choosing afresh each time', med(j), sum(j) / len(j), sorted(j)[int(len(j) * .9)], med(s2), sum(s2) / len(s2), med(p2), sum(p2) / len(p2), len(rows)))


if __name__ == '__main__':
    main()
