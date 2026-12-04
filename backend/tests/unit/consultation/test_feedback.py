"""Votes without text, tied to a receipt the server signs (spec 006, research R5-R6)."""

import base64
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from drtc_chatbot.contexts.consultation.domain.conversation import UnderstandingMode
from drtc_chatbot.contexts.consultation.domain.errors import (
    FeedbackInvalidError,
    FeedbackProblem,
    ReceiptExpiredError,
    ReceiptInvalidError,
)
from drtc_chatbot.contexts.consultation.domain.feedback import (
    RECEIPT_LIFETIME,
    FeedbackReason,
    FeedbackReceipts,
    Rating,
    ReceiptData,
    ResultKind,
    Vote,
)

NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
SECRET = b"s" * 32
RECEIPTS = FeedbackReceipts(SECRET)


def data(**changes: object) -> ReceiptData:
    base = ReceiptData(
        id="3f2a9c0e8b5d4f6a9e1c2b3d4e5f6a7b",
        issued_at=NOW,
        expires_at=NOW + RECEIPT_LIFETIME,
        outcome=ResultKind.ANSWER,
        abstention_reason=None,
        provider="gemini",
        model="gemini-3.5-flash-lite",
        prompt_version="answer.v1",
        claims_shown=4,
        claims_dropped=1,
        follow_up=True,
        understanding=UnderstandingMode.REFORMULATED,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


@pytest.mark.spec("006-FR-015")
def test_a_receipt_comes_back_with_exactly_the_facts_it_was_issued_with() -> None:
    issued = data(outcome=ResultKind.ABSTENTION, abstention_reason="insufficient_evidence")

    assert RECEIPTS.verify(RECEIPTS.issue(issued), NOW + timedelta(hours=1)) == issued


@pytest.mark.spec("006-FR-014")
def test_a_receipt_holds_codes_and_numbers_only() -> None:
    body = RECEIPTS.issue(data()).split(".")[0]
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))

    assert set(payload) == {"v", "id", "iat", "exp", "o", "r", "p", "m", "pv", "s", "d", "f", "u"}


@pytest.mark.spec("006-FR-015")
def test_an_altered_receipt_is_refused() -> None:
    token = RECEIPTS.issue(data())
    body, signature = token.split(".")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    payload["o"] = "abstention"  # claims another outcome
    forged = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()

    with pytest.raises(ReceiptInvalidError):
        RECEIPTS.verify(f"{forged}.{signature}", NOW)


@pytest.mark.spec("006-FR-015")
@pytest.mark.parametrize(
    "token",
    ["", "nada", "a.b.c", "abc.%%%", "é.é", "x" * 5000, f"{'e30'}.{'A' * 43}"],
)
def test_a_malformed_receipt_is_refused_without_repeating_it(token: str) -> None:
    with pytest.raises(ReceiptInvalidError) as refused:
        RECEIPTS.verify(token, NOW)

    assert token[:10] not in str(refused.value) or not token


@pytest.mark.spec("006-FR-015")
def test_a_receipt_signed_with_another_secret_is_refused() -> None:
    other = FeedbackReceipts(b"o" * 32).issue(data())

    with pytest.raises(ReceiptInvalidError):
        RECEIPTS.verify(other, NOW)


@pytest.mark.spec("006-FR-015")
def test_a_receipt_older_than_24_hours_has_expired() -> None:
    token = RECEIPTS.issue(data())

    assert RECEIPTS.verify(token, NOW + RECEIPT_LIFETIME - timedelta(seconds=1))
    with pytest.raises(ReceiptExpiredError):
        RECEIPTS.verify(token, NOW + RECEIPT_LIFETIME)


def test_a_short_secret_is_refused() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        FeedbackReceipts(b"short")


@pytest.mark.spec("006-FR-013")
def test_a_thumbs_up_takes_no_reason_and_a_thumbs_down_needs_one() -> None:
    assert Vote.create(data(), Rating.UP, None, NOW).reason is None
    assert Vote.create(data(), Rating.DOWN, FeedbackReason.INCOMPLETE, NOW).changeable_until == (
        NOW + RECEIPT_LIFETIME
    )
    with pytest.raises(FeedbackInvalidError) as without:
        Vote.create(data(), Rating.DOWN, None, NOW)
    with pytest.raises(FeedbackInvalidError) as with_reason:
        Vote.create(data(), Rating.UP, FeedbackReason.OTHER, NOW)

    assert without.value.problem is FeedbackProblem.REASON_REQUIRED
    assert with_reason.value.problem is FeedbackProblem.REASON_NOT_ALLOWED


@pytest.mark.spec("006-FR-013")
@pytest.mark.parametrize(
    ("reason", "receipt", "fits"),
    [
        (FeedbackReason.CITATION_WRONG, data(), True),
        (FeedbackReason.CITATION_WRONG, data(outcome=ResultKind.PARTIAL), True),
        (FeedbackReason.CITATION_WRONG, data(outcome=ResultKind.ABSTENTION), False),
        (FeedbackReason.INCOMPLETE, data(outcome=ResultKind.ABSTENTION), False),
        (FeedbackReason.ABSTAINED_WRONGLY, data(outcome=ResultKind.ABSTENTION), True),
        (FeedbackReason.ABSTAINED_WRONGLY, data(), False),
        (FeedbackReason.MISUNDERSTOOD, data(), True),
        (FeedbackReason.MISUNDERSTOOD, data(follow_up=False), False),
        (FeedbackReason.NOT_ANSWERED, data(outcome=ResultKind.ABSTENTION), True),
        (FeedbackReason.OTHER, data(follow_up=False), True),
    ],
)
def test_a_reason_must_fit_the_result_it_judges(
    reason: FeedbackReason, receipt: ReceiptData, fits: bool
) -> None:
    if fits:
        assert Vote.create(receipt, Rating.DOWN, reason, NOW).reason is reason
    else:
        with pytest.raises(FeedbackInvalidError) as refused:
            Vote.create(receipt, Rating.DOWN, reason, NOW)
        assert refused.value.problem is FeedbackProblem.REASON_DOES_NOT_FIT


def test_a_receipt_we_signed_in_another_format_is_refused_not_crashed() -> None:
    body = base64.urlsafe_b64encode(b'{"v":1}').rstrip(b"=").decode()
    signature = base64.urlsafe_b64encode(RECEIPTS._sign(body)).rstrip(b"=").decode()

    with pytest.raises(ReceiptInvalidError):
        RECEIPTS.verify(f"{body}.{signature}", NOW)
