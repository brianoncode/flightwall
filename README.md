# Flightwall

A Home Assistant integration for a wall tablet that tells you what's flying over your house.

Between flyovers it shows a map of the sky around home, with every aircraft on it. When one is really overhead, the
screen turns into a split-flap departures board: the flight, where it's going, how high it is and which way to look.

![The map](docs/img/map.jpg)

<p>
  <img src="docs/img/flyover.jpg" alt="Flyover board" width="49%">
  <img src="docs/img/dome.jpg" alt="Sky dome" width="49%">
</p>

*Pictures: real traffic and canned demo data, around downtown Portland. Yours is drawn around your own home.*

## What it does

- **Map of your area, drawn by itself.** It fetches the rivers, freeways, runways, nearby towns and airports from
  OpenStreetMap the first time it starts. You don't configure anything.
- **Aircraft you can recognise.** Nine top-down silhouettes (airliner, wide-body, regional jet, turboprop, light prop,
  helicopter, military …) sized relative to a 737, coloured by altitude.
- **Where it will go next.** Every pass is recorded, and the dashed line ahead of the featured aircraft is the path
  that earlier aircraft flew from the same spot, heading and height. Arrivals bend round to the runway, departures
  turn on course and trainers fly circuits, so it isn't just a straight line.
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

![Long exposure: 19 days at once](docs/img/timelapse-long-exposure.jpg)

- **Replay:** every flight on the map minute by minute, at 5 minutes to 4 hours a second, with the runway in use and
  (in the US) the wind and cloud from the nearest airport's weather reports.
- **Typical day:** all the days laid over one another on a 24-hour clock, so you see what a normal 2 pm looks like.
- **Long exposure:** everything at once.

Colour it by activity (landing, taking off, local flying, passing through), runway direction, aircraft type or
altitude; click a legend entry to hide it; zoom closer in; open the numbers by day.

![Typical day: 19 days overlaid at 14:08](docs/img/timelapse-typical-day.jpg)

To open it, add a view with the card in time-lapse mode (a **Panel** view fills the screen):

```yaml
type: custom:flightwall-card
page: history
```

