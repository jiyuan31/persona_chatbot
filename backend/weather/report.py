"""The weather for the city in the user's profile, as the reply and the
greeting use it: real figures from Open-Meteo, never the model's guess.

Without these the assistant had no weather at all, so "Should I take an
umbrella?" could only be dodged or, worse, answered from nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

Units = Literal["fahrenheit", "celsius"]
SOURCE = "Open-Meteo"


@dataclass(frozen=True)
class Place:
    name: str
    admin1: str | None
    country_code: str | None
    latitude: float
    longitude: float

    @property
    def label(self) -> str:
        """"Bethlehem, Pennsylvania": also shows the user which Bethlehem."""
        return f"{self.name}, {self.admin1}" if self.admin1 and self.admin1 != self.name else self.name


@dataclass(frozen=True)
class Day:
    code: int
    high_c: float
    low_c: float
    rain_chance: int | None
    precipitation_mm: float
    snowfall_cm: float
    # How hot it will feel at most (heat and humidity), for heat warnings.
    feels_high_c: float | None = None
    # "2026-12-10T07:12", the place's own time: "Is there time for a walk
    # before dark?"
    sunrise: str | None = None
    sunset: str | None = None
    uv_max: float | None = None


@dataclass(frozen=True)
class AirQuality:
    """Air quality now: the US index (0-500) and the European one (0-100+).
    Matters most to people with breathing or heart conditions."""

    us_aqi: int | None
    european_aqi: int | None


@dataclass(frozen=True)
class WeatherReport:
    place: Place
    fetched_at: datetime  # UTC
    local_time: str  # "2026-12-10T09:00", in the place's own time zone
    now_c: float
    feels_c: float | None
    now_code: int
    wind_kmh: float | None
    today: Day
    tomorrow: Day | None
    # Today's chance of rain by part of the day, where the forecast has it.
    parts: dict[str, int] = field(default_factory=dict)
    air: AirQuality | None = None


@dataclass(frozen=True)
class WeatherLookup:
    """``ok`` with a report; ``not_found``: no place by that name;
    ``unavailable``: the service could not be reached or answered oddly."""

    status: Literal["ok", "not_found", "unavailable"]
    report: WeatherReport | None = None


# WMO weather codes, as Open-Meteo gives them.
_CODES = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "freezing fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "light freezing drizzle",
    57: "freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "light freezing rain",
    67: "freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "light rain showers",
    81: "rain showers",
    82: "heavy rain showers",
    85: "light snow showers",
    86: "heavy snow showers",
    95: "thunderstorms",
    96: "thunderstorms with hail",
    99: "thunderstorms with heavy hail",
}
STORM_CODES = frozenset({95, 96, 99})


def describe(code: int) -> str:
    return _CODES.get(code, "mixed weather")


def units_for(profile_values: dict[str, Any] | None) -> Units:
    """°F in the United States, °C everywhere else."""
    return "fahrenheit" if (profile_values or {}).get("country") == "united_states" else "celsius"


def temperature(celsius: float, units: Units) -> str:
    if units == "fahrenheit":
        return f"{round(celsius * 9 / 5 + 32)}°F"
    return f"{round(celsius)}°C"


def wind(kmh: float, units: Units) -> str:
    return f"{round(kmh / 1.609)} mph" if units == "fahrenheit" else f"{round(kmh)} km/h"


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _day(daily: dict[str, Any], index: int) -> Day | None:
    try:
        high = _number(daily["temperature_2m_max"][index])
        low = _number(daily["temperature_2m_min"][index])
        code = daily["weather_code"][index]
    except (KeyError, IndexError, TypeError):
        return None
    if high is None or low is None or not isinstance(code, int):
        return None
    def value(key: str) -> Any:
        values = daily.get(key)
        return values[index] if isinstance(values, list) and len(values) > index else None

    chance = value("precipitation_probability_max")
    sunrise, sunset = value("sunrise"), value("sunset")
    return Day(
        code=code,
        high_c=high,
        low_c=low,
        rain_chance=int(chance) if _number(chance) is not None else None,
        precipitation_mm=_number(value("precipitation_sum")) or 0.0,
        snowfall_cm=_number(value("snowfall_sum")) or 0.0,
        feels_high_c=_number(value("apparent_temperature_max")),
        sunrise=sunrise if isinstance(sunrise, str) and len(sunrise) >= 16 else None,
        sunset=sunset if isinstance(sunset, str) and len(sunset) >= 16 else None,
        uv_max=_number(value("uv_index_max")),
    )


def parse_air(data: dict[str, Any]) -> AirQuality | None:
    """Open-Meteo's air-quality answer, or None if it has neither index."""
    current = data.get("current") or {}
    us, eu = _number(current.get("us_aqi")), _number(current.get("european_aqi"))
    if us is None and eu is None:
        return None
    return AirQuality(
        us_aqi=round(us) if us is not None else None,
        european_aqi=round(eu) if eu is not None else None,
    )


