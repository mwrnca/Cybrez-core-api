"""The secret part of a guest's link or QR code.

Whoever has the link can use the page, so it must be impossible to guess.
"""
import secrets


def new_guest_token() -> str:
    return secrets.token_urlsafe(24)
