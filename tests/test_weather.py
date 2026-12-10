"""Weather in chat (backend/weather): real figures for the city in the
profile, a word of care in the greeting on a notable day, and nothing about
the user sent except the city's name."""

import asyncio
from datetime import UTC, datetime

import httpx

from backend.conversation.greeting import render_greeting
from backend.gmmar.initiative import FollowUpFrequency
from backend.gmmar.session_modes import SessionType
from backend.schemas import ChatResponse
from backend.weather import WeatherLookup, WeatherService, asks_about_weather, greeting_line, weather_note
from dataclasses import replace

from backend.weather.report import AirQuality, Place, notable_today, parse_forecast
from backend.weather.service import choose_place, country_code_for
from test_conversation_api import _setup, _teardown

BETHLEHEM = Place("Bethlehem", "Pennsylvania", "US", 40.62, -75.37)


def forecast(*, now=3.0, high=5.0, low=-1.0, code=61, precipitation=4.0, snowfall=0.0, tomorrow_code=2, feels_high=4.0, uv=1.2):
    return {
        "current": {
            "time": "2026-12-10T09:00",
            "temperature_2m": now,
            "apparent_temperature": now - 4,
            "weather_code": 3,
            "wind_speed_10m": 19.3,
        },
        "hourly": {
            "time": [f"2026-12-10T{h:02d}:00" for h in range(24)],
            "precipitation_probability": [20] * 12 + [70] * 6 + [40] * 6,
        },
        "daily": {
            "weather_code": [code, tomorrow_code],
            "temperature_2m_max": [high, 7.0],
            "temperature_2m_min": [low, -2.0],
            "precipitation_probability_max": [70, 10],
            "precipitation_sum": [precipitation, 0.0],
            "snowfall_sum": [snowfall, 0.0],
            "apparent_temperature_max": [feels_high, 5.0],
            "sunrise": ["2026-12-10T07:12", "2026-12-11T07:13"],
            "sunset": ["2026-12-10T16:36", "2026-12-11T16:36"],
            "uv_index_max": [uv, 1.0],
        },
    }


def report(**kwargs):
    return parse_forecast(BETHLEHEM, forecast(**kwargs), datetime(2026, 12, 10, 14, tzinfo=UTC))


def test_weather_questions_are_recognised_and_other_talk_is_not():
    for message in (
        "Should I take an umbrella this afternoon?",
        "What's the weather like?",
        "Is it going to snow?",
        "Do I need a coat today?",
        "Is it cold outside?",
        "Is there time for a walk before dark?",
        "What time is sunset?",
        "How is the air quality today?",
        "Do I need sunscreen?",
        "今天天气怎么样？",
    ):
        assert asks_about_weather(message), message
    for message in ("I watered my tomato plants.", "We had a brainstorm at the club.", "My training starts Monday."):
        assert not asks_about_weather(message), message
    assert asks_about_weather("And tomorrow?", follows_weather=True)
    assert not asks_about_weather("And tomorrow?")


def test_the_note_gives_real_figures_in_the_users_units():
    note = weather_note(WeatherLookup("ok", report()), "fahrenheit", location="Bethlehem, PA")["content"]
    assert "Weather for Bethlehem, Pennsylvania, from Open-Meteo, checked at 9:00 am" in note
    assert "Now: 37°F, overcast, feels like 30°F, wind 12 mph." in note
    assert "Today: high 41°F, low 30°F; light rain" in note
    assert "sunrise 7:12 am, sunset 4:36 pm" in note
    assert "morning 20%, afternoon 70%, evening 40%" in note
    assert "Tomorrow: high 45°F, low 28°F; partly cloudy" in note
    assert "never add other details or guess" in note
    celsius = weather_note(WeatherLookup("ok", report()), "celsius", location="York")["content"]
    figures = celsius.split("\n", 1)[1]
    assert "Now: 3°C" in figures and "km/h" in figures and "°F" not in figures


