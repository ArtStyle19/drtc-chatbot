"""Votes on answers, without text (spec 006, research R5-R6).

Every result carries a RECEIPT the server signs (HMAC-SHA256, standard library) with the technical facts of that
result. A vote brings the receipt back: the server remembers nothing between the answer and the vote, and nobody
can claim another outcome or model for it. The receipt holds codes and numbers only, never what was asked or
answered, and it expires after 24 hours.
"""

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from drtc_chatbot.contexts.consultation.domain.conversation import UnderstandingMode
from drtc_chatbot.contexts.consultation.domain.errors import (
    FeedbackInvalidError,
    FeedbackProblem,
    ReceiptExpiredError,
    ReceiptInvalidError,
)

RECEIPT_LIFETIME = timedelta(hours=24)
MIN_SECRET_BYTES = 32
_VERSION = 1
_MAX_TOKEN_CHARS = 2_048


class Rating(StrEnum):
    UP = "up"
    DOWN = "down"


class ResultKind(StrEnum):
    ANSWER = "answer"
    PARTIAL = "partial"  # an answer with claims left out
    ABSTENTION = "abstention"


class FeedbackReason(StrEnum):
    CITATION_WRONG = "citation_wrong"  # «La cita no respalda lo que dice»
    INCOMPLETE = "incomplete"  # «Falta algo importante»
    NOT_ANSWERED = "not_answered"  # «No responde a mi pregunta»
    ABSTAINED_WRONGLY = "abstained_wrongly"  # «Se abstuvo pero la norma sí lo trata»
    MISUNDERSTOOD = "misunderstood"  # «Entendió mal mi pregunta» (follow-ups only)
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class ReceiptData:
    id: str  # random, issued with the result (the request id can be chosen by the client: not used)
    issued_at: datetime
    expires_at: datetime
    outcome: ResultKind
    abstention_reason: str | None
    provider: str
    model: str
    prompt_version: str
    claims_shown: int
    claims_dropped: int
    follow_up: bool
    understanding: UnderstandingMode


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class FeedbackReceipts:
    def __init__(self, secret: bytes) -> None:
        if len(secret) < MIN_SECRET_BYTES:
            raise ValueError(f"The feedback secret needs at least {MIN_SECRET_BYTES} bytes")
        self._secret = secret

    def issue(self, data: ReceiptData) -> str:
        payload = {
            "v": _VERSION,
            "id": data.id,
            "iat": int(data.issued_at.timestamp()),
            "exp": int(data.expires_at.timestamp()),
            "o": data.outcome.value,
            "r": data.abstention_reason,
            "p": data.provider,
            "m": data.model,
            "pv": data.prompt_version,
            "s": data.claims_shown,
            "d": data.claims_dropped,
            "f": data.follow_up,
            "u": data.understanding.value,
        }
        body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
        return f"{body}.{_b64(self._sign(body))}"

    def verify(self, token: str, now: datetime) -> ReceiptData:
        """The facts of the receipt, or ``ReceiptInvalidError`` / ``ReceiptExpiredError``."""
        data = self._decode(token)
        if now >= data.expires_at:
            raise ReceiptExpiredError
        return data

    def _sign(self, body: str) -> bytes:
        return hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest()

    def _decode(self, token: str) -> ReceiptData:
        if not isinstance(token, str) or len(token) > _MAX_TOKEN_CHARS or token.count(".") != 1:
            raise ReceiptInvalidError
        body, signature = token.split(".")
        try:
            given = _unb64(signature)
            body.encode("ascii")
        except binascii.Error, ValueError, UnicodeEncodeError:
            raise ReceiptInvalidError from None
        if not hmac.compare_digest(given, self._sign(body)):
            raise ReceiptInvalidError
        try:
            payload: dict[str, Any] = json.loads(_unb64(body))
            if payload["v"] != _VERSION:
                raise ReceiptInvalidError
            return ReceiptData(
                id=str(payload["id"]),
                issued_at=datetime.fromtimestamp(int(payload["iat"]), UTC),
                expires_at=datetime.fromtimestamp(int(payload["exp"]), UTC),
                outcome=ResultKind(payload["o"]),
                abstention_reason=payload["r"],
                provider=str(payload["p"]),
                model=str(payload["m"]),
                prompt_version=str(payload["pv"]),
                claims_shown=int(payload["s"]),
                claims_dropped=int(payload["d"]),
                follow_up=bool(payload["f"]),
                understanding=UnderstandingMode(payload["u"]),
            )
        except KeyError, TypeError, ValueError, binascii.Error:
            # Signed by us yet unreadable: only possible with a changed format. Never repeats the content.
            raise ReceiptInvalidError from None


_ANSWERED = frozenset({ResultKind.ANSWER, ResultKind.PARTIAL})


def _fits(reason: FeedbackReason, receipt: ReceiptData) -> bool:
    if reason in {FeedbackReason.CITATION_WRONG, FeedbackReason.INCOMPLETE}:
        return receipt.outcome in _ANSWERED
    if reason is FeedbackReason.ABSTAINED_WRONGLY:
        return receipt.outcome is ResultKind.ABSTENTION
    if reason is FeedbackReason.MISUNDERSTOOD:
        return receipt.follow_up
    return True


@dataclass(frozen=True, slots=True)
class Vote:
    receipt: ReceiptData
    rating: Rating
    reason: FeedbackReason | None
    voted_at: datetime

    @classmethod
    def create(
        cls,
        receipt: ReceiptData,
        rating: Rating,
        reason: FeedbackReason | None,
        now: datetime,
    ) -> Vote:
        if rating is Rating.UP and reason is not None:
            raise FeedbackInvalidError(FeedbackProblem.REASON_NOT_ALLOWED)
        if rating is Rating.DOWN:
            if reason is None:
                raise FeedbackInvalidError(FeedbackProblem.REASON_REQUIRED)
            if not _fits(reason, receipt):
                raise FeedbackInvalidError(FeedbackProblem.REASON_DOES_NOT_FIT)
        return cls(receipt, rating, reason, now)

    @property
    def changeable_until(self) -> datetime:
        return self.receipt.expires_at
