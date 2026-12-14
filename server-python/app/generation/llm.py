import logging

from bson import ObjectId
from openai import AsyncOpenAI, OpenAIError

from app.config import Settings
from app.errors import ApiException
from app.generation.prompts import SYSTEM_PROMPT, build_user_prompt
from app.retrieval.types import RetrievedChunk

log = logging.getLogger(__name__)


class AnswerGenerator:
    """Generates a grounded answer from retrieved passages with the OpenAI SDK (no orchestration framework)."""

    def __init__(self, settings: Settings):
        self._model = settings.openai_model
        self._client = AsyncOpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None

    async def generate(self, question: str, passages: list[RetrievedChunk], titles: dict[ObjectId, str]) -> str:
        if self._client is None:
            raise ApiException.unavailable(
                "LLM_NOT_CONFIGURED", "The language model is not configured (OPENAI_API_KEY is empty)."
            )
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": build_user_prompt(question, passages, titles)},
                ],
            )
        except OpenAIError as exc:
            log.error("LLM call failed", exc_info=exc)
            raise ApiException.unavailable("LLM_UNAVAILABLE", "The language model is temporarily unavailable.", exc) from exc
        answer = (response.choices[0].message.content or "").strip() if response.choices else ""
        if not answer:
            raise ApiException.unavailable("LLM_EMPTY_RESPONSE", "The language model returned an empty answer.")
        return answer

    async def aclose(self) -> None:
        if self._client:
            await self._client.close()
