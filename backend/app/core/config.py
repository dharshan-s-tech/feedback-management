import os
from typing import List, Literal, Optional
from urllib.parse import quote, urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Development-only fallbacks. Production refuses to start with any of these.
_DEFAULT_DEV_SECRET_KEY = "opsdesk-dev-secret-key-change-in-production-2026"
_DEFAULT_DEV_WEBHOOK_SECRET = "whsec_opsdesk_enterprise_secret_a7b9c1d2e3"
_DEFAULT_DEV_DB_PASSWORD = "opsdesk_dev_pass"
_PLACEHOLDER_MARKERS = ("replace", "change-me", "changeme", "change_me", "your-", "your_", "example", "placeholder")


def _is_weak_secret(value: str, *, min_length: int, defaults: tuple[str, ...]) -> bool:
    lowered = value.strip().lower()
    return (
        len(value.strip()) < min_length
        or value in defaults
        or any(marker in lowered for marker in _PLACEHOLDER_MARKERS)
        or len(set(value)) < 8
    )


class Settings(BaseSettings):
    PROJECT_NAME: str = "Opsdesk Dynamic Project Platform"
    VERSION: str = "3.0.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Database: set DATABASE_URL, or leave it unset to build it from the POSTGRES_* parts
    # (the parts are URL-encoded, so passwords may contain any character).
    DATABASE_URL: str = ""
    POSTGRES_HOST: str = "127.0.0.1"
    POSTGRES_PORT: int = 5439
    POSTGRES_USER: str = "opsdesk"
    POSTGRES_PASSWORD: str = _DEFAULT_DEV_DB_PASSWORD
    POSTGRES_DB: str = "opsdesk"
    DB_POOL_SIZE: int = Field(10, ge=1)
    DB_MAX_OVERFLOW: int = Field(10, ge=0)
    DB_POOL_RECYCLE_SECONDS: int = Field(1800, ge=30)
    DB_POOL_TIMEOUT_SECONDS: int = Field(15, ge=1)  # how long a request waits for a free connection
    DB_STATEMENT_TIMEOUT_MS: int = Field(30_000, ge=0)  # PostgreSQL cancels longer statements; 0 = never

    # Redis: same rule, REDIS_URL wins over the parts
    REDIS_URL: str = ""
    REDIS_HOST: str = "127.0.0.1"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""
    REDIS_DB: int = 0
    REDIS_TIMEOUT_SECONDS: int = Field(5, ge=1)
    # When Redis is down: True = skip rate limits / revocation checks, False = answer 503.
    # Unset means open in development and closed in production.
    REDIS_FAIL_OPEN: Optional[bool] = None

    # Security & JWT auth
    SECRET_KEY: str = _DEFAULT_DEV_SECRET_KEY
    JWT_ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(60, ge=1)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(7, ge=1)
    PASSWORD_RESET_EXPIRE_MINUTES: int = Field(30, ge=5)
    # Each password check needs about 64 MB of memory while it runs; more than this wait their turn
    PASSWORD_HASH_CONCURRENCY: int = Field(6, ge=1)
    PASSWORD_MIN_LENGTH: int = Field(10, ge=8, le=64)
    COOKIE_SECURE: Optional[bool] = None
    # Encrypts authenticator secrets and mailbox credentials in the database. Unset: derived from SECRET_KEY.
    # Changing the key in use makes those values unreadable.
    DATA_ENCRYPTION_KEY: str = ""
    HSTS_MAX_AGE_SECONDS: int = Field(31536000, ge=0)
    ENABLE_API_DOCS: Optional[bool] = None

    # Suggestions for the shift field; people can type anything else
    SHIFT_SUGGESTIONS: List[str] = [
        "Standard",
        "Morning (08:00-17:00)",
        "Afternoon (13:00-22:00)",
        "Night / On-Call",
        "Flexible",
    ]

    # Two-factor sign-in (authenticator app)
    TWO_FACTOR_ENABLED: bool = True  # False only blocks new enrolments
    TWO_FACTOR_ISSUER: str = Field("Opsdesk", min_length=1, max_length=64)
    # Who must use it, by portal type: "admin", "staff" (everyone except clients) or "all"
    TWO_FACTOR_REQUIRED_FOR: Literal["none", "admin", "staff", "all"] = "none"
    TWO_FACTOR_CHALLENGE_MINUTES: int = Field(5, ge=1, le=30)
    TWO_FACTOR_RECOVERY_CODES: int = Field(10, ge=4, le=20)

    # Inbound webhook
    WEBHOOK_SECRET: str = _DEFAULT_DEV_WEBHOOK_SECRET
    REQUIRE_WEBHOOK_SIGNATURE: Optional[bool] = None
    WEBHOOK_TOLERANCE_SECONDS: int = Field(300, ge=30)
    # Project code receiving mail that matches no mailbox. Empty = reject unmatched mail.
    INBOUND_DEFAULT_PROJECT_CODE: str = ""
    # Emails from people without an account: "review" keeps them until somebody accepts them, "accept" files them
    INBOUND_UNKNOWN_SENDERS: Literal["review", "accept"] = "review"
    INBOUND_APPROVED_DOMAINS: List[str] = []  # everybody at these domains counts as known
    INBOUND_MAX_EMAILS_PER_SENDER_PER_HOUR: int = Field(30, ge=0)  # 0 = no limit
    INBOUND_MAX_FILES_PER_EMAIL: int = Field(10, ge=0, le=100)

    # First Super Admin. Either create it at startup from BOOTSTRAP_ADMIN_*, or claim it in the
    # browser. In production the browser route additionally requires SETUP_TOKEN.
    BOOTSTRAP_ADMIN_NAME: str = "Super Admin"
    BOOTSTRAP_ADMIN_EMAIL: str = ""
    BOOTSTRAP_ADMIN_PASSWORD: str = ""
    SETUP_TOKEN: str = ""

    # Registration & rate limiting (0 disables an individual limit)
    ALLOW_PUBLIC_CLIENT_SIGNUP: bool = True
    ALLOW_PUBLIC_STAFF_SIGNUP: bool = True
    AUTO_APPROVE_CLIENT_SIGNUP: bool = True
    # Self-registered users must confirm their address before the first sign-in. Unset: on in production.
    REQUIRE_EMAIL_VERIFICATION: Optional[bool] = None
    EMAIL_VERIFICATION_EXPIRE_HOURS: int = Field(48, ge=1)
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MINUTE: int = Field(20, ge=0)
    RATE_LIMIT_LOGIN_PER_ACCOUNT: int = Field(10, ge=0)
    LOGIN_LOCKOUT_WINDOW_SECONDS: int = Field(900, ge=60)
    RATE_LIMIT_PASSWORD_RESET_PER_HOUR: int = Field(5, ge=0)
    RATE_LIMIT_UPLOAD_PER_MINUTE: int = Field(30, ge=0)
    RATE_LIMIT_WEBHOOK_PER_MINUTE: int = Field(60, ge=0)
    RATE_LIMIT_EXPORT_PER_MINUTE: int = Field(10, ge=0)
    # Number of reverse proxies in front of the API that append to X-Forwarded-For
    TRUSTED_PROXY_COUNT: int = Field(0, ge=0, le=5)

    # Private evidence storage
    VAULT_STORAGE_DIR: str = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "vault_storage",
    )
    MAX_JSON_BODY_BYTES: int = Field(2 * 1024 * 1024, ge=65536)
    MAX_UPLOAD_SIZE_BYTES: int = Field(50 * 1024 * 1024, ge=1024)
    ALLOWED_UPLOAD_MIME_TYPES: List[str] = [
        "image/png",
        "image/jpeg",
        "image/webp",
        "application/pdf",
        "video/mp4",
        "video/webm",
        "text/plain",
    ]
    PRESIGNED_URL_TTL_SECONDS: int = Field(900, ge=30)
    MAX_EXPORT_ROWS: int = Field(5000, ge=1, le=100000)

    # Email subaddressing & inbound domain
    SUPPORT_EMAIL_LOCAL: str = "support"
    SUPPORT_DOMAIN: str = "example.com"

    # Outbound email. Supported: "smtp", "gmail", "office365", "sendgrid", "console", "mock"
    EMAIL_PROVIDER: str = "mock"
    EMAIL_NOTIFICATIONS_ENABLED: bool = True
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_TIMEOUT_SECONDS: int = Field(10, ge=1)
    EMAIL_FROM_NAME: str = "Opsdesk Support"
    EMAIL_FROM_ADDRESS: str = "notifications@example.com"
    FRONTEND_BASE_URL: str = "http://localhost:5173"
    EMAIL_RETRY_ATTEMPTS: int = Field(10, ge=1)  # with growing pauses, about three hours
    EMAIL_DEDUPLICATION_WINDOW_SECONDS: int = Field(60, ge=1)
    EMAIL_DELIVERY_INTERVAL_SECONDS: int = Field(10, ge=1, le=60)

    # Mailbox polling. Each mailbox has its own interval; this one is the default for new mailboxes.
    MAILBOX_POLLING_ENABLED: bool = True
    MAILBOX_POLL_INTERVAL_SECONDS: int = Field(60, ge=15, le=3600)
    MAILBOX_CONNECT_TIMEOUT_SECONDS: int = Field(20, ge=1, le=120)
    MAILBOX_MAX_MESSAGES_PER_SYNC: int = Field(50, ge=1, le=500)
    MAILBOX_MAX_MESSAGE_BYTES: int = Field(25 * 1024 * 1024, ge=65536)
    MAILBOX_PROVIDERS: List[Literal["imap", "gmail_oauth", "ms_graph", "webhook"]] = [
        "imap", "gmail_oauth", "ms_graph", "webhook",
    ]
    # Lets IMAP servers live on private addresses. Unset: refused in production, so the settings page
    # cannot be used to reach internal services.
    MAILBOX_ALLOW_PRIVATE_HOSTS: Optional[bool] = None
    GOOGLE_IMAP_HOST: str = "imap.gmail.com"
    GOOGLE_OAUTH_TOKEN_URL: str = "https://oauth2.googleapis.com/token"
    MICROSOFT_IMAP_HOST: str = "outlook.office365.com"
    MICROSOFT_OAUTH_TOKEN_URL: str = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"

    # Longest SLA timer that can be set, in minutes (one year)
    SLA_MAX_MINUTES: int = Field(525_600, ge=1, le=5_256_000)

    # Background automation
    AUTO_CLOSE_INTERVAL_MINUTES: int = Field(15, ge=1, le=60)

    # ClamAV antivirus
    CLAMAV_HOST: str = "localhost"
    CLAMAV_PORT: int = 3310
    CLAMAV_TIMEOUT_SECONDS: int = Field(60, ge=1)
    # "required" = fail-closed. Unset: required in production, optional elsewhere.
    CLAMAV_POLICY: Optional[Literal["required", "optional"]] = None

    # CORS: only needed when the UI is served from a different origin than the API
    CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        env_ignore_empty=True,
        hide_input_in_errors=True,  # keep secrets out of startup error logs
    )

    @field_validator("ENVIRONMENT", "LOG_LEVEL", "CLAMAV_POLICY", "TWO_FACTOR_REQUIRED_FOR", mode="before")
    @classmethod
    def _normalise_case(cls, value, info):
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        return cleaned.upper() if info.field_name == "LOG_LEVEL" else cleaned.lower()

    @field_validator("FRONTEND_BASE_URL")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def effective_cookie_secure(self) -> bool:
        return self.is_production if self.COOKIE_SECURE is None else self.COOKIE_SECURE

    @property
    def webhook_signature_required(self) -> bool:
        return self.is_production if self.REQUIRE_WEBHOOK_SIGNATURE is None else self.REQUIRE_WEBHOOK_SIGNATURE

    @property
    def email_verification_required(self) -> bool:
        return self.is_production if self.REQUIRE_EMAIL_VERIFICATION is None else self.REQUIRE_EMAIL_VERIFICATION

    @property
    def data_encryption_key(self) -> str:
        return self.DATA_ENCRYPTION_KEY or self.SECRET_KEY

    @property
    def mailbox_private_hosts_allowed(self) -> bool:
        return not self.is_production if self.MAILBOX_ALLOW_PRIVATE_HOSTS is None else self.MAILBOX_ALLOW_PRIVATE_HOSTS

    @property
    def docs_enabled(self) -> bool:
        return not self.is_production if self.ENABLE_API_DOCS is None else self.ENABLE_API_DOCS

    @property
    def redis_fail_open(self) -> bool:
        return not self.is_production if self.REDIS_FAIL_OPEN is None else self.REDIS_FAIL_OPEN

    @property
    def setup_token_required(self) -> bool:
        return self.is_production or bool(self.SETUP_TOKEN)

    @model_validator(mode="after")
    def _derive_urls_and_validate(self) -> "Settings":
        if not self.DATABASE_URL:
            self.DATABASE_URL = (
                f"postgresql+asyncpg://{quote(self.POSTGRES_USER, safe='')}:{quote(self.POSTGRES_PASSWORD, safe='')}"
                f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{quote(self.POSTGRES_DB, safe='')}"
            )
        if not self.REDIS_URL:
            auth = f":{quote(self.REDIS_PASSWORD, safe='')}@" if self.REDIS_PASSWORD else ""
            self.REDIS_URL = f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"
        if self.CLAMAV_POLICY is None:
            self.CLAMAV_POLICY = "required" if self.is_production else "optional"
        if self.TWO_FACTOR_REQUIRED_FOR != "none" and not self.TWO_FACTOR_ENABLED:
            raise ValueError("TWO_FACTOR_REQUIRED_FOR needs TWO_FACTOR_ENABLED=true")
        if self.is_production:
            self._validate_production()
        return self

    def _validate_production(self) -> None:
        problems: List[str] = []
        if _is_weak_secret(self.SECRET_KEY, min_length=32, defaults=(_DEFAULT_DEV_SECRET_KEY,)):
            problems.append("SECRET_KEY must be a unique random value of at least 32 characters (openssl rand -hex 32)")
        if _is_weak_secret(self.WEBHOOK_SECRET, min_length=32, defaults=(_DEFAULT_DEV_WEBHOOK_SECRET,)):
            problems.append("WEBHOOK_SECRET must be a unique random value of at least 32 characters")
        if self.SECRET_KEY == self.WEBHOOK_SECRET:
            problems.append("SECRET_KEY and WEBHOOK_SECRET must differ")
        if self.DATA_ENCRYPTION_KEY and _is_weak_secret(self.DATA_ENCRYPTION_KEY, min_length=32, defaults=()):
            problems.append("DATA_ENCRYPTION_KEY must be a random value of at least 32 characters")
        db_password = urlsplit(self.DATABASE_URL).password or ""
        if not db_password or _is_weak_secret(db_password, min_length=12, defaults=(_DEFAULT_DEV_DB_PASSWORD,)):
            problems.append("The PostgreSQL password must be a unique random value of at least 12 characters")
        if "*" in self.CORS_ORIGINS:
            problems.append("CORS_ORIGINS must list explicit origins, not '*'")
        if self.SETUP_TOKEN and _is_weak_secret(self.SETUP_TOKEN, min_length=16, defaults=()):
            problems.append("SETUP_TOKEN must be a random value of at least 16 characters")
        if self.BOOTSTRAP_ADMIN_PASSWORD and _is_weak_secret(
            self.BOOTSTRAP_ADMIN_PASSWORD, min_length=self.PASSWORD_MIN_LENGTH, defaults=()
        ):
            problems.append("BOOTSTRAP_ADMIN_PASSWORD is too weak")
        signup_open = self.ALLOW_PUBLIC_CLIENT_SIGNUP or self.ALLOW_PUBLIC_STAFF_SIGNUP
        sends_email = self.EMAIL_NOTIFICATIONS_ENABLED and self.EMAIL_PROVIDER.strip().lower() not in ("mock", "console")
        if signup_open and self.email_verification_required and not sends_email:
            problems.append(
                "Public sign-up needs working email for address verification: configure EMAIL_PROVIDER, or set "
                "ALLOW_PUBLIC_CLIENT_SIGNUP=false and ALLOW_PUBLIC_STAFF_SIGNUP=false"
            )
        if problems:
            raise ValueError("Unsafe production configuration: " + "; ".join(problems))


settings = Settings()
