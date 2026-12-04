"""Application settings, read from environment variables prefixed with ``DRTC_``."""

from enum import StrEnum
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


def _default_manifest_path() -> Path:
    # backend/src/drtc_chatbot/bootstrap/settings.py -> repository root (source checkout only;
    # containers set DRTC_CORPUS_MANIFEST_PATH explicitly).
    return Path(__file__).resolve().parents[4] / "corpus" / "manifest.yaml"


def _default_evaluation_dir() -> Path:
    # Same rule as the manifest: source checkout only; containers set DRTC_EVALUATION_DIR.
    return Path(__file__).resolve().parents[4] / "evaluation"


# Reasoning effort each provider accepts (read from their documentation on 2026-11-20).
_REASONING_EFFORTS = {
    "openai": frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max"}),
    "gemini": frozenset({"minimal", "low", "medium", "high"}),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DRTC_",
        env_ignore_empty=True,  # an empty variable (compose passes `VAR=`) means "not set"
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        # A refused setting must not print what was received: it can hold an API key or a secret.
        hide_input_in_errors=True,
    )

    app_name: str = "DRTC Puno - Asistente normativo"
    environment: Environment = Environment.LOCAL
    log_level: str = "INFO"
    log_json: bool = False
    database_url: str = "postgresql+psycopg://drtc:drtc@localhost:5433/drtc_chatbot"
    database_echo: bool = False
    corpus_manifest_path: Path = Field(default_factory=_default_manifest_path)
    evaluation_dir: Path = Field(default_factory=_default_evaluation_dir)
    cors_allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:4200"])
    # "database": catalog from PostgreSQL (needs migrations + `drtc-ingest sync`).
    # "manifest": reads corpus/manifest.yaml directly (fast tests, development without a database).
    catalog_backend: Literal["database", "manifest"] = "database"
    # Unset = auto_dev in local/test, manual elsewhere.
    # auto_dev is refused in staging/production (ADR-0011).
    ingestion_approval_policy: Literal["manual", "auto_dev"] | None = None

    # --- meaning search (spec 004). The key lives ONLY in the environment / .env, never in code.
    openai_api_key: SecretStr | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    # Optional shortened vectors (text-embedding-3-* accept it); None = the model's own size.
    openai_embedding_dimensions: int | None = Field(default=None, ge=64)
    # Unset = "openai" with an OpenAI key, else "gemini" with a Gemini key, else "none" (the search
    # then falls back to words). With both keys, say which one: it is a choice of provider.
    # "fake" is a deterministic offline provider for tests and demos; refused in staging/production.
    embedding_provider: Literal["openai", "gemini", "fake", "none"] | None = None
    # Google Gemini embeddings (OpenAI-compatible endpoint). The free tier is rate limited per
    # project; the ceiling is estimated tokens per minute (raise it on a paid tier).
    gemini_api_key: SecretStr | None = None
    gemini_embedding_model: str = "gemini-embedding-2"
    gemini_max_tokens_per_minute: int = Field(default=25_000, ge=1_000)
    # Free tier of gemini-embedding-2: 100 requests a minute; every text of a batch counts as one.
    gemini_max_requests_per_minute: int = Field(default=80, ge=1)
    # Fusion of the words and meaning arms, chosen with the golden set (see search_passages.py).
    search_rrf_k: int = Field(default=5, ge=1)
    search_vector_weight: float = Field(default=6.0, gt=0)
    search_arm_top_n: int = Field(default=50, ge=1, le=200)
    search_vector_timeout_seconds: float = Field(default=3.0, gt=0)

    # --- answers with validated citations (spec 005) ---------------------------------------------
    # EXPLICIT choice (never inferred from a key: a key may exist only for the embeddings).
    # Value none: the consultation answers with the sources found. Value fake: offline demo
    # generator, never in staging/production. Models are pinned by name (an alias that moves
    # would change the answers).
    answer_provider: Literal["openai", "gemini", "fake", "none"] = "none"
    openai_answer_model: str = "gpt-6-luna"
    # gemini-3.8-flash did not answer on the free tier (503/429, 2026-11-30).
    gemini_answer_model: str = "gemini-3.5-flash-lite"
    answer_reasoning_effort: str = "low"
    answer_max_output_tokens: int = Field(
        default=16_000, ge=1_000
    )  # includes the model's reasoning
    answer_timeout_seconds: float = Field(default=40.0, gt=0)  # one call to the provider
    # How long a consultation waits for the question's vector before degrading. Longer than the
    # search page (3 s): the person already waits for the answer, and degrading means no answer.
    answer_search_timeout_seconds: float = Field(default=8.0, gt=0)
    consultation_total_timeout_seconds: float = Field(default=60.0, gt=0)  # the whole consultation
    answer_evidence_max_chars: int = Field(default=24_000, ge=1_000)
    # Safety nets IN MEMORY, PER PROCESS (several processes: each has its own, research R19).
    answer_max_concurrent: int = Field(default=4, ge=1)
    answer_session_rate_per_minute: int = Field(default=6, ge=1)
    answer_global_rate_per_minute: int = Field(default=30, ge=1)
    answer_max_cost_per_query_usd: float = Field(default=0.10, gt=0)
    answer_daily_cost_cap_usd: float = Field(default=5.0, gt=0)
    # Abstention gate 1 (research R7): a threshold belongs to ONE embedding model and it only
    # observes until `abstention_enforce` is switched on.
    abstention_enforce: bool = False
    # Calibrated 2026-12-03 with 61 golden and 12 behaviour questions (spec.md): at 0.68 no
    # question with an answer falls below and 5 of the 9 without one do. The margin is tiny.
    abstention_min_similarity_by_model: dict[str, float] = Field(
        default_factory=lambda: {"gemini-embedding-2": 0.68}
    )
    # In production an external provider receives text: the operator acknowledges its policy.
    ai_data_policy_accepted: bool = False

    # --- follow-up questions and votes (spec 006) -------------------------------------------------
    # A follow-up is rewritten to stand on its own by a FAST model of the same provider, only when
    # there is an earlier conversation. Both are the cheapest models with a known price
    # (pricing.py).
    openai_fast_model: str = "gpt-6-luna"
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    reformulation_reasoning_effort: str = "minimal"  # accepted by both providers
    reformulation_max_output_tokens: int = Field(default=1_000, ge=200)
    reformulation_timeout_seconds: float = Field(default=6.0, gt=0)  # no retry: degrading is better
    # Signs the receipts votes come back with. Unset: a random one per process in local/test (votes
    # for answers given before a restart are refused); required in staging/production, and the SAME
    # in every replica.
    feedback_secret: SecretStr | None = None
    feedback_rate_per_minute: int = Field(default=20, ge=1)

    @model_validator(mode="after")
    def _check_answer_provider(self) -> Self:
        protected = self.environment in {Environment.STAGING, Environment.PRODUCTION}
        provider = self.answer_provider
        if provider == "fake" and protected:
            raise ValueError("DRTC_ANSWER_PROVIDER=fake is not allowed in staging or production")
        if provider == "openai" and self.openai_api_key is None:
            raise ValueError("DRTC_ANSWER_PROVIDER=openai needs DRTC_OPENAI_API_KEY")
        if provider == "gemini" and self.gemini_api_key is None:
            raise ValueError("DRTC_ANSWER_PROVIDER=gemini needs DRTC_GEMINI_API_KEY")
        if provider in {"openai", "gemini"}:
            allowed = _REASONING_EFFORTS[provider]
            if self.answer_reasoning_effort not in allowed:
                raise ValueError(
                    f"DRTC_ANSWER_REASONING_EFFORT={self.answer_reasoning_effort!r} is not "
                    f"valid for {provider}: "
                    f"use one of {', '.join(sorted(allowed))}"
                )
        if (
            self.reformulation_reasoning_effort
            not in _REASONING_EFFORTS["gemini"] & (_REASONING_EFFORTS["openai"])
        ):
            raise ValueError(
                "DRTC_REFORMULATION_REASONING_EFFORT must be one that both providers accept: "
                + ", ".join(sorted(_REASONING_EFFORTS["gemini"] & _REASONING_EFFORTS["openai"]))
            )
        if (
            provider in {"openai", "gemini"}
            and self.environment is Environment.PRODUCTION
            and not self.ai_data_policy_accepted
        ):
            raise ValueError(
                "In production DRTC_AI_DATA_POLICY_ACCEPTED=true is required to send text to "
                "an external AI provider"
            )
        return self

    @model_validator(mode="after")
    def _resolve_embedding_provider(self) -> Self:
        protected = self.environment in {Environment.STAGING, Environment.PRODUCTION}
        if self.embedding_provider == "fake" and protected:
            raise ValueError("DRTC_EMBEDDING_PROVIDER=fake is not allowed in staging or production")
        if self.embedding_provider == "openai" and self.openai_api_key is None:
            raise ValueError("DRTC_EMBEDDING_PROVIDER=openai needs DRTC_OPENAI_API_KEY")
        if self.embedding_provider == "gemini" and self.gemini_api_key is None:
            raise ValueError("DRTC_EMBEDDING_PROVIDER=gemini needs DRTC_GEMINI_API_KEY")
        if self.embedding_provider is None:
            if self.openai_api_key is not None:
                self.embedding_provider = "openai"
            elif self.gemini_api_key is not None:
                self.embedding_provider = "gemini"
            else:
                self.embedding_provider = "none"
        return self

    @model_validator(mode="after")
    def _resolve_approval_policy(self) -> Self:
        protected = self.environment in {Environment.STAGING, Environment.PRODUCTION}
        if self.ingestion_approval_policy == "auto_dev" and protected:
            raise ValueError(
                "DRTC_INGESTION_APPROVAL_POLICY=auto_dev is not allowed in staging or production"
            )
        if self.ingestion_approval_policy is None:
            self.ingestion_approval_policy = "manual" if protected else "auto_dev"
        return self

    @model_validator(mode="after")
    def _check_feedback_secret(self) -> Self:
        protected = self.environment in {Environment.STAGING, Environment.PRODUCTION}
        secret = self.feedback_secret.get_secret_value() if self.feedback_secret else None
        if secret is None and protected:
            raise ValueError("DRTC_FEEDBACK_SECRET is required in staging and production")
        if secret is not None and len(secret.encode()) < 32:  # noqa: PLR2004 - FeedbackReceipts' minimum
            raise ValueError("DRTC_FEEDBACK_SECRET needs at least 32 characters")
        return self
