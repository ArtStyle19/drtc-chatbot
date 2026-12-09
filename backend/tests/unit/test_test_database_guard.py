"""The tests EMPTY the database they get: they must refuse one that is not clearly a test database."""

import pytest

from tests.conftest import assert_disposable_database


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://drtc:drtc@127.0.0.1:55432/drtc_chatbot_test",
        "postgresql+psycopg://drtc:drtc@localhost/test",
        "postgresql://u:p@db:5432/Drtc_Test_2",
    ],
)
def test_a_database_named_like_a_test_database_is_accepted(url: str) -> None:
    assert assert_disposable_database(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://drtc:drtc@localhost:5433/drtc_chatbot",  # the persistent development database
        "postgresql+psycopg://drtc:drtc@localhost:5433/drtc_chatbot_dev",
        "postgresql+psycopg://drtc:drtc@localhost:5433/postgres",
        "postgresql+psycopg://drtc:drtc@localhost:5433",  # no database name at all
    ],
)
def test_the_persistent_development_database_is_refused(url: str) -> None:
    with pytest.raises(RuntimeError, match="not named like a test database"):
        assert_disposable_database(url)


def test_the_message_tells_what_to_use_instead_and_never_echoes_the_password() -> None:
    with pytest.raises(RuntimeError) as raised:
        assert_disposable_database(
            "postgresql+psycopg://drtc:S3cr3t-pass@localhost:5433/drtc_chatbot"
        )

    assert "make test-db" in str(raised.value)
    assert "S3cr3t-pass" not in str(raised.value)
