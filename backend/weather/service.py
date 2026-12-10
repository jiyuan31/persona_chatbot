"""Looks up the weather on Open-Meteo (free, no account or key).

Privacy: only the city's name, as the user typed it (without the state they
chose, or anything else about them), goes to the place search; only the
place's coordinates go to the forecast. Requests come from the server and
carry nothing about the user. The right place among several of the same name
(Bethlehem in Pennsylvania or in Georgia) is picked here, from the profile's
state and country, so those are never sent.

Air quality comes from Open-Meteo's air-quality service, also by
coordinates only; when it cannot be reached the weather is still given.

Places are kept for a week and forecasts for an hour, so most replies and
greetings need no request at all, and the same city asked by many users is
looked up once.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from ..community.local import US_STATES
from ..user_profile.places import plain_text
from dataclasses import replace

from .report import Place, WeatherLookup, parse_air, parse_forecast

logger = logging.getLogger(__name__)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
PLACE_TTL = 7 * 24 * 3600
NOT_FOUND_TTL = 24 * 3600
FORECAST_TTL = 3600
TIMEOUT = httpx.Timeout(4.0, connect=3.0)
# A plain name for the app: nothing about the user or the deployment.
HEADERS = {"User-Agent": "PersonaBot-weather/1.0"}


def lookups_enabled() -> bool:
    """WEATHER_LOOKUP=off turns weather off (the tests do, so they never
    reach the network)."""
    return os.getenv("WEATHER_LOOKUP", "on").strip().lower() not in ("off", "0", "false", "no")


def split_location(location: str) -> tuple[str, list[str]]:
    """"Bethlehem, PA" -> ("Bethlehem", ["pa"]): the name to search for, and
    the rest, used here to choose among places of that name."""
    parts = [part.strip() for part in location.split(",") if part.strip()]
    if not parts:
        return "", []
    return parts[0], [plain_text(part) for part in parts[1:]]


def _state_words(qualifiers: list[str], us_state: str | None) -> set[str]:
    """Full state names the user gave: typed ("PA", "Pennsylvania") or chosen."""
    # US_STATES: "pa" -> "pennsylvania"; qualifiers are already plain text.
    words: set[str] = set()
    for qualifier in qualifiers:
        if qualifier in US_STATES:
            words.add(US_STATES[qualifier])
        elif qualifier in US_STATES.values():
            words.add(qualifier)
    if us_state and us_state in US_STATES:
        words.add(US_STATES[us_state])
    return words


def country_code_for(country: str | None, country_other: str | None) -> str | None:
    """The profile's country as an ISO code ("US", "GB"), or None."""
    if country == "united_states":
        return "US"
    if country == "other" and isinstance(country_other, str) and country_other.strip():
        return country_other.strip().upper()
    return None


def choose_place(
    results: list[dict[str, Any]],
    *,
    qualifiers: list[str],
    us_state: str | None,
    country_code: str | None,
) -> Place | None:
    """The best of the search results (which come most populous first): the
    state and country the user gave count most."""
    states = _state_words(qualifiers, us_state)
    best: tuple[int, int, dict[str, Any]] | None = None
    for index, result in enumerate(results):
        if not isinstance(result.get("latitude"), (int, float)) or not isinstance(
            result.get("longitude"), (int, float)
        ):
            continue
        admin = plain_text(str(result.get("admin1") or ""))
        country = plain_text(str(result.get("country") or ""))
        score = 0
        if admin and admin in states:
            score += 4
        if any(q and (q == admin or q == country) for q in qualifiers):
            score += 2
        if country_code and result.get("country_code") == country_code:
            score += 1
        if best is None or score > best[0]:
            best = (score, index, result)
    if best is None:
        return None
    chosen = best[2]
    return Place(
        name=str(chosen.get("name") or ""),
        admin1=chosen.get("admin1") or None,
        country_code=chosen.get("country_code") or None,
        latitude=float(chosen["latitude"]),
        longitude=float(chosen["longitude"]),
    )


class WeatherService:
    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._transport = transport
        self._clock = clock
        self._places: dict[str, tuple[float, Place | None]] = {}
        self._forecasts: dict[tuple[float, float], tuple[float, Any]] = {}
        self._air: dict[tuple[float, float], tuple[float, Any]] = {}

    async def lookup(
        self,
        *,
        location: str,
        us_state: str | None = None,
        country: str | None = None,
        country_other: str | None = None,
    ) -> WeatherLookup:
        if not lookups_enabled():
            return WeatherLookup("unavailable")
        name, qualifiers = split_location(location)
        if not name:
            return WeatherLookup("not_found")
        try:
            async with httpx.AsyncClient(
                timeout=TIMEOUT, headers=HEADERS, transport=self._transport
            ) as client:
                place = await self._place(
                    client,
                    name=name,
                    qualifiers=qualifiers,
                    us_state=us_state,
                    country_code=country_code_for(country, country_other),
                )
                if place is None:
                    return WeatherLookup("not_found")
                report = await self._forecast(client, place)
                if report is not None:
                    try:
                        air = await self._air_quality(client, place)
                    except (httpx.HTTPError, ValueError, KeyError, TypeError):
                        logger.warning("Air quality lookup failed.", exc_info=True)
                        air = None
                    if air is not None:
                        report = replace(report, air=air)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            logger.warning("Weather lookup failed.", exc_info=True)
            return WeatherLookup("unavailable")
        return WeatherLookup("ok", report) if report is not None else WeatherLookup("unavailable")

    async def _place(
        self,
        client: httpx.AsyncClient,
        *,
        name: str,
        qualifiers: list[str],
        us_state: str | None,
        country_code: str | None,
    ) -> Place | None:
        key = "|".join([plain_text(name), *qualifiers, us_state or "", country_code or ""])
        cached = self._places.get(key)
        if cached is not None and cached[0] > self._clock():
            return cached[1]
        response = await client.get(
            GEOCODING_URL,
            params={"name": name, "count": 10, "language": "en", "format": "json"},
        )
        response.raise_for_status()
        results = response.json().get("results") or []
        place = choose_place(results, qualifiers=qualifiers, us_state=us_state, country_code=country_code)
        self._places[key] = (self._clock() + (PLACE_TTL if place else NOT_FOUND_TTL), place)
        return place

    async def _forecast(self, client: httpx.AsyncClient, place: Place):
        key = (round(place.latitude, 2), round(place.longitude, 2))
        cached = self._forecasts.get(key)
        if cached is not None and cached[0] > self._clock():
            return cached[1]
        response = await client.get(
            FORECAST_URL,
            params={
                "latitude": key[0],
                "longitude": key[1],
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "hourly": "precipitation_probability",
                "daily": (
                    "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,precipitation_sum,snowfall_sum,"
                    "apparent_temperature_max,sunrise,sunset,uv_index_max"
                ),
                "timezone": "auto",
                "forecast_days": 2,
            },
        )
        response.raise_for_status()
        report = parse_forecast(place, response.json(), datetime.now(UTC))
        if report is not None:
            self._forecasts[key] = (self._clock() + FORECAST_TTL, report)
        return report

    async def _air_quality(self, client: httpx.AsyncClient, place: Place):
        key = (round(place.latitude, 2), round(place.longitude, 2))
        cached = self._air.get(key)
        if cached is not None and cached[0] > self._clock():
            return cached[1]
        response = await client.get(
            AIR_QUALITY_URL,
            params={"latitude": key[0], "longitude": key[1], "current": "us_aqi,european_aqi"},
        )
        response.raise_for_status()
        air = parse_air(response.json())
        self._air[key] = (self._clock() + FORECAST_TTL, air)
        return air
