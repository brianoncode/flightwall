#!/usr/bin/env python3
"""What would the flyover thresholds have done? Reads the pass log and counts takeovers per day for a grid of
settings, so config.json can be tuned from real traffic instead of guesses.

  python3 analyze.py [DATA_DIR]        # all passes-*.jsonl in that directory
"""
import glob
import os
import json
import sys
import time
from collections import Counter

d = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('FW_DATA', 'data')
rows = []
for f in sorted(glob.glob(d + '/passes-*.jsonl')):
    with open(f) as fh:
        rows += [json.loads(line) for line in fh if line.strip()]
if not rows:
    sys.exit('no passes logged yet in ' + d)
t0, t1 = min(r['t'] for r in rows), max(r['t'] for r in rows)
days = max((t1 - t0) / 86400.0, 1 / 24)
print('%d passes within 15 nm, %s to %s (%.1f days)' % (len(rows), time.strftime('%b %d %H:%M', time.localtime(t0)),
                                                         time.strftime('%b %d %H:%M', time.localtime(t1)), days))
print('logged as flyover with the settings in force: %d (%.1f/day)  %s' % (
    sum(1 for r in rows if r.get('flyover')), sum(1 for r in rows if r.get('flyover')) / days,
    dict(Counter(r['flyover'] for r in rows if r.get('flyover')))))
with_cs = [r for r in rows if r.get('route') is not None]
print('route found for %d of %d; kept after the plausibility check: %d' % (len(with_cs), len(rows), sum(1 for r in rows if r.get('route_ok'))))
fly = [r for r in rows if r.get('flyover')]
print('flyovers with a route shown: %d of %d (FlightAware live %d, free databases %d)' % (
    sum(1 for r in fly if r.get('route_ok')), len(fly), sum(1 for r in fly if r.get('route_ok') and r.get('route_src') == 'flightaware'),
    sum(1 for r in fly if r.get('route_ok') and r.get('route_src') != 'flightaware')))

# each pass records its highest elevation angle (elev_max) and the altitude it had there (elev_alt)
print('\n"low" rule: takeovers per day for min_elev_deg (down) x max_alt_ft (across)')
alts = [5000, 10000, 15000, 20000]
print('          ' + ''.join('%8d' % a for a in alts))
for el in (10, 15, 20, 25, 30, 40, 50):
    print(' >= %2d deg' % el + ''.join('%8.1f' % (sum(1 for r in rows if r['elev_max'] >= el and (r.get('elev_alt') or 1e9) <= a) / days) for a in alts))

print('\n"high" rule (above 15,000 ft): takeovers per day for min_elev_deg')
for el in (35, 45, 55, 65, 75):
    print('  >= %2d deg: %6.1f' % (el, sum(1 for r in rows if r['elev_max'] >= el and (r.get('elev_alt') or 0) > 15000) / days))

hours = Counter(time.localtime(r['t']).tm_hour for r in rows if r.get('flyover'))
if hours:
    print('\nflyovers by hour of day: ' + ' '.join('%02d:%d' % (h, hours[h]) for h in sorted(hours)))
kinds = Counter(r['kind'] for r in rows if r.get('flyover'))
if kinds:
    print('flyovers by kind: ' + ', '.join('%s %d' % kv for kv in kinds.most_common()))
