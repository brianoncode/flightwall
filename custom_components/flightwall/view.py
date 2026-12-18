"""The flightwall page, served through Home Assistant at /flightwall/<token>/.

The page is loaded in an iframe by the card, which cannot add Home Assistant's access token to it, so this view does
not ask for one. Instead the path holds a random token that is only handed out to signed-in users (the
`flightwall/page` websocket command). Anyone without it gets a plain 404.
"""
from __future__ import annotations

import hmac
from urllib.parse import parse_qs

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.helpers.http import KEY_HASS

from . import server as engine
from .const import CONF_TOKEN, DOMAIN


class FlightwallView(HomeAssistantView):
    url = "/flightwall/{token}/{path:.*}"
    name = "flightwall:page"
    requires_auth = False

    async def get(self, request: web.Request, token: str, path: str) -> web.Response:
        return await self._serve(request, "GET", token, path)

    async def post(self, request: web.Request, token: str, path: str) -> web.Response:
        return await self._serve(request, "POST", token, path)

    async def _serve(self, request: web.Request, method: str, token: str, path: str) -> web.Response:
        hass = request.app[KEY_HASS]
        want = hass.data.get(DOMAIN, {}).get(CONF_TOKEN)
        if not want or not hmac.compare_digest(token.encode(), want.encode()):
            return web.Response(status=404, text="not found")
        code, body, ctype = await hass.async_add_executor_job(
            engine.respond, method, "/" + path, parse_qs(request.query_string)
        )
        return web.Response(
            status=code,
            body=body,
            headers={"Content-Type": ctype, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
