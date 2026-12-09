"""An unhandled error must never print the variables of the code that failed (they may hold a question)."""

import pytest
import structlog

from drtc_chatbot.bootstrap.logging import configure_logging

CANARY = "QZXCANARY-45678912"


def fail_with_a_secret_in_a_local() -> None:
    question = f"¿Cuándo se cancela? {CANARY}"  # noqa: F841 - the local variable is the point
    raise RuntimeError("generic message")


@pytest.mark.spec("005-FR-028")
@pytest.mark.parametrize("json", [False, True])
def test_the_logged_traceback_has_no_local_variables(
    json: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging("INFO", json=json)
    try:
        fail_with_a_secret_in_a_local()
    except RuntimeError:
        structlog.get_logger("test").exception("http.unhandled_error")

    shown = capsys.readouterr()
    assert "http.unhandled_error" in shown.out + shown.err
    assert "generic message" in shown.out + shown.err  # the traceback is there...
    assert CANARY not in shown.out + shown.err  # ...but not what the function held
