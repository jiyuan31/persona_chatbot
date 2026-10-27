import asyncio
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.database.base import Base
from backend.llm.models import LLMTask
from backend.llm.router import AllModelsUnavailableError
from backend.schemas import ChatRequest, ChatResponse
from backend.gmmar.models import GMMARStage
from backend.safety.models import SafetyAssessment, SafetyCategory, SafetyLevel


def test_activity_flow_requires_safety_none(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        activity_calls = []
        current_safety = {"assessment": None}

        class FakeSafetyService:
            async def assess(self, **_kwargs):
                return current_safety["assessment"]

        async def get_persona(_user_id, session=None):
            return {"values": {}, "onboarding_completed": True}

        async def get_avatar(_user_id, session=None):
            return {"source": "none"}

        async def get_profile(_user_id):
            return None

        async def respond(**_kwargs):
            return ChatResponse(
                message="Here is a general reply.",
                gmmar_stage=GMMARStage.RECOMMEND,
            )

        async def recommend(**_kwargs):
            activity_calls.append(True)
            return SimpleNamespace(
                card=None,
                readiness_question=None,
                professional_message=None,
                unavailable=True,
            )

        async def no_summary(**_kwargs):
            return None

        async def memory_disabled(**_kwargs):
            return False

        async def no_record(**_kwargs):
            return None

        monkeypatch.setattr(main.persona_repository, "get_by_user", get_persona)
        monkeypatch.setattr(main.avatar_repository, "get_by_user", get_avatar)
        monkeypatch.setattr(main.user_profile_repository, "get_by_user", get_profile)
        monkeypatch.setattr(main.conversation_summary_repository, "get", no_summary)
        monkeypatch.setattr(main.memory_repository, "is_enabled", memory_disabled)
        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.activity_service, "recommend", recommend)
        monkeypatch.setattr(main.safety_event_repository, "record", no_record)
        monkeypatch.setattr(main, "safety_service", FakeSafetyService())

        async with sessions() as session:
            # /chat no longer creates conversations implicitly.
            async with session.begin():
                for conversation_id in (
                    "safe-conversation",
                    "caution-conversation",
                    "no-safety-conversation",
                    "unavailable-model-conversation",
                ):
                    await main.conversation_repository.create(
                        session=session,
                        user_id="activity-user",
                        conversation_id=conversation_id,
                    )
            safe_assessment = SafetyAssessment(
                level=SafetyLevel.NONE,
                category=SafetyCategory.NONE,
                source="test",
            )
            current_safety["assessment"] = safe_assessment
            result = await main.chat(
                ChatRequest(
                    conversation_id="safe-conversation",
                    message="Can you suggest an easy walk?",
                ),
                user_id="activity-user",
                session=session,
            )
            assert len(activity_calls) == 1
            # No reviewed activity: the model's own suggestion is kept.
            assert result.message == "Here is a general reply."
            assert result.gmmar_stage == GMMARStage.RECOMMEND
            assert result.activity is None

            current_safety["assessment"] = SafetyAssessment(
                level=SafetyLevel.CAUTION,
                category=SafetyCategory.MEDICAL,
                source="test",
                response_message="Please discuss this with a professional.",
            )
            await main.chat(
                ChatRequest(
                    conversation_id="caution-conversation",
                    message="Can you suggest an easy walk?",
                ),
                user_id="activity-user",
                session=session,
            )
            assert len(activity_calls) == 1

            monkeypatch.setattr(main, "safety_service", None)
            await main.chat(
                ChatRequest(
                    conversation_id="no-safety-conversation",
                    message="Can you suggest an easy walk?",
                ),
                user_id="activity-user",
                session=session,
            )
            assert len(activity_calls) == 1

            async def unavailable(**_kwargs):
                raise AllModelsUnavailableError(
                    "All models are unavailable.",
                    task=LLMTask.CHAT_RESPONSE,
                    attempts=[],
                )

            monkeypatch.setattr(main.chatbot_service, "respond", unavailable)
            result = await main.chat(
                ChatRequest(
                    conversation_id="unavailable-model-conversation",
                    message="Please help me think this through.",
                ),
                user_id="activity-user",
                session=session,
            )
            assert "Please try again shortly" in result.message
            assert len(activity_calls) == 1
            async with session.begin():
                messages = await main.conversation_repository.get_recent(
                    session=session,
                    user_id="activity-user",
                    conversation_id="unavailable-model-conversation",
                )
            assert messages[-1]["role"] == "assistant"
            assert messages[-1]["content"] == result.message

        await engine.dispose()

    asyncio.run(run())