_PARTS = (("morning", 6, 12), ("afternoon", 12, 18), ("evening", 18, 23))


def _parts(hourly: dict[str, Any], today: str) -> dict[str, int]:
    times = hourly.get("time") or []
    chances = hourly.get("precipitation_probability") or []
    parts: dict[str, int] = {}
    for when, chance in zip(times, chances):
        if not isinstance(when, str) or not when.startswith(today) or _number(chance) is None:
            continue
        hour = int(when[11:13])
        for name, start, end in _PARTS:
            if start <= hour < end:
                parts[name] = max(parts.get(name, 0), int(chance))
    return parts


def parse_forecast(place: Place, data: dict[str, Any], fetched_at: datetime) -> WeatherReport | None:
    """Open-Meteo's forecast answer as a report, or None if it lacks today."""
    current = data.get("current") or {}
    daily = data.get("daily") or {}
    now_c = _number(current.get("temperature_2m"))
    code = current.get("weather_code")
    today = _day(daily, 0)
    local_time = current.get("time")
    if now_c is None or not isinstance(code, int) or today is None or not isinstance(local_time, str):
        return None
    return WeatherReport(
        place=place,
        fetched_at=fetched_at,
        local_time=local_time,
        now_c=now_c,
        feels_c=_number(current.get("apparent_temperature")),
        now_code=code,
        wind_kmh=_number(current.get("wind_speed_10m")),
        today=today,
        tomorrow=_day(daily, 1),
        parts=_parts(data.get("hourly") or {}, local_time[:10]),
    )


def _clock(local_time: str) -> str:
    """"2026-12-10T09:00" -> "9:00 am"."""
    hour, minute = int(local_time[11:13]), local_time[14:16]
    return f"{hour % 12 or 12}:{minute} {'am' if hour < 12 else 'pm'}"


def _uv_words(uv: float) -> str | None:
    """Only a UV index worth a word of care (WHO scale)."""
    if uv >= 11:
        return "extreme"
    if uv >= 8:
        return "very high"
    if uv >= 6:
        return "high"
    return None


def _day_line(label: str, day: Day, units: Units, parts: dict[str, int] | None = None) -> str:
    line = f"- {label}: high {temperature(day.high_c, units)}"
    if day.feels_high_c is not None and day.feels_high_c - day.high_c >= 2:
        line += f" (feels like up to {temperature(day.feels_high_c, units)})"
    line += f", low {temperature(day.low_c, units)}; {describe(day.code)}"
    if parts:
        line += "; chance of rain or snow: " + ", ".join(f"{name} {chance}%" for name, chance in parts.items())
    elif day.rain_chance is not None:
        line += f"; chance of rain or snow {day.rain_chance}%"
    if day.snowfall_cm >= 0.5:
        snow = f"{day.snowfall_cm / 2.54:.1f} in" if units == "fahrenheit" else f"{day.snowfall_cm:.0f} cm"
        line += f"; snow about {snow}"
    if day.uv_max is not None and (words := _uv_words(day.uv_max)):
        line += f"; UV index {round(day.uv_max)} ({words}: shade, a hat and sunscreen help)"
    if day.sunrise and day.sunset:
        line += f"; sunrise {_clock(day.sunrise)}, sunset {_clock(day.sunset)}"
    return line + "."


