import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database.base import Base
from app.database.session import get_db
from app.config.settings import settings
from app.core.security import pwd_context

# By default, use the same local server and login as .env, but always the
# separate "cybrez_test" database. No password is written here.
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL") or make_url(
    settings.DATABASE_URL
).set(database="cybrez_test").render_as_string(hide_password=False)

# These tests delete every table, so never let them touch a real database.
if (
    not TEST_DATABASE_URL.startswith("sqlite")
    and "test" not in (make_url(TEST_DATABASE_URL).database or "")
):
    raise RuntimeError("Tests need a database with 'test' in its name.")

# Full-strength password hashing makes the tests very slow.
pwd_context.update(bcrypt__rounds=4)

engine_options = (
    {"connect_args": {"check_same_thread": False}}
    if TEST_DATABASE_URL.startswith("sqlite")
    else {}
)
engine = create_engine(TEST_DATABASE_URL, **engine_options)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


@pytest.fixture(scope="function")
def db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()

    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="function")
def client(db):
    secure_cookie = settings.REFRESH_COOKIE_SECURE
    settings.REFRESH_COOKIE_SECURE = False

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as c:
            yield c
    finally:
        settings.REFRESH_COOKIE_SECURE = secure_cookie
        app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def reset_rate_limiters():
    """
    Reset in-memory rate-limiter state and restore each limiter's
    original capacity between tests.
    """
    from app.core.rate_limit import (
        _registry,
        clear_all_limiters,
    )

    original_capacities = {
        id(limiter): limiter.max_calls
        for limiter in _registry
    }

    clear_all_limiters()

    try:
        yield
    finally:
        clear_all_limiters()

        for limiter in _registry:
            limiter.max_calls = original_capacities[id(limiter)]


@pytest.fixture
def many_accounts(reset_rate_limiters):
    """Let one test register more accounts than the normal limit allows."""
    from app.core.rate_limit import login_limiter, register_limiter

    login_limiter.max_calls = register_limiter.max_calls = 1000
