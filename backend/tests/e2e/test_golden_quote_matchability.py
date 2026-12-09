"""SC-003: the quotes of the golden set are recognised as verbatim by the validator's own matching rules.

The validator accepts a quote only if the NORMALISED phrase is a substring of the NORMALISED passage. If the
extraction of the PDFs left the text with typography the rules do not cover, honest quotes would be rejected and
the assistant would abstain for no reason: this measures it on the real corpus (the golden set's
``supporting_text`` are literal passages checked against the PDF pages).
"""

import json

import pytest

from drtc_chatbot.contexts.consultation.domain.quote import MIN_QUOTE_WORDS, find_quote, normalize
from tests.conftest import REPO_ROOT
from tests.e2e.conftest import open_stack

pytestmark = pytest.mark.docker

DATASET = REPO_ROOT / "evaluation" / "datasets" / "golden-v1.jsonl"
THRESHOLD = 0.95  # SC-003


@pytest.mark.spec("005-SC-003")
async def test_at_least_95_percent_of_the_supporting_texts_are_found_as_verbatim_quotes(
    full_corpus: str,
) -> None:
    questions = [
        json.loads(line)
        for line in DATASET.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    checked = found = 0
    misses: list[str] = []
    async with open_stack(full_corpus) as (client, _):
        for question in questions:
            for citation in question["expected"]["citations"]:
                if citation["path"] is None:
                    continue
                instrument = citation["version_id"].split("@")[0]
                response = await client.get(
                    f"/api/v1/instruments/{instrument}/reading-unit",
                    params={"path": citation["path"], "version_id": citation["version_id"]},
                )
                assert response.status_code == 200, response.text
                node = next(n for n in response.json()["nodes"] if n["path"] == citation["path"])
                checked += 1
                if find_quote(citation["supporting_text"], node["current"]["text"]):
                    found += 1
                else:
                    misses.append(f"{question['id']} {citation['path']}")

    assert checked >= 50
    assert found / checked >= THRESHOLD, f"{found}/{checked} matched; misses: {misses}"


def test_the_normalisation_has_the_minimum_words_the_spec_asks_for() -> None:
    assert MIN_QUOTE_WORDS == 6
    assert normalize("N.° 5") == "n 5"
