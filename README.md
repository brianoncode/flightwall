# Flightwall

A Home Assistant integration for a wall tablet that tells you what's flying over your house.

Between flyovers it shows a map of the sky around home, with every aircraft on it. When one is really overhead, the
screen turns into a split-flap departures board: the flight, where it's going, how high it is and which way to look.

![The map](docs/img/map.jpg)

<p>
  <img src="docs/img/flyover.jpg" alt="Flyover board" width="49%">
  <img src="docs/img/timelapse-long-exposure.jpg" alt="Time-lapse: 19 days of flights at once" width="49%">
</p>

*Above: the map, the flyover board, and the [time-lapse](#time-lapse) of 19 real days. The map and the board use
the built-in demo data (`?demo=scope`, `?demo=flyover`) around downtown Portland, with PDX landing west: a Delta A330
from Amsterdam on its downwind leg, and the dashed line showing how it will turn in to land. Yours is drawn around
your own home, with live traffic.*

## What it does

- **Map of your area, drawn by itself.** It fetches the rivers, freeways, runways, nearby towns and airports from
  OpenStreetMap the first time it starts. You don't configure anything.
- **Aircraft you can recognise.** Nine top-down silhouettes (airliner, wide-body, regional jet, turboprop, light prop,
  helicopter, military …) sized relative to a 737, coloured by altitude.
- **Where it will go next.** Every pass is recorded, and the dashed line ahead of the featured aircraft is the path
  that earlier aircraft flew from the same spot, heading and height. Arrivals bend round to the runway, departures
  turn on course and trainers fly circuits, so it isn't just a straight line, and it gets better the longer it runs:
  [how it learns](#how-it-learns-where-aircraft-go).
- **The interesting aircraft first.** The panel cycles through the aircraft that are, or soon will be, high in your
  sky and coming your way, plus helicopters and military, not simply the nearest.
- **A flyover takeover.** When an aircraft is about to pass close overhead, the page becomes the split-flap board,
  and Home Assistant gets a `binary_sensor` and events. The included blueprint uses them to flip a wall tablet to the
  board and back.
- **Routes you can trust.** Free route databases are often wrong (they're keyed by flight number, which airlines
  reuse), so a route is shown only when it fits where the aircraft actually is and where it's heading. An optional
  FlightAware key makes the route on the flyover board exact.
- **A time-lapse of your sky.** Every pass is recorded, and each night it becomes a replay, a typical day and a
  long exposure of everything that flew over: [see below](#time-lapse).
- **Made for a tablet on the wall.** It redraws only when the data changes and glides at 5 frames a second, so it
  doesn't cook an old tablet. It reloads itself when it's updated, even in kiosk browsers that cache hard.

## Time-lapse

Every pass is kept, and each night at about 03:20 Flightwall turns the last 30 days into a time-lapse of your sky.
After a week or two you can see the shape of it: the approach and departure corridors, which way the airport is
landing, the training circuits round the small fields, the helicopter routes, and the morning and evening rushes.

![Long exposure coloured by runway direction: 19 days at once](docs/img/timelapse-runways.jpg)

*Long exposure, coloured by which way PDX was landing: two different skies over the same city.*

- **Replay:** every flight on the map minute by minute, at 5 minutes to 4 hours a second, with the runway direction in
  use at the main airport (the area's biggest with a long runway) and, in the US, its wind and cloud.
- **Typical day:** all the days laid over one another on a 24-hour clock, so you see what a normal 2 pm looks like.
- **Long exposure:** everything at once.

Colour it by activity (landing, taking off, local flying, passing through), runway direction, aircraft type or
altitude; click a legend entry to hide it; zoom closer in; open the numbers by day.

![Typical day: 19 days overlaid, midnight to midnight](docs/img/timelapse-day.gif)

*Typical day, sped up: 19 days of traffic laid over one 24-hour clock, in 12 seconds.*

To open it, add a view with the card in time-lapse mode (a **Panel** view fills the screen):

```yaml
type: custom:flightwall-card
page: history
```

Without Home Assistant it's at `/history.html`. The first version appears about an hour after the first flights are
recorded; after that it's rebuilt each night, so today's flights show up tomorrow. To put a copy on the web, see
`make-share.py` under [Tools](#tools).

*Pictures: a shared copy of real recordings, centred on a public stand-in for home (St. Vincent hospital,
Portland), which is what `make-share.py --center … --marker` makes.*

## How it learns where aircraft go

Aircraft don't fly straight on. Arrivals are turned onto the runway, departures turn on course, and trainers fly
circuits, but around any one home they follow the same few corridors over and over. So Flightwall predicts from what
earlier aircraft did, not from a model of flying:

1. **It records every pass** within 22 nm, point by point (`tracks-YYYY-MM.jsonl` in its data folder), and keeps the
   last 30 days in memory. Passes from the runway direction the main airport uses least are kept for up to six months,
   so a once-a-month wind change still has history to draw on.
2. **For the featured aircraft, it finds passes that went through the same spot** (within 1 nm), on the same heading
   (25°) and at the same height (3,500 ft), and scores them on how well they match what this aircraft is doing: its
   speed above all (an arrival slowing down and a departure speeding up share the same sky), then where it was one
   and three minutes ago, how it is turning and climbing, whether its destination lies the same way, and whether the
   same flight number flew here before (scheduled flights repeat daily).
3. **It draws a path somebody really flew:** the most typical of the five best matches, not an average that no
   aircraft flew. That path's next five minutes are moved sideways onto the aircraft and stretched to its speed.

On a new install there is nothing to match, so the line is a fainter straight guess along the present heading. Real
paths start to appear within a day, and they keep improving for weeks. On a week of Portland passes it was still
getting better when the week ran out. Measured against the paths aircraft then really flew, this matching put the
line 17% closer than a simpler nearest-match version, 37% closer for climbing departures, and found a path 99% of the
time instead of 86%. `tools/paths-backtest.py` scores it on your own recordings. All of this happens on your own
machine: the recordings never leave it.

## Install

Flightwall is a custom integration, from this repository.

- **Home Assistant 2026.11 and later:** Settings → Marketplace → Add from link → paste
  `https://github.com/mthole/flightwall` (the first time, you're asked to connect GitHub) → install **Flightwall**.
- **Older versions, with HACS:** HACS → ⋮ → Custom repositories → add `https://github.com/mthole/flightwall` as an
  **Integration** → install **Flightwall** → restart Home Assistant.
- **By hand:** copy `custom_components/flightwall` into your config folder's `custom_components/`, then restart.

If setup doesn't open by itself, go to Settings → Devices & services → Add integration → **Flightwall**. It uses
your home location and elevation from Home Assistant (set under Settings → System). Leave the FlightAware key empty
unless you have one (see [Routes](#routes)). Updates ask for a restart.

Within a minute it is tracking aircraft. The map arrives a minute or so later, once OpenStreetMap has answered. If
a dashboard was already open, reload it once so it knows the new card.

### The card

The card comes with the integration, so there is no dashboard resource to add (reload any dashboard that was open
when you installed it):

```yaml
type: custom:flightwall-card
```

It works best as the only card in a **Panel** view, where it fills the screen. It works in any other view too.

| Option | Default | |
|---|---|---|
| `view` | `map` | Between flyovers: `map`, `dome` (the sky from below: centre is straight up, the rim is the horizon), or `scope` (the map, and never take over the card). |
| `zoom` | `map_nm` (12) | Map radius in nautical miles. Not used by `dome`. |
| `kiosk` | off; on in Kiosk Satellite | On a wall tablet: a tap fires `flightwall_dismiss` (the blueprint sends the tablet back) instead of stepping to the next aircraft. |
| `aspect_ratio` | `16/10` | Outside panel and sections views, which size the card themselves. |
| `page` | | `history` for the time-lapse page. |

<img src="docs/img/dome.jpg" alt="The sky view" width="49%">

*`view: dome`: the sky as you see it lying on your back, overhead in the middle and the horizon at the rim.*

The card loads the page through Home Assistant at a secret address that only signed-in users are given. So it works
anywhere your dashboard works (https, Nabu Casa, a VPN), and nobody without the address can open it. Distances and
heights follow Home Assistant's unit system (miles and feet, or kilometres and metres). If the address ever gets out,
**Make a new page link** in the integration's options replaces it; the cards pick up the new one by themselves.

### Flip a wall tablet to the board

This is what it was built for. Our wall tablet normally shows the house: lights, doors, the weather. When you hear a
plane low overhead, by the time you look up at the tablet it has already woken and turned into the split-flap board:
the Alaska flight from Seattle, 3,200 ft, look northwest. When the plane has gone, the tablet goes back to the house
on its own (ours also turns the screen off again if nobody's in the room), and a tap sends it back sooner. Nobody has
to open anything, and the board only takes over for aircraft you could actually see, about one every ten minutes in
the day near a busy airport.

1. Make a dashboard view for the board: a **Panel** view with the card in it. Add `kiosk: true` to the card unless the
   tablet runs Kiosk Satellite (an Android kiosk app that shows up in Home Assistant as a device; there it's on
   already), so that a tap on the board sends the tablet back.
2. Import the blueprint:

   [![Open your Home Assistant instance and show the blueprint import dialog.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmthole%2Fflightwall%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fflightwall%2Fflyover_tablet.yaml)

3. Give it a **Show** action that opens that view on the tablet, and a **Go back** action that opens your usual one.
   With Kiosk Satellite, select the view on its dashboard-view entity; with Fully Kiosk, use `fully_kiosk.load_url`
   with the view's URL; with [browser_mod](https://github.com/thomasloven/hass-browser_mod), use
   `browser_mod.navigate`.

It only flips between the hours you set (07:00 to 22:00 by default), and runs in restart mode so that "back" always
has the last word. If Flightwall is reloaded mid-flyover, the tablet goes back too.

### Entities and events

| | |
|---|---|
| `binary_sensor.flightwall_flyover` | On while an aircraft is overhead. Attributes: `flight`, `airline`, `aircraft`, `registration`, `origin`, `origin_city`, `destination`, `destination_city`, `altitude_ft`, `distance_mi`, `look` (which way), `elevation_deg` (how high), `latitude`, `longitude`, `reason`, `callsign`. |
| `sensor.flightwall_aircraft_nearby` | How many aircraft are in range. Its `flights` attribute lists them in the same format as the [Flightradar24 integration](https://github.com/AlexandrErohin/home-assistant-flightradar24), so cards written for that, such as [Airspace 3D Card](https://github.com/Eastyuk/airspace-3d-card), can show Flightwall's aircraft: set the card's `entity` to this sensor. The list is kept out of the recorder. |
| event `flightwall_flyover_start` | A flyover begins: `id`, `flight`, `callsign`, `type`, `route`, `alt`, `dist_nm`, `look`, `reason`. If one follows straight on from another, there's a new start without an end in between. |
| event `flightwall_flyover_end` | It's over: `id`, `flight` (the callsign) and `why`. Also sent when Flightwall starts, with `id` null, so nothing is left waiting on a flyover from before. |
| event `flightwall_dismiss` | Someone tapped the page on a kiosk tablet. |

## Data sources

| What | From | Cost |
|---|---|---|
| Aircraft positions, every 4 to 8 s | [adsb.fi](https://adsb.fi) open data, falling back to [adsb.lol](https://adsb.lol) when it's down | Free, no account. Personal, non-commercial use. |
| Routes and airline names | [VRS standing data](https://github.com/vradarserver/standing-data) (CC0) and [adsbdb](https://www.adsbdb.com) | Free |
| Exact routes on the flyover board (optional) | [FlightAware AeroAPI](https://www.flightaware.com/aeroapi/portal/) | $0.005 a lookup; the Personal tier includes $5 a month |
| Map, towns, airports | [OpenStreetMap](https://www.openstreetmap.org/copyright) via Overpass, once | Free (ODbL; the page shows the credit) |
| Weather on the time-lapse | Iowa State University's ASOS archive, for the main airport (US airports) | Free |

### Routes

Without a key, routes come from the free databases and are shown only when they fit the aircraft's position, height
and track. Otherwise the board shows the flight number alone. With a FlightAware key, Flightwall asks FlightAware
only about aircraft about to fly over: airliners and jets, about 50 s ahead, once per flight, between 07:00 and 22:00.
It remembers each answer for a week, so tomorrow's flight with the same number usually needs no new lookup. It stops
at 30 lookups a day and 900 a month, which stays inside the free $5. You can change those limits (see below).

## Privacy

- The aircraft feeds and OpenStreetMap are only ever asked about **your home rounded to 0.1°**, a point a few miles
  away. Distances are worked out on your own machine.
- The page and its data work in distances from home, not coordinates. In Home Assistant it is served at a random
  address that only signed-in users are given.
- Everything it records stays in your config folder, under `flightwall/`. Nothing is deleted: it's about 3 MB a day
  (1 GB a year), and it's in your Home Assistant backups. Delete old `tracks-*.jsonl` and `passes-*.jsonl` months to
  make room; the time-lapse uses the last 30 days.
- Without Home Assistant, the page has no login: anyone who can reach the port sees it, so keep it on your home
  network.

## Settings

Nothing needs setting. To change something, put a `config.json` in `<config>/flightwall/` with just the keys you
want to change; it is re-read within seconds, with no restart. See [docs/configuration.md](docs/configuration.md).
For example:

```json
{
  "map_nm": 15,
  "flyover": { "lead_s": 40 },
  "landmarks": [{ "name": "Mt Hood", "lat": 45.3736, "lon": -121.696 }]
}
```

To redraw the map (for new roads, say), delete `<config>/flightwall/area.json` and reload the integration. Moving
house is different: the recorded tracks are measured from the old home, so start a fresh `flightwall/` folder.

## Without Home Assistant

The same code runs on its own in Docker and serves the page on port 8099:

```bash
git clone https://github.com/mthole/flightwall && cd flightwall
cp .env.example .env        # your home's latitude and longitude, and your time zone
mkdir -p data               # before the first start, or Docker makes it owned by root
docker compose up -d
```

Then open `http://<that machine>:8099` (no login: keep it on your home network). Settings go in `data/config.json`;
set `home_elev_ft` there, since there's no Home Assistant to supply it, and `"units": "metric"` if you want it.
Add `?kiosk=1` to the address on a wall tablet so a tap sends `-home`. Flyovers are POSTed to `FW_WEBHOOK_URL` with `-start`, `-end`, `-home`
(a tap) or `-beat` (a heartbeat every 5 minutes) added to the end. A Home Assistant webhook trigger works there too.
`?demo=flyover` (also `scope`, `quiet`, `flyover-noroute`, `flyover-airline`, `offline`) shows canned data.

## Tools

`tools/` (in this repository, not installed with the integration) holds what's used to tune it on recorded data.
They need Python 3 and a copy of the data folder (`<config>/flightwall`, or `data/` in Docker):

```bash
python3 tools/analyze.py DATA                       # pass statistics, for the flyover thresholds
python3 tools/paths-backtest.py DATA eval           # how good the path prediction is (also: fit, steady)
FW_HOME_LAT=… FW_HOME_LON=… python3 tools/make-share.py DATA OUT --center LAT,LON --where "Pioneer Square" --marker
```

`make-share.py` makes a static copy of the time-lapse to put on the web, centred on a public place you choose
(`--marker` draws the home marker there), so it doesn't show where you live. Don't publish copies centred on two
different places: together they narrow down where home is. A copy centred on your house needs `--show-home`, and
shows where you live to anyone with the link.

## Licence

MIT. The typeface is [Barlow Condensed](https://github.com/jpt/barlow) under the SIL Open Font License
(`custom_components/flightwall/www/OFL.txt`).
