# Configuration

Flightwall reads four layers, later ones winning:

1. `defaults.json` in the integration (don't edit it: updates replace it);
2. `area.json` in the data folder: towns, airports and the main runway, found on OpenStreetMap the first time;
3. what Home Assistant knows: your home's elevation and unit system (not in Docker);
4. your `config.json` in the data folder, if there is one.

The data folder is `<config>/flightwall/` in Home Assistant, and `./data/` in Docker. Put in `config.json` only the
keys you want to change. Dictionaries merge two levels deep, so `{"flyover": {"lead_s": 40}}` keeps the other flyover
settings, and `{"flyover": {"low": {"min_elev_deg": 25}}}` the other `low` ones; lists (`places`, `airports`, `landmarks`) replace the whole list. Changes are picked up within seconds.

Distances are in nautical miles (nm; 1 nm = 1.15 mi), heights in feet, angles in degrees above the horizon.

| Key | Default | |
|---|---|---|
| `scope_nm` | `20` | Range of the aircraft list (and `sensor.flightwall_aircraft_nearby`). Aircraft up to 15% beyond it stay listed, so they don't flicker in and out at the edge. |
| `map_nm` | `12` | Radius of the map. `?zoom=` or the card's `zoom` overrides it for one screen. |
| `home_elev_ft` | Home Assistant's elevation; `0` in Docker | Ground height at home, for "how high in the sky", which decides flyovers. In Docker, set it. |
| `units` | Home Assistant's unit system; `imperial` in Docker | How the page shows distances and heights: `imperial` (miles, feet) or `metric` (kilometres, metres). Settings here stay in nm and feet. |
| `poll_s` / `poll_close_s` | `8` / `4` | Seconds between position updates; the shorter one while anything is within 8 nm or a flyover is on. |
| `receiver_url` | none | Your own ADS-B receiver, read first while it answers: the address of its map (`http://<host>/tar1090/`, or `http://<host>:8080/` for PiAware) or of its `data/aircraft.json`. Usually set under Configure in Home Assistant, or `FW_RECEIVER_URL` in Docker. |
| `poll_receiver_s` | `2` | Seconds between position updates while they come from your receiver. |
| `places` | from OpenStreetMap | Labels on the map: `[{"name", "lat", "lon", "big"?}]`. Up to ten towns, at least 4 nm apart, biggest first. |
| `landmarks` | none | Far-off things to point at from the rim of the map, such as mountains: `[{"name", "lat", "lon"}]`. |
| `airports` | from OpenStreetMap | `[{"id", "lat", "lon", "runway_deg"?}]`. One airport may have `runway_deg`, its main runway's true heading; it is the main airport. Path prediction uses it to tell which way the traffic is flowing, and the time-lapse for landings and take-offs, the runway direction and the weather. Without one, those are left out. |
| `flyover.low` | `{"max_alt_ft": 15000, "min_elev_deg": 30, "max_nm": 4, "exit_elev_deg": 15}` | A low aircraft is a flyover once it is (or within `lead_s` will be) at least `min_elev_deg` up and within `max_nm`; it ends below `exit_elev_deg`. |
| `flyover.high` | `{"min_elev_deg": 55, "exit_elev_deg": 35}` | The same for aircraft above `max_alt_ft`: they need to be nearly overhead. |
| `flyover.lead_s` | `30` | How far ahead to start the takeover. |
| `flyover.min_hold_s` / `max_hold_s` | `25` / `240` | Shortest and longest takeover. |
| `flyover.cooldown_s` | `600` | The same aircraft can't take over again for this long (circling helicopters). |
| `flyover.kinds` | all | Which kinds may take over: `large` (airliners and big jets), `small` (regional and business jets), `light` (light aircraft and gliders), `heli`, `military`, `other` (anything the feed doesn't say). An empty list means all. |
| `aeroapi.enabled` | `true` | Use the FlightAware key, if one is set. |
| `aeroapi.max_per_day` / `max_per_month` | `30` / `900` | Caps on lookups. At $0.005 each, 1,000 a month is the free $5. |
| `aeroapi.hours` | `["07:00", "22:00"]` | Only look routes up between these times (local time; in Docker, set `TZ`). |
| `aeroapi.relearn_days` | `7` | Reuse FlightAware's answer for the same flight number for this long. |
| `keep_months` | `7` | Delete pass and track logs (below) more than this many whole months old, each night at about 03:20. Seven keeps all that path prediction and the time-lapse can use; fewer leaves path prediction less history for the runway direction that is seldom used. `0` keeps everything. |

## Files in the data folder

| | |
|---|---|
| `passes-YYYY-MM.jsonl` | One line per aircraft that passed within 15 nm: closest approach, highest angle, type, route. `tools/analyze.py` summarises it. |
| `tracks-YYYY-MM.jsonl` | Every pass within 22 nm, point by point, relative to home: what path prediction and the time-lapse use (about 3 MB a day). Months older than `keep_months` are deleted. |
| `cache.json` | Routes, airlines, aircraft (registration and type from adsbdb) and FlightAware's answers, kept between restarts. |
| `aeroapi.json` | Lookups used today and this month, saved before each lookup. If it can't be read or written, FlightAware lookups stop until it's fixed (delete it to start counting again). |
| `area.json`, `basemap.json`, `osm.json.gz` | The area, the map, and the OpenStreetMap extract they came from. Delete `area.json` and reload the integration (restart the container) to build them again. |
| `history-data.json` / `.bin` | The time-lapse page's data, rebuilt nightly at about 03:20. |
