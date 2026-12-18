#!/usr/bin/env python3
"""Everything flightwall needs to know about the area around home, from one OpenStreetMap (Overpass) request:

  DATA/basemap.json  the map under the aircraft: rivers and lakes, freeways, main roads and runways, simplified and
                     re-projected to 1/100 nm east / south of home (SVG path data; the page scales it)
  DATA/area.json     the towns to label, the airports to mark, and the main airport's runway heading (which way
                     arrivals and departures turn, for path prediction); config.json can override any of it
  DATA/osm.json.gz   the raw extract, kept so the map can be rebuilt (tools/make-share.py uses it too)

The collector runs build() by itself the first time (in the background; the page works without a map meanwhile).
By hand, or to start again after a move (delete DATA/area.json and restart, or):

  FW_HOME_LAT=.. FW_HOME_LON=.. python3 area.py build DATA_DIR
  FW_HOME_LAT=.. FW_HOME_LON=.. python3 area.py basemap OSM.json OUT.json      # just the map, from a saved extract

Privacy: the box sent to Overpass is centred on home rounded to 0.1 degree (the same point adsb.fi is asked about),
not on the house. Map data (c) OpenStreetMap contributors, ODbL: the page shows that credit. Standard library only.
"""
import gzip
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

KEEP_NM = 27          # drop anything wholly farther than this from home
MIN_WATER = 0.02      # nm^2: smaller ponds and reservoirs are noise at this scale (about 17 acres)
LABEL_NM = 22         # towns and airports farther than this are not listed
OVERPASS = ['https://overpass-api.de/api/interpreter', 'https://overpass.private.coffee/api/interpreter']
UA = {'User-Agent': 'flightwall area extract (github.com/mthole/flightwall)'}

QUERY = '''[out:json][timeout:180];
(
  way["highway"~"^(motorway|trunk)$"]({bb});
  way["aeroway"="runway"]({bb});
  relation["natural"="water"]({bb});
  way["natural"="water"]["water"~"^(river|lake|reservoir|oxbow|lagoon)$"]({bb});
  way["waterway"="river"]({bb});
);
out geom;
(
  node["place"~"^(city|town)$"]({bb});
  nwr["aeroway"="aerodrome"]({bb});
);
out center tags;
'''


def bbox(home):
    """South, west, north, east: KEEP_NM around home, centred on the ROUNDED point, widened to still cover home."""
    q = (round(home[0], 1), round(home[1], 1))
    dlat = KEEP_NM / 60.0 + 0.1
    dlon = dlat / max(math.cos(math.radians(q[0])), 0.1)
    # Overpass cannot take a box across 180°: near it the map stops at the line (the aircraft do not)
    return max(q[0] - dlat, -90.0), max(q[1] - dlon, -180.0), min(q[0] + dlat, 90.0), min(q[1] + dlon, 180.0)


def fetch(home, log=print):
    bb = ','.join('%.2f' % v for v in bbox(home))
    body = urllib.parse.urlencode({'data': QUERY.replace('{bb}', bb)}).encode()
    err = None
    for k, url in enumerate(OVERPASS * 2):
        if k == len(OVERPASS):
            time.sleep(30)                  # both busy (they answer 502 / 504 under load): one more round, gently
        try:
            req = urllib.request.Request(url, data=body, headers=UA)
            with urllib.request.urlopen(req, timeout=200) as r:
                return json.loads(r.read())
        except Exception as e:
            err = '%s: %s' % (url.split('/')[2], str(e)[:100])
            log('area: ' + err)
    raise RuntimeError(err or 'no Overpass server answered')


class Frame:
    """Flat projection around home: nm east, nm north."""

    def __init__(self, home):
        self.lat0, self.lon0 = home
        self.cos = math.cos(math.radians(home[0]))

    def xy(self, lat, lon):
        return ((lon - self.lon0 + 180.0) % 360.0 - 180.0) * 60 * self.cos, (lat - self.lat0) * 60


