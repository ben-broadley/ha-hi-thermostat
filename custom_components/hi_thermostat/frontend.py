"""Serve the schedule card, so nothing has to be added by hand."""

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

CARD = "schedule-card.js"


async def async_setup_card(hass: HomeAssistant) -> None:
    """Load the card on every dashboard."""
    if "frontend" not in hass.config.components:
        return
    url = f"/{DOMAIN}/{CARD}"
    path = str(Path(__file__).parent / "www" / CARD)
    await hass.http.async_register_static_paths([StaticPathConfig(url, path, True)])
    version = (await async_get_integration(hass, DOMAIN)).version
    add_extra_js_url(hass, f"{url}?v={version}")
