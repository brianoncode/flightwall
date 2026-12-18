"""sensor.flightwall_aircraft: how many aircraft are in range; its `flights` attribute lists them (FR24's format)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import server as engine
from .entity import SCAN_INTERVAL, FlightwallEntity, fr24_flight  # noqa: F401  (SCAN_INTERVAL is read by HA)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    add([AircraftSensor(entry)])


class AircraftSensor(FlightwallEntity, SensorEntity):
    _attr_icon = "mdi:radar"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "aircraft"
    _unrecorded_attributes = frozenset({"flights", "feed"})   # a list that changes every few seconds: keep it out of history

    def __init__(self, entry: ConfigEntry) -> None:
        super().__init__(entry, "aircraft")

    @property
    def native_value(self) -> int:
        return len(engine.snapshot.get("ac", []))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        s = engine.snapshot
        return {"feed": s.get("feed"), "flights": [fr24_flight(a) for a in s.get("ac", [])]}
