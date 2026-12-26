"""Optional AI-writing check.

It is OFF unless the server has a provider configured AND the school has
switched it on. Nothing is sent anywhere until a staff member asks for a check
on one submission. A result is only a hint for a person to review.
"""
import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from app.config.settings import settings

logger = logging.getLogger(__name__)

UNRELIABLE_TOOL_NOTICE = (
    "AI-writing detectors are unreliable. They often flag honest work, "
    "especially from people writing in a second language, and they miss real "
    "AI use. This score is not proof and must not be used on its own to "
    "accuse or penalize a student. A person must review the work."
)


class AiWritingCheckError(Exception):
    pass


@dataclass(frozen=True)
class AiWritingCheckResult:
    provider: str
    score_percent: Decimal


class AiWritingCheckProvider(Protocol):
    def check(self, text: str) -> AiWritingCheckResult: ...


class HttpAiWritingCheckProvider:
    """Calls a service that takes {"text": ...} and returns {"score": 0 to 1}."""

    def __init__(self, url: str, api_key: str, timeout_seconds: int):
        self.url = url
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    def check(self, text: str) -> AiWritingCheckResult:
        try:
            response = httpx.post(
                self.url,
                json={"text": text},
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            score = response.json()["score"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
            # Do not log the text: it is private student work.
            logger.error(
                "AI-writing check request failed: %s", type(error).__name__
            )
            raise AiWritingCheckError("The AI-writing check failed.") from error
        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not 0 <= score <= 1
        ):
            raise AiWritingCheckError("The AI-writing check failed.")
        return AiWritingCheckResult(
            provider=urlsplit(self.url).hostname or "external",
            score_percent=Decimal(f"{score * 100:.2f}"),
        )


def get_ai_writing_check_provider() -> AiWritingCheckProvider | None:
    """Return the configured provider, or None when the check is off."""
    if settings.AI_WRITING_CHECK_PROVIDER != "http":
        return None
    url = settings.AI_WRITING_CHECK_URL
    api_key = settings.AI_WRITING_CHECK_API_KEY
    if not url or not api_key or urlsplit(url).scheme != "https":
        logger.error(
            "AI-writing check is off: it needs an https URL and an API key."
        )
        return None
    return HttpAiWritingCheckProvider(
        url, api_key, settings.AI_WRITING_CHECK_TIMEOUT_SECONDS
    )
