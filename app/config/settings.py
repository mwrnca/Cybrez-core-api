from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str
    DATABASE_URL: str

    SECRET_KEY: str
    ALGORITHM: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    REFRESH_COOKIE_NAME: str = "cybrez_refresh_token"
    REFRESH_COOKIE_SECURE: bool = True

    API_V1_PREFIX: str

    DEBUG: bool = False

    # Used to build links (e.g. invitation accept links) inside
    # server-generated content like notifications and emails.
    # Set this to the real production frontend URL in prod .env.
    FRONTEND_URL: str = "http://localhost:5173"
    SCHOOL_UPLOAD_DIR: str = ".school-uploads"
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM_EMAIL: str | None = None
    SMTP_USE_TLS: bool = True
    SMTP_TIMEOUT_SECONDS: int = 10

    # Optional AI-writing check. "off" (default) or "http".
    AI_WRITING_CHECK_PROVIDER: str = "off"
    AI_WRITING_CHECK_URL: str | None = None
    AI_WRITING_CHECK_API_KEY: str | None = None
    AI_WRITING_CHECK_TIMEOUT_SECONDS: int = 20

    # How many reverse proxies (e.g. nginx or the host's load balancer) sit in
    # front of the API. 0 means visitors connect directly. Visitors can fake
    # the X-Forwarded-For header, so only this many entries are trusted.
    TRUSTED_PROXY_COUNT: int = 0

    # Rate limiting (requests per minute, per key)
    RATE_LIMIT_LOGIN_PER_MINUTE: int = 10
    RATE_LIMIT_REGISTER_PER_MINUTE: int = 5
    RATE_LIMIT_REFRESH_PER_MINUTE: int = 20
    RATE_LIMIT_LOGOUT_PER_MINUTE: int = 20
    RATE_LIMIT_INVITE_CREATE_PER_MINUTE: int = 10
    RATE_LIMIT_INVITE_RESEND_PER_MINUTE: int = 5
    RATE_LIMIT_SEARCH_PER_MINUTE: int = 60
    # Guests with a QR code. Everybody on the restaurant's Wi-Fi shares one
    # address, so these are high.
    RATE_LIMIT_GUEST_READ_PER_MINUTE: int = 1200
    RATE_LIMIT_GUEST_WRITE_PER_MINUTE: int = 60
    RATE_LIMIT_GUEST_BOOKING_PER_MINUTE: int = 5

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()