Without Home Assistant it's at `/history.html`. There's nothing to show until it has recorded for a day.
To put a copy on the web, see `make-share.py` under [Tools](#tools).

*Pictures: a shared copy of real recordings, centred on a public stand-in for home (St. Vincent hospital,
Portland), which is what `make-share.py --center … --marker` makes.*

## Install

Flightwall is a custom integration, from this repository.

- **Home Assistant 2026.11 and later:** Settings → Marketplace → Add from link → paste
  `https://github.com/mthole/flightwall` → install **Flightwall**. Restart Home Assistant.
- **HACS:** HACS → ⋮ → Custom repositories → add `https://github.com/mthole/flightwall` as an **Integration** →
  install **Flightwall**. Restart Home Assistant.
- **By hand:** copy `custom_components/flightwall` into your config folder's `custom_components/`. Restart.

Then go to Settings → Devices & services → Add integration → **Flightwall**. It uses your home location
(Settings → System → General). Leave the FlightAware key empty unless you have one (see [Routes](#routes)).

Within a minute it is tracking aircraft. The map arrives a minute or so later, once OpenStreetMap has answered.

### The card

The card comes with the integration, so there is no dashboard resource to add:

```yaml
type: custom:flightwall-card
```

It works best as the only card in a **Panel** view, where it fills the screen. It works in any other view too.

| Option | Default | |
|---|---|---|
| `view` | `map` | Between flyovers: `map`, `dome` (the sky from below: centre is straight up, the rim is the horizon), or `scope` (the map, and never take over the card). |
| `zoom` | `12` | Map radius in nautical miles. |
| `kiosk` | off; on in Kiosk Satellite | On a wall tablet: a tap fires `flightwall_dismiss` (the blueprint sends the tablet back) instead of stepping to the next aircraft. |
| `aspect_ratio` | `16/10` | Outside a panel view. |
| `page` | | `history` for the time-lapse page. |

The card loads the page through Home Assistant at a secret address that only signed-in users are given. So it works
anywhere your dashboard works (https, Nabu Casa, a VPN), and nobody without the address can open it.

### Flip a wall tablet to the board

This is what it was built for. Our wall tablet normally shows the house: lights, doors, the weather. When you hear a
plane low overhead, by the time you look up at the tablet it has already woken and turned into the split-flap board:
the Alaska flight from Seattle, 3,200 ft, look northwest. When the plane has gone, the tablet goes back to the house
on its own (ours also turns the screen off again if nobody's in the room), and a tap sends it back sooner. Nobody has
to open anything, and the board only takes over for aircraft you could actually see, about one every ten minutes in
the day near a busy airport.

Import the blueprint:

[![Open your Home Assistant instance and show the blueprint import dialog.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmthole%2Fflightwall%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fflightwall%2Fflyover_tablet.yaml)

Then give it a **Show** action and a **Go back** action for your tablet. For example, with
Kiosk Satellite or Fully Kiosk, select the dashboard view; with
[browser_mod](https://github.com/thomasloven/hass-browser_mod), use `browser_mod.navigate`. It only flips between the
hours you set (07:00 to 22:00 by default). It runs in restart mode so that "back" always has the last word.

### Entities and events

| | |
|---|---|
| `binary_sensor.flightwall_flyover` | On while an aircraft is overhead. Its attributes give the flight, airline, aircraft, route, altitude, distance, which way to look and how high. |
| `sensor.flightwall_aircraft_nearby` | How many aircraft are in range. Its `flights` attribute lists them in the same format as the [Flightradar24 integration](https://github.com/AlexandrErohin/home-assistant-flightradar24), so cards written for that, such as [Airspace 3D Card](https://github.com/Eastyuk/airspace-3d-card), can show Flightwall's aircraft: set the card's `entity` to this sensor. The list is kept out of the recorder. |
| event `flightwall_flyover_start` / `_end` | The same moments, with the flight's details. |
| event `flightwall_dismiss` | Someone tapped the page on a kiosk tablet. |

## Data sources

| What | From | Cost |
|---|---|---|
| Aircraft positions, every 4 to 8 s | [adsb.fi](https://adsb.fi) open data, falling back to [adsb.lol](https://adsb.lol) when it's down | Free, no account. Personal, non-commercial use. |
| Routes and airline names | [VRS standing data](https://github.com/vradarserver/standing-data) (CC0) and [adsbdb](https://www.adsbdb.com) | Free |
| Exact routes on the flyover board (optional) | [FlightAware AeroAPI](https://www.flightaware.com/aeroapi/portal/) | $0.005 a lookup; the Personal tier includes $5 a month |
| Map, towns, airports | [OpenStreetMap](https://www.openstreetmap.org/copyright) via Overpass, once | Free (ODbL; the page shows the credit) |
| Weather on the time-lapse | Iowa State University's ASOS archive (US airports) | Free |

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
- Everything it records (every pass, about 3 MB a day) stays in your config folder, under `flightwall/`.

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

To redraw the map after you move, delete `<config>/flightwall/area.json` and reload the integration.

## Without Home Assistant

The same code runs on its own in Docker and serves the page on port 8099:

```bash
cp .env.example .env        # your home's latitude and longitude, at least
docker compose up -d
```

Then open `http://<that machine>:8099`. Flyovers are POSTed to `FW_WEBHOOK_URL` with `-start`, `-end`, `-home`
(a tap) or `-beat` (a heartbeat every 5 minutes) added to the end. A Home Assistant webhook trigger works there too.
`?demo=flyover` (also `scope`, `quiet`, `flyover-noroute`, `flyover-airline`, `offline`) shows canned data.

## Tools

`tools/` holds what's used to tune it on recorded data. Point them at the data folder: `analyze.py` (pass
statistics, for the flyover thresholds), `paths-backtest.py` (how good the path prediction is), and `make-share.py`
(a static copy of the time-lapse to put on the web; `--center LAT,LON` centres it on a public point, so it doesn't
show where you live, and `--marker` puts the home marker on that point instead).

## Licence

MIT. The typeface is [Barlow Condensed](https://github.com/jpt/barlow) under the SIL Open Font License
(`custom_components/flightwall/www/OFL.txt`).