# Older adults are among the "sensitive groups" both indexes name, so the
# word of care starts where those groups are first advised to take it easy.
US_AQI_POOR = 101
EUROPEAN_AQI_POOR = 60


def _air_line(air: AirQuality, units: Units) -> str | None:
    if units == "fahrenheit" and air.us_aqi is not None:
        index, scale = air.us_aqi, "US AQI"
        words = (
            "good" if index <= 50 else "moderate" if index <= 100
            else "unhealthy for sensitive groups, including older adults" if index <= 150
            else "unhealthy" if index <= 200 else "very unhealthy" if index <= 300 else "hazardous"
        )
        poor = index >= US_AQI_POOR
    elif air.european_aqi is not None:
        index, scale = air.european_aqi, "European AQI"
        words = (
            "good" if index <= 20 else "fair" if index <= 40 else "moderate" if index <= 60
            else "poor" if index <= 80 else "very poor" if index <= 100 else "extremely poor"
        )
        poor = index >= EUROPEAN_AQI_POOR
    else:
        return None
    line = f"- Air quality now: {index} on the {scale}, {words}"
    if poor:
        line += (
            "; people with breathing or heart conditions, and older adults, may "
            "want to keep time outdoors short and avoid hard exercise outside"
        )
    return line + "."


def air_is_poor(air: AirQuality | None, units: Units) -> bool:
    if air is None:
        return False
    if units == "fahrenheit" and air.us_aqi is not None:
        return air.us_aqi >= US_AQI_POOR
    return air.european_aqi is not None and air.european_aqi >= EUROPEAN_AQI_POOR


_RULE = (
    "Use only these figures for anything about the weather; never add other "
    "details or guess. Give temperatures in figures with the unit used here "
    "(such as 48°F or 9°C), never spelled out. They cover today and "
    "tomorrow only: for later days, say "
    "you only have today and tomorrow. If the user asked about something else, "
    "you need not mention the weather."
)
_NO_LOCATION = (
    "The user's profile has no city, so you cannot know their weather. If they "
    "ask about the weather, say kindly that you don't know where they live, and "
    "that if they add their city in Settings, under About you, you can tell them "
    "the weather. Never guess the weather."
)


def weather_note(
    lookup: WeatherLookup | None, units: Units, *, location: str, country_known: bool = True
) -> dict[str, str]:
    """Reference context for a reply about the weather (approved_context).
    ``country_known``: the profile says which country; the city question is
    only asked after it (user_profile/definition.py)."""
    if not location:
        if not country_known:
            return {"type": "weather", "content": _NO_LOCATION.replace("add their city", "add their country and city")}
        return {"type": "weather", "content": _NO_LOCATION}
    if lookup is None or lookup.status == "unavailable" or lookup.report is None:
        if lookup is not None and lookup.status == "not_found":
            content = (
                f"No place called “{location}” (the city in the user's "
                "profile) was found by the weather service. If they ask about the "
                "weather, say you couldn't find their city, and that they can check "
                "how it is written in Settings, under About you. Never guess the weather."
            )
        else:
            content = (
                "The weather could not be checked just now. If the user asks about "
                "the weather, say plainly that you can't check it at the moment and "
                "suggest trying again a little later. Never guess the weather."
            )
        return {"type": "weather", "content": content}
    report = lookup.report
    now = f"- Now: {temperature(report.now_c, units)}, {describe(report.now_code)}"
    if report.feels_c is not None and abs(report.feels_c - report.now_c) >= 2:
        now += f", feels like {temperature(report.feels_c, units)}"
    if report.wind_kmh is not None:
        now += f", wind {wind(report.wind_kmh, units)}"
    lines = [
        f"Weather for {report.place.label}, from {SOURCE}, checked at "
        f"{_clock(report.local_time)} local time. {_RULE}",
        now + ".",
        _day_line("Today", report.today, units, report.parts),
    ]
    if report.tomorrow is not None:
        lines.append(_day_line("Tomorrow", report.tomorrow, units))
    if report.air is not None and (air := _air_line(report.air, units)):
        lines.append(air)
    return {"type": "weather", "content": "\n".join(lines)}