# ---------------------------------------------------------------- the map
def simplify(pts, tol):
    """Douglas-Peucker, iterative."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        best, bi = 0.0, -1
        for i in range(a + 1, b):
            # a closed ring starts and ends on the same point: measure from that point instead of from a chord
            d = abs((pts[i][0] - ax) * dy - (pts[i][1] - ay) * dx) / L if L > 1e-9 else math.hypot(pts[i][0] - ax, pts[i][1] - ay)
            if d > best:
                best, bi = d, i
        if best > tol and bi > 0:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]


def _near(pts):
    return any(math.hypot(x, y) <= KEEP_NM for x, y in pts)


def _area(pts):
    return abs(sum(pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1] for i in range(len(pts) - 1))) / 2


def _path(pts, close=False):
    s = 'M' + 'L'.join('%d %d' % (round(x * 100), round(y * 100)) for x, y in pts)
    return s + ('Z' if close else '')


def _rings(members, role, sxy):
    """Stitch a multipolygon's member ways into closed rings."""
    segs = [[sxy(p) for p in m['geometry']] for m in members if m.get('type') == 'way' and m.get('role', 'outer') == role and m.get('geometry')]
    done = []
    while segs:
        ring = segs.pop(0)
        grew = True
        while grew and (round(ring[0][0], 5), round(ring[0][1], 5)) != (round(ring[-1][0], 5), round(ring[-1][1], 5)):
            grew = False
            end = (round(ring[-1][0], 5), round(ring[-1][1], 5))
            for i, s in enumerate(segs):
                a, b = (round(s[0][0], 5), round(s[0][1], 5)), (round(s[-1][0], 5), round(s[-1][1], 5))
                if a == end:
                    ring += s[1:]
                elif b == end:
                    ring += s[-2::-1]
                else:
                    continue
                segs.pop(i)
                grew = True
                break
        if len(ring) >= 4:
            if ring[0] != ring[-1]:
                ring.append(ring[0])        # a ring cut by the extract: close it straight
            done.append(ring)
    return done


def basemap(osm, home):
    """The map, as the page reads it. y points SOUTH here (SVG)."""
    F = Frame(home)

    def sxy(p):
        x, y = F.xy(p['lat'], p['lon'])
        return x, -y
    water, rivers, motorways, trunks, runways = [], [], [], [], []
    for e in osm['elements']:
        t = e.get('tags', {})
        if e['type'] == 'way' and e.get('geometry'):
            pts = [sxy(p) for p in e['geometry']]
            if len(pts) < 2 or not _near(pts):
                continue
            if t.get('highway') == 'motorway':
                motorways.append(_path(simplify(pts, 0.02)))
            elif t.get('highway') == 'trunk':
                trunks.append(_path(simplify(pts, 0.03)))
            elif t.get('aeroway') == 'runway':
                if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) >= 0.5:      # 3,000 ft and up: real airports, not farm strips
                    runways.append(_path([pts[0], pts[-1]]))
            elif t.get('natural') == 'water' and pts[0] == pts[-1] and _area(pts) >= MIN_WATER:
                water.append(_path(simplify(pts, 0.015), True))
            elif t.get('waterway') == 'river':
                rivers.append(_path(simplify(pts, 0.02)))
        elif e['type'] == 'relation' and t.get('natural') == 'water':
            outer = [r for r in _rings(e.get('members', []), 'outer', sxy) if _near(r)]
            if not outer or sum(_area(r) for r in outer) < MIN_WATER:
                continue
            inner = [r for r in _rings(e.get('members', []), 'inner', sxy) if _area(r) >= 0.002]
            water.append(''.join(_path(simplify(r, 0.015), True) for r in outer + inner))
    return {'unit': 'nm/100, y south, origin home', 'credit': '© OpenStreetMap contributors',
            'water': ''.join(water), 'rivers': ''.join(rivers), 'motorways': ''.join(motorways), 'trunks': ''.join(trunks),
            'runways': ''.join(runways)}


# ---------------------------------------------------------------- labels: towns, airports, runway heading
def _int(v):
    try:
        return int(str(v).replace(',', '').replace(' ', '').split(';')[0])
    except ValueError:
        return 0


