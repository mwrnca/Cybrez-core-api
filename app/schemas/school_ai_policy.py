from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CourseAiPolicy = Literal[
    "not_set",
    "not_allowed",
    "allowed_with_disclosure",
    "allowed",
]


def clean_tool_names(value: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for name in value:
        name = " ".join(name.split())
        if not name:
            continue
        if len(name) > 80:
            raise ValueError("Tool names must be 80 characters or fewer.")
        if name.casefold() not in seen:
            seen.add(name.casefold())
            cleaned.append(name)
    return cleaned


class SchoolAiPolicyUpdate(BaseModel):
    approved_tools: list[str] = Field(default_factory=list, max_length=50)
    ai_writing_check_enabled: bool = False

    model_config = ConfigDict(extra="forbid")

    @field_validator("approved_tools")
    @classmethod
    def clean_tools(cls, value: list[str]) -> list[str]:
        return clean_tool_names(value)


class SchoolAiPolicyResponse(BaseModel):
    approved_tools: list[str]
    ai_writing_check_enabled: bool
    # True only when the server also has a provider configured.
    ai_writing_check_available: bool
    ai_writing_check_notice: str


class SchoolCourseAiPolicyUpdate(BaseModel):
    ai_policy: CourseAiPolicy
    ai_policy_note: str | None = Field(default=None, max_length=2000)

    model_config = ConfigDict(extra="forbid")


class StudentAiDeclaration(BaseModel):
    """What the student says about AI use when handing in a file."""

    ai_used: bool
    ai_tools_used: list[str] = Field(default_factory=list, max_length=20)
    ai_usage_note: str | None = Field(default=None, max_length=2000)

    @field_validator("ai_tools_used")
    @classmethod
    def clean_tools(cls, value: list[str]) -> list[str]:
        return clean_tool_names(value)
