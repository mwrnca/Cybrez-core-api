from typing import Annotated

from pydantic import StringConstraints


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