def labels(osm, home, max_places=10, min_gap_nm=4.0, max_airports=10):
    F = Frame(home)
    places, fields, runways = [], [], []
    for e in osm['elements']:
        t = e.get('tags', {})
        if e['type'] == 'way' and t.get('aeroway') == 'runway' and e.get('geometry'):
            g = e['geometry']
            (x1, y1), (x2, y2) = F.xy(g[0]['lat'], g[0]['lon']), F.xy(g[-1]['lat'], g[-1]['lon'])
            runways.append(((x1 + x2) / 2, (y1 + y2) / 2, math.hypot(x2 - x1, y2 - y1), math.degrees(math.atan2(x2 - x1, y2 - y1)) % 180))
            continue
        c = e.get('center') or (e if 'lat' in e else None)
        if not c or not t.get('name'):
            continue
        x, y = F.xy(c['lat'], c['lon'])
        if math.hypot(x, y) > LABEL_NM:
            continue
        if t.get('place') in ('city', 'town'):
            places.append({'name': t['name'], 'lat': round(c['lat'], 4), 'lon': round(c['lon'], 4), 'x': x, 'y': y,
                           'pop': _int(t.get('population')) or (100000 if t['place'] == 'city' else 10000)})
        elif t.get('aeroway') == 'aerodrome':
            if t.get('access') in ('private', 'no') or t.get('aerodrome:type') in ('private', 'military') or t.get('military'):
                continue
            ident = t.get('iata') or t.get('faa') or t.get('local_ref') or t.get('ref') or t.get('icao')
            if not ident or len(ident) > 4:
                continue
            fields.append({'id': ident.upper(), 'lat': round(c['lat'], 4), 'lon': round(c['lon'], 4), 'x': x, 'y': y,
                           'iata': bool(t.get('iata')), 'rwy': 0.0, 'rwy_deg': None})
    for rx, ry, L, deg in runways:          # each runway to the nearest airport (within 3 nm)
        best = min(fields, key=lambda f: math.hypot(f['x'] - rx, f['y'] - ry), default=None)
        if best and math.hypot(best['x'] - rx, best['y'] - ry) < 3 and L > best['rwy']:
            best['rwy'], best['rwy_deg'] = L, deg
    fields = [f for f in fields if f['rwy'] >= 0.4 or f['iata']]          # 2,400 ft and up, or an airline airport
    # the main airport: the longest runway, if that is an airline airport with 6,000 ft or more. Its runway heading
    # (true, not the magnetic runway number) tells paths.py which way the traffic flows today. Then the nearest others.
    main = max(fields, key=lambda f: f['rwy'], default=None)
    if not (main and main['iata'] and main['rwy'] >= 1.0 and main['rwy_deg'] is not None):
        main = None
    rest = sorted((f for f in fields if f is not main), key=lambda f: math.hypot(f['x'], f['y']))
    airports = []
    for f in ([main] if main else []) + rest[:max_airports - (1 if main else 0)]:
        a = {'id': f['id'], 'lat': f['lat'], 'lon': f['lon']}
        if f is main:
            a['runway_deg'] = round(f['rwy_deg'])
        airports.append(a)
    places.sort(key=lambda p: -p['pop'])
    kept = []
    for p in places:
        if len(kept) >= max_places:
            break
        if all(math.hypot(p['x'] - k['x'], p['y'] - k['y']) >= min_gap_nm for k in kept):
            kept.append(p)
    out_places = [{'name': p['name'], 'lat': p['lat'], 'lon': p['lon'], **({'big': True} if i == 0 else {})} for i, p in enumerate(kept)]
    return {'places': out_places, 'airports': airports}


def load_osm(path):
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rt') as f:
        return json.load(f)


def build(home, data, log=print, tries=6, stop=None):
    """Fetch the extract and write osm.json, basemap.json and area.json into DATA. Retries every 10 minutes."""
    for n in range(tries):
        try:
            log('area: asking OpenStreetMap (Overpass) for the map around the query point')
            osm = fetch(home, log)
            if stop is not None and stop.is_set():     # unloaded while Overpass was answering: write nothing
                return False
            os.makedirs(data, exist_ok=True)
            with gzip.open(os.path.join(data, 'osm.json.gz'), 'wt') as f:      # ~10 MB raw, ~1.5 MB packed (it lands in backups)
                json.dump(osm, f, separators=(',', ':'))
            b = basemap(osm, home)
            with open(os.path.join(data, 'basemap.json'), 'w') as f:
                json.dump(b, f, separators=(',', ':'))
            lab = labels(osm, home)
            lab['_source'] = 'OpenStreetMap via Overpass, %s; edit config.json to change, or delete this file to rebuild' % time.strftime('%Y-%m-%d')
            with open(os.path.join(data, 'area.json'), 'w') as f:
                json.dump(lab, f, indent=1)
            log('area: map %.0f KB; %d places, airports %s' % (
                os.path.getsize(os.path.join(data, 'basemap.json')) / 1024, len(lab['places']),
                ', '.join(a['id'] + ('(rwy %d)' % a['runway_deg'] if 'runway_deg' in a else '') for a in lab['airports']) or 'none'))
            return True
        except Exception as e:
            log('area: failed (%s); %s' % (str(e)[:120], 'trying again in 10 minutes' if n + 1 < tries else 'giving up until restart'))
            if n + 1 < tries:
                if stop is not None:
                    if stop.wait(600):
                        return False
                else:
                    time.sleep(600)
    return False


if __name__ == '__main__':
    home = (float(os.environ['FW_HOME_LAT']), float(os.environ['FW_HOME_LON']))
    if len(sys.argv) >= 3 and sys.argv[1] == 'build':
        sys.exit(0 if build(home, sys.argv[2], tries=1) else 1)
    if len(sys.argv) >= 4 and sys.argv[1] == 'basemap':
        with open(sys.argv[3], 'w') as f:
            json.dump(basemap(load_osm(sys.argv[2]), home), f, separators=(',', ':'))
        sys.exit(0)
    sys.exit(__doc__)
