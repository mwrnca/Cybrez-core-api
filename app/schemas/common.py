from decimal import Decimal
from typing import Annotated

from pydantic import Field, PlainSerializer, StringConstraints

# Kept exact here, and sent to the website as a plain number.
Money = Annotated[
    Decimal, PlainSerializer(float, return_type=float, when_used="json")
]
Price = Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=2)]
Currency = Annotated[str, StringConstraints(pattern="^[A-Z]{3}$")]


def text(max_length: int):
    """Text that must not be empty after removing spaces at both ends."""
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length),
    ]


def optional_text(max_length: int):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=max_length)
    ] | None