def weather_metadata(report: WeatherReport) -> dict[str, str]:
    """Saved with the reply: the line under it ("Weather for Bethlehem,
    Pennsylvania, from Open-Meteo at 9:00 am"), also when reopened."""
    return {
        "place": report.place.label,
        "source": SOURCE,
        "checked_at": _clock(report.local_time),
    }


# Only a day that needs a word of care is mentioned in the greeting; an
# ordinary day's weather would soon be noise.
HOT_C = 32.0  # about 90°F
VERY_COLD_C = -10.0  # about 14°F


def notable_today(report: WeatherReport, units: Units = "celsius") -> str | None:
    day = report.today
    hottest = max(day.high_c, day.feels_high_c if day.feels_high_c is not None else day.high_c)
    if day.code in STORM_CODES:
        return "storm"
    if day.snowfall_cm >= 1.0:
        return "snow"
    if day.low_c <= 0.0 and day.precipitation_mm >= 0.5:
        return "icy"
    if day.low_c <= VERY_COLD_C:
        return "very_cold"
    if hottest >= HOT_C:
        return "hot"
    if air_is_poor(report.air, units):
        return "poor_air"
    return None


def greeting_line(report: WeatherReport | None, units: Units) -> str | None:
    """One sentence for the opening greeting on a notable day, else None."""
    if report is None:
        return None
    kind = notable_today(report, units)
    day = report.today
    low = temperature(day.low_c, units)
    high = temperature(day.high_c, units)
    if day.feels_high_c is not None and day.feels_high_c - day.high_c >= 2:
        high += f", feeling like {temperature(day.feels_high_c, units)}"
    return {
        "storm": "Thunderstorms are expected today, so it may be a good day to stay in.",
        "snow": "Snow is expected today, so take care if you go out.",
        "icy": f"It may be icy today, down to {low}, so take care on steps and paths if you go out.",
        "very_cold": f"It's very cold today, down to {low}, so wrap up warm if you go out.",
        "hot": f"It's going to be very hot today, up to {high}, so keep some water close by and stay cool.",
        "poor_air": "The air quality is poor today, so it may be best to keep time outdoors short.",
        None: None,
    }[kind]


_WEATHER_WORDS = re.compile(
    r"\b(weather|forecast|rain\w*|umbrella|snow\w*|sunny|sunshine|cloudy|"
    r"temperature|degrees|icy|ice on|frost\w*|storm\w*|thunder\w*|windy|"
    r"hot (?:out|outside|today|tomorrow)|cold (?:out|outside|today|tomorrow)|"
    r"warm (?:out|outside|today|tomorrow)|need a (?:coat|jacket)|"
    r"wear a (?:coat|jacket)|heat ?wave|the heat|heat (?:advisory|warning)|"
    r"sun ?set|sun ?rise|before dark|gets? dark|daylight|air quality|smog|"
    r"smoke|smoky|wildfire smoke|uv(?: index)?|sunscreen|sunburn)\b",
    re.IGNORECASE,
)
_FOLLOW_UP = re.compile(
    r"\b(tomorrow|tonight|later|this (?:morning|afternoon|evening)|weekend|what about)\b",
    re.IGNORECASE,
)


def asks_about_weather(message: str, *, follows_weather: bool = False) -> bool:
    """Whether the reply needs the weather: the message is about it, or
    follows a weather answer ("And tomorrow?")."""
    if _WEATHER_WORDS.search(message) or "天气" in message:
        return True
    return follows_weather and bool(_FOLLOW_UP.search(message)) and len(message) <= 80