def test_heat_uv_and_air_quality_are_given_when_they_matter():
    hot = report(high=33.0, low=22.0, precipitation=0.0, code=0, feels_high=38.0, uv=9.4)
    note = weather_note(WeatherLookup("ok", hot), "fahrenheit", location="Phoenix")["content"]
    assert "Today: high 91°F (feels like up to 100°F), low 72°F; clear sky" in note
    assert "UV index 9 (very high: shade, a hat and sunscreen help)" in note
    # A low UV index and an ordinary feels-like are not mentioned.
    plain = weather_note(WeatherLookup("ok", report()), "fahrenheit", location="Bethlehem")["content"]
    assert "UV index" not in plain and "feels like up to" not in plain

    good = replace(report(), air=AirQuality(us_aqi=42, european_aqi=18))
    assert "Air quality now: 42 on the US AQI, good." in weather_note(WeatherLookup("ok", good), "fahrenheit", location="x")["content"]
    assert "Air quality now: 18 on the European AQI, good." in weather_note(WeatherLookup("ok", good), "celsius", location="x")["content"]
    poor = replace(report(high=12.0, low=4.0, precipitation=0.0, code=2), air=AirQuality(us_aqi=128, european_aqi=65))
    poor_note = weather_note(WeatherLookup("ok", poor), "fahrenheit", location="x")["content"]
    assert "128 on the US AQI, unhealthy for sensitive groups, including older adults" in poor_note
    assert "keep time outdoors short" in poor_note


def test_a_hot_feeling_day_or_poor_air_gets_a_word_in_the_greeting():
    muggy = report(high=30.0, low=22.0, precipitation=0.0, code=1, feels_high=36.0)
    assert notable_today(muggy) == "hot"
    assert greeting_line(muggy, "fahrenheit") == (
        "It's going to be very hot today, up to 86°F, feeling like 97°F, so keep some water close by and stay cool."
    )
    smoky = replace(report(high=12.0, low=4.0, precipitation=0.0, code=2), air=AirQuality(us_aqi=160, european_aqi=70))
    assert notable_today(smoky, "fahrenheit") == "poor_air"
    assert greeting_line(smoky, "fahrenheit") == (
        "The air quality is poor today, so it may be best to keep time outdoors short."
    )
    fine = replace(report(high=12.0, low=4.0, precipitation=0.0, code=2), air=AirQuality(us_aqi=60, european_aqi=30))
    assert greeting_line(fine, "fahrenheit") is None


def test_without_figures_the_reply_says_why_and_never_guesses():
    no_city = weather_note(None, "celsius", location="")["content"]
    assert "Settings, under About you" in no_city and "Never guess" in no_city
    not_found = weather_note(WeatherLookup("not_found"), "celsius", location="Bethlehm")["content"]
    assert "Bethlehm" in not_found and "Never guess" in not_found
    down = weather_note(WeatherLookup("unavailable"), "celsius", location="York")["content"]
    assert "can't check it at the moment" in down


def test_only_a_notable_day_gets_a_word_in_the_greeting():
    assert notable_today(report()) == "icy"
    assert notable_today(report(code=95)) == "storm"
    assert notable_today(report(snowfall=3.0)) == "snow"
    assert notable_today(report(low=-14.0, precipitation=0.0)) == "very_cold"
    assert notable_today(report(high=35.0, low=22.0, precipitation=0.0, code=0)) == "hot"
    assert notable_today(report(high=12.0, low=4.0, precipitation=0.0, code=2)) is None
    assert greeting_line(report(), "fahrenheit") == (
        "It may be icy today, down to 30°F, so take care on steps and paths if you go out."
    )
    assert greeting_line(report(high=12.0, low=4.0, precipitation=0.0, code=2), "celsius") is None


def greet(**kwargs):
    return render_greeting(
        session_type=SessionType.TALK,
        assistant_name="Mei",
        preferred_name=None,
        follow_up_frequency=FollowUpFrequency.SOMETIMES,
        **kwargs,
    )


