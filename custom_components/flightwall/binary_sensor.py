"""binary_sensor.flightwall_flyover: on while an aircraft is really overhead (the page's split-flap takeover)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import server as engine
from .entity import SCAN_INTERVAL, FlightwallEntity, lat_lon  # noqa: F401  (SCAN_INTERVAL is read by HA)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    add([FlyoverSensor(entry)])


class FlyoverSensor(FlightwallEntity, BinarySensorEntity):
    _attr_icon = "mdi:airplane"

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry, "flyover")

    @property
    def available(self) -> bool:
        return True       # "off" is the right answer while the feed is down too

    @property
    def is_on(self) -> bool:
        return engine.flyover is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        f = engine.flyover
        if not f:
            return None
        a = next((x for x in engine.snapshot.get("ac", []) if x["id"] == f["id"]), None)
        out: dict[str, Any] = {"reason": f.get("reason"), "callsign": f.get("cs")}
        if a:
            r = a.get("route") or {}
            lat, lon = lat_lon(a)
            out.update(
                flight=a.get("flight"),
                airline=a.get("airline"),
                aircraft=a.get("type_name"),
                registration=a.get("reg") or None,
                origin=(r.get("o") or {}).get("iata"),
                origin_city=(r.get("o") or {}).get("city"),
                destination=(r.get("d") or {}).get("iata"),
                destination_city=(r.get("d") or {}).get("city"),
                altitude_ft=a.get("alt"),
                distance_mi=round(a["dist"] * 1.15078, 1),
                look=a.get("look"),
                elevation_deg=a.get("elev"),
                latitude=lat,
                longitude=lon,
            )
        return out
