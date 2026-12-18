"""Shared base for Flightwall's entities: they read the collector's latest snapshot (memory only, no I/O)."""
from __future__ import annotations

import math
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from . import server as engine
from .const import DOMAIN, SIGNAL_UPDATE

SCAN_INTERVAL = timedelta(seconds=10)     # a backstop: flyover starts and ends are pushed at once


class FlightwallEntity(Entity):
    _attr_has_entity_name = True

    def __init__(self, entry: ConfigEntry, key: str) -> None:
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Flightwall",
            manufacturer="Flightwall",
            model="Aircraft near home",
            sw_version=engine.VERSION,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://github.com/mthole/flightwall",
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self.async_schedule_update_ha_state))

    @property
    def available(self) -> bool:
        s = engine.snapshot
        return bool(s.get("ok")) and s.get("t", 0) > 0


def lat_lon(a: dict) -> tuple[float, float]:
    """The page works in nm east / north of home; Home Assistant users want coordinates."""
    lat0, lon0 = engine.HOME
    return round(lat0 + a["y"] / 60.0, 5), round(lon0 + a["x"] / (60.0 * math.cos(math.radians(lat0))), 5)


def fr24_flight(a: dict) -> dict:
    """One aircraft in the shape of the Flightradar24 integration's `flights` attribute, so cards made for it
    (airspace-3d-card, Flightradar24's own map card) can show flightwall's data. Altitude in ft, speeds in kt and
    ft/min, distance in km, as there."""
    lat, lon = lat_lon(a)
    r = a.get("route") or {}
    o, d = r.get("o") or {}, r.get("d") or {}
    return {
        "id": a["id"],
        "flight_number": (a.get("code") or "").replace(" ", "") or None,
        "callsign": a.get("cs"),
        "aircraft_registration": a.get("reg") or None,
        "aircraft_code": a.get("type") or None,
        "aircraft_model": a.get("type_name") or None,
        "aircraft_icao_24bit": (a.get("id") or "").upper() or None,
        "airline": a.get("airline"),
        "airline_short": a.get("airline"),
        "latitude": lat,
        "longitude": lon,
        "altitude": a.get("alt"),
        "heading": a.get("trk"),
        "ground_speed": a.get("gs"),
        "vertical_speed": a.get("vs"),
        "on_ground": False,
        "distance": round(a["dist"] * 1.852, 2),
        "airport_origin_code_iata": o.get("iata"),
        "airport_origin_city": o.get("city"),
        "airport_destination_code_iata": d.get("iata"),
        "airport_destination_city": d.get("city"),
    }
