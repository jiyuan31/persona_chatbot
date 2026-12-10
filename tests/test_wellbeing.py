"""Optional wellbeing questionnaires (backend/wellbeing): scoring and the page's API."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from backend.database.models import QuestionnaireResponse, UserProfile
from backend.wellbeing.questionnaires import QUESTIONNAIRES, InvalidAnswers, score
from test_conversation_api import _setup, _teardown


def test_phq4_bands_subscales_and_the_worry_follow_up():
    phq4 = QUESTIONNAIRES["phq4"]
    calm = score(phq4, [0, 1, 0, 1])
    assert (calm.total, calm.band, calm.support, calm.follow_up) == (2, "none", False, None)
    assert "diagnosis" not in calm.summary

    # Mild in total, but the two worry items reach 3: support and GAD-7 are offered.
    worried = score(phq4, [2, 1, 0, 0])
    assert worried.subscores == {"anxiety": 3, "depression": 0}
    assert (worried.band, worried.support, worried.follow_up) == ("mild", True, "gad7")
    assert "not a diagnosis" in worried.summary

    low = score(phq4, [0, 0, 2, 1])
    assert (low.support, low.follow_up) == (True, None)

    assert score(phq4, [2, 2, 1, 1]).band == "moderate"
    assert score(phq4, [3, 3, 3, 3]).band == "severe"


def test_a_result_is_named_by_what_it_measures():
    from backend.wellbeing.questionnaires import result_name

    def named(qid, answers):
        q = QUESTIONNAIRES[qid]
        return result_name(q, score(q, answers))

    assert named("phq4", [0, 0, 2, 1]) == "Some low mood"
    assert named("phq4", [2, 1, 0, 0]) == "Some worry"
    assert named("phq4", [1, 1, 1, 1]) == "Some low mood and worry"
    assert named("phq4", [1, 1, 2, 2]) == "A fair amount of low mood"
    assert named("phq4", [3, 3, 3, 3]) == "A lot of low mood and worry"
    assert named("phq4", [0, 1, 0, 1]) == "Little worry or low mood"
    assert named("gad7", [1] * 7) == "Some worry"
    assert named("gad7", [3] * 7) == "A lot of worry"
    assert named("tils", [2, 2, 2]) == "Feeling lonely"


def test_phq4_says_whether_it_is_mostly_worry_or_low_mood():
    # From the low-mood questions: no Worry questions, and it says why.
    low = score(QUESTIONNAIRES["phq4"], [1, 1, 2, 2])
    assert low.band == "moderate" and low.follow_up is None
    assert low.summary.startswith("Your answers suggest you’ve been carrying a fair amount of low mood or worry, mostly low mood.")
    # From the worry questions: the Worry questions follow, and it says so.
    worry = score(QUESTIONNAIRES["phq4"], [2, 2, 1, 0])
    assert worry.follow_up == "gad7"
    assert "mostly worry." in worry.summary
    # Both halves at their cut-off, or even: both, not "mostly".
    assert "a lot of both low mood and worry." in score(QUESTIONNAIRES["phq4"], [2, 2, 3, 3]).summary
    assert "some both" not in score(QUESTIONNAIRES["phq4"], [1, 1, 1, 1]).summary
    assert "mostly" not in score(QUESTIONNAIRES["phq4"], [0, 1, 0, 1]).summary
    # A result that offers the Worry questions never says "mostly low mood".
    for answers in ([2, 1, 3, 3], [3, 0, 2, 2], [2, 2, 3, 2]):
        result = score(QUESTIONNAIRES["phq4"], answers)
        assert result.follow_up == "gad7" and "mostly low mood" not in result.summary


def test_gad7_loneliness_and_caregiver_needs():
    assert score(QUESTIONNAIRES["gad7"], [1] * 7).band == "mild"
    assert score(QUESTIONNAIRES["gad7"], [2] * 7).support is True

    tils = QUESTIONNAIRES["tils"]
    assert score(tils, [1, 2, 2]).band == "none"
    assert score(tils, [2, 2, 2]).band == "lonely"
    # The words match what was answered: "Some of the time" to all three is
    # not "often" (it was, and said "Often lonely").
    assert "at times felt lonely" in score(tils, [2, 2, 2]).summary
    assert "often felt lonely" in score(tils, [3, 3, 2]).summary
    assert [band.label for band in tils.bands] == ["Mostly connected", "Feeling lonely"]

    rcwbs = QUESTIONNAIRES["rcwbs"]
    met = score(rcwbs, [3, 4, 5, 3, 4, 5])
    assert (met.band, met.support, met.highlights) == ("met", False, ())
    unmet = score(rcwbs, [4, 1, 2, 5, 4, 3])
    assert unmet.support is True
    assert unmet.highlights == ("time for fun with friends or family", "treating or rewarding yourself")


def test_answers_must_be_complete_and_on_the_scale():
    with pytest.raises(InvalidAnswers):
        score(QUESTIONNAIRES["phq4"], [0, 0, 0])
    with pytest.raises(InvalidAnswers):
        score(QUESTIONNAIRES["phq4"], [0, 0, 0, 4])
    # The loneliness scale starts at 1.
    with pytest.raises(InvalidAnswers):
        score(QUESTIONNAIRES["tils"], [0, 1, 1])


async def _make_caregiver(sessions, user_id):
    async with sessions() as session:
        async with session.begin():
            session.add(UserProfile(user_id=user_id, values={"caregiver_role": "caregiver"}))


def test_the_page_offers_questionnaires_and_keeps_results_for_the_user(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            overview = (await client.get("/users/me/wellbeing")).json()["questionnaires"]
            # Not a caregiver: no caregiver scale; nothing answered yet, so all are due
            # except the follow-up, which waits for a result that suggests it.
            assert [(q["id"], q["due"]) for q in overview] == [("phq4", True), ("gad7", False), ("tils", True)]
            assert overview[0]["options"][0] == {"label": "Not at all", "value": 0}

            answered = await client.post("/users/me/wellbeing/phq4", json={"answers": [2, 2, 0, 0]})
            assert answered.status_code == 201
            result = answered.json()
            assert (result["total"], result["support"], result["follow_up"]) == (4, True, "gad7")

            overview = {q["id"]: q for q in (await client.get("/users/me/wellbeing")).json()["questionnaires"]}
            assert overview["phq4"]["due"] is False
            assert overview["phq4"]["last"]["id"] == result["id"]
            assert overview["phq4"]["next_due"] is not None
            assert overview["gad7"]["due"] is True

            await client.post("/users/me/wellbeing/gad7", json={"answers": [1] * 7})
            overview = {q["id"]: q for q in (await client.get("/users/me/wellbeing")).json()["questionnaires"]}
            assert overview["gad7"]["due"] is False

            # Two weeks later the PHQ-4 is due again.
            async with sessions() as session:
                async with session.begin():
                    await session.execute(
                        update(QuestionnaireResponse)
                        .where(QuestionnaireResponse.questionnaire == "phq4")
                        .values(created_at=datetime.now(UTC) - timedelta(days=15))
                    )
            overview = {q["id"]: q for q in (await client.get("/users/me/wellbeing")).json()["questionnaires"]}
            assert overview["phq4"]["due"] is True

            history = (await client.get("/users/me/wellbeing/phq4/history")).json()
            assert [h["id"] for h in history] == [result["id"]]

            # Someone else sees none of it and cannot delete it.
            current["user"] = "user-b"
            assert (await client.get("/users/me/wellbeing/phq4/history")).json() == []
            assert (await client.delete(f"/users/me/wellbeing/responses/{result['id']}")).status_code == 404
            current["user"] = "user-a"

            assert (await client.delete(f"/users/me/wellbeing/responses/{result['id']}")).status_code == 204
            assert (await client.get("/users/me/wellbeing/phq4/history")).json() == []
            assert (await client.delete("/users/me/wellbeing/responses/not-an-id")).status_code == 404
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_bad_answers_and_the_caregiver_scale(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            bad = await client.post("/users/me/wellbeing/phq4", json={"answers": [0, 0]})
            assert bad.status_code == 422
            assert bad.json()["detail"]["code"] == "INVALID_ANSWERS"
            assert (await client.post("/users/me/wellbeing/nope", json={"answers": [0]})).status_code == 404

            # The caregiver scale is only for caregivers.
            six = {"answers": [3, 3, 3, 3, 3, 3]}
            assert (await client.post("/users/me/wellbeing/rcwbs", json=six)).status_code == 404
            await _make_caregiver(sessions, "user-a")
            ids = [q["id"] for q in (await client.get("/users/me/wellbeing")).json()["questionnaires"]]
            assert ids == ["phq4", "gad7", "tils", "rcwbs"]
            answered = await client.post("/users/me/wellbeing/rcwbs", json=six)
            assert answered.status_code == 201
            assert answered.json()["band"] == "met"

            async with sessions() as session:
                stored = (await session.scalars(select(QuestionnaireResponse))).all()
            assert [(r.user_id, r.questionnaire, r.answers, r.total) for r in stored] == [
                ("user-a", "rcwbs", [3, 3, 3, 3, 3, 3], 18)
            ]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_every_band_covers_the_score_range_with_a_plain_label():
    for questionnaire in QUESTIONNAIRES.values():
        low, high = questionnaire.score_range
        ranged = [band for band in questionnaire.bands if band.low is not None]
        if ranged:
            # The bands run from the lowest total to the highest with no gap.
            assert ranged[0].low == low and ranged[-1].high == high
            assert all(a.high + 1 == b.low for a, b in zip(ranged, ranged[1:]))
        assert all(band.tone in ("good", "mild", "concern") for band in questionnaire.bands)
        assert all("severe" not in band.label.lower() for band in questionnaire.bands)
    assert QUESTIONNAIRES["phq4"].score_range == (0, 12)
    assert QUESTIONNAIRES["tils"].score_range == (3, 9)
    assert QUESTIONNAIRES["rcwbs"].score_range == (6, 30)


def test_results_name_their_band_for_the_page(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            result = (await client.post("/users/me/wellbeing/phq4", json={"answers": [2, 1, 0, 0]})).json()
            assert (result["band_label"], result["tone"]) == ("Some", "mild")
            phq4 = (await client.get("/users/me/wellbeing")).json()["questionnaires"][0]
            assert (phq4["score_min"], phq4["score_max"], phq4["minutes"]) == (0, 12, 1)
            assert [b["label"] for b in phq4["bands"]] == ["Little", "Some", "A fair amount", "A lot"]
            assert phq4["last"]["band_label"] == "Some"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