def test_the_greeting_says_it_after_the_introduction():
    line = "It may be icy today, down to 30°F, so take care on steps and paths if you go out."
    assert greet(local_hour=9, ask_mood=True, weather_line=line) == (
        f"Good morning. I'm Mei. {line} How are you doing today?"
    )
    # The longer introduction: after "and I'm glad you're here."
    text = greet(local_hour=9, variant=1, weather_line=line)
    assert text.startswith(f"Good morning! I'm Mei, and I'm glad you're here. {line} ")
    # Not in the evening, not in Chinese, not about a photo.
    assert line not in greet(local_hour=19, weather_line=line)
    assert line not in greet(local_hour=9, language="mandarin", weather_line=line)
    assert line not in greet(local_hour=9, photo_title="Our garden", weather_line=line)


def test_the_right_place_is_chosen_from_the_state_without_sending_it():
    results = [
        {"name": "Bethlehem", "admin1": "West Bank", "country": "Palestinian Territory", "country_code": "PS", "latitude": 31.7, "longitude": 35.2},
        {"name": "Bethlehem", "admin1": "Pennsylvania", "country": "United States", "country_code": "US", "latitude": 40.62, "longitude": -75.37},
        {"name": "Bethlehem", "admin1": "Georgia", "country": "United States", "country_code": "US", "latitude": 33.9, "longitude": -83.7},
    ]
    chosen = lambda **kw: choose_place(results, **kw).admin1  # noqa: E731
    assert chosen(qualifiers=[], us_state="ga", country_code="US") == "Georgia"
    assert chosen(qualifiers=["pa"], us_state=None, country_code="US") == "Pennsylvania"
    assert chosen(qualifiers=["pennsylvania"], us_state=None, country_code=None) == "Pennsylvania"
    assert chosen(qualifiers=[], us_state=None, country_code=None) == "West Bank"
    # "Another country" with the country chosen from the list.
    assert chosen(qualifiers=[], us_state=None, country_code="PS") == "West Bank"


def test_the_service_sends_only_the_city_and_keeps_answers_for_an_hour(monkeypatch):
    monkeypatch.setenv("WEATHER_LOOKUP", "on")
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if "geocoding" in request.url.host:
            return httpx.Response(200, json={"results": [
                {"name": "Bethlehem", "admin1": "Pennsylvania", "country": "United States", "country_code": "US", "latitude": 40.62, "longitude": -75.37},
            ]})
        if "air-quality" in request.url.host:
            return httpx.Response(200, json={"current": {"us_aqi": 42, "european_aqi": 18}})
        return httpx.Response(200, json=forecast())

    now = [0.0]
    service = WeatherService(transport=httpx.MockTransport(handle), clock=lambda: now[0])

    async def run():
        first = await service.lookup(location="Bethlehem, PA", us_state="pa", country="united_states")
        assert first.status == "ok" and first.report.place.label == "Bethlehem, Pennsylvania"
        assert first.report.air == AirQuality(us_aqi=42, european_aqi=18)
        assert str(requests[2].url).startswith("https://air-quality-api.open-meteo.com/")
        assert "latitude=40.62" in str(requests[2].url) and "Bethlehem" not in str(requests[2].url)
        geocode = requests[0]
        assert dict(geocode.url.params) == {"name": "Bethlehem", "count": "10", "language": "en", "format": "json"}
        assert geocode.headers["user-agent"] == "PersonaBot-weather/1.0"
        assert "latitude=40.62" in str(requests[1].url)
        await service.lookup(location="Bethlehem, PA", us_state="pa", country="united_states")
        assert len(requests) == 3  # every answer kept
        now[0] += 3601
        await service.lookup(location="Bethlehem, PA", us_state="pa", country="united_states")
        assert len(requests) == 5  # a fresh forecast and air quality; the place is still known

    asyncio.run(run())


def test_the_weather_is_still_given_when_air_quality_is_down(monkeypatch):
    monkeypatch.setenv("WEATHER_LOOKUP", "on")

    def handle(request):
        if "geocoding" in request.url.host:
            return httpx.Response(200, json={"results": [{"name": "York", "latitude": 53.96, "longitude": -1.08}]})
        if "air-quality" in request.url.host:
            return httpx.Response(503)
        return httpx.Response(200, json=forecast())

    async def run():
        found = await WeatherService(transport=httpx.MockTransport(handle)).lookup(location="York")
        assert found.status == "ok" and found.report.air is None

    asyncio.run(run())


