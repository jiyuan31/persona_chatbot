"""The Wellbeing check-ins page: optional questionnaires, their results and history.

Only the user sees their answers and scores; nothing here is sent to the
model, used in a reply or shared. A questionnaire is "due" when its
suggested interval has passed, which the page shows quietly; the app never
asks for one in a conversation (backend/wellbeing/questionnaires.py).
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import QuestionnaireResponse, UserProfile
from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from ..gmmar.caregiving import is_caregiver_profile
from .questionnaires import InvalidAnswers, QUESTIONNAIRES, Questionnaire, result_name, score

router = APIRouter(tags=["wellbeing"])

NOT_FOUND = {"code": "QUESTIONNAIRE_NOT_FOUND", "message": "That questionnaire was not found."}
RESPONSE_NOT_FOUND = {"code": "QUESTIONNAIRE_RESPONSE_NOT_FOUND", "message": "That result was not found."}
HISTORY_LIMIT = 50


class SectionView(BaseModel):
    prompt: str
    items: list[str]


class OptionView(BaseModel):
    label: str
    value: int


class BandView(BaseModel):
    key: str
    label: str
    # "good", "mild" or "concern": the band's colour on the page.
    tone: str
    low: int | None
    high: int | None


class ResponseView(BaseModel):
    id: str
    questionnaire: str
    created_at: datetime
    total: int
    subscores: dict[str, int]
    band: str
    band_label: str
    # The result as it reads on its own: "Some low mood" (band_label: "Some").
    name: str
    tone: str
    summary: str
    support: bool
    follow_up: str | None
    highlights: list[str]


class QuestionnaireView(BaseModel):
    id: str
    title: str
    about: str
    sections: list[SectionView]
    options: list[OptionView]
    # Days between suggested check-ins; None for a follow-up.
    every_days: int | None
    citation: str
    follow_up_only: bool
    # About how long it takes, in minutes.
    minutes: int
    # The lowest and highest total, and the bands between them, for a meter.
    score_min: int
    score_max: int
    bands: list[BandView]
    last: ResponseView | None
    # Suggested now: its interval has passed (or it was never answered), or,
    # for a follow-up, a recent result suggested it.
    due: bool
    next_due: datetime | None


class WellbeingOverview(BaseModel):
    questionnaires: list[QuestionnaireView]


class Answers(BaseModel):
    answers: list[int]


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def response_view(record: QuestionnaireResponse) -> ResponseView:
    """The stored answers, scored again, so wording changes reach old results."""
    questionnaire = QUESTIONNAIRES[record.questionnaire]
    result = score(questionnaire, list(record.answers))
    band = questionnaire.band(result.band)
    return ResponseView(
        id=str(record.id),
        questionnaire=record.questionnaire,
        created_at=_aware(record.created_at),
        total=result.total,
        subscores=result.subscores,
        band=result.band,
        band_label=band.label,
        name=result_name(questionnaire, result),
        tone=band.tone,
        summary=result.summary,
        support=result.support,
        follow_up=result.follow_up,
        highlights=list(result.highlights),
    )


async def _is_caregiver(session: AsyncSession, user_id: str) -> bool:
    values = await session.scalar(select(UserProfile.values).where(UserProfile.user_id == user_id))
    return is_caregiver_profile(values)


def _offered(questionnaire: Questionnaire, caregiver: bool) -> bool:
    return caregiver or not questionnaire.caregivers_only


async def _available(session: AsyncSession, user_id: str, questionnaire_id: str) -> Questionnaire:
    questionnaire = QUESTIONNAIRES.get(questionnaire_id)
    if questionnaire is None or not _offered(questionnaire, await _is_caregiver(session, user_id)):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return questionnaire


async def _latest(session: AsyncSession, user_id: str) -> dict[str, QuestionnaireResponse]:
    rows = (
        await session.scalars(
            select(QuestionnaireResponse)
            .where(QuestionnaireResponse.user_id == user_id)
            .order_by(QuestionnaireResponse.created_at.desc())
        )
    ).all()
    latest: dict[str, QuestionnaireResponse] = {}
    for row in rows:
        if row.questionnaire in QUESTIONNAIRES:
            latest.setdefault(row.questionnaire, row)
    return latest


@router.get("/users/me/wellbeing", response_model=WellbeingOverview)
async def wellbeing_overview(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> WellbeingOverview:
    """The questionnaires offered to this user, each with its last result."""
    now = datetime.now(UTC)
    async with session.begin():
        caregiver = await _is_caregiver(session, user_id)
        latest = await _latest(session, user_id)

    # A follow-up is suggested by the newest result that named it, until it
    # has been answered since.
    suggested: set[str] = set()
    for record in latest.values():
        follow_up = response_view(record).follow_up
        if follow_up and (
            follow_up not in latest or _aware(latest[follow_up].created_at) < _aware(record.created_at)
        ):
            suggested.add(follow_up)

    views: list[QuestionnaireView] = []
    for questionnaire in QUESTIONNAIRES.values():
        if not _offered(questionnaire, caregiver):
            continue
        record = latest.get(questionnaire.id)
        next_due = None
        if questionnaire.follow_up_only:
            due = questionnaire.id in suggested
        elif record is None:
            due = True
        else:
            next_due = _aware(record.created_at) + timedelta(days=questionnaire.every_days or 0)
            due = now >= next_due
        views.append(
            QuestionnaireView(
                id=questionnaire.id,
                title=questionnaire.title,
                about=questionnaire.about,
                sections=[SectionView(prompt=s.prompt, items=list(s.items)) for s in questionnaire.sections],
                options=[OptionView(label=label, value=value) for label, value in questionnaire.options],
                every_days=questionnaire.every_days,
                citation=questionnaire.citation,
                follow_up_only=questionnaire.follow_up_only,
                minutes=questionnaire.minutes,
                score_min=questionnaire.score_range[0],
                score_max=questionnaire.score_range[1],
                bands=[
                    BandView(key=b.key, label=b.label, tone=b.tone, low=b.low, high=b.high)
                    for b in questionnaire.bands
                ],
                last=response_view(record) if record is not None else None,
                due=due,
                next_due=next_due,
            )
        )
    return WellbeingOverview(questionnaires=views)


@router.post("/users/me/wellbeing/{questionnaire_id}", response_model=ResponseView, status_code=201)
async def answer_questionnaire(
    questionnaire_id: str,
    body: Answers,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ResponseView:
    """Score and keep a complete set of answers."""
    async with session.begin():
        questionnaire = await _available(session, user_id, questionnaire_id)
        try:
            result = score(questionnaire, body.answers)
        except InvalidAnswers as error:
            raise HTTPException(status_code=422, detail={"code": "INVALID_ANSWERS", "message": str(error)})
        record = QuestionnaireResponse(
            user_id=user_id,
            questionnaire=questionnaire.id,
            answers=body.answers,
            total=result.total,
            subscores=result.subscores,
            band=result.band,
        )
        session.add(record)
        await session.flush()
        await session.refresh(record)
        return response_view(record)


@router.get("/users/me/wellbeing/{questionnaire_id}/history", response_model=list[ResponseView])
async def questionnaire_history(
    questionnaire_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> list[ResponseView]:
    """Earlier results of one questionnaire, newest first."""
    async with session.begin():
        questionnaire = await _available(session, user_id, questionnaire_id)
        rows = (
            await session.scalars(
                select(QuestionnaireResponse)
                .where(
                    QuestionnaireResponse.user_id == user_id,
                    QuestionnaireResponse.questionnaire == questionnaire.id,
                )
                .order_by(QuestionnaireResponse.created_at.desc())
                .limit(HISTORY_LIMIT)
            )
        ).all()
    return [response_view(row) for row in rows]


@router.delete("/users/me/wellbeing/responses/{response_id}", status_code=204)
async def delete_response(
    response_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Delete one result for good."""
    try:
        response_uuid = UUID(response_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=RESPONSE_NOT_FOUND)
    async with session.begin():
        deleted = await session.execute(
            delete(QuestionnaireResponse).where(
                QuestionnaireResponse.id == response_uuid,
                QuestionnaireResponse.user_id == user_id,
            )
        )
    if deleted.rowcount == 0:
        raise HTTPException(status_code=404, detail=RESPONSE_NOT_FOUND)
    return Response(status_code=204)
