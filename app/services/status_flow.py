from fastapi import HTTPException, status


def require_step(flow: dict[str, set[str]], current: str, new: str) -> None:
    """Allow only the steps in ``flow``, for example new -> in progress."""
    if new not in flow[current]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"This cannot change from '{current.replace('_', ' ')}' "
                f"to '{new.replace('_', ' ')}'."
            ),
        )