def test_the_service_says_when_it_cannot_help(monkeypatch):
    monkeypatch.setenv("WEATHER_LOOKUP", "on")

    def nothing(request):
        return httpx.Response(200, json={})

    def broken(request):
        return httpx.Response(503)

    async def run():
        assert (await WeatherService(transport=httpx.MockTransport(nothing)).lookup(location="Nowhereville")).status == "not_found"
        assert (await WeatherService(transport=httpx.MockTransport(broken)).lookup(location="York")).status == "unavailable"
        monkeypatch.setenv("WEATHER_LOOKUP", "off")
        assert (await WeatherService(transport=httpx.MockTransport(nothing)).lookup(location="York")).status == "unavailable"

    asyncio.run(run())


def test_a_weather_question_gets_the_figures_and_the_source_line(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        monkeypatch.setenv("WEATHER_LOOKUP", "on")
        calls = []
        lookups = []
        profile = {"values": {"location": "Bethlehem", "us_state": "pa", "country": "united_states"}}

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return profile

        async def respond(**kwargs):
            calls.append(kwargs)
            return ChatResponse(message="Yes, I'd take one.")

        class FakeWeather:
            async def lookup(self, **kwargs):
                lookups.append(kwargs)
                return WeatherLookup("ok", report())

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main, "safety_service", None)
        monkeypatch.setattr(main, "weather_service", FakeWeather())
        try:
            created = await client.post("/conversations", json={"title": "Chat"})
            conversation = created.json()["id"]

            def weather_context(call):
                return [c for c in call["approved_context"] if c["type"] == "weather"]

            answer = await client.post("/chat", json={"conversation_id": conversation, "message": "Should I take an umbrella?"})
            assert answer.status_code == 200
            assert lookups == [{"location": "Bethlehem", "us_state": "pa", "country": "united_states", "country_other": None}]
            assert "light rain" in weather_context(calls[-1])[0]["content"]
            assert answer.json()["assistant_message"]["metadata"]["weather"] == {
                "place": "Bethlehem, Pennsylvania",
                "source": "Open-Meteo",
                "checked_at": "9:00 am",
            }

            # "And tomorrow?" carries on; other talk gets no weather.
            await client.post("/chat", json={"conversation_id": conversation, "message": "And tomorrow?"})
            assert weather_context(calls[-1]) and len(lookups) == 2
            other = await client.post("/chat", json={"conversation_id": conversation, "message": "I watered my tomatoes."})
            assert not weather_context(calls[-1]) and len(lookups) == 2
            assert "weather" not in other.json()["assistant_message"]["metadata"]

            # No city: the reply is told to say so, and nothing is looked up.
            profile["values"] = {"country": "united_states"}
            await client.post("/chat", json={"conversation_id": conversation, "message": "Is it going to rain?"})
            assert "Settings, under About you" in weather_context(calls[-1])[0]["content"]
            assert len(lookups) == 2
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_the_country_from_the_profile_picks_among_places_of_the_same_name():
    assert country_code_for("united_states", None) == "US"
    assert country_code_for("other", "gb") == "GB"
    assert country_code_for("other", "") is None
    assert country_code_for("prefer_not_to_say", "gb") is None
    york = [
        {"name": "York", "admin1": "Pennsylvania", "country": "United States", "country_code": "US", "latitude": 39.96, "longitude": -76.73},
        {"name": "York", "admin1": "England", "country": "United Kingdom", "country_code": "GB", "latitude": 53.96, "longitude": -1.08},
    ]
    assert choose_place(york, qualifiers=[], us_state=None, country_code="GB").admin1 == "England"
    assert choose_place(york, qualifiers=[], us_state=None, country_code="US").admin1 == "Pennsylvania"


def test_without_a_country_the_reply_asks_for_country_and_city():
    content = weather_note(None, "celsius", location="", country_known=False)["content"]
    assert "add their country and city in Settings, under About you" in content
    assert "add their country" not in weather_note(None, "celsius", location="")["content"]
